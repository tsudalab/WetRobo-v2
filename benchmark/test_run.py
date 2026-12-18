import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run  # noqa: E402


def test_where_the_thing_lies_is_measured_by_the_bench(monkeypatch):
    from hub import mcp_server
    found = {"clear plastic tube": [], "clear tube": [{"table_m": [0.23, 0.06, 0.014], "elongation": 3.0},
                                                      {"table_m": [0.21, 0.05, 0.014], "elongation": 1.1},
                                                      {"table_m": [0.45, 0.30, 0.014], "elongation": 3.5}]}
    monkeypatch.setattr(mcp_server, "tool_marks", lambda a: {"marks": found[a["text"]]})
    rule = {"camera": "phone5", "texts": ["clear plastic tube", "clear tube"], "target_table": [0.21, 0.05],
            "within_m": 0.03, "min_elongation": 2.0}
    got = run.placed_at("arm1", rule)
    assert got["ok"] and got["found_table_m"] == [0.23, 0.06, 0.014] and "2.2 cm" in got["why"]   # not the round one
    assert run.placed_at("arm1", {**rule, "within_m": 0.01})["ok"] is False
    assert run.placed_at("arm1", {**rule, "texts": ["clear plastic tube"]})["ok"] is None          # found nothing


def test_every_task_s_prompt_fills_in_from_its_place_file_s_keys():
    """A task file's {names} are the place file's keys (its "needs" lists them): a name the place does not give
    would stop the run at its first line. Checked with every name given a value."""
    import json
    import string
    tasks = Path(run.__file__).resolve().parent / "tasks"
    for path in sorted(tasks.glob("*.json")):
        task = json.loads(path.read_text())
        if "prompt" not in task:                        # its words come from elsewhere (zero_and_lift: a hub task)
            continue
        names = {n for _, n, _, _ in string.Formatter().parse(task["prompt"]) if n}
        if not task.get("place_file"):
            assert not names, f"{path.name}: {names} with no place file"
            continue
        assert all(n in task["needs"] for n in names), f"{path.name}: {sorted(n for n in names if n not in task['needs'])} not in needs"
        task["prompt"].format(**{n: 0 for n in names})


def test_the_move_task_is_judged_by_where_the_tube_lies():
    import json
    task = json.loads((Path(run.__file__).resolve().parent / "tasks" / "move_lying_tube_to_target.json").read_text())
    assert task["placed_at"]["within_m"] == 0.03 and "target_table" in task["needs"]
    assert "carry_held_lying_to_table" in task["prompt"] and "{target_f}" in task["prompt"]


def test_a_thing_sam_cannot_see_is_judged_by_its_two_ends_by_eye(monkeypatch):
    unit = str(Path(run.__file__).resolve().parent.parent / "api" / "see" / "tip-in-cameras")
    sys.path.insert(0, unit)
    import tip_in_cameras
    asked = []

    def ends(arm, words, cameras=None, height_m=None, model=None, **_):
        asked.append((arm, list(words), cameras, height_m, model))
        return {"ok": True, "table_m": [0.215, 0.11, 0.014], "length_m": 0.102, "model": "eye", "pictures": []}
    monkeypatch.setattr(tip_in_cameras, "ends_by_eye", ends)
    rule = {"ends": ["the cap", "the far end"], "cameras": ["front", "side"], "target_table": [0.20, 0.10],
            "within_m": 0.03, "model": "gemma4-31b"}      # one yardstick, whatever model the run is given
    got = run.placed_at("arm3", rule)
    assert got["ok"] and "1.8 cm from the target (the middle of 3 of 3 looks at its two ends by eye" in got["why"]
    assert asked == [("arm3", ["the cap", "the far end"], ["front", "side"], 0.014, "gemma4-31b")] * run.LOOKS
    monkeypatch.setattr(tip_in_cameras, "ends_by_eye", lambda *a, **k: {"ok": False, "why": "end 1: no point"})
    assert run.placed_at("arm3", rule)["ok"] is None                                   # not judged, not failed


def test_one_look_among_three_does_not_decide_where_the_thing_lies(monkeypatch):
    unit = str(Path(run.__file__).resolve().parent.parent / "api" / "see" / "tip-in-cameras")
    sys.path.insert(0, unit)
    import tip_in_cameras
    rule = {"ends": ["the cap", "the far end"], "cameras": ["front", "side"], "target_table": [0.20, 0.10], "within_m": 0.03}
    seen = iter([{"ok": True, "table_m": [0.205, 0.102, 0.014], "model": "eye"},      # two agree near the target
                 {"ok": True, "table_m": [0.199, 0.098, 0.014], "model": "eye"},
                 {"ok": True, "table_m": [0.9, 0.9, 0.014], "model": "eye"}])         # one wild look
    monkeypatch.setattr(tip_in_cameras, "ends_by_eye", lambda *a, **k: next(seen))
    got = run.placed_at("arm3", rule)
    assert got["ok"] is True and got["looks"] == 3 and got["apart_mm"] > 900           # the wild one is said, not used
    one = iter([{"ok": False, "why": "end 1: no point"},                              # only one look placed the ends
                {"ok": True, "table_m": [0.2, 0.1, 0.014], "model": "eye"},
                {"ok": False, "why": "end 1: no point"}])
    monkeypatch.setattr(tip_in_cameras, "ends_by_eye", lambda *a, **k: next(one))
    alone = run.placed_at("arm3", rule)
    assert alone["ok"] is None and "1 of 3 looks" in alone["why"]


def test_looks_that_all_disagree_are_not_a_verdict(monkeypatch):
    """Three looks none of which agree with another say nothing: on 2026-12-12 at 23:27 a set 137 mm apart
    was written as a 10 cm miss, which looks that far apart cannot tell from a hit."""
    unit = str(Path(run.__file__).resolve().parent.parent / "api" / "see" / "tip-in-cameras")
    sys.path.insert(0, unit)
    import tip_in_cameras
    rule = {"ends": ["the cap", "the far end"], "cameras": ["front", "side"], "target_table": [0.20, 0.10], "within_m": 0.03}
    scattered = iter([{"ok": True, "table_m": [0.20, 0.10, 0.014], "model": "eye"},
                      {"ok": True, "table_m": [0.34, 0.10, 0.014], "model": "eye"},
                      {"ok": True, "table_m": [0.20, 0.24, 0.014], "model": "eye"}])
    monkeypatch.setattr(tip_in_cameras, "ends_by_eye", lambda *a, **k: next(scattered))
    got = run.placed_at("arm3", rule)
    assert got["ok"] is None and got["apart_mm"] > 100 and "too far to tell" in got["why"]


def test_the_eye_move_task_is_judged_by_eye():
    import json
    task = json.loads((Path(run.__file__).resolve().parent / "tasks" / "move_lying_tube_to_target_eye.json").read_text())
    assert task["placed_at"]["ends"] and "tic.ends_by_eye" in task["prompt"] and "marks(" not in task["prompt"]


def test_every_run_starts_its_own_video(monkeypatch, tmp_path):
    """A local run reports no outcome, so nothing else films it (operator, 2026-12-10: 「なぜ動画が来てない」)."""
    started = []

    class FakePopen:
        def __init__(self, args, **kw):
            started.append((args, kw))
            self.pid = 4242

    monkeypatch.setattr(run.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(run, "VIDEO_LOG", tmp_path / "videos.log")
    monkeypatch.delenv("WETROBO_BENCH_NO_VIDEO", raising=False)
    got = run.film("/hub/state/analysis/localagent/20261210-123715-bench-x")
    args, kw = started[0]
    assert got["started"] and got["pid"] == 4242
    assert args[1].endswith("benchmark/video.py") and args[2].endswith("20261210-123715-bench-x")
    assert kw["start_new_session"]                       # the next run does not wait for the drawing
    assert "--hold-unless-fail" in args                   # a success waits for its pictures to be looked at
    monkeypatch.setenv("WETROBO_BENCH_NO_VIDEO", "1")
    assert run.film("/x")["started"] is False and len(started) == 1


def test_a_hold_counts_only_while_the_jaws_are_inside_the_objects_width(tmp_path):
    """2026-12-11 16:02: a close stopped at 8.5 mm on something that was not the 10.5 mm microtube, rose 29.6 mm and was
    counted held; the posted video showed an empty hand."""
    import json
    samples = [{"ee": [0.3, 0.0, 0.0], "gripper": 0.5, "holding": False}]
    samples += [{"ee": [0.3, 0.0, 0.0 + 0.0003 * k], "gripper": 0.118, "holding": True} for k in range(100)]   # 8.3 mm
    (tmp_path / "watched.json").write_text(json.dumps(samples))
    rule = {"at_least_mm": 20, "width_mm": [9, 12], "up": [0.0, 0.0, 1.0]}
    assert run.held_lift(str(tmp_path), {"at_least_mm": 20, "up": [0.0, 0.0, 1.0]})["ok"] is True    # the mark alone
    got = run.held_lift(str(tmp_path), rule, opening_m=0.07)
    assert got["ok"] is False and "9-12 mm" in got["why"]
    # and it says what the jaws DID stop on, so the line cannot be read as "it never gripped anything"
    assert "the jaws did stop at" in got["why"] and got["closed_mm"]
    samples = [dict(s, gripper=0.15) for s in samples]                                               # 10.5 mm: the tube
    (tmp_path / "watched.json").write_text(json.dumps(samples))
    assert run.held_lift(str(tmp_path), rule, opening_m=0.07)["ok"] is True


def test_a_fail_printed_by_the_runs_own_check_is_the_outcome(tmp_path):
    """2026-12-12 01:23: step 9's check found no tube in the new hole, the report said the tube stood there, and the
    bench (hold and lift only) counted a success. The bench now reads the check's printed verdict; only a fail counts."""
    rule = {"about": "new hole", "fail": "NO tube was found standing in the new hole"}
    assert run.printed_verdict(str(tmp_path), rule)["ok"] is None                     # no check was printed
    (tmp_path / "script_2.out.txt").write_text("VERDICT: a tube in a hole - go on\n")    # step 3's: not about the new hole
    assert run.printed_verdict(str(tmp_path), rule)["ok"] is None
    (tmp_path / "script_9.out.txt").write_text("x\nVERDICT: NO tube was found standing in the new hole: the outcome is fail\n")
    got = run.printed_verdict(str(tmp_path), rule)
    assert got["ok"] is False and "script_9" in got["why"]
    (tmp_path / "script_10.out.txt").write_text("VERDICT: a tube may stand in the new hole - check the picture\n")
    assert run.printed_verdict(str(tmp_path), rule)["ok"] is True                     # the last one, by number


def test_the_microtube_tasks_verdict_words_are_the_ones_its_check_prints():
    import json
    task = json.loads((Path(run.__file__).resolve().parent / "tasks" / "move_microtube_to_hole_grid.json").read_text())
    rule = task["printed_verdict"]
    verdict_lines = [line for line in task["prompt"].splitlines() if "VERDICT" in line and rule["about"] in line]
    assert verdict_lines and rule["fail"] in verdict_lines[0]


def test_a_run_that_looked_at_nothing_is_not_passed_by_the_lift_alone():
    """2026-12-12: eight rows of one task had passed on a hold and a 20 mm rise while the tube lay on the table
    or was still in the jaws. Where the task says the verdict is needed, no verdict means no verdict."""
    lifted = {"ok": True, "why": "rose 30 mm while holding"}
    silent = {"ok": None, "why": "its own check printed no verdict about the new hole"}
    assert run.taken(lifted, silent, needed=True)["ok"] is None
    assert run.taken(lifted, silent, needed=False)["ok"] is True          # the old behaviour, for tasks without one
    assert "rose 30 mm" in run.taken(lifted, silent, needed=True)["why"]


def test_a_printed_fail_is_the_outcome_and_a_printed_pass_leaves_the_rest():
    lifted = {"ok": True, "why": "rose 30 mm while holding"}
    assert run.taken(lifted, {"ok": False, "why": "NO tube"}, needed=True)["ok"] is False
    assert run.taken({"ok": None, "why": ""}, {"ok": True, "why": "a tube stands"}, needed=True)["ok"] is None
    assert run.taken(lifted, {"ok": True, "why": "a tube stands"}, needed=True)["ok"] is True


START = [0.24, 0.24]                                     # where the 50 mL tube starts on the left bench


def _run_row(model="qwen38-27b", at=(0.241, 0.2395), ok=False, task="move_lying_tube_to_target_eye",
             place="move_lying_tube_to_target_eye.json", when="2026-12-13 01:10"):
    return {"when": when, "model": model, "task": task, "place": place, "judged_ok": ok,
            "placed": {"ok": ok, "found_table_m": [at[0], at[1], 0.014]}}


def test_runs_that_all_leave_it_where_it_started_are_the_scene_not_the_model():
    """2026-12-13: eight runs and both models scored 0 while the wrist cable lay across the tube. Each row said
    how far the tube was from the target; none said it had not moved since the first run."""
    found = [_run_row("gemma4-31b"), _run_row("qwen38-27b"), _run_row("gemma4-31b")]
    said = run.scene_stuck(found, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START)
    assert "THE SCENE, NOT THE MODEL" in said and "gemma4-31b, qwen38-27b" in said
    assert "within 1 mm of where it starts" in said and "2026-12-13 01:10" in said


def test_two_runs_are_not_enough_to_say_it():
    found = [_run_row(), _run_row()]
    assert run.scene_stuck(found, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START) == ""


def test_a_run_that_moved_it_at_all_or_passed_says_nothing():
    moved = [_run_row(), _run_row(at=(0.30, 0.19)), _run_row()]          # 7 cm away: the arm did carry it
    assert run.scene_stuck(moved, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START) == ""
    passed = [_run_row(), _run_row(ok=True), _run_row()]
    assert run.scene_stuck(passed, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START) == ""
    unjudged = [_run_row(), {**_run_row(), "judged_ok": None}, _run_row()]
    assert run.scene_stuck(unjudged, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START) == ""


def test_only_the_same_task_on_the_same_place_counts():
    other = [_run_row(task="hold_lying_tube_body_eye"), _run_row(place="move_lying_tube_to_target_eye.right.json"),
             _run_row()]
    assert run.scene_stuck(other, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START) == ""
    assert run.scene_stuck(other + [_run_row(), _run_row()], "move_lying_tube_to_target_eye",
                           "move_lying_tube_to_target_eye.json", START).startswith("THE SCENE")
    assert "in the same spot" in run.scene_stuck([_run_row()] * 3, "move_lying_tube_to_target_eye",
                                                 "move_lying_tube_to_target_eye.json", None)   # start spot unknown


def test_the_six_runs_of_2026_12_13_would_have_said_it_at_the_third():
    """The real rows: six runs of the task, both models, all read 10.5-10.7 cm from the target while the tube
    lay unmoved under the cable. The finds are what the bench measured, 2 mm apart over two hours."""
    found = [_run_row("qwen38-27b", (0.2365, 0.2312), when="2026-12-13 00:31"),
             _run_row("qwen38-27b", (0.2371, 0.2305), when="2026-12-13 00:38"),
             _run_row("qwen38-27b", (0.2368, 0.2318), when="2026-12-13 00:44")]
    said = run.scene_stuck(found, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START)
    assert said.startswith("THE SCENE, NOT THE MODEL") and "2026-12-13 00:31" in said
    assert "finds 1 mm apart" in said


def _second_row(at=(0.241, 0.2395), ok=False, when="2026-12-13 23:40"):
    """A row from a night the yardstick could not see the thing: no measure of its own, a second eye's beside it."""
    row = _run_row(ok=None, when=when)
    row["placed"] = {"second": {"model": "qwen38-27b-rtx6000", "ok": ok, "found_table_m": [at[0], at[1], 0.014]}}
    return row


def test_a_second_eye_says_where_it_lay_when_the_yardstick_saw_nothing():
    """2026-12-13 23:24: the yardstick placed the tube's ends in 1 look of 3, qwen in 3 of 3 within 2.6 mm. A row
    the yardstick could not judge still carries where the thing lay, by a named eye, and still counts as unmoved."""
    found = [_second_row(), _second_row(), _second_row()]
    said = run.scene_stuck(found, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START)
    assert said.startswith("THE SCENE, NOT THE MODEL") and "within 1 mm of where it starts" in said
    assert run.bench_found(found[0]) == (False, [0.241, 0.2395, 0.014])
    assert run.second_eye(found[0])["model"] == "qwen38-27b-rtx6000"


def test_the_second_eye_never_overrules_the_yardstick():
    """The verdict stays the yardstick's wherever it measured at all: a second eye only fills a blank."""
    judged = _run_row(ok=True)
    judged["placed"]["second"] = {"model": "qwen38-27b-rtx6000", "ok": False, "found_table_m": [0.9, 0.9, 0.014]}
    assert run.bench_found(judged) == (True, [0.241, 0.2395, 0.014])
    assert run.scene_stuck([judged] * 3, "move_lying_tube_to_target_eye",
                           "move_lying_tube_to_target_eye.json", START) == ""


def test_a_second_eye_that_saw_nothing_either_says_nothing():
    blind = [_second_row(), {**_second_row(), "placed": {"second": {"model": "q", "why": "not judged: ..."}}},
             _second_row()]
    assert run.scene_stuck(blind, "move_lying_tube_to_target_eye", "move_lying_tube_to_target_eye.json", START) == ""


def test_a_row_says_who_ran_it_and_on_what_code(monkeypatch):
    """2026-12-15: member_d's row of 12-11 said `qwen4-35b-laptop` and an empty hub_commit - who had run it was
    found only by matching its time against the lease log, and the commit was lost because git refuses a
    repository owned by another account."""
    monkeypatch.setenv("WETROBO_MEMBER", "member_d")
    assert run._who() == "member_d"
    monkeypatch.delenv("WETROBO_MEMBER")
    assert run._who()                                     # the operator's member name, never empty
    assert run._commit()                                  # a commit, even when git would doubt the owner
