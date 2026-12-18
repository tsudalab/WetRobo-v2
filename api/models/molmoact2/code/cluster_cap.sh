#!/usr/bin/env bash
# Probe explicit cap pointing on the same archived frames, 2026-10-10.
# A separate prompt ablation; existing cyan annotations remain visible.
# No robot APIs or control actions. Reuse the verified ER environment/cache.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_saved.py" \
  --manifest "$TASK_DIR/cases.json" --primary-rotation-clockwise 90 \
  --tasks cap --output-dir "$TASK_DIR/results-cap"
date -Is
