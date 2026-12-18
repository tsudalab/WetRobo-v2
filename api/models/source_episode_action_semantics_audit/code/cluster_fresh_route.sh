#!/usr/bin/env bash
# One newly supplied image and S/T endpoints; no robot connection, 2026-10-10.
# Run only after allocation by the parent. Reuses existing ER venv/cache.
# Positional paths avoid SLURM_SUBMIT_DIR ambiguity seen in earlier jobs.
set -euo pipefail
if [[ "$#" -ne 3 ]]; then
  echo 'Usage: cluster_fresh_route.sh WORKSPACE MANIFEST OUTPUT_DIR' >&2
  exit 2
fi
cd "$1"
TASK_DIR=experiments/molmo2_er_offline
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
date -Is
"$TASK_DIR/.venv/bin/python" "$TASK_DIR/infer_fresh_route.py" \
  --manifest "$2" --output-dir "$3"
date -Is
