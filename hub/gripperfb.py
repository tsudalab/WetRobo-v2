"""The gripper's own feedback, read straight off the CAN bus.

The stock Piper gripper reports its travel, its motor effort and a status byte in
one CAN frame (0x2A8) about ten times a second. The effort is the closest thing to
grip force this hardware gives: with nothing between the fingers it stays near zero
once closed; closing on an object, it rises and stays up. The arm server does not
pass it over RPC, and that server is never restarted while an arm is in use, so the
hub listens to the bus itself — socketcan lets any number of readers share an
interface, and a reader cannot command anything.

    python3 hub/gripperfb.py --arm arm1        # a few readings
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FEEDBACK_CAN_ID = 0x2A8
MAX_TRAVEL_UM = 70000


def interface_for(arm_name: str) -> str:
    from hub import registry
    profile = {a["name"]: a for a in registry.arms()}[arm_name]
    if profile.get("can_serial"):
        return registry.arm_can(profile)["interface"]
    port = profile["can_usb_port"]
    live = registry.can_interfaces().get(port)
    if live:
        return live["interface"]
    return registry.DEVICES["can_adapters"][port]["interface"]


def max_travel_um(arm_name: str) -> float:
    """The gripper's full opening, from the arm's profile (gripper.max_opening_m; the stock gripper's 70 mm if unset)."""
    from hub import registry
    profile = {a["name"]: a for a in registry.arms()}.get(arm_name, {})
    return float((profile.get("gripper") or {}).get("max_opening_m", MAX_TRAVEL_UM / 1e6)) * 1e6


def read(arm_name: str, timeout_s: float = 0.3) -> dict:
    """The newest gripper frame: travel, effort in N m, status, and its age."""
    import can
    bus = can.interface.Bus(channel=interface_for(arm_name), interface="socketcan",
                            can_filters=[{"can_id": FEEDBACK_CAN_ID, "can_mask": 0x7FF}])
    try:
        newest = bus.recv(timeout=timeout_s)
        while newest is not None:
            later = bus.recv(timeout=0.0)
            if later is None:
                break
            newest = later
    finally:
        bus.shutdown()
    if newest is None:
        raise RuntimeError(f"no gripper feedback on {interface_for(arm_name)} within {timeout_s} s")
    data = bytes(newest.data)
    travel = int.from_bytes(data[0:4], "big", signed=True)
    effort = int.from_bytes(data[4:6], "big", signed=True) * 0.001
    full = max_travel_um(arm_name)
    return {"open_ratio": round(max(0.0, min(1.0, travel / full)), 4),
            "effort_Nm": round(effort, 3), "status": data[6] if len(data) > 6 else None,
            "age_s": round(time.time() - newest.timestamp, 3)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm", default="arm1")
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args()
    for _ in range(args.count):
        print(json.dumps(read(args.arm)))
        time.sleep(0.3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
