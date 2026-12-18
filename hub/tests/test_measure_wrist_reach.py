"""admin/site/measure_wrist_reach.py on a wrist that stops: the range it reports and what it writes."""
import importlib.util
import json
import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def load(monkeypatch, tmp_path, stop_high=1.336, stop_low=None):
    spec = importlib.util.spec_from_file_location("measure_wrist_reach", ROOT / "admin/site/measure_wrist_reach.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    (tmp_path / "site" / "arms").mkdir(parents=True)
    (tmp_path / "site" / "arms" / "armX.json").write_text(json.dumps(
        {"name": "armX", "home_note": "手首", "reach_rad": {"5": [-1.0, 1.0]}}, indent=2, ensure_ascii=True) + "\n")
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    monkeypatch.setattr(tool.time, "sleep", lambda s: None)

    class Arm:
        def __init__(self, name):
            self.wrist, self.moves = -0.9, []

        def q(self):
            return np.array([0, 1.58, -0.58, 0, -0.91, self.wrist])

        def torque(self):
            pressed = (stop_high is not None and self.wrist >= stop_high) or (stop_low is not None and self.wrist <= stop_low)
            return np.array([0, 0, 0, 0, 0, 1.6 if pressed else 0.05])

        def go_home(self, seconds):
            self.wrist = -0.9
            return {"reached": True}

        def to_zero(self, seconds):
            return {"at_zero": True, "worst_joint_error_rad": 0.0}

        def move_joints_to(self, target, seconds):
            wanted = float(target[5])
            if stop_high is not None:
                wanted = min(wanted, stop_high)
            if stop_low is not None:
                wanted = max(wanted, stop_low)
            self.moves.append(wanted - self.wrist)
            self.wrist = wanted
            return {}

    motion = types.ModuleType("hub.motion")
    motion.Arm = Arm
    multiview = types.ModuleType("hub.multiview")
    multiview.snapshot_all = lambda **kw: None
    monkeypatch.setitem(sys.modules, "hub.motion", motion)
    monkeypatch.setitem(sys.modules, "hub.multiview", multiview)
    import hub
    monkeypatch.setattr(hub, "motion", motion, raising=False)
    monkeypatch.setattr(hub, "multiview", multiview, raising=False)
    return tool


def test_a_wrist_that_stops_one_way_and_turns_freely_the_other(monkeypatch, tmp_path, capsys):
    tool = load(monkeypatch, tmp_path, stop_high=1.336)
    assert tool.main(["armX"]) == 0
    report = json.loads(next((tmp_path / "state" / "analysis").glob("joint6_armX_*/report.json")).read_text())
    low, high = report["reach_rad"]["6"]
    assert abs(high - 1.336) < 0.001 and low < -2.9
    assert report["positive"]["at_rad"] == 1.336 and report["negative"] is None
    assert "stops at 1.336 rad" in report["reach_note"] and "turns freely" in report["reach_note"]
    assert "reach_rad" in capsys.readouterr().out
    profile = json.loads((tmp_path / "site" / "arms" / "armX.json").read_text())
    assert profile["reach_rad"] == {"5": [-1.0, 1.0]}                       # not written without --write


def test_write_puts_the_range_into_the_profile_and_keeps_the_rest(monkeypatch, tmp_path):
    tool = load(monkeypatch, tmp_path, stop_high=2.185, stop_low=-1.708)
    assert tool.main(["armX", "--write"]) == 0
    text = (tmp_path / "site" / "arms" / "armX.json").read_text()
    profile = json.loads(text)
    assert profile["reach_rad"]["5"] == [-1.0, 1.0]                         # another joint's record stays
    assert profile["reach_rad"]["6"] == [-1.708, 2.185]
    assert profile["home_note"] == "手首" and "\\u624b" in text       # written as it was written
    assert "measure_wrist_reach.py" in profile["reach_note"]
    assert profile["limits"]["tool_roll_joint_rad"] == [-1.708, 2.185] and profile["limits"]["tool_roll_limit_source"]
