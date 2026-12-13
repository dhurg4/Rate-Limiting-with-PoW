import csv
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

manifest = Path("evaluation_manifest_7206c58.csv")
with manifest.open(newline="") as f:
    runs = list(csv.DictReader(f))

latencies = defaultdict(list)
outcomes = defaultdict(Counter)
solve_rows = []

for run in runs:
    key = (run["mode"], run["scenario"], int(run["trial"]))
    with Path(run["csv_file"]).open(newline="") as f:
        for row in csv.DictReader(f):
            latencies[key].append(float(row["total_ms"]))
            outcomes[key][row["outcome"]] += 1

            solve_ms = float(row.get("solve_ms") or 0)
            if run["mode"] == "pow" and solve_ms > 0:
                solve_rows.append({
                    "scenario": run["scenario"],
                    "trial": run["trial"],
                    "commit": run["commit"],
                    "request_number": row["request_number"],
                    "difficulty": row["difficulty"],
                    "solve_ms": row["solve_ms"],
                })

# Plot 1: each line is one trial's request-level transaction-latency CDF.
scenarios = [
    "normal", "burst_ignore", "burst_invalid",
    "burst_solve", "flood_ignore", "mixed",
]
labels = {
    "normal": "Normal",
    "burst_ignore": "Burst: ignores PoW",
    "burst_invalid": "Burst: invalid PoW",
    "burst_solve": "Burst: solves PoW",
    "flood_ignore": "Flood: ignores PoW",
    "mixed": "Mixed clients",
}
mode_colors = {"rate_limit_only": "#2878B5", "pow": "#D9534F"}
trial_styles = {1: "-", 2: "--", 3: ":"}

fig, axes = plt.subplots(2, 3, figsize=(16, 9), sharey=True)
for ax, scenario in zip(axes.flat, scenarios):
    for mode in ("rate_limit_only", "pow"):
        for trial in (1, 2, 3):
            values = sorted(latencies.get((mode, scenario, trial), []))
            if not values:
                continue
            cdf = [(i + 1) / len(values) for i in range(len(values))]
            ax.step(
                values, cdf, where="post",
                color=mode_colors[mode],
                linestyle=trial_styles[trial],
                linewidth=1.6,
            )
    ax.set_title(labels[scenario])
    ax.set_xscale("log")
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("End-to-end transaction time (ms, log scale)")
    ax.grid(True, which="both", alpha=0.25)

axes[0, 0].set_ylabel("Cumulative proportion")
axes[1, 0].set_ylabel("Cumulative proportion")

legend_items = [
    Line2D([0], [0], color=mode_colors["rate_limit_only"],
           label="Rate-limit-only"),
    Line2D([0], [0], color=mode_colors["pow"], label="PoW"),
    Line2D([0], [0], color="gray", linestyle=trial_styles[1],
           label="Trial 1"),
    Line2D([0], [0], color="gray", linestyle=trial_styles[2],
           label="Trial 2"),
    Line2D([0], [0], color="gray", linestyle=trial_styles[3],
           label="Trial 3"),
]
fig.legend(handles=legend_items, loc="upper center", bbox_to_anchor=(0.5,0.94), ncol=5)
fig.suptitle(
    "Transaction-latency CDF by scenario and trial "
    "(three trials per condition)"
)
fig.text(
    0.5, 0.015,
    "Curves show request observations within each trial; "
    "trials, not requests, are the independent runs. "
    "PoW solve time is included in total_ms.",
    ha="center", fontsize=9,
)
fig.tight_layout(rect=(0, 0.05, 1, 0.88))
fig.savefig("latency_cdf_by_trial.png", dpi=200)
plt.close(fig)

# Plot 2: mean request outcomes per trial, shown separately by mode.
outcome_order = ["accepted", "rejected", "challenged_unanswered"]
outcome_labels = {
    "accepted": "Accepted",
    "rejected": "Rejected",
    "challenged_unanswered": "Unanswered challenge",
}
outcome_colors = {
    "accepted": "#4C9F70",
    "rejected": "#C94C4C",
    "challenged_unanswered": "#E3A72F",
}

fig, axes = plt.subplots(1, 2, figsize=(15, 7))
for ax, mode in zip(axes, ("rate_limit_only", "pow")):
    available = [
        scenario for scenario in scenarios
        if any((mode, scenario, trial) in outcomes for trial in (1, 2, 3))
    ]
    y_positions = list(range(len(available)))
    left = [0.0] * len(available)

    for outcome in outcome_order:
        means = []
        for scenario in available:
            trial_counts = [
                outcomes[(mode, scenario, trial)][outcome]
                for trial in (1, 2, 3)
            ]
            means.append(sum(trial_counts) / 3)

        bars = ax.barh(
            y_positions, means, left=left,
            label=outcome_labels[outcome],
            color=outcome_colors[outcome],
        )
        for bar, value in zip(bars, means):
            if value:
                text_color = "black" if outcome == "challenged_unanswered" else "white"
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_y() + bar.get_height() / 2,
                    str(round(value)),
                    ha="center", va="center", color=text_color, fontsize=8,
                )
        left = [a + b for a, b in zip(left, means)]

    ax.set_yticks(y_positions)
    ax.set_yticklabels([labels[s] for s in available])
    ax.invert_yaxis()
    ax.set_title("Rate-limit-only" if mode == "rate_limit_only" else "PoW")
    ax.set_xlabel("Mean requests per trial (n=3)")
    ax.grid(True, axis="x", alpha=0.25)
    ax.legend()

fig.suptitle("Request outcomes by scenario")
fig.tight_layout()
fig.savefig("request_outcomes_by_scenario.png", dpi=200)
plt.close(fig)

# Keep measured PoW work durations in their own CSV.
solve_file = Path("pow_solve_durations.csv")
fields = [
    "scenario", "trial", "commit",
    "request_number", "difficulty", "solve_ms",
]
with solve_file.open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(solve_rows)

print("Saved latency_cdf_by_trial.png")
print("Saved request_outcomes_by_scenario.png")
print(f"Saved {solve_file} ({len(solve_rows)} solve records)")
