"""A drill counts what a step did, trial by trial, under the unit's version."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drill  # noqa: E402


def test_every_trial_is_recorded_and_counted(tmp_path):
    out = drill.run("grip", lambda i: {"ok": i != 3, "why": "closed on nothing", "opening_mm": 36.0 + i},
                    n=10, arm="arm1", records=tmp_path)
    assert (out["trials"], out["ok"], out["rate"]) == (10, 9, 0.9)
    assert out["why_failed"] == ["closed on nothing"]
    rows = [json.loads(line) for line in (tmp_path / "grip.jsonl").read_text().splitlines()]
    assert len(rows) == 10 and rows[4]["result"]["opening_mm"] == 40.0 and rows[3]["ok"] is False


def test_a_trial_that_raises_is_a_failed_trial_and_the_drill_goes_on(tmp_path):
    def trial(i):
        if i == 1:
            raise RuntimeError("the plan reached nothing")
        return {"ok": True}
    out = drill.run("reach", trial, n=3, records=tmp_path)
    assert (out["trials"], out["ok"]) == (3, 2)
    assert "the plan reached nothing" in out["why_failed"][0]


def test_a_trial_must_say_ok_itself(tmp_path):
    out = drill.run("vague", lambda i: {"opening_mm": 36.0}, n=2, records=tmp_path)
    assert out["ok"] == 0 and "no `ok`" in out["why_failed"][0]


def test_the_run_ends_when_the_scene_cannot_be_put_back(tmp_path):
    def reset(i, result):
        if i == 1:
            raise RuntimeError("the tube fell")
    out = drill.run("turn", lambda i: {"ok": True}, n=10, reset=reset, records=tmp_path)
    assert out["trials"] == 2 and "the tube fell" in out["ended_early"]
    assert drill.tally("turn", records=tmp_path)[0]["trials"] == 2          # the note about the end is not a trial


def test_a_change_to_the_unit_is_counted_apart(tmp_path):
    unit = tmp_path / "unit"
    unit.mkdir()
    (unit / "step.py").write_text("DEPTH = 0.010\n")
    (unit / "test_step.py").write_text("# tests do not make a new version\n")
    before = drill.unit_version(unit)
    drill.run("grip", lambda i: {"ok": i < 4}, n=10, unit=unit, records=tmp_path / "r")
    (unit / "test_step.py").write_text("# changed\n")
    assert drill.unit_version(unit) == before
    (unit / "step.py").write_text("DEPTH = 0.015\n")
    assert drill.unit_version(unit) != before
    drill.run("grip", lambda i: {"ok": True}, n=10, unit=unit, records=tmp_path / "r")
    first, second = drill.tally("grip", records=tmp_path / "r")
    assert (first["ok"], first["trials"], second["ok"], second["trials"]) == (4, 10, 10, 10)
    assert first["unit_version"] == before and second["unit_version"] != before


def test_ten_of_ten_is_not_certainty():
    assert drill.wilson(10, 10) == [0.722, 1.0]
    assert drill.wilson(0, 10) == [0.0, 0.278]
    low, high = drill.wilson(7, 10)
    assert 0.39 < low < 0.40 and 0.89 < high < 0.90


def test_the_table_reads_at_a_glance(tmp_path):
    drill.run("touch_table", lambda i: {"ok": True}, n=3, records=tmp_path)
    text = drill.table(drill.tally(records=tmp_path))
    assert "touch_table" in text and "3/3" in text and "100%" in text
