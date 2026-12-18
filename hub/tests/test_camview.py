"""A camera that moved, fell over or is covered is told apart from one that did not (hub/camview.py)."""
import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
cv2 = pytest.importorskip("cv2")
from hub import camview  # noqa: E402


def bench(seed=0, w=900, h=700):
    """A textured scene, bigger than the view, so a view can be cut from it anywhere."""
    rng = np.random.default_rng(seed)
    img = np.full((h, w), 200, np.uint8)
    for _ in range(400):
        x, y = rng.integers(0, w), rng.integers(0, h)
        cv2.rectangle(img, (int(x), int(y)), (int(x + rng.integers(5, 40)), int(y + rng.integers(5, 40))), int(rng.integers(0, 160)), -1)
    return img


def view(scene, dx=0, dy=0):
    return camview._gray(scene[100 + dy:100 + dy + 480, 100 + dx:100 + dx + 640].copy())


def test_the_same_view_is_the_same_even_with_someone_in_front():
    scene = bench()
    ref, now = view(scene), view(scene)
    now[:, :250] = 120                                          # a person covering a good part of it
    out = camview.compare(ref, now)
    assert out["state"] == "same" and out["shift_px"] < 2


def test_a_knocked_camera_has_moved():
    scene = bench()
    out = camview.compare(view(scene), view(scene, dx=40))
    assert out["state"] == "moved" and out["shift_px"] > 30


def test_a_camera_looking_elsewhere_or_covered_has_changed():
    ref = view(bench(0))
    assert camview.compare(ref, view(bench(1)))["state"] == "changed"
    assert camview.compare(ref, np.full_like(ref, 180))["state"] == "changed"


def test_in_the_dark_it_cannot_tell():
    ref = view(bench())
    assert camview.compare(ref, (ref * 0.1).astype(np.uint8))["state"] == "unknown"


def test_it_is_reported_only_after_two_checks_minutes_apart(monkeypatch):
    scene = bench()
    monkeypatch.setattr(camview, "current", lambda camera: view(bench(1)))
    monkeypatch.setattr(camview, "reference", lambda camera: (view(scene), {"how": "test", "mask": None}))
    first = camview.check("cam")
    assert first["state"] == "changed" and not first["reported"]
    soon = camview.check("cam", first)
    assert not soon["reported"]
    later = dict(first, off_since_s=time.time() - camview.MIN_GAP_S - 1)
    assert camview.check("cam", later)["reported"]
    monkeypatch.setattr(camview, "current", lambda camera: view(scene))
    assert not camview.check("cam", later)["reported"]          # put back: it clears


def test_a_calibration_newer_than_the_kept_view_is_the_reference(tmp_path, monkeypatch):
    """2026-12-15: front and side, calibrated again after they moved, were still 'moved' against views kept on
    12-02. The newer of the kept view and the calibration's first image is the one compared with."""
    import os
    refs, run = tmp_path / "camview", tmp_path / "run"
    refs.mkdir(); run.mkdir()
    monkeypatch.setattr(camview, "REFS", refs)
    cv2.imwrite(str(refs / "front.jpg"), bench(1)[:480, :640])
    cv2.imwrite(str(run / "front_00.jpg"), bench(2)[:480, :640])
    from hub import calibrate
    monkeypatch.setattr(calibrate, "_reference", lambda camera: (run, {"pose": 0}))
    old, new = time.time() - 86400, time.time()
    os.utime(refs / "front.jpg", (old, old)); os.utime(run / "front_00.jpg", (new, new))
    assert "calibration" in camview.reference("front")[1]["how"]
    os.utime(refs / "front.jpg", (new + 60, new + 60))                  # kept after the calibration: the kept view
    assert "calibration" not in camview.reference("front")[1].get("how", "")


def test_a_camera_calibrated_again_after_it_moved_takes_its_present_view(tmp_path, monkeypatch):
    """2026-12-15: front and side moved on 12-10 and were calibrated again in their new places (12-10, 12-13), but
    their calibration pictures had been archived, so they stayed 'moved' against views kept on 12-02. Calibrated
    after the move and still accepted: the present view is the right one. Moved after the calibration, or the
    calibration withdrawn: still listed."""
    import json, os
    refs, calib = tmp_path / "camview", tmp_path / "site" / "registry" / "calibration"
    refs.mkdir(); calib.mkdir(parents=True)
    monkeypatch.setattr(camview, "REFS", refs)
    monkeypatch.setattr(camview, "ROOT", tmp_path)
    cv2.imwrite(str(refs / "front.jpg"), bench(1)[:480, :640])
    t_kept, t_moved, t_cal = 1000.0, 2000.0, 3000.0
    os.utime(refs / "front.jpg", (t_kept, t_kept))
    record = {"accepted": True, "approved_s": t_cal, "approved": "12-10 23:21", "approved_by": "labowner"}
    (calib / "front.json").write_text(json.dumps(record))
    moved = {"state": "moved", "reported": True, "off_since_s": t_moved}
    assert camview.calibrated_after_move("front", moved)["approved_by"] == "labowner"
    assert camview.calibrated_after_move("front", {"state": "moved", "off_since_s": t_cal + 10}) is None   # after
    assert camview.calibrated_after_move("front", {"state": "same"}) is None                              # not moved
    (calib / "front.json").write_text(json.dumps({**record, "accepted": False, "withdrawn_s": t_cal + 5}))
    assert camview.calibrated_after_move("front", moved) is None                                          # withdrawn
