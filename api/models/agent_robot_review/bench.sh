#!/usr/bin/env bash
# Experiment launcher; created 2026-10-09, validated by the offline test suite.
# Resolves this workspace without changing HOME or the installed robot runtime.
set -euo pipefail
review_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
review_python="${WETROBO_REVIEW_PYTHON:-/home/user/miniforge3/envs/robot-test/bin/python3}"
exec "$review_python" "$review_dir/bench_runner.py" "$@"
