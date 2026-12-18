"""A joint-space move keeps to the straight line between where the arm is and where it goes."""
import numpy as np

from hub import motion


def test_every_segment_points_along_what_is_left_so_no_joint_turns_alone():
    # arm3 after setting a tube down, on its way home (2026-12-10): the wrist had 2 rad to go, the others 0.2-0.5
    start = np.array([0.459, 1.416, -0.817, 0.009, 1.105, -1.573])
    home = np.array([0.0, 1.58, -0.58, 0.0, -0.912, -0.96])
    arm = object.__new__(motion.Arm)
    state = {"q": start.copy()}
    arm.q = lambda: state["q"].copy()

    def stream(target, seconds):
        state["q"] = np.asarray(target, float).copy()
        return {}
    arm._stream = stream
    got = arm.move_joints_to(home, duration_s=4.0)
    line = (home - start) / np.linalg.norm(home - start)
    for seg in got["detail"]:
        step = np.array(seg["commanded_rad"])
        assert max(abs(step)) <= motion.MAX_SEGMENT_RAD + 1e-9                     # the kit's limit on one command
        assert abs(abs(step @ line) / np.linalg.norm(step) - 1) < 1e-6            # along the line, not across it
    assert np.allclose(got["q_rad"], home, atol=1e-4)
    assert got["segments"] == int(np.ceil(np.max(np.abs(home - start)) / motion.MAX_SEGMENT_RAD))  # no slower
