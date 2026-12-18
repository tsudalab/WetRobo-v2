"""The session recorder writes every live camera while an arm is leased, and stops after (2026-11-07)."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import recorder  # noqa: E402


def put_frame(frames: Path, cam: str, t: float, value: int):
    import cv2
    img = np.full((48, 64, 3), value, np.uint8)
    (frames / f"{cam}.jpg").write_bytes(cv2.imencode(".jpg", img)[1].tobytes())
    (frames / f"{cam}.json").write_text(json.dumps({"unix_s": t}))


def test_the_recording_holds_the_full_picture_of_the_cameras_the_site_names_turned_as_people_see_it(tmp_path):
    """Operator, 2026-12-17: "can the picture not be better?" - the recording held the display frame, shrunk for
    the monitor page; the camera gives more. For the cameras the site names; the others as before."""
    import cv2
    frames, out = tmp_path / "frames", tmp_path / "rec"
    frames.mkdir()
    full = np.zeros((96, 128, 3), np.uint8)
    full[:, :64] = 255                                                  # left half white, as the camera sees it
    (frames / "head.analysis.jpg").write_bytes(cv2.imencode(".jpg", full)[1].tobytes())
    (frames / "head.jpg").write_bytes(cv2.imencode(".jpg", np.zeros((64, 48, 3), np.uint8))[1].tobytes())
    (frames / "head.json").write_text(json.dumps({"unix_s": 1000.0, "analysis_frame": "head.analysis.jpg",
                                                  "display_rotated_cw_deg": 90}))
    (frames / "front.analysis.jpg").write_bytes(cv2.imencode(".jpg", full)[1].tobytes())
    (frames / "front.jpg").write_bytes(cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))[1].tobytes())
    (frames / "front.json").write_text(json.dumps({"unix_s": 1000.0, "analysis_frame": "front.analysis.jpg"}))
    put_frame(frames, "side", 1000.0, 90)                               # a camera with no full picture: as before
    rec = recorder.Recorder(frames, out, cameras=lambda: ["head", "side", "front"], free_gb=lambda: 500.0,
                            leased=lambda: [{"arm": "arm1", "holder": "h", "purpose": "p"}], full={"head", "side"})
    assert rec.tick(now=1000.1) == 3
    for seg in list(rec.segments.values()):
        seg.close()
    sizes = {}
    for video in out.rglob("*.mp4"):
        cap = cv2.VideoCapture(str(video))
        ok, frame = cap.read()
        cap.release()
        sizes[video.stem.split("-")[-1]] = frame.shape[:2]
        if "head" in video.stem:
            assert frame[:40].mean() > 200 and frame[-40:].mean() < 60      # turned clockwise: white is on top
    assert sizes == {"head": (128, 96), "side": (48, 64), "front": (48, 64)}     # front is not named: its display frame


def test_records_while_leased_and_closes_after(tmp_path):
    frames, out = tmp_path / "frames", tmp_path / "rec"
    frames.mkdir()
    lease = [{"arm": "arm1", "holder": "labowner", "purpose": "microscope approach"}]
    state = {"leases": lease}
    rec = recorder.Recorder(frames, out, cameras=lambda: ["side", "front"], leased=lambda: state["leases"],
                            free_gb=lambda: 500.0)
    t = 1000.0
    for i in range(5):
        for cam in ("side", "front"):
            put_frame(frames, cam, t + i * 0.25, 40 * i)
        assert rec.tick(now=t + i * 0.25 + 0.1) == 2
    assert rec.tick(now=t + 1.2) == 0                      # no new frames: nothing written twice
    state["leases"] = []
    put_frame(frames, "side", t + 300, 10)
    assert rec.tick(now=t + 300.1) == 0                    # past the idle tail: closed, not recording
    index = [json.loads(l) for l in (out / "index.jsonl").read_text().splitlines()]
    assert sorted(r["camera"] for r in index) == ["front", "side"]
    assert all(r["frames"] == 5 and r["leases"][0]["purpose"] == "microscope approach" for r in index)
    vids = list(out.rglob("*.mp4"))
    assert len(vids) == 2 and all(v.stat().st_size > 0 for v in vids)


def test_nothing_is_recorded_without_a_lease_or_room(tmp_path):
    frames, out = tmp_path / "frames", tmp_path / "rec"
    frames.mkdir()
    put_frame(frames, "side", 50.0, 1)
    rec = recorder.Recorder(frames, out, cameras=lambda: ["side"], leased=lambda: [], free_gb=lambda: 500.0)
    assert rec.tick(now=50.1) == 0
    rec = recorder.Recorder(frames, out, cameras=lambda: ["side"], leased=lambda: [{"arm": "a", "holder": "h",
                            "purpose": "p"}], free_gb=lambda: 0.5)
    assert rec.tick(now=50.1) == 0
    assert not out.exists() or not list(out.rglob("*.mp4"))


def test_leases_are_read_from_the_hub_format(monkeypatch):
    from hub import leases
    monkeypatch.setattr(leases, "all_leases", lambda: {"arm1": {"arm": "arm1", "holder": "labowner", "purpose": "p"}})
    assert recorder.leases_now() == [{"arm": "arm1", "holder": "labowner", "purpose": "p"}]


def test_always_records_without_a_lease(tmp_path):
    frames, out = tmp_path / "frames", tmp_path / "rec"
    frames.mkdir()
    put_frame(frames, "side", 70.0, 5)
    rec = recorder.Recorder(frames, out, cameras=lambda: ["side"], leased=lambda: [], free_gb=lambda: 500.0, always=True)
    assert rec.tick(now=70.1) == 1
    rec.close_all()
    assert len(list(out.rglob("*.mp4"))) == 1


def test_the_disk_floor_is_the_sites_and_only_the_leased_arms_cameras_are_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(recorder, "min_free_gb", lambda: 5.0)
    frames, out = tmp_path / "frames", tmp_path / "rec"
    frames.mkdir()
    for cam in ("side", "front", "head"):
        put_frame(frames, cam, 50.0, 1)
    monkeypatch.setattr(recorder, "cameras_for", lambda leases: ["front", "side"])
    rec = recorder.Recorder(frames, out, leased=lambda: [{"arm": "arm3", "holder": "h", "purpose": "p"}], free_gb=lambda: 6.0)
    assert rec.tick(now=50.1) == 2
    rec.close_all()
    assert sorted(p.name.split("-")[1] for p in out.rglob("*.mp4")) == ["front.mp4", "side.mp4"]


def test_every_camera_that_sees_the_leased_arms_table_is_recorded(monkeypatch):
    from hub import registry, vision
    monkeypatch.setattr(recorder, "camera_names", lambda: ["front", "side", "orbbec", "laptop", "head", "microscope"])
    monkeypatch.setattr(vision, "calibrated_arms", lambda cam: {"front": {"arm4": 1}, "side": {"arm4": 1},
                                                                "head": {"arm1": 1}}.get(cam, {}))
    monkeypatch.setattr(recorder, "_tables", lambda: {"arm1": "right", "arm4": "left"})
    monkeypatch.setattr(registry, "camera_tables", lambda: {"front": {"left"}, "side": {"left"}, "orbbec": {"left"},
                                                            "laptop": {"left", "right"}, "head": {"right"},
                                                            "microscope": set()})
    monkeypatch.setattr(registry, "table_cameras", lambda table: None)          # no table has a default set
    assert recorder.cameras_for([{"arm": "arm4"}]) == ["front", "laptop", "orbbec", "side"]   # not the right's head
    assert recorder.cameras_for([{"arm": "arm1"}]) == ["head", "laptop"]
    # a table's default set is what it is filmed with (operator, 2026-12-07: the left table's is front, side, orbbec
    # and the two wrists)
    monkeypatch.setattr(recorder, "camera_names", lambda: ["front", "side", "orbbec", "laptop", "head", "microscope",
                                                           "module", "module2"])
    monkeypatch.setattr(registry, "table_cameras",
                        lambda table: ["front", "side", "orbbec", "module", "module2"] if table == "left" else None)
    assert recorder.cameras_for([{"arm": "arm4"}]) == ["front", "module", "module2", "orbbec", "side"]
    assert recorder.cameras_for([{"arm": "arm1"}]) == ["head", "laptop"]
