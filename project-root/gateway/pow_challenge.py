import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import warnings

CHALLENGE_EXPIRATION = 60
DIFFICULTY = 15 # leading zero bits (currently fixed, will be changed to dynamic)
MAX_DIFFICULTY = 20 # hard cap to prevent legitimate users from facing DoS

# Stable codes instead of free text (to match to HTTP statuses)
OK = "ok"
MALFORMED = "malformed"
BAD_SIGNATURE = "bad signature"
EXPIRED = "expired"
WRONG_CLIENT = "wrong_client"
REPLAYED = "replayed"
BAD_POW = "insufficient_work"


_secretkey = os.environ.get("HMAC_KEY")

if _secretkey:
    _SECRET = _secretkey.encode()
else:
    _SECRET = secrets.token_bytes(32)
    warnings.warn("HMAC_KEY not set, random key will be used",
    stacklevel=2,)

_SIGNED_FIELDS = ("id", "salt", "expires", "difficulty", "client")


# signing  
def _sign(fields: dict) -> str:
    """HMAC-SHA256 over JSON encoding of signed fields."""
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":")) # standardize data by sorting the fields   
    return hmac.new(_SECRET, canonical.encode(), hashlib.sha256).hexdigest()

# hashing 
def compute_hash(salt: str, nonce: int) -> bytes:
    return hashlib.sha256(f"{salt}{nonce}".encode()).digest()
# digest() uses raw binary data, convenient to check leading zero bits directly 

 
def leading_zero_bits(digest: bytes) -> int:
    value = int.from_bytes(digest, "big") # interprets by most significant byte first (big-endian)
    return len(digest) * 8 - value.bit_length()

# replay cache
MAX_USED_CHALLENGES = 50_000
CACHE_FULL = "replay_cache_full"

_used: dict[str, int] = {}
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
    """Atomically check and record a verified challenge ID."""
    with _lock:
        _expired(time.time())

        if challenge_id in _used:
            return False, REPLAYED

        # Fail closed instead of evicting unexpired IDs and allowing replays.
        if len(_used) >= MAX_USED_CHALLENGES:
            return False, CACHE_FULL

        _used[challenge_id] = expires
        return True, OK

# Generates the payload
def generate_challenge(client_id: str,
                     difficulty: int = DIFFICULTY,
                     ttl: int = CHALLENGE_EXPIRATION,
		     now: float = None) -> dict:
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

def verify_solution(challenge: dict, nonce: int, client_id: str, now: float = None, mark_used=None) -> tuple[bool, str]:

    now = time.time() if now is None else now
    mark_used = mark_used or _mark_used

    if not isinstance(nonce, int) or isinstance(nonce, bool) or nonce < 0:
        return False, MALFORMED


    # signed field + signature
    try:
        body = {k: challenge[k] for k in _SIGNED_FIELDS}
        signature = str(challenge["signature"])
        signature_accepted = hmac.compare_digest(_sign(body).encode(), signature.encode())
    except (KeyError, TypeError, ValueError):
        return False, MALFORMED

    # signature
    if not signature_accepted:
        return False, BAD_SIGNATURE
    
    #expiration
    if now >= body["expires"]:
        return False, EXPIRED
 
    # bound to the client it was issued to
    if body["client"] != client_id:
        return False, WRONG_CLIENT
 
    # the actual proof of work
    digest = compute_hash(body["salt"], nonce)
    if leading_zero_bits(digest) < body["difficulty"]:
        return False, BAD_POW
 
    # atomic mark as used (handles concurrent submissions)
    marked, reason = mark_used(body["id"], body["expires"])
    if not marked:
    	return False, reason
 
    return True, OK

def solve(challenge: dict, max_nonce: int = 2 ** 26) -> int:
    for nonce in range(max_nonce):
        if leading_zero_bits(compute_hash(challenge["salt"], nonce)) >= challenge["difficulty"]:
            return nonce
    raise ValueError("no solution found within max_nonce")

# test

if __name__ == "__main__":
    client = "127.0.0.1"
 
    ch = generate_challenge(client)
    t0 = time.time()
    nonce = solve(ch)
    print(f"solved difficulty {ch['difficulty']} in {time.time() - t0:.2f}s (nonce={nonce})")
 
    print("valid solution      :", verify_solution(ch, nonce, client))
    print("replayed solution   :", verify_solution(ch, nonce, client))
 
    ch2 = generate_challenge(client)
    tampered = dict(ch2, difficulty=1)
    print("tampered difficulty :", verify_solution(tampered, 0, client))
 
    expired = generate_challenge(client, ttl=-1)
    print("expired challenge   :", verify_solution(expired, 0, client))
 
    ch3 = generate_challenge(client)
    print("wrong client        :", verify_solution(ch3, solve(ch3), "10.0.0.9"))
 
    ch4 = generate_challenge(client)
    print("bad nonce           :", verify_solution(ch4, 0, client))
 
