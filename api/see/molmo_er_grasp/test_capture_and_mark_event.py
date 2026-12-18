"""Arm-free tests for image-bound capture/event composition and safe resume."""
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import capture_views as api

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
import move_reviewed as lower


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    views = dict(before={'arm': 'different_arm', 'gripper_ratio': .7},
                 stationary=True, snapshot={'source': 'exact/current/report.json', 'url': 'current.png'})
    capture = Mock(return_value=views)
    event = Mock(return_value={'recorded': True})
    search = Mock(return_value={'results': []})
    monkeypatch.setattr(api, 'capture_views', capture)
    monkeypatch.setattr(api, '_catalog_search', lambda root: search)
    monkeypatch.setattr(lower, '_event_api', lambda root: (event, {'other_error'}, 'operator'))
    monkeypatch.setattr(lower, 'move_path_and_capture', Mock(side_effect=AssertionError('No motion')))
    options = dict(hub_root=tmp_path, output=tmp_path/'run', arm='different_arm', cameras=['camera'])
    review = dict(views=views['snapshot']['source'], kind='other_error', note='Actual new observation')
    return options, capture, event, search, review


@pytest.mark.parametrize('with_search', [False, True])
def test_capture_review_event_order_and_combined_evidence(pipeline, with_search):
    options, capture, event, search, review = pipeline
    def reviewer(result):
        assert capture.call_count == 1 and event.call_count == 0
        assert result['stages']['move_capture']['report']['snapshot']['url'] == 'current.png'
        return review
    result = api.capture_and_mark_event(**options, query='current task' if with_search else None,
                                        reviewer=reviewer)
    assert result['status'] == 'reviewed'
    assert result['stages']['move_capture']['report']['motion_commanded'] is False
    assert search.call_count == int(with_search)
    assert event.call_args.kwargs['arm'] == 'different_arm'
    assert result == json.loads((options['output']/'report.json').read_text())


@pytest.mark.parametrize('backend_failure', [False, True])
def test_resume_never_recaptures_or_duplicates_uncertain_event(pipeline, backend_failure):
    options, capture, event, search, review = pipeline
    result = api.capture_and_mark_event(**options)
    assert result['status'] == 'needs_event_review' and not event.called
    if backend_failure:
        event.side_effect = RuntimeError('Response lost after possible dispatch')
    resume = dict(hub_root=options['hub_root'], output=options['output'], resume=True, review=review)
    first = api.capture_and_mark_event(**resume)
    again = api.capture_and_mark_event(**resume)
    assert first == again
    assert event.call_count == capture.call_count == 1
    assert again['status'] == ('event_outcome_unknown' if backend_failure else 'reviewed')


def test_wrong_capture_cannot_label_event_and_review_can_be_corrected(pipeline):
    options, capture, event, search, review = pipeline
    result = api.capture_and_mark_event(**options, reviewer=lambda result: dict(review, views='stale'))
    assert result['status'] == 'review_error' and not event.called
    result = api.capture_and_mark_event(hub_root=options['hub_root'], output=options['output'],
                                       resume=True, review=review)
    assert result['status'] == 'reviewed' and capture.call_count == 1


def test_no_event_is_a_reviewed_outcome_not_a_fabricated_success(pipeline):
    options, capture, event, search, review = pipeline
    result = api.capture_and_mark_event(**options, reviewer=lambda result: dict(review, kind=None))
    assert result['stages']['event']['status'] == 'not_needed' and not event.called


def test_failed_capture_does_not_review_or_record_an_event(pipeline):
    options, capture, event, search, review = pipeline
    capture.side_effect = RuntimeError('Camera unavailable')
    reviewer = Mock(return_value=review)
    result = api.capture_and_mark_event(**options, reviewer=reviewer)
    assert result['status'] == 'capture_error' and not reviewer.called and not event.called


def test_detail_regions_reach_native_capture_before_event(pipeline):
    options, capture, event, search, review = pipeline
    regions = {'camera': [.1, .2, .6, .8]}
    def reviewer(result):
        assert capture.call_args.kwargs['regions'] == regions
        assert not event.called
        return review
    result = api.capture_and_mark_event(**options, regions=regions, reviewer=reviewer)
    assert result['stages']['event']['status'] == 'recorded'
    assert capture.call_count == event.call_count == 1
