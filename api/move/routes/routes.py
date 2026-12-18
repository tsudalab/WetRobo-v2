"""Routes: the ways an arm has gone, kept by name, and the way back.

A unit since 2026-12-11 (it was hub/routes.py from 12-02): a way of moving, which a better way may replace
(docs/OPERATIONS.md, "What goes in hub/"). The routes it keeps are still the bench's records, in site/routes.

Two needs (operator, 2026-12-02):

- **The same way to the same fixed thing.** A fixture that stays where it is (the microscope) is reached the
  same way every time. A route is kept by name, as many as wanted, for an arm and a fixture:
  site/routes/<arm>/<fixture>/<name>.json, the arm's joint positions along the way, who taught it and how,
  and, if measured, where the fixture was then (its pose in the arm's frame). The microscope's routes are taught by the
  operator by hand; any agent may record a route it thinks the next one will need. Saving under a name that
  exists keeps the old version in history/: nothing is lost and nothing is refused.
- **There and back.** Go somewhere, do something, come back the way you came (a different way each time).
  `mark(arm, "gate")` names the current pose; later `back(robot, "gate")` first returns to where the arm had
  arrived (it may have been pushed while waiting) and then retraces, in reverse, the path the arm really took
  since the mark, read from its own motion records (state/motion/<arm>-<t>, every move's measured joints).

Fixed routes are this bench's records, like its calibrations: measured, attributed, checked by where the
fixture is now. The lab's rule never to replay today's coordinates is about things that move; a route is
replayed as taught, and, given where its fixture is now (anchor_now) and was then, one whose fixture moved is
shifted by the measured displacement and planned again. Nothing here refuses a move.

    import sys; sys.path.insert(0, "<hub>/api/move/routes")      # or your workspace's move/routes
    import routes                                  # (`from hub import routes` gives this same module)
    routes.mark("arm1", "gate", robot)            # robot: hub.motion.Arm with a lease
    ...                                            # go in, image, wait
    routes.back(robot, "gate")                     # back out the way it went
    routes.save_trip("arm1", "inverted_microscope", "stage-centre", "gate", by="labowner")
    routes.play(robot, "arm1", "inverted_microscope", "stage-centre")             # out -> in
    routes.play(robot, "arm1", "inverted_microscope", "stage-centre", reverse=True)  # in -> out
    python3 api/move/routes/routes.py list [--arm arm1]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
# the hub this copy belongs to: the common tree (<hub>/api/move/routes) or a member's working copy of it
ROOT = Path(os.environ.get("WETROBO_HUB") or next(
    (p for p in HERE.parents if (p / "hub" / "vision.py").is_file()), HERE.parents[2]))
sys.path.insert(0, str(ROOT))
ROUTES = ROOT / "site" / "routes"                 # this bench's routes, kept like its calibrations
MARKS = ROOT / "state" / "routes" / "marks"       # a session's named poses
MOTION = ROOT / "state" / "motion"

THIN_M = 0.025          # keep a point of a recorded path each time the flange has gone this far ...
THIN_RAD = 0.15         # ... or a joint has turned this much since the last kept point
SAME_PLACE_M = 0.002    # the fixture within this of where it was taught: replay the joints as taught
SAME_PLACE_DEG = 1.0
ARRIVED_RAD = 0.02      # back(): the arm is still where it arrived if no joint is further than this
Q_PHASES = ("pre_step", "step", "final_settle", "hold_measured")   # motion-record lines that carry the measured q


def _safe(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name or ""):
        raise ValueError(f"names are plain words, digits, - _ . : {name!r}")
    return name


# ---- marks ---------------------------------------------------------------------------------------------------
def mark(arm: str, name: str, robot=None, q=None, by: str = "") -> dict:
    """Name the arm's current pose (or q). Read back with marks(arm)."""
    q = np.asarray(q if q is not None else robot.q(), float)
    path = MARKS / f"{_safe(arm)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        all_ = json.loads(path.read_text())
    except (OSError, ValueError):
        all_ = {}
    rec = {"q": [round(float(v), 5) for v in q], "unix_s": time.time(), "by": by}
    if robot is not None:
        try:
            rec["ee_m"] = [round(float(v), 4) for v in robot.fk(q)]
        except Exception:                               # noqa: BLE001 - the flange is a convenience here
            pass
    all_[_safe(name)] = rec
    path.write_text(json.dumps(all_, indent=1) + "\n")
    return {"arm": arm, "mark": name, **rec}


def marks(arm: str) -> dict:
    try:
        return json.loads((MARKS / f"{_safe(arm)}.json").read_text())
    except (OSError, ValueError):
        return {}


# ---- the path the arm really took -----------------------------------------------------------------------------
def measured_path(arm: str, t0: float, t1: float | None = None) -> list[tuple[float, list[float]]]:
    """(unix_s, q) the arm measured while moving between t0 and t1, from its motion records."""
    t1 = t1 if t1 is not None else time.time()
    out = []
    for path in glob.glob(str(MOTION / f"{_safe(arm)}-*")):
        m = re.search(r"-(\d{9,}\.?\d*)$", os.path.basename(path))
        # a file's mtime can read a few milliseconds behind time.time(): pick files loosely, lines exactly
        if not m or float(m.group(1)) > t1 or os.path.getmtime(path) < t0 - 60:
            continue
        try:
            for line in open(path, errors="replace"):
                d = json.loads(line)
                t = float(d.get("unix_s") or 0)
                if d.get("phase") in Q_PHASES and d.get("q") is not None and t0 <= t <= t1:
                    out.append((t, [float(v) for v in d["q"]]))
        except (OSError, ValueError):
            continue
    return sorted(out)


def thin(qs: list, fk=None, step_m: float = THIN_M, step_rad: float = THIN_RAD) -> list[list[float]]:
    """A few points along a joint path: the first, the last, and one whenever the flange went step_m (with fk)
    or a joint turned step_rad since the last kept one."""
    if not qs:
        return []
    kept = [list(qs[0])]
    for q in qs[1:-1]:
        last = np.asarray(kept[-1])
        far = float(np.max(np.abs(np.asarray(q) - last))) >= step_rad
        if not far and fk is not None:
            far = float(np.linalg.norm(np.asarray(fk(q)) - np.asarray(fk(last)))) >= step_m
        if far:
            kept.append(list(q))
    if len(qs) > 1:
        kept.append(list(qs[-1]))
    return kept


def path_since(arm: str, mark_name: str, fk=None, until: float | None = None) -> list[list[float]]:
    """The arm's path from a mark to now (or until): the mark's pose, then the measured path, thinned."""
    m = marks(arm).get(mark_name)
    if m is None:
        raise KeyError(f"{arm} has no mark {mark_name!r} (marks: {sorted(marks(arm))})")
    qs = [m["q"]] + [q for _, q in measured_path(arm, float(m["unix_s"]), until)]
    return thin(qs, fk)


def _go(robot, qs: list, duration_s: float) -> list[dict]:
    steps = []
    for q in qs:
        r = robot.move_joints_to(q, duration_s=duration_s)
        steps.append({"to_q": [round(float(v), 4) for v in q], "contact": (r or {}).get("contact") if isinstance(r, dict) else None})
        if steps[-1]["contact"]:
            break                                       # pressed on something: the caller looks and decides
    return steps


def back(robot, mark_name: str, duration_s: float = 4.0) -> dict:
    """Retrace, in reverse, the path the arm took since the mark: first back to where it arrived (it may have
    been pushed while it waited), then each kept point to the mark. Stops at a contact and says where."""
    arm = robot.name
    path = path_since(arm, mark_name, getattr(robot, "fk", None))
    now = np.asarray(robot.q(), float)
    steps = []
    if path and float(np.max(np.abs(now - np.asarray(path[-1])))) > ARRIVED_RAD:
        steps += [{"what": "back to where it arrived", **s} for s in _go(robot, [path[-1]], duration_s)]
    if not (steps and steps[-1].get("contact")):
        steps += [{"what": "retrace", **s} for s in _go(robot, list(reversed(path[:-1])), duration_s)]
    reached = bool(steps) and not steps[-1].get("contact")
    return {"arm": arm, "mark": mark_name, "points": len(path), "steps": steps,
            "back_at_mark": reached or not path[:-1], "q_now": [round(float(v), 4) for v in robot.q()]}


# ---- named routes --------------------------------------------------------------------------------------------
def route_path(arm: str, fixture: str, name: str) -> Path:
    return ROUTES / _safe(arm) / _safe(fixture) / f"{_safe(name)}.json"


def save(arm: str, fixture: str, name: str, waypoints_q: list, by: str, how: str, anchor: dict | None = None,
         note: str = "", grippers: list | None = None) -> dict:
    """Keep a route (joint positions from outside the fixture to inside it). An existing route of the same name
    goes to history/ first. grippers: the gripper's opening (0..1) at each point, for a route that also works the
    hand (taught by hand: hand_teach.py; played with play_taught)."""
    if grippers is not None and len(grippers) != len(waypoints_q):
        raise ValueError("grippers: one opening per waypoint")
    path = route_path(arm, fixture, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        hist = path.parent / "history"
        hist.mkdir(exist_ok=True)
        old = json.loads(path.read_text())
        (hist / f"{name}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(old.get('unix_s', time.time())))}.json"
         ).write_text(path.read_text())
    rec = {"arm": arm, "fixture": fixture, "name": name, "waypoints_q": [[round(float(v), 5) for v in q]
                                                                          for q in waypoints_q],
           "by": by, "how": how, "note": note, "anchor": anchor, "unix_s": time.time(),
           "when": time.strftime("%Y-%m-%d %H:%M"),
           **({"grippers": [round(float(g), 3) for g in grippers]} if grippers is not None else {})}
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    return {"saved": str(path.relative_to(ROOT)), "points": len(rec["waypoints_q"])}


def save_trip(arm: str, fixture: str, name: str, since_mark: str, by: str, fk=None, anchor: dict | None = None,
              note: str = "") -> dict:
    """Keep the path the arm took since a mark as a named route (an agent's run that worked, or a person's)."""
    return save(arm, fixture, name, path_since(arm, since_mark, fk), by, f"recorded from a run since mark "
                f"{since_mark!r}", anchor, note)


def load(arm: str, fixture: str, name: str) -> dict:
    return json.loads(route_path(arm, fixture, name).read_text())


def listing(arm: str | None = None, fixture: str | None = None) -> list[dict]:
    out = []
    for path in sorted(ROUTES.glob("*/*/*.json")):
        a, f = path.parent.parent.name, path.parent.name
        if (arm and a != arm) or (fixture and f != fixture):
            continue
        try:
            r = json.loads(path.read_text())
        except ValueError:
            continue
        out.append({"arm": a, "fixture": f, "name": r.get("name"), "points": len(r.get("waypoints_q") or []),
                    "by": r.get("by"), "how": r.get("how"), "when": r.get("when"), "note": r.get("note", ""),
                    "anchored": bool(r.get("anchor"))})
    return out


# ---- where the fixture is ------------------------------------------------------------------------------------
# A route may carry where its fixture was when it was taught (anchor: {"T_arm_fixture": 4x4 in the arm's frame,
# "how": ...}), measured however the lab measures that fixture (reviewed points on it in two calibrated cameras,
# a reference picture).
def displacement(then: dict, now: dict) -> tuple[np.ndarray, float, float]:
    """(D, metres, degrees): D carries a pose taught relative to the fixture to where the fixture is now."""
    A, B = np.asarray(then["T_arm_fixture"], float), np.asarray(now["T_arm_fixture"], float)
    D = B @ np.linalg.inv(A)
    angle = float(np.degrees(np.arccos(np.clip((np.trace(D[:3, :3]) - 1) / 2, -1, 1))))
    return D, float(np.linalg.norm(B[:3, 3] - A[:3, 3])), angle


def play(robot, arm: str, fixture: str, name: str, reverse: bool = False, anchor_now: dict | None = None,
         duration_s: float = 4.0) -> dict:
    """Go along a named route (reverse: from inside out). Given where the fixture is now (anchor_now,
    {"T_arm_fixture": ...}) and a route that recorded where it was: unmoved, the joints are replayed as taught;
    moved, the route's flange poses are carried by the displacement and planned again through the hub's planner.
    Without them it is replayed as taught."""
    r = load(arm, fixture, name)
    qs = [list(q) for q in r["waypoints_q"]]
    if reverse:
        qs = qs[::-1]
    shifted = None
    if anchor_now and r.get("anchor"):
        D, metres, degrees = displacement(r["anchor"], anchor_now)
        shifted = {"moved_mm": round(metres * 1000, 1), "turned_deg": round(degrees, 2)}
        if metres > SAME_PLACE_M or degrees > SAME_PLACE_DEG:
            moved = [D @ _pose_matrix(robot, q) for q in qs]
            points = [P[:3, 3].tolist() for P in moved]
            rotations = [P[:3, :3].tolist() for P in moved]
            plan = robot.plan_path(points, tool_rotations=rotations)
            result = robot.move_path(points, tool_rotations=rotations, duration_s=duration_s * max(1, len(points)))
            return {"route": name, "reverse": reverse, "shifted": shifted, "plan_valid": plan.get("valid"),
                    "result": result}
    steps = []
    if qs and float(np.max(np.abs(np.asarray(robot.q()) - np.asarray(qs[0])))) > ARRIVED_RAD:
        steps += _go(robot, [qs[0]], duration_s)          # to the route's start first
    if not (steps and steps[-1].get("contact")):
        steps += _go(robot, qs[1:], duration_s)
    return {"route": name, "reverse": reverse, "as_taught": True, "fixture": shifted, "steps": steps,
            "completed": not (steps and steps[-1].get("contact"))}


# ---- a route taught by hand, played as it was shown --------------------------------------------------------------
# Operator, 2026-12-15: arm2 was moved by hand to the microscope's focus knob and asked to do it again. Three things
# that day's replays found:
#  * point by point (_go: move_joints_to waits for the arm to stand still at each) took 21 s a point; streamed
#    through the kept points, one executor call per stretch between gripper changes, 94 points took 3 minutes;
#  * the wrist roll went to 206 deg under the hand and is commanded only to about 169: every stretch aiming above
#    stalled ("No tracking response"), which looked like the knob holding the hand. With the whole roll shifted
#    down the route played without one stall and turned the knob as taught - what is gripped is round;
#  * a softer wrist alone changed nothing; it is kept for the stretches at the fixture, where the hand is on it.
ROLL_LIMIT_DEG = 165.0      # joint 6 is commanded up to here (arm4 measured free to 168.8 deg, 2026-12-04)
TAUGHT_STEP_RAD = 0.12      # a taught point is kept when a joint turned this much since the last kept one ...
TAUGHT_GRIP_STEP = 0.08     # ... or the gripper's opening changed this much
SOFT_WRIST_KP = (3.0, 3.0, 4.0)


def roll_shift_deg(waypoints_q: list, limit_deg: float = ROLL_LIMIT_DEG) -> float:
    """How far the whole wrist roll must come down for the route's largest roll to be commandable (0: none)."""
    top = max(float(np.degrees(q[5])) for q in waypoints_q)
    return 0.0 if top <= limit_deg else -float(np.ceil((top - limit_deg) / 5.0) * 5.0)


def taught_points(waypoints_q: list, grippers: list, shift_deg: float = 0.0) -> list[tuple[np.ndarray, float]]:
    """The points to play: thinned by joint travel and by a change of the gripper, the roll shifted."""
    kept = []
    for i, (q, g) in enumerate(zip(waypoints_q, grippers)):
        q = np.asarray(q, float).copy()
        q[5] += np.radians(shift_deg)
        if not kept or i == len(waypoints_q) - 1 or float(np.max(np.abs(q - kept[-1][0]))) >= TAUGHT_STEP_RAD \
                or abs(float(g) - kept[-1][1]) >= TAUGHT_GRIP_STEP:
            kept.append((q, float(g)))
    return kept


def stretches(kept: list, start: int = 0) -> list[list]:
    """Runs of points between gripper changes: each is streamed in one go and ends where the gripper is set."""
    out, cur = [], [kept[start]]
    for item in kept[start + 1:]:
        cur.append(item)
        if abs(item[1] - cur[-2][1]) >= TAUGHT_GRIP_STEP:
            out.append(cur)
            cur = [item]
    if len(cur) > 1:
        out.append(cur)
    return out


def play_taught(robot, arm: str, fixture: str, name: str, start: int | None = None, speed_rad_s: float = 0.2,
                soft_wrist: bool = True, fold: bool = True) -> dict:
    """Play a route taught by hand, hand and all: from its first point (start=None; or the index of a kept point),
    streamed stretch by stretch with the gripper set where it changed, the wrist soft while at the fixture, then
    folded. A stretch the arm cannot follow is said ("stalled") and the next one goes on; nothing here refuses."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        import hub.motion as hm                         # its MOTION_KP is what a streamed segment is driven with
    except ImportError:                                 # a toy arm in a test: nothing to soften
        hm = None
    r = load(arm, fixture, name)
    if not r.get("grippers"):
        raise ValueError(f"route {name!r} has no gripper openings: play it with routes.play")
    shift = roll_shift_deg(r["waypoints_q"])
    kept = taught_points(r["waypoints_q"], r["grippers"], shift)
    runs = stretches(kept, start or 0)
    normal = hm.MOTION_KP.copy() if hm else None
    soft = None
    if hm:
        soft = normal.copy()
        soft[3:] = SOFT_WRIST_KP
    done, t0 = [], time.time()
    try:
        with robot.pressing():                          # working a knob presses: the early stop stands aside
            robot.grip(kept[start or 0][1])
            for i, run in enumerate(runs):
                at_fixture = soft_wrist and 0 < i < len(runs) - 1
                if hm:
                    hm.MOTION_KP = soft if at_fixture else normal
                qs = [q for q, _ in run]
                knots = [np.asarray(robot.q(), float)] + qs
                seconds = max(1.0, sum(float(np.max(np.abs(b - a))) for a, b in zip(knots, knots[1:])) / speed_rad_s)
                try:
                    out = robot._stream(qs[-1], seconds, waypoints=qs[:-1] if len(qs) > 1 else None)
                except RuntimeError as exc:
                    out = {"stalled": str(exc)[:90]}
                done.append({"stretch": i + 1, "points": len(qs), "seconds": round(seconds, 1), "soft": at_fixture,
                             "contact": out.get("contact"), "stalled": out.get("stalled")})
                robot.grip(run[-1][1])
    finally:
        if hm:
            hm.MOTION_KP = normal
    folded = robot.park().get("reached") if fold else None
    return {"route": name, "roll_shift_deg": shift, "kept_points": len(kept), "stretches": done,
            "stalled": sum(1 for d in done if d["stalled"]), "seconds": round(time.time() - t0, 1), "folded": folded}


def _pose_matrix(robot, q) -> np.ndarray:
    pose = robot._fk_pose(q)
    T = np.eye(4)
    T[:3, :3] = np.asarray(pose.rotation().as_matrix(), float)
    T[:3, 3] = np.asarray(pose.translation(), float)
    return T


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("list")
    s.add_argument("--arm")
    s.add_argument("--fixture")
    s = sub.add_parser("marks")
    s.add_argument("arm")
    a = p.parse_args(argv)
    if a.command == "list":
        print(json.dumps(listing(a.arm, a.fixture), indent=1, ensure_ascii=False))
    else:
        print(json.dumps(marks(a.arm), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
