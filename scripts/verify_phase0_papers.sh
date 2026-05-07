#!/usr/bin/env bash
# scripts/verify_phase0_papers.sh — phase-0 paper verification (plan §7.4).
#
# Plan §7.4 (Sprint 2 day-1, integrated remediation, MUST-DO):
#   For each of the 4 phase-0 papers (neuro_symbolic, llm_program_synth,
#   skill_graph, subgraph_collision), run scripts/verify_paper.py and emit
#   verification_<name>.md.
#
# Usage:
#   ./scripts/verify_phase0_papers.sh              # online mode
#   ./scripts/verify_phase0_papers.sh --offline    # mock + fixture papers

set -euo pipefail

OFFLINE_FLAG=""
if [[ "${1:-}" == "--offline" ]]; then
    OFFLINE_FLAG="--offline"
    echo "[verify-phase0] running in OFFLINE mode (mock LLM + fixture arxiv)"
fi

REPORT_DIR="$(pwd)/phase0_reports"
mkdir -p "$REPORT_DIR"

PASS=0
FAIL=0
FAIL_NAMES=()

for paper in neuro_symbolic llm_program_synth skill_graph subgraph_collision; do
    out="$REPORT_DIR/verification_${paper}.md"
    echo "=== Verifying $paper ==="
    if python3 scripts/verify_paper.py --name "$paper" --output "$out" $OFFLINE_FLAG; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        FAIL_NAMES+=("$paper")
    fi
done

# Summary report (plan §7.4.4 template)
SUMMARY="$REPORT_DIR/verification_report.md"
{
    echo "# Phase-0 verification report ($(date -u +'%Y-%m-%d %H:%M:%S UTC'))"
    echo
    echo "Pass: $PASS / 4    Fail: $FAIL / 4"
    echo
    if (( FAIL > 0 )); then
        echo "Failing papers (use fallback):"
        for n in "${FAIL_NAMES[@]}"; do
            echo "  - $n"
        done
    else
        echo "All 4 phase-0 papers verified — no fallback needed."
    fi
    echo
    echo "Per-paper details: see verification_*.md in this directory."
} > "$SUMMARY"

echo
echo "Summary written to: $SUMMARY"
echo "Pass: $PASS / 4    Fail: $FAIL / 4"
exit 0   # always 0 — fallbacks ensure Sprint 3 is never blocked (plan §7.4.3).
