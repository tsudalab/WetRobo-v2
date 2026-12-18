"""The lab's monitor screen is supervised where the site has one, and comes back when its own code changes.

Operator, 2026-12-15: 常に更新されるようにできない？ - the screen (admin/site/problem_screen.py) had been started by
hand, and every edit to it meant restarting it by hand: seven times that day alone.
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import supervisor  # noqa: E402


def test_only_a_site_that_has_a_monitor_screen_runs_one(monkeypatch):
    monkeypatch.setattr(supervisor.registry, "arms", lambda: [])
    monkeypatch.setattr(supervisor.registry, "DEVICES", {"cameras": {}})
    monkeypatch.setattr(supervisor.registry, "site", lambda: {})
    assert "problem-screen" not in supervisor.desired()
    monkeypatch.setattr(supervisor.registry, "site", lambda: {"problem_screen": {"display": ":0"}})
    want = supervisor.desired()
    assert want["problem-screen"][-1].endswith("admin/site/problem_screen.py")


def test_a_child_outside_hub_restarts_when_its_own_file_changes(tmp_path, monkeypatch):
    script = tmp_path / "problem_screen.py"
    script.write_text("print(1)\n")
    child = supervisor.Child("problem-screen", [sys.executable, str(script)], tmp_path / "log")
    child.started_s = time.time()
    monkeypatch.setattr(supervisor, "code_signature", lambda: 0.0)        # nothing in hub/ changed
    assert child.code_changed() is False
    later = child.started_s + 5
    os.utime(script, (later, later))                                       # the screen's own file did
    assert child.code_changed() is True
