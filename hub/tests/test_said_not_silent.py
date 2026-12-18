"""Faults that went on unsaid on 2026-12-11 (firstbench) are said now, and nothing is held back to say them:
gpu-onboarding died on one member's unreadable settings and was restarted every 10 s for six hours; three CAN adapters
hung at 19:12 and every check still read "up" for 40 minutes, while the arms' bring-ups waited for good."""
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import armd, coned, gpuonboard, registry, supervisor  # noqa: E402


def test_one_member_that_cannot_be_checked_does_not_stop_the_others(monkeypatch):
    checked, updates = [], []
    monkeypatch.setattr(gpuonboard, "pending_members",
                        lambda: [{"member": "a", "requested_s": time.time()}, {"member": "b", "requested_s": time.time()}])

    def check(member):
        checked.append(member)
        if member == "a":
            raise PermissionError(13, "Permission denied", "/home/a/.wetrobo/gpu/settings.json")
        return {"member": member, "ready": False, "error": "Permission denied (publickey)"}

    monkeypatch.setattr(gpuonboard.gpu, "check", check)
    monkeypatch.setattr(gpuonboard, "_update", lambda member, **kw: updates.append((member, kw)))
    out = gpuonboard.tick(report_after_s=3600.0)
    assert checked == ["a", "b"] and [o["member"] for o in out] == ["a", "b"]
    assert "PermissionError" in updates[0][1]["last_error"]


def test_a_child_that_keeps_stopping_is_said_once_with_its_last_error(tmp_path, monkeypatch):
    posts = []
    monkeypatch.setattr(supervisor, "CRASH_LOOPS", tmp_path / "crash_loops.json")
    monkeypatch.setattr(supervisor, "ROOT", tmp_path)
    from hub import notes
    monkeypatch.setattr(notes, "post", lambda author, body, arm="", tag="": posts.append((author, body, tag)))
    log = tmp_path / "gpu-onboarding.log"
    log.write_text("Traceback (most recent call last):\n  File x\nPermissionError: [Errno 13] Permission denied: "
                   "'/home/a/.wetrobo/gpu/settings.json'\n")
    child = supervisor.Child("gpu-onboarding", ["python3", "x.py"], log)
    now = time.time()
    for i in range(supervisor.CRASH_LOOP_STARTS - 1):
        child.starts = [now - 50 + 10 * j for j in range(i + 1)]
        assert supervisor.note_crash_loop(child) is None                      # not yet a loop
    child.starts = [now - 50 + 10 * j for j in range(supervisor.CRASH_LOOP_STARTS)]
    child.started_s = child.starts[-1]
    first = supervisor.note_crash_loop(child)
    supervisor.note_crash_loop(child)                                           # still looping: not said again
    assert first["last_error"].startswith("PermissionError") and len(posts) == 1
    assert "gpu-onboarding" in posts[0][1] and posts[0][2] == "crash-loop"
    assert "gpu-onboarding" in json.loads((tmp_path / "crash_loops.json").read_text())
    child.started_s = time.time() - supervisor.CRASH_LOOP_WINDOW_S - 1           # has run long enough since
    assert supervisor.clear_crash_loop(child)
    assert json.loads((tmp_path / "crash_loops.json").read_text()) == {}


def test_frames_heard_on_a_bus_are_counted_from_the_interface(tmp_path):
    stats = tmp_path / "can7" / "statistics"
    stats.mkdir(parents=True)
    (stats / "rx_packets").write_text("1000\n")

    def grow():
        time.sleep(0.05)
        (stats / "rx_packets").write_text("1500\n")

    threading.Thread(target=grow).start()
    assert registry.can_heard("can7", 0.2, net=tmp_path) == 2500.0
    assert registry.can_heard("can7", 0.05, net=tmp_path) == 0.0                 # nothing more: silent
    assert registry.can_heard("can9", 0.01, net=tmp_path) is None               # not there
    assert registry.usb_device_path("1-5.4/1-5.4.4/1-5.4.4.3/1-5.4.4.3:1.0") == "1-5.4.4.3"
    assert "restart_can_adapters.sh 1-4.4" in registry.can_silent_hint("can2", "1-4/1-4.4/1-4.4:1.0")


def test_no_arm_server_is_started_on_a_silent_bus_and_the_reason_is_given(monkeypatch):
    started = []
    monkeypatch.setattr(coned, "existing_server", lambda profile: None)
    monkeypatch.setattr(coned, "can_interface", lambda profile: "can2")
    monkeypatch.setattr(coned, "set_can_control_mode", lambda interface: "no answer within 20 s")
    monkeypatch.setattr(registry, "can_heard", lambda interface, seconds=1.0: 0.0)
    monkeypatch.setattr(registry, "arm_can", lambda profile: {"usb_port": "1-4/1-4.4/1-4.4:1.0"})
    monkeypatch.setattr(coned, "start_server", lambda profile, interface: started.append(interface))
    proc, result = coned.start_or_adopt({"name": "arm3", "can_serial": "0041", "backend_port": 18083})
    assert proc is None and not started and result["running"] is False
    assert "restart_can_adapters.sh 1-4.4" in result["blocked_on"]


def test_the_mode_step_is_given_up_when_the_adapter_never_answers(monkeypatch):
    monkeypatch.setattr(coned, "_set_can_control_mode", lambda interface: time.sleep(5) or "Mode Feed: 1")
    started = time.monotonic()
    assert coned.set_can_control_mode("can2", timeout_s=0.2) == "no answer within 0 s"
    assert time.monotonic() - started < 2
    monkeypatch.setattr(coned, "_set_can_control_mode", lambda interface: "Mode Feed: 1")
    assert coned.set_can_control_mode("can2", timeout_s=2) == "Mode Feed: 1"


def test_a_silent_bus_is_said_once_and_its_return_once(monkeypatch):
    said = []
    monkeypatch.setattr(armd, "_note", lambda arm, body, tag: said.append(body))
    silent = {"can": {"silent": True, "heard_per_s": 0.0, "silent_hint": "nothing is heard on can1: ..."}}
    heard = {"can": {"silent": False, "heard_per_s": 5000.0, "actual_interface": "can1"}}
    state = (None, False)
    for t in (0, 5, 11, 20):
        state = armd.say_silent_bus("arm1", {}, silent, *state, now=1000.0 + t)
    assert len(said) == 1 and said[0].startswith("[can silent] arm1")
    state = armd.say_silent_bus("arm1", {}, heard, *state, now=1030.0)
    assert len(said) == 2 and said[1].startswith("[can heard again]") and state == (None, False)
    assert armd.say_silent_bus("arm1", {"_status": "placeholder: off"}, silent, None, False, now=0) == (None, False)
