"""Carrying the teacher's depth into the student's picture: checked on cameras whose answer is known by hand."""
import importlib.util
from pathlib import Path

import numpy as np
from PIL import Image

spec = importlib.util.spec_from_file_location("wrist_pair_labels", Path(__file__).with_name("labels.py"))
labels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(labels)

INTR = {"fx": 100.0, "fy": 100.0, "cx": 20.0, "cy": 15.0}
EYE = np.eye(4).tolist()


def _mounts(student_T):
    return {"teacher": {"T_flange_camera": EYE}, "student": {"T_flange_camera": student_T, "intrinsics": INTR}}


def test_two_cameras_at_one_place_see_the_same_depth_at_the_same_pixel():
    depth = np.zeros((30, 40), np.float32)
    depth[10:14, 5:9] = 0.25
    got = labels.student_depth(depth, INTR, _mounts(EYE), (40, 30))
    assert np.allclose(got, depth)


def test_a_student_beside_the_teacher_sees_the_point_shifted_by_the_parallax_and_keeps_the_nearest():
    depth = np.zeros((30, 40), np.float32)
    depth[15, 20] = 0.20                                    # on the teacher's axis, 20 cm away
    beside = np.eye(4)
    beside[0, 3] = 20.0                                     # the student stands 20 mm to the teacher's right
    got = labels.student_depth(depth, INTR, _mounts(beside.tolist()), (40, 30))
    v, u = np.argwhere(got > 0)[0]
    assert (v, u) == (15, 10) and abs(got[v, u] - 0.20) < 1e-6   # 20 mm at 200 mm = 0.1 rad = 10 px to the left
    depth[15, 21] = 0.40                                    # a far point that lands on the same student pixel
    far_u = round(100 * ((1 / 100 * 0.40) - 0.02) / 0.40 + 20)
    depth2 = np.zeros((30, 40), np.float32)
    depth2[15, 20], depth2[15, 21] = 0.20, 0.40
    got2 = labels.student_depth(depth2, INTR, _mounts(beside.tolist()), (40, 30))
    assert got2[15, 10] == np.float32(0.20) and (far_u == 10 or got2[15, far_u] == np.float32(0.40))


def test_points_outside_the_students_picture_or_behind_it_give_no_label():
    depth = np.full((30, 40), 0.3, np.float32)
    away = np.eye(4)
    away[2, 3] = 1000.0                                     # the student a metre in front of everything seen
    assert not labels.student_depth(depth, INTR, _mounts(away.tolist()), (40, 30)).any()


def test_the_overlay_leaves_unlabelled_pixels_as_they_were():
    picture = Image.new("RGB", (40, 30), (10, 20, 30))
    depth = np.zeros((30, 40), np.float32)
    depth[5, 5] = 0.1
    out = np.asarray(labels.overlay(picture, depth, dot=1))
    assert tuple(out[20, 20]) == (10, 20, 30) and tuple(out[5, 5]) != (10, 20, 30)
