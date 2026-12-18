#!/usr/bin/env bash
# Reproduce saved-image MolmoAct inference in an isolated Slurm GPU job.
# Created 2026-10-10; hardware inference validation is recorded in run logs.
# No robot connection or motion command is used.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit this file from the uploaded workspace root}"
TASK_DIR=experiments/molmoact_offline
date -Is
nvidia-smi --query-gpu=name,memory.total --format=csv
"$HOME/.local/bin/uv" venv --python 3.11 "$TASK_DIR/.venv"
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv/bin/python" \
  torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv/bin/python" \
  -r "$TASK_DIR/requirements.txt"
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_saved.py" \
  --manifest "$TASK_DIR/cases.json" --output-dir "$TASK_DIR/results" \
  --instruction 'pick up the transparent cell culture flask'
date -Is
