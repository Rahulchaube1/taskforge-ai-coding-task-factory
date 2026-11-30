#!/usr/bin/env bash
set -euo pipefail

# TaskForge AI — One-Command Reproducible End-to-End Demo (Track 1)
# Clones pallets/click at verified baseline commit 8.5.1 (cf19179e8e2fd54c601378cec9e0d21bb12b6fb1),
# runs the full 6-stage Coding Task Factory pipeline, executes Harbor v0.25.x lint + nop + oracle
# Docker validations + AST mutation testing, and opens/prints the evidence bundle.

REPO_DIR="${1:-./.cache/click-baseline}"
BASELINE_COMMIT="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"

echo "=== [1/4] Preparing pallets/click at verified baseline commit $BASELINE_COMMIT ==="
if [ ! -d "$REPO_DIR/.git" ]; then
  mkdir -p "$(dirname "$REPO_DIR")"
  git clone --no-checkout https://github.com/pallets/click.git "$REPO_DIR"
fi
git -C "$REPO_DIR" checkout --quiet "$BASELINE_COMMIT"

echo "=== [2/4] Running TaskForge AI Pipeline Unit Tests ==="
pytest tests/

echo "=== [3/4] Running Full 6-Stage TaskForge AI Factory (6 Tasks + Harbor Docker + 5-Way Probes + AST Mutation) ==="
taskforge run-all \
  --repo "$REPO_DIR" \
  --output-dir ./generated_tasks \
  --evidence-dir ./validation_evidence \
  --max-tasks 6 \
  --max-mutants 16 \
  --with-probes

echo "=== [4/4] Done! Inspect outputs ==="
echo "  Generated Harbor Tasks: ./generated_tasks/"
echo "  Validation Report:      ./validation_evidence/VALIDATION_REPORT.md"
echo "  Interactive Dashboard:  ./validation_evidence/dashboard.html"
echo "  Machine Certificates:   ./validation_evidence/summary.json"
