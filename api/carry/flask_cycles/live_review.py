"""Bridge a real completed primitive into an image-review checkpoint, 2026-10-13.

This file handoff is an actual Codex visual review, not an automatic model API.
Only earlier primitive evidence is imported; unobserved earlier workflow phases
are explicitly outside this coordinator. Request/apply never command motion.
Native guard evidence is retained verbatim and never replaced by invented audit
booleans. An accepted decision emits a named request needing native preflight.

Config requires hub_root, profile (dict or JSON filename), and task containing
object_id and an explicitly planned relative_delta_robot_m. Optional output_root
selects observation storage. create_request(...) and apply_decision(...) accept
an injected observer for tests; production lazily imports LiveObserver.
"""
import argparse
import copy
import fcntl
import hashlib
import json
import math
from pathlib import Path
import time

from intervention import apply_review, build_request, observation_valid
from workflow import atomic_json, checkpoint, digest, finite, initialize, request, verify_files, vector


def _read(value):
    return copy.deepcopy(value) if isinstance(value, dict) else json.loads(Path(value).read_text())


def _file(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def _observer(config, profile, folder):
    from live_observation import LiveObserver
    return LiveObserver(config['hub_root'], profile, config.get('output_root', str(folder / 'observations')))


def _matched(observed, native, profile, label):
    if observed.get('arm', profile['physical_arm']) != profile['physical_arm'] or native.get('arm') != profile['physical_arm']:
        raise ValueError(f'{label}: physical arm mismatch')
    a, b = observed.get('q_rad'), native.get('q_rad')
    if not isinstance(a, list) or not isinstance(b, list) or len(a) != len(b) or not a:
        raise ValueError(f'{label}: measured joint state missing')
    if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in a+b):
        raise ValueError(f'{label}: non-finite joint measurement')
    if any(abs(x-y) > profile['review_q_tolerance_rad'] for x, y in zip(a, b)):
        raise ValueError(f'{label}: joint pose no longer matches native action')
    apertures = [observed['gripper_ratio'], native['gripper_ratio']]
    if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in apertures):
        raise ValueError(f'{label}: non-finite aperture measurement')
    if abs(apertures[0]-apertures[1]) > profile['review_gripper_tolerance_ratio']:
        raise ValueError(f'{label}: aperture no longer matches native action')


def _native_result(phase, native, profile):
    if (native.get('error') or native.get('native_guard_fault') or native.get('stop_requested') or
            native.get('dispatch_attempted') is not True):
        raise ValueError('A completed dispatched native primitive without error is required')
    if phase == 'verify_lift':
        rise = native.get('measured_jaw_retreat', {}).get('vertical_m')
        if (native.get('path', {}).get('ok') is not True or
                native.get('sweep', {}).get('ok') is not True or
                native.get('pose', {}).get('valid') is not True or
                not native.get('motion') or not isinstance(rise, (int, float)) or
                not math.isfinite(rise) or rise < profile['min_lift_m']):
            raise ValueError('Completed native lift with path/sweep/pose and measured rise required')
        return {'jaw_rise_m': rise, 'object_lift': 'unknown_pending_visual_review'}
    if phase == 'verify_support':
        operations = native.get('operations') or [native.get('operation', {})]
        if not operations or any(op.get('status') not in
                ('contact_not_detected', 'contact_candidate', 'load_event_unclassified') for op in operations):
            raise ValueError('Completed bounded placement operations required')
        for operation in operations:
            plan = operation.get('plan', {})
            descent = operation.get('measured_at_stop', {}).get('descent_m')
            if (operation.get('error') or operation.get('dispatch_attempted') is not True or
                    plan.get('path', {}).get('ok') is not True or
                    plan.get('sweep', {}).get('ok') is not True or
                    not finite(descent) or descent < 0 or not operation.get('after')):
                raise ValueError('Support review needs actually dispatched, audited measured descent')
        return {'bounded_descent_completed': True, 'support': 'unknown_pending_visual_review',
                'native_operation_statuses': [op['status'] for op in operations]}
    if phase == 'verify_release':
        if not native.get('gripper_result'):
            raise ValueError('Completed native gripper release result required')
        return {'native_release_result': copy.deepcopy(native['gripper_result']),
                'object_remaining_on_support': 'unknown_pending_visual_review'}
    raise ValueError('Only lift, support, and release visual verification can enter review')


def _bound_native_image_times(before, current, native, profile):
    """Bind comparison images to this primitive, not merely a matching old pose."""
    maximum_gap = profile.get('reasoning_max_age_s')
    if not finite(maximum_gap) or not 0 < maximum_gap <= 120:
        raise ValueError('Explicit native-image matching age must be within 120 seconds')
    start = native.get('image_before', {}).get('frame_unix_s')
    end = native.get('image_after', {}).get('frame_unix_s')
    if not finite(start) or not finite(end) or end < start:
        raise ValueError('Native primitive requires ordered before/after image timestamps')
    prior = [f.get('captured_at_s') for f in before.get('frames', [])]
    after = [f.get('captured_at_s') for f in current.get('frames', [])]
    if not prior or not all(finite(t) and 0 <= start-t <= maximum_gap for t in prior):
        raise ValueError('Before images are stale or later than the native pre-action image')
    if not after or not all(finite(t) and t > end for t in after):
        raise ValueError('Current images must follow the native post-action image')
    return {'native_before_at_s': start, 'native_after_at_s': end,
            'oldest_before_gap_s': start-min(prior), 'maximum_gap_policy_s': maximum_gap,
            'earliest_current_after_native_s': min(after)-end}


def _match_or_reconcile_after(current, native, profile, config, observer):
    """Keep strict matching; optional settling is independently bounded in FK/RGB."""
    try:
        _matched(current['measured_state'], native['after'], profile, 'After action')
        return None
    except ValueError:
        policy = config.get('post_cleanup_reconciliation')
        reassessment = config.get('current_hold_reassessment')
        if reassessment:
            if policy:
                raise ValueError('Choose cleanup reconciliation or current-hold reassessment explicitly')
            if (not reassessment.get('actor') or not reassessment.get('reason') or
                    reassessment.get('held_payload_continuity_confirmed') is not True or
                    reassessment.get('native_report_digest') != digest(native)):
                raise ValueError('Current-hold reassessment needs attributed body review bound to native history')
            policy = reassessment
        if not policy:
            raise
    q_limit = .01 if reassessment else .005
    for key, maximum in (('q_rad', q_limit), ('jaw_m', .003), ('aperture_ratio', .01)):
        value = policy.get(key)
        if not finite(value) or not 0 < value <= maximum:
            raise ValueError('Invalid bounded cleanup reconciliation policy: '+key)
    if (native.get('error') or native.get('native_guard_fault') or native.get('stop_requested') or
            current.get('stop_requested') or current.get('native_guard_fault') or
            current.get('capture', {}).get('stationary') is not True):
        raise ValueError('Fault, stop, or moving camera evidence cannot be reconciled')
    bounded = dict(profile, review_q_tolerance_rad=policy['q_rad'],
                   review_gripper_tolerance_ratio=policy['aperture_ratio'])
    _matched(current['measured_state'], native['after'], bounded, 'Bounded cleanup')
    evidence = observer.reconciliation_evidence(native['after'], current)
    if (evidence.get('reference_state_sha256') != digest(native['after']) or
            evidence.get('current_state_sha256') != digest(current['measured_state']) or
            evidence.get('hardware_motion') is not False or
            evidence.get('fresh_images_stationary') is not True):
        raise ValueError('Cleanup reconciliation lacks bound stationary RGB/FK evidence')
    changes = {}
    for name in ('flange_m', 'jaw_m'):
        before, after = evidence['reference_fk'].get(name), evidence['current_fk'].get(name)
        if not vector(before) or not vector(after):
            raise ValueError('Invalid runtime FK points in cleanup reconciliation')
        changes[name] = math.sqrt(sum((a-b)**2 for a, b in zip(before, after)))
        if changes[name] > policy['jaw_m']:
            raise ValueError('Cleanup FK/jaw movement exceeds bounded reconciliation')
    return {'kind': 'current_hold_reassessment' if reassessment else 'post_cleanup_reconciliation',
            'native_after_preserved': copy.deepcopy(native['after']),
            'fresh_measured_state': copy.deepcopy(current['measured_state']),
            'policy_bounds': copy.deepcopy(policy), 'fk_change_m': changes,
            'evidence': evidence, 'interpretation': 'Bounded post-cleanup pose settling; '
            'does not establish object support and does not repeat the primitive.'}


def create_request(config, phase, primitive_report, before_observation, output,
                   detector_report=None, goal=None, leg=0, observer=None):
    """Read real primitive, take fresh images, and persist an attributed handoff."""
    config = _read(config)
    profile = _read(config['profile'])
    state = initialize(profile, config['task'])
    if leg not in (0, 1):
        raise ValueError('leg must be 0 or 1')
    if goal is not None and not vector(goal):
        raise ValueError('Explicit goal must be a finite robot-frame vector')
    if phase in ('verify_support', 'verify_release') and goal is None:
        raise ValueError('Support/release review needs the actual intended goal')
    native = _read(primitive_report)
    result = _native_result(phase, native, profile)
    before = _read(before_observation)
    verify_files(before)
    if digest(before['measured_state']) != before.get('measured_state_sha256'):
        raise ValueError('Before observation measured-state hash mismatch')
    _matched(before['measured_state'], native['before'], profile, 'Before action')
    folder = Path(output).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    # Store resolved configuration so apply uses exactly the same profile.
    config['profile'] = profile
    atomic_json(folder / 'config.json', config)
    observer = observer or _observer(config, profile, folder)
    current = observer.observe(samples_per_camera=2)
    reconciliation = _match_or_reconcile_after(current, native, profile, config, observer)
    for key in ('physical_arm', 'calibration', 'scene_revision'):
        if before[key] != current[key]:
            raise ValueError('Observation context changed across primitive: ' + key)
    if before['lease']['id'] != current['lease']['id']:
        if phase != 'verify_lift' or not config.get('lease_continuation'):
            raise ValueError('Lease changed across primitive; explicit held-lift continuation required')
        from lease_continuation import validate as validate_continuation
        confirmation, history = validate_continuation(config['lease_continuation'], before, current,
            _file(primitive_report), profile, config['hub_root'])
        confirmation_reconciliation = _match_or_reconcile_after(
            confirmation, native, profile, config, observer)
        continuation_id = digest(config['lease_continuation'])
        refreshed = observer.observe_after_review({'id': continuation_id, 'current_observation': confirmation},
                                                 samples_per_camera=2)
        if refreshed.get('review_continuity', {}).get('scene_unchanged') is not True:
            raise ValueError('Held-object scene changed since root-confirmed lease continuation')
        validate_continuation(config['lease_continuation'], before, refreshed,
                              _file(primitive_report), profile, config['hub_root'])
        final_reconciliation = _match_or_reconcile_after(refreshed, native, profile, config, observer)
        current = refreshed
        state['lease_continuation'] = {'manifest': config['lease_continuation'],
            'validated_history': history, 'fresh_review_continuity': current['review_continuity'],
            'confirmation_pose_reconciliation': confirmation_reconciliation,
            'final_pose_reconciliation': final_reconciliation,
            'interpretation': 'Old lease is historical provenance only; new own lease authorizes future guarded actions.'}
    if before.get('stop_requested') or before.get('native_guard_fault'):
        raise ValueError('Before-action stop or native fault cannot be overridden')
    if max(f['captured_at_s'] for f in before['frames']) >= min(f['captured_at_s'] for f in current['frames']):
        raise ValueError('Before/after image order invalid')
    timing = _bound_native_image_times(before, current, native, profile)
    state.update(mode='live_primitive_checkpoint_handoff', earlier_phases_outside_coordinator=True,
                 leg=leg, goal=goal, lease_id=current['lease']['id'],
                 calibration_id=current['calibration']['id'], scene_revision=current['scene_revision'],
                 native_image_time_binding=timing)
    if reconciliation is not None:
        state[reconciliation['kind']] = reconciliation
    observation_valid(state, current, time.time())
    native_phase = {'verify_lift': 'lift', 'verify_support': 'place', 'verify_release': 'release'}[phase]
    native_reference = _file(primitive_report)
    state['history'].append({'action': {'id': state['run_id']+':imported-native',
        'phase': native_phase, 'leg': leg, 'input_frames': before['frames']},
        'receipt': {'status': 'completed', 'result': result,
                    'source': native_reference, 'native_report': native},
        'error': None, 'imported_from_completed_native_primitive': True})
    state['phase'] = phase
    request(state, current)
    state['pending']['status'] = 'completed'
    detector = _read(detector_report) if detector_report else {
        'verdict': 'unknown', 'method': 'quantitative_proof_availability_check',
        'reason': 'Completed native motion does not provide quantitative object visual proof.'}
    detector_source = _file(detector_report) if detector_report else None
    state['history'].append({'action': copy.deepcopy(state['pending']),
        'receipt': {'action_id': state['pending']['id'], 'status': 'completed',
                    'hardware_actions': False, 'result': detector, 'source': detector_source},
        'error': 'visual_postcondition_unknown'})
    checkpoint(state, 'completed_primitive_visual_postcondition_requires_review', current)
    # The handoff offers read-only reobservation only. Hardware inspection is
    # not silently registered without a concrete guarded adapter.
    packet = build_request(state, current, [], now=time.time())
    state['llm_calls'] = 1
    state['reasoner_transport'] = 'Codex opens request images and writes attributed decision JSON'
    atomic_json(folder / 'native_source.json', native_reference)
    atomic_json(folder / 'before_observation.json', before)
    atomic_json(folder / 'current_observation.json', current)
    atomic_json(folder / 'state.json', state)
    atomic_json(folder / 'request.json', packet)
    return packet


def apply_decision(folder, decision, observer=None):
    """Validate LLM evidence against fresh RGB/state; emit next request, no motion."""
    folder = Path(folder).resolve()
    decision = _read(decision)
    with (folder / '.apply.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = _read(folder / 'state.json')
        packet = _read(folder / 'request.json')
        if state.get('status') != 'checkpoint':
            raise ValueError('Review already applied or state is terminal; never repeat')
        if decision.get('choice') != 'review':
            raise ValueError('This handoff accepts review only; unresolved/inspection requires a fresh explicit handoff')
        config = _read(folder / 'config.json')
        source = _read(folder / 'native_source.json')
        if _file(source['path']) != source:
            raise ValueError('Native primitive evidence changed')
        state['reasoning_finished_at_s'] = time.time()
        atomic_json(folder / 'decision.json', decision)
        atomic_json(folder / 'state.json', state)
        observer = observer or _observer(config, state['profile'], folder)
        fresh = observer.observe_after_review(packet)
        atomic_json(folder / 'post_review_observation.json', fresh)
        if fresh.get('stop_requested') or fresh.get('native_guard_fault'):
            checkpoint(state, 'stop_or_native_fault_during_review', fresh, terminal=True, reasoning=False)
            atomic_json(folder / 'state.json', state)
            raise ValueError('Stop or native guard fault is final')
        try:
            resumed = apply_review(state, packet, decision, fresh, now=time.time())
        except Exception as exc:
            atomic_json(folder / 'review_rejection.json', {'error': str(exc), 'at_s': time.time(),
                        'hardware_actions': False, 'request_id': packet['id']})
            raise
        atomic_json(folder / 'state.json', resumed)
        next_action = {'kind': 'adapter_request', 'action': resumed['pending'],
                       'hardware_actions': False, 'earlier_phases_outside_coordinator': True}
        atomic_json(folder / 'next_action.json', next_action)
        return next_action


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    create = sub.add_parser('request')
    create.add_argument('--config', type=Path, required=True)
    create.add_argument('--phase', choices=('verify_lift', 'verify_support', 'verify_release'), required=True)
    create.add_argument('--primitive-report', type=Path, required=True)
    create.add_argument('--before-observation', type=Path, required=True)
    create.add_argument('--output', type=Path, required=True)
    create.add_argument('--detector-report', type=Path)
    create.add_argument('--goal', type=float, nargs=3)
    create.add_argument('--leg', type=int, choices=(0, 1), default=0)
    apply = sub.add_parser('apply')
    apply.add_argument('--folder', type=Path, required=True)
    apply.add_argument('--decision', type=Path, required=True)
    args = parser.parse_args()
    if args.operation == 'request':
        packet = create_request(args.config, args.phase, args.primitive_report, args.before_observation,
                                args.output, args.detector_report, args.goal, args.leg)
        print(json.dumps({'request': str(args.output / 'request.json'), 'id': packet['id'],
                          'current_images': [f['url'] for f in packet['current_observation']['frames']],
                          'hardware_actions': False}, indent=2))
    else:
        print(json.dumps(apply_decision(args.folder, args.decision), indent=2))


if __name__ == '__main__':
    main()
