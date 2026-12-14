The system is a rate-limiting CAPTCHA based on Proof of Work (PoW).The system consists of five main components which 
is the application, an API request handler, a rate limiter, a PoW challenge engine and a verification module. 

How to use:

1. run sudo docker-compose up --build to build the testbed
2. open http://localhost:8080/ in your local brower to see the test application

## Evaluation

### Test configuration

Both gateway modes used the following settings:

| Setting | Value |
|---|---:|
| Sliding-window duration | 60 seconds |
| Request threshold | 5 requests |
| PoW difficulty range | 15–20 bits |
| `HARD_LIMIT_FACTOR` | `0` |
| `TRUST_CLIENT_KEY` | `true` |

`TRUST_CLIENT_KEY=true` lets the harness and browser use separate client IDs. This is a testbed setting because clients can choose their own keys.

The gateway stores rate-limiter and replay-cache state in its own memory. The gateway was restarted between trials to reset the request window. Each condition was run in three separate trials.

### Workloads

The harness ran these conditions:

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

The flood workload used five concurrent client profiles, each sending 60 requests sequentially. It therefore represents 300 requests across concurrent clients, not 300 simultaneous requests. The mixed workload ran one ordinary client alongside four bot profiles.

### Prepare the Compose settings

The commands below require `docker-compose.yml` to pass the settings into the gateway using variable interpolation. The gateway environment section should include:

```yaml
      - TARGET_URL=http://backend:8000
      - WINDOW_SIZE=${WINDOW_SIZE:-60}
      - BASE_THRESHOLD=${BASE_THRESHOLD:-5}
      - PROTECTION_MODE=${PROTECTION_MODE:-pow}
      - TRUST_CLIENT_KEY=${TRUST_CLIENT_KEY:-true}
      - HARD_LIMIT_FACTOR=${HARD_LIMIT_FACTOR:-0}
      - POW_BASE_DIFFICULTY=${POW_BASE_DIFFICULTY:-15}
      - POW_MAX_DIFFICULTY=${POW_MAX_DIFFICULTY:-20}
      - HMAC_KEY=${HMAC_KEY:-super-secret-demo-key}
```

### Run the evaluation matrix

Run the following commands from `COMP3226_Group3_Prototype`. The commands save each trial’s CSV in `evaluation/results`, record its commit and configuration in a manifest, and save the harness output in a log.

```bash
# Save the project and results paths for the commands below.
PROJECT_ROOT="$PWD"
RESULTS_DIR="$PROJECT_ROOT/evaluation/results"
mkdir -p "$RESULTS_DIR"

# Record the current code commit and create unique manifest and log names.
EVAL_COMMIT="$(git rev-parse --short HEAD)"
RUN_TAG="$(date -u +%Y%m%dT%H%M%SZ)"
MANIFEST="$RESULTS_DIR/evaluation_manifest_${EVAL_COMMIT}_${RUN_TAG}.csv"
RUN_LOG="$RESULTS_DIR/evaluation_runs_${EVAL_COMMIT}_${RUN_TAG}.log"

# Start a manifest with one row per trial.
printf '%s\n' \
  'mode,scenario,trial,commit,window_seconds,threshold,pow_base,pow_max,hard_limit_factor,trust_client_key,csv_file' \
  > "$MANIFEST"

# Run one scenario three times, restarting the gateway before every trial.
run_three() {
  local mode="$1"
  local scenario="$2"
  local trial
  local output
  local csv_file

  for trial in 1 2 3; do
    echo "mode=$mode scenario=$scenario trial=$trial commit=$EVAL_COMMIT"

    # Restarting clears the gateway's in-memory request state.
    sudo docker compose -f "$PROJECT_ROOT/docker-compose.yml" restart gateway

    # Wait until the gateway is ready before starting the trial.
    until curl -fsS http://localhost:8080/api/health >/dev/null 2>&1; do
      sleep 0.2
    done

    # Run the scenario. The harness writes its CSV in the current directory.
    output="$(python3 "$PROJECT_ROOT/evaluation/evaluation_harness.py" \
      --mode "$mode" \
      --scenario "$scenario" \
      --requests 12 \
      --flood-requests 60 \
      --concurrency 5)" || return 1

    # Keep the summary and the CSV filename in the run log.
    printf '%s\n' "$output" | tee -a "$RUN_LOG"

    # Extract the CSV filename printed by the harness.
    csv_file="$(printf '%s\n' "$output" |
      sed -n 's/^Saved request results to //p' | tail -n 1)"

    if [ -z "$csv_file" ]; then
      echo "Could not find the generated CSV filename."
      return 1
    fi

    # Record the trial and shared configuration in the manifest.
    printf '%s,%s,%s,%s,60,5,15,20,0,true,%s\n' \
      "$mode" "$scenario" "$trial" "$EVAL_COMMIT" "$csv_file" \
      >> "$MANIFEST"
  done
}

# Save generated CSVs alongside the manifest and run log.
cd "$RESULTS_DIR"

# Start rate-limit-only mode with the shared configuration.
sudo env PROTECTION_MODE=rate_limit_only \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose -f "$PROJECT_ROOT/docker-compose.yml" \
  up -d --build --force-recreate gateway

# Confirm the active mode and settings before collecting results.
sudo docker compose -f "$PROJECT_ROOT/docker-compose.yml" \
  exec gateway sh -c \
  'env | sort | grep -E "^(PROTECTION_MODE|WINDOW_SIZE|BASE_THRESHOLD|TRUST_CLIENT_KEY|HARD_LIMIT_FACTOR|POW_BASE_DIFFICULTY|POW_MAX_DIFFICULTY)="'

# Run three rate-limit-only trials for each condition.
run_three rate_limit_only normal
run_three rate_limit_only burst_ignore
run_three rate_limit_only flood_ignore
run_three rate_limit_only mixed

# Switch to PoW mode using the same configuration.
sudo env PROTECTION_MODE=pow \
  WINDOW_SIZE=60 BASE_THRESHOLD=5 \
  TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
  POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20 \
  docker compose -f "$PROJECT_ROOT/docker-compose.yml" \
  up -d --force-recreate gateway

# Confirm the active mode and settings before collecting results.
sudo docker compose -f "$PROJECT_ROOT/docker-compose.yml" \
  exec gateway sh -c \
  'env | sort | grep -E "^(PROTECTION_MODE|WINDOW_SIZE|BASE_THRESHOLD|TRUST_CLIENT_KEY|HARD_LIMIT_FACTOR|POW_BASE_DIFFICULTY|POW_MAX_DIFFICULTY)="'

# Run three PoW trials for each condition.
run_three pow normal
run_three pow burst_ignore
run_three pow burst_invalid
run_three pow burst_solve
run_three pow flood_ignore
run_three pow mixed

# Show where this run's manifest and log were saved.
echo "Manifest: $MANIFEST"
echo "Run log:  $RUN_LOG"
```

### Expected harness outcomes

These are the outcomes observed in the recorded three-trial evaluation:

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

The harness results were collected at commit `7206c58`. The ordinary client completed 5 of 12 requests in rate-limit-only mixed trials and 12 of 12 in PoW mixed trials. PoW is a work gate, not a bot classifier: a client that solves a challenge may be accepted, which does not by itself mean the mechanism failed.

### Run the unit tests

```bash
# Move to the source directory.
cd "$PROJECT_ROOT/src"

# Run all gateway unit tests with a test-only HMAC key.
HMAC_KEY=test-only-key python3 -m unittest discover \
  -s . -p 'test_*.py' -v

# Return to the prototype directory.
cd "$PROJECT_ROOT"
```

### Generate the plots

The checked-in plot script reads `evaluation_manifest_7206c58.csv`. To regenerate plots for those saved results:

```bash
# Run the plotting script from the directory containing its manifest and CSV files.
cd "$PROJECT_ROOT/evaluation/results"
python3 ../plot_evaluation.py
```

The script generates `latency_cdf_by_trial.png`, `request_outcomes_by_scenario.png`, and `pow_solve_durations.csv`. For a new evaluation run, update the manifest filename near the top of `evaluation/plot_evaluation.py` to the new manifest before running it.

The latency CDF shows request observations within each trial; the three trials, not individual requests, are the independent runs. Its end-to-end latency includes PoW solve time for solved requests. PoW solve durations are also saved separately in `pow_solve_durations.csv`.

### Browser resource measurements

Firefox `about:processes` CPU and memory readings were recorded manually for the localhost page process before and during browser tests. They are browser page-process measurements, not Worker-only or gateway measurements. The browser’s “Send Burst” button sends requests sequentially; the concurrent-client flood results come from the Python harness.
