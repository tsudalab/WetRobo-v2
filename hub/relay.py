"""Keep this bench's SSH reachable through a jump host the members already log in to.

Members with accounts here (admin/add_member.sh) may have no direct route to the bench:
firstbench sits on a lab Wi-Fi that cluster cannot reach (operator, 2026-11-09: "go through cluster").
So the bench opens a reverse tunnel to the jump host and keeps it up; a member logs in to the
jump host as usual and continues from there:

    ssh -J <you>@cluster.tsudalab.org -p 22022 <member>@localhost

site/registry/site.json turns it on:   "relay": {"host": "cluster-login", "remote_port": 22022}
"host" is an entry of the operator's ~/.ssh/config; the port is bound on the jump host's
loopback only, so only people logged in there can reach it, and they still need a key that
this bench accepts.

The jump host blocks an address after repeated failed logins (firstbench's was blocked on
2026-10-18 after a few agent-less attempts), so this never guesses: it connects only when the
lab's long-lived agent holds a key, waits hours after an authentication failure, and backs off
on every other failure. state/relay.json says what it is doing.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))          # run as a script by the supervisor: `hub` must import
STATE = ROOT / "state" / "relay.json"
AUTH_WAIT_S = 6 * 3600          # after "Permission denied": a person has to look first
MIN_WAIT_S, MAX_WAIT_S = 60, 1800


def config() -> dict | None:
    try:
        relay = json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("relay")
    except (OSError, ValueError):
        return None
    return relay if isinstance(relay, dict) and relay.get("host") and relay.get("remote_port") else None


def command(cfg: dict) -> list[str]:
    port = int(cfg["remote_port"])
    return ["ssh", "-N", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
            "-o", "ControlMaster=no", "-o", "ControlPath=none",
            "-R", f"127.0.0.1:{port}:localhost:22", cfg["host"]]


def classify(stderr: str) -> str:
    s = stderr.lower()
    if "permission denied" in s or "too many authentication failures" in s:
        return "auth"
    if "remote port forwarding failed" in s:
        return "port"
    return "other"


def write(status: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=1))
    tmp.replace(STATE)


def agent_has_key(env: dict) -> bool:
    try:
        return subprocess.run(["ssh-add", "-l"], env=env, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def next_wait(kind: str, connected_s: float, wait: float) -> float:
    """Seconds before the next attempt, after a tunnel that lasted connected_s and ended with kind."""
    if kind == "auth":
        return AUTH_WAIT_S
    if connected_s > 600:                         # it was up for a while: a plain drop, reconnect soon
        return MIN_WAIT_S
    return min(MAX_WAIT_S, max(MIN_WAIT_S, wait * 2))


def watch() -> None:
    from hub import shipper
    wait = MIN_WAIT_S
    while True:
        cfg = config()
        if not cfg:
            write({"state": "off", "reason": "no relay in site/registry/site.json", "unix_s": time.time()})
            time.sleep(300)
            continue
        env = shipper.ssh_env()
        if not agent_has_key(env):
            write({"state": "waiting", "reason": "the lab's ssh agent holds no key; not trying (failed logins get the bench blocked)",
                   "unix_s": time.time()})
            time.sleep(300)
            continue
        started = time.time()
        write({"state": "connected", "host": cfg["host"], "remote_port": cfg["remote_port"], "since": started})
        proc = subprocess.run(command(cfg), env=env, capture_output=True, text=True)
        lasted = time.time() - started
        kind = classify(proc.stderr)
        wait = next_wait(kind, lasted, wait)
        write({"state": "retrying", "last_exit": proc.returncode, "kind": kind, "lasted_s": round(lasted),
               "stderr": proc.stderr.strip()[-300:], "next_try_s": time.time() + wait})
        time.sleep(wait)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--watch", action="store_true", help="keep the tunnel up (the supervisor runs this)")
    args = ap.parse_args()
    if args.watch:
        watch()
    else:
        print(json.dumps({"config": config(), "status": json.loads(STATE.read_text()) if STATE.exists() else None}, indent=1))
