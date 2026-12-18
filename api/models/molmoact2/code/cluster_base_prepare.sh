#!/usr/bin/env bash
# Cache the Cartesian-capable base checkpoint without reserving a GPU.
# Last checked: 2026-10-10. Download only; no inference or robot access.
set -euo pipefail
cd "${1:?Pass the uploaded workspace root as the first script argument}"
TASK_DIR=experiments/molmo2_er_offline
"$TASK_DIR/.venv-droid/bin/python" "$TASK_DIR/download_model.py" \
  --repo allenai/MolmoAct2 \
  --revision e432d85f6e039edca44afb93c262f3084ab72a9c \
  --record base_model_download.json
