"""The monitor shows each Codex session at work as it talks, read from the session's own record.

Operator, 2026-12-15: "on the monitor, each Codex's actual chat, in real time, about 10 s each" and "can it show the
images too?". A record grows as the session works and holds every picture it looked at (61 MB for one demo session
that afternoon), so it is read once from near its end and then only where it grew.
"""
import base64
import importlib.util
import io
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("problem_screen", ROOT / "admin/site/problem_screen.py")
screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)


def _line(kind, payload):
    return json.dumps({"timestamp": "2026-12-15T07:00:00Z", "type": kind, "payload": payload}) + "\n"


def _jpeg() -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 6), (200, 40, 40)).save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def _record(base: Path, now: float) -> Path:
    folder = base / time.strftime("%Y/%m/%d", time.localtime(now))
    folder.mkdir(parents=True)
    path = folder / "rollout-2026-12-15T16-02-35-00000000-0000-7000-8000-000000000032.jsonl"
    path.write_text(
        _line("event_msg", {"type": "thread_settings_applied",
                            "thread_settings": {"model": "gpt-6.3-astra", "service_tier": "priority"}})
        + _line("response_item", {"type": "message", "role": "user",
                                  "content": [{"type": "input_text", "text": "With arm2 only: move one microtube."}]})
        + _line("response_item", {"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": "I counted **5 x 16** holes in the [head view](http://100.1.2.3:8090/a)."}]})
        + _line("response_item", {"type": "custom_tool_call", "name": "exec",
                                  "input": 'await h("acquire_arm",{arm:"arm2",purpose:"demo"})'})
        + _line("response_item", {"type": "custom_tool_call_output", "output": [
            {"type": "input_text", "text": "Script completed\nOutput:\n{\n\"token\": \"abc\"\n}"},
            {"type": "input_image", "image_url": "data:image/jpeg;base64," + _jpeg()}]}))
    return path


def test_a_session_at_work_shows_its_arm_tier_words_and_newest_picture(tmp_path):
    now = time.time()
    _record(tmp_path, now)
    chats = screen.live_chats(now=now, base=tmp_path, cache={})
    assert len(chats) == 1
    chat = chats[0]
    assert (chat["arm"], chat["model"], chat["tier"]) == ("arm2", "gpt-6.3-astra", "Fast")
    kinds = [k for k, _ in chat["entries"]]
    assert kinds == ["user", "codex", "act", "out"]
    said = chat["entries"][1][1]
    assert said == "I counted 5 x 16 holes in the head view."        # no address on a wall in the room, no **
    assert chat["entries"][3][1] == '"token": "abc"'
    assert chat.get("image") and chat.get("image_n") == 1


def test_a_growing_record_is_read_where_it_grew_and_a_quiet_one_leaves_the_pages(tmp_path):
    now = time.time()
    path = _record(tmp_path, now)
    cache = {}
    first = screen.live_chats(now=now, base=tmp_path, cache=cache)[0]
    with path.open("a") as f:
        f.write(_line("response_item", {"type": "function_call", "name": "send_message_to_user_async",
                                        "arguments": json.dumps({"message": "Arm2 is folded."})}))
        f.write(_line("response_item", {"type": "custom_tool_call", "name": "exec",
                                        "input": 'await h("look",{arm:"arm4"})'}))
    again = screen.live_chats(now=now, base=tmp_path, cache=cache)[0]
    assert again["entries"][-2] == ("codex", "Arm2 is folded.")
    assert again["arm"] == "arm4"                                       # the arm of its newest call
    assert len(again["entries"]) == len(first["entries"]) == 6          # the same object, read on
    assert screen.live_chats(now=now + screen.CHAT_LIVE_S + 60, base=tmp_path, cache=cache) == []
    assert cache == {}


def test_a_long_record_keeps_its_settings_from_the_start(tmp_path, monkeypatch):
    now = time.time()
    path = _record(tmp_path, now)
    with path.open("a") as f:
        for i in range(200):
            f.write(_line("response_item", {"type": "custom_tool_call", "name": "exec", "input": f"step({i})"}))
    monkeypatch.setattr(screen, "CHAT_TAIL_BYTES", 4000)
    chat = screen.live_chats(now=now, base=tmp_path, cache={})[0]
    assert chat["tier"] == "Fast" and chat["model"] == "gpt-6.3-astra"
    assert chat["entries"][-1] == ("act", "step(199)")


def test_tokens_in_commands_and_output_are_not_shown_on_the_wall():
    line = screen._one_line('DEMO_TOKEN=ed3d06b6c1b9e7adce0b9d50e420c4dd python3 run.py {"token": "REDACTED"}', 200)
    assert "ed3d06b6" not in line and "c97f9e3e" not in line and "run.py" in line
