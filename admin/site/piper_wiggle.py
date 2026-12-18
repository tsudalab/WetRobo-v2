"""Check that a Piper on a CAN interface answers and moves: turn one joint a few degrees and back.

    python admin/site/piper_wiggle.py can0          # +5 deg on joint 6 (wrist roll) and back
    python admin/site/piper_wiggle.py can1 --deg 8
    python admin/site/piper_wiggle.py can0 --read   # state only, nothing sent but the SDK's queries

Goes straight to the arm with piper_sdk (not through the hub's arm server), so it works before the
hub's registry knows the adapter.

No drop on release. An arm found limp rests on its own stops at about joint 2 = -2 deg and joint 3 =
+1 deg. In joint mode the arm's firmware will not hold joint 2 below 0 or joint 3 above 0, so enabling
the arm in joint mode lifts it ~2 deg and releasing it drops it back (2026-11-24). Instead all six motors
are driven with their own MIT command (position + stiffness + damping), each held at the angle it was
found, only the turned joint moving; before the torque goes off every stiffness is ramped to zero with the
damping left on, so nothing falls. (Torque on the turned joint alone, --one, stopped short or did not come
back on all four arms; with all six held they turned 4.85-4.92 deg, came back within 0.07 deg and moved
under 0.1 deg on release.)

An arm found holding (all motors on) is moved in joint mode and left holding.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time

from piper_sdk import C_PiperInterface_V2

SETTLE_TOL_MDEG = 500          # "back at the found angle": within 0.5 deg
SPEED_PCT = 20                 # joint mode
KP, KD = 30.0, 0.8             # MIT stiffness (Nm/rad) and damping. The SDK's reference kp of 10 left can1's
                               # wrist stuck until the target was 3 deg ahead, then it slid 3 deg at once
KP_PUSH = 80.0                 # stiffness reached, step by step, when a joint has not arrived
RATE_HZ = 100


def rad(mdeg: int) -> float:
    return mdeg / 1000.0 * math.pi / 180.0


class Piper:
    def __init__(self, iface: str):
        self.p = C_PiperInterface_V2(iface)
        self.p.ConnectPort()
        time.sleep(0.3)

    def joints(self) -> list[int]:
        m = self.p.GetArmJointMsgs().joint_state
        return [m.joint_1, m.joint_2, m.joint_3, m.joint_4, m.joint_5, m.joint_6]

    def enabled(self) -> list[bool]:
        s = self.p.GetArmLowSpdInfoMsgs()
        return [getattr(s, f'motor_{i}').foc_status.driver_enable_status for i in range(1, 7)]

    # --- one joint, MIT ---------------------------------------------------------------------------
    def mit(self, joint: int, pos_mdeg: float, kp: float = KP, kd: float = KD) -> None:
        self.p.MotionCtrl_2(0x01, 0x04, 0, 0xAD)              # CAN control, MOVE M, MIT
        self.p.JointMitCtrl(joint, rad(pos_mdeg), 0.0, kp, kd, 0.0)

    def mit_ramp(self, joint: int, a_mdeg: float, b_mdeg: float, seconds: float,
                 kp_from: float = KP, kp_to: float = KP) -> list[int]:
        """Move the target from a to b (and the stiffness from kp_from to kp_to) linearly over `seconds`."""
        n = max(1, int(seconds * RATE_HZ))
        for i in range(n + 1):
            f = i / n
            self.mit(joint, a_mdeg + (b_mdeg - a_mdeg) * f, kp_from + (kp_to - kp_from) * f)
            time.sleep(1.0 / RATE_HZ)
        return self.joints()

    def arrive(self, joint: int, target_mdeg: float) -> tuple[list[int], float]:
        """Hold `target`; while the joint is not there, stiffen it in steps up to KP_PUSH (friction).
        Returns the joints measured and the stiffness it ended with."""
        kp = KP
        now = self.mit_ramp(joint, target_mdeg, target_mdeg, 0.5, kp, kp)
        while abs(now[joint - 1] - target_mdeg) > SETTLE_TOL_MDEG and kp < KP_PUSH:
            nxt = min(KP_PUSH, kp + 10.0)
            now = self.mit_ramp(joint, target_mdeg, target_mdeg, 0.4, kp, nxt)
            kp = nxt
        return now, kp

    def enable_one(self, joint: int, timeout_s: float = 5.0) -> list[bool]:
        t0 = time.time()
        while not self.enabled()[joint - 1] and time.time() - t0 < timeout_s:
            self.p.EnableArm(joint)
            time.sleep(0.05)
        return self.enabled()

    def turn_one(self, joint: int, deg: float) -> dict:
        """Torque on `joint` only; turn it by `deg` and back; ramp its stiffness to zero; torque off."""
        found = self.joints()
        a = found[joint - 1]
        out = {'enabled': self.enable_one(joint)}
        self.mit_ramp(joint, a, a, 0.3)                                   # hold where it is
        turned = self.mit_ramp(joint, a, a + deg * 1000, 1.5)
        turned, _ = self.arrive(joint, a + deg * 1000)
        out['turned_mdeg'] = turned
        out[f'joint{joint}_moved_deg'] = round((turned[joint - 1] - a) / 1000, 2)
        self.mit_ramp(joint, a + deg * 1000, a, 1.5)
        back, kp = self.arrive(joint, a)
        out['back_off_found_deg'] = round((back[joint - 1] - a) / 1000, 2)
        out['stiffness_used'] = kp
        before = self.joints()
        self.mit_ramp(joint, a, a, 1.0, kp_from=kp, kp_to=0.0)          # soften: damping only
        t1 = time.time()
        while self.enabled()[joint - 1] and time.time() - t1 < 3:
            self.p.DisableArm(joint)
            time.sleep(0.05)
        self.p.MotionCtrl_2(0x01, 0x01, SPEED_PCT, 0x00)                  # leave it in joint mode, as found
        time.sleep(1.0)
        after = self.joints()
        out['moved_while_releasing_deg'] = [round((x - y) / 1000, 2) for x, y in zip(after, before)]
        out['other_joints_moved_overall_deg'] = [round((x - y) / 1000, 2) if i != joint - 1 else None
                                                 for i, (x, y) in enumerate(zip(after, found))]
        out['enabled_after'] = self.enabled()
        return out

    def turn_all(self, joint: int, deg: float, kp_hold: float = 20.0, end_mdeg: float | None = None,
                 on_turned=None, hold_turned_s: float = 2.5) -> dict:
        """For firmware that will not run one joint alone (S-V1.8-2 on the arms added 2026-11-24): torque on
        all six, every joint held by MIT at the angle it was found (no joint-mode lift), `joint` turned and
        back, then every stiffness ramped to zero before the torque goes off."""
        found = self.joints()
        t0 = time.time()
        while not all(self.enabled()) and time.time() - t0 < 5:
            self.p.EnableArm(7)
            time.sleep(0.05)
        out = {'enabled_all': self.enabled()}

        def run(target_j: float, seconds: float, kp_from: float, kp_to: float, a_j: float | None = None):
            n = max(1, int(seconds * RATE_HZ))
            for i in range(n + 1):
                f = i / n
                self.p.MotionCtrl_2(0x01, 0x04, 0, 0xAD)
                for k in range(1, 7):
                    if k == joint:
                        start = target_j if a_j is None else a_j
                        pos = start + (target_j - start) * f
                        kp = KP * (1 - f) if kp_to == 0.0 else KP          # softened with the rest at the end
                    else:
                        pos, kp = found[k - 1], kp_from + (kp_to - kp_from) * f
                    self.p.JointMitCtrl(k, rad(pos), 0.0, kp, KD, 0.0)
                time.sleep(1.0 / RATE_HZ)
            return self.joints()

        a = found[joint - 1]
        run(a, 0.5, kp_hold, kp_hold)
        turned = run(a + deg * 1000, 1.5, kp_hold, kp_hold, a_j=a)
        turned = run(a + deg * 1000, 1.0, kp_hold, kp_hold)
        if on_turned is not None:                 # must not block: the hold below keeps commanding the arm
            on_turned()
            turned = run(a + deg * 1000, hold_turned_s, kp_hold, kp_hold)
        out['turned_mdeg'] = turned
        out[f'joint{joint}_moved_deg'] = round((turned[joint - 1] - a) / 1000, 2)
        end = a if end_mdeg is None else end_mdeg    # where the joint was before an earlier try left it short
        back = run(end, 1.5, kp_hold, kp_hold, a_j=a + deg * 1000)
        back = run(end, 1.0, kp_hold, kp_hold)
        out['back_off_found_deg'] = round((back[joint - 1] - end) / 1000, 2)
        before = self.joints()
        run(end, 1.5, kp_hold, 0.0)                                       # soften everything: damping only
        t1 = time.time()
        while any(self.enabled()) and time.time() - t1 < 3:
            self.p.DisableArm(7)
            time.sleep(0.05)
        self.p.MotionCtrl_2(0x01, 0x01, SPEED_PCT, 0x00)
        time.sleep(1.0)
        after = self.joints()
        out['moved_while_releasing_deg'] = [round((x - y) / 1000, 2) for x, y in zip(after, before)]
        out['other_joints_moved_overall_deg'] = [round((x - y) / 1000, 2) if i != joint - 1 else None
                                                 for i, (x, y) in enumerate(zip(after, found))]
        out['enabled_after'] = self.enabled()
        return out

    # --- whole arm, joint mode (for an arm found holding) -----------------------------------------
    def hold_all(self, target: list[int], seconds: float) -> list[int]:
        t0 = time.time()
        while time.time() - t0 < seconds:
            self.p.MotionCtrl_2(0x01, 0x01, SPEED_PCT, 0x00)
            self.p.JointCtrl(*[int(v) for v in target])
            time.sleep(0.02)
        return self.joints()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('iface', nargs='?', default='can0')
    ap.add_argument('--deg', type=float, default=5.0, help='how far to turn the joint (deg)')
    ap.add_argument('--joint', type=int, default=6, choices=range(1, 7), help='which joint (default 6, the wrist roll)')
    ap.add_argument('--read', action='store_true', help='only read the state')
    ap.add_argument('--one', action='store_true', help='torque on the turned joint only (falls back to all six when it '
                    'stops short or does not come back, as it did on all four arms, 2026-11-24)')
    a = ap.parse_args(argv)

    arm = Piper(a.iface)
    found, was_enabled = arm.joints(), arm.enabled()
    st = arm.p.GetArmStatus().arm_status
    out = {'iface': a.iface, 'found_mdeg': found, 'enabled_found': was_enabled,
           'err_code': st.err_code, 'arm_status': st.arm_status, 'ctrl_mode': st.ctrl_mode}
    if a.read:
        print(json.dumps(out, default=str))
        return 0
    if all(was_enabled):
        turned = list(found)
        turned[a.joint - 1] += int(a.deg * 1000)
        out['turned_mdeg'] = arm.hold_all(turned, 3.0)
        out['back_mdeg'] = arm.hold_all(found, 3.0)
    elif not a.one:
        out['all_joints'] = arm.turn_all(a.joint, a.deg)
    else:
        out.update(arm.turn_one(a.joint, a.deg))
        moved, back = abs(out.get(f'joint{a.joint}_moved_deg', 0.0)), abs(out.get('back_off_found_deg', 0.0))
        if moved < 0.8 * abs(a.deg) or back > SETTLE_TOL_MDEG / 1000:
            out['one_joint_alone'] = (f'moved {moved:.2f} of {abs(a.deg):.2f} deg, back within {back:.2f}: '
                                      'holding all six instead')
            time.sleep(0.5)
            out['all_joints'] = arm.turn_all(a.joint, a.deg, end_mdeg=found[a.joint - 1])
    print(json.dumps(out, default=str, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
