"""
Solving attacker for the difficulty sweep.

Unlike the harness bots, which ignore challenges or send invalid proofs, this
attacker does the work: each bot sends a request, solves the challenge it is
given, retries with the proof, and repeats until the time is up. It measures
how many requests per second an attacker that pays the PoW cost can push
through at one fixed difficulty. """


import argparse
import base64
import csv
import hashlib
import json
import statistics
import sys
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluation_harness as harness  # noqa: E402  (reuse protocol helpers)

FIELDS = [
    "difficulty_label", "solver", "bot_id", "seq", "t_start_s", "t_end_s",
    "outcome", "status", "attempts", "challenges", "challenge_difficulty",
    "solve_ms", "generation_ms", "verification_ms", "total_ms",
]


def solve_fast(challenge):
    """SHA-256(salt + decimal nonce) with >= difficulty leading zero bits.

    Hashes the salt once and copies the state for each nonce, and compares
    the first 8 digest bytes as an integer instead of counting bits.
    """
    started = time.perf_counter()
    difficulty = int(challenge["difficulty"])
    limit = 1 << (64 - difficulty)          # valid for difficulty <= 64
    expires = challenge["expires"]
    base = hashlib.sha256(challenge["salt"].encode())
    from_bytes = int.from_bytes
    nonce = 0

    while True:
        if nonce & 0xFFF == 0 and time.time() >= expires:
            raise TimeoutError("Challenge expired before it was solved")
        h = base.copy()
        h.update(str(nonce).encode())
        if from_bytes(h.digest()[:8], "big") < limit:
            return nonce, (time.perf_counter() - started) * 1000
        nonce += 1


SOLVERS = {"fast": solve_fast, "naive": harness.solve}


def transaction(base_url, client_id, solver):
    started = time.perf_counter()
    attempts = challenges = 0
    solve_ms = generation_ms = verification_ms = 0.0
    difficulty = ""
    timed_out = False

    status, payload, headers = harness.post_login(base_url, client_id)
    attempts += 1

    while status == 429 and payload.get("challenge"):
        challenge = payload["challenge"]
        challenges += 1
        difficulty = challenge.get("difficulty", "")
        generation_ms += harness.header_ms(
            headers, "X-PoW-Challenge-Generation-Ms")

        try:
            nonce, elapsed = solver(challenge)
        except TimeoutError:
            timed_out = True
            break
        solve_ms += elapsed

        encoded = base64.b64encode(json.dumps(challenge).encode()).decode()
        status, payload, headers = harness.post_login(
            base_url, client_id,
            {"X-PoW-Challenge": encoded, "X-PoW-Nonce": str(nonce)})
        attempts += 1
        verification_ms += harness.header_ms(
            headers, "X-PoW-Verification-Ms")
        if attempts >= 5:
            break

    if status == 200:
        outcome = "accepted"
    elif timed_out:
        outcome = "solve_timeout"
    elif status == 429 and payload.get("challenge"):
        outcome = "challenged_unanswered"
    elif status in (400, 403, 429):
        outcome = "rejected"
    else:
        outcome = "other"

    return {
        "outcome": outcome, "status": status, "attempts": attempts,
        "challenges": challenges, "challenge_difficulty": difficulty,
        "solve_ms": round(solve_ms, 3),
        "generation_ms": round(generation_ms, 3),
        "verification_ms": round(verification_ms, 3),
        "total_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def run_bot(task):
    base_url, label, bot_id, run_id, duration, solver_name, t0 = task
    solver = SOLVERS[solver_name]
    client_id = f"sweep-{run_id}-d{label}-{bot_id}"
    rows, seq, errors = [], 0, 0

    while time.time() < t0 + duration:
        seq += 1
        t_start = time.time() - t0
        try:
            row = transaction(base_url, client_id, solver)
            errors = 0
        except Exception as exc:                      # network failure
            errors += 1
            if errors >= 20:
                raise SystemExit(f"Gateway unreachable: {exc}")
            time.sleep(0.5)
            continue
        row.update({
            "difficulty_label": label, "solver": solver_name,
            "bot_id": bot_id, "seq": seq,
            "t_start_s": round(t_start, 3),
            "t_end_s": round(time.time() - t0, 3),
        })
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", type=int, required=True,
                        help="fixed difficulty the gateway is running at")
    parser.add_argument("--duration", type=float, default=30,
                        help="seconds each bot keeps sending (default 30)")
    parser.add_argument("--bots", type=int, default=1,
                        help="parallel bot processes (default 1)")
    parser.add_argument("--solver", choices=sorted(SOLVERS), default="fast")
    parser.add_argument("--base-url", default="http://localhost:8080")
    parser.add_argument("--out", type=Path,
                        default=HERE / "results" / "sweep")
    args = parser.parse_args()

    run_id = uuid.uuid4().hex[:8]
    t0 = time.time()
    tasks = [(args.base_url, args.label, f"bot{i}", run_id, args.duration,
              args.solver, t0) for i in range(args.bots)]

    with ProcessPoolExecutor(max_workers=args.bots) as pool:
        rows = [row for bot_rows in pool.map(run_bot, tasks)
                for row in bot_rows]

    seen = {int(r["challenge_difficulty"]) for r in rows
            if r["challenge_difficulty"] != ""}
    if not seen:
        sys.exit("ERROR: no challenges received. Is the gateway running in "
                 "PoW mode? No file written.")
    if seen != {args.label}:
        sys.exit(f"ERROR: gateway issued difficulties {sorted(seen)} but "
                 f"--label is {args.label}. Set POW_BASE_DIFFICULTY and "
                 "POW_MAX_DIFFICULTY to the label. No file written.")

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"sweep_requests_d{args.label}_{run_id}.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    accepted = sum(r["outcome"] == "accepted" for r in rows)
    solves = [float(r["solve_ms"]) for r in rows if float(r["solve_ms"]) > 0]
    elapsed = max(float(r["t_end_s"]) for r in rows)
    print(f"D={args.label} solver={args.solver} bots={args.bots}: "
          f"transactions={len(rows)} accepted={accepted} "
          f"accepted_per_s_total={accepted / elapsed:.2f} "
          f"median_solve_ms={statistics.median(solves):.1f}")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
