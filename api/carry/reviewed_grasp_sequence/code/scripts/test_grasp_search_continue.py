"""Verify grasp/search handoffs and interruption receipts without an arm."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from grasp_from_above import TopGrasp
import grasp_from_above as api


@pytest.fixture
def composition(tmp_path, monkeypatch):
    order = []
    hub = types.ModuleType('hub')
    api = types.ModuleType('hub.apis')
    def search(**options):
        order.append(('search', options))
        return {'results': [{'run': 'suggestion-must-not-execute'}]}
    api.search = search
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.apis', api)
    session = TopGrasp(hub_root=tmp_path, arm='offline', camera='front',
                       run=tmp_path/'first', body_fits_opening=True)
    monkeypatch.setattr(session, '_attach_review_detail', lambda receipt: None)
    return session, api, order


def test_partial_action_and_search_retain_verdict_numbers_and_images(composition):
    session, api, order = composition
    def action(current):
        assert current is session
        order.append('grasp')
        return {'status': 'face_correction_interrupted', 'actual_deg': 12.3,
                'snapshot': {'url': 'actual-after.png'}, 'grasp_confirmed': False}
    result = session.act_and_find(action, query='current body face', limit=4)
    assert order == ['grasp', ('search', {'query': 'current body face', 'limit': 4})]
    assert result['status'] == 'face_correction_interrupted'
    assert result['grasp_confirmed'] is False
    saved = json.loads(Path(result['api_sequence']).read_text())
    assert saved['stages'][0]['result']['actual_deg'] == 12.3
    assert saved['stages'][0]['result']['snapshot']['url'] == 'actual-after.png'
    assert saved['stages'][1]['result']['status'] == 'returned'


def test_reviewed_transfer_reuses_lower_api_and_retains_partial_verdict(composition, monkeypatch):
    session, _, _ = composition
    lower = types.ModuleType('reviewed_vertical_move')
    calls = []
    def run(**options):
        calls.append(options)
        return {'status': 'motion_error', 'motion_commanded': True,
                'stages': {'motion': {'result': {'residual_mm': 8}}},
                'snapshot': {'url': 'actual-after.png'}, 'elapsed_s': 9.2}
    lower.reviewed_vertical_move = run
    monkeypatch.setitem(sys.modules, 'reviewed_vertical_move', lower)
    result = session.transfer_reviewed(scene_review='actual current face and support review',
        grip_before={'ratio': 0, 'settle_s': .4}, grip_after={'ratio': 1},
        measurement_points='current-points.json', duration_s=1.5, execute=True)
    assert len(calls) == 1
    assert calls[0]['arm'] == 'offline'
    assert calls[0]['output'] == session.directory/'transfer'
    assert calls[0]['measurement_points'] == 'current-points.json'
    assert calls[0]['grip_before'] == {'ratio': 0, 'settle_s': .4}
    assert result['status'] == 'motion_error'
    assert result['snapshot']['url'] == 'actual-after.png'
    assert result['grasp_part'] == 'body'
    saved = json.loads((session.directory/'receipt.json').read_text())
    assert saved['elapsed_s'] == 9.2


def test_continuation_uses_actual_first_result_without_overwriting_first_run(composition):
    session, api, order = composition
    def continue_with(first, search):
        assert first['status'] == 'needs_contact_review'
        assert search['result']['results'][0]['run'] == 'suggestion-must-not-execute'
        order.append('review-and-next-grasp')
        return {'status': 'closed_unverified', 'snapshot': {'url': 'next.png'}}
    result = session.act_and_find(lambda s: {'status': 'needs_contact_review'},
                                 query='contact', continue_with=continue_with)
    assert result['status'] == 'closed_unverified'
    assert order[-1] == 'review-and-next-grasp'
    assert json.loads((session.directory/'receipt.json').read_text())['status'] == 'needs_contact_review'
    assert [s['name'] for s in result['sequence']['stages']] == ['grasp', 'find_api', 'continuation']


def test_search_failure_remains_advisory(composition):
    session, api, _ = composition
    def unavailable(**options):
        raise OSError('offline')
    api.search = unavailable
    result = session.act_and_find(lambda s: {'status': 'needs_body_face_alignment'}, query='face')
    assert result['status'] == 'needs_body_face_alignment'
    assert result['api_search']['status'] == 'error'


@pytest.mark.parametrize('where', ['grasp', 'continuation'])
def test_exception_persists_intent_and_never_retries(composition, where):
    session, api, order = composition
    def fail(*args):
        order.append('failed-dispatch')
        if where == 'grasp':
            session._save({'status': 'interrupted', 'snapshot': {'url': 'last-observed.png'}})
        raise RuntimeError('dispatch outcome needs inspection')
    with pytest.raises(RuntimeError, match='dispatch outcome'):
        session.act_and_find(fail if where == 'grasp' else lambda s: {'status': 'review'},
                             query='current state', continue_with=fail)
    saved = json.loads(next(session.directory.glob('grasp-search-*.json')).read_text())
    assert saved['status'] == 'interrupted'
    assert saved['stages'][-1]['name'] == where
    assert saved['stages'][-1]['status'] == 'error'
    assert order.count('failed-dispatch') == 1
    if where == 'grasp':
        assert saved['stages'][0]['last_saved_grasp_receipt']['snapshot']['url'] == 'last-observed.png'


def test_review_can_finish_without_another_action(composition):
    session, _, _ = composition
    result = session.act_and_find(lambda s: {'status': 'needs_contact_review'},
                                 query='contact', continue_with=lambda first, search: None)
    assert result['status'] == 'needs_contact_review'
    assert result['sequence']['stages'][-1]['result'] is None


@pytest.mark.parametrize('interrupt', [False, True])
def test_two_actions_and_searches_keep_all_evidence_without_replay(composition, monkeypatch, interrupt):
    first, _, order = composition
    second = TopGrasp(hub_root=first.hub_root, arm='offline', camera='front',
                      run=first.directory.parent/'second', body_fits_opening=True)
    monkeypatch.setattr(second, '_attach_review_detail', lambda receipt: None)

    def action_one(session):
        order.append('first-action')
        return dict(status='needs_image_review', actual_m=.021,
                    snapshot={'url': 'first-current.png'})

    def action_two(session):
        order.append('second-action')
        result = dict(status='native_partial', actual_m=.014,
                      snapshot={'url': 'second-current.png'})
        if interrupt:
            session._save(result)
            raise KeyboardInterrupt('actual dispatch interrupted')
        return result

    def continuation(actual, discovered):
        assert actual['actual_m'] == .021
        assert discovered['result']['results']
        return second.act_and_continue(action_two, query='second current state', limit=3)

    if interrupt:
        with pytest.raises(KeyboardInterrupt):
            first.act_and_continue(action_one, query='first current state',
                                   limit=4, continue_with=continuation)
    else:
        result = first.act_and_continue(action_one, query='first current state',
                                        limit=4, continue_with=continuation)
        saved = json.loads(Path(result['api_sequence']).read_text())
        nested = saved['stages'][2]['result']['sequence']
        assert nested['stages'][0]['result']['snapshot']['url'] == 'second-current.png'
        assert nested['stages'][0]['result']['actual_m'] == .014
        assert nested['stages'][1]['name'] == 'find_api'
        assert result['status'] == 'native_partial'

    expected = ['first-action', ('search', {'query': 'first current state', 'limit': 4}),
                'second-action']
    if not interrupt:
        expected.append(('search', {'query': 'second current state', 'limit': 3}))
    assert order == expected
    for session in (first, second):
        saved = json.loads(next(session.directory.glob('grasp-search-*.json')).read_text())
        assert saved['status'] == ('interrupted' if interrupt else 'returned')
    assert json.loads((first.directory/'receipt.json').read_text())['actual_m'] == .021
    if interrupt:
        assert saved['stages'][0]['last_saved_grasp_receipt']['actual_m'] == .014


@pytest.mark.parametrize('uncertain', [False, True])
def test_prior_event_then_current_action_reuses_backend_once(composition, monkeypatch, uncertain):
    session, _, order = composition
    event = dict(kind='stalled', note='Observed failed turn', task='body grasp',
                 observed_at_s=123.4)
    def request(kind, note, **options):
        order.append(('event', kind, note, options))
        if uncertain:
            raise OSError('reply lost after possible write')
        return dict(unix_s=options['at'], clip='native clip receipt')
    monkeypatch.setitem(sys.modules, 'move_reviewed', types.SimpleNamespace(
        _event_api=lambda root: (request, ['stalled'], 'runtime-member')))
    def action(current):
        order.append('current-action')
        return dict(status='needs_image_review', snapshot={'url': 'current.png'})
    result = session.act_and_continue(action, event_before=event)
    assert len(order) == 2
    assert order[0][3] == dict(by='runtime-member', arm='offline', source='mark',
                               task='body grasp', at=123.4)
    assert order[1] == 'current-action'
    saved = json.loads(Path(result['api_sequence']).read_text())
    assert [s['name'] for s in saved['stages']] == ['mark_event', 'grasp']
    recorded = saved['stages'][0]['result']
    assert recorded['status'] == ('outcome_unknown' if uncertain else 'recorded')
    assert saved['stages'][1]['result']['snapshot']['url'] == 'current.png'


def test_cli_continuation_calls_existing_parser_with_literal_args(tmp_path, monkeypatch):
    path = tmp_path/'next.json'
    arguments = ['--arm','other-arm','--run','new run', 'review-current-pose',
                 '--scene-review','literal $(never a shell)']
    path.write_text(json.dumps(arguments))
    calls = []
    monkeypatch.setattr(api, 'main', lambda argv: calls.append(argv) or {'status':'review'})
    result = api.continue_cli_action({'status':'partial'}, {'receipt':'search.json'}, path)
    assert calls == [arguments]
    assert result['status'] == 'review'
    path.write_text('null')
    assert api.continue_cli_action({'status':'partial'}, {}, path) is None
    assert calls == [arguments]


@pytest.mark.parametrize('event_outcome', ['recorded', 'outcome_unknown', 'no_event'])
def test_action_event_search_continuation_preserves_actual_evidence(composition, monkeypatch, event_outcome):
    session, _, order = composition
    def request(kind, note, **options):
        order.append(('event', kind, note, options))
        if event_outcome == 'outcome_unknown':
            raise OSError('reply lost')
        return {'unix_s': options['at']}
    monkeypatch.setitem(sys.modules, 'move_reviewed', types.SimpleNamespace(
        _event_api=lambda root: (request, ['stalled'], 'runtime-member')))
    def action(current):
        order.append('action')
        return {'status': 'contact', 'residual_mm': 29.4,
                'snapshot': {'url': 'actual-after.png'}}
    def review(actual):
        order.append('review')
        assert actual['status'] == 'contact'
        assert actual['residual_mm'] == 29.4
        assert actual['snapshot']['url'] == 'actual-after.png'
        assert Path(actual['api_sequence']).exists()
        if event_outcome == 'no_event':
            return None
        return dict(kind='stalled', note='Native load; contact identity unknown',
                    task='current task', observed_at_s=123.4)
    def continuation(actual, search):
        order.append('continuation')
        assert actual['event_after']['status'] == event_outcome
        return None
    result = session.act_and_continue(action, event_after=review,
        query='current state', continue_with=continuation)
    assert result['status'] == 'contact'
    assert result['event_after']['status'] == event_outcome
    assert order[:2] == ['action', 'review']
    assert order[-2:] == [('search', {'query': 'current state', 'limit': 7}), 'continuation']
    writes = [x for x in order if isinstance(x, tuple) and x[0] == 'event']
    assert len(writes) == (0 if event_outcome == 'no_event' else 1)
    saved = json.loads(Path(result['api_sequence']).read_text())
    first = saved['stages'][0]['result']
    assert first == {'status': 'contact', 'residual_mm': 29.4,
                     'snapshot': {'url': 'actual-after.png'}}
    assert saved['stages'][1]['name'] == 'event_review_after'


def test_interrupted_post_action_review_retains_action_without_replay(composition):
    session, _, order = composition
    def review(actual):
        raise KeyboardInterrupt('review interrupted')
    def action(current):
        order.append('action')
        return {'status': 'contact', 'snapshot': {'url': 'actual.png'}}
    with pytest.raises(KeyboardInterrupt):
        session.act_and_continue(action, event_after=review)
    assert order == ['action']
    saved = json.loads(next(session.directory.glob('grasp-search-*.json')).read_text())
    assert saved['status'] == 'interrupted'
    assert saved['stages'][0]['result']['snapshot']['url'] == 'actual.png'
    assert saved['stages'][1]['status'] == 'error'


def test_cli_event_review_reports_actual_evidence(tmp_path, capsys):
    review_path = tmp_path/'event.json'
    review_path.write_text('null')
    assert api.review_cli_event({'status': 'contact', 'api_sequence': 'sequence.json',
        'snapshot': {'url': 'actual.png'}}, review_path) is None
    request = json.loads(capsys.readouterr().out)
    assert request['snapshot']['url'] == 'actual.png'
    assert request['api_sequence'] == 'sequence.json'
    event = {'kind': 'stalled', 'note': 'Measured load', 'observed_at_s': 456.7}
    review_path.write_text(json.dumps(event))
    assert api.review_cli_event({'status': 'contact'}, review_path) == event


def test_transfer_refresh_keeps_motion_and_fresh_evidence_separate(composition, monkeypatch):
    session, _, _ = composition
    calls = []
    observed = dict(status='needs_image_review', report={
        'hardware_motion': False, 'snapshot': {'url': 'fresh.png'}})
    def capture(receipt, **options):
        calls.append((receipt, options))
        return dict(status='motion_error', motion_commanded=True,
            stages={'capture_refresh': observed, 'move': {'residual_mm': 8}},
            snapshot={'url': 'historical.png'}, capture_history=[observed])
    monkeypatch.setitem(sys.modules, 'reviewed_vertical_move',
                        types.SimpleNamespace(capture_for_reviewed_move=capture))
    result = session.refresh_transfer()
    assert len(calls) == 1
    assert calls[0][0] == session.directory/'transfer/report.json'
    assert calls[0][1]['output'].parent == session.directory
    assert calls[0][1]['arm'] == 'offline'
    assert result['status'] == 'motion_error'
    assert result['snapshot']['url'] == 'historical.png'
    assert result['stages']['move']['residual_mm'] == 8
    assert result['current_observation']['report']['snapshot']['url'] == 'fresh.png'
    assert result['current_observation']['report']['hardware_motion'] is False
    assert json.loads((session.directory/'receipt.json').read_text()) == result


def test_empty_grasp_event_describes_native_verdict_without_new_threshold():
    moved = dict(status='needs_regrasp', stages={
        'grip_before': {'started_s': 123., 'result': {'grasp': 'closed on nothing', 'measured': .0171}},
        'capture': {'report': {'snapshot': {'source': 'fresh-views.json'}}}})
    event = api.empty_grasp_event({'stages': {'move_capture': {'report': moved}}})
    assert event['kind'] == 'missed_grasp'
    assert event['observed_at_s'] == 123.
    assert event['views'] == 'fresh-views.json'
    moved['stages']['grip_before']['result']['grasp'] = 'holding something'
    assert api.empty_grasp_event({'stages': {'move_capture': {'report': moved}}}) is None


@pytest.mark.parametrize('failed', [False, True])
@pytest.mark.parametrize('motion_gain_baseline', [False, True])
def test_support_search_imports_runner_and_preserves_native_evidence(composition, monkeypatch, failed, motion_gain_baseline):
    session, _, _ = composition
    calls = []
    lower = dict(operation={'status': 'load_event_unclassified', 'measured_descent_m': .027},
                 dispatch_attempted=True, multiview={'snapshot': {'url': 'support.png'}})
    def run(arguments):
        calls.append(arguments)
        if failed:
            lower['error'] = 'capture failed after movement'
            folder = session.directory/'contact'
            folder.mkdir(parents=True)
            (folder/'report.json').write_text(json.dumps(lower))
            raise SystemExit(1)
        return lower
    monkeypatch.setitem(sys.modules, 'experiments.contact_seek.run', types.SimpleNamespace(main=run))
    result = session.seek_support(max_descent_m=.06, duration_s=2.,
        scene_review='Current body over intended support', table_point=[.7,.6], execute=True,
        motion_gain_baseline=motion_gain_baseline)
    assert len(calls) == 1
    assert '--execute' in calls[0]
    assert ('--motion-gain-baseline' in calls[0]) is motion_gain_baseline
    assert calls[0][calls[0].index('--arm')+1] == 'offline'
    assert result['operation']['measured_descent_m'] == .027
    assert result['snapshot']['url'] == 'support.png'
    assert result['support_confirmed'] is False
    assert result['status'] == ('contact_search_error' if failed else 'load_event_unclassified')


@pytest.mark.parametrize('interrupt', [False, True])
def test_cli_search_action_search_action_records_order_and_fresh_results(composition, monkeypatch, interrupt):
    first, _, order = composition
    monkeypatch.setattr(TopGrasp, '_attach_review_detail', lambda *args: None)
    calls = []
    def observe(session, **options):
        name = session.directory.name
        calls.append(name)
        order.append(name)
        # Each lower action supplies its own runtime reading, not the first receipt.
        result = dict(status='native_partial', measured_m=len(calls) / 100,
                      snapshot={'url': name + '.png'}, grasp_confirmed=False)
        if interrupt and name == 'second':
            session._save(result)
            raise KeyboardInterrupt('second action interrupted')
        return result
    monkeypatch.setattr(TopGrasp, 'review_current_pose', observe)
    def arguments(name, query):
        return ['--hub-root', str(first.hub_root), '--arm', 'offline', '--camera', 'front',
                '--run', str(first.directory.parent/name), '--find-api-query', query,
                '--find-api-limit', '3']
    next_path = first.directory.parent/'next.json'
    next_path.write_text(json.dumps(arguments('second', 'second current state') +
                                   ['review-current-pose', '--scene-review', 'fresh second review']))
    argv = arguments('first', 'first current state') + ['--continue-args', str(next_path),
             'review-current-pose', '--scene-review', 'fresh first review']
    if interrupt:
        with pytest.raises(KeyboardInterrupt):
            api.main(argv)
    else:
        result = api.main(argv)
        assert result['measured_m'] == .02
        assert result['grasp_confirmed'] is False
        assert result['status'] == 'native_partial'
    assert order == [('search', {'query': 'first current state', 'limit': 3}), 'first',
                     ('search', {'query': 'second current state', 'limit': 3}), 'second']
    saved = json.loads(next(first.directory.glob('grasp-search-*.json')).read_text())
    assert [stage['name'] for stage in saved['stages']] == ['find_api_before', 'grasp', 'continuation']
    assert saved['stages'][1]['result']['measured_m'] == .01
    if interrupt:
        assert saved['status'] == 'interrupted'
        nested = json.loads(next((first.directory.parent/'second').glob('grasp-search-*.json')).read_text())
        assert nested['stages'][1]['last_saved_grasp_receipt']['measured_m'] == .02
    else:
        nested = saved['stages'][2]['result']['sequence']
        assert [stage['name'] for stage in nested['stages']] == ['find_api_before', 'grasp']
        assert nested['stages'][1]['result']['snapshot']['url'] == 'second.png'
    assert calls == ['first', 'second']


def test_pre_action_search_failure_is_recorded_without_suppressing_action(composition):
    session, catalog, order = composition
    def unavailable(**options):
        raise OSError('catalog unavailable')
    catalog.search = unavailable
    result = session.act_and_continue(lambda s: {'status': 'observed'}, query_before='current state')
    assert result['status'] == 'observed'
    saved = json.loads(Path(result['api_sequence']).read_text())
    assert saved['stages'][0]['result']['status'] == 'error'
    assert saved['stages'][1]['name'] == 'grasp'


def test_support_release_binds_current_evidence_and_imports_lower(composition, monkeypatch):
    session, _, order = composition
    picture = session.directory.parent/'current.png'
    picture.write_bytes(b'current evidence bytes')
    views = dict(frames=[dict(camera='front', image=str(picture), frame_unix_s=123.)],
                 snapshot=dict(source='fresh/report.json', url='fresh.png'))
    def capture(**options):
        order.append('capture')
        return views
    def release(arguments):
        order.append('release')
        bound = json.loads(Path(arguments[arguments.index('--review')+1]).read_text())
        assert bound['frame_s'] == 123.
        assert bound['support_evidence'] == 'Actual body supported'
        assert arguments[arguments.index('--views')+1] == 'fresh/report.json'
        assert '--execute' in arguments
        return dict(multiview=dict(snapshot={'url':'after-open.png'}), opening_result={'measured':.99})
    monkeypatch.setitem(sys.modules, 'hub.multiview', types.SimpleNamespace(snapshot_all=capture))
    monkeypatch.setitem(sys.modules, 'experiments.microscope_stack.release_reviewed_support',
                        types.SimpleNamespace(main=release))
    result = session.release_support(lambda current: {'support_evidence':'Actual body supported'}, execute=True)
    assert order == ['capture', 'release']
    assert result['status'] == 'released_unverified'
    assert result['placement_confirmed'] is False
    assert result['snapshot']['url'] == 'after-open.png'


def test_reviewed_motion_continuation_imports_existing_api_and_keeps_result(tmp_path, monkeypatch):
    options = dict(arm='other-arm', distance_m=.037, native_path=True,
                   preserve_rotation=True, scene_review='Actual post-close evidence',
                   output=str(tmp_path/'lift'), execute=True)
    path = tmp_path/'next.json'
    path.write_text(json.dumps({'reviewed_vertical_move': options}))
    calls = []
    lower = dict(status='needs_image_review', residual_mm=2.4,
                 snapshot={'url': 'actual-lift.png'})
    def move(**kwargs):
        calls.append(kwargs)
        return lower
    monkeypatch.setitem(sys.modules, 'reviewed_vertical_move',
                        types.SimpleNamespace(reviewed_vertical_move=move))
    assert api.continue_cli_action({'status': 'closed_unverified'}, {}, path) is lower
    assert calls == [options]


def test_direct_grasp_to_reviewed_motion_needs_no_catalog(composition, tmp_path, monkeypatch):
    session, _, order = composition
    options = dict(arm='offline', distance_m=.042, preserve_rotation=True)
    path = tmp_path/'motion.json'
    path.write_text(json.dumps({'reviewed_vertical_move': options}))
    def motion(**kwargs):
        order.append(('motion', kwargs))
        return dict(status='needs_image_review', snapshot={'url': 'new-lift.png'}, residual_m=.003)
    monkeypatch.setitem(sys.modules, 'reviewed_vertical_move',
                        types.SimpleNamespace(reviewed_vertical_move=motion))
    def action(current):
        order.append('grasp')
        return dict(status='closed_unverified', aperture=.6, snapshot={'url': 'closed.png'})
    result = session.act_and_continue(action, continue_with=lambda first, search:
        api.continue_cli_action(first, search, path))
    assert order == ['grasp', ('motion', options)]
    assert result['sequence']['kind'] == 'grasp_continue'
    saved = json.loads(Path(result['api_sequence']).read_text())
    assert [s['name'] for s in saved['stages']] == ['grasp', 'continuation']
    assert saved['stages'][0]['result']['aperture'] == .6
    assert saved['stages'][1]['result']['snapshot']['url'] == 'new-lift.png'
    assert saved['stages'][1]['result']['residual_m'] == .003
