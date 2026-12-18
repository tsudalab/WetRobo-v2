#!/usr/bin/env bash
# One marked observation, primary prompt and at most one fallback, 2026-10-10.
# Existing ER venv/cache; Slurm releases GPU on exit. No robot APIs.
set -euo pipefail
if [[ "$#" -ne 3 ]]; then
  echo 'Usage: cluster_image_sketch_adaptation.sh WORKSPACE MANIFEST OUTPUT_DIR' >&2
  exit 2
fi
cd "$1"
TASK_DIR=experiments/molmo2_er_offline
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_image_sketch_adaptation.py" \
  --run-dir "$(dirname "$2")" --output-dir "$3"
date -Is
