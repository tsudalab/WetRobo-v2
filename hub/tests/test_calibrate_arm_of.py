"""A flagged camera is calibrated against the arm it can actually see.

2026-12-14: the watcher runs for one arm (`--arm` defaults to arm1) and had spent the day recalibrating
`side` against it. `side` looks at the other table, so every pose came back "seen_by": [], every run ended
asking for marks, the flag never cleared, and arm1 was taken for eight minutes at a time while the bench was
trying to use it. The camera's own record names its arm; that is the one to take.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import calibrate  # noqa: E402


def _record(directory: Path, camera: str, arm: str | None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    body = {"camera": camera, "accepted": True}
    if arm:
        body["arm"] = arm
    (directory / f"{camera}.json").write_text(json.dumps(body))


def test_a_cameras_own_arm_is_read_from_its_record(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CALIBRATION", tmp_path)
    _record(tmp_path, "side", "arm3")
    _record(tmp_path, "head", "arm1")
    assert calibrate.arm_of("side") == "arm3"
    assert calibrate.arm_of("head") == "arm1"


def test_no_record_and_a_broken_one_say_nothing_rather_than_guess(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CALIBRATION", tmp_path)
    assert calibrate.arm_of("nobody") is None
    _record(tmp_path, "front", None)
    assert calibrate.arm_of("front") is None
    (tmp_path / "torn.json").write_text("{not json")
    assert calibrate.arm_of("torn") is None
