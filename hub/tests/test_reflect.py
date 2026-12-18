"""hub/reflect.py: a finished task gets one look back before the agent stops; a short answer does not."""
from __future__ import annotations

import json
import time

from hub import reflect


def _codex(path, calls: int, finish: str | None):
    lines = [{"type": "session_meta", "payload": {"type": "session_meta"}},
             {"type": "response_item", "payload": {"type": "message", "role": "user",
                                                   "content": [{"text": "AGENTS.md says report_outcome at the end"}]}}]
    for k in range(calls):
        lines.append({"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec",
                                                           "input": f"await tools.mcp__wetrobo__snapshot_all({{}}) // {k}"}})
    if finish:
        lines.append({"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec",
                                                           "input": f"await tools.mcp__wetrobo__{finish}({{}})"}})
    path.write_text("".join(json.dumps(l) + "\n" for l in lines))
    return path


def test_a_finished_task_is_asked_once_and_lets_the_agent_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "LOG", tmp_path / "state" / "log.jsonl")
    (tmp_path / "state").mkdir()
    rec = _codex(tmp_path / "rollout.jsonl", 12, "report_outcome")
    payload = {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": str(rec)}
    out = reflect.hook(payload)
    assert out["decision"] == "block" and "Hindsight" in out["reason"]
    assert reflect.hook({**payload, "stop_hook_active": True}) is None           # the second Stop goes through
    assert reflect.hook(payload) is None                                          # nothing finished since


def test_instructions_that_name_report_outcome_are_not_a_finished_task(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    rec = _codex(tmp_path / "rollout.jsonl", 30, None)
    assert not reflect.should_ask(rec, "s2")["ask"]


def test_a_short_turn_is_not_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    rec = _codex(tmp_path / "rollout.jsonl", 3, "release_arm")
    assert not reflect.should_ask(rec, "s3")["ask"]


def test_claude_code_records_count_too(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    lines = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}}
             for _ in range(11)]
    lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__wetrobo__release_arm",
                                                                "input": {"arm": "arm1"}}]}})
    rec = tmp_path / "claude.jsonl"
    rec.write_text("".join(json.dumps(l) + "\n" for l in lines))
    assert reflect.should_ask(rec, "s4")["ask"]


def test_workspace_hooks_include_the_look_back(tmp_path):
    from hub import hooks, workspace
    spec = json.loads(workspace.write_codex_hooks(tmp_path, "ada").read_text())
    assert "hub/reflect.py hook ada" in json.dumps(spec["hooks"]["Stop"])
    settings = hooks.with_claude_stop_hook({}, "python3 hub/reflect.py hook ada")
    settings = hooks.with_claude_stop_hook(settings, "python3 hub/reflect.py hook ada")
    assert json.dumps(settings["hooks"]["Stop"]).count("hub/reflect.py") == 1


def _repo(tmp_path):
    import subprocess
    ws = tmp_path / "ws"
    (ws / "cap" / "two-arm" / "scripts").mkdir(parents=True)
    (ws / "cap" / "two-arm" / "scripts" / "turn.py").write_text("OPEN = 0.99\n")
    (ws / "cap" / "two-arm" / "SKILL.md").write_text("# two-arm\n")
    run = lambda *a: subprocess.run(["git", "-C", str(ws), *a], check=True, capture_output=True)
    run("init", "-q")
    run("-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "first")
    return ws, run


def test_a_look_back_is_recorded_settled_by_use_and_can_be_undone(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "CHANGES", tmp_path / "state" / "changes.json")
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap", "carry"])
    ws, run = _repo(tmp_path)
    asked = time.time() - 2
    (ws / "cap" / "two-arm" / "scripts" / "turn.py").write_text("OPEN = 0.5\n")
    (ws / "cap" / "two-arm" / "SKILL.md").write_text("# two-arm\n## Hindsight\nopen less\n")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "Open to the cap's size after the rack collision")
    made = reflect.record_changes(str(ws), asked, "s1", "ada")
    c = reflect.changes()[made[0]]
    assert c["unit"] == "cap/two-arm" and c["status"] == "untried" and c["code_changed"]
    assert [x["id"] for x in reflect.open_changes("cap/two-arm")] == made
    # a task that failed without a word about the unit: tried, not judged (2026-12-07: the lift by hold_point had done its part
    # in three failed cap runs and was counted against)
    assert reflect.settle({"cap/two-arm"}, "fail", "s2")[0]["status"] == "used, run failed"
    assert reflect.held_units(ws) == {"cap/two-arm": made}
    assert reflect.settle({"cap/two-arm"}, "success", "s3")[0]["status"] == "confirmed"
    assert reflect.open_changes() == [] and reflect.held_units(ws) == {}
    reflect.revert(made[0], by="tester")
    assert (ws / "cap" / "two-arm" / "scripts" / "turn.py").read_text() == "OPEN = 0.99\n"
    assert reflect.report()["by_status"] == {"reverted": 1}


def test_units_and_the_outcome_are_read_from_the_calls(monkeypatch):
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap", "carry"])
    texts = ["exec python cap/supported-cap-loop/scripts/native_cap_phases.py --config cap/supported-cap-loop/run/c.json",
             "exec await tools.mcp__wetrobo__report_outcome({task: 'x', outcome: \"fail\", summary: 'hit the rack'})",
             "exec cat api/carry/README.md"]
    assert "cap/supported-cap-loop" in reflect.used_units(texts)
    assert reflect.outcome_of(texts) == "fail"


def test_the_second_stop_records_what_the_look_back_committed(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "CHANGES", tmp_path / "state" / "changes.json")
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap"])
    ws, run = _repo(tmp_path)
    mark = reflect._mark("s9")
    mark.parent.mkdir(parents=True)
    mark.write_text(json.dumps({"line": 1, "unix_s": time.time()}))
    (ws / "cap" / "two-arm" / "scripts" / "turn.py").write_text("OPEN = 0.6\n")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "smaller opening")
    assert reflect.hook({"hook_event_name": "Stop", "session_id": "s9", "stop_hook_active": True, "cwd": str(ws)},
                        "ada") is None
    assert [c["unit"] for c in reflect.changes().values()] == ["cap/two-arm"]


def test_a_unit_in_use_with_an_untried_change_is_said_once(tmp_path, monkeypatch):
    from hub import notice
    monkeypatch.setattr(notice, "STATE", tmp_path / "n")
    monkeypatch.setattr(notice, "LOG", tmp_path / "n" / "log.jsonl")
    monkeypatch.setattr(reflect, "open_changes", lambda unit=None: [
        {"id": "c1", "unit": "cap/two-arm", "made": "2026-12-02 21:33", "summary": "smaller opening", "status": "untried"}])
    said = notice.for_unit_use("python cap/two-arm/scripts/turn.py --phase close", "s1")
    assert said and "revert c1" in said
    assert notice.for_unit_use("python cap/two-arm/scripts/turn.py", "s1") is None
    assert notice.for_unit_use("python cap/other/x.py", "s2") is None



def test_the_hook_run_as_a_script_can_read_the_changes(tmp_path):
    """The hooks are started as `python3 hub/notice.py hook`, not imported: on 2026-12-02 the note on an untried
    change never fired, because hub.reflect could not be imported from there and the error was swallowed."""
    import subprocess
    import sys
    from pathlib import Path
    root = Path(reflect.__file__).resolve().parent.parent
    probe = ("import runpy, sys; sys.path = [p for p in sys.path if p not in ('', '.')]; "
             f"runpy.run_path('{root}/hub/notice.py', run_name='probe'); import hub.reflect; print('ok')")
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.stdout.strip() == "ok", out.stderr[-400:]


def test_an_outcome_reported_in_the_look_back_is_noted_as_such(tmp_path, monkeypatch):
    # 2026-12-03: both look backs reported their code review as a success and the hub filmed it as a task.
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "LOG", tmp_path / "state" / "log.jsonl")
    monkeypatch.setattr(reflect, "LOOK_BACK_OUTCOMES", tmp_path / "state" / "look_back_outcomes.jsonl")
    monkeypatch.setattr(reflect, "record_changes", lambda *a, **k: [])
    (tmp_path / "state").mkdir()
    rec = _codex(tmp_path / "rollout.jsonl", 12, "report_outcome")
    payload = {"hook_event_name": "Stop", "session_id": "s2", "transcript_path": str(rec), "cwd": str(tmp_path)}
    out = reflect.hook(payload, "ada")
    assert "not a task" in out["reason"] and reflect.in_look_back("s2")["member"] == "ada"
    with rec.open("a") as f:                                    # the look back reports anyway
        f.write(json.dumps({"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "input":
                'await tools.mcp__wetrobo__report_outcome({agent:"ada",task:"t_review",outcome:"success"})'}}) + "\n")
    assert reflect.hook({**payload, "stop_hook_active": True}, "ada") is None
    assert reflect.in_look_back("s2") is None                   # over
    assert reflect.look_back_outcome("ada", "t_review", time.time() - 1)
    assert not reflect.look_back_outcome("ada", "the_task", time.time() - 1)


def test_the_notice_hook_notes_an_outcome_the_moment_it_is_reported_in_a_look_back(tmp_path, monkeypatch):
    from hub import notice
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "LOOK_BACK_OUTCOMES", tmp_path / "state" / "look_back_outcomes.jsonl")
    mark = reflect._mark("s3")
    mark.parent.mkdir(parents=True)
    mark.write_text(json.dumps({"line": 0, "unix_s": time.time() - 5, "member": "ada"}))
    notice.hook({"hook_event_name": "PostToolUse", "session_id": "s3", "tool_name": "mcp__wetrobo__report_outcome",
                 "tool_input": {"agent": "ada", "task": "t_review", "outcome": "success"}})
    assert reflect.look_back_outcome("ada", "t_review", time.time() - 1)


def test_the_hub_commits_what_a_sandboxed_look_back_left_uncommitted(tmp_path, monkeypatch):
    # 2026-12-03: a Codex sandbox cannot write .git; the microtube look back's edits stayed uncommitted
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "CHANGES", tmp_path / "state" / "changes.json")
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap"])
    ws, run = _repo(tmp_path)
    mark = reflect._mark("s7")
    mark.parent.mkdir(parents=True)
    mark.write_text(json.dumps({"line": 0, "unix_s": time.time() - 2, "member": "ada"}))
    (ws / "cap" / "two-arm" / "scripts" / "turn.py").write_text("OPEN = 0.5\n")    # edited, not committed
    (ws / "notes.txt").write_text("not a unit\n")
    assert reflect.hook({"hook_event_name": "Stop", "session_id": "s7", "stop_hook_active": True, "cwd": str(ws),
                         "last_assistant_message": "Smaller opening for the cap.\nMore lines."}, "ada") is None
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(ws), *a], capture_output=True, text=True).stdout
    assert "Look back: Smaller opening for the cap." in git("log", "-1", "--format=%B")
    assert [c["unit"] for c in reflect.changes().values()] == ["cap/two-arm"]
    assert "notes.txt" in git("status", "--porcelain")                            # only unit files committed


def test_only_running_a_units_code_counts_as_using_it(monkeypatch):
    # 2026-12-04: writing run records under a unit's folder counted as a failed use of a change never run
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap", "carry", "see"])
    texts = ["exec /bin/bash -lc 'mkdir -p cap/supported-cap-loop/run_hinged && cat > cap/supported-cap-loop/run_hinged/R.json'",
             "apply_patch *** Update File: see/rack-holes/SKILL.md",
             "exec rg -n seat carry/right-bottle-from-reviewed-cap/right_capped_tube.py",
             "exec await fn(tools, {script: \"carry/right-bottle-from-reviewed-cap/right_capped_tube.py\", phase: 'close'})",
             "exec /bin/bash -lc 'python3 -u cap/cap_rotation/triangulate_reviewed_point.py --selections s.json'",
             "exec python3 -m pytest see/rgbd_correspondence/test_x.py"]
    assert reflect.used_units(texts) == {"carry/right-bottle-from-reviewed-cap", "cap/cap_rotation"}


def test_recheck_drops_a_use_whose_session_did_not_run_the_unit(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "CHANGES", tmp_path / "state" / "changes.json")
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap"])
    (tmp_path / "state").mkdir()
    rec = tmp_path / "rollout-x-sess1.jsonl"
    rec.write_text(json.dumps({"payload": {"type": "custom_tool_call", "name": "exec",
                                           "input": "mkdir -p cap/loop/run_1"}}) + "\n")
    reflect._save_changes({"c1": {"id": "c1", "unit": "cap/loop", "status": "failed after",
                                  "uses": [{"session": "sess1", "outcome": "fail"}]}})
    assert reflect.recheck_uses(lambda s: rec) == ["c1"]
    assert reflect.changes()["c1"]["status"] == "untried" and reflect.changes()["c1"]["uses"] == []


def test_the_report_carries_what_the_drills_counted(monkeypatch):
    """A look back's change is judged by the drilled rate before and after it, when a drill exists."""
    from hub import apitree

    class Drill:
        @staticmethod
        def tally():
            return [{"drill": "grip", "unit": "cap/grip-cap-from-above", "unit_version": "aaa", "ok": 4, "trials": 10,
                     "rate": 0.4, "interval_95": [0.17, 0.69], "arms": ["arm1"], "why_failed": {"blocked": 6}},
                    {"drill": "grip", "unit": "cap/grip-cap-from-above", "unit_version": "bbb", "ok": 9, "trials": 10,
                     "rate": 0.9, "interval_95": [0.6, 0.98], "arms": ["arm1"], "why_failed": {}}]
    monkeypatch.setattr(apitree, "unit_module", lambda unit, module: Drill)
    rows = reflect.report()["drills"]
    assert [(r["unit_version"], r["ok"], r["trials"]) for r in rows] == [("aaa", 4, 10), ("bbb", 9, 10)]
    assert "why_failed" not in rows[0]
    monkeypatch.setattr(apitree, "unit_module", lambda unit, module: (_ for _ in ()).throw(FileNotFoundError("gone")))
    assert reflect.report()["drills"] == []


def _changed_unit(tmp_path, monkeypatch):
    monkeypatch.setattr(reflect, "STATE", tmp_path / "state")
    monkeypatch.setattr(reflect, "CHANGES", tmp_path / "state" / "changes.json")
    monkeypatch.setattr(reflect, "DRILLS", tmp_path / "state" / "drills")
    monkeypatch.setattr(reflect, "_areas", lambda: ["cap", "carry"])
    ws, run = _repo(tmp_path)
    (ws / "cap" / "two-arm" / "scripts" / "turn.py").write_text("OPEN = 0.5\n")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "open less")
    made = reflect.record_changes(str(ws), time.time() - 5, "s1", "ada")
    all_ = reflect.changes()
    all_[made[0]]["made_s"] = time.time() - 60          # the change was made a minute ago
    reflect._save_changes(all_)
    return ws, run, made


def test_a_units_own_result_settles_its_change_whatever_the_task_came_to(tmp_path, monkeypatch):
    ws, run, made = _changed_unit(tmp_path, monkeypatch)
    out = reflect.note_unit_result("cap/two-arm", "failed", "ada", note="the fingers closed on nothing", arm="arm3")
    assert out["look_back_changes_settled"][0]["status"] == "failed after"
    assert reflect.held_units(ws) == {"cap/two-arm": made}                    # still held
    assert reflect.settle({"cap/two-arm"}, "fail", "s2")[0]["status"] == "failed after"
    # the task failed again, but this unit's step did its part: confirmed, and no longer held
    out = reflect.note_unit_result("cap/two-arm", "worked", "ada", note="cap gripped at 33.1 mm")
    assert out["look_back_changes_settled"][0]["status"] == "confirmed" and "no longer held" in out["note"]
    assert reflect.settle({"cap/two-arm"}, "fail", "s3") == [] and reflect.held_units(ws) == {}
    by_unit = {r["unit"]: r for r in reflect.report()["by_unit"]}
    assert by_unit["cap/two-arm"]["worked"] == 1 and by_unit["cap/two-arm"]["failed"] == 1


def test_a_drill_that_passed_every_trial_confirms_a_change(tmp_path, monkeypatch):
    ws, run, made = _changed_unit(tmp_path, monkeypatch)
    drills = tmp_path / "state" / "drills"
    drills.mkdir(parents=True)
    rows = [{"unix_s": time.time(), "drill": "grip", "run": "r1", "unit": str(ws / "cap" / "two-arm"), "ok": ok}
            for ok in (True, True, False)]
    (drills / "grip.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert reflect.held_units(ws) == {"cap/two-arm": made}                    # two of three: not a pass
    rows = [{**r, "run": "r2", "ok": True} for r in rows]
    with (drills / "grip.jsonl").open("a") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
    assert reflect.held_units(ws) == {} and reflect.changes()[made[0]]["status"] == "confirmed"


def test_a_unit_is_named_by_area_and_unit_and_words_only_are_never_held(tmp_path, monkeypatch):
    ws, run, made = _changed_unit(tmp_path, monkeypatch)
    import pytest
    with pytest.raises(ValueError):
        reflect.note_unit_result("two-arm", "worked")
    with pytest.raises(ValueError):
        reflect.note_unit_result("cap/two-arm", "fine")
    (ws / "cap" / "two-arm" / "SKILL.md").write_text("# two-arm\n## Hindsight\nlook first\n")
    (ws / "carry").mkdir(); (ws / "carry" / "lift").mkdir()
    (ws / "carry" / "lift" / "SKILL.md").write_text("# lift\n## Hindsight\nlift higher\n")
    run("-c", "user.name=t", "-c", "user.email=t@t", "add", "."); run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "words")
    reflect.record_changes(str(ws), time.time() - 5, "s2", "ada")
    assert set(reflect.held_units(ws)) == {"cap/two-arm"}                       # carry/lift changed in words only


def test_release_does_not_offer_a_held_unit(tmp_path, monkeypatch):
    from hub import commontree, promote, workspace
    ws = tmp_path / "ws"
    (ws / ".git").mkdir(parents=True)
    (tmp_path / "api").mkdir()
    monkeypatch.setattr(promote, "ROOT", tmp_path)
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: ws)
    monkeypatch.setattr(commontree, "changed_units", lambda w, hub: {
        "offer": {"cap/two-arm": "b1", "see/racks": "b2"}, "conflicts": [], "not_ready": []})
    monkeypatch.setattr(reflect, "held_units", lambda w: {"cap/two-arm": ["c1"], "move/elsewhere": ["c9"]})
    asked = []
    monkeypatch.setattr(promote, "request", lambda member, paths, summary, base=None, **k: asked.append((paths, base)) or {"id": "r1", "taken_in": True})
    out = promote.offer_changed("ada")
    assert out["offered"] == ["see/racks"] and asked == [(["see/racks"], {"see/racks": "b2"})]
    assert out["held_until_it_has_worked"]["units"] == {"cap/two-arm": ["c1"]}
