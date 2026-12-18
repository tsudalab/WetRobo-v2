"""Arm-free orchestration tests; all camera/motion evidence here is synthetic."""
import json
from unittest.mock import Mock

import pytest
import reviewed_vertical_move as api


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    views = dict(before={'arm': 'other_arm', 'gripper_ratio': .6},
                 snapshot={'source': 'current/report.json', 'url': 'current.png'},
                 frames=[dict(camera='other_camera', observation='exact-exposure')])
    captured = dict(status='reviewed', stages={'move_capture': {'report': {
        'before': views['before'], 'stages': {'capture': {'report': views}}}}})
    order = []
    def capture(**options):
        order.append('capture')
        if options['reviewer']:
            options['reviewer'](captured)
        return captured
    def measure(**options):
        order.append('measure')
        return dict(frame_s=42, source_observation=options['observation'],
                    selections=json.loads(options['points'].read_text()), image_url='measured.png')
    capture, measure = Mock(side_effect=capture), Mock(side_effect=measure)
    monkeypatch.setattr(api, '_capture_event_api', lambda: capture)
    monkeypatch.setattr(api, '_measurement_api', lambda: measure)
    monkeypatch.setattr(api, '_path_stage_apis', Mock(side_effect=AssertionError('No motion')))
    options = dict(hub_root=tmp_path, output=tmp_path/'run', camera='other_camera',
                   arm='other_arm', cameras=['other_camera'])
    return options, capture, measure, order, captured


def test_capture_review_select_measure_one_receipt(pipeline):
    options, capture, measure, order, captured = pipeline
    def review(result):
        assert result is captured
        order.append('review')
        return dict(kind=None, note='Synthetic no-event review')
    def select(result):
        assert result is captured
        order.append('select')
        return {'body': {'pixel': [.3, .7], 'height_m': .015}}
    result = api.capture_and_measure(**options, reviewer=review, selector=select,
        query='variable task', limit=3, window_px=0, table_point=[.6, .7])
    assert order == ['capture', 'review', 'select', 'measure']
    assert capture.call_args.kwargs['arm'] == 'other_arm'
    assert capture.call_args.kwargs['query'] == 'variable task'
    assert measure.call_args.kwargs['observation'] == 'exact-exposure'
    assert measure.call_args.kwargs['window_px'] == 0
    assert result['before']['gripper_ratio'] == .6
    assert result['snapshot']['url'] == 'current.png'
    assert result['stages']['measurement']['result']['image_url'] == 'measured.png'
    assert result['status'] == 'measured' and result['motion_commanded'] is False
    assert result == json.loads((options['output']/'report.json').read_text())


def test_points_file_uses_existing_measurement_api(pipeline, tmp_path):
    options, capture, measure, order, captured = pipeline
    points = tmp_path/'points.json'
    points.write_text('{"pad":[0.2,0.4]}')
    result = api.capture_and_measure(**options, points=points)
    assert result['status'] == 'measured' and order == ['capture', 'measure']


def test_failed_capture_never_measures_or_selects(pipeline):
    options, capture, measure, order, captured = pipeline
    capture.side_effect = None
    capture.return_value = dict(status='capture_error', stages={})
    selector = Mock()
    result = api.capture_and_measure(**options, selector=selector)
    assert result['status'] == 'capture_error'
    assert not selector.called and not measure.called


def test_failed_measurement_preserves_captured_images(pipeline):
    options, capture, measure, order, captured = pipeline
    measure.side_effect = ValueError('Unsupported depth')
    result = api.capture_and_measure(**options, selector=lambda _: {'pad': [.2, .4]})
    assert result['status'] == 'measurement_error'
    assert result['snapshot']['url'] == 'current.png'
    assert capture.call_count == measure.call_count == 1


def test_missing_selected_camera_does_not_recapture(pipeline):
    options, capture, measure, order, captured = pipeline
    options['camera'] = 'missing'
    result = api.capture_and_measure(**options, selector=lambda _: {'pad': [.2, .4]})
    assert result['status'] == 'measurement_error'
    assert capture.call_count == 1 and not measure.called


def test_no_silent_overwrite_or_repeated_capture(pipeline):
    options, capture, measure, order, captured = pipeline
    api.capture_and_measure(**options, selector=lambda _: {'pad': [.2, .4]})
    with pytest.raises(FileExistsError):
        api.capture_and_measure(**options, selector=lambda _: {'pad': [.2, .4]})
    assert capture.call_count == 1
