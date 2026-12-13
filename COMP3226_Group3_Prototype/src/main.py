import base64
import binascii
import json
import math
import os
import time

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import pow_challenge
from sliding_window_log import LimiterCapacityExceeded, SlidingWindowLog


app = FastAPI(title="Adaptive Rate-Limiting & PoW Gateway")

CLIENT_DIR = os.getenv("CLIENT_DIR", "/app/client")

app.mount("/static", StaticFiles(directory=CLIENT_DIR), name="static")

TARGET_URL = os.getenv("TARGET_URL", "http://backend:8000").rstrip("/")
WINDOW_SIZE = float(os.getenv("WINDOW_SIZE", "60"))
BASE_THRESHOLD = int(os.getenv("BASE_THRESHOLD", "5"))
PROTECTION_MODE = os.getenv("PROTECTION_MODE", "pow").lower().replace("-", "_")

# Identify clients by source IP unless this is set
# X-API-Key header is chosen by caller, trusting it lets attacker invent a new identity, dodging limiter
# Enable only in testbed
TRUST_CLIENT_KEY = os.getenv("TRUST_CLIENT_KEY", "false").lower() in {
	"1", "true", "yes",
}

# Optional hard ceiling (pow mode only)
HARD_LIMIT_FACTOR = float(os.getenv("HARD_LIMIT_FACTOR", "0"))
HARD_LIMIT = (
    int(BASE_THRESHOLD * HARD_LIMIT_FACTOR) if HARD_LIMIT_FACTOR > 0 else 0
)

# Use the settings from pow_challenge.py: default 15 bits, maximum 20.
D_MIN = pow_challenge.DIFFICULTY
D_MAX = pow_challenge.MAX_DIFFICULTY

limiter = SlidingWindowLog(
    window_size=WINDOW_SIZE,
    max_requests=BASE_THRESHOLD,
)

print(
    f"[gateway] mode={PROTECTION_MODE} window={WINDOW_SIZE}s "
    f"threshold={BASE_THRESHOLD} difficulty={D_MIN}..{D_MAX} "
    f"hard_limit={HARD_LIMIT or 'off'} trust_client_key={TRUST_CLIENT_KEY}",
    flush=True,
)


@app.get("/")
async def serve_test_ui():
    return FileResponse("/app/client/index.html")


def compute_adaptive_difficulty(request_count: int) -> int:
    """Increase difficulty by one bit for each doubling of request volume."""
    if request_count <= BASE_THRESHOLD:
        return 0

    scaled = D_MIN + math.floor(
        math.log2(request_count / BASE_THRESHOLD)
    )
    return max(D_MIN, min(scaled, D_MAX))


def get_client_id(request: Request) -> str:
    """Source IP by default; the X-API-Key header only if explicitly trusted."""
    if TRUST_CLIENT_KEY:
        client_key = request.headers.get("X-API-Key")
        if client_key:
            return client_key[:256]

    return request.client.host if request.client else "unknown"


def make_challenge_response(
    challenge: dict,
    request_count: int,
    message: str,
    error: str = "pow_required",
    generation_ms: float = 0.0,
):
    return JSONResponse(
        status_code=429,
        content={
            "error": error,
            "message": message,
            "request_count": request_count,
            "challenge": challenge,
        },
        headers={
            "X-PoW-Challenge-Generation-Ms": f"{generation_ms:.3f}"
        },
    )


@app.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
)
async def gateway_proxy(request: Request, path: str):
    client_id = get_client_id(request)

    raw_challenge = request.headers.get("X-PoW-Challenge")
    raw_nonce = request.headers.get("X-PoW-Nonce")

    has_any_pow_header = (
        raw_challenge is not None or raw_nonce is not None
    )
    has_complete_pow = (
        raw_challenge is not None and raw_nonce is not None
    )

    # A PoW retry is the same request, so do not count it again.
    # The rate-limit-only control counts every request.
    try:
        if PROTECTION_MODE == "rate_limit_only" or not has_complete_pow:
            req_count = limiter.record_and_count(client_id)
        else:
            req_count = limiter.get_count(client_id)
    except LimiterCapacityExceeded:
        return JSONResponse(
            status_code=503,
            content={"error": "limiter_capacity_reached"},
            headers={"Retry-After": str(int(WINDOW_SIZE))},
        )

    required_difficulty = compute_adaptive_difficulty(req_count)

    # Control: reject over-threshold requests without issuing a challenge.
    if PROTECTION_MODE == "rate_limit_only" and required_difficulty > 0:
        return JSONResponse(
            status_code=429,
            content={
                "error": "rate_limited",
                "request_count": req_count,
            },
            headers={"Retry-After": str(int(WINDOW_SIZE))},
        )

    verification_ms = None

    if PROTECTION_MODE == "pow":
        # Reject incomplete proof submissions.
        if has_any_pow_header and not has_complete_pow:
            return JSONResponse(
                status_code=400,
                content={"error": pow_challenge.MALFORMED},
            )

        # Above the threshold, issue a challenge if this is not a proof retry.
        if required_difficulty > 0 and not has_complete_pow:
            started = time.perf_counter()
            challenge = pow_challenge.generate_challenge(
                client_id=client_id,
                difficulty=required_difficulty,
            )
            generation_ms = (time.perf_counter() - started) * 1000

            return make_challenge_response(
                challenge=challenge,
                request_count=req_count,
                message="Rate threshold exceeded. Solve the PoW challenge and retry.",
                generation_ms=generation_ms,
            )

        # Verify any submitted proof, even if the request window has since
        # fallen below the threshold. This keeps replay protection active.
        if has_complete_pow:
            try:
                try:
                    decoded = base64.b64decode(
                        raw_challenge,
                        validate=True,
                    ).decode("utf-8")
                    challenge_obj = json.loads(decoded)
                except (ValueError, binascii.Error, UnicodeDecodeError):
                    # Also accept a raw JSON challenge.
                    challenge_obj = json.loads(raw_challenge)

                if not isinstance(challenge_obj, dict):
                    raise ValueError("Challenge must be a JSON object")

                nonce_val = int(raw_nonce)

            except (
                ValueError,
                TypeError,
                binascii.Error,
                UnicodeDecodeError,
                json.JSONDecodeError,
            ):
                return JSONResponse(
                    status_code=400,
                    content={"error": pow_challenge.MALFORMED},
                )

            started = time.perf_counter()
            valid, reason = pow_challenge.verify_solution(
                challenge=challenge_obj,
                nonce=nonce_val,
                client_id=client_id,
            )
            verification_ms = (time.perf_counter() - started) * 1000

            if not valid:
                cache_full = getattr(
                    pow_challenge,
                    "CACHE_FULL",
                    "replay_cache_full",
                )

                if reason == cache_full:
                    return JSONResponse(
                        status_code=503,
                        content={"error": reason},
                        headers={
                            "X-PoW-Verification-Ms": f"{verification_ms:.3f}"
                        },
                    )

                if reason in (
                    pow_challenge.EXPIRED,
                    pow_challenge.REPLAYED,
                ):
                    status_code = 429
                else:
                    status_code = 403

                response_headers = {
                    "X-PoW-Verification-Ms": f"{verification_ms:.3f}"
                }

                # If the challenge expired or was replayed, issue a fresh
                # challenge when the client is still over the threshold.
                if required_difficulty > 0 and status_code == 429:
                    started = time.perf_counter()
                    fresh_challenge = pow_challenge.generate_challenge(
                        client_id=client_id,
                        difficulty=required_difficulty,
                    )
                    generation_ms = (
                        time.perf_counter() - started
                    ) * 1000

                    return JSONResponse(
                        status_code=429,
                        content={
                            "error": reason,
                            "challenge": fresh_challenge,
                        },
                        headers={
                            **response_headers,
                            "X-PoW-Challenge-Generation-Ms": (
                                f"{generation_ms:.3f}"
                            ),
                        },
                    )

                return JSONResponse(
                    status_code=status_code,
                    content={"error": reason},
                    headers=response_headers,
                )

            # A valid but lower-difficulty challenge cannot bypass a higher
            # difficulty required by the current request rate.
            signed_difficulty = challenge_obj.get("difficulty", 0)

            if (
                required_difficulty > 0
                and signed_difficulty < required_difficulty
            ):
                started = time.perf_counter()
                fresh_challenge = pow_challenge.generate_challenge(
                    client_id=client_id,
                    difficulty=required_difficulty,
                )
                generation_ms = (time.perf_counter() - started) * 1000

                response = make_challenge_response(
                    challenge=fresh_challenge,
                    request_count=req_count,
                    message="Traffic increased; solve the updated challenge.",
                    error="difficulty_escalated",
                    generation_ms=generation_ms,
                )
                response.headers["X-PoW-Verification-Ms"] = (
                    f"{verification_ms:.3f}"
                )
                return response

    # Forward the request to the protected backend.
    target = f"{TARGET_URL}/{path}"
    body = await request.body()

    forwarded_headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower()
        not in {
            "host",
            "content-length",
            "x-pow-challenge",
            "x-pow-nonce",
        }
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            backend_response = await client.request(
                method=request.method,
                url=target,
                params=request.query_params,
                headers=forwarded_headers,
                content=body,
            )
    except httpx.HTTPError:
        return JSONResponse(
            status_code=502,
            content={"error": "backend_unavailable"},
        )

    response_headers = {
        key: value
        for key, value in backend_response.headers.items()
        if key.lower()
        not in {
            "content-length",
            "transfer-encoding",
            "content-encoding",
        }
    }

    if verification_ms is not None:
        response_headers["X-PoW-Verification-Ms"] = (
            f"{verification_ms:.3f}"
        )

    return Response(
        content=backend_response.content,
        status_code=backend_response.status_code,
        headers=response_headers,
    )
