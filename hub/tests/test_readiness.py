"""What a unit needs of an arm is told when the arm is taken (hub/readiness.py)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hub import readiness  # noqa: E402

NEED = {"unit": "cap/demo", "arm_profile": [
            {"path": "gripper.max_opening_m", "why": "opens fully in the cleanup", "get": "set it for {arm}"},
            {"any_of": ["limits.tool_roll_joint_rad", "reach_rad.6"], "why": "strokes", "get": "measure {arm}"}],
        "arm_keyed_files": [{"file": "reach_table.json", "key": "arms.{arm}", "why": "ring()", "get": "build --arm {arm}"}]}


def test_a_missing_profile_value_and_a_missing_table_are_named_with_how_to_get_them(tmp_path):
    (tmp_path / "reach_table.json").write_text(json.dumps({"arms": {"arm1": {"x": 1}}}))
    need = {**NEED, "folder": tmp_path}
    rows = readiness.missing_for(need, "arm3", {"gripper": {}, "limits": {}})
    assert [r["missing"].split(" in ")[0] for r in rows] == [
        "site/arms/arm3.json gripper.max_opening_m",
        "site/arms/arm3.json limits.tool_roll_joint_rad or reach_rad.6", "arms.arm3"]
    assert rows[0]["get"] == "set it for arm3" and rows[2]["get"] == "build --arm arm3"
    # the arm the unit was built on has everything; either of two paths is enough
    ready = {"gripper": {"max_opening_m": 0.1}, "limits": {}, "reach_rad": {"6": [-1.0, 2.0]}}
    assert readiness.missing_for(need, "arm1", ready) == []


def test_the_members_own_copy_of_a_unit_is_the_one_looked_at(tmp_path):
    lab = tmp_path / "api" / "move" / "reach"
    own = tmp_path / "ws" / "move" / "reach"
    lab.mkdir(parents=True); own.mkdir(parents=True)
    (lab / "reach_table.json").write_text(json.dumps({"arms": {"arm3": {"x": 1}}}))
    (own / "reach_table.json").write_text(json.dumps({"arms": {}}))                 # their code loads this one
    need = {"unit": "move/reach", "folder": lab, "arm_keyed_files": NEED["arm_keyed_files"]}
    assert readiness.missing_for(need, "arm3", {}) == []
    assert len(readiness.missing_for(need, "arm3", {}, workspace=tmp_path / "ws")) == 1


def test_one_row_per_missing_thing_with_every_unit_that_needs_it(monkeypatch):
    from hub import registry
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "armx", "gripper": {}}])
    monkeypatch.setattr(readiness, "HUB_NEEDS", {"unit": "hub", "arm_profile": [{"path": "frame.table_up_m", "why": "w", "get": "g {arm}"}]})
    monkeypatch.setattr(readiness, "unit_needs", lambda roots=None: [
        {"unit": "move/reach", "arm_profile": [{"path": "frame.table_up_m", "why": "w2", "get": "g2"}]}])
    out = readiness.check("armx")
    assert out["not_ready"] == [{"missing": "site/arms/armx.json frame.table_up_m", "units": ["hub", "move/reach"],
                                 "why": "w", "get": "g armx"}]
    told = readiness.for_agent("armx")
    assert told["not_ready_here"] == out["not_ready"] and "Nothing is refused" in told["not_ready_note"]
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "armx", "frame": {"table_up_m": 0.39}}])
    assert readiness.for_agent("armx") == {}                                  # ready: nothing is added to the answer


def test_every_needs_file_in_the_lab_can_be_read():
    for need in readiness.unit_needs():
        assert not need.get("unreadable"), need
        for item in need.get("arm_profile") or []:
            assert (item.get("path") or item.get("any_of")) and item.get("why") and item.get("get"), need["unit"]
