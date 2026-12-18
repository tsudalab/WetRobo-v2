"""Cameras calibrated by the closed gripper pointing down, with nobody marking; one record per arm a camera sees;
a table found through more than one point (firstbench, 2026-12-02)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

cv2 = pytest.importorskip("cv2")
from scipy.spatial.transform import Rotation  # noqa: E402

from hub import calibrate, calibrate_tip as ct, vision  # noqa: E402

FX = FY = 600.0
CX, CY, W, H = 320.0, 240.0, 640, 480
K = np.array([[FX, 0, CX], [0, FY, CY], [0, 0, 1.0]])
DOWN = np.array([0.0, 0.0, -1.0])


def camera_pose():
    """A camera 0.8 m in front of the bench, looking at it and a little down: robot-from-camera."""
    z = np.array([0.0, 1.0, -0.35])
    z /= np.linalg.norm(z)
    x = np.array([1.0, 0.0, 0.0])
    y = np.cross(z, x)
    T = np.eye(4)
    T[:3, :3] = np.column_stack([x, y, z])
    T[:3, 3] = [0.0, -0.8, 0.45]
    return T


def project(T, point):
    pc = (np.asarray(point) - T[:3, 3]) @ T[:3, :3]
    return np.array([FX * pc[0] / pc[2] + CX, FY * pc[1] / pc[2] + CY]), pc[2]


def make_run(tmp_path, T, moving_extra=False):
    """Pictures of a dark bar (the arm) hanging down to the fingers' end over a light bench, and their records."""
    run = tmp_path / "run"
    run.mkdir()
    poses, truth = [], {}
    grid = [(x, y, z) for z in (0.16, 0.10) for x in (-0.12, 0.0, 0.12) for y in (-0.06, 0.02, 0.10)]
    rng = np.random.default_rng(0)
    for k, tip in enumerate(grid):
        tip = np.asarray(tip, float)
        flange = tip - ct.TIP_M * DOWN
        (u, v), depth = project(T, tip)
        image = np.full((H, W, 3), 205, np.uint8)
        image += rng.integers(0, 6, image.shape, dtype=np.uint8)
        cv2.rectangle(image, (int(u) - 9, 0), (int(u) + 9, int(round(v))), (25, 25, 25), -1)       # the arm, down to its end
        cv2.line(image, (int(u) + 9, 40), (int(u) + 80, 200), (25, 25, 25), 2)                     # its cable: thin
        if moving_extra:                                    # another dark thing that moves and hangs lower
            cv2.rectangle(image, (560, 0), (600, 400 + 6 * k), (25, 25, 25), -1)
        cv2.imwrite(str(run / f"cam_{k:02d}.jpg"), image, [cv2.IMWRITE_JPEG_QUALITY, 95])
        np.savez_compressed(run / f"cam_{k:02d}.npz", depth=np.full((H // 2, W // 2), depth, np.float32), robot=flange,
                            axis=DOWN, q=np.zeros(6), intr=np.asarray([FX, FY, CX, CY, 2.0, 2.0, 0.0]))
        poses.append({"index": k})
        truth[k] = (u, v)
    (run / "run.json").write_text(json.dumps({"arm": "armX", "cameras": ["cam"], "poses": poses}))
    return run, truth


def test_the_fingers_end_is_found_in_every_picture_without_marks(tmp_path):
    T = camera_pose()
    run, truth = make_run(tmp_path, T)
    found = ct.find_tips(run, "cam", rotation=0)
    assert found["kept"] == len(truth) and not found["dropped"]
    for k, (u, v) in truth.items():
        mark = found["marks"][str(k)]
        assert abs(mark[0] - u) < 2.5 and abs(mark[1] - v) < 2.5
    assert json.loads((run / "marks.json").read_text())["cam"] == found["marks"]
    assert Path(found["sheet"]).is_file()


def test_another_dark_thing_that_moves_is_kept_out_by_the_box(tmp_path):
    """arm3's own shoulder in the side camera: larger and lower than the fingers, so it was taken for them."""
    T = camera_pose()
    run, truth = make_run(tmp_path, T, moving_extra=True)
    right = ct.find_tips(run, "cam", rotation=0, roi=(0, 0, 540, H))
    assert right["kept"] == len(truth)
    assert all(mark[0] < 540 for mark in right["marks"].values())
    assert all(abs(right["marks"][str(k)][0] - u) < 2.5 for k, (u, v) in truth.items())


def test_a_rough_transform_says_where_to_look(tmp_path):
    T = camera_pose()
    run, truth = make_run(tmp_path, T, moving_extra=True)
    rough = T.copy()
    rough[:3, 3] += [0.01, 0.0, 0.01]
    found = ct.find_tips(run, "cam", rotation=0, prior=rough)
    assert found["kept"] == len(truth)


def test_the_camera_pose_comes_back_from_the_ends(tmp_path):
    T = camera_pose()
    run, _ = make_run(tmp_path, T)
    marks = ct.find_tips(run, "cam", rotation=0)["marks"]
    idx, points, pixels, depths, k = ct._load(run, "cam", marks, ct.TIP_M)
    fitted = ct._fit_points(points, pixels, k, np.array([0, 0, 1.0]), None, depths)
    got = fitted["T_robot_camera"]
    turn = np.degrees(np.arccos(np.clip((np.trace(got[:3, :3].T @ T[:3, :3]) - 1) / 2, -1, 1)))
    # what matters is where a point seen in the working volume lands, not the camera's own centre
    pc = (points - T[:3, 3]) @ T[:3, :3]
    landed = pc @ got[:3, :3].T + got[:3, 3]
    assert np.linalg.norm(landed - points, axis=1).max() < 0.004 and turn < 1.5
    assert fitted["keep"].all() and float(np.sqrt(np.mean(fitted["lateral_m"] ** 2))) < 0.002


def test_a_wrong_mark_is_left_out_of_the_fit(tmp_path):
    T = camera_pose()
    run, _ = make_run(tmp_path, T)
    marks = ct.find_tips(run, "cam", rotation=0)["marks"]
    idx, points, pixels, depths, k = ct._load(run, "cam", marks, ct.TIP_M)
    pixels[3] += [60, -45]
    fitted = ct._fit_points(points, pixels, k, np.array([0, 0, 1.0]), None, depths)
    assert not fitted["keep"][3] and fitted["keep"].sum() == len(idx) - 1


# ---- one record per arm --------------------------------------------------------------------------------------------
@pytest.fixture
def registry_dir(tmp_path, monkeypatch):
    folder = tmp_path / "calibration"
    folder.mkdir()
    monkeypatch.setattr(vision, "CALIBRATION", folder)
    monkeypatch.setattr(calibrate, "CALIBRATION", folder)
    monkeypatch.setattr(calibrate, "STATE_DIR", tmp_path)
    monkeypatch.setattr(calibrate, "ROOT", tmp_path)
    from hub import notes
    monkeypatch.setattr(notes, "post", lambda *a, **k: None)
    return folder


def shifted(dx):
    T = np.eye(4)
    T[0, 3] = dx
    return {"T_robot_camera": T.tolist(), "rms_m": 0.002, "inliers": 12}


def test_a_camera_keeps_a_record_for_each_arm_it_sees(registry_dir):
    calibrate.register_for_arm("side", "arm4", shifted(0.0), "labowner", "said so")
    calibrate.register_for_arm("side", "arm3", shifted(0.4), "labowner", "said so")
    assert sorted(p.name for p in registry_dir.glob("*.json")) == ["side.arm3.json", "side.arm4.json", "side.json"]
    assert json.loads((registry_dir / "side.json").read_text())["arm"] == "arm4"      # the first arm's is not replaced
    point = np.array([[0.0, 0.0, 1.0]])
    assert vision.to_robot("side", point)[0].tolist() == [0.0, 0.0, 1.0]
    assert vision.to_robot("side", point, arm="arm4")[0].tolist() == [0.0, 0.0, 1.0]
    assert vision.to_robot("side", point, arm="arm3")[0].tolist() == [0.4, 0.0, 1.0]
    assert sorted(vision.calibrated_arms("side")) == ["arm3", "arm4"]


def test_an_arm_the_camera_was_never_calibrated_with_is_refused_by_name(registry_dir):
    calibrate.register_for_arm("side", "arm4", shifted(0.0), "labowner")
    with pytest.raises(PermissionError, match="arm2"):
        vision.to_robot("side", np.zeros((1, 3)), arm="arm2")


def test_the_same_arm_again_replaces_its_record_and_keeps_the_old_one(registry_dir):
    calibrate.register_for_arm("head", "arm1", shifted(0.0), "labowner")
    calibrate.register_for_arm("head", "arm1", shifted(0.1), "labowner")
    assert vision.to_robot("head", np.zeros((1, 3)))[0][0] == 0.1
    kept = sorted(p.name for p in (registry_dir / "history").glob("*.json"))
    assert len(kept) == 2 and kept[0].startswith("head.") and kept[1].startswith("head.")


def test_a_withdrawn_first_record_gives_way_to_another_arms(registry_dir):
    (registry_dir / "phone5.json").write_text(json.dumps({**shifted(0.0), "arm": "arm1", "accepted": False}))
    calibrate.register_for_arm("phone5", "arm2", shifted(0.2), "labowner")
    assert json.loads((registry_dir / "phone5.json").read_text())["arm"] == "arm2"


# ---- the table through more than one point -------------------------------------------------------------------------
def plane_frame(covered=None):
    """A depth picture of a table seen from above at an angle; `covered` (a box in depth pixels) is a nearer,
    differently tilted surface - an arm's flank."""
    h, w = 192, 256
    fx = fy = 200.0
    cx, cy = 127.5, 95.5
    n = np.array([0.0, -0.8, -0.6])
    cols, rows = np.meshgrid(np.arange(w), np.arange(h))
    rays = np.dstack([(cols - cx) / fx, (rows - cy) / fy, np.ones((h, w))])
    depth = 0.45 / -(rays @ n)
    if covered:
        r0, r1, c0, c1 = covered
        m = np.array([0.5, 0.0, -0.866])
        depth[r0:r1, c0:c1] = (0.28 / -(rays @ m))[r0:r1, c0:c1]
    rgb = np.zeros((h * 2, w * 2, 3), np.uint8)
    return vision.Frame("nowhere", rgb, depth.astype(np.float32), fx * 2, fy * 2, cx * 2 + 0.5, cy * 2 + 0.5, 2.0, 2.0, 0.0), n


def tilt_from(plane, n):
    return float(np.degrees(np.arccos(np.clip(abs(np.asarray(plane["normal"]) @ n), 0, 1))))


def test_a_hidden_table_point_does_not_decide_the_table(monkeypatch):
    points = [[0.3, 0.6], [0.75, 0.3], [0.75, 0.8]]
    monkeypatch.setattr(vision, "_configured_table_points", lambda camera: points)
    monkeypatch.setattr(vision, "_configured_table_point", lambda camera: points[0])
    frame, n = plane_frame(covered=(70, 160, 20, 135))          # the first point lies under the arm
    alone = vision.table_plane(frame, (points[0][0] * 511, points[0][1] * 383))
    assert tilt_from(alone, n) > 20                              # what the one point used to give
    plane = vision.table_plane(frame)
    assert tilt_from(plane, n) < 1.0 and "2 of 3" in plane["chosen_as"]


def test_with_every_point_clear_the_first_one_is_the_table(monkeypatch):
    points = [[0.3, 0.6], [0.75, 0.3], [0.75, 0.8]]
    monkeypatch.setattr(vision, "_configured_table_points", lambda camera: points)
    monkeypatch.setattr(vision, "_configured_table_point", lambda camera: points[0])
    frame, n = plane_frame()
    plane = vision.table_plane(frame)
    assert tilt_from(plane, n) < 1.0 and "3 of 3" in plane["chosen_as"]
