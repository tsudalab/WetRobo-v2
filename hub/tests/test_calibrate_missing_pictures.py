"""A calibration run's pictures outlive their directory for a while, then go.

They are copied to the lab archive and removed here once they are old (2026-12-06), so
`state/calibration_runs/<run>/` stays behind empty. On 2026-12-13 every record on file
pointed at an emptied run, and the watcher's own recalibration died on the first one:
`auto_marks` read the reference picture as None and sliced it. Asking a person to mark
the new run is a normal outcome; crashing is not.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hub import calibrate  # noqa: E402


def _run_with_pictures(directory: Path, camera: str, poses=(0, 1)) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    for i in poses:
        picture = rng.integers(0, 255, (240, 320), dtype=np.uint8)
        cv2.imwrite(str(directory / f"{camera}_{i:02d}.jpg"), picture)
        np.savez(directory / f"{camera}_{i:02d}.npz", intr=np.array([300.0, 300.0, 160.0, 120.0]),
                 robot=np.array([0.2, 0.0, 0.3]))
    return directory


def _record(run_dir: Path) -> dict:
    return {"samples": [{"pose": 0, "marked_px": [160.0, 120.0], "robot_m": [0.2, 0.0, 0.3], "used": True}],
            "run_dir": str(run_dir)}


def test_a_record_whose_pictures_are_gone_is_not_the_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CALIBRATION", tmp_path / "calibration")
    (tmp_path / "calibration").mkdir()
    emptied = tmp_path / "runs" / "20261213-030902-arm3-down"
    emptied.mkdir(parents=True)                                     # the directory stayed, the pictures went
    kept = _run_with_pictures(tmp_path / "runs" / "20261213-151132", "side")
    (calibrate.CALIBRATION / "side.json").write_text(json.dumps(_record(emptied)))

    assert calibrate._reference("side") is None                     # not "a directory is there, so use it"

    (calibrate.CALIBRATION / "side.pending.json").write_text(json.dumps(_record(kept)))
    found = calibrate._reference("side")
    assert found is not None and found[0] == kept                   # the one that still has its picture answers


def test_auto_marks_asks_for_marks_instead_of_dying_when_the_reference_picture_is_gone(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CALIBRATION", tmp_path / "calibration")
    (tmp_path / "calibration").mkdir()
    emptied = tmp_path / "runs" / "20261213-030902-arm3-down"
    emptied.mkdir(parents=True)
    (calibrate.CALIBRATION / "side.json").write_text(json.dumps(_record(emptied)))
    new_run = _run_with_pictures(tmp_path / "runs" / "20261213-151132", "side")

    assert calibrate.auto_marks(new_run, "side") is None            # calibrate() turns this into needs_marks

    # The picture is there but unreadable (a truncated copy): the same answer, not a slice of None.
    (emptied / "side_00.jpg").write_bytes(b"not a jpeg")
    assert calibrate.auto_marks(new_run, "side") is None


def test_auto_marks_skips_a_pose_whose_npz_is_gone(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CALIBRATION", tmp_path / "calibration")
    (tmp_path / "calibration").mkdir()
    reference = _run_with_pictures(tmp_path / "runs" / "reference", "side")
    (calibrate.CALIBRATION / "side.json").write_text(json.dumps(
        {**_record(reference), "T_robot_camera": np.eye(4).tolist(), "marker_offset": {"d_m": [0.0, 0.0, 0.0]}}))
    new_run = _run_with_pictures(tmp_path / "runs" / "new", "side")
    for i in (0, 1):
        (new_run / f"side_{i:02d}.npz").unlink()                    # pictures kept, poses gone

    assert calibrate.auto_marks(new_run, "side") is None            # predicted() is never called on a missing pose


def test_refine_marks_keeps_the_marks_it_was_given_when_the_pictures_are_gone(tmp_path):
    emptied = tmp_path / "20261213-030902-arm3-down"
    emptied.mkdir()
    given = {"0": [160.0, 120.0], "1": [162.0, 118.0]}

    assert calibrate.refine_marks(emptied, "side", given) == {"0": [160.0, 120.0], "1": [162.0, 118.0]}


def test_refine_marks_keeps_the_hand_mark_of_the_one_pose_whose_picture_is_gone(tmp_path):
    run = _run_with_pictures(tmp_path / "run", "side", poses=(0, 1, 2))
    (run / "side_02.jpg").unlink()
    given = {"0": [160.0, 120.0], "1": [160.0, 120.0], "2": [161.0, 119.0]}

    out = calibrate.refine_marks(run, "side", given)

    assert out["2"] == [161.0, 119.0]                               # untouched, not an exception
    assert set(out) == {"0", "1", "2"}


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
