"""Persist the complete sample/imaging sequence around existing site adapters.

Reuse audit 2026-10-28: find_api found hub.imaging, flask-cycles/workflow.py,
supported-cap-loop and microscope commissioning diagnostics. The former transfer
coordinator assumes two legs on one support plane; the cap loop turns a supported
cap. Neither implements inventory -> microscope -> PC wait -> fixed unloading.
Reuse workflow.atomic_json/distance and hub.imaging request/wait unchanged here.
This layer contains no IK, camera transform, motor command or site pose.

Backend contract (all calls deterministic, no LLM): observe(completed) returns
{samples: [ids], positions_m: {id: xyz}, substantial_change: bool, evidence: ...};
initial_pose() measures the current Cartesian pose; localize(scene, sample,
phase, initial_pose) returns current site recipes; execute_phase(phase, sample,
localization, initial_pose, action_id) calls existing guarded manipulation APIs
and returns {verified: bool, evidence: ..., ...native receipts...}. Successful
phase verification must establish real lift, centred supported placement, actual
regrasp or supported unloading, as appropriate. An encoder width is insufficient.
verify_stage(sample, localization, scene) confirms present support and illuminated
centering before requesting imaging, including after any scene relocalization.
renew() maintains the caller's own lease while waiting. reconcile(action_id) may
return an existing durable receipt; it must never redispatch an unknown action.

No site perception/verification binding is supplied by this module. In particular
the current Firstbench scene is not commissioned. Offline tests are control-flow
evidence only and do not qualify this coordinator for physical use or promotion.
"""
from __future__ import annotations

import copy
import fcntl
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'experiments/flask_cycles'))
from workflow import atomic_json, distance


PHASES = ('pick', 'return_initial', 'place_stage', 'request_imaging',
          'wait_imaging', 'regrasp_stage', 'unload')


def scene_changed(reference, current, target_move_m):
    """Report the user's displacement/rearrangement trigger, without new limits.

    Missing tracked landmarks request localization too; lack of a measurement
    cannot establish that the scene stayed unchanged. Intentional moves are
    rebased only after a verified phase and a new observation.
    """
    if reference is None or current.get('substantial_change'):
        return True
    old, new = reference['positions_m'], current['positions_m']
    return any(name not in new or distance(point, new[name]) > target_move_m
               for name, point in old.items())


def new_state(initial_pose):
    return dict(schema='microscope-cycle-v1', run_id=uuid.uuid4().hex,
                initial_pose=initial_pose, phase='inventory', sample=None,
                completed=[], localization=None, reference=None,
                imaging_request=None, pending=None, receipts=[], status='running')


def run_cycle(path, backend, imaging, *, target_move_m=0.03,
              wait_poll_s=30., return_on_timeout=False):
    """Run all samples; resume waits, never automatically repeat uncertain motion.

    `imaging` is the existing hub.imaging module (inject isolated files in tests).
    The 3cm default is this task's explicit relocalization requirement. Native
    motion guards and verification remain in the imported backend. A timeout can
    return a resumable waiting receipt; the default stays in Python, renewing
    the lease on every poll. A lock protects against two runner processes.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(path.read_text()) if path.exists() else new_state(backend.initial_pose())
        atomic_json(path, state)
        return _run(path, state, backend, imaging, target_move_m,
                    wait_poll_s, return_on_timeout)


def _finish_action(path, state, result):
    pending = state['pending']
    state['receipts'].append(dict(**pending, result=result))
    state['pending'] = None
    if result.get('verified') is not True:
        state.update(status='needs_recovery', failed_phase=pending['phase'])
    elif pending['phase'] == 'request_imaging':
        state['imaging_request'] = result['request']
        state['phase'] = 'wait_imaging'
    elif pending['phase'] == 'unload':
        state['completed'].append(state['sample'])
        state.update(sample=None, phase='inventory', imaging_request=None)
    else:
        state['phase'] = PHASES[PHASES.index(pending['phase']) + 1]
    atomic_json(path, state)


def _reserve(path, state):
    state['pending'] = dict(id=f"{state['run_id']}:{len(state['receipts'])}",
                           phase=state['phase'], sample=state['sample'])
    atomic_json(path, state)


def _run(path, state, backend, imaging, target_move_m, wait_poll_s, return_on_timeout):
    if state['status'] in ('complete', 'needs_recovery'):
        return state
    if state['pending'] is not None:
        receipt = backend.reconcile(state['pending']['id'])
        if receipt is None:
            state['status'] = 'needs_reconciliation'
            atomic_json(path, state)
            return state
        _finish_action(path, state, receipt)
        if state['status'] == 'needs_recovery':
            return state
        # Recovered actions may have moved objects; relocalize from fresh evidence.
        state['reference'] = None
    state['status'] = 'running'
    try:
        while True:
            backend.renew()
            if state['phase'] == 'wait_imaging':
                rid = state['imaging_request']['id']
                waited = imaging.wait_done(timeout_s=wait_poll_s, request_id=rid)
                state['last_wait'] = waited
                atomic_json(path, state)
                if waited.get('done') is True:
                    state['phase'] = 'regrasp_stage'
                    atomic_json(path, state)
                    continue
                if waited.get('reason') != 'timeout':
                    state['status'] = 'imaging_interrupted'
                    atomic_json(path, state)
                    return state
                if return_on_timeout:
                    state['status'] = 'waiting_for_imaging'
                    atomic_json(path, state)
                    return state
                continue

            scene = backend.observe(completed=list(state['completed']))
            state['last_scene'] = scene
            if state['phase'] == 'inventory':
                remaining = [s for s in scene['samples'] if s not in state['completed']]
                if not remaining:
                    state['status'] = 'complete'
                    atomic_json(path, state)
                    return state
                state.update(sample=remaining[0], phase='pick', localization=None)
            if state['localization'] is None or scene_changed(state['reference'], scene, target_move_m):
                state['localization'] = backend.localize(scene=scene,
                    sample=state['sample'], phase=state['phase'],
                    initial_pose=copy.deepcopy(state['initial_pose']))
                state['reference'] = scene
                atomic_json(path, state)

            _reserve(path, state)
            if state['phase'] == 'request_imaging':
                placement = backend.verify_stage(sample=state['sample'],
                    localization=copy.deepcopy(state['localization']), scene=scene)
                if placement.get('verified') is not True:
                    _finish_action(path, state, placement)
                    return state
                requested = imaging.request(state['sample'], by=backend.owner)
                result = dict(verified=True, request=requested, placement=placement,
                              interpretation='Request issued, not imaging completed')
            else:
                result = backend.execute_phase(phase=state['phase'], sample=state['sample'],
                    localization=copy.deepcopy(state['localization']),
                    initial_pose=copy.deepcopy(state['initial_pose']),
                    action_id=state['pending']['id'])
            executed_phase = state['phase']
            old_reference = state['reference']
            moved_sample = state['sample']
            _finish_action(path, state, result)
            if state['status'] == 'needs_recovery':
                return state
            # Capture the expected scene after a verified intentional movement.
            # A crash here forces fresh localization instead of replaying the move.
            state['reference'] = None
            atomic_json(path, state)
            after_scene = backend.observe(completed=list(state['completed']))
            expected = copy.deepcopy(old_reference)
            if executed_phase != 'request_imaging':
                # Only this sample was deliberately moved. Never rebase a shifted
                # microscope, another sample, or the unload support implicitly.
                if moved_sample in after_scene['positions_m']:
                    expected['positions_m'][moved_sample] = after_scene['positions_m'][moved_sample]
                else:
                    expected['positions_m'].pop(moved_sample, None)
            state['reference'] = (None if scene_changed(expected, after_scene, target_move_m)
                                  else expected)
            atomic_json(path, state)
    except BaseException as exc:
        state['status'] = 'interrupted'
        state['error'] = f'{type(exc).__name__}: {exc}'
        atomic_json(path, state)
        raise
