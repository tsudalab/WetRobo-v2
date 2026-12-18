"""Offline ordering/crash tests; fixtures are synthetic, never robot evidence."""
import copy
import json

import pytest
from cycle import run_cycle


class Backend:
    owner = 'offline-test'

    def __init__(self, samples=('A', 'B')):
        self.samples = list(samples)
        self.positions = dict(stage=[0., 0., 0.], **{s: [1., 0., 0.] for s in samples})
        self.actions, self.localizations, self.durable = [], [], {}
        self.fail_phase = self.crash_phase = self.shift_fixture_phase = None

    def initial_pose(self):
        return {'flange_m': [0.1, 0.2, 0.3], 'source': 'synthetic'}

    def renew(self):
        pass

    def observe(self, completed):
        return dict(samples=[s for s in self.samples if s not in completed],
                    positions_m=copy.deepcopy(self.positions), substantial_change=False,
                    evidence='synthetic')

    def localize(self, **kwargs):
        self.localizations.append(kwargs)
        return {'source': 'synthetic-localization', 'version': len(self.localizations)}

    def execute_phase(self, phase, sample, action_id, **kwargs):
        self.actions.append((phase, sample))
        if phase == self.crash_phase:
            raise RuntimeError('lost receipt after dispatch')
        if phase == self.shift_fixture_phase:
            self.positions['stage'][0] += .04
        if phase == 'place_stage':
            self.positions[sample] = [0., 0., 0.]
        if phase == 'unload':
            self.positions[sample] = [2., 0., 0.]
        result = dict(verified=phase != self.fail_phase, evidence='synthetic', **kwargs)
        self.durable[action_id] = result
        return result

    def reconcile(self, action_id):
        return self.durable.get(action_id)

    def verify_stage(self, **kwargs):
        return dict(verified=True, evidence='synthetic centred supported sample')


class Imaging:
    def __init__(self):
        self.requests, self.waits = [], []
        self.complete = True
        self.replaced = False

    def request(self, sample, by):
        result = dict(id=str(len(self.requests)+1), sample=sample, by=by)
        self.requests.append(result)
        return result

    def wait_done(self, timeout_s, request_id):
        self.waits.append(request_id)
        if self.replaced:
            return dict(done=False, reason='a newer request replaced this one')
        return dict(done=self.complete, reason=None if self.complete else 'timeout', request=request_id)


def test_all_samples_run_full_sequence_and_return_initial_once(tmp_path):
    backend, imaging = Backend(), Imaging()
    result = run_cycle(tmp_path/'state.json', backend, imaging)
    assert result['status'] == 'complete'
    assert result['completed'] == ['A', 'B']
    phases = ['pick', 'return_initial', 'place_stage', 'regrasp_stage', 'unload']
    assert backend.actions == [(p, s) for s in ['A', 'B'] for p in phases]
    assert [r['sample'] for r in imaging.requests] == ['A', 'B']
    assert imaging.waits == ['1', '2']
    assert len(backend.localizations) == 2  # new sample only, not each replay phase
    returns = [v for v in result['receipts'] if v['phase'] == 'return_initial']
    assert all(v['result']['initial_pose'] == backend.initial_pose() for v in returns)


def test_wait_resume_neither_replaces_request_nor_replays_placement(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    imaging.complete = False
    path = tmp_path/'state.json'
    waiting = run_cycle(path, backend, imaging, return_on_timeout=True)
    assert waiting['status'] == 'waiting_for_imaging'
    assert backend.actions[-1] == ('place_stage', 'A')
    assert len(imaging.requests) == 1
    imaging.complete = True
    done = run_cycle(path, backend, imaging)
    assert done['status'] == 'complete'
    assert backend.actions.count(('place_stage', 'A')) == 1
    assert len(imaging.requests) == 1
    assert imaging.waits == ['1', '1']


def test_unknown_dispatch_never_runs_again(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    backend.crash_phase = 'return_initial'
    path = tmp_path/'state.json'
    with pytest.raises(RuntimeError, match='lost receipt'):
        run_cycle(path, backend, imaging)
    recovered = run_cycle(path, backend, imaging)
    assert recovered['status'] == 'needs_reconciliation'
    assert backend.actions == [('pick', 'A'), ('return_initial', 'A')]
    assert imaging.requests == []


def test_existing_durable_completion_resumes_without_redispatch(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    backend.crash_phase = 'return_initial'
    path = tmp_path/'state.json'
    with pytest.raises(RuntimeError):
        run_cycle(path, backend, imaging)
    pending = json.loads(path.read_text())['pending']
    backend.durable[pending['id']] = dict(verified=True, evidence='synthetic durable receipt')
    backend.crash_phase = None
    assert run_cycle(path, backend, imaging)['status'] == 'complete'
    assert backend.actions.count(('return_initial', 'A')) == 1


def test_unverified_placement_never_requests_imaging(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    backend.fail_phase = 'place_stage'
    result = run_cycle(tmp_path/'state.json', backend, imaging)
    assert result['status'] == 'needs_recovery'
    assert imaging.requests == []
    assert ('regrasp_stage', 'A') not in backend.actions


def test_fixture_moved_by_action_is_not_silently_rebased(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    backend.shift_fixture_phase = 'return_initial'
    result = run_cycle(tmp_path/'state.json', backend, imaging)
    assert result['status'] == 'complete'
    assert [r['phase'] for r in backend.localizations] == ['pick', 'place_stage']


def test_sample_moves_during_imaging_relocalizes_before_regrasp(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    imaging.complete = False
    path = tmp_path/'state.json'
    run_cycle(path, backend, imaging, return_on_timeout=True)
    backend.positions['A'][0] += .031
    imaging.complete = True
    run_cycle(path, backend, imaging)
    assert [r['phase'] for r in backend.localizations] == ['pick', 'regrasp_stage']


def test_replacement_pc_request_never_retrieves_sample(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    imaging.replaced = True
    result = run_cycle(tmp_path/'state.json', backend, imaging)
    assert result['status'] == 'imaging_interrupted'
    assert backend.actions[-1] == ('place_stage', 'A')


def test_fresh_offcentre_sample_does_not_request_imaging(tmp_path):
    backend, imaging = Backend(('A',)), Imaging()
    backend.verify_stage = lambda **kwargs: dict(verified=False, evidence='synthetic sample outside light')
    result = run_cycle(tmp_path/'state.json', backend, imaging)
    assert result['status'] == 'needs_recovery'
    assert result['failed_phase'] == 'request_imaging'
    assert imaging.requests == []


def test_real_imaging_module_timeout_resume_on_isolated_files(tmp_path, monkeypatch):
    from hub import imaging
    monkeypatch.setattr(imaging, 'STATE', tmp_path/'imaging.json')
    monkeypatch.setattr(imaging, 'LOG', tmp_path/'imaging.jsonl')
    backend = Backend(('A',))
    path = tmp_path/'cycle.json'
    waiting = run_cycle(path, backend, imaging, wait_poll_s=0, return_on_timeout=True)
    request = waiting['imaging_request']['id']
    imaging.done('other-sample', by='offline-PC')
    still_waiting = run_cycle(path, backend, imaging, wait_poll_s=0, return_on_timeout=True)
    assert still_waiting['status'] == 'waiting_for_imaging'
    assert imaging.status()['id'] == request
    assert ('regrasp_stage', 'A') not in backend.actions
    imaging.done('A', by='offline-PC')
    finished = run_cycle(path, backend, imaging, wait_poll_s=0)
    assert finished['status'] == 'complete'
    assert backend.actions.count(('place_stage', 'A')) == 1
    records = [json.loads(line) for line in imaging.LOG.read_text().splitlines()]
    assert sum(row['event'] == 'request' for row in records) == 1
