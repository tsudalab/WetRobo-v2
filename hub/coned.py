"""Bring one arm's RPC server up properly and keep it up.

Three things have to happen in order, and skipping any of them produced a whole
afternoon of confusing symptoms on 2026-10-01:

1. the CAN bus must exist and be up — otherwise the server starts and reports
   nothing at all;
2. the Piper must be in CAN control mode — after a power cycle it sits in standby,
   the bus carries feedback, and the driver still reads NaN;
3. `ConeE.init()` must be called over RPC — without it every read answers
   "called before ConeE was initialized" and the arm looks dead.

`coned` does all three, binds the server to the arm's backend port (the proxy owns
the public one), and restarts the server if it dies.
"""
# 2026-11-05: restarted so the arm server picks up the spoken "starting" in hub/rt/arm.py
from __future__ import annotations

import argparse
import json
import errno
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import registry  # noqa: E402

STATE = ROOT / "state"


def can_ready(profile: dict) -> tuple[bool, str | None]:
    if profile.get("can_serial"):            # found by the adapter's serial, under its live name
        can = registry.arm_can(profile)
        if not can["present"]:
            return False, f"CAN adapter {can['key']} is not plugged in"
        if not can["up"]:
            return False, f"{can['interface']} ({can['key']}) is down: sudo ip link set {can['interface']} up type can bitrate 1000000"
        return True, None
    rows = {r["usb_port"]: r for r in registry.can_status()}
    row = rows.get(profile.get("can_usb_port"))
    if not row or not row["present"]:
        return False, f"CAN adapter {profile.get('can_usb_port')} is not plugged in"
    if not (row["up"] and row["named_correctly"]):
        return False, registry.bringup_command(profile["can_usb_port"]) or "bus is down"
    return True, None


def can_interface(profile: dict) -> str:
    """The interface this arm's server opens: the live name for a serial-keyed adapter,
    the registry's fixed name (can_right) otherwise."""
    if profile.get("can_serial"):
        return registry.arm_can(profile)["interface"]
    return registry.DEVICES["can_adapters"][profile["can_usb_port"]]["interface"]


MODE_TIMEOUT_S = 20.0     # the mode step is given up after this long ...
HEAR_S = 2.0              # ... and the bus is listened to this long before a server is started on it


def set_can_control_mode(interface: str, timeout_s: float = MODE_TIMEOUT_S) -> str:
    """Take the arm out of standby, given up after timeout_s: on a hung adapter the SDK's send can wait for good, and
    this bring-up with it (firstbench, 2026-12-11 19:13: three bring-ups stopped for 40 minutes without a word)."""
    import threading
    got: dict = {}

    def work():
        try:
            got["mode"] = _set_can_control_mode(interface)
        except Exception as exc:                        # noqa: BLE001 - said in the report
            got["error"] = f"{type(exc).__name__}: {exc}"[:200]

    worker = threading.Thread(target=work, name=f"can-mode-{interface}", daemon=True)
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        return f"no answer within {timeout_s:.0f} s"
    return got.get("mode") or f"not set: {got.get('error', '')}"


def _set_can_control_mode(interface: str) -> str:
    """Take the arm out of standby. Mode only — this commands no motion."""
    from piper_sdk import C_PiperInterface
    piper = C_PiperInterface(interface)
    piper.ConnectPort()
    time.sleep(0.6)
    piper.MotionCtrl_2(0x01, 0x01, 30, 0x00)
    time.sleep(0.6)
    status = str(piper.GetArmStatus())
    # The SDK reads the bus in threads of its own, and dropping the object does not stop them: each bring-up
    # that started a server went on decoding every CAN frame for good, one processor core per arm (firstbench,
    # 2026-12-02: three arms' servers were restarted and three cores were gone, with the monitor's share the
    # cameras ran half a minute late).
    try:
        piper.DisconnectPort()
    except Exception:                                   # noqa: BLE001 - an older SDK without it
        pass
    del piper
    for line in status.splitlines():
        if "Mode Feed" in line:
            return line.strip()
    return "mode set"


def start_server(profile: dict, interface: str) -> subprocess.Popen:
    args = [sys.executable, "-u", "-m", "hub.rt.cone_e",                  # the hub's own arm server
            "--port", str(profile["backend_port"]), "--host", "127.0.0.1",
            "--can-port", interface, *profile.get("server_args", [])]
    log = (STATE / f"coned_{profile['name']}_server.log").open("a")
    return subprocess.Popen(args, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=True)


def initialise(profile: dict, attempts: int = 10) -> dict:
    from hub.rt.rpc import RPCClient
    import numpy as np
    last = None
    for _ in range(attempts):
        try:
            rpc = RPCClient("127.0.0.1", profile["backend_port"], timeout_ms=8000)
            rpc.init()
            q = np.asarray(rpc.get_right_joint_positions(), float)
            if q.ndim and np.all(np.isfinite(q)):
                return {"initialised": True, "q_rad": [round(v, 5) for v in q.tolist()]}
            last = "joint state is still not finite after init()"
        except Exception as exc:  # noqa: BLE001 - retry while the server comes up
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(3)
    return {"initialised": False, "error": last}


def existing_server(profile: dict) -> dict | None:
    """Read an existing backend without CAN setup, init, or holding commands.

    2026-10-24: find_api('coned existing server port adopt') identified this
    supervisor as the existing owner. A duplicate backend failed its bind after
    opening CAN and applied damping on exit. Reuse the listener instead.
    An occupied but unresponsive endpoint is reported, never replaced blindly.
    """
    try:
        with socket.create_connection(("127.0.0.1", profile["backend_port"]), timeout=1):
            pass
    except OSError as exc:
        if exc.errno == errno.ECONNREFUSED:
            return None
        return {"running": False, "adopted": True, "initialised": False,
                "error": f"backend connection: {type(exc).__name__}: {exc}"}
    from hub.rt.rpc import RPCClient
    import numpy as np
    rpc = None
    try:
        rpc = RPCClient("127.0.0.1", profile["backend_port"], timeout_ms=2000)
        q = np.asarray(rpc.get_right_joint_positions(), float)
        if q.shape != (6,) or not np.isfinite(q).all():
            raise ValueError("backend returned invalid joint feedback")
        return {"running": True, "adopted": True, "initialised": True,
                "q_rad": q.round(5).tolist()}
    except Exception as exc:
        return {"running": False, "adopted": True, "initialised": False,
                "error": f"backend read: {type(exc).__name__}: {exc}"}
    finally:
        if rpc is not None:
            rpc.socket.close(linger=0)
            rpc.context.term()


def start_or_adopt(profile: dict):
    """Reuse an existing server, otherwise perform the original bring-up."""
    existing = existing_server(profile)
    if existing is not None:
        return None, existing
    interface = can_interface(profile)
    mode = set_can_control_mode(interface)
    heard = registry.can_heard(interface, HEAR_S)
    if heard == 0:
        # A server started on a silent bus waits in its motor start-up for good (19:13-19:51 on 12-11). Nothing is
        # started; the next round listens again, so a restarted adapter brings the arm back by itself.
        usb = registry.arm_can(profile).get("usb_port") if profile.get("can_serial") else profile.get("can_usb_port")
        return None, {"running": False, "can_interface": interface, "can_mode": mode, "heard_per_s": 0.0,
                      "blocked_on": registry.can_silent_hint(interface, usb)}
    proc = start_server(profile, interface)
    time.sleep(8)
    return proc, {"running": True, "pid": proc.pid, "can_mode": mode, "can_interface": interface,
                  **initialise(profile)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--check-interval-s", type=float, default=15.0)
    args = parser.parse_args()

    profiles = {a["name"]: a for a in registry.arms()}
    profile = profiles[args.arm]
    report = STATE / f"coned_{args.arm}.json"
    proc: subprocess.Popen | None = None
    said: dict | None = None

    while True:
        # the profile is read again every round: a changed adapter (site/arms/<name>.json) applies
        # without restarting this bring-up, which would drop a running arm
        profile = {a["name"]: a for a in registry.arms()}.get(args.arm, profile)
        ready, hint = can_ready(profile)
        if not ready:
            report.write_text(json.dumps({"unix_s": time.time(), "arm": args.arm,
                                          "running": False, "blocked_on": hint}, indent=2))
            time.sleep(args.check_interval_s)
            continue

        if proc is None or proc.poll() is not None:
            proc, result = start_or_adopt(profile)
            report.write_text(json.dumps({"unix_s": time.time(), "arm": args.arm,
                                          **result}, indent=2))
            if result != said:                          # a silent bus is retried every round, said once
                print(json.dumps({"arm": args.arm, **result}), flush=True)
                said = result
        time.sleep(args.check_interval_s)


if __name__ == "__main__":
    raise SystemExit(main())
