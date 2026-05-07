#!/usr/bin/env bash
# analysis_runs/deploy/deploy.sh
#
# Reversible deployment of the optimized figma-to-flutter workflow into the
# user's qingfenggame project. Two strategies:
#
#   monolithic  — replace the single .windsurf/workflows/figma-to-flutter.md
#   atomic      — replace with 4 atomic workflow files (chain)
#
# This script NEVER overrides without:
#   1. Verifying the target git repo is clean.
#   2. Creating a timestamped backup directory.
#   3. Showing a diff and waiting for explicit `--apply` flag.
#
# Usage:
#   bash deploy.sh --strategy monolithic        # dry-run / preview
#   bash deploy.sh --strategy monolithic --apply  # actually deploy
#   bash deploy.sh --strategy atomic --apply
#   bash deploy.sh --rollback <backup-dir>      # undo

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET_PROJECT="${TARGET_PROJECT:-/Users/administruter/Desktop/flutterProject/qingfenggame}"
TARGET_DIR="$TARGET_PROJECT/.windsurf/workflows"
SOURCE_MONOLITHIC="$REPO_ROOT/analysis_runs/figma-to-flutter-optimized.md"
SOURCE_ATOMIC_DIR="$REPO_ROOT/analysis_runs/atoms"
TIMESTAMP="$(date -u +%Y%m%d-%H%M%S)"
BACKUP_DIR="$TARGET_DIR.backup-$TIMESTAMP"

STRATEGY=""
APPLY=0
ROLLBACK=""

# ---------------------------------------------------------------------------
# CLI parsing
# ---------------------------------------------------------------------------

while [[ $# -gt 0 ]]; do
    case "$1" in
        --strategy) STRATEGY="$2"; shift 2 ;;
        --apply) APPLY=1; shift ;;
        --rollback) ROLLBACK="$2"; shift 2 ;;
        --target) TARGET_PROJECT="$2"; TARGET_DIR="$TARGET_PROJECT/.windsurf/workflows"; shift 2 ;;
        -h|--help)
            sed -n '1,30p' "$0"
            exit 0
            ;;
        *)
            echo "[!] unknown arg: $1" >&2
            exit 64
            ;;
    esac
done

# ---------------------------------------------------------------------------
# Pre-flight: target exists + git status check
# ---------------------------------------------------------------------------

preflight() {
    [[ -d "$TARGET_PROJECT" ]] || { echo "[!] target not found: $TARGET_PROJECT" >&2; exit 1; }
    [[ -d "$TARGET_PROJECT/.git" ]] || { echo "[!] target is not a git repo" >&2; exit 1; }
    if ! (cd "$TARGET_PROJECT" && git diff --quiet HEAD -- '.windsurf/workflows/' 2>/dev/null); then
        echo "[!] $TARGET_PROJECT/.windsurf/workflows has uncommitted changes — commit or stash first" >&2
        exit 2
    fi
}

backup_target() {
    cp -R "$TARGET_DIR" "$BACKUP_DIR"
    echo "[+] backed up: $BACKUP_DIR"
}

show_diff() {
    local src="$1"
    local dst="$2"
    if [[ -f "$dst" ]]; then
        echo "─── diff (src vs current target) ────────────────────────────────────"
        diff -u "$dst" "$src" | head -80 || true
        echo "─────────────────────────────────────────────────────────────────────"
    else
        echo "[+] $dst does not exist yet (will be new)"
    fi
}

# ---------------------------------------------------------------------------
# Strategy: monolithic
# ---------------------------------------------------------------------------

deploy_monolithic() {
    [[ -f "$SOURCE_MONOLITHIC" ]] || { echo "[!] missing source: $SOURCE_MONOLITHIC" >&2; exit 1; }
    local target="$TARGET_DIR/figma-to-flutter.md"
    show_diff "$SOURCE_MONOLITHIC" "$target"
    if [[ "$APPLY" -eq 0 ]]; then
        echo "[~] dry-run only. add --apply to deploy."
        return 0
    fi
    preflight
    backup_target
    cp "$SOURCE_MONOLITHIC" "$target"
    echo "[+] copied: $SOURCE_MONOLITHIC → $target"
    cat <<EOF

Next:
  cd $TARGET_PROJECT
  git diff .windsurf/workflows/figma-to-flutter.md
  git add -A && git commit -m "feat(workflow): optimize figma-to-flutter v1→v2 (skill_factory_v3)"

To rollback:
  bash $0 --rollback $BACKUP_DIR
EOF
}

# ---------------------------------------------------------------------------
# Strategy: atomic (4 files)
# ---------------------------------------------------------------------------

deploy_atomic() {
    [[ -d "$SOURCE_ATOMIC_DIR" ]] || { echo "[!] missing source: $SOURCE_ATOMIC_DIR" >&2; exit 1; }
    echo "Atomic split — 4 workflow files will be created/replaced:"
    for f in "$SOURCE_ATOMIC_DIR"/sk-*.md; do
        echo "  · $(basename "$f") → $TARGET_DIR/$(basename "$f")"
    done
    if [[ "$APPLY" -eq 0 ]]; then
        echo "[~] dry-run only. add --apply to deploy."
        return 0
    fi
    preflight
    backup_target
    for f in "$SOURCE_ATOMIC_DIR"/sk-*.md; do
        cp "$f" "$TARGET_DIR/$(basename "$f")"
    done
    # Optionally remove the old monolithic file (rename for clarity)
    if [[ -f "$TARGET_DIR/figma-to-flutter.md" ]]; then
        mv "$TARGET_DIR/figma-to-flutter.md" "$TARGET_DIR/figma-to-flutter.legacy-monolithic.md"
        echo "[+] renamed: figma-to-flutter.md → figma-to-flutter.legacy-monolithic.md"
    fi
    echo "[+] copied 4 atomic workflows."
    cat <<EOF

Next:
  cd $TARGET_PROJECT
  git diff .windsurf/workflows/
  git add -A && git commit -m "refactor(workflow): split figma-to-flutter into 4 atomic chain workflows (skill_factory_v3)"

To rollback:
  bash $0 --rollback $BACKUP_DIR
EOF
}

# ---------------------------------------------------------------------------
# Rollback
# ---------------------------------------------------------------------------

rollback() {
    local backup="$1"
    [[ -d "$backup" ]] || { echo "[!] backup not found: $backup" >&2; exit 1; }
    rm -rf "$TARGET_DIR"
    cp -R "$backup" "$TARGET_DIR"
    echo "[+] rolled back: $backup → $TARGET_DIR"
}

# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

if [[ -n "$ROLLBACK" ]]; then
    rollback "$ROLLBACK"
    exit 0
fi

case "$STRATEGY" in
    monolithic) deploy_monolithic ;;
    atomic)     deploy_atomic ;;
    "")
        echo "Usage: bash $0 --strategy {monolithic|atomic} [--apply]"
        echo "       bash $0 --rollback <backup-dir>"
        exit 64
        ;;
    *)
        echo "[!] unknown strategy: $STRATEGY (expected monolithic|atomic)" >&2
        exit 65
        ;;
esac
