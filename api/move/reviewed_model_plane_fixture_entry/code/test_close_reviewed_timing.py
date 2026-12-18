"""Exercise the existing close CLI without hardware, including interrupted closure."""
from pathlib import Path
from types import ModuleType, SimpleNamespace
import json
import runpy
import sys

import numpy as np
import pytest


@pytest.mark.parametrize('timing,fail,trial', [(None, False, False), ((.4, .4), False, False), ((.4, .4), True, False), (None, False, True)])
def test_timing_and_fault_keep_public_guard_and_final_observation(tmp_path, monkeypatch, timing, fail, trial):
    observation = tmp_path/'observation'
    observation.mkdir()
    (observation/'raw.png').write_bytes(b'current-image')
    (observation/'report.json').write_text(json.dumps(
        dict(after=dict(arm='test', q_rad=[0.]*6), camera='test-camera', frame_s=1.)))
    interpretation = tmp_path/'interpretation.json'
    interpretation.write_text('{}')
    calls = []

    class Guard:
        def __enter__(self):
            calls.append('guard-enter')
            return self
        def __exit__(self, *args):
            calls.append('guard-exit')
        def report(self):
            return {'fault': 'test fault' if fail else None}

    class Arm:
        name = 'test'
        profile = {'gripper': {'empty_closed_ratio': .0014}}
        def __init__(self, name):
            assert name == self.name
        def q(self): return np.full(6,.006 if trial else 0.)
        def gripper(self): return .65 if trial else .99
        def state(self): return {'arm': self.name, 'gripper_ratio': .4}
        def tabletop_contact(self, phase):
            assert phase == 'close'
            return Guard()
        def grip(self, ratio, **kwargs):
            calls.append(('grip', ratio, kwargs))
            if fail: raise RuntimeError('test native interruption')
            return {'measured': .4, 'gripper_settled': True}
        def hold(self): calls.append('hold')

    hub = ModuleType('hub')
    hub.identity = SimpleNamespace(load_token=lambda arm: 'own-token')
    hub.leases = SimpleNamespace(renew=lambda arm, token: calls.append('renew'))
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.motion', SimpleNamespace(Arm=Arm))
    monkeypatch.setitem(sys.modules, 'contact_review', SimpleNamespace(
        evaluate_contact_review=lambda review, **kwargs: {'closure_candidate': not trial}))
    monkeypatch.setitem(sys.modules, 'settling', SimpleNamespace(
        wait_capture=lambda *args, **kwargs: ('frame', 'gate')))
    def save_observation(*args):
        calls.append('capture')
        return {'actual_after': True}
    monkeypatch.setitem(sys.modules, 'empirical_motion', SimpleNamespace(save_observation=save_observation))
    output = tmp_path/'run'
    argv = ['close_reviewed.py', '--hub-root', str(tmp_path), '--observation', str(observation),
            '--interpretation', str(interpretation), '--output', str(output)]
    if timing:
        argv += ['--duration-s', str(timing[0]), '--settle-s', str(timing[1])]
    if trial:
        argv += ['--stationary-trial-reason', 'Explicit occluded stationary trial; no lift']
    monkeypatch.setattr(sys, 'argv', argv)
    monkeypatch.setattr(sys, 'path', list(sys.path))
    runpy.run_path(str(Path(__file__).with_name('close_reviewed.py')), run_name='__main__')
    duration, settle = timing or (1., 1.2)
    assert calls == ['renew', 'guard-enter', ('grip', 0, {'duration_s': duration, 'settle_s': settle}),
                     'guard-exit', 'hold', 'capture']
    report = json.loads((output/'report.json').read_text())
    assert report['observation']['actual_after']
    assert report['grasp_confirmed'] is False
    assert report['decision']['closure_candidate'] is not trial
    assert report['elapsed_s'] >= 0
    assert report['observation_joint_change_rad'] == (.006 if trial else 0.)
    assert report['stationary_trial_reason'] is not None if trial else report['stationary_trial_reason'] is None
    assert ('error' in report) is fail
