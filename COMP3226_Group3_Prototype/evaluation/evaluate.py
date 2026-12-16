"""Outputs
  timing_summary.csv / .md   challenge generation, verification and solve times
  outcome_table.csv / .md    request outcomes per mode, scenario and role
  admission_matrix.csv / .md legitimate-vs-bot admitted/not-admitted table
  sweep_summary.csv / .md    difficulty sweep with a solving attacker
  sweep_throughput.(pdf|svg|png)   (only if results/sweep/ exists)"""


import argparse
import csv
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEGIT_ROLES = {"legitimate", "client_solves_pow"}
OUTCOMES = ["accepted", "rejected", "challenged_unanswered", "other"]


def percentile(values, fraction):
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def summarise(values):
    if not values:
        return {"n": 0, "median": 0.0, "p95": 0.0, "max": 0.0}
    return {
        "n": len(values),
        "median": statistics.median(values),
        "p95": percentile(values, 0.95),
        "max": max(values),
    }


def write_csv(path, fields, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_md(path, title, note, header, rows):
    lines = [f"# {title}", "", note, "", "| " + " | ".join(header) + " |",
             "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    path.write_text("\n".join(lines) + "\n")


def load_runs(results):
    manifests = sorted(results.glob("evaluation_manifest_*.csv"))
    if not manifests:
        sys.exit(f"No evaluation_manifest_*.csv found in {results}")
    if len(manifests) > 1:
        print(f"Several manifests found; using {manifests[-1].name}")
    with manifests[-1].open(newline="") as f:
        runs = list(csv.DictReader(f))

    loaded = []
    for run in runs:
        path = results / Path(run["csv_file"]).name
        with path.open(newline="") as f:
            loaded.append((run, list(csv.DictReader(f))))
    return manifests[-1].name, loaded


def timing_tables(loaded, out):
    generation, verification = [], []
    solve_by_difficulty = defaultdict(list)

    for run, rows in loaded:
        if run["mode"] != "pow":
            continue
        for row in rows:
            challenges = int(row["challenges"] or 0)
            gen = float(row["generation_ms"] or 0)
            ver = float(row["verification_ms"] or 0)
            solve = float(row["solve_ms"] or 0)
            if challenges and gen > 0:
                generation.append(gen / challenges)
            if ver > 0:
                verification.append(ver)
            if solve > 0 and row["difficulty"]:
                solve_by_difficulty[int(row["difficulty"])].append(solve)

    table = [("Challenge generation (gateway)", "", generation),
             ("Proof verification (gateway)", "", verification)]
    table += [("Solve time (harness Python solver)", f"D={d}", v)
              for d, v in sorted(solve_by_difficulty.items())]

    csv_rows, md_rows = [], []
    for operation, difficulty, values in table:
        s = summarise(values)
        csv_rows.append({
            "operation": operation, "difficulty": difficulty, "n": s["n"],
            "median_ms": round(s["median"], 4), "p95_ms": round(s["p95"], 4),
            "max_ms": round(s["max"], 4),
        })
        md_rows.append([operation, difficulty or "-", s["n"],
                        f"{s['median']:.3f}", f"{s['p95']:.3f}",
                        f"{s['max']:.3f}"])

    write_csv(out / "timing_summary.csv",
              ["operation", "difficulty", "n", "median_ms", "p95_ms",
               "max_ms"], csv_rows)
    write_md(out / "timing_summary.md", "Timing summary (PoW runs)",
             "Generation and verification are measured inside the gateway. "
             "Solve times come from the harness's Python solver, not a "
             "browser. Values are per transaction.",
             ["Operation", "Difficulty", "n", "Median (ms)", "p95 (ms)",
              "Max (ms)"], md_rows)
    return md_rows


def outcome_tables(loaded, out):
    counts = defaultdict(Counter)   # (mode, scenario, role) -> outcome counts
    trials = defaultdict(set)

    for run, rows in loaded:
        for row in rows:
            key = (run["mode"], run["scenario"], row["role"])
            outcome = row["outcome"] if row["outcome"] in OUTCOMES[:3] \
                else "other"
            counts[key][outcome] += 1
            trials[key].add(run["trial"])

    csv_rows, md_rows = [], []
    for key in sorted(counts):
        c = counts[key]
        total = sum(c.values())
        record = {
            "mode": key[0], "scenario": key[1], "role": key[2],
            "trials": len(trials[key]), "requests": total,
            **{o: c[o] for o in OUTCOMES},
            "accepted_pct": round(100 * c["accepted"] / total, 1),
        }
        csv_rows.append(record)
        md_rows.append([key[0], key[1], key[2], len(trials[key]), total]
                       + [c[o] for o in OUTCOMES]
                       + [f"{record['accepted_pct']}%"])

    fields = ["mode", "scenario", "role", "trials", "requests"] + OUTCOMES \
        + ["accepted_pct"]
    write_csv(out / "outcome_table.csv", fields, csv_rows)
    write_md(out / "outcome_table.md",
             "Request outcomes by mode, scenario and role",
             "Counts are summed over all trials in the manifest.",
             ["Mode", "Scenario", "Role", "Trials", "Requests", "Accepted",
              "Rejected", "Unanswered challenge", "Other", "Accepted %"],
             md_rows)

    # 2x2 admission matrix for the mixed scenario.
    matrix_csv, matrix_md = [], []
    for mode in ("rate_limit_only", "pow"):
        cell = Counter()
        for (m, scenario, role), c in counts.items():
            if m != mode or scenario != "mixed":
                continue
            who = "legitimate" if role in LEGIT_ROLES else "bot"
            cell[(who, "admitted")] += c["accepted"]
            cell[(who, "not_admitted")] += sum(c.values()) - c["accepted"]
        if not cell:
            continue
        for who in ("legitimate", "bot"):
            admitted = cell[(who, "admitted")]
            blocked = cell[(who, "not_admitted")]
            total = admitted + blocked
            matrix_csv.append({
                "mode": mode, "client_type": who, "admitted": admitted,
                "not_admitted": blocked,
                "admitted_pct": round(100 * admitted / total, 1)
                if total else 0.0,
            })
            matrix_md.append([mode, who, admitted, blocked,
                              f"{100 * admitted / total:.1f}%"
                              if total else "-"])

    write_csv(out / "admission_matrix.csv",
              ["mode", "client_type", "admitted", "not_admitted",
               "admitted_pct"], matrix_csv)
    write_md(out / "admission_matrix.md",
             "Admission matrix, mixed scenario",
             "PoW is a work gate, not a classifier. Bots that ignore "
             "challenges are admitted only while inside the free threshold. "
             "Requests admitted within the threshold count as admitted.",
             ["Mode", "Client type", "Admitted", "Not admitted",
              "Admitted %"], matrix_md)
    return md_rows, matrix_md


def sweep_run_stats(rows):
    """Per-bot accepted-requests-per-second rates for ONE run (one CSV file)."""
    rates = []
    for bot in sorted({r["bot_id"] for r in rows}):
        bot_rows = [r for r in rows if r["bot_id"] == bot]
        elapsed = max(float(r["t_end_s"]) for r in bot_rows)
        # Only requests that had to solve a challenge count: the first
        # BASE_THRESHOLD requests of each run pass free and would inflate the
        # rate, most of all at high difficulty where few requests complete.
        gated = sum(r["outcome"] == "accepted"
                    and int(r["challenges"] or 0) > 0 for r in bot_rows)
        rates.append(gated / elapsed if elapsed else 0.0)
    return rates


def sweep_tables(results, out):
    files = sorted((results / "sweep").glob("sweep_requests_*.csv"))
    if not files:
        print("No results/sweep/ data found; skipping the sweep summary.")
        return None

    # Rates are computed per run (per file) and then averaged. Runs must not
    # be merged before rating: every run names its bots bot0, bot1, ..., so
    # merging would add up the accepted requests of several runs but divide
    # by the duration of only one.
    runs_by_label = defaultdict(list)
    run_records = []
    for path in files:
        with path.open(newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            continue
        label = int(rows[0]["difficulty_label"])
        rates = sweep_run_stats(rows)
        solves = [float(r["solve_ms"]) for r in rows
                  if float(r["solve_ms"] or 0) > 0]
        runs_by_label[label].append((rows, rates))
        run_records.append({
            "difficulty": label,
            "run_id": path.stem.split("_")[-1],
            "solver": rows[0]["solver"],
            "bots": len(rates),
            "transactions": len(rows),
            "free": sum(int(r["challenges"] or 0) == 0 for r in rows),
            "accepted": sum(r["outcome"] == "accepted" for r in rows),
            "accepted_per_s_per_bot": round(statistics.mean(rates), 3),
            "median_solve_ms": round(statistics.median(solves), 2)
            if solves else 0.0,
            "file": path.name,
        })

    run_records.sort(key=lambda r: (r["difficulty"], r["file"]))
    write_csv(out / "sweep_runs.csv", list(run_records[0]), run_records)
    write_md(out / "sweep_runs.md", "Difficulty sweep, one row per run",
             "Use this table to spot a run that disagrees with the others "
             "at the same difficulty.",
             ["Difficulty", "Run", "Solver", "Bots", "Transactions",
              "Free (no challenge)", "Accepted", "PoW-gated accepted/s per bot",
              "Median solve (ms)", "File"],
             [list(r.values()) for r in run_records])

    summary = []
    for label in sorted(runs_by_label):
        runs = runs_by_label[label]
        rows = [r for run_rows, _ in runs for r in run_rows]
        solves = [float(r["solve_ms"]) for r in rows
                  if float(r["solve_ms"] or 0) > 0]
        totals = [float(r["total_ms"]) for r in rows
                  if int(r["challenges"] or 0) > 0]
        s = summarise(solves)
        summary.append({
            "difficulty": label,
            "runs": len(runs),
            "bots_per_run": round(statistics.mean(len(rt) for _, rt in runs), 1),
            "transactions": len(rows),
            "free": sum(int(r["challenges"] or 0) == 0 for r in rows),
            "accepted": sum(r["outcome"] == "accepted" for r in rows),
            "solve_timeouts": sum(r["outcome"] == "solve_timeout"
                                  for r in rows),
            "accepted_per_s_per_bot": round(
                statistics.mean(statistics.mean(rt) for _, rt in runs), 3),
            "per_bot_min_over_runs": round(
                min(statistics.mean(rt) for _, rt in runs), 3),
            "per_bot_max_over_runs": round(
                max(statistics.mean(rt) for _, rt in runs), 3),
            "accepted_per_s_total": round(
                statistics.mean(sum(rt) for _, rt in runs), 3),
            "median_solve_ms": round(s["median"], 2),
            "p95_solve_ms": round(s["p95"], 2),
            "median_total_ms": round(statistics.median(totals), 2),
        })

    fields = list(summary[0])
    write_csv(out / "sweep_summary.csv", fields, summary)
    write_md(out / "sweep_summary.md",
             "Difficulty sweep with a solving attacker",
             "Each row is one fixed difficulty, pooled over its runs. "
             "Throughput is PoW-gated accepted requests per second (the "
             "free requests inside the threshold are excluded), computed per "
             "run and then averaged over the runs. Solve and total times "
             "are pooled over the challenged transactions.",
             ["Difficulty (bits)", "Runs", "Bots per run", "Transactions",
              "Free (no challenge)", "Accepted", "Solve timeouts",
              "PoW-gated accepted/s per bot",
              "Min over runs", "Max over runs", "Accepted/s total",
              "Median solve (ms)", "p95 solve (ms)", "Median total (ms)"],
             [list(r.values()) for r in summary])

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping the sweep plot.")
        return summary

    xs = [r["difficulty"] for r in summary]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.2))

    rates = [r["accepted_per_s_per_bot"] for r in summary]
    below = [max(0.0, r["accepted_per_s_per_bot"] - r["per_bot_min_over_runs"])
             for r in summary]
    above = [max(0.0, r["per_bot_max_over_runs"] - r["accepted_per_s_per_bot"])
             for r in summary]
    left.errorbar(xs, rates, yerr=[below, above], fmt="o-", capsize=3,
                  color="#D9534F",
                  label="Measured (mean; bars: min to max over runs)")
    if rates and rates[-1] > 0:
        # At low difficulty throughput is limited by request latency, not by
        # solving, so anchor the "halves per extra bit" line at the hardest
        # point, where solving dominates.
        tail = xs[-4:]
        ideal = [rates[-1] * 2 ** (xs[-1] - x) for x in tail]
        left.plot(tail, ideal, "--", color="gray",
                  label="Halves per extra bit (anchored at highest D)")
    left.set_yscale("log")
    left.set_xlabel("Fixed PoW difficulty (leading zero bits)")
    left.set_ylabel("PoW-gated accepted requests per second per bot")
    left.set_title("Solving-attacker throughput")
    left.grid(True, which="both", alpha=0.25)
    left.legend(fontsize=8)

    right.plot(xs, [r["median_solve_ms"] for r in summary], "o-",
               color="#2878B5", label="Median")
    right.plot(xs, [r["p95_solve_ms"] for r in summary], "s--",
               color="#2878B5", alpha=0.6, label="p95")
    right.set_yscale("log")
    right.set_xlabel("Fixed PoW difficulty (leading zero bits)")
    right.set_ylabel("Solve time (ms)")
    right.set_title("Cost of one solved challenge")
    right.grid(True, which="both", alpha=0.25)
    right.legend(fontsize=8)

    fig.tight_layout()
    for ext in ("pdf", "svg"):
        fig.savefig(out / f"sweep_throughput.{ext}")
    fig.savefig(out / "sweep_throughput.png", dpi=300)
    plt.close(fig)
    return summary


def print_table(title, header, rows):
    print(f"\n{title}")
    print(" | ".join(header))
    for row in rows:
        print(" | ".join(str(c) for c in row))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--results", type=Path, default=HERE / "results")
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: <results>/analysis)")
    args = parser.parse_args()

    out = args.out or args.results / "analysis"
    out.mkdir(parents=True, exist_ok=True)

    manifest, loaded = load_runs(args.results)
    print(f"Read {len(loaded)} runs from {manifest}")

    timing = timing_tables(loaded, out)
    print_table("Timing summary", ["Operation", "Difficulty", "n",
                                   "Median ms", "p95 ms", "Max ms"], timing)
    _, matrix = outcome_tables(loaded, out)
    print_table("Admission matrix (mixed scenario)",
                ["Mode", "Client", "Admitted", "Not admitted", "Admitted %"],
                matrix)
    sweep = sweep_tables(args.results, out)
    if sweep:
        print_table("Difficulty sweep", list(sweep[0]),
                    [list(r.values()) for r in sweep])
    print(f"\nWrote analysis files to {out}")


if __name__ == "__main__":
    main()
