"""The parts of the training run that decide what its score means, checked without torch."""
import importlib.util
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("wrist_pair_train", Path(__file__).with_name("train_depth.py"))
td = importlib.util.module_from_spec(spec)
spec.loader.exec_module(td)


def test_held_out_is_a_later_session_and_only_still_pairs_are_used():
    rows = [{"stem": "020000_000", "still": True}, {"stem": "030000_000", "still": False},
            {"stem": "144600_000", "still": True}, {"stem": "150000_000", "still": True}]
    train, held = td.split(rows, "144500")
    assert [r["stem"] for r in train] == ["020000_000"] and [r["stem"] for r in held] == ["144600_000", "150000_000"]


def test_shrinking_the_picture_scales_the_lens_and_leaves_the_pose():
    mounts = {"teacher": {}, "student": {"intrinsics": {"fx": 1500.0, "fy": 1500.0, "cx": 360.0, "cy": 640.0},
                                         "T_student_teacher_m": np.eye(4).tolist(), "k1": -0.1}}
    small = td.scaled_mounts(mounts, (720, 1280), (294, 518))
    k = small["student"]["intrinsics"]
    assert abs(k["fx"] - 1500 * 294 / 720) < 1e-9 and abs(k["cy"] - 640 * 518 / 1280) < 1e-9
    assert small["student"]["T_student_teacher_m"] == mounts["student"]["T_student_teacher_m"] and small["student"]["k1"] == -0.1
    assert mounts["student"]["intrinsics"]["fx"] == 1500.0          # the full-size mounts are not touched


def test_scores_count_only_labelled_pixels_and_are_in_millimetres():
    label = np.zeros((1, 4, 4), np.float32)
    label[0, 0, :] = 0.20                                           # four labelled pixels at 20 cm
    predicted = np.full((1, 4, 4), 9.0, np.float32)                 # nonsense where there is no label
    predicted[0, 0, :] = [0.203, 0.197, 0.212, 0.200]
    s = td.scores(predicted, label)
    assert s["pixels"] == 4 and abs(s["median_mm"] - 3.0) < 1e-3 and abs(s["mean_mm"] - 4.5) < 1e-3
    assert s["within_5mm"] == 0.75 and s["within_10mm"] == 0.75
    assert list(s["by_range"]) == ["0.15-0.25 m"]


def test_the_view_prior_is_the_per_pixel_median_of_training_labels():
    labels = np.zeros((3, 2, 2), np.float32)
    labels[:, 0, 0] = [0.10, 0.20, 0.30]
    labels[:2, 0, 1] = [0.40, 0.50]                                  # the third picture has no label here
    prior = td.view_prior(labels)
    assert abs(prior[0, 0] - 0.20) < 1e-6 and abs(prior[0, 1] - 0.45) < 1e-6
    assert abs(prior[1, 1] - 0.30) < 1e-6                            # never labelled: the median of everything
