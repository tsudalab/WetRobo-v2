"""A depth reading says how far the phone vouches for it (operator, 2026-12-05: "is the LiDAR used properly?").

Measured that day on the right table: the table read true to a centimetre, a tube's cap read 6 cm and
46 cm too far in two cameras. The phone's confidence map, thrown away until then, was not all high on
the cap and all high on the table.
"""
import numpy as np

from hub import camd, vision


def frame(confidence):
    depth = np.full((20, 20), 1.0, np.float32)
    rgb = np.zeros((40, 40, 3), np.uint8)
    return vision.Frame("nowhere", rgb, depth, 50.0, 50.0, 20.0, 20.0, 2.0, 2.0, 0.0, confidence)


def test_a_reading_the_phone_vouches_for_has_no_note():
    reading = vision.point_at(frame(np.full((20, 20), 2, np.uint8)), 20, 20)
    assert reading["confidence"] == {"min": 2, "high_fraction": 1.0, "levels": "0 low, 1 medium, 2 high"}
    assert "note" not in reading
    assert reading["point_m"][2] == 1.0


def test_a_reading_on_a_small_thing_says_so_and_still_answers():
    confidence = np.full((20, 20), 2, np.uint8)
    confidence[9:12, 9:12] = 1
    reading = vision.point_at(frame(confidence), 20, 20)
    assert reading["point_m"] is not None                   # a note, never a refusal
    assert reading["confidence"]["min"] == 1 and reading["confidence"]["high_fraction"] < 1
    assert "triangulate" in reading["note"]


def test_a_camera_without_confidence_reads_as_before():
    reading = vision.point_at(frame(None), 20, 20)
    assert "confidence" not in reading and "note" not in reading


def test_a_mask_reports_the_confidence_inside_it():
    confidence = np.full((20, 20), 2, np.uint8)
    confidence[5:15, 5:15] = 1
    mask = np.zeros((40, 40), bool)
    mask[10:30, 10:30] = True
    result = vision.measure_mask(frame(confidence), mask)
    assert result["confidence"]["high_fraction"] == 0.0
    assert "triangulate" in result["note"]


def test_the_broker_keeps_the_map_only_when_it_matches_the_depth():
    class Session:
        def __init__(self, value):
            self.value = value

        def get_confidence_frame(self):
            if isinstance(self.value, Exception):
                raise self.value
            return self.value

    good = np.array([[0, 1], [2, 2]], np.int32)
    kept = camd.read_confidence(Session(good), (2, 2))
    assert kept.dtype == np.uint8 and kept.tolist() == good.tolist()
    assert camd.read_confidence(Session(good), (3, 3)) is None
    assert camd.read_confidence(Session(RuntimeError("an older app")), (2, 2)) is None
    meta = camd.confidence_meta("head", kept)["depth_confidence"]
    assert meta["file"] == "head.confidence.npy" and meta["fraction_low_medium_high"] == [0.25, 0.25, 0.5]
    assert camd.confidence_meta("orbbec", None) == {"depth_confidence": None}


# ---- a depth camera beside a colour camera (Orbbec): depth drawn into the colour picture ----------------
K = {"fx": 100.0, "fy": 100.0, "cx": 20.0, "cy": 15.0}
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1]


def test_registering_with_no_offset_gives_the_same_picture():
    depth = np.zeros((30, 40), np.float32)
    depth[10:20, 10:30] = 1.0
    out = camd.register_depth(depth, K, K, IDENTITY, [0, 0, 0], (30, 40))
    assert np.allclose(out[11:19, 11:29], 1.0)
    assert out[5, 5] == 0 and out[25, 35] == 0              # nothing measured stays nothing


def test_a_camera_to_one_side_sees_near_things_shifted_and_far_things_hardly():
    near, far = np.zeros((30, 40), np.float32), np.zeros((30, 40), np.float32)
    near[15, 20], far[15, 20] = 0.5, 5.0
    shift = [-0.03, 0, 0]                                   # the depth camera 3 cm to the colour camera's left
    u_near = np.nonzero(camd.register_depth(near, K, K, IDENTITY, shift, (30, 40)))[1].min()
    u_far = np.nonzero(camd.register_depth(far, K, K, IDENTITY, shift, (30, 40)))[1].min()
    assert u_near == 14 and u_far == 19                     # 100 * 0.03 / 0.5 = 6 px; 100 * 0.03 / 5 = 0.6 px


def test_the_nearer_surface_wins_where_two_land_on_one_pixel():
    depth = np.zeros((30, 40), np.float32)
    depth[15, 20], depth[15, 26] = 2.0, 0.5                 # the near one shifts 6 px left, onto the far one's place
    out = camd.register_depth(depth, K, K, IDENTITY, [-0.03, 0, 0], (30, 40))
    assert out[15, 20] == 0.5


def test_intrinsics_follow_the_size_of_the_colour_picture():
    source = object.__new__(camd.OrbbecDepth)
    source.k_rgb, source.rgb_size = {"fx": 489.4, "fy": 489.4, "cx": 322.0, "cy": 213.2}, [640, 480]
    same, half = source.intrinsics_for((480, 640, 3)), source.intrinsics_for((240, 320, 3))
    assert same["fx"] == 489.4 and same["depth_to_rgb_scale"] == [1.0, 1.0] and same["rgb_size"] == [640, 480]
    assert abs(half["fx"] - 244.7) < 1e-6 and abs(half["cy"] - 106.6) < 1e-6
