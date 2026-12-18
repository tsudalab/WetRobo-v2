"""Offline integration: measurements must come from images, not roll receipts."""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from face_alignment import align_face_to_fingers, measure_face_alignment, rank_roll_candidates
from face_alignment import response_axis
from face_alignment import rotate_to_reveal
from face_alignment import roll_closing_alignment


@pytest.mark.parametrize('rotation_deg', [0., 65.])
def test_finger_level_metric_follows_runtime_vertical(rotation_deg):
    import numpy as np
    from scipy.spatial.transform import Rotation
    change = Rotation.from_euler('y', rotation_deg, degrees=True).as_matrix()
    mounted = change@np.array([[0.,0.,1.], [1.,0.,0.], [0.,1.,0.]])
    up = change@np.array([0.,0.,1.])
    initial = roll_closing_alignment(mounted, up, 0.)
    level = roll_closing_alignment(mounted, up, 90.)
    assert initial['closing_axis_tilt_from_support_deg'] == pytest.approx(90.)
    assert level['closing_axis_tilt_from_support_deg'] == pytest.approx(0., abs=1e-6)


@pytest.mark.parametrize('valid', [False, True])
def test_response_candidates_include_level_metrics(tmp_path, monkeypatch, valid):
    import numpy as np
    from types import SimpleNamespace
    from scipy.spatial.transform import Rotation
    from face_alignment import HubPointingAlignmentAdapter
    before, after = tmp_path/'before', tmp_path/'after'
    before.mkdir(); after.mkdir()
    (before/'report.json').write_text(json.dumps({'tool_axis':[1.,0.,0.]}))
    (after/'report.json').write_text(json.dumps({'tool_axis':[.8,0.,-.6]}))
    prior = tmp_path/'response.json'
    prior.write_text(json.dumps(dict(
        before_views=dict(frames=[dict(camera='side', observation=str(before))]),
        after_views=dict(frames=[dict(camera='side', observation=str(after))]),
        before=dict(finger_direction_deg=0.), after=dict(finger_direction_deg=20.))))
    arm = SimpleNamespace(
        profile={'tool':{'jaw_point_link6_m':[0.,0.,.121]}},
        tool_axis=lambda:np.array([.8,0.,-.6]),
        down_axis=lambda:np.array([0.,0.,-1.]), state=lambda:{},
        _fk_pose=lambda q:SimpleNamespace(rotation=lambda:Rotation.from_euler('x',45,degrees=True)))
    clearance = SimpleNamespace(link6_pose=lambda a:(np.eye(3), np.zeros(3)), SITE_IN_LINK6=[0.,0.,0.])
    monkeypatch.setitem(sys.modules, 'hub', SimpleNamespace(clearance=clearance))
    planned = []
    def plan(*args, **kwargs):
        planned.append(kwargs)
        return dict(valid=valid, nominal_terminal_q=[0.]*6)
    monkeypatch.setitem(sys.modules, 'validate_pose', SimpleNamespace(plan_pose=plan))
    adapter = object.__new__(HubPointingAlignmentAdapter)
    adapter.arm, adapter.camera, adapter.duration_s = arm, 'side', 3.
    adapter.start_recovery_tolerance_deg = 1.5
    adapter.prefer_level, adapter.response_trial = True, prior
    measurement = dict(finger_line_px=[[0,0],[1,0]], finger_direction_deg=20., face_direction_deg=30.)
    result = adapter.predict_from_response({}, measurement)
    assert planned[0]['start_settle_tolerance_rad'] == pytest.approx(np.radians(1.5))
    assert result['candidates'][0]['closing_axis_tilt_from_support_deg'] == pytest.approx(0.)
    assert len(result['candidates']) == (2 if valid else 1)
    if valid:
        assert result['candidates'][1]['closing_axis_tilt_from_support_deg'] == pytest.approx(45.)


def test_pointing_execution_forwards_existing_inward_recovery_allowance(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from face_alignment import HubPointingAlignmentAdapter
    calls = []
    def move(**kwargs):
        calls.append(kwargs)
        return {'result':{'within_tolerance':True, 'tool_axis_error_deg':0.}}
    monkeypatch.setitem(sys.modules, 'move_reviewed', SimpleNamespace(move_reviewed=move))
    monkeypatch.setitem(sys.modules, 'hub.registry', SimpleNamespace(ROOT=tmp_path))
    monkeypatch.setitem(sys.modules, 'hub.motion', SimpleNamespace(TOOL_AXIS_TOLERANCE_DEG=2.))
    adapter = object.__new__(HubPointingAlignmentAdapter)
    adapter.run_output, adapter.arm_name, adapter.camera = tmp_path, 'test-arm', 'side'
    adapter.duration_s, adapter.start_recovery_tolerance_deg = 3., 1.5
    result = adapter.execute_candidate({})
    assert result['reached'] is True
    assert calls[0]['start_recovery_tolerance_deg'] == 1.5
    assert len(calls) == 1


def selection(image, *, fingers=None, target='cap-A'):
    return dict(schema_version=1, image_sha256=hashlib.sha256(Path(image).read_bytes()).hexdigest(),
                image_size_px=[101, 101], coordinate_space='pixels', target_id=target,
                reference_line=[[20, 70], [80, 70]], face_landmark='synthetic face diameter',
                finger_points=fingers or [[20, 20], [80, 40]],
                finger_landmark='synthetic corresponding distal tips',
                provenance='Offline fixture; not hardware evidence')


class FakeAdapter:
    def __init__(self, *, failure=False):
        self.calls = []
        self.failure = failure

    def observe(self, output):
        self.calls.append('capture')
        output.mkdir()
        image = output/'image.png'
        Image.new('RGB', (101, 101), 'white' if len(self.calls) == 1 else 'gray').save(image)
        return dict(image=str(image), frames=[dict(camera=c) for c in ['head', 'side', 'realsense']])

    def image(self, views):
        return views['image']

    def predict(self, views, measurement):
        self.calls.append('predict')
        # Deliberately a different model angle from the actual finger direction.
        return dict(modeled_start_line=[[0, 0], [1, 1]], candidates=[
            dict(angle_deg=0., modeled_line=[[0, 0], [1, 1]]),
            dict(angle_deg=-30., modeled_line=[[0, 0], [2, 1]])])

    def preview(self, angle):
        self.calls.append('preview')
        return dict(ok=True, sweep=dict(skipped=True))

    def roll(self, angle):
        self.calls.append('roll')
        if self.failure:
            raise RuntimeError('simulated native interruption')
        return dict(reached=True, achieved_angle_deg=angle)


def test_cap_reference_is_not_a_fake_rectangle(tmp_path):
    image = tmp_path/'cap.png'
    Image.new('RGB', (101, 101)).save(image)
    s = selection(image, fingers=[[80, 20], [20, 20]])
    result = measure_face_alignment(image, s, tmp_path/'measure', tolerance_deg=2.)
    assert result['projected_angle_difference_deg'] == pytest.approx(0)
    assert result['projected_parallel_within_tolerance'] is True
    assert result['face_corners_px'] == []
    assert result['alignment_verified'] is False and result['grasp_verified'] is False
    x, y, w, h = result['detail_viewbox_px']
    for px, py in result['face_line_px']+result['finger_line_px']:
        assert x <= px <= x+w and y <= py <= y+h
    assert (tmp_path/'measure/source.png').read_bytes() == image.read_bytes()
    assert '<polygon' not in (tmp_path/'measure/detail.svg').read_text()


def test_dry_run_never_dispatches(tmp_path):
    adapter = FakeAdapter()
    result = align_face_to_fingers(adapter, lambda v, i, p: selection(i), tmp_path/'dry')
    assert adapter.calls == ['capture', 'predict', 'preview']
    assert result['status'] == 'planned' and result['dispatch_attempted'] is False
    # Observed 18.435 degrees + modeled -18.435 degrees, not model's 26.565 degrees.
    assert result['selected']['predicted_image_error_deg'] == pytest.approx(0)
    assert result['selected']['angle_deg'] == -30


def test_level_preference_keeps_image_metric_without_adding_a_gate():
    observed = dict(face_line_px=[[0,0],[1,0]], finger_line_px=[[0,0],[1,0]])
    candidates = [dict(angle_deg=0., modeled_line=[[0,0],[1,0]],
                       closing_axis_tilt_from_support_deg=40.),
                  dict(angle_deg=31., modeled_line=[[0,0],[1,1]],
                       closing_axis_tilt_from_support_deg=.3)]
    ordinary = rank_roll_candidates(observed, [[0,0],[1,0]], candidates)
    level = rank_roll_candidates(observed, [[0,0],[1,0]], candidates, prefer_level=True)
    assert ordinary[0]['angle_deg'] == 0.
    assert level[0]['angle_deg'] == 31.
    assert abs(level[0]['predicted_image_error_deg']) == pytest.approx(45.)
    assert len(level) == len(candidates)
    assert 'predicted_image_error_deg' not in candidates[0]


def test_support_reference_balances_heading_and_height_without_rejecting_candidates():
    import numpy as np
    from rank_closing_alignment import alignment
    observed = dict(face_line_px=[[0,0],[1,0]], finger_line_px=[[0,0],[1,0]])
    # Perfect levelness with wrong heading and perfect heading with steep fingers
    # both lose to a modest error in each dimension. No new movement threshold.
    candidates = []
    for index, (heading, tilt) in enumerate([(60,0),(0,60),(15,15)]):
        h, t = np.radians([heading, tilt])
        closing = [np.cos(t)*np.cos(h), np.cos(t)*np.sin(h), np.sin(t)]
        candidates.append(dict(angle_deg=index+1, modeled_line=[[0,0],[1,0]],
                               **alignment(closing, [1,0,0], [0,0,1])))
    ranked = rank_roll_candidates(observed, [[0,0],[1,0]], candidates,
                                  prefer_support_reference=True)
    assert ranked[0]['angle_deg'] == 3
    assert len(ranked) == 3
    assert ranked[0]['full_3d_alignment_deg'] < 22


def test_support_reference_uses_existing_ray_plane_and_runtime_up(tmp_path, monkeypatch):
    import types
    import numpy as np
    from face_alignment import HubPointingAlignmentAdapter
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cap/cap_rotation'))
    import review_body_vertical as lower
    hub = types.ModuleType('hub')
    hub.vision, hub.registry, hub.identity = object(), object(), object()
    monkeypatch.setitem(sys.modules, 'hub', hub)
    adapter = object.__new__(HubPointingAlignmentAdapter)
    adapter.camera, adapter.run_output = 'test-camera', tmp_path
    adapter.frame = lambda views: {'observation': str(tmp_path/'views/test-camera')}
    up = np.array([0., .6, .8])
    normal = np.array([0., -.8, .6])
    def ray_plane(options, camera, points, runtime_up, *services):
        assert camera == 'test-camera' and points == [[12,13],[30,40]]
        assert np.allclose(runtime_up, up)
        return {'url':'retained-source-overlay'}, normal
    monkeypatch.setattr(lower, 'review_camera_line', ray_plane)
    result = adapter.measured_support_reference({}, {'face_line_px':[[12,13],[30,40]]}, up)
    direction = np.array(result['direction_robot'])
    assert abs(direction@up) < 1e-12
    assert abs(direction@normal) < 1e-12
    assert abs(direction[0]) == pytest.approx(1)


def test_unknown_after_landmarks_preserve_motion_and_images(tmp_path, monkeypatch):
    import face_alignment
    original = face_alignment.measure_face_alignment

    def measure(image, selected, output, **options):
        result = original(image, selected, output, **options)
        if output.name == 'after_alignment':
            result.pop('projected_angle_difference_deg')
            result['status'] = 'unknown_fingertips'
        return result

    monkeypatch.setattr(face_alignment, 'measure_face_alignment', measure)
    adapter = FakeAdapter()
    result = align_face_to_fingers(adapter, lambda v, i, p: selection(i),
                                  tmp_path/'unknown_after', execute=True)
    assert result['observed_angle_improvement_deg'] is None
    assert result['after']['status'] == 'unknown_fingertips'
    assert result['motion']['reached'] is True
    assert result['alignment_verified'] is False
    assert 'error' not in result
    assert adapter.calls.count('roll') == 1 and adapter.calls.count('capture') == 2


@pytest.mark.parametrize('failure', [False, True])
def test_recaptures_after_success_or_interruption(tmp_path, failure):
    adapter = FakeAdapter(failure=failure)
    def choose(views, image, phase):
        return selection(image, fingers=[[20, 20], [80, 20]] if phase == 'after' else None)
    result = align_face_to_fingers(adapter, choose, tmp_path/'live', execute=True, tolerance_deg=2.)
    assert adapter.calls == ['capture', 'predict', 'preview', 'roll', 'capture']
    assert result['after']['projected_parallel_within_tolerance'] is True
    assert result['observed_angle_improvement_deg'] > 18
    assert result['alignment_verified'] is False and result['grasp_verified'] is False
    assert result['status'] == ('motion_incomplete' if failure else 'measured_after_motion')
    assert json.loads((tmp_path/'live/report.json').read_text()) == result


def test_different_flask_cannot_be_compared(tmp_path):
    def choose(views, image, phase):
        return selection(image, target='cap-A' if phase == 'before' else 'cap-B')
    result = align_face_to_fingers(FakeAdapter(), choose, tmp_path/'different', execute=True)
    assert result['status'] == 'target_identity_changed'
    assert result['observed_angle_improvement_deg'] is None


def test_stale_selection_never_becomes_post_motion_measurement(tmp_path):
    remembered = []
    def choose(views, image, phase):
        if phase == 'before':
            remembered.append(selection(image))
        return remembered[0]
    result = align_face_to_fingers(FakeAdapter(), choose, tmp_path/'stale', execute=True)
    assert result['status'] == 'incomplete'
    assert result['motion']['reached'] is True and 'after_views' in result
    assert 'after' not in result and 'different image' in result['error']


def test_reversal_does_not_change_candidate_ranking():
    m = dict(face_line_px=[[0, 0], [10, 0]], finger_line_px=[[0, 0], [10, 10]])
    candidates = [dict(angle_deg=-45, modeled_line=[[0, 0], [1, -1]]),
                  dict(angle_deg=135, modeled_line=[[0, 0], [-1, 1]])]
    result = rank_roll_candidates(m, [[0, 0], [1, 0]], candidates)
    assert result[0]['angle_deg'] == -45
    m['finger_line_px'].reverse()
    assert rank_roll_candidates(m, [[0, 0], [1, 0]], candidates) == result


def test_pointing_candidate_does_not_dispatch_a_wrist_roll(tmp_path):
    class PointingAdapter(FakeAdapter):
        def preview_candidate(self, candidate):
            self.calls.append('pointing_preview')
            return dict(ok=True)
        def execute_candidate(self, candidate):
            self.calls.append('pointing_move')
            return dict(reached=True)
        def roll(self, angle):
            raise AssertionError('A pointing candidate must not become axial roll')
    adapter = PointingAdapter()
    result = align_face_to_fingers(adapter, lambda v, i, p: selection(i), tmp_path/'point', execute=True)
    assert adapter.calls == ['capture', 'predict', 'pointing_preview', 'pointing_move', 'capture']
    assert result['status'] == 'measured_after_motion'


def test_measured_response_returns_toward_observed_baseline():
    import numpy as np
    a = np.array([0., 0., -1.])
    b = np.array([0., .2, -.98]); b /= np.linalg.norm(b)
    target, fraction = response_axis(a, b, b, 40., -20.)
    expected = (a+b)/np.linalg.norm(a+b)
    assert fraction == pytest.approx(-.5)
    assert target == pytest.approx(expected)
    with pytest.raises(ValueError): response_axis(a, b, b, 0., 20.)


def test_zoom_and_alignment_use_the_same_current_capture(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'see/molmo_er_grasp'))
    import audit_calibration_depth
    original = audit_calibration_depth.pixel_zoom
    calls = []
    def tracked(source, box, output, scale=4):
        calls.append(str(source))
        return original(source, box, output, scale)
    monkeypatch.setattr(audit_calibration_depth, 'pixel_zoom', tracked)
    def choose(views, image, phase):
        detail = views['alignment_detail']
        assert detail['source_image'] == image
        assert Image.open(detail['image']).size == (160, 160)
        return selection(image)
    result = align_face_to_fingers(FakeAdapter(), choose, tmp_path/'detail', execute=True,
                                   detail_box=[10, 10, 90, 90], detail_scale=2)
    assert calls == [result['before_detail']['source_image'], result['after_detail']['source_image']]
    assert calls[0] != calls[1]
    assert result['status'] == 'measured_after_motion'


def test_operator_visibility_stop_recaptures_without_retry(tmp_path):
    adapter = FakeAdapter(failure=True)
    report = rotate_to_reveal(adapter, tmp_path/'reveal', -25.)
    assert adapter.calls == ['capture','preview','roll','capture']
    assert report['status'] == 'interrupted' and report['dispatch_attempted']
    assert report['angle_deg'] == -25. and not report['alignment_verified']
    assert 'after_views' in report


def test_measure_only_never_predicts_or_dispatches(tmp_path):
    adapter = FakeAdapter()
    report = align_face_to_fingers(adapter, lambda v,i,p: selection(i), tmp_path/'measure-only',
                                   measure_only=True, execute=True)
    assert adapter.calls == ['capture']
    assert report['status'] == 'measured_only' and not report['dispatch_attempted']
