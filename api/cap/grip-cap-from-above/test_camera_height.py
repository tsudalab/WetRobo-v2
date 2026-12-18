"""Offline dispatch-order test for the camera-height recovery after a missed touch."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
import grip_cap

class Arm:
    name = 'test'
    profile = {'frame': {'vertical_m': [0, 0, 1]},
               'tool': {'jaw_tip_link6_m': [0, 0, .14]},
               'gripper': {'max_opening_m': .07}}
    def __init__(self):
        self.calls = []
    def tool_axis(self):
        return np.array([0, 0, -1.])
    def move_path(self, points, **kw):
        self.calls.append(('move', points, kw))
        return {'reached': True}
    def grip(self, ratio):
        self.calls.append(('grip', ratio))
        return {'holding_something': ratio == 0, 'jaw_width_mm': 34 if ratio == 0 else 48}

def test_image_reviews_precede_contact_and_close():
    arm = Arm()
    def review(label, arm, receipt):
        arm.calls.append(('review', label))
    result = grip_cap.grip_camera_height(arm, [.2, .1, .4], 34, review=review)
    assert [x[0] for x in arm.calls] == ['move', 'grip', 'review', 'move', 'review', 'grip']
    assert arm.calls[2][1] == 'open_hover'
    assert arm.calls[4][1] == 'before_close'
    for call in (arm.calls[0], arm.calls[3]):
        assert call[2]['preserve_rotation'] is True
    assert np.allclose(np.array(arm.calls[0][1]) - np.array(arm.calls[3][1]), [[0, 0, .037]])
    assert result['holding_something'] and result['closed_mm'] == 34


def test_an_approach_that_stopped_short_is_finished_by_a_correcting_move():
    """move_path ended 7-8.5 mm above the goal far out over the green rack; the jaws then closed over the tube."""
    class Short(Arm):
        def move_path(self, points, **kw):
            self.calls.append(('move', points, kw))
            return {'residual_mm': 8.0, 'status': 'needs_image_review'}

        def move_to(self, xyz, **kw):
            self.calls.append(('correct', list(xyz), kw))
            return {'residual_mm': 2.1}
    arm = Short()
    result = grip_cap.grip_camera_height(arm, [.2, .1, .4], 11)
    assert [x[0] for x in arm.calls] == ['move', 'grip', 'move', 'correct', 'grip']
    assert np.allclose(arm.calls[3][1], arm.calls[2][1][0]) and arm.calls[3][2]['tool_axis'] is not None
    assert result['approach']['residual_mm_after_correction'] == 2.1


def test_an_approach_that_stopped_on_contact_is_left_as_it_is():
    class Touched(Arm):
        def move_path(self, points, **kw):
            self.calls.append(('move', points, kw))
            return {'residual_mm': 8.0, 'status': 'contact'}
    arm = Touched()
    grip_cap.grip_camera_height(arm, [.2, .1, .4], 11)
    assert [x[0] for x in arm.calls] == ['move', 'grip', 'move', 'grip']
