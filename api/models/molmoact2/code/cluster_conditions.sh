#!/usr/bin/env bash
# Run explicit history and ordered-image Molmo2-ER conditions on an allocated GPU.
# Created 2026-10-10; actual validation is recorded in the separate result logs.
# Reuses the completed baseline's environment and model cache, with no installs.
# Parent uploads the condition-capable runner as infer_conditions.py, preserving
# the baseline infer_saved.py while its Slurm job is starting. No robot API used.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from the uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
CONDITION_PYTHON="$TASK_DIR/.venv/bin/python"
CONDITION_RUNNER="$TASK_DIR/infer_conditions.py"
if [[ ! -x "$CONDITION_PYTHON" || ! -f "$CONDITION_RUNNER" ]]; then
  echo 'The baseline environment and separately uploaded infer_conditions.py are required.' >&2
  exit 1
fi
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
nvidia-smi --query-gpu=name,memory.total --format=csv
"$CONDITION_PYTHON" "$CONDITION_RUNNER" \
  --manifest "$TASK_DIR/cases.json" \
  --condition history_assisted --primary-rotation-clockwise 90 \
  --output-dir "$TASK_DIR/results-history" \
  --followup-condition ordered_image_comparison \
  --followup-output-dir "$TASK_DIR/results-comparison"
date -Is
