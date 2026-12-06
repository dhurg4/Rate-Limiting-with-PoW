import base64
import json
import math
import os
import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from sliding_window_log import SlidingWindowLog
import pow_challenge

app = FastAPI(title="Adaptive Rate-Limiting & PoW Gateway")

# 1. Serve pow_worker.js and index.html directly from the gateway
app.mount("/static", StaticFiles(directory="/app/client"), name="static")

@app.get("/")
async def serve_test_ui():
    return FileResponse("/app/client/index.html")


TARGET_URL = os.getenv("TARGET_URL", "http://backend:8000")

# Rate-limit & adaptive scaling parameters
WINDOW_SIZE = 60.0      # seconds
BASE_THRESHOLD = 5      # requests allowed per window before PoW triggers
D_MIN = 12              # minimum PoW difficulty (leading zero bits)
D_MAX = pow_challenge.MAX_DIFFICULTY  # 20 bits

limiter = SlidingWindowLog(window_size=WINDOW_SIZE, max_requests=BASE_THRESHOLD)


def compute_adaptive_difficulty(request_count: int) -> int:
    """
    Formal piecewise adaptive difficulty function D(R):
      - R <= BASE_THRESHOLD: 0 (no PoW required)
      - R >  BASE_THRESHOLD: clamp(D_MIN + floor(log2(R / BASE_THRESHOLD)), D_MIN, D_MAX)
    """
    if request_count <= BASE_THRESHOLD:
        return 0
    excess_ratio = request_count / BASE_THRESHOLD
    scaled = D_MIN + math.floor(math.log2(excess_ratio))
    return max(D_MIN, min(scaled, D_MAX))


def get_client_id(request: Request) -> str:
    """Identify client via X-API-Key header if present, else fall back to IP."""
    api_key = request.headers.get("X-API-Key")
    if api_key:
        return api_key
    return request.client.host if request.client else "unknown"


# 2. Catch-all reverse proxy (MUST stay below /static and /)
@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def gateway_proxy(request: Request, path: str):
    client_id = get_client_id(request)
    has_pow = bool(request.headers.get("X-PoW-Challenge") and request.headers.get("X-PoW-Nonce"))

    if has_pow:
        req_count = limiter.get_count(client_id)      # Read current count without double-counting
    else:
        req_count = limiter.record_and_count(client_id)  # Count new request attempt

    required_difficulty = compute_adaptive_difficulty(req_count)

    # Enforce PoW when client exceeds baseline rate threshold
    if required_difficulty > 0:
        raw_challenge = request.headers.get("X-PoW-Challenge")
        raw_nonce = request.headers.get("X-PoW-Nonce")

        if not raw_challenge or raw_nonce is None:
            challenge = pow_challenge.generate_challenge(
                client_id=client_id,
                difficulty=required_difficulty,
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": "pow_required",
                    "message": "Rate threshold exceeded. Solve PoW challenge and retry.",
                    "request_count": req_count,
                    "challenge": challenge,
                },
            )

        # Decode challenge JSON (accepts base64-encoded JSON or raw JSON string)
        try:
            try:
                decoded = base64.b64decode(raw_challenge).decode("utf-8")
                challenge_obj = json.loads(decoded)
            except Exception:
                challenge_obj = json.loads(raw_challenge)
            nonce_val = int(raw_nonce)
        except Exception:
            return JSONResponse(
                status_code=400,
                content={"error": pow_challenge.MALFORMED},
            )

        # Ensure client isn't submitting a stale low-difficulty challenge during a flood
        if challenge_obj.get("difficulty", 0) < required_difficulty:
            new_challenge = pow_challenge.generate_challenge(
                client_id=client_id,
                difficulty=required_difficulty,
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": "difficulty_escalated",
                    "challenge": new_challenge,
                },
            )

        valid, reason = pow_challenge.verify_solution(
            challenge=challenge_obj,
            nonce=nonce_val,
            client_id=client_id,
        )
        if not valid:
            status_code = 429 if reason in (pow_challenge.EXPIRED, pow_challenge.REPLAYED) else 403
            fresh_challenge = pow_challenge.generate_challenge(
                client_id=client_id,
                difficulty=required_difficulty,
            )
            return JSONResponse(
                status_code=status_code,
                content={
                    "error": reason,
                    "challenge": fresh_challenge,
                },
            )

    # Forward verified request to protected FastAPI backend
    target = f"{TARGET_URL}/{path}"
    body = await request.body()
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ("host", "content-length", "x-pow-challenge", "x-pow-nonce")
    }

    async with httpx.AsyncClient() as client:
        backend_resp = await client.request(
            method=request.method,
            url=target,
            params=request.query_params,
            headers=headers,
            content=body,
        )

    return Response(
        content=backend_resp.content,
        status_code=backend_resp.status_code,
        headers={
            k: v for k, v in backend_resp.headers.items()
            if k.lower() not in ("content-length", "transfer-encoding", "content-encoding")
        },
    )
