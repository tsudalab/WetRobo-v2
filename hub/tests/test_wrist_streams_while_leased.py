"""While an arm is in use its wrist camera streams on instead of taking a 1.5 s turn every 6 s (operator, 2026-12-11:
「腕を使ってる間はWristは6秒に一回の切り替えやめて、動いてる腕をずっと録画するようにしたほうがいいかな？」), and the other
cameras of its USB bus still get a turn when someone asks for a frame or after IDLE_TURN_S. No camera: the turn state
and the request files only."""
import json
import time

from hub import camd, multiview, vision


def _state(waiting=(), served=None, streaming=None, now=1000.0):
    return {"waiting": {n: now - 0.1 for n in waiting}, "served": dict(served or {}), "began": {},
            "streaming": streaming}


def test_without_an_arm_in_use_the_cameras_take_turns_as_before():
    state = _state(("module", "module2", "module3"), {"module": 990.0, "module2": 980.0, "module3": 995.0})
    assert camd.turn_choice(state, "module2", set(), set(), 1000.0) == "turn"     # served longest ago
    assert camd.turn_choice(state, "module", set(), set(), 1000.0) == "wait"


def test_the_wrist_camera_of_the_arm_in_use_streams_on_while_the_others_wait():
    state = _state(("module", "module2", "module3"), {"module": 999.0, "module2": 980.0, "module3": 985.0})
    assert camd.turn_choice(state, "module", {"module"}, set(), 1000.0) == "stream"
    assert camd.turn_choice(state, "module2", {"module"}, set(), 1000.0) == "wait"
    marked = {**state, "streaming": {"name": "module", "beat_s": 999.5}}
    assert camd.turn_choice(marked, "module2", {"module"}, {"module2"}, 1000.0) == "wait"   # not while it streams
    stale = {**state, "streaming": {"name": "module", "beat_s": 990.0}}                  # its broker stopped
    assert camd.turn_choice(stale, "module", {"module"}, set(), 1000.0) == "stream"


def test_a_camera_asked_for_or_not_served_for_a_minute_gets_a_turn_and_then_the_stream_goes_on():
    now = 1000.0
    state = _state(("module", "module2", "module3"), {"module": 900.0, "module2": 980.0, "module3": 990.0}, now=now)
    # streaming since 900: asked whether to go on, it says no while module2 is asked for
    assert camd.turn_choice(state, "module", {"module"}, {"module2"}, now) == "turn"
    state["served"]["module"] = now                                     # it let go
    assert camd.turn_choice(state, "module2", {"module"}, {"module2"}, now) == "turn"
    assert camd.turn_choice(state, "module3", {"module"}, {"module2"}, now) == "wait"   # not asked, not overdue
    state["served"]["module2"] = now + 2                                # module2 had its turn: the stream again
    assert camd.turn_choice(state, "module", {"module"}, set(), now + 2) == "stream"
    late = now + camd.IDLE_TURN_S + 1                                   # module3 waited a minute: one turn
    assert camd.turn_choice(state, "module3", {"module"}, set(), late) == "turn"


def test_two_arms_in_use_share_the_bus_a_frame_each():
    state = _state(("module", "module3"), {"module": 990.0, "module3": 995.0})
    assert camd.turn_choice(state, "module", {"module", "module3"}, set(), 1000.0) == "turn"
    state["served"]["module"] = 1001.5
    assert camd.turn_choice(state, "module3", {"module", "module3"}, set(), 1001.6) == "turn"


def test_a_request_counts_until_a_turn_of_that_camera_begins_after_it(tmp_path, monkeypatch):
    monkeypatch.setattr(camd, "FRAMES", tmp_path)
    (tmp_path / "module2.want").write_text(repr(1000.0))
    assert camd._wanted({"module2", "module3"}, {"module2": 999.0}, 1001.0) == {"module2"}
    assert camd._wanted({"module2"}, {"module2": 1000.5}, 1001.0) == set()            # its turn began after
    assert camd._wanted({"module2"}, {}, 1000.0 + camd.WANT_S + 1) == set()            # asked too long ago


def test_the_streaming_mark_is_renewed_while_streaming_and_cleared_when_the_camera_lets_go(tmp_path, monkeypatch):
    monkeypatch.setattr(camd, "FRAMES", tmp_path)
    now = time.time()
    (tmp_path / "modules.turn.json").write_text(json.dumps(_state(("module2",), {"module2": now - 5}, now=now)))
    assert camd._stream_mark("modules", "module", lambda: {"module"})
    state = json.loads((tmp_path / "modules.turn.json").read_text())
    assert state["streaming"]["name"] == "module"
    (tmp_path / "module2.want").write_text(repr(time.time()))                       # someone asks for module2
    assert not camd._stream_mark("modules", "module", lambda: {"module"})
    assert json.loads((tmp_path / "modules.turn.json").read_text())["streaming"]["name"] == "module"  # still held
    camd._stream_mark("modules", "module", lambda: {"module"}, end=True)
    state = json.loads((tmp_path / "modules.turn.json").read_text())
    assert state["streaming"] is None and state["served"]["module"] >= now


def test_a_frame_request_is_written_and_a_sandboxed_one_gets_an_idle_arms_newest_frame_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "FRAMES", tmp_path)
    called = time.time()
    (tmp_path / "module2.json").write_text(json.dumps({"camera": "module2", "unix_s": called - 30, "turn_s": 1.5,
                                                       "error": None, "turn_group": "modules"}))
    (tmp_path / "modules.turn.json").write_text(json.dumps({"streaming": {"name": "module", "beat_s": called}}))
    try:
        multiview.next_turn("module2", called, timeout_s=0.3)
    except RuntimeError:
        pass                                                   # it could ask: it waits for the turn it asked for
    assert float((tmp_path / "module2.want").read_text()) == called
    (tmp_path / "module2.want").unlink()
    tmp_path.chmod(0o555)                                      # a sandbox: the frames folder is read-only
    try:
        started = time.time()
        meta = multiview.next_turn("module2", called, timeout_s=5)
    finally:
        tmp_path.chmod(0o755)
    assert time.time() - started < 1 and meta["stale_s"] >= 30 and "idle" in meta["stale_why"]
