#!/usr/bin/env bash
# Hypothetical 2D drafting with stipulated endpoints, 2026-10-10.
# No robot action or independently verified physical trajectory.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_saved.py" \
  --manifest "$TASK_DIR/assumed_route_cases.json" --condition explicit_route \
  --tasks route_json --max-new-tokens 768 --output-dir "$TASK_DIR/results-assumed"
date -Is
