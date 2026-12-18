"""Offline runner tests for touch-height and tip-in-cameras handoffs on 2026-12-16."""

from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest

import geometry
import study
from hub import readiness


@pytest.mark.parametrize("onset", [None, 0.0])
def test_descent_evidence(tmp_path, monkeypatch, onset):
    """Keep the minimum separate even when the detected onset is at sample zero."""
    log = tmp_path / "descent"
    log.write_text('{"phase":"step","q":[0,0,0.14],"unix_s":10}\n{"phase":"step","q":[0.003,0.004,0.13],"unix_s":11}\n')
    axis_down = study.Rotation.from_euler("x", np.pi) * study.Rotation.from_euler("xyz", study.SITE_IN_LINK6)
    arm = SimpleNamespace(
        name="fake",
        profile={"tool": {"jaw_tip_link6_m": [0, 0, 0.1]}},
        pressing=lambda **kw: nullcontext(),
        _fk_pose=lambda q: SimpleNamespace(rotation=lambda: axis_down, translation=lambda: q),
    )
    monkeypatch.setattr(study, "basis", lambda name: (np.eye(3), 0))
    monkeypatch.setattr(study, "pose", lambda a: {"tip": [0, 0, 55]})
    monkeypatch.setattr(study, "time", SimpleNamespace(time=lambda: 0, sleep=lambda t: None))
    views = []
    monkeypatch.setattr(study, "at", lambda a, d, cams, n: views.append(cams))
    overlays = []
    monkeypatch.setattr(geometry, "check_under", lambda *args: overlays.append(args))

    def measure(a, descent, **opts):
        assert opts["clear_on_miss"] and descent == 0.03
        return {"motion_log": str(log), "touch": {"after_s": onset} if onset is not None else None}

    monkeypatch.setattr(study.touch_height, "measure", measure)
    study.run(arm, tmp_path, [{"id": "hover", "surface_mm": 40}, {"id": "probe", "touch_mm": 30}], False)
    assert views == [["d405"], ["d405", "side"]]
    assert overlays == [(tmp_path, "hover", 40)]
    result = study.read(tmp_path / "probe" / "contacts.json")
    assert result["onset_s"] == onset
    assert result["minimum_tip_mm"] == pytest.approx([3, 4, 30])
    if onset is None:
        assert result["tip"] is None
        assert result["delta_to_onset_or_minimum_mm"] == pytest.approx([3, 4, -25])
    else:
        assert result["tip"] == pytest.approx([0, 0, 40])


def test_readiness_is_arm_specific(monkeypatch):
    unit = study.HERE.parent
    need = dict(study.read(unit / "needs.json"), folder=unit)
    monkeypatch.setattr(readiness, "_calibrated", lambda arm: ["front", "side", "orbbec"])
    profile = {"tool": {"jaw_tip_link6_m": [0, 0, 0.1]}, "frame": {"vertical_m": [0, 0, 1]}}
    arms = study.read(unit / "results/audit.json")["arms"]
    assert not readiness.missing_for(need, next(iter(arms)), profile)
    missing = readiness.missing_for(need, "unseen", profile)
    assert len(missing) == 2
    assert all("unseen" in x["get"] for x in missing)
