"""Measure a height by touching it: lower the fingertips slowly until they stop following the command.

The cameras place a thing on the table to about a centimetre, and a cap gripped from above leaves a
few millimetres each side; depth cameras flatten small things into what lies behind them (2026-12-05).
The arm's own joints are read to a fraction of a millimetre. So the height of a surface under the
fingertips - the table here, a rack's deck, a cap's top - is taken by going down onto it:

    measure(arm, max_descent_m)        one slow descent from where the arm is; where the fingertips
                                       stopped while the command went on down

The signal is position, not torque: every cycle (30 Hz, Arm.watching) the fingertips' measured height
is compared with the commanded one. In free air they follow, a little behind; on a surface they stay
where they are while the command goes on, and after STALL_S of that the descent is ended and the arm
holds. Joint torque during motion rises and falls with every start and stop (the reason the load
detectors in this area never proved a touch); it is recorded here, not used.

Small steps do not work on this arm: a 2 mm command is swallowed whole by joint friction (first trial,
2026-12-05: 2.0 mm commanded, 0.0 mm moved, in free air). Hence one continuous descent.

This measures; it guards nothing. The arm's own torque stop and everyone's stop stay as they are.
What was touched is not known from this: look at a picture, or know what stands there.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SPEED_M_S = 0.006       # the descent's average pace (it eases in and out; about 11 mm/s at its fastest)
WINDOW_S = 0.6          # over this long ...
LEAD_M = 0.003          # ... the command fell at least this much ...
RATIO = 0.35            # ... and the fingertips less than this share of it: touched
ARMED_AFTER_M = 0.002   # not before the fingertips have really started down (joint friction holds the start)
CLEAR_M = 0.012         # after a touch, back up this far (less is swallowed by friction)
DEFAULT_TABLE_UP_M = 0.3895


def _up(arm) -> np.ndarray:
    up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    return up / np.linalg.norm(up)


def _still(arm, samples: int = 6, pause_s: float = 0.05) -> dict:
    """The flange, the joints and the joint torques, averaged over a few readings of a standing arm."""
    ee, q, torque = [], [], []
    for _ in range(samples):
        ee.append(arm.ee())
        q.append(arm.q())
        torque.append(arm.torque())
        time.sleep(pause_s)
    return {"ee": np.mean(ee, axis=0), "q": np.mean(q, axis=0), "torque": np.mean(torque, axis=0)}


class Follow:
    """Watches one descent, cycle by cycle: do the fingertips still follow the command down?

    In free air this arm follows 3-6 mm behind, in fits and starts: over any 0.6 s it covered at
    least 60 % of what the command covered (2026-12-05). Standing on the table it covered 16-31 %:
    the joints still creep while the arm bends against the surface. Between the two lies RATIO.
    """

    def __init__(self, height_of, *, window_s=WINDOW_S, lead_m=LEAD_M, ratio=RATIO,
                 armed_after_m=ARMED_AFTER_M, stop=True):
        self.height_of, self.stop = height_of, stop
        self.window_s, self.lead_m, self.ratio, self.armed_after_m = window_s, lead_m, ratio, armed_after_m
        self.rows: list[tuple] = []          # (monotonic s, measured height, commanded height)
        self.touch = None
        self.armed_at = None                 # index of the row at which the fingertips had got going

    def __call__(self, q, command, torque, phase):
        if phase not in ("pre_step", "step", "final_settle"):
            return
        from hub.motion import WatchStop
        now, height, wanted = time.monotonic(), self.height_of(q), self.height_of(command)
        self.rows.append((now, height, wanted))
        first = self.rows[0]
        if self.touch is not None:
            return
        if self.armed_at is None:
            if first[1] - height >= self.armed_after_m:
                self.armed_at = len(self.rows) - 1
            return
        start = next((i for i, r in enumerate(self.rows) if r[0] >= now - self.window_s), None)
        # The whole window must lie after the fingertips got going. An arm breaking away from joint friction
        # moves in a jump or two with a standstill between them, and a window reaching back into that
        # standstill reads like a touch: two of four descents did, 2 mm into free air (2026-12-05).
        if start < self.armed_at:
            return
        then = self.rows[start]
        if now - then[0] < self.window_s * 0.9 or then[2] - wanted < self.lead_m:
            return
        if then[1] - height >= self.ratio * (then[2] - wanted):
            return
        # Touched some time before this window began: walk back to where the fingertips stopped keeping up.
        knee = start
        while knee > self.armed_at and now - self.rows[knee - 1][0] < 3.0:
            earlier = self.rows[knee - 1]
            if earlier[2] - wanted <= 0 or earlier[1] - height >= self.ratio * (earlier[2] - wanted):
                break
            knee -= 1
        self.touch = {"height": float(self.rows[knee][1]), "at_s": self.rows[knee][0] - first[0],
                      "noticed_after_s": now - self.rows[knee][0], "command_ahead_m": height - wanted,
                      "pressed_on_m": float(self.rows[knee][1] - height)}
        if self.stop:
            raise WatchStop("the fingertips stopped following the descent")

    def trace(self, every: int = 3) -> list:
        """The descent as rows of [s, measured mm, commanded mm] below the start, for the record."""
        if not self.rows:
            return []
        t0, h0 = self.rows[0][0], self.rows[0][1]
        return [[round(r[0] - t0, 2), round((h0 - r[1]) * 1000, 2), round((h0 - r[2]) * 1000, 2)]
                for r in self.rows[::every]]


def measure(arm, max_descent_m: float, *, speed_m_s: float = SPEED_M_S, clear_m: float = CLEAR_M,
            log: str | None = None, stop: bool = True) -> dict:
    """Go straight down from the present pose until the fingertips stop following; say where.

    arm: a hub.motion.Arm under your own lease, standing above the thing, its gripper pointing where it
    should point for the touch (straight down for a top surface) and closed or open as it should arrive.
    Start at least a centimetre above the surface: the first 2 mm of travel only arm the measurement.
    Returns `touched`, and when touched `touch` with the fingertips' height along the arm's vertical
    (`tip_up_m`, comparable between touches of the same arm), its height above the table as the profile
    has it (`above_table_model_m`; subtract a touch of the bare table nearby - height_between - for a
    height that does not depend on the model), the flange and fingertip points in the robot frame, and
    how far the command had gone on ahead. The arm ends `clear_m` above the touch, or at the bottom of
    the descent if nothing was met. One descent is at most about 4 cm (one stream of the executor).
    """
    up = _up(arm)
    axis = np.asarray(arm.tool_axis(), float)
    axis /= np.linalg.norm(axis)
    tip_m = float(arm.profile["tool"]["jaw_tip_link6_m"][2])
    table_up = float((arm.profile.get("frame") or {}).get("table_up_m", DEFAULT_TABLE_UP_M))
    start = _still(arm)
    watch = Follow(lambda q: float(np.asarray(arm.fk(q), float) @ up), stop=stop)
    out = {"arm": arm.name, "touched": False, "max_descent_mm": round(max_descent_m * 1000, 1),
           "speed_mm_s": speed_m_s * 1000, "table_up_model_m": table_up,
           "tool_lean_from_down_deg": round(float(np.degrees(np.arccos(np.clip(-axis @ up, -1, 1)))), 1)}
    try:
        with arm.watching(watch):
            moved = arm.move_path([(start["ee"] - up * max_descent_m).tolist()], duration_s=max_descent_m / speed_m_s,
                                  tool_axes=[axis.tolist()])
        stream = moved.get("stream", {})
        if stream.get("contact"):
            out["arm_stopped_itself"] = stream["contact"]
        out["motion_log"] = stream.get("log")
    except Exception as exc:                            # noqa: BLE001 - the reason is the result
        out["stopped"] = f"{type(exc).__name__}: {str(exc)[:300]}"
    time.sleep(0.3)
    now = _still(arm)
    out["descended_mm"] = round(float((start["ee"] - now["ee"]) @ up) * 1000, 2)
    out["trace_s_measured_commanded_mm"] = watch.trace()
    if watch.touch is not None or out.get("arm_stopped_itself"):
        # The height is the one the fingertips had when they stopped keeping up, read while the arm was still
        # moving freely. Standing on the surface afterwards the arm is bent against it and reads lower
        # (2.5 mm lower on the table, first trial).
        seen = watch.touch or {}
        flange_up = seen.get("height", float(now["ee"] @ up))
        flange = now["ee"] + up * (flange_up - float(now["ee"] @ up))
        tip = flange + axis * tip_m
        out["touched"] = True
        out["touch"] = {"tip_up_m": round(float(tip @ up), 5), "flange_up_m": round(flange_up, 5),
                        "above_table_model_m": round(float(tip @ up) - table_up, 5),
                        "flange_m": [round(float(v), 5) for v in flange],
                        "tip_m": [round(float(v), 5) for v in tip],
                        "standing_on_it_flange_up_m": round(float(now["ee"] @ up), 5),
                        "pressed_on_mm": None if not seen else round(seen["pressed_on_m"] * 1000, 2),
                        "command_ahead_mm": None if not seen else round(seen["command_ahead_m"] * 1000, 2),
                        "after_s": None if not seen else round(seen["at_s"], 2),
                        "noticed_after_s": None if not seen else round(seen["noticed_after_s"], 2),
                        "torque_change_Nm": [round(float(v), 3) for v in (now["torque"] - start["torque"])]}
        try:
            arm.move_path([(now["ee"] + up * clear_m).tolist()], duration_s=2.0, tool_axes=[axis.tolist()])
            out["cleared_mm"] = round(float((_still(arm)["ee"] - now["ee"]) @ up) * 1000, 2)
        except Exception as exc:                        # noqa: BLE001
            out["clear_failed"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    elif "stopped" not in out:
        out["note"] = f"nothing met in {out['descended_mm']:.0f} mm: the fingertips followed the descent to its end"
    if log:
        path = Path(log)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as handle:
            handle.write(json.dumps({"unix_s": time.time(), **out}) + "\n")
    return out


def practise(arm, surface_point_m, n: int = 10, *, hover_m: float = 0.02, tolerance_m: float = 0.001,
             name: str = "touch_height", note: str | None = None) -> dict:
    """The drill for this unit (tasks/drill): touch one spot n times and count how often the touch came
    and agreed with the others.

    surface_point_m: a point of the surface in the robot frame (where the fingertips should come down;
    its height may be off by a centimetre). Each trial hovers `hover_m` above the last touch (above
    that point at first), gripper pointing straight down, and measures. A trial is ok when it touched
    and its height is within `tolerance_m` of the median of the run's earlier touches.
    """
    sys.path.insert(0, str(next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file()) / "api" / "tasks" / "drill"))
    import drill
    up = _up(arm)
    tip = float(arm.profile["tool"]["jaw_tip_link6_m"][2])
    point = np.asarray(surface_point_m, float)
    heights: list[float] = []

    def trial(i):
        surface_up = float(np.median(heights)) if heights else float(point @ up)
        over = point + up * (surface_up - float(point @ up))
        arm.move_to(over + up * (hover_m + tip), tolerance_m=0.002, passes=4, tool_axis=-up, solver="position_axis")
        result = measure(arm, hover_m + 0.02)
        if not result["touched"]:
            return {"ok": False, "why": result.get("stopped") or result.get("note", "no touch"), **result}
        height = result["touch"]["tip_up_m"]
        off = None if not heights else height - float(np.median(heights))
        heights.append(height)
        ok = off is None or abs(off) <= tolerance_m
        return {"ok": ok, "why": "" if ok else f"{off * 1000:+.2f} mm from the earlier touches",
                "tip_up_m": height, "off_mm": None if off is None else round(off * 1000, 2),
                "above_table_model_mm": round(result["touch"]["above_table_model_m"] * 1000, 2),
                "pressed_on_mm": result["touch"]["pressed_on_mm"], "noticed_after_s": result["touch"]["noticed_after_s"]}

    out = drill.run(name, trial, n, unit=HERE, arm=arm.name, note=note)
    if heights:
        out["tip_up_m"] = {"median": round(float(np.median(heights)), 5),
                           "sd_mm": round(float(np.std(heights, ddof=1)) * 1000, 3) if len(heights) > 1 else None,
                           "span_mm": round((max(heights) - min(heights)) * 1000, 2)}
    return out


def height_between(touch_low: dict, touch_high: dict) -> float:
    """How much higher the second touch is than the first, metres (both from the same arm): the model's
    table height and most of the arm's own error drop out of the difference."""
    return round(touch_high["touch"]["tip_up_m"] - touch_low["touch"]["tip_up_m"], 5)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--arm", required=True)
    parser.add_argument("--max-descent-mm", type=float, required=True)
    parser.add_argument("--log")
    args = parser.parse_args()
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    sys.path.insert(0, str(root))
    from hub.motion import Arm
    print(json.dumps(measure(Arm(args.arm), args.max_descent_mm / 1000, log=args.log), indent=1))
