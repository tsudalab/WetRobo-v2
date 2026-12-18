"""The scripts written out in a task's prompt, run offline against a stand-in bench.

A model copies these lines onto the arm, so a mistake in them costs a whole run. The one guarded here is
step 7 of move_microtube_to_hole_grid: carry the held tube over its new hole and lower it in. On 2026-12-12
at 08:17 that step let a tube down past the rack's near edge, over the table, and opened the jaws there.

The bench below is what the runs of 2026-12-11/12 measured: a tube back in its hole stops the hand within a
few mm of the height it was taken from (it hangs by its rim on the deck), the deck beside a hole stops it
about 30 mm above, and past the rack's near edge nothing stops it at all.
"""
import json
import string
import sys
import textwrap
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api/cap/grip-cap-from-above"))
import grip_cap  # noqa: E402

UP = np.array([0.0, 0.70710678, 0.70710678])            # arm3's up
START = np.array([0.30, -0.20, 0.55])                   # the flange where the tube was taken
CARRY = np.array([0.075, 0.0, 0.0])                     # the new hole, five along the row
IN_THE_HOLE_MM, ON_THE_DECK_MM, RACK_EDGE_M = 0.0, 30.0, 0.007


def step_script(task_name, number):
    """The lines of one numbered step, with every {field} filled, ready to compile."""
    task = json.loads((ROOT / "benchmark/tasks" / f"{task_name}.json").read_text())
    fields = {f: f"<{f}>" for _, f, _, _ in string.Formatter().parse(task["prompt"]) if f}
    lines = task["prompt"].format(**fields).splitlines()
    first = next(i for i, l in enumerate(lines) if l.startswith(f"{number}."))
    body = []
    for line in lines[first + 1:]:
        if line[:1].isdigit() or not line.startswith("    "):
            break
        body.append(line)
    return textwrap.dedent("\n".join(body))


def across(v):
    return v - (v @ UP) * UP


class Bench:
    """A rack under the arm, and the arm's own aim: each landing misses by `landing_off_mm` until the last."""
    name = "sim"
    profile = {"frame": {"vertical_m": UP.tolist()}, "tool": {"jaw_tip_link6_m": [0, 0, 0.1358]},
               "gripper": {"max_opening_m": 0.07}}

    def __init__(self, hole_m, landing_off_mm=2.5, misses_every_landing=False):
        self.flange = START.copy()
        self.hole = np.asarray(hole_m, float)           # where the hole really is, not where it was measured
        self.landing_off_mm, self.misses_every_landing = landing_off_mm, misses_every_landing
        self.landings = 0
        self.along = across(self.hole - START)
        self.along = self.along / np.linalg.norm(self.along)

    def tool_axis(self):
        return -UP

    def ee(self):
        return self.flange

    def gripper(self):
        return 0.16                                     # about 11 mm: a tube is in the jaws

    def _stop_mm(self, flange):
        off = across(flange - START) - across(self.hole - START)
        if off @ self.along < -RACK_EDGE_M:             # before the rack's near edge: the table, far below
            return None
        return IN_THE_HOLE_MM if np.linalg.norm(off) <= 0.0055 else ON_THE_DECK_MM

    def _settle(self, goal):
        goal = np.asarray(goal, float)
        stop, wanted = self._stop_mm(goal), (goal - START) @ UP * 1000
        if stop is not None and (goal - self.flange) @ UP < 0 and wanted < stop:
            self.flange = across(goal - START) + START + UP * stop / 1000.0
            return {"status": "contact", "residual_mm": round(stop - wanted, 1)}
        self.flange = goal
        return {"status": "reached", "residual_mm": 0.6}

    def move_path(self, points, **kw):
        return self._settle(points[0])

    def move_to(self, xyz, **kw):
        self.landings += 1
        off = self.landing_off_mm if self.misses_every_landing or self.landings == 1 else 0.0
        return {"residual_mm": self._settle(np.asarray(xyz, float) + self.along * off / 1000.0)["residual_mm"]}


def lower_into_the_hole(hole_off_mm=0.0, **bench):
    """Step 7 against the bench. hole_off_mm: how far the measured hole is from the real one."""
    aimed = START + CARRY - UP * 0.30
    arm = Bench(aimed + np.array([hole_off_mm / 1000.0, 0.0, 0.0]), **bench)
    said = []
    env = {"np": np, "arm": arm, "up": UP, "across": across, "grip_cap": grip_cap,
           "HOLE_M": aimed.tolist(), "TOP": START.tolist(),
           "print": lambda *a: said.append(" ".join(str(x) for x in a))}
    exec(compile(step_script("move_microtube_to_hole_grid", 7), "step7", "exec"), env)
    return "\n".join(said)


def test_a_tube_carried_onto_its_hole_is_let_down_into_it():
    said = lower_into_the_hole()
    assert "IN THE HOLE" in said and "NOTHING UNDER IT" not in said
    assert "try 1" not in said                                      # the first landing and descent were enough


def test_a_landing_that_misses_is_corrected_before_the_descent():
    """move_path alone ends 4-8 mm aside this far out, which is past a row-0 hole; the landing corrects."""
    said = lower_into_the_hole(landing_off_mm=8.0)
    assert "IN THE HOLE" in said and "NOT OVER THE HOLE" not in said


def test_it_does_not_go_down_from_a_landing_it_knows_missed():
    said = lower_into_the_hole(landing_off_mm=8.0, misses_every_landing=True)
    assert said.count("NOT OVER THE HOLE") == 9 and "IN THE HOLE" not in said
    assert "of the height it was taken from" not in said            # it never descended
    assert "NOT IN A HOLE after 9 tries" in said


def test_nothing_under_the_tube_is_never_read_as_the_hole():
    """2026-12-12 08:17: the hand was over the table a hole's width out, and the run opened the jaws there.
    Past the rack's edge the hand goes on down to the commanded depth; in a hole it stops where the tube stood."""
    said = lower_into_the_hole(hole_off_mm=12.0)
    assert "IN THE HOLE" not in said
    assert said.count("NOTHING UNDER IT") == 9 and "NOT IN A HOLE after 9 tries" in said


def test_the_deck_beside_a_hole_is_read_as_the_deck_and_the_offsets_find_the_hole():
    said = lower_into_the_hole(hole_off_mm=-9.0)                    # the real hole is 9 mm nearer: it lands on deck
    first, found = said.index("ON THE DECK"), said.index("IN THE HOLE")
    assert first < found and "NOTHING UNDER IT" not in said         # the deck first, then an offset reaches it


def test_the_step_is_still_a_script_that_compiles():
    compile(step_script("move_microtube_to_hole_grid", 7), "step", "exec")


class Eye:
    """tip-in-cameras, giving the points a run's three looks came back with."""

    def __init__(self, points):
        self.points = list(points)

    def point_on_plane_by_eye(self, arm, words, camera, height_m):
        point = self.points.pop(0)
        return {"ok": point is not None, "picture": "/tmp/eye.jpg", "why": None,
                **({"point_m": list(point)} if point is not None else {})}


class Rack:
    """see/rack-holes, giving a 5x16 grid around the hole the tube was aimed at."""

    def __init__(self, hole_m):
        self.hole = np.asarray(hole_m, float)
        self.along = across(self.hole - START)
        self.along = self.along / np.linalg.norm(self.along)
        self.side = np.cross(UP, self.along)

    def grid(self, rows, cols, arm, rack, cameras=()):
        sites = [{"row": r, "col": c, "open": True,
                  "centre_m": (self.hole + self.along * (c - 6) * 0.013 + self.side * (r - 2) * 0.0128).tolist()}
                 for r in range(rows) for c in range(cols)]
        return {"ok": True, "deck_height_mm": 27.9, "sites": sites}


def check_the_new_hole(points):
    aimed = START + CARRY - UP * 0.30
    arm = Bench(aimed)
    arm.go_home = lambda: None
    said = []
    env = {"np": np, "arm": arm, "up": UP, "across": across, "tic": Eye(points), "rack_holes": Rack(aimed),
           "HOLE_M": aimed.tolist(), "print": lambda *a: said.append(" ".join(str(x) for x in a))}
    try:
        exec(compile(step_script("move_microtube_to_hole_grid", 9), "step9", "exec"), env)
    except SystemExit as exc:
        said.append(f"stopped: {exc}")
    return "\n".join(said)


def _hole():
    return START + CARRY - UP * 0.30


def test_the_final_check_passes_when_three_looks_agree_on_the_hole():
    p = _hole()
    said = check_the_new_hole([p + [0.001, 0, 0], p, p - [0.0015, 0, 0]])
    assert "VERDICT: a tube stands in the new hole" in said and "NO tube was found" not in said


def test_three_looks_that_disagree_are_not_a_tube_in_the_hole():
    """2026-12-11/12: one look put its mark 233, 713, 948 and 1360 mm from the hole in four runs."""
    p = _hole()
    said = check_the_new_hole([p, p + [0.2, 0, 0], p + [0.9, 0, 0]])
    assert "VERDICT: NO tube was found standing in the new hole" in said


def test_an_eye_that_finds_nothing_says_so_before_it_stops():
    said = check_the_new_hole([None, None, None])
    assert said.index("VERDICT: NO tube was found standing in the new hole") < said.index("stopped:")


def test_a_tube_in_the_next_hole_along_is_named_and_failed():
    p = _hole()
    aside = p + (np.cross(UP, across(p - START)) / np.linalg.norm(across(p - START))) * 0.0128
    said = check_the_new_hole([aside, aside, aside])
    assert "VERDICT: NO tube was found standing in the new hole" in said
    assert "stands in row" in said                                  # it says which hole it did find
