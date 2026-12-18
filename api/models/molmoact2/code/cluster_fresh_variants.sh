#!/usr/bin/env bash
# Compare marked/full and unmarked/cropped versions of one observation, 2026-10-10.
# One model load, no inferred metric positions, no robot commands.
set -euo pipefail
if [[ "$#" -ne 3 ]]; then
  echo 'Usage: cluster_fresh_variants.sh WORKSPACE MANIFEST OUTPUT_DIR' >&2
  exit 2
fi
cd "$1"
TASK_DIR=experiments/molmo2_er_offline
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_saved.py" \
  --manifest "$2" --output-dir "$3" --condition explicit_route \
  --tasks route_json --max-new-tokens 768 --max-image-side 0
date -Is
