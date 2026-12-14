The system is a rate-limiting CAPTCHA based on Proof of Work (PoW).The system consists of five main components which 
is the application, an API request handler, a rate limiter, a PoW challenge engine and a verification module. 

How to use:

1. run sudo docker-compose up --build to build the testbed
2. open http://localhost:8080/ in your local brower to see the test application

## Evaluation

# Adaptive PoW Rate-Limiting Gateway

This prototype places a FastAPI gateway between clients and a protected backend. The gateway tracks requests using a per-client sliding window. It either rejects requests above the threshold or issues an adaptive Proof-of-Work (PoW) challenge.

## Components

- `src/main.py` — gateway, rate-limit and PoW modes, challenge verification
- `src/sliding_window_log.py` — per-client sliding-window request tracking
- `src/pow_challenge.py` — signed challenges and replay protection
- `src/client/pow_worker.js` — browser Worker that solves PoW challenges
- `target/testbed_app.py` — protected backend test application
- `evaluation/evaluation_harness.py` — workload generator and CSV output
- `evaluation/plot_evaluation.py` — evaluation figures and PoW solve-time CSV

Rate-limiter and replay-cache state are stored in gateway memory; this prototype does not use Redis. The replay cache is bounded and expiry-aware. It tracks LRU order, but does not evict unexpired IDs when full: new entries are rejected until expired entries are removed.

## Requirements

- Docker Engine and Docker Compose v2
- Python 3 for the harness and unit tests
- Matplotlib for generating plots

The Docker image installs the gateway dependencies from `requirements.txt`. The evaluation harness and unit tests use Python’s standard library.

## Start the testbed

Run these commands from this directory:

```bash
cd ~/projects/Rate-Limiting-with-PoW/COMP3226_Group3_Prototype
```

The checked-in `docker-compose.yml` sets PoW mode directly and does not pass all evaluation settings. Create a temporary Compose override so you can choose the mode and keep the settings consistent without changing the tracked Compose file:

```bash
PROJECT_ROOT="$PWD"
COMPOSE_OVERRIDE="/tmp/rate-pow-evaluation.override.yml"

cat > "$COMPOSE_OVERRIDE" <<'YAML'
services:
  gateway:
    environment:
      WINDOW_SIZE: "${WINDOW_SIZE:-60}"
      BASE_THRESHOLD: "${BASE_THRESHOLD:-5}"
      PROTECTION_MODE: "${PROTECTION_MODE:-pow}"
      TRUST_CLIENT_KEY: "${TRUST_CLIENT_KEY:-true}"
      HARD_LIMIT_FACTOR: "${HARD_LIMIT_FACTOR:-0}"
      POW_BASE_DIFFICULTY: "${POW_BASE_DIFFICULTY:-15}"
      POW_MAX_DIFFICULTY: "${POW_MAX_DIFFICULTY:-20}"
      HMAC_KEY: "${HMAC_KEY:-super-secret-demo-key}"
YAML
```

Start the testbed in PoW mode:

```bash
sudo env PROTECTION_MODE=pow \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  up -d --build --force-recreate
```

Check the gateway configuration and backend health:

```bash
sudo docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  exec gateway sh -c \
  'env | sort | grep -E "^(PROTECTION_MODE|WINDOW_SIZE|BASE_THRESHOLD|TRUST_CLIENT_KEY|HARD_LIMIT_FACTOR|POW_BASE_DIFFICULTY|POW_MAX_DIFFICULTY)="'

curl -i http://localhost:8080/api/health
```

Open <http://localhost:8080/> to use the browser test page.

### Browser Worker path

The Worker file is served from `/static/pow_worker.js`. In `src/client/index.html`, the Worker should be created with:

```javascript
new Worker("/static/pow_worker.js")
```

Check that the file is reachable after starting the gateway:

```bash
curl -I http://localhost:8080/static/pow_worker.js
```

The browser page’s **Send Burst** button sends requests sequentially. Use the Python harness below for concurrent-client workloads.

## Switch protection modes

Use the same settings in both modes. Recreate the gateway when changing modes:

```bash
# Start rate-limit-only mode.
sudo env PROTECTION_MODE=rate_limit_only \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  up -d --force-recreate gateway

# Confirm the mode and settings.
sudo docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  exec gateway sh -c \
  'env | sort | grep -E "^(PROTECTION_MODE|WINDOW_SIZE|BASE_THRESHOLD|TRUST_CLIENT_KEY|HARD_LIMIT_FACTOR|POW_BASE_DIFFICULTY|POW_MAX_DIFFICULTY)="'

# Switch to PoW mode.
sudo env PROTECTION_MODE=pow \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  up -d --force-recreate gateway
```

A gateway restart clears its in-memory request state:

```bash
sudo docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  restart gateway

until curl -fsS http://localhost:8080/api/health >/dev/null 2>&1; do
  sleep 0.2
done
```

## Evaluation configuration and workloads

Both modes use:

| Setting | Value |
|---|---:|
| Sliding window | 60 seconds |
| Request threshold | 5 |
| PoW difficulty | 15–20 bits |
| `HARD_LIMIT_FACTOR` | `0` |
| `TRUST_CLIENT_KEY` | `true` |

`TRUST_CLIENT_KEY=true` lets the harness represent different clients using client-provided keys. This is a testbed setting; the key is not a secure identity because a client can choose it.

The harness runs the following conditions:

| Mode | Scenario | Requests |
|---|---|---:|
| Rate-limit-only | Normal | 5 |
| Rate-limit-only | Burst without proof (`burst_ignore`) | 12 |
| Rate-limit-only | Flood without proof | 300 |
| Rate-limit-only | Mixed ordinary and bot clients | 60 |
| PoW | Normal | 5 |
| PoW | Burst ignoring PoW | 12 |
| PoW | Burst with invalid proofs | 12 |
| PoW | Burst solving PoW | 12 |
| PoW | Flood ignoring PoW | 300 |
| PoW | Mixed ordinary and bot clients | 60 |

The flood workload uses five concurrent client profiles, each sending 60 requests sequentially. It represents 300 requests across concurrent clients, not 300 simultaneous requests. The mixed workload uses one ordinary client alongside four bot profiles.

Each condition uses three independent trials. The gateway is restarted before each trial to reset its in-memory request state.

## Run the complete three-trial matrix

Run this block in Bash from the prototype directory. It creates one CSV per trial, a manifest mapping each CSV to its mode, scenario, trial and commit, and a log of harness summaries.

```bash
# Stop if a command fails or a variable is unset.
set -euo pipefail

# Save the project and results paths.
PROJECT_ROOT="$PWD"
RESULTS_DIR="$PROJECT_ROOT/evaluation/results"
COMPOSE_OVERRIDE="/tmp/rate-pow-evaluation.override.yml"
mkdir -p "$RESULTS_DIR"

# Record the tested commit and create unique evidence filenames.
EVAL_COMMIT="$(git rev-parse --short HEAD)"
RUN_TAG="$(date -u +%Y%m%dT%H%M%SZ)"
MANIFEST="$RESULTS_DIR/evaluation_manifest_${EVAL_COMMIT}_${RUN_TAG}.csv"
RUN_LOG="$RESULTS_DIR/evaluation_runs_${EVAL_COMMIT}_${RUN_TAG}.log"

# Start the manifest.
printf '%s\n' \
  'mode,scenario,trial,commit,window_seconds,threshold,pow_base,pow_max,hard_limit_factor,trust_client_key,csv_file' \
  > "$MANIFEST"

# Save harness CSVs in the results directory.
cd "$RESULTS_DIR"

# Run one scenario three times, resetting gateway state before each trial.
run_three() {
  local mode="$1"
  local scenario="$2"
  local trial
  local output
  local csv_file

  for trial in 1 2 3; do
    echo "mode=$mode scenario=$scenario trial=$trial commit=$EVAL_COMMIT"

    # Restart the gateway to clear its in-memory request window.
    sudo env PROTECTION_MODE="$mode" \
      WINDOW_SIZE=60 BASE_THRESHOLD=5 \
      TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
      POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
      docker compose \
      -f "$PROJECT_ROOT/docker-compose.yml" \
      -f "$COMPOSE_OVERRIDE" \
      restart gateway

    # Wait until the gateway responds before starting the trial.
    until curl -fsS http://localhost:8080/api/health >/dev/null 2>&1; do
      sleep 0.2
    done

    # Run the requested workload. Its CSV is written to the current directory.
    output="$(python3 "$PROJECT_ROOT/evaluation/evaluation_harness.py" \
      --mode "$mode" \
      --scenario "$scenario" \
      --requests 12 \
      --flood-requests 60 \
      --concurrency 5)" || {
        printf '%s\n' "$output" | tee -a "$RUN_LOG"
        return 1
      }

    # Save the trial summary and generated CSV filename in the run log.
    printf '%s\n' "$output" | tee -a "$RUN_LOG"

    # Read the generated CSV filename from the harness output.
    csv_file="$(printf '%s\n' "$output" |
      sed -n 's/^Saved request results to //p' | tail -n 1)"

    if [ -z "$csv_file" ]; then
      echo "Could not find the CSV filename in the harness output."
      return 1
    fi

    # Map the CSV to its mode, scenario, trial, commit, and configuration.
    printf '%s,%s,%s,%s,60,5,15,20,0,true,%s\n' \
      "$mode" "$scenario" "$trial" "$EVAL_COMMIT" "$csv_file" \
      >> "$MANIFEST"
  done
}

# Start rate-limit-only mode with the shared settings.
sudo env PROTECTION_MODE=rate_limit_only \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  up -d --build --force-recreate gateway

# Confirm the running configuration before testing.
sudo docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  exec gateway sh -c \
  'env | sort | grep -E "^(PROTECTION_MODE|WINDOW_SIZE|BASE_THRESHOLD|TRUST_CLIENT_KEY|HARD_LIMIT_FACTOR|POW_BASE_DIFFICULTY|POW_MAX_DIFFICULTY)="'

# Run three rate-limit-only trials for each condition.
run_three rate_limit_only normal
run_three rate_limit_only burst_ignore
run_three rate_limit_only flood_ignore
run_three rate_limit_only mixed

# Switch to PoW mode using the same settings.
sudo env PROTECTION_MODE=pow \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  up -d --force-recreate gateway

# Confirm the running configuration before testing.
sudo docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  exec gateway sh -c \
  'env | sort | grep -E "^(PROTECTION_MODE|WINDOW_SIZE|BASE_THRESHOLD|TRUST_CLIENT_KEY|HARD_LIMIT_FACTOR|POW_BASE_DIFFICULTY|POW_MAX_DIFFICULTY)="'

# Run three PoW trials for each condition.
run_three pow normal
run_three pow burst_ignore
run_three pow burst_invalid
run_three pow burst_solve
run_three pow flood_ignore
run_three pow mixed

# Show the manifest and run-log locations.
echo "Manifest: $MANIFEST"
echo "Run log:  $RUN_LOG"

# The manifest should contain one header plus 30 trial rows.
wc -l "$MANIFEST"
```

The harness defaults to `http://localhost:8080`. It defines `normal` as five requests; the other scenarios use `--requests 12` or `--flood-requests 60`, as appropriate.

## Recorded harness outcomes

The following outcomes were recorded at commit `7206c58`:

| Mode | Scenario | Outcome per trial |
|---|---|---|
| Rate-limit-only | Normal | 5 accepted |
| Rate-limit-only | Burst without proof | 5 accepted, 7 rejected |
| Rate-limit-only | Flood without proof | 25 accepted, 275 rejected |
| Rate-limit-only | Mixed clients | 25 accepted, 35 rejected |
| PoW | Normal | 5 accepted |
| PoW | Burst ignoring PoW | 5 accepted, 7 unanswered challenges |
| PoW | Burst with invalid proofs | 5 accepted, 7 rejected |
| PoW | Burst solving PoW | 12 accepted |
| PoW | Flood ignoring PoW | 25 accepted, 275 unanswered challenges |
| PoW | Mixed clients | 32 accepted, 28 unanswered challenges |

In the mixed workload, the ordinary client completed 5/12 requests in rate-limit-only mode and 12/12 with PoW. PoW is a work gate, not a bot classifier: a client that solves a challenge may be accepted, which does not by itself mean the mechanism failed.

The recorded latency summaries are:

| Mode | Scenario | Median of trial medians (range), ms | Median of trial P95s (range), ms |
|---|---|---:|---:|
| Rate-limit-only | Normal | 60.14 (59.65–60.45) | 67.32 (64.62–71.52) |
| Rate-limit-only | Burst | 2.05 (1.48–2.12) | 65.69 (65.38–67.07) |
| Rate-limit-only | Flood | 1.28 (1.26–1.30) | 79.35 (79.16–79.54) |
| Rate-limit-only | Mixed | 1.87 (1.80–2.25) | 86.16 (85.86–87.23) |
| PoW | Normal | 61.49 (58.47–62.78) | 66.66 (62.82–69.19) |
| PoW | Burst ignoring PoW | 1.80 (1.55–2.32) | 64.02 (63.35–67.63) |
| PoW | Burst with invalid proofs | 2.92 (2.51–3.40) | 64.90 (63.64–65.89) |
| PoW | Burst solving PoW | 68.58 (65.55–78.93) | 160.21 (159.26–197.39) |
| PoW | Flood ignoring PoW | 1.40 (1.36–1.42) | 79.95 (78.79–80.05) |
| PoW | Mixed | 66.64 (65.27–74.62) | 88.37 (87.72–91.61) |

Each summary uses the three trials as the independent runs; requests within a trial are not treated as independent runs. For each trial, latency summaries were computed from its request observations.

## Unit tests

Run the gateway unit tests from the prototype directory:

```bash
# Record the code version associated with this test run.
git rev-parse --short HEAD

# Run all gateway tests using a test-only HMAC key.
cd src
HMAC_KEY=test-only-key python3 -m unittest discover \
  -s . -p 'test_*.py' -v
cd "$PROJECT_ROOT"
```

The 16-test result recorded in the evaluation artifacts was collected at commit `7206c58`. Rerun the tests at the final submitted commit and record that hash if the code has changed since then.

## Generate plots and PoW solve-time data

Install Matplotlib if it is not available in the Python environment:

```bash
python3 -m pip install matplotlib
```

The checked-in plotting script uses `evaluation_manifest_7206c58.csv`. To regenerate figures for those saved results:

```bash
cd "$PROJECT_ROOT/evaluation/results"
python3 ../plot_evaluation.py
```

For a new run, use the new manifest created above. This command makes a temporary copy of the plotting script with the new manifest filename; it does not edit the tracked plotting script:

```bash
# Return to the prototype directory to make the manifest filename available.
cd "$PROJECT_ROOT"

# Copy the plot script and substitute the manifest for the current run.
MANIFEST_NAME="$(basename "$MANIFEST")"
sed "s/evaluation_manifest_7206c58.csv/$MANIFEST_NAME/" \
  "$PROJECT_ROOT/evaluation/plot_evaluation.py" \
  > "$RESULTS_DIR/plot_evaluation_${RUN_TAG}.py"

# Generate the plots and separate PoW solve-time CSV in the results directory.
cd "$RESULTS_DIR"
python3 "plot_evaluation_${RUN_TAG}.py"
```

The plotting script generates:

- `latency_cdf_by_trial.png`
- `request_outcomes_by_scenario.png`
- `pow_solve_durations.csv`

The latency CDF shows request-level observations within each trial. Its end-to-end transaction time includes PoW solving for solved requests. PoW solve durations are also written separately to `pow_solve_durations.csv`.

## Browser resource measurements

Firefox `about:processes` CPU and memory readings were recorded manually for the localhost page process before and during browser tests. These are browser page-process readings, not Worker-only or gateway measurements. The browser’s burst button is sequential; concurrent-client flood results come from the Python harness.

## Stop the testbed

```bash
sudo docker compose \
  -f "$PROJECT_ROOT/docker-compose.yml" \
  -f "$COMPOSE_OVERRIDE" \
  down
```
