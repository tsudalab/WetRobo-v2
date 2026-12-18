"""SAM 3 servers the hub can send text prompts to, wherever someone runs one.

A member with a GPU — their own machine on the tailnet, or a cluster job under their
own account — starts admin/sam3/sam3_server.py and the hub uses it straight away: a
registered server is checked with a real request before it is listed, text prompts
go to the first one that answers, and an entry expires with the job or the hours
its owner gave. Nobody edits a config file.

    hub tools: text_segmenters, register_text_segmenter, start_sam3_on_cluster, stop_sam3
"""
from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BACKENDS = ROOT / "state" / "vision_backends.json"


def _load() -> list[dict]:
    try:
        return json.loads(BACKENDS.read_text())
    except (OSError, json.JSONDecodeError):
        return []


def _save(entries: list[dict]) -> None:
    tmp = BACKENDS.with_name(f"{BACKENDS.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(entries, indent=1) + "\n")
    os.replace(tmp, BACKENDS)


def probe(endpoint: str, timeout_ms: int = 20000) -> dict:
    """Send a real request; a server is only listed if it answers in the protocol."""
    import sys
    from hub.rt.sam_segmentation import SamSegmentationClient
    client = SamSegmentationClient(endpoint, timeout_ms=timeout_ms)
    try:
        image = np.full((240, 320, 3), 200, np.uint8)
        started = time.monotonic()
        result = client.segment(image, frame_id=int(time.time() * 1000), prompt="object")
        return {"ok": True, "model": result.model,
                "round_trip_ms": round((time.monotonic() - started) * 1000)}
    except Exception as exc:                            # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
    finally:
        client.close()


def register(endpoint: str, owner: str, hours: float = 8.0, via: str = "",
             extra: dict | None = None) -> dict:
    check = probe(endpoint)
    if not check["ok"]:
        return {"registered": False, "endpoint": endpoint, **check,
                "note": "the server did not answer; is it running and reachable from the "
                        "robot machine (Tailscale address, port open)?"}
    entries = [e for e in _load() if e["endpoint"] != endpoint]
    entries.append({"endpoint": endpoint, "owner": owner, "model": check["model"],
                    "registered_s": time.time(), "expires_s": time.time() + hours * 3600,
                    "via": via, **(extra or {})})
    _save(entries)
    return {"registered": True, "endpoint": endpoint, "model": check["model"],
            "round_trip_ms": check["round_trip_ms"], "expires_in_h": hours,
            "note": None if check["model"].startswith("SAM 3") else
            f"this server reports itself as {check['model']!r}"}


def live() -> list[dict]:
    now = time.time()
    entries = [e for e in _load() if e.get("expires_s", 0) > now]
    config = ROOT / "site" / "registry" / "vision.json"
    if config.is_file():
        fixed = json.loads(config.read_text()).get("text_segmentation_endpoint")
        if fixed:
            entries.insert(0, {"endpoint": fixed, "owner": "lab config", "model": "configured"})
    return entries


def unregister(endpoint: str) -> bool:
    entries = _load()
    kept = [e for e in entries if e["endpoint"] != endpoint]
    for gone in (e for e in entries if e["endpoint"] == endpoint):
        if gone.get("tunnel_pid"):
            try:
                os.kill(int(gone["tunnel_pid"]), 15)
            except OSError:
                pass
    _save(kept)
    return len(kept) != len(entries)


# ---- on the cluster, with the member's own account ------------------------------
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_on_cluster(member: str, hours: float = 4.0, wait_s: float = 1800.0) -> dict:
    """Submit a SAM 3 job as this member, tunnel it here, and register it."""
    from hub import gpu
    state = gpu.check(member)
    if not state.get("ready"):
        return {"started": False, **state}
    here = ROOT / "admin" / "sam3"
    for name in ("sam3_server.py", "setup_gpu.sh", "serve_on_cluster.sbatch"):
        copied = subprocess.run(["ssh", "-F", str(gpu.config_path(member)), "-o", "BatchMode=yes",
                                 gpu.settings(member).get("node", gpu.DEFAULT_NODE),
                                 f"mkdir -p ~/wetrobo && cat > ~/wetrobo/{name}"],
                                input=(here / name).read_bytes(), capture_output=True, timeout=120)
        if copied.returncode != 0:
            return {"started": False, "error": f"could not copy {name} to the cluster"}
    minutes = int(hours * 60)
    sub = gpu._ssh(member, f"cd ~/wetrobo && rm -f sam3.endpoint && "
                           f"sbatch --time={minutes} serve_on_cluster.sbatch", timeout_s=90)
    job = "".join(ch for ch in sub.stdout if ch.isdigit())
    if sub.returncode != 0 or not job:
        return {"started": False, "error": (sub.stderr or sub.stdout).strip()[:300]}
    deadline = time.monotonic() + wait_s
    endpoint_line = ""
    while time.monotonic() < deadline:
        probe_job = gpu._ssh(member, f"squeue -h -j {job} -o %T; cat ~/wetrobo/sam3.endpoint 2>/dev/null")
        lines = probe_job.stdout.split("\n")
        if not lines[0].strip():
            return {"started": False, "job": job,
                    "error": f"job {job} ended; see wetrobo-sam3-{job}.out in your cluster home"}
        if len(lines) > 1 and lines[1].strip():
            endpoint_line = lines[1].strip()
            break
        time.sleep(20)
    if not endpoint_line:
        return {"started": False, "job": job, "error": "the job did not start serving in time",
                "note": "it may still be queued or installing; stop_sam3 cancels it"}
    node, port = endpoint_line.split()
    local = _free_port()
    jump = gpu.settings(member).get("jump_host", gpu.JUMP_HOST)
    tunnel = subprocess.Popen(["ssh", "-F", str(gpu.config_path(member)), "-o", "BatchMode=yes",
                               "-o", "ExitOnForwardFailure=yes", "-N",
                               "-L", f"127.0.0.1:{local}:{node}:{port}", jump],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True)
    time.sleep(5)
    endpoint = f"tcp://127.0.0.1:{local}"
    result = register(endpoint, member, hours, via=f"cluster job {job} on {node}",
                      extra={"job": job, "tunnel_pid": tunnel.pid, "member": member})
    if not result.get("registered"):
        tunnel.kill()
        gpu.cancel(member, job)
    return {"started": result.get("registered", False), "job": job, "node": node, **result}


def stop(member: str) -> dict:
    from hub import gpu
    stopped = []
    for entry in _load():
        if entry.get("member") == member and entry.get("job"):
            gpu.cancel(member, str(entry["job"]))
            unregister(entry["endpoint"])
            stopped.append(entry["job"])
    return {"stopped_jobs": stopped}
