#!/usr/bin/env bash
# Prompt ER for explicit ordered 2D route hypotheses, 2026-10-10.
# This is a new prompt experiment, not MolmoAct2 native action/trajectory inference.
# Saved images only; no robot API or execution. Output remains inert JSON/text.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_saved.py" \
  --manifest "$TASK_DIR/cases.json" --primary-rotation-clockwise 90 \
  --tasks route_json --max-new-tokens 768 --output-dir "$TASK_DIR/results-route"
date -Is
