#!/usr/bin/env bash
# Recorded Piper input, explicit unverified transfer hypotheses; no robot access.
# Last checked 2026-10-10. Allocate only after the CPU checkpoint download passes.
set -euo pipefail
cd "${1:?Pass the uploaded workspace root}"
TASK_DIR=experiments/molmo2_er_offline
"$HOME/.local/bin/uv" pip install --python "$TASK_DIR/.venv-droid/bin/python" scipy==1.15.3
"$TASK_DIR/.venv-droid/bin/python" "$TASK_DIR/shadow_cartesian.py" \
  --model-dir "$HOME/.cache/huggingface/hub/models--allenai--MolmoAct2/snapshots/e432d85f6e039edca44afb93c262f3084ab72a9c" \
  --observation "$TASK_DIR/piper_live_20261010/observation.json" \
  --output "$TASK_DIR/base_shadow/result.json"
