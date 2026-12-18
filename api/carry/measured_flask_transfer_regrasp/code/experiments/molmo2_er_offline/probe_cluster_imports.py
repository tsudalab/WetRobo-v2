"""Bounded CPU-only per-node probe of the saved ER Python environment.

Last checked 2026-10-12. Does not load model weights, allocate GPUs, edit cluster
configuration, or touch other jobs. Each probe has a two-minute Slurm limit and
90-second Python timeout; observations are written to the requested JSON file.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nodes", nargs="+", default=["cluster04", "cluster05"])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    task = Path(__file__).resolve().parent
    cfg = json.loads((task / "cluster_jobs.json").read_text())
    python = cfg["remote_workspace"] + "/experiments/molmo2_er_offline/.venv/bin/python"
    code = "import time; print('python_started',flush=True); import torch; print('torch',torch.__version__,flush=True); import transformers; from transformers.cache_utils import DynamicCache; print('transformers',transformers.__version__,'cache_compatible',hasattr(DynamicCache(),'is_initialized'),flush=True)"
    def probe(node):
        command = ["srun", "--partition=all", "--nodelist=" + node, "--ntasks=1", "--cpus-per-task=1",
                   "--mem=2G", "--time=00:02:00", "--immediate=15", "--job-name=er-cpu-import-probe",
                   "timeout", "90", python, "-u", "-c", code]
        before = time.monotonic()
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                cfg["cluster_user"] + "@" + cfg["login_host"], shlex.join(command)]
        try:
            done = subprocess.run(argv, env={**os.environ, "SSH_AUTH_SOCK": cfg["ssh_agent_socket"]},
                                  capture_output=True, text=True, timeout=115)
            row = {"returncode": done.returncode, "stdout": done.stdout, "stderr": done.stderr}
        except subprocess.TimeoutExpired as error:
            def decode(value):
                return value.decode(errors="replace") if isinstance(value, bytes) else value
            row = {"timeout": True, "stdout": decode(error.stdout), "stderr": decode(error.stderr)}
        row.update(node=node, elapsed_seconds=time.monotonic() - before, requested_gpus=0)
        print(json.dumps(row), flush=True)
        return row
    with ThreadPoolExecutor(max_workers=len(args.nodes)) as pool:
        rows = list(pool.map(probe, args.nodes))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"checked_at_utc": datetime.now(timezone.utc).isoformat(), "probes": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
