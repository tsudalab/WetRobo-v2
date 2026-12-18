#!/usr/bin/env bash
# Repeat saved-image experiments using the isolated environment and cached model.
# Created 2026-10-10; no robot imports or commands. Run only in a Slurm GPU job.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from the uploaded workspace root}"
date -Is
exec models/molmoact_offline/.venv/bin/python \
  models/molmoact_offline/infer_saved.py "$@"
