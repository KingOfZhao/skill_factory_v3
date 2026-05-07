#!/usr/bin/env bash
# scripts/cron_metrics.sh — daily 00:00 metrics + Go/No-Go (plan §8.0.1).
#
# Crontab entry suggested by plan §8.0.1:
#   0 0 * * * /path/to/skill_factory_v3/scripts/cron_metrics.sh
#
# What it does:
#   1. run `sf3 doctor --go-no-go --json` and append to ~/.skill_factory/metrics.log
#   2. on non-zero exit (any metric fails), call `sf3 notify --email` if available
#   3. always exit 0 (cron should never page on a successful audit run itself)

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

VENV_BIN="$REPO_ROOT/.venv/bin"
SF3="$VENV_BIN/sf3"
PY="$VENV_BIN/python3"
LOG_DIR="${SF3_METRICS_LOG_DIR:-$HOME/.skill_factory}"
mkdir -p "$LOG_DIR"

REPORT_PATH="$LOG_DIR/metrics-$(date -u +'%Y%m%d').json"
LOG_FILE="$LOG_DIR/metrics.log"

if [[ ! -x "$SF3" ]]; then
    echo "[cron_metrics] sf3 binary not found at $SF3 (run uv pip install -e .[dev])" >&2
    exit 0
fi

echo "[cron_metrics] $(date -u +'%Y-%m-%d %H:%M:%S UTC')  running --go-no-go" >> "$LOG_FILE"

if "$SF3" doctor --go-no-go --json > "$REPORT_PATH" 2>>"$LOG_FILE"; then
    echo "[cron_metrics] GO ✅" >> "$LOG_FILE"
else
    echo "[cron_metrics] NO-GO ❌  report=$REPORT_PATH" >> "$LOG_FILE"
    # Plan §14 / §8.0.1: notify when configured.
    if [[ -n "${SF3_NOTIFY_EMAIL:-}" ]]; then
        SUBJECT="⚠️  skill_factory_v3 metrics NO-GO ($(date -u +'%Y-%m-%d'))"
        if command -v mail >/dev/null 2>&1; then
            mail -s "$SUBJECT" "$SF3_NOTIFY_EMAIL" < "$REPORT_PATH" || true
        fi
    fi
fi

exit 0
