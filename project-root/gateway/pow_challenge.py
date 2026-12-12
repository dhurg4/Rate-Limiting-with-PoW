import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import warnings
from collections import OrderedDict

CHALLENGE_EXPIRATION = 60
DIFFICULTY = int(os.environ.get("POW_BASE_DIFFICULTY", "15"))
MAX_DIFFICULTY = int(os.environ.get("POW_MAX_DIFFICULTY", "20"))  # Hard cap

if not 1 <= DIFFICULTY <= MAX_DIFFICULTY <= 40:
    raise RuntimeError(
        "Need 1 <= POW_BASE_DIFFICULTY <= POW_MAX_DIFFICULTY <= 40 "
        f"(got {DIFFICULTY}, {MAX_DIFFICULTY})"
    )

# Stable result codes used by the gateway
OK = "ok"
MALFORMED = "malformed"
BAD_SIGNATURE = "bad signature"
EXPIRED = "expired"
WRONG_CLIENT = "wrong_client"
REPLAYED = "replayed"
BAD_POW = "insufficient_work"
CACHE_FULL = "replay_cache_full"  # Kept for compatibility with the gateway

_secretkey = os.environ.get("HMAC_KEY")

if _secretkey:
    _SECRET = _secretkey.encode()
else:
    _SECRET = secrets.token_bytes(32)
    warnings.warn(
        "HMAC_KEY not set, random key will be used",
        stacklevel=2,
    )

_SIGNED_FIELDS = ("id", "salt", "expires", "difficulty", "client")


def _sign(fields: dict) -> str:
    """Return an HMAC-SHA256 signature for the challenge fields."""
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return hmac.new(_SECRET, canonical.encode(), hashlib.sha256).hexdigest()


def compute_hash(salt: str, nonce: int) -> bytes:
    """Hash the challenge salt and nonce."""
    return hashlib.sha256(f"{salt}{nonce}".encode()).digest()


def leading_zero_bits(digest: bytes) -> int:
    """Count the zero bits at the start of a digest."""
    value = int.from_bytes(digest, "big")
    return len(digest) * 8 - value.bit_length()


# Exact LRU cache of accepted challenge IDs and their expiry timestamps.
MAX_USED_CHALLENGES = 50_000
_used: OrderedDict[str, int] = OrderedDict()
_lock = threading.Lock()


def _expired(current: float) -> None:
    """Remove expired entries. Call only while holding _lock."""
    expired_ids = [
        challenge_id
        for challenge_id, expires in _used.items()
        if expires <= current
    ]
    for challenge_id in expired_ids:
         del _used[challenge_id]


def _mark_used(challenge_id: str, expires: int) -> tuple[bool, str]:
    """Record a challenge ID once; never evict an unexpired used ID."""
    with _lock:
        _expired(time.time())

        if challenge_id in _used:
            # A replay is still a cache access, so refresh its LRU position.
            _used.move_to_end(challenge_id)
            return False, REPLAYED

        if len(_used) >= MAX_USED_CHALLENGES:
            return False, CACHE_FULL

        _used[challenge_id] = expires
        return True, OK


def generate_challenge(
    client_id: str,
    difficulty: int = DIFFICULTY,
    ttl: int = CHALLENGE_EXPIRATION,
    now: float = None,
) -> dict:
    """Create a signed challenge bound to one client."""
    now = time.time() if now is None else now
    difficulty = max(1, min(difficulty, MAX_DIFFICULTY))

    body = {
        "id": secrets.token_hex(16),
        "salt": secrets.token_hex(16),
        "expires": int(now) + ttl,
        "difficulty": difficulty,
        "client": client_id,
    }
    body["signature"] = _sign(body)
    return body


def verify_solution(
    challenge: dict,
    nonce: int,
    client_id: str,
    now: float = None,
    mark_used=None,
) -> tuple[bool, str]:
    """Verify a challenge, proof, client binding, expiry, and replay status."""
    now = time.time() if now is None else now
    mark_used = mark_used or _mark_used

    if not isinstance(nonce, int) or isinstance(nonce, bool) or nonce < 0:
        return False, MALFORMED

    try:
        body = {key: challenge[key] for key in _SIGNED_FIELDS}
        signature = str(challenge["signature"])
        expected_signature = _sign(body)
    except (KeyError, TypeError, ValueError):
        return False, MALFORMED

    if not hmac.compare_digest(expected_signature, signature):
        return False, BAD_SIGNATURE

    if now >= body["expires"]:
        return False, EXPIRED

    if body["client"] != client_id:
        return False, WRONG_CLIENT

    digest = compute_hash(body["salt"], nonce)
    if leading_zero_bits(digest) < body["difficulty"]:
        return False, BAD_POW

    marked, reason = mark_used(body["id"], body["expires"])
    if not marked:
        return False, reason

    return True, OK


def solve(challenge: dict, max_nonce: int = 2**26) -> int:
    """Find a nonce that satisfies the challenge."""
    for nonce in range(max_nonce):
        digest = compute_hash(challenge["salt"], nonce)
        if leading_zero_bits(digest) >= challenge["difficulty"]:
            return nonce

    raise ValueError("no solution found within max_nonce")


if __name__ == "__main__":
    client = "127.0.0.1"

    challenge = generate_challenge(client)
    started = time.time()
    nonce = solve(challenge)

    print(
        f"solved difficulty {challenge['difficulty']} "
        f"in {time.time() - started:.2f}s (nonce={nonce})"
    )
    print("valid solution      :", verify_solution(challenge, nonce, client))
    print("replayed solution   :", verify_solution(challenge, nonce, client))

    tamper_challenge = generate_challenge(client)
    tampered = dict(tamper_challenge, difficulty=1)
    print(
        "tampered difficulty :",
        verify_solution(tampered, 0, client),
    )

    expired = generate_challenge(client, ttl=-1)
    print("expired challenge   :", verify_solution(expired, 0, client))

    wrong_client_challenge = generate_challenge(client)
    wrong_client_nonce = solve(wrong_client_challenge)
    print(
        "wrong client        :",
        verify_solution(wrong_client_challenge, wrong_client_nonce, "10.0.0.9"),
    )

    bad_nonce_challenge = generate_challenge(client)
    print(
        "bad nonce           :",
        verify_solution(bad_nonce_challenge, 0, client),
    )
