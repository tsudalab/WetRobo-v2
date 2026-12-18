"""The harness that lets a model on the lab's own machines work the hub's tools (hub/localagent.py)."""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import localagent  # noqa: E402


class _Hub:
    def __init__(self, member):
        self.calls = []

    def tools(self):
        return {"acquire_arm": {"name": "acquire_arm", "description": "take a lease", "inputSchema": {
            "type": "object", "properties": {"agent": {"type": "string"}, "arm": {"type": "string"}},
            "required": ["agent", "arm"]}}}

    def call(self, name, args):
        self.calls.append((name, args))
        return json.dumps({"leased": True, "arm": args.get("arm")})

    def close(self):
        pass


def _call(name, **args):
    return {"id": f"c-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_a_hub_tool_is_offered_as_it_is_without_the_who_field():
    tool = localagent.for_model(_Hub("x").tools()["acquire_arm"])
    assert tool["function"]["name"] == "acquire_arm" and tool["function"]["description"] == "take a lease"
    assert "agent" not in tool["function"]["parameters"]["properties"]
    assert tool["function"]["parameters"]["required"] == ["arm"]


def test_the_loop_runs_tools_until_finish_and_keeps_everything(tmp_path, monkeypatch):
    replies = [{"content": "I will take the arm.", "tool_calls": []},                    # words only: asked again
               {"content": None, "tool_calls": [_call("acquire_arm", arm="arm1")]},
               {"content": None, "tool_calls": [_call("run_python", code="print(1)"), _call("nothing_like_this")]},
               {"content": None, "tool_calls": [_call("finish", outcome="success", report="rose 50 mm")]}]
    hub = _Hub("ada")
    ran = []
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    monkeypatch.setattr(localagent, "settings", lambda: {"base_url": "http://x/v1", "model": "m"})
    monkeypatch.setattr(localagent, "Hub", lambda member: hub)
    monkeypatch.setattr(localagent, "chat", lambda conf, messages, tools: {
        "message": replies.pop(0), "usage": {"prompt_tokens": 10, "completion_tokens": 2}, "finish_reason": "stop"})
    monkeypatch.setattr(localagent, "run_python", lambda code, run_dir, member, n: ran.append(code) or "exit code 0\n1")
    out = localagent.run("lift it", tools=["acquire_arm"], member="ada")
    assert out["finished"] == {"outcome": "success", "report": "rose 50 mm"} and out["steps"] == 4
    assert hub.calls == [("acquire_arm", {"arm": "arm1", "agent": "local-m"})] and ran == ["print(1)"]
    assert out["tool_calls"] == 4 and out["scripts"] == 1 and out["tokens_in"] == 40 and not out["errors"]
    lines = [json.loads(l) for l in (Path(out["run"]) / "transcript.jsonl").read_text().splitlines()]
    assert [l["kind"] for l in lines].count("tool") == 4
    assert any("no tool called nothing_like_this" in l.get("result", "") for l in lines)
    assert json.loads((Path(out["run"]) / "result.json").read_text())["finished"]["outcome"] == "success"


def test_a_model_that_never_finishes_is_stopped_and_said_so(tmp_path, monkeypatch):
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    monkeypatch.setattr(localagent, "settings", lambda: {"base_url": "http://x/v1", "model": "m"})
    monkeypatch.setattr(localagent, "Hub", _Hub)
    monkeypatch.setattr(localagent, "chat", lambda conf, messages, tools: {
        "message": {"content": "thinking", "tool_calls": []}, "usage": {}, "finish_reason": "stop"})
    out = localagent.run("lift it", tools=["acquire_arm"], member="ada", max_steps=3)
    assert out["finished"] is None and out["errors"] == ["no finish after 3 steps"]


def test_the_watch_begins_only_when_the_published_position_has_stopped(tmp_path, monkeypatch):
    # 2026-12-07: the first watched point was 38 mm short of the start pose and a good run was judged failed
    monkeypatch.setattr(localagent, "ROOT", tmp_path)
    (tmp_path / "state").mkdir()
    states = iter([{"ee_xyz_m": [0.29, 0.06, 0.85], "unix_s": 1}, {"ee_xyz_m": [0.30, 0.04, 0.83], "unix_s": 2},
                   {"ee_xyz_m": [0.3062, 0.0397, 0.8293], "unix_s": 3}, {"ee_xyz_m": [0.3063, 0.0397, 0.8293], "unix_s": 4}])
    reads = []

    def fake_sleep(_s):
        try:
            (tmp_path / "state" / "armx.json").write_text(json.dumps(next(states)))
        except StopIteration:
            pass
        reads.append(1)
    monkeypatch.setattr(localagent.time, "sleep", fake_sleep)
    assert localagent.settled("armx", timeout_s=5.0) is True and len(reads) >= 4


def test_tool_calls_written_as_text_are_read_in_both_forms():
    text = ("I should check.\n</think>\n\nTaking the arm.\n<tool_call>\n<function=acquire_arm>\n<parameter=arm>\narm1\n</parameter>\n"
            "<parameter=ttl_s>\n1800\n</parameter>\n<parameter=reset>\nfalse\n</parameter>\n</function>\n</tool_call>\n"
            "<tool_call>\n<function=run_python>\n<parameter=code>\nprint(\"a\")\nprint('b')\n</parameter>\n</function>\n</tool_call>")
    calls, words = localagent.calls_in_text(text)
    assert [c["function"]["name"] for c in calls] == ["acquire_arm", "run_python"] and words == "Taking the arm."
    assert json.loads(calls[0]["function"]["arguments"]) == {"arm": "arm1", "ttl_s": 1800, "reset": False}
    assert json.loads(calls[1]["function"]["arguments"])["code"] == "print(\"a\")\nprint('b')"
    calls, words = localagent.calls_in_text('<tool_call>\n{"name": "list_arms", "arguments": {}}\n</tool_call>')
    assert calls[0]["function"]["name"] == "list_arms" and words == ""
    assert localagent.calls_in_text("just words") == ([], "just words")


def test_settings_take_a_whole_entry_from_the_environment(monkeypatch):
    """benchmark/run.py hands the model's whole entry over: what is asked besides, and how many looks stay."""
    entry = {"base_url": "http://127.0.0.1:1/v1", "model": "m", "request": {"reasoning_effort": "medium"}, "keep_pictures": 8}
    monkeypatch.setenv("WETROBO_LOCAL_MODEL_ENTRY", json.dumps(entry))
    assert localagent.settings() == entry
    monkeypatch.delenv("WETROBO_LOCAL_MODEL_ENTRY")
    monkeypatch.setenv("WETROBO_LOCAL_MODEL_URL", "http://127.0.0.1:2/v1")
    monkeypatch.setenv("WETROBO_LOCAL_MODEL", "other")
    conf = localagent.settings()
    assert (conf["base_url"], conf["model"], conf["request"]) == ("http://127.0.0.1:2/v1", "other", {})


def test_each_picture_of_a_look_is_named_for_the_model():
    """2026-12-07: shown without a word, arm2's wrist picture was described as arm1's by a model thinking little."""
    answer = json.dumps({"wrist_views": {"arm1": "/a/module3.png", "arm2": "/a/module4.png"}, "snapshot": {}})
    assert localagent.captions(answer, 3) == [
        "Picture 1 of 3: the camera on arm1's own hand (its wrist camera):",
        "Picture 2 of 3: the camera on arm2's own hand (its wrist camera):",
        "Picture 3 of 3: the sheet of all the cameras' pictures, each with its name:"]
    assert localagent.captions("not json", 2) == ["Picture 1 of 2:", "Picture 2 of 2:"]
    assert localagent.captions(json.dumps({"image": "x"}), 1) == ["Picture 1 of 1:"]


def test_pictures_beyond_the_servers_limit_leave_the_conversation_oldest_first():
    """2026-12-07: three looks of three pictures (9) against a server limit of 8 ended the run with HTTP 400."""
    look = lambda n: {"role": "user", "content": [{"type": "text", "text": "x"}] + [{"type": "image_url", "image_url": {"url": "u"}}] * n}  # noqa: E731
    messages = [{"role": "system", "content": "card"}, look(3), {"role": "tool", "content": "a"}, look(3), look(3)]
    seen = [1, 3, 4]
    assert localagent.older_pictures(messages, seen, keep=8, max_images=8) == [1]
    assert localagent.older_pictures(messages, seen, keep=2, max_images=0) == [1]
    assert localagent.older_pictures(messages, seen, keep=8, max_images=0) == []
    messages[1]["content"] = "(pictures from an earlier step, no longer shown)"
    assert localagent.older_pictures(messages, seen, keep=8, max_images=8) == []
    assert localagent.older_pictures(messages, [4], keep=8, max_images=2) == []            # the newest look always stays


def test_a_lease_the_model_took_is_kept_alive_and_forgotten_when_given_back(monkeypatch):
    from hub import leases
    renewed = []
    held = {}
    localagent.note_lease(held, json.dumps({"leased": True, "arm": "arm1", "token": "t1", "ttl_s": 600}))
    localagent.note_lease(held, "not json")
    assert held == {"arm1": "t1"}

    def renew(arm, token):
        renewed.append((arm, token))
        if len(renewed) > 1:
            raise RuntimeError("no live lease")
    monkeypatch.setattr(leases, "renew", renew)
    localagent.keep_leases(held)
    assert renewed == [("arm1", "t1")] and held == {"arm1": "t1"}
    localagent.keep_leases(held)
    assert held == {}


def test_a_thought_cut_off_by_the_token_limit_is_closed_and_the_action_written_after_it(monkeypatch):
    sent = []

    def fake_post(conf, body, timeout_s):
        sent.append(body)
        if len(sent) == 1:
            return {"choices": [{"message": {"content": "", "reasoning": "\nthe cap is left of the pads, so"},
                                 "finish_reason": "length"}], "usage": {"completion_tokens": 4000, "prompt_tokens": 900}}
        return {"choices": [{"message": {"content": "", "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": "finish", "arguments": "{}"}}]},
            "finish_reason": "tool_calls"}], "usage": {"completion_tokens": 20, "prompt_tokens": 950}}
    monkeypatch.setattr(localagent, "_post", fake_post)
    reply = localagent.chat({"base_url": "http://x/v1", "model": "m", "max_tokens": 4000},
                            [{"role": "user", "content": "go"}], [])
    assert reply["thought_cut"] and reply["message"]["tool_calls"][0]["function"]["name"] == "finish"
    assert reply["usage"] == {"completion_tokens": 4020, "prompt_tokens": 1850}
    again = sent[1]
    assert again["continue_final_message"] and again["add_generation_prompt"] is False
    last = again["messages"][-1]
    assert last["role"] == "assistant" and last["content"].startswith("<think>\nthe cap is left of the pads, so")
    assert last["content"].endswith("</think>\n\n") and len(again["messages"]) == 2


def test_a_cut_thought_goes_back_in_the_model_s_own_marks(monkeypatch):
    """Gemma-4 writes its thought between <|channel>thought and <channel|>, not Qwen's <think> (2026-12-08)."""
    sent = []

    def fake_post(conf, body, timeout_s):
        sent.append(body)
        if len(sent) == 1:
            return {"choices": [{"message": {"content": "", "reasoning": "the tube lies"}, "finish_reason": "length"}]}
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
    monkeypatch.setattr(localagent, "_post", fake_post)
    localagent.chat({"base_url": "http://x/v1", "model": "g", "thought_wrap": ["<|channel>thought\n", "\n<channel|>"]},
                    [{"role": "user", "content": "go"}], [])
    last = sent[1]["messages"][-1]["content"]
    assert last.startswith("<|channel>thought\nthe tube lies") and last.endswith("\n<channel|>") and "<think>" not in last


def test_a_reply_that_acted_or_spoke_is_not_continued(monkeypatch):
    sent = []

    def fake_post(conf, body, timeout_s):
        sent.append(body)
        return {"choices": [{"message": {"content": "I will look first.", "reasoning": "long"},
                             "finish_reason": "length"}], "usage": {}}
    monkeypatch.setattr(localagent, "_post", fake_post)
    reply = localagent.chat({"base_url": "http://x/v1", "model": "m"}, [{"role": "user", "content": "go"}], [])
    assert len(sent) == 1 and not reply["thought_cut"]


def _reply(name=None, args="{}", content=""):
    calls = [{"id": "1", "type": "function", "function": {"name": name, "arguments": args}}] if name else []
    return {"message": {"content": content, "tool_calls": calls}, "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def test_proposals_that_agree_need_no_judge(monkeypatch):
    monkeypatch.setattr(localagent, "_ask", lambda *a, **k: (_ for _ in ()).throw(AssertionError("judge asked")))
    replies = [_reply("look", '{"camera": "phone5"}'), _reply("look", '{"camera":  "phone5"}'), _reply(content="hm")]
    assert localagent.pick({}, [], replies) == (0, "all agree")


def test_the_judge_picks_among_proposals_that_differ(monkeypatch):
    asked = []
    monkeypatch.setattr(localagent, "_ask", lambda conf, text, **k: asked.append(text) or '{"choice": "B"}')
    replies = [_reply("run_python", '{"code": "close at old point"}'), _reply(content="thinking aloud"),
               _reply("marks", '{"camera": "phone5", "text": "blue cap"}')]
    chosen, why = localagent.pick({}, [{"role": "system", "content": "card"}, {"role": "user", "content": "hold the tube"}], replies)
    assert chosen == 2 and why == "judge: B"
    assert "A: calls: run_python" in asked[0] and "B: calls: marks" in asked[0]   # only proposals that act are listed
    assert "TASK GIVEN TO THE AGENT:\nhold the tube" in asked[0]


def test_with_a_vote_the_step_most_proposals_name_is_taken_and_the_judge_only_breaks_a_tie(monkeypatch):
    """2026-12-08: where the proposals split, the judge took a step fewer of them had proposed in 19 of 55 splits,
    and the runs with most such picks were the long ones."""
    asked = []
    monkeypatch.setattr(localagent, "_ask", lambda conf, text, **k: asked.append(text) or '{"choice": "B"}')
    vote = {"ensemble": {"vote": True}}
    close = lambda at: _reply("run_python", json.dumps({"code": f'import numpy as np\ncfg = {{"cap_m": {at}}}\n'           # noqa: E731
                                                                 'grip = rct.run(config, "close", os.path.abspath("close"))\nprint(grip)'}))
    measure = _reply("marks", '{"camera": "phone5", "text": "clear tube"}')
    approach = _reply("run_python", json.dumps({"code": 'got = rct.run(config, "approach", out)\narm.move_by(*(up * 0.03))'}))
    assert localagent.step_kind(close([0.2, 0.1, 0.5])) == (("run_python", "close"),)       # whatever numbers it passes
    assert localagent.step_kind(approach) == (("run_python", "approach", "arm.move_by"),)
    assert localagent.step_kind(measure) == ("marks",)
    replies = [measure, close([0.2, 0.1, 0.5]), close([0.21, 0.1, 0.5]), _reply(content="thinking aloud"), close([0.2, 0.11, 0.5])]
    assert localagent.pick(vote, [], replies) == (1, "vote: 3 of 4") and asked == []          # the first of the three
    assert localagent.pick({}, [{"role": "user", "content": "t"}], replies)[1] == "judge: B"  # without "vote": the judge
    asked.clear()
    tie = [measure, close([0.2, 0.1, 0.5]), approach]
    assert localagent.pick(vote, [{"role": "user", "content": "t"}], tie) == (1, "judge: B") and len(asked) == 1
    two_two = [measure, measure, approach, approach]
    assert localagent.pick(vote, [{"role": "user", "content": "t"}], two_two)[1] == "judge: B"


def test_a_majority_objection_is_returned_and_a_minority_is_not():
    assert localagent.objection([{"ok": False, "problem": "old point"}, {"ok": False, "problem": "old"}, {"ok": True}],
                                ["old point", "old"]) == "2 of 3 reviewers object: old point | old"
    assert localagent.objection([{"ok": False, "problem": "x"}, {"ok": True}, {"ok": True}], ["x"]) is None
    assert localagent.objection([], []) is None


def test_an_objection_counts_only_when_its_quoted_evidence_is_really_there(monkeypatch):
    answers = iter(['{"ok": false, "problem": "the point is from before the miss", "evidence": "closed on nothing"}',
                    'Sure. {"ok": true}', "no json",
                    '{"ok": false, "problem": "the lease was released", "evidence": "release_arm returned released: true"}'])
    monkeypatch.setattr(localagent, "_ask", lambda *a, **k: next(answers))
    msgs = [{"role": "system", "content": "card"}, {"role": "user", "content": "hold the tube"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "run_python", "arguments": "{}"}}]},
            {"role": "tool", "content": "{'grasp': 'closed on nothing'}"}]
    verdicts, problems = localagent.review_script({}, msgs, "arm.move_by(0, 0, 0.03)", 4)
    assert len(verdicts) == 3 and problems == ["the point is from before the miss"]
    assert [v.get("dropped") for v in verdicts if v.get("dropped")] == ["the lease was released"]   # an invention


def test_the_digest_tells_the_task_and_each_call_with_what_it_printed():
    msgs = [{"role": "system", "content": "card"}, {"role": "user", "content": "hold the tube"},
            {"role": "assistant", "content": "I look first.", "tool_calls": [{"function": {"name": "marks", "arguments": '{"camera": "phone5"}'}}]},
            {"role": "tool", "content": '{"marks": [{"number": 1}]}'},
            {"role": "user", "content": [{"type": "text", "text": "picture 1: phone5, upright"}, {"type": "image_url", "image_url": {"url": "x"}}]},
            {"role": "user", "content": "Use a tool: go on with the task, or call finish."}]
    task, story = localagent.digest(msgs)
    assert task == "hold the tube"
    assert story.splitlines() == ['CALL: [said: I look first.] marks({"camera": "phone5"})', 'RESULT: {"marks": [{"number": 1}]}',
                                  "PICTURES: picture 1: phone5, upright", "NOTE: Use a tool: go on with the task, or call finish."]


def test_only_scripts_that_move_an_arm_are_reviewed():
    assert localagent.moves_arm('rct.run(config, "close", out)') and localagent.moves_arm("arm.move_by(0, 0, 0.01)")
    assert not localagent.moves_arm("print(tic.point_on_table('arm1', 'phone5', (1, 2), 0.014))")


def test_a_review_sees_the_conversation_before_the_turn_it_reviews():
    msgs = [{"role": "system"}, {"role": "user"}, {"role": "assistant", "n": 1}, {"role": "tool"}, {"role": "assistant", "n": 2}]
    assert localagent.before_turn(msgs) == msgs[:4]


def test_with_an_ensemble_a_moving_script_is_sent_back_once_then_runs(tmp_path, monkeypatch):
    conf = {"base_url": "http://x/v1", "model": "m", "ensemble": {"reviewers": 3}}
    monkeypatch.setattr(localagent, "settings", lambda: conf)
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    script = '{"code": "arm.move_by(0, 0, 0.03)"}'
    turns = iter([_reply("run_python", script), _reply("run_python", script), _reply("finish", '{"outcome": "success", "report": "rose"}')])
    monkeypatch.setattr(localagent, "chat", lambda *a, **k: next(turns))
    reviews = iter([([{"ok": False}] * 3, ["old point"] * 3), ([{"ok": True}] * 3, [])])
    monkeypatch.setattr(localagent, "review_script", lambda *a, **k: (_ for _ in ()).throw(AssertionError("reviewed twice")) if False else next(reviews))
    monkeypatch.setattr(localagent, "review_finish", lambda *a, **k: ([{"ok": True}] * 3, []))
    ran = []
    monkeypatch.setattr(localagent, "run_python", lambda code, *a, **k: ran.append(code) or "moved")

    class FakeHub:
        def __init__(self, member): self.pictures = []
        def tools(self): return {}
        def close(self): pass
    monkeypatch.setattr(localagent, "Hub", FakeHub)
    out = localagent.run("lift", member="tester", max_steps=5)
    assert ran == ["arm.move_by(0, 0, 0.03)"] and out["finished"]["outcome"] == "success"
    lines = [json.loads(l) for l in (Path(out["run"]) / "transcript.jsonl").read_text().splitlines()]
    assert [l["what"] for l in lines if l["kind"] == "review"] == ["run_python"]


def test_the_reviewers_can_be_a_second_model_while_the_acting_one_goes_on(tmp_path, monkeypatch):
    conf = {"base_url": "http://one/v1", "model": "acts", "ensemble": {"reviewers": 3, "reviewer_model": "reader"}}
    monkeypatch.setattr(localagent, "settings", lambda: conf)
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    monkeypatch.setattr(localagent, "other_model", lambda name: {"base_url": "http://two/v1", "model": name} if name else None)
    turns = iter([_reply("run_python", '{"code": "arm.move_by(0, 0, 0.03)"}'),
                  _reply("finish", '{"outcome": "success", "report": "rose"}')])
    monkeypatch.setattr(localagent, "chat", lambda *a, **k: next(turns))
    asked = []
    monkeypatch.setattr(localagent, "review_script", lambda c, *a, **k: asked.append(c["model"]) or ([{"ok": True}] * 3, []))
    monkeypatch.setattr(localagent, "review_finish", lambda c, *a, **k: asked.append(c["model"]) or ([{"ok": True}] * 3, []))
    monkeypatch.setattr(localagent, "run_python", lambda code, *a, **k: "moved")

    class FakeHub:
        def __init__(self, member): self.pictures = []
        def tools(self): return {}
        def close(self): pass
    monkeypatch.setattr(localagent, "Hub", FakeHub)
    out = localagent.run("lift", member="tester", max_steps=5)
    assert out["finished"]["outcome"] == "success"
    assert asked == ["reader", "reader"]            # both reviews went to the other model, not to "acts"


def test_a_reviewer_model_that_is_in_no_entry_says_so(monkeypatch):
    import pytest
    from hub import registry
    monkeypatch.setattr(registry, "site", lambda: {"local_models": {"here": {"base_url": "http://x/v1", "model": "h"}}})
    assert localagent.other_model("here")["model"] == "h"
    assert localagent.other_model(None) is None
    with pytest.raises(SystemExit) as raised:
        localagent.other_model("nowhere")
    assert "nowhere" in str(raised.value) and "here" in str(raised.value)


def test_a_script_past_its_time_is_stopped_and_does_not_live_on(tmp_path):
    import os
    import time
    out = localagent.run_python("import os, time\nopen('pid.txt', 'w').write(str(os.getpid()))\nprint('began', flush=True)\n"
                                "time.sleep(60)\n", tmp_path, "tester", 1, timeout_s=2.0)
    assert "stopped: no end after 2 s" in out and "began" in out
    pid = int((tmp_path / "pid.txt").read_text())
    for _ in range(50):                                 # gone within a few seconds
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        raise AssertionError("the script is still running after its time was up")


def test_a_long_output_keeps_its_beginning_and_its_end():
    text = "rose_mm 28.1\n" + "x" * 9000 + "\nreleased"
    shown = localagent.head_and_tail(text)
    assert shown.startswith("rose_mm 28.1") and shown.endswith("released") and "characters left out" in shown
    assert len(shown) < 4200 and localagent.head_and_tail("short") == "short"


def test_after_the_start_bracket_the_models_first_acquire_does_not_fold_the_arm_again(tmp_path, monkeypatch):
    replies = [{"content": None, "tool_calls": [_call("acquire_arm", arm="arm1")]},
               {"content": None, "tool_calls": [_call("acquire_arm", arm="arm1")]},
               {"content": None, "tool_calls": [_call("finish", outcome="success", report="done")]}]
    hub = _Hub("ada")
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    monkeypatch.setattr(localagent, "settings", lambda: {"base_url": "http://x/v1", "model": "m"})
    monkeypatch.setattr(localagent, "Hub", lambda member: hub)
    monkeypatch.setattr(localagent, "chat", lambda conf, messages, tools: {
        "message": replies.pop(0), "usage": {}, "finish_reason": "stop"})
    monkeypatch.setattr(localagent, "bracket", lambda arm, which: {"which": which, "ok": True, "why": ""})
    monkeypatch.setattr(localagent, "settled", lambda arm: True)
    from hub import leases, scheduler

    class Watch:
        samples = []
        def __init__(self, arm): self.stop_event = type("E", (), {"set": lambda self: None})()
        def start(self): pass
        def join(self, timeout=None): pass
        def summary(self): return {}
    monkeypatch.setattr(scheduler, "Watcher", Watch)
    monkeypatch.setattr(scheduler, "judge", lambda rule, measured: (True, "ok"))
    monkeypatch.setattr(leases, "all_leases", lambda: {})
    monkeypatch.setattr(leases, "release", lambda arm, token: True)
    localagent.run("lift it", arm="arm1", tools=["acquire_arm"], success={"no_torque_fault": True}, member="ada")
    assert [c[1].get("reset") for c in hub.calls] == [False, None]      # only the first, right after the bracket


def test_a_run_past_its_time_ends_as_one_past_its_steps_does(tmp_path, monkeypatch):
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    monkeypatch.setattr(localagent, "settings", lambda: {"base_url": "http://x/v1", "model": "m"})
    monkeypatch.setattr(localagent, "Hub", _Hub)
    clock = iter(range(0, 100000, 400))
    monkeypatch.setattr(localagent.time, "time", lambda: float(next(clock)))
    monkeypatch.setattr(localagent, "chat", lambda conf, messages, tools: {
        "message": {"content": "thinking", "tool_calls": []}, "usage": {}, "finish_reason": "stop"})
    out = localagent.run("lift it", tools=["acquire_arm"], member="ada", max_steps=50, max_seconds=1200)
    assert out["finished"] is None and out["errors"] == ["no finish within 1200 s"] and out["steps"] < 10


def test_two_looks_in_one_step_keep_both_pictures(tmp_path, monkeypatch):
    """2026-12-09: head and phone5 were looked at in one step and both wrote step02_look_0.jpg, so the run that
    could not make the two cameras agree left only one camera's picture behind."""
    import base64
    monkeypatch.setattr(localagent, "settings", lambda: {"base_url": "http://x/v1", "model": "m"})
    monkeypatch.setattr(localagent, "RUNS", tmp_path)
    two = {"message": {"content": "", "tool_calls": [
        {"id": "1", "type": "function", "function": {"name": "look", "arguments": '{"camera": "head"}'}},
        {"id": "2", "type": "function", "function": {"name": "look", "arguments": '{"camera": "phone5"}'}}]},
        "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
    turns = iter([two, _reply("finish", '{"outcome": "success", "report": "looked"}')])
    monkeypatch.setattr(localagent, "chat", lambda *a, **k: next(turns))

    class FakeHub:
        def __init__(self, member): self.pictures = []
        def tools(self): return {"look": {"name": "look", "description": "a camera",
                                          "inputSchema": {"type": "object", "properties": {"camera": {"type": "string"}}}}}
        def call(self, name, args):
            self.pictures = [("image/jpeg", base64.b64encode(args["camera"].encode()).decode())]
            return "{}"
        def close(self): pass
    monkeypatch.setattr(localagent, "Hub", FakeHub)
    out = localagent.run("look at both", tools=["look"], member="tester", max_steps=4)
    kept = sorted(p.name for p in Path(out["run"]).glob("*.jpg"))
    assert len(kept) == 2, kept
    assert {Path(out["run"]).joinpath(n).read_bytes() for n in kept} == {b"head", b"phone5"}
    assert all("head" in n or "phone5" in n for n in kept), kept


def test_older_scripts_and_results_are_shortened_and_the_last_ones_kept_whole():
    """Near the end of a 32k window (Gemma's 01:55 run stopped at step 29): older steps shrink, the last stay whole."""
    messages = [{"role": "system", "content": "card"}, {"role": "user", "content": "task " * 200}]
    for k in range(6):
        code = f"# step {k}\n" + "print('x')\n" * 100
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(k), "type": "function", "function": {"name": "run_python", "arguments": json.dumps({"code": code})}}]})
        messages.append({"role": "tool", "tool_call_id": str(k), "content": f"out {k} " + "y" * 2000})
    left = localagent.shorten_older(messages, recent=4, chars=300)
    tools = [m for m in messages if m["role"] == "tool"]
    calls = [json.loads(m["tool_calls"][0]["function"]["arguments"])["code"] for m in messages if m.get("tool_calls")]
    assert all("shortened to fit" in t["content"] and len(t["content"]) < 400 for t in tools[:2])
    assert all(len(t["content"]) > 2000 for t in tools[2:])                      # the last four results stay whole
    assert all("# [shortened to fit" in c for c in calls[:2]) and all("shortened" not in c for c in calls[2:])
    assert calls[0].startswith("# step 0") and messages[1]["content"].startswith("task")   # the task itself is left
    assert left > 0 and localagent.shorten_older(messages, recent=4, chars=300) == 0       # a second pass finds nothing


def test_the_window_comes_from_the_entry_or_the_server(monkeypatch):
    assert localagent.window_of({"context_tokens": 32768, "base_url": "http://x", "model": "m"}) == 32768

    class Answer:
        def __enter__(self): return io.BytesIO(json.dumps({"data": [{"id": "m", "max_model_len": 65536}]}).encode())
        def __exit__(self, *a): return False
    monkeypatch.setattr(localagent.urllib.request, "urlopen", lambda url, timeout=5: Answer())
    localagent._WINDOWS.clear()
    assert localagent.window_of({"base_url": "http://srv/v1", "model": "m"}) == 65536
    localagent._WINDOWS.clear()
    assert localagent.window_of({"base_url": "http://srv/v1", "model": "other"}) == 0
