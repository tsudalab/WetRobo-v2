"""No-arm tests for capture -> existing path/event composition, 2026-10-24."""
from pathlib import Path
import pytest
import reviewed_vertical_move as api


def options(tmp_path, **changes):
    return dict(hub_root=tmp_path, output=tmp_path/'attempt', arm='runtime-arm',
        camera='runtime-camera', motion_phase='empty_free', scene_review='Actual scene',
        duration_s=2., waypoint_deltas=[[.02, 0, 0]], **changes)


@pytest.mark.parametrize('execute', [False, True])
@pytest.mark.parametrize('query', [None, 'current empty withdrawal'])
def test_order_live_state_and_lower_receipts(monkeypatch, tmp_path, execute, query):
    import sys
    import numpy as np
    from unittest.mock import Mock
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'bottle_to_front'))
    import move_reviewed
    order = []
    robot = Mock()
    # State changes during the initial observation: the lower API must use the
    # state read when it plans, not an old absolute goal from the first frame.
    robot.state.return_value = {'ee_xyz_m': [1., 2., 3.], 'gripper_ratio': .2}
    robot.tool_axis.return_value = np.array([0., 0., -1.])
    robot.plan_path.return_value = {'valid': True, 'residual_mm': .2}
    robot.move_path.return_value = {'status': 'needs_image_review', 'residual_mm': .3}
    def captured(**kwargs):
        order.append('capture')
        assert kwargs['cameras'] == ['cam-a', 'cam-b']
        robot.state.return_value = {'ee_xyz_m': [4., 5., 6.], 'gripper_ratio': .3}
        return {'snapshot': {'url': 'before'}, 'stationary': True}
    def searched(**kwargs):
        order.append('search')
        assert kwargs.pop('search_first') is True
        assert kwargs.pop('query') == query
        assert kwargs.pop('limit') == 3
        return {'stages': {'find_api': {'result': ['existing-api']},
            'capture': {'report': captured(**kwargs)}}}
    def moved(**kwargs):
        order.append('move')
        return move_reviewed.move_capture_and_mark_event(**kwargs)
    monkeypatch.setattr(move_reviewed, '_path_apis', lambda *args: (
        robot, lambda *a, **k: {'ok': True, 'skipped': True},
        lambda **k: {'snapshot': {'url': 'after', 'source': 'actual-receipt'}}))
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (captured, searched, moved))
    result = api.reviewed_vertical_move(**options(tmp_path, execute=execute,
        find_api_before_query=query, find_api_limit=3, cameras=['cam-a', 'cam-b']))
    assert order == (['search'] if query else []) + ['capture', 'move']
    np.testing.assert_allclose(result['move']['waypoints_m'], [[4.02, 5., 6.]])
    assert result['move']['before']['gripper_ratio'] == .3
    assert result['motion_commanded'] is execute
    assert robot.move_path.call_count == int(execute)
    assert result['status'] == ('needs_image_review' if execute else 'planned')
    assert result['snapshot']['url'] == ('after' if execute else 'before')
    assert result['stages']['plan']['plan']['residual_mm'] == .2
    assert api.read(result['event_receipt']) == result['stages']['move_capture_event']
    assert api.read(result['receipt']) == result
    with pytest.raises(FileExistsError):
        api.reviewed_vertical_move(**options(tmp_path, execute=execute))
    assert robot.move_path.call_count == int(execute)


@pytest.mark.parametrize('capture_failure', [True, False])
def test_failed_stage_retains_evidence_and_does_not_retry(monkeypatch, tmp_path, capture_failure):
    calls = []
    def capture(**kwargs):
        calls.append('capture')
        if capture_failure:
            raise RuntimeError('camera unavailable')
        return {'snapshot': {'url': 'before'}}
    def move(**kwargs):
        calls.append('move')
        raise KeyboardInterrupt('dispatch interrupted')
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, None, move))
    if capture_failure:
        result = api.reviewed_vertical_move(**options(tmp_path, execute=True))
        assert result['status'] == 'adapter_error'
        assert not result['motion_outcome_unknown']
    else:
        with pytest.raises(KeyboardInterrupt):
            api.reviewed_vertical_move(**options(tmp_path, execute=True))
        result = api.read(tmp_path/'attempt/report.json')
        assert result['motion_outcome_unknown']
        assert result['snapshot']['url'] == 'before'
    assert calls == (['capture'] if capture_failure else ['capture', 'move'])


def test_saved_route_is_not_reused(monkeypatch, tmp_path):
    session = tmp_path/'session.json'
    config = options(tmp_path)
    config = {k: str(v) if isinstance(v, Path) else v for k, v in config.items()}
    api.save(session, {'config': config})
    monkeypatch.setattr(api, '_path_stage_apis', lambda: pytest.fail('Old route reused'))
    with pytest.raises(ValueError, match='distance_m'):
        api.reviewed_vertical_move(session, scene_review='New actual review')


def test_previous_review_then_capture_and_new_attempt(monkeypatch, tmp_path):
    calls = []
    old_review = {'views': 'old actual images', 'kind': None, 'note': 'actual review'}
    reviewer = lambda report: None
    def capture(**kwargs):
        calls.append('capture')
        return {'snapshot': {'url': 'current'}}
    def event_move(**kwargs):
        if kwargs.get('resume'):
            assert set(kwargs) == {'hub_root', 'output', 'resume', 'review'}
            assert kwargs['review'] is old_review
            calls.append('review_previous')
            return {'status': 'reviewed', 'stages': {'event': {'status': 'not_needed'}}}
        calls.append('new_attempt')
        assert kwargs['reviewer'] is reviewer
        return {'status': 'no_motion', 'stages': {'move_capture': {'report': {
            'status': 'planned', 'motion_commanded': False}}}}
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, None, event_move))
    result = api.reviewed_vertical_move(**options(tmp_path,
        previous_event_output=tmp_path/'old', previous_event_review=old_review,
        event_reviewer=reviewer))
    assert calls == ['review_previous', 'capture', 'new_attempt']
    assert result['stages']['previous_event']['report']['status'] == 'reviewed'
    assert result['status'] == 'planned'
