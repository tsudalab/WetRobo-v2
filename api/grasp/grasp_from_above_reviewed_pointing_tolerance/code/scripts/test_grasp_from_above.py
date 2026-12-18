"""Exercise the independent grasp gates without connecting to a robot."""
import json
import hashlib
import sys
import time
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from grasp_from_above import TopGrasp, downward_check


@pytest.fixture
def attempt(tmp_path, monkeypatch):
    arm = types.SimpleNamespace(tool_axis=lambda: np.array([0., -1., 0.]),
                                down_axis=lambda: np.array([0., -1., 0.]),
                                q=lambda: np.zeros(6))
    hub = types.ModuleType('hub')
    motion = types.ModuleType('hub.motion')
    motion.Arm = lambda name: arm
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.motion', motion)
    obs = tmp_path/'attempt'/'observation'
    obs.mkdir(parents=True)
    (obs/'raw.png').write_bytes(b'image evidence')
    (obs/'report.json').write_text(json.dumps(dict(frame_s=time.time(), after=dict(q_rad=[0]*6))))
    session = TopGrasp(hub_root=tmp_path, arm='test', camera='test', run=tmp_path/'attempt')
    view_path = tmp_path/'views.json'
    view_path.write_text(json.dumps(dict(stationary=True, after=dict(q_rad=[0]*6), frames=[
        dict(camera=camera, frame_unix_s=time.time(), raw=str(obs/'raw.png')) for camera in ('front','side')
    ])))
    session._save(dict(status='needs_contact_review', arm='test', camera='test', observation=str(obs),
                       review_views=str(view_path), review_cameras=['front','side']))
    calls = []
    def call(*args):
        calls.append(args)
        (session.directory/'close').mkdir()
        (session.directory/'close'/'report.json').write_text('{"motion_commanded":true}')
    monkeypatch.setattr(session, '_call', call)
    review = dict(fingers={name: dict(placement='beside_target', evidence='Visible lateral pad overlap')
                           for name in ('left', 'right')}, target_in_gap=True, opposing_sides=True,
                  target_moved=False, bounded_trial_justified=True, directly_above_target=True,
                  depth_limitations='Single-view depth does not prove pressure or attachment')
    review['views'] = {camera: dict(image_sha256=hashlib.sha256((obs/'raw.png').read_bytes()).hexdigest(),
                                    evidence='Visible opposing cap pads', consistent_with_cap_grasp=True)
                      for camera in ('front','side')}
    return session, arm, review, calls


def test_wrong_axis_cannot_be_replaced_by_contact_review(attempt):
    session, arm, review, calls = attempt
    arm.tool_axis = lambda: np.array([1., 0., 0.])
    assert session.close(review)['status'] == 'needs_pose_correction'
    assert not calls


def test_reviewed_five_degree_tolerance_keeps_separate_contact_gate(attempt):
    session, arm, review, calls = attempt
    receipt = json.loads((session.directory/'receipt.json').read_text())
    receipt.update(pointing_tolerance_deg=5., pointing_review='Operator permits5deg trial')
    session._save(receipt)
    angle=np.radians(3.75)
    arm.tool_axis=lambda: np.array([np.sin(angle), -np.cos(angle), 0.])
    review['fingers']['right']['placement']='occluded'
    result=session.close(review)
    assert result['pointing']['passed'] and result['status']=='contact_review_required'
    assert not calls


@pytest.mark.parametrize('tolerance', [0., -1., 90., float('nan'), float('inf')])
def test_invalid_task_pointing_tolerance(tolerance):
    with pytest.raises(ValueError):
        downward_check([0,0,-1], [0,0,-1], tolerance)


@pytest.mark.parametrize('angle, accepted', [(4.99, True), (5.01, False)])
def test_configured_tolerance_boundary_at_closure(attempt, angle, accepted):
    session, arm, review, calls = attempt
    receipt = json.loads((session.directory/'receipt.json').read_text())
    receipt.update(pointing_tolerance_deg=5., pointing_review='Operator permits 5 deg')
    session._save(receipt)
    theta = np.radians(angle)
    arm.tool_axis = lambda: np.array([np.sin(theta), -np.cos(theta), 0.])
    result = session.close(review)
    assert result['pointing']['passed'] == accepted
    assert bool(calls) == accepted


@pytest.mark.parametrize('above', [False, None])
def test_downward_but_beside_cap_cannot_close(attempt, above):
    session, arm, review, calls = attempt
    review['directly_above_target'] = above
    result = session.close(review)
    assert result['pointing']['passed']
    assert result['contact']['reasons'] == ['directly_above_target_not_verified']
    assert not calls


@pytest.mark.parametrize('placement', ['occluded', 'on_top_or_rim', 'above_target', 'unknown'])
def test_pointing_down_cannot_replace_both_finger_review(attempt, placement):
    session, arm, review, calls = attempt
    review['fingers']['right']['placement'] = placement
    result = session.close(review)
    assert result['pointing']['passed']
    assert result['status'] == 'contact_review_required'
    assert not calls


def test_moved_pose_requires_new_observation(attempt):
    session, arm, review, calls = attempt
    arm.q = lambda: np.array([.01, 0, 0, 0, 0, 0])
    assert session.close(review)['status'] == 'needs_pose_correction'
    assert not calls


def test_stale_image_does_not_close(attempt):
    session, arm, review, calls = attempt
    path = session.directory/'observation'/'report.json'
    obs = json.loads(path.read_text())
    obs['frame_s'] -= 121
    path.write_text(json.dumps(obs))
    assert session.close(review)['contact']['reasons'] == ['stale_image']
    assert not calls


def test_displaced_target_requires_relocalization(attempt):
    session, arm, review, calls = attempt
    review['target_moved'] = True
    result = session.close(review)
    assert result['contact']['status'] == 'relocalize'
    assert not calls


@pytest.mark.parametrize('problem', ['missing', 'contradiction', 'wrong_image'])
def test_every_captured_view_must_be_reviewed(attempt, problem):
    session, arm, review, calls = attempt
    if problem == 'missing':
        del review['views']['side']
    elif problem == 'contradiction':
        review['views']['side']['consistent_with_cap_grasp'] = False
    else:
        review['views']['side']['image_sha256'] = 'old image'
    result = session.close(review)
    assert 'side_not_reviewed_or_inconsistent' in result['contact']['reasons']
    assert not calls


def test_closed_is_not_verified_and_cannot_repeat(attempt):
    session, arm, review, calls = attempt
    result = session.close(review)
    assert result['status'] == 'closed_unverified'
    assert result['grasp_confirmed'] is False
    assert len(calls) == 1
    with pytest.raises(RuntimeError):
        session.close(review)
    assert len(calls) == 1


def test_down_comes_from_runtime_vertical():
    assert downward_check([0, -.707, -.707], [0, -1, -1])['passed']
    assert not downward_check([0, 0, -1], [0, -1, -1])['passed']
    with pytest.raises(ValueError):
        downward_check([0, 0, 0], [0, 0, -1])


@pytest.mark.parametrize('state', ['closed_unverified', 'closing', 'correcting_pose'])
def test_refinement_cannot_repeat_unknown_or_closed_motion(attempt, state):
    session, arm, review, calls = attempt
    session._save(dict(status=state))
    with pytest.raises(RuntimeError):
        session.refine_pose('Fresh scene reviewed')
    assert not calls


def test_refinement_rejects_changed_pose(attempt):
    session, arm, review, calls = attempt
    arm.gripper = lambda: .99
    arm.q = lambda: np.array([.01, 0, 0, 0, 0, 0])
    session._save(dict(status='needs_pose_correction', approach=dict(after=dict(q_rad=[0]*6))))
    with pytest.raises(RuntimeError, match='unchanged'):
        session.refine_pose('Fresh scene reviewed')
    assert not calls


def test_underreached_refinement_never_becomes_contact_approval(attempt, monkeypatch):
    session, arm, review, calls = attempt
    arm.gripper = lambda: .99
    receipt = dict(status='needs_pose_correction', contact_labels=[], arm='test', camera='test',
                   approach=dict(after=dict(q_rad=[0]*6)))
    session._save(receipt)
    def move(script, *args):
        calls.append(script)
        output = Path(args[args.index('--output')+1]); output.mkdir()
        (output/'report.json').write_text(json.dumps(dict(motion_commanded=True,
            observation=dict(tool_axis=[.1, -1, 0]), result=dict(residual_mm=5.),
            after=dict(q_rad=[0]*6))))
    monkeypatch.setattr(session, '_call', move)
    monkeypatch.setattr(session, '_capture_all_views', lambda receipt: None)
    result = session.refine_pose('Fresh scene reviewed')
    assert result['status'] == 'needs_pose_correction'
    assert not result['pointing']['passed'] and result['contact'] is None
    assert len(calls) == 1
    with pytest.raises(RuntimeError):
        session.close(review)
