#!/usr/bin/env bash
# Difficulty sweep with a solving attacker.
#
# For each difficulty, restarts the gateway at that FIXED difficulty
# (POW_BASE_DIFFICULTY = POW_MAX_DIFFICULTY), confirms the gateway really is
# running with it, runs the solving attacker, and finally restores the default
# settings and runs evaluate.py. Writes only to results/sweep/ and
# results/analysis/; the committed results are not modified.
#
#   bash evaluation/benchmark.sh
#
# Optional settings (environment variables):
#   DIFFICULTIES="10 12 14 16 18 20 22"   difficulties to test
#   DURATION=30                            seconds per difficulty
#   BOTS=1                                 parallel attacker processes
#   SOLVER=fast                            fast or naive
#   SUDO=sudo                              set SUDO="" if docker needs no sudo
#   BASE_URL=http://localhost:8080
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
COMPOSE_FILE="$PROJECT_ROOT/docker-compose.yml"

SUDO="${SUDO-sudo}"
DIFFICULTIES="${DIFFICULTIES:-10 12 14 16 18 20 22}"
DURATION="${DURATION:-30}"
BOTS="${BOTS:-1}"
SOLVER="${SOLVER:-fast}"
BASE_URL="${BASE_URL:-http://localhost:8080}"
OUT="$HERE/results/sweep"

compose_up() {
  # $1: space-separated VAR=value settings for the gateway
  # shellcheck disable=SC2086
  $SUDO env $1 docker compose -f "$COMPOSE_FILE" up -d --force-recreate gateway
}

wait_for_gateway() {
  for _ in $(seq 1 100); do
    if curl -fsS "$BASE_URL/api/health" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.3
  done
  echo "Gateway did not become healthy." >&2
  return 1
}

check_gateway() {
  # $1: expected fixed difficulty. Refuse to run if the gateway disagrees.
  local got
  got="$($SUDO docker compose -f "$COMPOSE_FILE" exec -T gateway sh -c \
    'echo "$PROTECTION_MODE/$POW_BASE_DIFFICULTY/$POW_MAX_DIFFICULTY"')"
  got="$(echo "$got" | tr -d '\r')"
  if [ "$got" != "pow/$1/$1" ]; then
    echo "Gateway settings are '$got', expected 'pow/$1/$1'." >&2
    echo "Is docker-compose.yml passing POW_BASE_DIFFICULTY through?" >&2
    exit 1
  fi
}

restore_defaults() {
  echo "Restoring default gateway settings (PoW, difficulty 15 to 20)."
  compose_up "PROTECTION_MODE=pow POW_BASE_DIFFICULTY=15 POW_MAX_DIFFICULTY=20" \
    >/dev/null 2>&1 || true
}
trap restore_defaults EXIT
trap 'exit 130' INT TERM

mkdir -p "$OUT"

for d in $DIFFICULTIES; do
  echo "=== Difficulty $d ==="
  compose_up "PROTECTION_MODE=pow TRUST_CLIENT_KEY=true HARD_LIMIT_FACTOR=0 \
POW_BASE_DIFFICULTY=$d POW_MAX_DIFFICULTY=$d"
  wait_for_gateway
  check_gateway "$d"
  python3 "$HERE/solving_attacker.py" --label "$d" --duration "$DURATION" \
    --bots "$BOTS" --solver "$SOLVER" --base-url "$BASE_URL" --out "$OUT"
done

python3 "$HERE/evaluate.py"
