"""benchmark/run.py: the table that compares models on the same tasks."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmark"))
import run as bench  # noqa: E402


def test_the_table_counts_judged_and_finished_runs_per_model_and_task():
    rows = [{"model": "a", "task": "lift", "judged_ok": True, "finished": "success", "steps": 4, "model_s": 30.0, "wall_s": 300},
            {"model": "a", "task": "lift", "judged_ok": False, "finished": "success", "steps": 6, "model_s": 50.0, "wall_s": 320},
            {"model": "a", "task": "lift", "judged_ok": None, "finished": None, "steps": 2, "errors": ["model: timeout"]},
            {"model": "b", "task": "ask", "judged_ok": None, "finished": "success", "steps": 3}]
    lines = bench.table(rows)
    assert lines[0] == {"model": "a", "task": "lift", "runs": 3, "judged_ok": "1/2", "finished": "2/3", "steps": 4,
                        "model_s": 40.0, "wall_s": 310.0, "errors": 1}
    assert lines[1]["judged_ok"] == "-" and lines[1]["finished"] == "1/1"
    assert "| a | lift | 3 | 1/2 |" in bench.show(lines, markdown=True)


def test_every_task_file_is_readable_and_says_what_it_needs():
    found = bench.tasks()
    assert {"ask_arms", "zero_and_lift", "gripper_look"} <= set(found)
    for name, task in found.items():
        assert task.get("prompt") and task.get("what") and task.get("needs"), name


def _watched(tmp_path, samples):
    (tmp_path / "watched.json").write_text(json.dumps(samples))
    return str(tmp_path)


def test_a_lift_counts_only_while_the_hub_says_the_hand_holds_something(tmp_path):
    """2026-12-07: jaws that closed on nothing, opened part way and backed up 3 cm read as a held lift by width."""
    up = lambda h, **kw: {"ee": [0.0, 0.0, h], "gripper": 0.29, **kw}  # noqa: E731
    rule = {"at_least_mm": 20, "up": [0, 0, 1]}
    missed = [up(0.625, holding=False), up(0.640, holding=False), up(0.654, holding=False)]
    verdict = bench.held_lift(_watched(tmp_path, missed), rule)
    assert verdict["ok"] is False and "stopped on something" in verdict["why"]
    held = [up(0.625, holding=False), up(0.625, holding=True), up(0.640, holding=True), up(0.655, holding=True)]
    assert bench.held_lift(_watched(tmp_path, held), rule)["ok"] is True
    short = [up(0.625, holding=True), up(0.635, holding=True), up(0.700, holding=False)]
    assert bench.held_lift(_watched(tmp_path, short), rule)["ok"] is False             # rose only after letting go
    old = [{"ee": [0.0, 0.0, 0.625], "gripper": 0.29}, {"ee": [0.0, 0.0, 0.655], "gripper": 0.29}]
    assert bench.held_lift(_watched(tmp_path, old), rule)["ok"] is None                # samples that do not say: not judged


def test_a_verdict_is_corrected_by_a_later_row_and_the_first_row_stays(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "RESULTS", tmp_path / "results.jsonl")
    first = {"when": "2026-12-07 20:52", "model": "m", "task": "hold_tube", "judged_ok": True, "judged_why": "rose", "run": "/runs/a"}
    bench.RESULTS.write_text(json.dumps(first) + "\n")
    bench.correct("/runs/a", False, "the jaws closed on nothing", "judged by jaw width")
    found = bench.rows()
    assert len(found) == 1 and found[0]["judged_ok"] is False and found[0]["corrected"] == "judged by jaw width"
    assert json.loads(bench.RESULTS.read_text().splitlines()[0]) == first
    assert bench.table(found)[0]["judged_ok"] == "0/1"


def test_the_watcher_marks_samples_taken_while_the_hub_holds_something(tmp_path, monkeypatch):
    from hub import fallen, scheduler
    monkeypatch.setattr(fallen, "HELD", tmp_path / "held")
    watcher = scheduler.Watcher("arm2")
    assert watcher._holding() is False
    (tmp_path / "held").mkdir()
    (tmp_path / "held" / "arm2.json").write_text("{}")
    assert watcher._holding() is True
