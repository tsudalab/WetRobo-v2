"""A firm contact, seen early: the joint torques rose by more than free motion makes them, within two seconds.

Operator, 2026-12-06, after arm1 pressed on arm2's gripper for over a minute: "next time I want it not to hit
hard in the first place (lightly is fine), but that must not narrow the arm's range of motion too much."

Until then the only stop was the absolute torque limit (4, 4, 4, 3, 3, 5 N m, three reads). That day arm1 pushed a
rack and then the other arm's gripper with 1.0-2.3 N m more than before on joint 5 (about 5-12 N at the
fingertips), ten segments in a row, and never reached 3 N m.

What this looks at instead is the *rise*: each joint's torque, less what the arm's own weight explains at that pose
(`expected`, from hub.motion; without it the raw torque), compared with the same quantity WINDOW_S earlier (or at
the start of the move, if that is nearer). Two joints above their RISE_NM at once, or one joint alone above
ALONE times its own, for FOR_S, is a firm contact; the executor then does what it does at the torque limit: stops
once, backs off along the way it came, and returns `contact`. Nothing refuses to start and no pose is ruled out:
an outstretched arm carries more torque, not more rise.

One joint alone has to rise further because a joint can stick and break away by itself: on the first bench run
arm3's joint 5 rose 1.0 N m in free air on the way home (the wrist coming back from far bent, 0.07 rad behind its
command) and that was taken for a contact. A thing in the way loads several joints.

The numbers (measured 2026-12-06, firstbench, four Pipers; scratch analysis of state/motion):
  * free motion, 531 segments of the day's calibration runs: the largest rise was 0.42, 0.66, 0.61, 0.37, 0.72 N m
    (joints 1-5); long carries of a held tube (11-14 s in one move): at most 0.38;
  * the contacts of that day: 1.0-2.5 N m on joint 5 and 1.0-1.3 on joint 3 (arm against arm), 1.6-1.7 on joint 5
    and 1.0 on joint 2 (fingers onto a cap, tilting the tube);
  * a light rack sliding on the table: 0.5 N m, inside free motion. Torque cannot see that; only looking can;
  * closed fingertips pressed on the table (arm3, bench check): the rise grows about 4 N m a second at the pace
    of an ordinary segment, so every 0.1 s of waiting is 0.4 N m more. FOR_S was 0.15 s at first and the stop
    came at 2.0 N m on joint 2; no single read of the 576 free segments was above RISE_NM, so it is 0.05 s now.
Joints 1-3 report about a quarter of their real torque (the arm's own weight fits with a scale of 0.23-0.43), so
0.9 N m there and 0.9 N m on joint 5 are both roughly 5 N at the fingertips. Joint 6 is left out: turning a cap
is its work, and a collision does not load the tool's own axis alone.

Pressing on purpose (seating a tube, turning a cap, shutting a lid, touching for a height) is done inside
`with arm.pressing():` (hub.motion), where this stands aside; so it does inside `arm.watching` and
`arm.tabletop_contact`, whose callers watch the load themselves, and on the way onto the stops at zero.
"""
from __future__ import annotations

from collections import deque

import numpy as np

RISE_NM = np.array([0.7, 0.9, 0.85, 0.6, 0.9, np.inf])
ALONE = 1.5                      # one joint by itself counts from this many times its number
WINDOW_S = 2.0
FOR_S = 0.05
PHASES = ("pre_step", "step", "final_settle")


class FirmContact:
    """Feed it every read of a move; `observe` answers with the rise once it has lasted."""

    def __init__(self, rise_Nm=None, expected=None, window_s: float = WINDOW_S, for_s: float = FOR_S):
        self.limit = RISE_NM.copy() if rise_Nm is None else \
            np.asarray([np.inf if v is None else v for v in np.asarray(rise_Nm, object).tolist()], float)
        self.expected = expected
        self.window_s, self.for_s = float(window_s), float(for_s)
        self.history: deque = deque()
        self.since = None
        self.peak = np.zeros(6)

    def rise(self, now_s: float, q, torque) -> np.ndarray:
        """How far each joint's torque is from where it was a window ago (or at the start of this move)."""
        torque = np.asarray(torque, float)
        own = torque if self.expected is None else torque - np.asarray(self.expected(np.asarray(q, float)), float)
        self.history.append((now_s, own))
        while len(self.history) > 1 and self.history[1][0] <= now_s - self.window_s:
            self.history.popleft()
        rise = np.abs(own - self.history[0][1])
        self.peak = np.maximum(self.peak, np.where(np.isfinite(self.limit), rise, 0.0))
        return rise

    def observe(self, now_s: float, q, torque) -> np.ndarray | None:
        """The rise (six values, N m) once it has stayed above the limit for for_s; None before that."""
        rise = self.rise(now_s, q, torque)
        if not (np.count_nonzero(rise > self.limit) >= 2 or np.any(rise > ALONE * self.limit)):
            self.since = None
            return None
        self.since = now_s if self.since is None else self.since
        return rise if now_s - self.since >= self.for_s else None

    def describe(self, rise) -> dict:
        with np.errstate(invalid='ignore'):
            share = np.where(np.isfinite(self.limit), np.asarray(rise, float) / self.limit, 0.0)
        joint = int(np.argmax(share))
        return {"kind": "firm_rise", "joint": joint + 1, "rise_Nm": [round(float(v), 3) for v in rise],
                "rise_limit_Nm": [None if not np.isfinite(v) else round(float(v), 3) for v in self.limit],
                "note": (f"joint {joint + 1}'s torque rose {float(rise[joint]):.2f} N m within {self.window_s:g} s "
                         f"(free motion stays under {float(self.limit[joint]):.2f}): the arm was pressing on something, "
                         f"stopped and backed off. Look at the pictures before going on; if pressing here is what "
                         f"the step is for (seating, turning a cap, touching), make the move inside "
                         f"`with arm.pressing():`")}


def peak_rise(rows, expected=None, window_s: float = WINDOW_S, for_s: float = FOR_S) -> np.ndarray:
    """The largest rise each joint kept up for for_s over one logged move (the executor's rows, in order): what
    the stop would have seen. For measuring an arm's own free motion (admin/site/measure_free_rise.py)."""
    seen = FirmContact(rise_Nm=np.full(6, np.inf), expected=expected, window_s=window_s, for_s=for_s)
    recent, peak = deque(), np.zeros(6)
    for row in rows:
        if row.get("phase") not in PHASES or "q" not in row or "torque_Nm" not in row:
            continue
        now = float(row["unix_s"])
        recent.append((now, seen.rise(now, row["q"], row["torque_Nm"])))
        while len(recent) > 1 and recent[1][0] <= now - for_s:
            recent.popleft()
        if now - recent[0][0] >= for_s * 0.8:                 # the smallest value of the last for_s was kept up
            peak = np.maximum(peak, np.min([r for _, r in recent], axis=0))
    return peak
