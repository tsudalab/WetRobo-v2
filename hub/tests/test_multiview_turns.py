"""Cameras that take turns (the camera modules, one frame each about every 6 s) are waited for, not dropped.

2026-12-07: module and module2 went onto arm3's and arm4's wrists, but snapshot_all kept only frames younger than
2 s, so the wrist views were dropped as stale on most calls; and a frame from before the call shows where the hand
was before its last move."""
import json
import threading
import time

import numpy as np
from PIL import Image

from hub import multiview, registry, vision


def _publish(frames, name, unix_s, turn_s=1.5, colour=(10, 20, 30)):
    Image.new("RGB", (64, 36), colour).save(frames / f"{name}.analysis.jpg")
    (frames / f"{name}.json").write_text(json.dumps({"camera": name, "unix_s": unix_s, "turn_s": turn_s,
                                                     "error": None, "intrinsics": None}))


def _bench(tmp_path, monkeypatch):
    frames = tmp_path / "frames"
    frames.mkdir()
    monkeypatch.setattr(vision, "FRAMES", frames)
    monkeypatch.setattr(registry, "ROOT", tmp_path)
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {
        "a": {"name": "wrist", "turn_group": "modules", "tables": ["left"], "wrist_of": "arm3"},
        "b": {"name": "fixed"}}})
    return frames


def test_next_turn_waits_for_a_frame_taken_after_the_call(tmp_path, monkeypatch):
    frames = _bench(tmp_path, monkeypatch)
    called = time.time()
    _publish(frames, "wrist", called - 0.5)          # published after the call, but its turn began before it
    later = threading.Timer(0.4, lambda: _publish(frames, "wrist", time.time() + 1.6))
    later.start()
    meta = multiview.next_turn("wrist", called, timeout_s=5)
    later.join()
    assert meta["unix_s"] - meta["turn_s"] >= called


def test_a_turn_camera_with_a_frame_seconds_old_is_kept_and_refreshed(tmp_path, monkeypatch):
    frames = _bench(tmp_path, monkeypatch)
    monkeypatch.setattr(vision, "snapshot", lambda name: (_ for _ in ()).throw(RuntimeError("no intrinsics")))
    _publish(frames, "wrist", time.time() - 5.0, colour=(200, 0, 0))   # last round's frame: 5 s old
    _publish(frames, "fixed", time.time())
    refresh = threading.Timer(0.3, lambda: _publish(frames, "wrist", time.time() + 1.6, colour=(0, 200, 0)))
    refresh.start()
    out = multiview.snapshot_all(cameras=None, output=tmp_path / "out", member="tester")
    refresh.join()
    got = {f["camera"] for f in out["frames"]}
    assert got == {"wrist", "fixed"}, out["unavailable_cameras"]
    wrist = np.asarray(Image.open(tmp_path / "out" / "wrist-raw.png"))
    assert wrist[..., 1].mean() > wrist[..., 0].mean()                 # the new frame, not last round's


def test_a_turn_camera_that_never_refreshes_is_listed_not_fatal(tmp_path, monkeypatch):
    frames = _bench(tmp_path, monkeypatch)
    monkeypatch.setattr(multiview, "TURN_WAIT_S", 0.5)
    monkeypatch.setattr(multiview.next_turn, "__defaults__", (0.5,))
    monkeypatch.setattr(vision, "snapshot", lambda name: (_ for _ in ()).throw(RuntimeError("no intrinsics")))
    _publish(frames, "wrist", time.time() - 0.2)
    _publish(frames, "fixed", time.time())
    out = multiview.snapshot_all(cameras=None, output=tmp_path / "out", member="tester")
    assert [f["camera"] for f in out["frames"]] == ["fixed"]
    assert [u["camera"] for u in out["unavailable_cameras"]] == ["wrist"]


class _StillArm:
    def __init__(self, name, token=None):
        self.name, self.profile = name, {}

    def state(self):
        return {"q_rad": [0.0] * 6}

    def tool_axis(self):
        return np.array([0.0, 0.0, -1.0])


def test_the_hands_views_come_first_even_when_cameras_are_named(tmp_path, monkeypatch):
    """Operator 2026-12-07: "make sure the wrist cameras are looked at" — a run named front, side and orbbec in all
    72 of its looks and never saw the cable that pulled a rack over."""
    from hub import motion
    frames = _bench(tmp_path, monkeypatch)
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {
        "a": {"name": "wrist", "turn_group": "modules", "tables": ["left"], "wrist_of": "arm3", "rotate_cw_deg": 90},
        "c": {"name": "other_wrist", "turn_group": "modules", "tables": ["left"], "wrist_of": "arm4"},
        "d": {"name": "right_wrist", "turn_group": "modules", "tables": ["right"], "wrist_of": "arm1"},
        "b": {"name": "fixed"}}})
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm3", "table": "left"}, {"name": "arm4", "table": "left"},
                                                   {"name": "arm1", "table": "right"}])
    monkeypatch.setattr(motion, "Arm", _StillArm)
    monkeypatch.setattr(vision, "snapshot", lambda name: (_ for _ in ()).throw(RuntimeError("no intrinsics")))
    _publish(frames, "fixed", time.time())
    later = time.time() + 1.6
    for name in ("wrist", "other_wrist", "right_wrist"):
        _publish(frames, name, later)
    out = multiview.snapshot_all(arm="arm4", cameras=["fixed"], output=tmp_path / "out", member="tester")
    assert [f["camera"] for f in out["frames"]] == ["other_wrist", "wrist", "fixed"]   # arm4's own hand first
    assert set(out["wrist_views"]) == {"arm3", "arm4"}
    turned = [f for f in out["frames"] if f["camera"] == "wrist"][0]
    assert turned["display_rotated_cw_deg"] == 90


def test_the_agent_is_handed_each_hands_view_whole(tmp_path, monkeypatch):
    from hub import mcp_server
    sheet, hand = tmp_path / "sheet.png", tmp_path / "hand.png"
    Image.new("RGB", (3960, 550), (255, 255, 255)).save(sheet)
    Image.new("RGB", (720, 1280), (0, 200, 0)).save(hand)
    monkeypatch.setattr(multiview, "snapshot_all", lambda **k: {"snapshot": {"image": str(sheet)},
                                                                "wrist_views": {"arm4": str(hand)}, "frames": []})
    result = mcp_server.tool_snapshot_all({"arm": "arm4", "agent": "tester"})
    assert len(result["images_before"]) == 1
    monkeypatch.setitem(mcp_server.BY_NAME, "snapshot_all", lambda args: dict(result))
    reply = mcp_server.respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": "snapshot_all", "arguments": {"arm": "arm4", "agent": "tester"}}})
    kinds = [c["type"] for c in reply["result"]["content"]]
    assert kinds == ["text", "image", "image"]                     # the hand first, then the sheet
    assert "images_before" not in reply["result"]["content"][0]["text"]


def test_a_table_with_a_default_set_is_looked_through_that_set(tmp_path, monkeypatch):
    """Operator 2026-12-07: front, side, orbbec and the two wrists are the left table's default."""
    monkeypatch.setattr(registry, "devices", lambda: {
        "cameras": {"f": {"name": "front", "tables": ["left"]}, "l": {"name": "laptop", "tables": ["left", "right"]},
                    "h": {"name": "head", "tables": ["right"]}},
        "table_cameras": {"left": ["front", "module", "module2"]}})
    monkeypatch.setattr(registry, "arms", lambda: [])
    assert registry.cameras_seeing(["left"]) == ["front", "module", "module2"]   # not the laptop
    assert registry.cameras_seeing(["right"]) == ["head", "laptop"]              # no default: what covers it
    assert registry.cameras_seeing(["left", "right"]) == ["front", "head", "laptop", "module", "module2"]


def test_this_labs_table_defaults_name_only_its_own_cameras_and_tables():
    # whatever lab this runs in: a table's default set (site/registry/devices.json "table_cameras") names cameras
    # that are registered and tables that an arm stands on, and a wrist camera belongs to an arm that exists
    import json as _json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    devices = _json.loads((root / "site/registry/devices.json").read_text())
    names = {c["name"] for c in devices["cameras"].values()}
    arms = {p.stem: _json.loads(p.read_text()) for p in (root / "site/arms").glob("arm*.json")}
    tables = {a.get("table") for a in arms.values() if a.get("table")}
    for table, cams in (devices.get("table_cameras") or {}).items():
        assert table in tables, f"table_cameras names {table!r}, which no arm stands on"
        assert set(cams) <= names, f"table_cameras[{table!r}] names cameras that are not registered: {set(cams) - names}"
    for cam in devices["cameras"].values():
        if cam.get("wrist_of"):
            assert cam["wrist_of"] in arms, f"{cam['name']} is on the wrist of {cam['wrist_of']!r}, which is not an arm here"
