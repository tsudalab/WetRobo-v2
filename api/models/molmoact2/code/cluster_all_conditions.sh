#!/usr/bin/env bash
# Run saved-image Molmo2-ER baseline, history and comparison with one model load.
# Created 2026-10-10 after 4.56.2 cache API failure; GPU rerun must verify 4.57.1.
# Reuses existing torch CUDA environment; upgrades only declared requirements.
# All inputs are archived observations. No robot APIs or action dispatch.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from the uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
ER_PYTHON="$TASK_DIR/.venv/bin/python"
if [[ ! -x "$ER_PYTHON" ]]; then
  echo 'The existing Molmo2-ER environment is required.' >&2
  exit 1
fi
"$HOME/.local/bin/uv" pip install --python "$ER_PYTHON" -r "$TASK_DIR/requirements.txt"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
nvidia-smi --query-gpu=name,memory.total --format=csv
"$ER_PYTHON" "$TASK_DIR/infer_saved.py" \
  --manifest "$TASK_DIR/cases.json" --primary-rotation-clockwise 90 \
  --tasks fingertips flask gripper next_step --output-dir "$TASK_DIR/results" \
  --followup-condition history_assisted --followup-output-dir "$TASK_DIR/results-history" \
  --followup-condition ordered_image_comparison --followup-output-dir "$TASK_DIR/results-comparison"
date -Is
