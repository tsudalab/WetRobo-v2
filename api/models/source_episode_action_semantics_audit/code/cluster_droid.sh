#!/usr/bin/env bash
# MolmoAct2 official Franka recorded-fixture smoke test, never a Piper command.
# Created 2026-10-10. Reuses weights cached by a CPU Slurm preparation job.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from the uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
date -Is
nvidia-smi --query-gpu=name,memory.total --format=csv
"$HOME/.local/bin/uv" venv --python 3.11 --allow-existing "$TASK_DIR/.venv-droid"
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv-droid/bin/python" \
  torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv-droid/bin/python" \
  -r "$TASK_DIR/requirements_droid.txt"
"$TASK_DIR/.venv-droid/bin/python" "$TASK_DIR/download_model.py" \
  --repo allenai/MolmoAct2-DROID --revision d8c1abd8a27d8e859455bbe514df2bcc617db0fb \
  --metadata-only --record droid_metadata.json
"$TASK_DIR/.venv-droid/bin/python" "$TASK_DIR/smoke_molmoact2.py" \
  --model-dir "$HOME/.cache/huggingface/hub/models--allenai--MolmoAct2-DROID/snapshots/d8c1abd8a27d8e859455bbe514df2bcc617db0fb" \
  --output "$TASK_DIR/droid_smoke/result.json"
date -Is
