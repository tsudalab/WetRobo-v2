"""Resume a reviewed visual exception through native primitives, 2026-10-13.

Commissioning bridge, not a zero-start autonomous robot policy. Consumes the
exact prepared action from live_review, rechecks current scene/lease/pose, and
durably reserves before dispatch. A reviewed carry can continue deterministically
to bounded placement; support/release still need their independent evidence.
Never retries an uncertain command or infers object success from aperture.
"""
import argparse
import copy
import fcntl
import hashlib
import json
import math
from pathlib import Path
import time

from workflow import atomic_json, checkpoint, claim, evidence_error, finite, vector
from live_observation import LiveObserver
from live_dispatch import prepare_action, execute_prepared


def _validate_runtime_binding(state, config):
    """The reviewed physical arm/camera must be the one the dispatcher commands."""
    profile = state.get('profile', {})
    for config_key, profile_key in (('arm', 'physical_arm'), ('camera', 'metric_camera')):
        expected = profile.get(profile_key)
        if not expected or config.get(config_key) != expected:
            raise ValueError('Dispatch '+config_key+' differs from the reviewed runtime '+profile_key)
    if config.get('owner') is not None and config['owner'] != profile.get('owner'):
        raise ValueError('Dispatch owner differs from the reviewed runtime owner')


def _validate_episode_binding(state, inputs, phase):
    """Keep resume inputs in the native episode whose images were reviewed."""
    source_phase = {'carry': 'lift', 'release': 'place', 'retreat': 'release'}[phase]
    candidates = [event for event in state.get('history', [])
                  if event.get('action', {}).get('phase') == source_phase
                  and event['action'].get('leg') == state.get('leg')
                  and not event.get('error')
                  and event.get('imported_from_completed_native_primitive') is True]
    if not candidates:
        raise ValueError('No imported native episode for the reviewed '+phase+' request')
    receipt = candidates[-1]['receipt']
    source = receipt.get('source', {})
    if receipt.get('status') != 'completed' or not source.get('path') or not source.get('sha256'):
        raise ValueError('Reviewed native episode lacks a durable source')
    path = Path(source['path']).resolve()
    if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
        raise ValueError('Reviewed native episode source changed')
    native = json.loads(path.read_text())
    if native != receipt.get('native_report'):
        raise ValueError('Imported native episode differs from its preserved report')
    bindings = {}

    def bind(key, expected):
        if not expected or not inputs.get(key) or Path(inputs[key]).resolve() != Path(expected).resolve():
            raise ValueError('Resume '+key+' differs from the reviewed native episode')
        supplied = Path(inputs[key]).resolve()
        bindings[key] = {'path': str(supplied),
                         'sha256_at_resume': hashlib.sha256(supplied.read_bytes()).hexdigest()}

    if phase == 'carry':
        bind('lift_report', path)
    elif phase == 'release':
        bind('return_report', path)
        bind('lift_report', native.get('lift_report'))
        if native.get('carry_report'):
            bind('carry_report', native['carry_report'])
    # Retreat has no primitive-report input. The imported successful release
    # remains bound above; observation identity/geometry are checked natively.
    return {'source_phase': source_phase, 'source': source, 'input_bindings': bindings,
            'scope': 'Exact reviewed source hash and same-episode input paths; '
                     'ancestor input hashes are current provenance, not a reconstructed historical signature.'}


def _validate_carry_intent(state, config, inputs):
    """Bind normalized native carry displacement to both signed task records.

    Numerical equality tolerance below is arithmetic tolerance, not permission
    to choose another destination. Return trips require an explicitly signed
    return task; no implicit direction reversal is performed here.
    """
    task, configured = state.get('task', {}), config.get('task', {})
    delta, configured_delta = task.get('relative_delta_robot_m'), configured.get('relative_delta_robot_m')
    up, direction = state['profile'].get('vertical_robot'), inputs.get('direction')
    distance = inputs.get('distance_m')
    if (not task.get('object_id') or task.get('object_id') != configured.get('object_id') or
            not all(vector(v) for v in (delta, configured_delta, up, direction)) or
            not finite(distance) or not .01 <= distance <= .06):
        raise ValueError('Carry needs matching task identity, finite vectors and bounded positive distance')
    norm = lambda values: math.sqrt(sum(v*v for v in values))
    if abs(norm(up)-1.) > 1e-6 or norm(direction) <= 1e-9 or norm(delta) <= 1e-9:
        raise ValueError('Carry needs runtime unit vertical and nonzero direction/displacement')
    requested = [distance*d/norm(direction) for d in direction]
    if (abs(sum(d*u for d, u in zip(requested, up))) > 1e-9 or
            abs(sum(d*u for d, u in zip(delta, up))) > 1e-9):
        raise ValueError('Carry must be horizontal in the runtime vertical frame')
    if (any(abs(a-b) > 1e-9 for a, b in zip(delta, configured_delta)) or
            any(abs(a-b) > 1e-9 for a, b in zip(delta, requested))):
        raise ValueError('Carry inputs differ from the reviewed signed task displacement')
    return {'object_id': task['object_id'], 'task_delta_robot_m': delta,
            'requested_delta_robot_m': requested, 'arithmetic_tolerance_m': 1e-9,
            'source': 'state.task and dispatch config task agree; fresh native path check still required'}


def resume(folder, config, inputs, *, place_after_carry=False):
    """One bridge run per handoff, including preflight and durable reservation."""
    folder = Path(folder)
    with (folder/'.resume.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('Another resume owns this handoff; never double-dispatch') from exc
        return _resume_locked(folder, config, inputs, place_after_carry=place_after_carry)


def _resume_locked(folder, config, inputs, *, place_after_carry=False):
    state_path = folder/'state.json'
    state = json.loads(state_path.read_text())
    action = state.get('pending') or {}
    if state.get('status') != 'running' or action.get('status') != 'prepared':
        raise ValueError('No unclaimed reviewed action; never replay a reserved dispatch')
    _validate_runtime_binding(state, config)
    phase = action.get('phase')
    mapping = {'carry': 'carry', 'release': 'release', 'retreat': 'retreat'}
    if phase not in mapping:
        raise ValueError('Recovery requires its dedicated measured adapter: '+str(phase))
    if place_after_carry and phase != 'carry':
        raise ValueError('Only a reviewed carry may continue to placement')
    episode_binding = _validate_episode_binding(state, inputs, phase)
    carry_intent = _validate_carry_intent(state, config, inputs) if phase == 'carry' else None
    observer = LiveObserver(config['hub_root'], state['profile'], folder/'resume_observations')
    prior = state['interventions'][-1]['fresh_observation']
    current = observer.observe_after_review({'id': action['id'], 'current_observation': prior})
    error = evidence_error(state, current, time.time())
    if current.get('stop_requested') or current.get('native_guard_fault'):
        checkpoint(state, 'stop_or_native_fault_before_resume', current, terminal=True, reasoning=False)
        atomic_json(state_path, state)
        atomic_json(folder/'resume_refused.json', {'error': 'stop_or_native_fault', 'observation': current})
        raise ValueError('Stop or native guard fault is final; no resume dispatched')
    if error or not current['review_continuity']['scene_unchanged']:
        atomic_json(folder/'resume_refused.json', {'error': error or 'scene_or_stop_changed', 'observation': current})
        raise ValueError('Fresh resume preflight refused: '+str(error or 'scene_or_stop_changed'))
    if current['calibration']['id'] != action['calibration_id']:
        raise ValueError('Calibration differs from the reviewed request')
    inputs = dict(inputs)
    if phase in ('carry', 'release'):
        inputs['reviewed_views'] = current['native_views_report']
    state, reserved = claim(state, action['id'])
    state['native_episode_binding'] = episode_binding
    if carry_intent is not None:
        state['carry_intent_validation'] = carry_intent
    atomic_json(state_path, state)  # claim precedes command construction/dispatch
    key = phase+'-'+str(time.time_ns())
    plan = prepare_action(config, mapping[phase], key, **inputs)
    atomic_json(folder/'resume_plan.json', {'action_id': action['id'], 'plan': str(plan), 'observation': current})
    receipt = execute_prepared(plan)
    atomic_json(folder/'resume_receipt.json', receipt)
    state['live_dispatch_receipt'] = str((folder/'resume_receipt.json').resolve())
    state['status'] = 'checkpoint'
    state['checkpoint'] = {'reason': 'native_action_completed_requires_next_observation'
        if receipt['status'] == 'primitive_completed' else 'native_action_failed_do_not_repeat',
        'phase': phase, 'requires_reasoning': False, 'hardware_action': 'none'}
    atomic_json(state_path, state)
    result = {'phase': phase, 'receipt': str(folder/'resume_receipt.json'), 'status': receipt['status']}
    if receipt['status'] != 'primitive_completed':
        return result
    if place_after_carry:
        carry = receipt['primitive_reports'][0]['path']
        before_place = observer.observe()
        atomic_json(folder/'before_place_observation.json', before_place)
        if before_place.get('stop_requested') or before_place.get('native_guard_fault'):
            checkpoint(state, 'stop_or_native_fault_before_placement', before_place,
                       terminal=True, reasoning=False)
            atomic_json(state_path, state)
            raise ValueError('Stop or native guard fault is final; no placement dispatched')
        if evidence_error(state, before_place, time.time()):
            raise ValueError('Fresh lease/scene/stop check refused continuation to placement')
        # Existing place.py rechecks exact measured carry pose and grip episode,
        # then runs at most two guarded descents and never opens the fingers.
        # The coordinator reserves this continuation too. A crash before, during
        # or after prepare/dispatch leaves a named unresolved placement, never
        # an apparently untouched carry eligible for replay.
        placement = copy.deepcopy(action)
        placement.update(id=action['id']+':placement', phase='place', status='prepared',
            start_state_sha256=before_place['measured_state_sha256'],
            input_frames=copy.deepcopy(before_place['frames']))
        placement.pop('claimed_at_s', None)
        state.update(status='running', phase='place', pending=placement)
        state.pop('checkpoint', None)
        state, _ = claim(state, placement['id'])
        state['placement_pending'] = {'action_id': placement['id'],
            'status': 'reserved_outcome_unknown', 'started_at_s': time.time()}
        atomic_json(state_path, state)
        place_plan = prepare_action(config, 'place', 'place-'+str(time.time_ns()),
            lift_report=inputs['lift_report'], carry_report=carry,
            settled_carry_views=before_place['native_views_report'])
        atomic_json(folder/'place_plan.json', {'plan': str(place_plan)})
        state['placement_pending']['plan'] = str(place_plan)
        atomic_json(state_path, state)
        placed = execute_prepared(place_plan)
        atomic_json(folder/'place_receipt.json', placed)
        state['placement_pending'].update(status=placed['status'],
            receipt=str((folder/'place_receipt.json').resolve()))
        state['live_dispatch_receipt'] = str((folder/'place_receipt.json').resolve())
        state['status'] = 'checkpoint'
        state['checkpoint'] = {'reason': 'native_placement_completed_requires_visual_support'
            if placed['status'] == 'primitive_completed' else 'native_placement_failed_do_not_repeat',
            'phase': 'place', 'requires_reasoning': placed['status'] == 'primitive_completed',
            'hardware_action': 'none'}
        atomic_json(state_path, state)
        result['placement_status'] = placed['status']
        result['placement_receipt'] = str(folder/'place_receipt.json')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--folder', type=Path, required=True)
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--inputs', type=Path, required=True)
    p.add_argument('--place-after-carry', action='store_true')
    a = p.parse_args()
    result = resume(a.folder, json.loads(a.config.read_text()), json.loads(a.inputs.read_text()),
                    place_after_carry=a.place_after_carry)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
