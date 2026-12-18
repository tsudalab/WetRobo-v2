#!/usr/bin/env bash
# Reproduce Molmo2-ER saved-frame diagnostics on one allocated GPU.
# Created 2026-10-10; actual runtime validation is recorded in results/logs.
# No robot connection is made. Download weights in a preceding CPU job.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from the uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
date -Is
nvidia-smi --query-gpu=name,memory.total --format=csv
"$HOME/.local/bin/uv" venv --python 3.11 --allow-existing "$TASK_DIR/.venv"
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv/bin/python" \
  torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv/bin/python" -r "$TASK_DIR/requirements.txt"
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_saved.py" \
  --manifest "$TASK_DIR/cases.json" --primary-rotation-clockwise 90 \
  --tasks fingertips flask gripper next_step --output-dir "$TASK_DIR/results"
date -Is
