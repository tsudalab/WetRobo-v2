"""Teach a route by hand: the arm's motors go off at the fold, a person moves it, and what they did - joints and
gripper - is kept as a named route (routes.save, with the gripper's openings) to be played with routes.play_taught.

    python3 api/move/routes/hand_teach.py teach arm2 inverted_microscope focus_knob --by labowner
        folds check -> the arm's programs stop -> motors off -> "move it now" -> recording until Enter (or the
        file state/routes/<arm>.stop appears) -> the arm back at the fold by hand -> programs back, motors on,
        folded -> the route is saved
    python3 api/move/routes/hand_teach.py play arm2 inverted_microscope focus_knob

Operator, firstbench, 2026-12-15: 「Arm2を私が動かして顕微鏡のつまみ動かすのを覚えて欲しい　畳んで力抜いて」. What that day found, and
why each step is here:

  * The hub has no limp mode: the arm's server keeps the motors holding. So its programs are stopped first (the
    arm's profile gets "_status": "placeholder ...", which the supervisor reads; the file is put back exactly) and
    the arm is spoken to on its CAN interface directly, as admin/site/piper_wiggle.py does.
  * Motors off without a drop: every joint held by MIT at the angle it was found, the stiffness ramped to zero
    over 1.5 s with the damping left on, then DisableArm. At the fold only the wrist sank (29 deg).
  * Motors back on: the programs starting again do not enable them (a fold then fails with "No tracking
    response"). The hub's hold() makes the target where the arm rests, then EnableArm: it moved 0.0 deg.
  * An arm left in its teaching mode (GetArmStatus ctrl_mode 2, e.g. from the button on the arm) ignores every
    command, the gripper too: `back_to_can_control` below.

For a Piper (piper_sdk). Nothing here limits a move; the person holds the arm while it is limp.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import routes  # noqa: E402

ROOT = routes.ROOT
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
KD, KP_HOLD, RATE_HZ = 0.8, 20.0, 100
KEEP_MDEG = 300                 # a sample is kept when a joint moved 0.3 deg since the last kept one
FOLDED_RAD = 0.15               # "at the fold": joints 1-5 within this of zero


def _rad(mdeg: float) -> float:
    return mdeg / 1000.0 * math.pi / 180.0


def _running(*needles: str) -> bool:
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            line = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode()
        except OSError:
            continue
        if all(n in line for n in needles):
            return True
    return False


def _arm_state(arm: str) -> dict:
    return json.loads((ROOT / "state" / f"{arm}.json").read_text())


class Piper:
    """The arm on its CAN interface, for the few things the hub's server does not do."""

    def __init__(self, iface: str):
        from piper_sdk import C_PiperInterface_V2
        self.p = C_PiperInterface_V2(iface)
        self.p.ConnectPort()
        time.sleep(0.6)

    def joints_mdeg(self) -> list[int]:
        m = self.p.GetArmJointMsgs().joint_state
        return [m.joint_1, m.joint_2, m.joint_3, m.joint_4, m.joint_5, m.joint_6]

    def gripper_mm(self) -> float:
        return self.p.GetArmGripperMsgs().gripper_state.grippers_angle / 1000.0

    def enabled(self) -> list[bool]:
        s = self.p.GetArmLowSpdInfoMsgs()
        return [getattr(s, f"motor_{i}").foc_status.driver_enable_status for i in range(1, 7)]

    def ctrl_mode(self) -> int:
        return int(self.p.GetArmStatus().arm_status.ctrl_mode)

    def limp(self) -> dict:
        """Motors off, gently: hold where it is, soften to damping only, then disable."""
        found = self.joints_mdeg()
        if any(self.enabled()):
            n = int(1.5 * RATE_HZ)
            for i in range(n + 1):
                kp = KP_HOLD * (1 - i / n)
                self.p.MotionCtrl_2(0x01, 0x04, 0, 0xAD)            # CAN control, MOVE M, MIT
                for k in range(1, 7):
                    self.p.JointMitCtrl(k, _rad(found[k - 1]), 0.0, kp, KD, 0.0)
                time.sleep(1.0 / RATE_HZ)
            t0 = time.time()
            while any(self.enabled()) and time.time() - t0 < 3:
                self.p.DisableArm(7)
                time.sleep(0.05)
        time.sleep(0.5)
        now = self.joints_mdeg()
        return {"limp": not any(self.enabled()), "sank_deg": [round((a - b) / 1000, 1) for a, b in zip(now, found)]}

    def enable(self) -> bool:
        """Into CAN control and the motors on. Call the hub's hold() first, so the target is where the arm rests."""
        for _ in range(10):
            if self.ctrl_mode() == 1:
                break
            self.p.MotionCtrl_2(0x01, 0x01, 30, 0x00)               # CAN command control, joint mode; no motion
            time.sleep(0.3)
        t0 = time.time()
        while not all(self.enabled()) and time.time() - t0 < 4:
            self.p.EnableArm(7)
            time.sleep(0.05)
        return all(self.enabled())

    def close(self):
        self.p.DisconnectPort()


def record(piper: Piper, stop: Path, max_opening_mm: float, max_s: float = 1800.0) -> tuple[list, list]:
    """(joint angles in rad, gripper openings 0..1) while a person moves the limp arm, until `stop` appears."""
    qs, gs, last, t0 = [], [], None, time.time()
    while not stop.exists() and time.time() - t0 < max_s:
        q = piper.joints_mdeg()
        if last is None or max(abs(a - b) for a, b in zip(q, last)) >= KEEP_MDEG:
            qs.append([_rad(v) for v in q])
            gs.append(min(1.0, max(0.0, piper.gripper_mm() / max_opening_mm)))
            last = q
        time.sleep(0.05)
    return qs, gs


def back_to_can_control(arm: str, token: str) -> dict:
    """An arm that ignores commands because it is in its teaching mode (ctrl_mode 2), or whose motors are off
    after being limp: hold where it rests, CAN control, motors on. The caller holds the lease."""
    from hub.motion import Arm
    robot = Arm(arm, token=token)
    before = list(robot.q())
    robot.hold()
    piper = Piper(_arm_state(arm)["can"]["actual_interface"])
    try:
        was = piper.ctrl_mode()
        on = piper.enable()
        if not on:                                      # leaving the teaching mode drops to standby first
            robot.hold()
            on = piper.enable()
    finally:
        piper.close()
    time.sleep(1.0)
    moved = [round(math.degrees(a - b), 2) for a, b in zip(robot.q(), before)]
    return {"ctrl_mode_was": was, "motors_on": on, "moved_deg": moved}


def teach(arm: str, fixture: str, name: str, by: str, wait_for_enter: bool = True) -> dict:
    from hub import leases
    from hub.motion import Arm
    if arm in leases.all_leases():
        raise SystemExit(f"{arm} is leased: teach it when it is free")
    q = _arm_state(arm).get("q_rad") or []
    if not q or max(abs(v) for v in q[:5]) > FOLDED_RAD:
        raise SystemExit(f"{arm} is not at its fold (joints {[round(v, 2) for v in q]}): park it first, it would drop")
    profile_path = ROOT / "site" / "arms" / f"{arm}.json"
    backup = profile_path.with_suffix(".json.before-teach")
    shutil.copy2(profile_path, backup)
    profile = json.loads(profile_path.read_text())
    max_mm = float((profile.get("gripper") or {}).get("max_opening_m", 0.07)) * 1000
    iface = _arm_state(arm)["can"]["actual_interface"]
    stop = routes.MARKS.parent / f"{arm}.stop"
    stop.parent.mkdir(parents=True, exist_ok=True)
    stop.unlink(missing_ok=True)
    try:
        profile["_status"] = f"placeholder: {by} is teaching {arm} by hand (motors off) - remove this line to bring it back"
        profile_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
        t0 = time.time()
        while (_running("coned.py", f"--arm {arm}") or _running("armproxy.py", f"--arm {arm}")) and time.time() - t0 < 60:
            time.sleep(1)
        time.sleep(1.5)
        piper = Piper(iface)
        try:
            print(json.dumps(piper.limp()), flush=True)
            print(f"{arm} is limp: move it now. Bring it back to its fold, then press Enter here "
                  f"(or: touch {stop}).", flush=True)
            if wait_for_enter:
                import threading
                threading.Thread(target=lambda: (sys.stdin.readline(), stop.touch()), daemon=True).start()
            qs, gs = record(piper, stop, max_mm)
        finally:
            piper.close()
            stop.unlink(missing_ok=True)
    finally:
        shutil.copy2(backup, profile_path)              # exactly as it was: the programs start again
        backup.unlink(missing_ok=True)
    t0 = time.time()
    while not (_running("coned.py", f"--arm {arm}") and _running("armproxy.py", f"--arm {arm}")) and time.time() - t0 < 90:
        time.sleep(1)
    time.sleep(4)
    lease = leases.acquire(arm, by, f"motors back on and fold after teaching {name} by hand", ttl_s=600)
    try:
        back = back_to_can_control(arm, lease["token"])
        folded = Arm(arm, token=lease["token"]).park(duration_s=8.0).get("reached") if back["motors_on"] else False
    finally:
        leases.release(arm, lease["token"])
    saved = routes.save(arm, fixture, name, qs, by, "taught by hand, motors off (hand_teach.py)", grippers=gs)
    return {**saved, "motors": back, "folded": folded,
            "roll_shift_deg": routes.roll_shift_deg(qs) if qs else 0.0}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("teach", "play"):
        s = sub.add_parser(cmd)
        s.add_argument("arm")
        s.add_argument("fixture")
        s.add_argument("name")
        s.add_argument("--by", default=os.environ.get("USER", "operator"))
    a = p.parse_args(argv)
    if a.cmd == "teach":
        print(json.dumps(teach(a.arm, a.fixture, a.name, a.by), indent=1))
        return 0
    from hub import leases
    from hub.motion import Arm
    lease = leases.acquire(a.arm, a.by, f"play the taught route {a.name}", ttl_s=1200)
    try:
        print(json.dumps(routes.play_taught(Arm(a.arm, token=lease["token"]), a.arm, a.fixture, a.name), indent=1))
    finally:
        leases.release(a.arm, lease["token"])
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
