"""Per-arm status publisher: read the arm, write a status file, repeat.

Read-only by construction — it never commands motion. Every field it publishes is
measured or read from the lease store, so the monitor downstream needs no judgement
of any kind. One process per arm; if the arm's RPC server is down or the hardware is
unreachable, that is itself a published fact rather than a gap.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import leases, registry  # noqa: E402

STATE = ROOT / "state"


def write_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2))
    os.replace(tmp, path)


HEARD_MIN_S = 0.5          # frames on the arm's bus are counted over at least this long


def read_arm(profile: dict) -> dict:
    """Everything the hub knows about one arm, measured now."""
    name, port = profile["name"], profile["rpc_port"]
    started = time.monotonic()
    out: dict = {"arm": name, "label": profile.get("label", name), "unix_s": time.time(),
                 "rpc_port": port, "reachable": False, "error": None}
    out.update(_read_arm(profile, name, port))
    can = out.get("can")
    if isinstance(can, dict) and can.get("up"):
        # how many frames a second the bus carries: an arm on it is heard thousands of times a second, a hung adapter
        # or an arm without power not at all (2026-12-11 19:12: "up" said nothing about that for 40 minutes)
        first, interface = can.pop("_rx_frames", None), can.get("actual_interface") or can.get("interface")
        time.sleep(max(0.0, HEARD_MIN_S - (time.monotonic() - started)))
        last = registry.can_rx_frames(interface)
        if first is not None and last is not None:
            can["heard_per_s"] = round(max(0, last - first) / max(time.monotonic() - started, 1e-3), 1)
            can["silent"] = can["heard_per_s"] == 0
            if can["silent"]:
                can["usb_device"] = registry.usb_device_path(can.get("usb_port"))
                can["silent_hint"] = registry.can_silent_hint(interface, can.get("usb_port"))
    elif isinstance(can, dict):
        can.pop("_rx_frames", None)
    return out


def _read_arm(profile: dict, name: str, port: int) -> dict:
    out: dict = {"reachable": False, "error": None}

    if profile.get("can_serial"):            # found by its adapter's serial, under the live name
        can = registry.arm_can(profile)
        out["can"] = can
        out["bringup_hint"] = None if can["up"] else (
            "plug the adapter in" if not can["present"] else f"sudo ip link set {can['interface']} up type can bitrate 1000000")
    else:
        can_rows = {r["usb_port"]: r for r in registry.can_status()}
        can = can_rows.get(profile.get("can_usb_port"))
        out["can"] = can
        out["bringup_hint"] = registry.bringup_command(profile.get("can_usb_port", "")) if can else None
    if isinstance(can, dict):
        can["_rx_frames"] = registry.can_rx_frames(can.get("actual_interface") or can.get("interface"))

    try:
        from hub.rt.rpc import RPCClient
        rpc = RPCClient("localhost", port, timeout_ms=3000)
        q = np.asarray(rpc.get_right_joint_positions(), float)
        if q.ndim == 0 or not np.all(np.isfinite(q)):
            raise RuntimeError("joint state is not finite — the server is up but "
                               "ConeE.init() has not been called, or the arm is in standby")
        torque = np.asarray(rpc.get_right_joint_torque(), float)
        pose = rpc.get_right_ee_pose()
        ee = np.asarray(pose.translation(), float)
        grip = float(rpc.get_right_gripper_exact())
        time.sleep(0.25)
        q2 = np.asarray(rpc.get_right_joint_positions(), float)
        limits = profile.get("limits", {})
        tlim = np.asarray(limits.get("torque_Nm", [4, 4, 4, 3, 3, 5]), float)
        out.update(
            reachable=True,
            q_rad=[round(v, 5) for v in q.tolist()],
            drift_rad=round(float(np.max(np.abs(q2 - q))), 6),
            moving=bool(np.max(np.abs(q2 - q)) > 2e-4),
            torque_Nm=[round(v, 3) for v in torque.tolist()],
            torque_headroom=round(float(np.min(tlim - np.abs(torque))), 3),
            ee_xyz_m=[round(v, 4) for v in ee.tolist()],
            gripper_ratio=round(grip, 4),
            gripper_state=("open" if grip > 0.9 else
                           "empty-closed" if grip < 0.01 else "holding-or-partial"),
        )
        try:
            from hub import gripperfb
            out["gripper_effort_Nm"] = gripperfb.read(name)["effort_Nm"]
        except Exception:                               # noqa: BLE001 - optional reading
            pass
    except Exception as exc:  # noqa: BLE001 - the failure is the status
        out["error"] = f"{type(exc).__name__}: {exc}"

    lease = leases.all_leases().get(name)
    if lease:
        lease = dict(lease)
        lease["expires_in_s"] = round(lease["ttl_s"] - (time.time() - lease["renewed_s"]), 1)
    out["lease"] = lease
    out["available"] = bool(out["reachable"] and lease is None)
    return out


SILENT_SAY_S = 10.0       # a bus heard from not at all for this long is said once on the lab board


def say_silent_bus(arm: str, profile: dict, status: dict, silent_since: float | None, said: bool,
                   now: float | None = None) -> tuple[float | None, bool]:
    """An arm's bus that carries nothing is said once per episode on the lab board, with the way to bring it back,
    and once more when it is heard again. An arm whose programs are stopped on purpose (_status) is left alone."""
    now = time.time() if now is None else now
    can = status.get("can") or {}
    if str(profile.get("_status", "")).startswith("placeholder"):
        return None, False
    if can.get("silent"):
        silent_since = silent_since or now
        if not said and now - silent_since >= SILENT_SAY_S:
            said = True
            _note(arm, f"[can silent] {arm}: {can.get('silent_hint')}", "can-silent")
        return silent_since, said
    if can.get("heard_per_s"):
        if said:
            _note(arm, f"[can heard again] {arm}: {can['heard_per_s']:.0f} frames/s on "
                       f"{can.get('actual_interface') or can.get('interface')}", "can-silent")
        return None, False
    return silent_since, said


def _note(arm: str, body: str, tag: str) -> None:
    try:
        from hub import notes
        notes.post("armd", body, arm=arm, tag=tag)
    except Exception:                                   # noqa: BLE001 - the status file says it anyway
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--interval-s", type=float, default=2.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    profiles = {a["name"]: a for a in registry.arms()}
    if args.arm not in profiles:
        parser.error(f"unknown arm {args.arm}; have {sorted(profiles)}")
    profile = profiles[args.arm]

    silent_since, said = None, False
    while True:
        status = read_arm(profile)
        write_atomic(STATE / f"{args.arm}.json", status)
        silent_since, said = say_silent_bus(args.arm, profile, status, silent_since, said)
        try:                                        # what the hand held slipped out: listed on the monitor
            from hub import fallen
            fallen.watch_hand(profile, status)
        except Exception:                           # noqa: BLE001 - the status keeps coming whatever happens here
            pass
        if args.once:
            print(json.dumps(status, indent=2))
            return 0
        time.sleep(args.interval_s)


if __name__ == "__main__":
    raise SystemExit(main())
