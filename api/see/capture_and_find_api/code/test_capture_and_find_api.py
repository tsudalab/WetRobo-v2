"""Robot-free capture/catalog composition contracts, 2026-10-24."""
import json
from unittest.mock import Mock
import pytest
import capture_views as api


def setup(monkeypatch, tmp_path):
    capture = Mock(return_value=dict(stationary=True, after={'arm':'other_arm'},
        snapshot={'url':'http://lab/current.png'}, frames=[{'frame_unix_s':99.}]))
    search = Mock(return_value={'results':[{'name':'read_only_suggestion'}]})
    monkeypatch.setattr(api, 'capture_views', capture)
    monkeypatch.setattr(api, '_catalog_search', lambda root:search)
    kwargs = dict(hub_root='/hub', arm='other_arm', output=tmp_path/'run', query='current task', limit=4)
    return kwargs, capture, search


def test_capture_first_full_evidence_and_runtime_arm(monkeypatch, tmp_path):
    kw, capture, search = setup(monkeypatch, tmp_path)
    def find(**args):
        receipt = json.loads((tmp_path/'run/capture_search.json').read_text())
        assert receipt['stages']['capture']['report']['after']['arm'] == 'other_arm'
        assert receipt['stages']['capture']['report']['snapshot']['url'] == 'http://lab/current.png'
        return {'results':[]}
    search.side_effect = find
    result = api.capture_and_find_api(**kw)
    assert capture.call_count == search.call_count == 1
    assert search.call_args.kwargs == {'query':'current task', 'limit':4}
    assert result['status'] == 'needs_image_review' and not result['motion_commanded']
    assert result == json.loads((tmp_path/'run/capture_search.json').read_text())
    with pytest.raises(FileExistsError): api.capture_and_find_api(**kw)
    assert capture.call_count == 1


@pytest.mark.parametrize('status', ['needs_image_review', 'rejected', 'triangulation_error'])
def test_optional_measurement_reuses_lower_api_without_upgrading(monkeypatch, tmp_path, status):
    kw, capture, search = setup(monkeypatch, tmp_path)
    measured = Mock(return_value={'status':status, 'stages':{'triangulation':{'ray_distance_m':[.001,.001]}}})
    monkeypatch.setattr(api, 'capture_and_triangulate', measured)
    result = api.capture_and_find_api(**kw, selections='current.json', ray_tolerance_m=.004)
    capture.assert_not_called()
    assert measured.call_args.kwargs['ray_tolerance_m'] == .004
    assert result['status'] == status and search.call_count == 1


def test_catalog_failure_keeps_camera_result_and_never_recaptures(monkeypatch, tmp_path):
    kw, capture, search = setup(monkeypatch, tmp_path)
    search.side_effect = RuntimeError('catalog unavailable')
    result = api.capture_and_find_api(**kw)
    assert result['stages']['find_api']['status'] == 'error'
    assert result['stages']['capture']['report']['snapshot']['url'] == 'http://lab/current.png'
    assert capture.call_count == 1


def test_search_first_captures_after_catalog_with_live_parameters(monkeypatch, tmp_path):
    kw, capture, search = setup(monkeypatch, tmp_path)
    original = capture.return_value
    def snapshot(**args):
        assert search.call_count == 1
        assert args['output'] == tmp_path/'run/views'
        assert args['cameras'] == ['camera_b', 'camera_a']
        receipt = json.loads((tmp_path/'run/capture_search.json').read_text())
        assert receipt['stages']['find_api']['status'] == 'returned'
        return original
    capture.side_effect = snapshot
    result = api.capture_and_find_api(**kw, search_first=True, cameras=['camera_b','camera_a'])
    assert list(result['stages']) == ['find_api', 'capture']
    assert result['stages']['capture']['report']['after']['arm'] == 'other_arm'
    assert result['status'] == 'needs_image_review'


def test_search_first_failure_still_captures_without_repeating_search(monkeypatch, tmp_path):
    kw, capture, search = setup(monkeypatch, tmp_path)
    search.side_effect = RuntimeError('catalog unavailable')
    result = api.capture_and_find_api(**kw, search_first=True)
    assert search.call_count == capture.call_count == 1
    assert result['stages']['find_api']['status'] == 'error'
    assert result['stages']['capture']['report']['snapshot']['url'] == 'http://lab/current.png'


def test_capture_failure_still_allows_read_only_diagnostic_search(monkeypatch, tmp_path):
    kw, capture, search = setup(monkeypatch, tmp_path)
    capture.side_effect = RuntimeError('camera unavailable')
    result = api.capture_and_find_api(**kw)
    assert result['status'] == 'capture_error' and search.call_count == 1
    assert not result['motion_commanded']


@pytest.mark.parametrize('updates', [{'query':''}, {'limit':0}, {'limit':True},
    {'selections':'current.json', 'regions':{'head':[0,0,1,1]}}])
def test_bad_input_never_captures(monkeypatch, tmp_path, updates):
    kw, capture, search = setup(monkeypatch, tmp_path)
    kw.update(updates)
    with pytest.raises(ValueError): api.capture_and_find_api(**kw)
    capture.assert_not_called(); search.assert_not_called()
