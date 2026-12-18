"""hub/notice.py: the lab's Start-here rows are offered when a prompt, a lease's purpose or an event's note is
about them, once per session, and never block anything."""
from __future__ import annotations

import json

import pytest

from hub import notice

CARRY = """# carry/

## Start here

| you want to | use | how |
|---|---|---|
| put a tube or bottle into a rack: find which holes it fits and which are free (rack hole size, empty hole) | hub tool `rack_holes` | `rack_holes(arm, diameter_mm)` |
| before letting go of something in a rack hole, check that it is really down in the hole and not resting on the rim | `hub/racks.py` → `insertion(...)` | two points on the held object's axis |
| stand a fallen or tipped-over bottle back up (pick up a bottle lying on its side and set it upright) | [`right-bottle-from-reviewed-cap`](right-bottle-from-reviewed-cap) | read `SKILL.md` |

## All units

| unit | in plain words | state |
|---|---|---|
| [`x`](x) | put a tube in a rack hole | tried |
"""
CAP = """# cap/

## Start here

| you want to | use | how |
|---|---|---|
| open a cap: unscrew or loosen it, on a bottle, flask or tube that stands upright, turning from straight above | [`supported-cap-loop`](supported-cap-loop) | `CapLoop(...)` |
| point the gripper straight down above the arm's base and move it home | [`point-tool-down`](point-tool-down) | `arm.point_down()` |
"""
# the everyday rows of a real tree: moving, looking, gripping (words in many rows weigh little)
EVERYDAY = ["move the arm home and back to zero", "move the hand to a position while the tool points down",
            "take a snapshot with every camera and look at the scene", "move the arm through waypoints along a path",
            "close the gripper on the object and lift it", "carry the held object to another position and set it down",
            "check the camera calibration before you move the arm", "lift the held object straight up and move it",
            "open the gripper and move the empty hand away", "take pictures and read where the gripper is now",
            "turn the wrist of the arm by an angle", "move close to a fixture and stop on contact",
            "measure a point from two camera pictures", "recover when a move of the arm stalled"]
MOVE = "# move/\n\n## Start here\n\n| you want to | use | how |\n|---|---|---|\n" + "".join(
    f"| {w} | [`u{i}`](u{i}) | call it |\n" for i, w in enumerate(EVERYDAY))


@pytest.fixture
def lab(tmp_path, monkeypatch):
    api = tmp_path / "api"
    (api / "carry").mkdir(parents=True)
    (api / "cap").mkdir()
    (api / "move").mkdir()
    (api / "carry" / "README.md").write_text(CARRY)
    (api / "cap" / "README.md").write_text(CAP)
    (api / "move" / "README.md").write_text(MOVE)
    monkeypatch.setattr(notice, "API", api)
    monkeypatch.setattr(notice, "STATE", tmp_path / "state")
    monkeypatch.setattr(notice, "LOG", tmp_path / "state" / "log.jsonl")
    monkeypatch.setattr(notice, "_ROWS_CACHE", tmp_path / "state" / "rows.json")
    monkeypatch.setattr(notice, "PROMPT_SCORE", 0.8)      # a small tree: the mechanics, not the thresholds
    monkeypatch.setattr(notice, "SAID_SCORE", 0.8)
    return api


@pytest.fixture
def real(tmp_path, monkeypatch):
    """The lab's own entry pages, with this test's memory kept apart: the thresholds are judged here."""
    monkeypatch.setattr(notice, "STATE", tmp_path / "state")
    monkeypatch.setattr(notice, "LOG", tmp_path / "state" / "log.jsonl")
    monkeypatch.setattr(notice, "_ROWS_CACHE", tmp_path / "state" / "rows.json")
    if not any("rack_holes" in r["use"] for r in notice.rows()):
        pytest.skip("the carry entry page has no rack_holes row")


def test_only_start_here_rows_are_candidates(lab):
    rows = notice.rows()
    assert len(rows) == 5 + len(EVERYDAY) and {r["use"] for r in rows} >= {"hub tool rack_holes", "supported-cap-loop"}
    assert not any(r["want"] == "put a tube in a rack hole" for r in rows)       # "All units" is not offered


def test_a_prompt_about_a_rack_is_told_of_rack_holes(lab):
    said = notice.for_prompt("Put the second 50 mL tube upright into a free hole of the blue rack", "s1")
    assert said and "rack_holes" in said.splitlines()[1]


def test_words_in_other_forms_and_names_still_match(lab):
    assert notice.match("Unscrew the lid of the flask from above")[0]["use"] == "supported-cap-loop"
    assert notice.match("the tubes fell over; stand them up")[0]["use"] == "right-bottle-from-reviewed-cap"


def test_generic_bench_words_point_at_nothing(real):
    for text in ("move the arm to home and take a snapshot with the cameras", "Fold back to zero after the arm server "
                 "restart", "arm2 approach contacted arm1 wrist and displaced the held tube"):
        assert notice.match(text, min_score=notice.SAID_SCORE) == [], text


def test_real_moments_get_the_rack_rows(real):
    lease = notice.attach({"leased": True}, "acquire_arm",
                          {"arm": "arm4", "purpose": "Stand second fallen tube from yellow rack into blue rack"}, "r1")
    assert any("rack_holes" in line for line in lease["lab_has_for_this"])
    event = notice.attach({"ok": True}, "mark_event", {"kind": "slip", "note": "tube fell after release, it rested "
                                                       "on the rim of the hole"}, "r1")
    assert "seat" in event["lab_has_for_this"][0]          # insert, check, let go only when in (2026-12-03)
    prompt = notice.for_prompt("Put the second 50 mL tube upright into a free hole of the blue rack", "r2")
    assert "rack_holes" in prompt.splitlines()[1]


def test_each_row_is_said_once_per_session_and_not_when_already_named(lab):
    note = "the tube fell after release: it rested on the rim of the hole"
    first = notice.for_action(note, "s2")
    assert first and "insertion" in first.splitlines()[1]
    again = notice.for_action(note, "s2") or ""
    assert "insertion" not in again                                                # that row was said already
    assert "insertion" in (notice.for_action(note, "s3") or "")                    # another session
    named = notice.for_action(note + " (hub/racks.py insertion(...) said shallow)", "s4") or ""
    assert "→ `hub/racks.py → insertion" not in named                              # it already knows that one


def test_hook_answers_a_prompt_in_the_hook_format_and_ignores_other_events(lab):
    out = notice.hook({"hook_event_name": "UserPromptSubmit", "session_id": "s6",
                       "prompt": "Open the capped tube on the right table: unscrew the cap from straight above"})
    assert out["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert "supported-cap-loop" in out["hookSpecificOutput"]["additionalContext"]
    assert notice.hook({"hook_event_name": "PostToolUse", "session_id": "s6",
                        "tool_input": {"command": "python place_tube_in_rack_hole.py"}}) is None


def test_hub_tool_results_carry_what_the_lab_has(lab):
    out = notice.attach({"leased": True}, "acquire_arm",
                        {"arm": "arm4", "purpose": "put the tube into a free hole of the rack"}, "s7")
    assert any("rack_holes" in line for line in out["lab_has_for_this"])
    assert "lab_has_for_this" not in notice.attach({"ok": True}, "report_outcome",
                                                   {"outcome": "success", "summary": "tube in the rack hole"}, "s8")
    assert "lab_has_for_this" not in notice.attach({"ok": True}, "capture", {"camera": "front"}, "s9")


def test_the_hook_command_never_fails(lab, monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert notice.main(["hook"]) == 0 and capsys.readouterr().out == ""


def test_workspace_hooks_include_the_prompt_hint(tmp_path):
    from hub import hooks, workspace
    spec = json.loads(workspace.write_codex_hooks(tmp_path, "ada").read_text())
    assert "hub/notice.py hook ada" in json.dumps(spec["hooks"]["UserPromptSubmit"])
    settings = hooks.with_claude_prompt_hook({"hooks": {"UserPromptSubmit": [{"hooks": [{"command": "x"}]}]}},
                                             "python3 hub/notice.py hook ada")
    settings = hooks.with_claude_prompt_hook(settings, "python3 hub/notice.py hook ada")
    commands = json.dumps(settings["hooks"]["UserPromptSubmit"])
    assert commands.count("hub/notice.py") == 1 and '"x"' in commands


def test_a_promotion_can_add_its_row_to_start_here(tmp_path, monkeypatch):
    from hub import promote
    api = tmp_path / "api"
    (api / "cap").mkdir(parents=True)
    page = "# cap/\n\n## Start here\n\n| you want to | use | how |\n|---|---|---|\n| open a cap | [`loop`](loop) | x |\n\n## All units\n"
    (api / "cap" / "README.md").write_text(page)
    monkeypatch.setattr(promote, "SHARED", api)
    assert promote.add_start_here("cap/two-arm-cap", "put a cap back on | a tube (close, screw on)", "close_cap(...)")
    text = (api / "cap" / "README.md").read_text()
    assert "| put a cap back on / a tube (close, screw on) | [`two-arm-cap`](two-arm-cap) | close_cap(...) |\n\n## All" in text
    assert not promote.add_start_here("cap/two-arm-cap", "again", "again")          # one row per unit
    assert not promote.add_start_here("move/x", "no page", "x")
