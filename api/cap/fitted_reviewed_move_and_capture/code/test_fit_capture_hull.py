"""Robot-free evidence handoff and no-replay tests for fitted hull composition."""
import time
import pytest
import fit_capture_hull as api


def fixture(tmp_path, monkeypatch, *, refresh=False, capture_ok=True, unknown=False):
    calls = []
    state = dict(arm='test', q_rad=[0.]*6, gripper_ratio=.5)
    def first(**kwargs):
        calls.append('first')
        folder = kwargs['output']/'capture'
        folder.mkdir(parents=True)
        api.save(folder/'report.json', dict(after=state, stationary=True,
            frames=[dict(frame_unix_s=time.time())]))
        lower = dict(stages=dict(capture_refresh=dict(output=str(folder),
            status='needs_image_review' if capture_ok else 'error')))
        return dict(status='goal_unconfirmed', motion_commanded=not refresh,
            motion_outcome_unknown=unknown,
            stages={('refresh' if refresh else 'move_capture'): lower})
    monkeypatch.setattr(api, 'fit_move_capture', first)
    monkeypatch.setattr(api, 'refresh_fit_capture', lambda receipt, **kw: first(**kw))
    monkeypatch.setattr(api, 'current_state', lambda *_: state)
    def hull(**kwargs):
        calls.append(('hull', kwargs))
        return dict(status='needs_outline_review', capture=str(kwargs['capture_report']),
                    images=['current-overlay'], motion_commanded=False)
    monkeypatch.setattr(api, 'measure_captured_hull', hull)
    options = dict(output=tmp_path/'run')
    if refresh:
        lower = tmp_path/'lower.json'
        api.save(lower, dict(hub_root='/hub'))
        source = tmp_path/'source.json'
        api.save(source, {})
        monkeypatch.setattr(api, '_fitted_move_receipt', lambda _: lower)
        options['receipt'] = source
    else:
        options['fit_options'] = dict(hub_root='/hub', execute=True)
    return options, calls, state


@pytest.mark.parametrize('refresh', [False, True])
def test_same_capture_is_reused_and_resume_never_replays(tmp_path, monkeypatch, refresh):
    options, calls, _ = fixture(tmp_path, monkeypatch, refresh=refresh)
    prepared = api.fit_capture_and_hull(**options)
    assert calls == ['first'] and prepared['status'] == 'needs_outline_review'
    result = api.fit_capture_and_hull(output=options['output'], resume=True, selections={'cameras': {}})
    assert calls[1][1]['capture_report'] == prepared['capture_report']
    assert result['stages']['fit_or_refresh'] == prepared['stages']['fit_or_refresh']
    assert result['movement_status'] == 'goal_unconfirmed'
    assert result['motion_commanded'] is (not refresh)
    assert not result['release_authorized']
    with pytest.raises(RuntimeError, match='no automatic replay'):
        api.fit_capture_and_hull(output=options['output'], resume=True, selections={})
    assert len(calls) == 2


def test_callback_completes_one_call_after_new_capture(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    def review(prepared):
        assert calls == ['first'] and api.read(prepared['capture_report'])['stationary']
        return {'cameras': {}}
    result = api.fit_capture_and_hull(**options, reviewer=review)
    assert result['status'] == 'needs_hull_result_review'
    assert len(calls) == 2


@pytest.mark.parametrize('capture_ok,unknown', [(False, False), (True, True)])
def test_failed_or_uncertain_first_stage_is_not_measured(tmp_path, monkeypatch, capture_ok, unknown):
    options, calls, _ = fixture(tmp_path, monkeypatch, capture_ok=capture_ok, unknown=unknown)
    result = api.fit_capture_and_hull(**options, reviewer=lambda _: pytest.fail('review'))
    assert result['status'] == 'first_stage_requires_recovery' and calls == ['first']
    assert result['motion_outcome_unknown'] is unknown


@pytest.mark.parametrize('changed', ['age', 'pose', 'aperture'])
def test_changed_or_stale_evidence_prevents_measurement(tmp_path, monkeypatch, changed):
    options, calls, state = fixture(tmp_path, monkeypatch)
    prepared = api.fit_capture_and_hull(**options)
    if changed == 'age':
        views = api.read(prepared['capture_report'])
        views['frames'][0]['frame_unix_s'] -= 130
        api.save(prepared['capture_report'], views)
    elif changed == 'pose':
        state['q_rad'][0] = .01
    else:
        state['gripper_ratio'] = .7
    result = api.fit_capture_and_hull(output=options['output'], resume=True, selections={})
    assert result['status'] == 'hull_error' and calls == ['first']
    assert result['movement_status'] == 'goal_unconfirmed'


def test_invalid_limits_and_preselected_outlines_rejected_before_first_stage(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        api.fit_capture_and_hull(**options, max_translation_m=-1)
    with pytest.raises(ValueError):
        api.fit_capture_and_hull(**options, selections={})
    assert calls == []


def test_hull_failure_preserves_motion_evidence(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    def fail(**kwargs):
        raise ValueError('inconsistent silhouettes')
    monkeypatch.setattr(api, 'measure_captured_hull', fail)
    result = api.fit_capture_and_hull(**options, reviewer=lambda _: {})
    assert result['status'] == 'hull_error'
    assert result['movement_status'] == 'goal_unconfirmed'
    assert result['motion_commanded'] and not result['motion_outcome_unknown']
    assert calls == ['first']


def test_centering_uses_exact_hull_and_named_bounds(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    hull = dict(vertices_robot_m=[[1, 2, 3]], vertical=[0, 1, 1],
        support_projection=dict(alternatives=[dict(support_robot_m=[[4, 5, 6]])]))
    monkeypatch.setattr(api, 'measure_captured_hull', lambda **kw: hull)
    def center(vertices, surfaces, up, **kwargs):
        assert vertices == hull['vertices_robot_m'] and up == hull['vertical']
        assert surfaces == [[[4, 5, 6]]]
        assert kwargs == dict(margin_m=.007, max_translation_m=.08)
        return dict(status='translation_limit_exceeded', motion_commanded=False)
    monkeypatch.setattr(api, 'propose_centering', center)
    result = api.fit_capture_and_hull(**options, reviewer=lambda _: {},
                                     margin_m=.007, max_translation_m=.08)
    assert result['stages']['hull'] == hull
    assert result['stages']['centering']['status'] == 'translation_limit_exceeded'
    assert calls == ['first']


def fake_search(monkeypatch, calls, *, fail=False):
    def search(result, *, query, limit, hub_root):
        calls.append(('search', query, limit, hub_root))
        result['stages']['find_api'] = dict(status='error' if fail else 'returned',
            query=query, limit=limit, result={'results': [{'name': 'suggestion-only'}]})
        return result
    monkeypatch.setattr(api, 'append_api_search', search)


@pytest.mark.parametrize('refresh', [False, True])
def test_discovery_precedes_current_capture_and_keeps_both_results(tmp_path, monkeypatch, refresh):
    options, calls, _ = fixture(tmp_path, monkeypatch, refresh=refresh)
    fake_search(monkeypatch, calls)
    result = api.fit_capture_and_hull(**options, query='current support plane', limit=4)
    assert calls == [('search', 'current support plane', 4, '/hub'), 'first']
    assert result['stages']['find_api']['status'] == 'returned'
    assert result['movement_status'] == 'goal_unconfirmed'
    assert result['status'] == 'needs_outline_review'
    assert result['search_history'] == [result['stages']['find_api']]


def test_search_failure_stops_before_motion_and_does_not_claim_unknown_dispatch(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    fake_search(monkeypatch, calls, fail=True)
    result = api.fit_capture_and_hull(**options, query='workspace recovery')
    assert result['status'] == 'search_error'
    assert not result['motion_commanded'] and not result['motion_outcome_unknown']
    assert len(calls) == 1 and calls[0][0] == 'search'
    assert 'fit_or_refresh' not in result['stages']


@pytest.mark.parametrize('query,limit', [(' ', 4), ('support', 0), ('support', True)])
def test_invalid_search_has_no_side_effects(tmp_path, monkeypatch, query, limit):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        api.fit_capture_and_hull(**options, query=query, limit=limit)
    assert calls == [] and not options['output'].exists()


def test_resume_search_retains_previous_search_and_never_replays(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    fake_search(monkeypatch, calls)
    prepared = api.fit_capture_and_hull(**options, query='before motion')
    result = api.fit_capture_and_hull(output=options['output'], resume=True,
        selections={}, query='review current hull', limit=3)
    assert calls[0][0] == 'search' and calls[1] == 'first'
    assert calls[2] == ('search', 'review current hull', 3, '/hub')
    assert calls[3][0] == 'hull' and len(calls) == 4
    assert result['stages']['fit_or_refresh'] == prepared['stages']['fit_or_refresh']
    assert [row['query'] for row in result['search_history']] == ['before motion', 'review current hull']


def test_resume_search_failure_retains_motion_verdict_and_allows_readonly_retry(tmp_path, monkeypatch):
    options, calls, _ = fixture(tmp_path, monkeypatch)
    prepared = api.fit_capture_and_hull(**options)
    fake_search(monkeypatch, calls, fail=True)
    result = api.fit_capture_and_hull(output=options['output'], resume=True,
        selections={}, query='review current hull')
    assert result['status'] == 'needs_outline_review'
    assert result['stages']['fit_or_refresh'] == prepared['stages']['fit_or_refresh']
    assert result['movement_status'] == 'goal_unconfirmed'
    assert len(calls) == 2
    fake_search(monkeypatch, calls)
    resumed = api.fit_capture_and_hull(output=options['output'], resume=True,
        selections={}, query='retry discovery')
    assert resumed['status'] == 'needs_hull_result_review'
    assert len(calls) == 4 and calls[-1][0] == 'hull'
