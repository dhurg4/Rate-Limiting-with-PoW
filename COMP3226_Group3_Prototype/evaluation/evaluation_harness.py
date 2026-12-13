import argparse
import base64
import csv
import hashlib
import json
import math
import statistics
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor


def post_login(base_url, client_id, extra_headers=None):
    body = json.dumps({
        "username": "evaluation-user",
        "password": "evaluation-password",
    }).encode()

    headers = {
        "Content-Type": "application/json",
        "X-API-Key": client_id,
    }
    if extra_headers:
        headers.update(extra_headers)

    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/login",
        data=body,
        headers=headers,
        method="POST",
    )

    try:
        response = urllib.request.urlopen(request, timeout=20)
    except urllib.error.HTTPError as error:
        response = error

    raw = response.read().decode()
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {"raw_response": raw}

    return response.status, payload, response.headers


def leading_zero_bits(digest):
    count = 0
    for byte in digest:
        for bit in range(7, -1, -1):
            if (byte >> bit) & 1:
                return count
            count += 1
    return count


def solve(challenge):
    started = time.perf_counter()
    nonce = 0

    while time.time() < challenge["expires"]:
        digest = hashlib.sha256(
            f'{challenge["salt"]}{nonce}'.encode()
        ).digest()

        if leading_zero_bits(digest) >= challenge["difficulty"]:
            return nonce, (time.perf_counter() - started) * 1000

        nonce += 1

    raise TimeoutError("Challenge expired before it was solved")


def invalid_nonce(challenge):
    for nonce in range(100):
        digest = hashlib.sha256(
            f'{challenge["salt"]}{nonce}'.encode()
        ).digest()
        if leading_zero_bits(digest) < challenge["difficulty"]:
            return nonce
    raise RuntimeError("Could not find an invalid nonce")


def header_ms(headers, name):
    try:
        return float(headers.get(name, "0") or 0)
    except ValueError:
        return 0.0


def run_transaction(base_url, client_id, policy):
    started = time.perf_counter()
    attempts = 0
    solve_ms = 0.0
    generation_ms = 0.0
    verification_ms = 0.0
    challenge_count = 0
    difficulty = ""

    status, payload, headers = post_login(base_url, client_id)
    attempts += 1

    while status == 429 and payload.get("challenge"):
        challenge = payload["challenge"]
        challenge_count += 1
        difficulty = challenge.get("difficulty", "")

        generation_ms += header_ms(
            headers, "X-PoW-Challenge-Generation-Ms"
        )

        if policy == "ignore":
            break

        if policy == "invalid":
            nonce = invalid_nonce(challenge)
        else:
            try:
                nonce, elapsed = solve(challenge)
            except TimeoutError:
                break
            solve_ms += elapsed

        encoded = base64.b64encode(
            json.dumps(challenge).encode()
        ).decode()

        status, payload, headers = post_login(
            base_url,
            client_id,
            {
                "X-PoW-Challenge": encoded,
                "X-PoW-Nonce": str(nonce),
            },
        )
        attempts += 1
        verification_ms += header_ms(
            headers, "X-PoW-Verification-Ms"
        )

        if policy == "invalid":
            break

        # A fresh challenge can be returned if traffic caused difficulty
        # to increase while the client was solving.
        if attempts >= 5:
            break

    if status == 200:
        outcome = "accepted"
    elif status == 429 and payload.get("challenge"):
        outcome = "challenged_unanswered"
    elif status in (400, 403, 429):
        outcome = "rejected"
    else:
        outcome = "other"

    return {
        "client_id": client_id,
        "outcome": outcome,
        "status": status,
        "attempts": attempts,
        "challenges": challenge_count,
        "difficulty": difficulty,
        "solve_ms": round(solve_ms, 3),
        "generation_ms": round(generation_ms, 3),
        "verification_ms": round(verification_ms, 3),
        "total_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def run_client(base_url, run_id, scenario, index, role, policy, count):
    client_id = f"eval-{run_id}-{scenario}-{index}"
    rows = []

    for request_number in range(1, count + 1):
        row = run_transaction(base_url, client_id, policy)
        row["scenario"] = scenario
        row["role"] = role
        row["request_number"] = request_number
        rows.append(row)

    return rows


def percentile(values, fraction):
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def run_batch(base_url, run_id, scenario, profiles):
    started = time.perf_counter()
    rows = []

    with ThreadPoolExecutor(max_workers=len(profiles)) as pool:
        futures = [
            pool.submit(
                run_client,
                base_url,
                run_id,
                scenario,
                index,
                role,
                policy,
                count,
            )
            for index, (role, policy, count) in enumerate(profiles)
        ]
        for future in futures:
            rows.extend(future.result())

    elapsed = time.perf_counter() - started
    accepted = sum(row["outcome"] == "accepted" for row in rows)
    rejected = sum(row["outcome"] == "rejected" for row in rows)
    challenged = sum(
        row["outcome"] == "challenged_unanswered" for row in rows
    )
    latencies = [row["total_ms"] for row in rows]

    print(
        f"{scenario}: transactions={len(rows)}, "
        f"accepted={accepted}, rejected={rejected}, "
        f"unanswered_challenges={challenged}, "
        f"accepted_per_second={accepted / elapsed:.2f}, "
        f"median_ms={statistics.median(latencies):.2f}, "
        f"p95_ms={percentile(latencies, 0.95):.2f}"
    )

    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True,
                        choices=["rate_limit_only", "pow"])
    parser.add_argument("--scenario", default="all")
    parser.add_argument("--base-url", default="http://localhost:8080")
    parser.add_argument("--requests", type=int, default=12)
    parser.add_argument("--flood-requests", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=5)
    args = parser.parse_args()

    run_id = uuid.uuid4().hex[:8]
    n = args.requests
    flood_n = args.flood_requests
    workers = max(2, args.concurrency)

    scenarios = {
        "normal": [
            ("legitimate", "solve", 5),
        ],
        "burst_ignore": [
            ("bot_ignores_pow", "ignore", n),
        ],
        "burst_invalid": [
            ("bot_sends_invalid_pow", "invalid", n),
        ],
        "burst_solve": [
            ("client_solves_pow", "solve", n),
        ],
        "flood_ignore": [
            ("flood_bot", "ignore", flood_n)
            for _ in range(workers)
        ],
        "mixed": [
            ("legitimate", "solve", n),
        ] + [
            ("flood_bot", "ignore", n)
            for _ in range(workers - 1)
        ],
    }

    selected = list(scenarios) if args.scenario == "all" else [
        args.scenario
    ]
    all_rows = []

    for name in selected:
        if name not in scenarios:
            raise SystemExit(f"Unknown scenario: {name}")
        all_rows.extend(
            run_batch(args.base_url, run_id, name, scenarios[name])
        )

    filename = f"evaluation_{args.mode}_{run_id}.csv"
    fields = [
        "scenario", "role", "client_id", "request_number",
        "outcome", "status", "attempts", "challenges",
        "difficulty", "solve_ms", "generation_ms",
        "verification_ms", "total_ms",
    ]

    with open(filename, "w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"Saved request results to {filename}")


if __name__ == "__main__":
    main()
