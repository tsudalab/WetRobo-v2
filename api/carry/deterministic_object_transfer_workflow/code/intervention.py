"""Evidence-based LLM detours and re-entry into object transfer, 2026-10-13.

The reasoner sees real images, measured state and the failed predicate. It can
use the visible body instead of an occluded cap, request another inspection,
or select empty-grasp recovery. It cannot issue shell/joint commands, invent
metric measurements, clear native faults, reopen an unknown payload, or skip
the next action's native preflight. Model transport is an injected callback;
the normal path makes no model calls. This module has no hardware imports.
"""
from __future__ import annotations
import copy
import math
from pathlib import Path
import time

from workflow import (MOTION, atomic_json, checkpoint, digest, evidence_error,
                      finite, request, verify_files)

REVIEW_PHASES = {'verify_lift', 'verify_support', 'verify_release'}
INSPECTIONS = {'capture_alternate_view', 'inspect_visible_body', 'inspection_lift'}


def frame_key(frame):
    return frame['camera'] + ':' + frame['frame_id']


def applicable(state):
    pending = state.get('pending') or {}
    return (state.get('status') == 'checkpoint' and
            not state.get('inspection_pending') and not state.get('reasoning_pending') and
            state.get('checkpoint', {}).get('requires_reasoning') is True and
            pending.get('phase') in REVIEW_PHASES and
            pending.get('phase') == state.get('phase') and
            state.get('history') and
            state['history'][-1]['action']['id'] == pending.get('id') and
            state['history'][-1]['receipt'].get('status') == 'completed')


def observation_valid(state, observation, now):
    if observation.get('stop_requested') or observation.get('native_guard_fault'):
        raise ValueError('Stop or native fault is final; cannot intervene')
    error = evidence_error(state, observation, now)
    if error:
        raise ValueError(error)
    verify_files(observation)


def build_request(state, observation, capabilities, now=None):
    now = time.time() if now is None else now
    if not applicable(state):
        raise ValueError('Only a completed visual verifier can enter this detour')
    observation_valid(state, observation, now)
    before = []
    for event in reversed(state['history']):
        if (event['action']['leg'] == state['leg'] and
                event['action']['phase'] in ('lift', 'place', 'release') and not event['error']):
            before = copy.deepcopy(event['action'].get('input_frames', []))
            break
    verify_files({'frames': before})
    available = sorted(set(capabilities) & INSPECTIONS)
    if not finite(state['profile'].get('inspection_lift_max_m')):
        available = [v for v in available if v != 'inspection_lift']
    packet = {'schema': 'transfer-visual-intervention-v1', 'run_id': state['run_id'],
        'pending_action_id': state['pending']['id'], 'phase': state['phase'],
        'leg': state['leg'], 'checkpoint': copy.deepcopy(state['checkpoint']),
        'created_at_s': now, 'object_id': state['task']['object_id'],
        'before_frames': before, 'current_observation': copy.deepcopy(observation),
        'goal_robot_m': state['goal'], 'available_inspections': available,
        'instructions': [
            'Open and inspect the supplied before/current images, not just detector scores.',
            'If the cap is hidden, inspect the visible flask body and its motion relative to the fingers and support.',
            'Use qualitative visual evidence; do not fabricate millimetres or force readings.',
            'Choose review, inspect, or unresolved. Explain visible evidence and remaining uncertainty.',
            'review verdicts: held, empty, supported, released; cite exact viewed frame keys.',
            'inspect selects one available named capability; hardware adapters retain all native guards.',
            'An ambiguous grasp must not trigger opening. Stop/fault and missing execution receipts are not overridable.']}
    packet['id'] = digest(packet)
    return packet


def check_response(state, packet, decision, fresh, now):
    if not applicable(state) or packet['pending_action_id'] != state['pending']['id']:
        raise ValueError('Review no longer matches the checkpoint')
    if packet['run_id'] != state['run_id'] or packet['leg'] != state['leg']:
        raise ValueError('Wrong run or leg')
    if packet['phase'] != state['phase'] or packet['phase'] != state['pending']['phase']:
        raise ValueError('Review phase changed')
    original = {k: v for k, v in packet.items() if k != 'id'}
    if digest(original) != packet['id'] or decision.get('request_id') != packet['id']:
        raise ValueError('Review request hash mismatch')
    if not decision.get('actor') or not decision.get('reason'):
        raise ValueError('Attributed reasoning is required')
    timeout = state['profile'].get('reasoning_max_age_s', state['profile']['frame_max_age_s'])
    if not finite(timeout) or timeout <= 0 or not 0 <= now-packet['created_at_s'] <= timeout:
        raise ValueError('Visual review expired')
    observation_valid(state, fresh, now)
    old = packet['current_observation']
    verify_files(old); verify_files({'frames': packet['before_frames']})
    for frame in fresh['frames']:
        prior_times = [f['captured_at_s'] for f in old['frames'] if f['camera'] == frame['camera']]
        if (frame['captured_at_s'] <= max(prior_times, default=packet['created_at_s']) or
                frame['captured_at_s'] < state.get('reasoning_finished_at_s', packet['created_at_s'])):
            raise ValueError('A newer capture after reasoning is required')
    for field in ('calibration', 'scene_revision', 'physical_arm'):
        if old[field] != fresh[field]:
            raise ValueError('Observation context changed during reasoning')
    # Arm pose and aperture must still match reviewed images. Tolerances are
    # explicit policy inputs; default exact matching, never guessed geometry.
    for field, tolerance_key in [('q_rad', 'review_q_tolerance_rad'),
                                 ('gripper_ratio', 'review_gripper_tolerance_ratio')]:
        tolerance = state['profile'].get(tolerance_key, 0)
        if not finite(tolerance) or tolerance < 0:
            raise ValueError('Invalid review continuity tolerance')
        a, b = old['measured_state'].get(field), fresh['measured_state'].get(field)
        a, b = (a, b) if field == 'q_rad' else ([a], [b])
        if (not isinstance(a, list) or not isinstance(b, list) or not a or len(a) != len(b)
                or not all(finite(v) for v in a+b) or any(abs(x-y) > tolerance for x,y in zip(a,b))):
            raise ValueError('Arm moved or aperture changed during review')
    # A stationary arm alone does not prove the flask stayed still. The site
    # observer must compare reviewed/current RGB (or collect a new LLM review).
    continuity = fresh.get('review_continuity', {})
    if (continuity.get('request_id') != packet['id'] or continuity.get('scene_unchanged') is not True
            or not continuity.get('method') or not continuity.get('evidence_frame_keys')
            or not set(continuity['evidence_frame_keys']).issubset({frame_key(f) for f in fresh['frames']})):
        raise ValueError('Fresh scene continuity after reasoning is required')


def apply_review(state, packet, decision, fresh, now=None):
    """Replace a failed detector's evidence, not a motion receipt or safety guard."""
    now = time.time() if now is None else now
    check_response(state, packet, decision, fresh, now)
    if decision.get('choice') != 'review':
        raise ValueError('Expected a visual review decision')
    visible = decision.get('visible_evidence', {})
    if (visible.get('object_identity_confirmed') is not True or
            visible.get('visible_region') not in ('body', 'cap', 'whole_object') or
            not visible.get('description') or visible.get('ambiguous') is not False):
        raise ValueError('Visible, unambiguous object evidence is required')
    current = {frame_key(f) for f in packet['current_observation']['frames']}
    before = {frame_key(f) for f in packet['before_frames']}
    refs = set(decision.get('viewed_frame_keys', []))
    if not refs or not refs.issubset(current | before) or not refs.intersection(current):
        raise ValueError('Review must cite the actual current images')
    state = copy.deepcopy(state)
    phase, verdict = state['phase'], decision.get('verdict')
    if phase == 'verify_lift' and verdict in ('held', 'empty'):
        if not refs.intersection(before):
            raise ValueError('Lift review needs both before and after images')
        if verdict == 'held':
            if visible.get('object_on_support') is True or visible.get('gripper_empty') is True:
                raise ValueError('Contradictory held-object evidence')
            if visible.get('object_moves_with_gripper') is not True or visible.get('clear_of_support') is not True:
                raise ValueError('Visible object co-motion and separation are required')
            lifts = [e for e in state['history'] if e['action']['phase'] == 'lift'
                     and e['action']['leg'] == state['leg'] and not e['error']]
            if not lifts or lifts[-1]['receipt']['result'].get('jaw_rise_m', -math.inf) < state['profile']['min_lift_m']:
                raise ValueError('Verified native lift progress is still required')
            next_phase = 'carry'
        else:
            if visible.get('object_moves_with_gripper') is True or visible.get('clear_of_support') is True:
                raise ValueError('Contradictory empty-grasp evidence')
            if visible.get('object_on_support') is not True or visible.get('gripper_empty') is not True:
                raise ValueError('Empty fingers and object on support must both be visible')
            if state['grasp_retries'] >= state['profile']['max_grasp_retries']:
                raise ValueError('Grasp recovery budget exhausted')
            state['grasp_retries'] += 1
            state['recovery_reason'] = 'llm_visually_empty_grasp'
            next_phase = 'recover_clear'
    elif phase in ('verify_support', 'verify_release') and verdict == (
            'supported' if phase == 'verify_support' else 'released'):
        if visible.get('clear_of_support') is True:
            raise ValueError('Contradictory support evidence')
        if visible.get('object_on_support') is not True or visible.get('at_intended_destination') is not True:
            raise ValueError('Supported object at the intended destination must be visible')
        frames = [f for f in packet['current_observation']['frames'] if frame_key(f) in refs]
        if len({f['captured_at_s'] for f in frames}) < 2 or visible.get('stable_on_support') is not True:
            raise ValueError('Support review needs multiple capture times and stable support')
        if phase == 'verify_release' and visible.get('gripper_separated_from_object') is not True:
            raise ValueError('Object must remain on support after release')
        next_phase = 'release' if phase == 'verify_support' else 'retreat'
    else:
        raise ValueError('Verdict does not establish this checkpoint postcondition')
    state.setdefault('interventions', []).append({'request': packet, 'decision': decision,
        'fresh_observation': fresh, 'resume_phase': next_phase,
        'evidence_type': 'LLM qualitative visual review; not metric metrology'})
    state['pending'] = None
    state['phase'] = next_phase
    state['status'] = 'running'
    state.pop('checkpoint', None)
    for frame in fresh['frames']:
        state['used_frames'].append(frame_key(frame))
        state['last_capture_s'][frame['camera']] = frame['captured_at_s']
    request(state, fresh)
    return state


def perform_inspection(state, packet, decision, fresh, adapter, path, now):
    """One auditable detour. Re-enter review afterwards, never jump to carry."""
    check_response(state, packet, decision, fresh, now())
    action_name = decision.get('inspection')
    if action_name not in packet['available_inspections']:
        raise ValueError('Inspection capability is not available')
    reservation = state.get('inspection_pending')
    if reservation:
        raise ValueError('Inspection outcome unknown; reconcile before another action')
    params = {}
    if action_name == 'inspection_lift':
        if state['phase'] != 'verify_lift':
            raise ValueError('Inspection lift is limited to an already lifted grasp candidate')
        amount = decision.get('lift_m')
        maximum = state['profile']['inspection_lift_max_m']
        if not finite(amount) or not 0 < amount <= maximum:
            raise ValueError('Inspection lift exceeds its configured bound')
        params = {'displacement_robot_m': [amount*x for x in state['profile']['vertical_robot']],
                  'keep_gripper_aperture': True}
    action = {'id': packet['id']+':inspection', 'phase': action_name, 'parameters': params,
        'start_state_sha256': fresh['measured_state_sha256'], 'lease_id': state['lease_id'],
        'requires_native_preflight': action_name == 'inspection_lift',
        'hardware_authorized': False, 'reason': decision['reason']}
    state['inspection_pending'] = action
    atomic_json(path, state)  # Durable reservation before any adapter action.
    receipt = adapter.inspect(copy.deepcopy(action))
    validate_inspection_receipt(action, receipt)
    state.setdefault('detours', []).append({'request_id': packet['id'],
        'decision': decision, 'action': action, 'receipt': receipt})
    state.pop('inspection_pending')
    atomic_json(path, state)
    # The next reasoner request must use newly observed images and measured pose.


def validate_inspection_receipt(action, receipt):
    """A durable adapter receipt, never a reasoner's guess that a move finished."""
    if receipt.get('action_id') != action['id'] or receipt.get('status') != 'completed':
        raise ValueError('Inspection completion is unknown; do not redispatch')
    if action['phase'] == 'inspection_lift':
        audit = receipt.get('audit', {})
        if (any(audit.get(k) is not True for k in ('native_guards_enforced', 'own_lease_confirmed',
                'start_state_matched', 'workspace_ok', 'path_ok', 'articulated_sweep_ok',
                'current_calibration_confirmed')) or not audit.get('evidence_paths') or
                audit.get('start_state_sha256') != action['start_state_sha256'] or
                receipt.get('aperture_unchanged') is not True):
            raise ValueError('Guarded inspection audit incomplete')
    elif receipt.get('hardware_actions') is not False:
        raise ValueError('Read-only inspection must not move hardware')


def reconcile_inspection(state, receipt, observation, now=None):
    """Recover a completed detour after a crash; return to review without replay.

    Caller must obtain the durable receipt from the native adapter's journal,
    pass fresh real observations, and atomically persist the returned state.
    This does not establish a successful grasp or enable a terminal stop.
    """
    now = time.time() if now is None else now
    state = copy.deepcopy(state)
    if state['status'] != 'checkpoint' or not state.get('inspection_pending'):
        raise ValueError('No unresolved inspection, or terminal state')
    observation_valid(state, observation, now)
    action = state['inspection_pending']
    validate_inspection_receipt(action, receipt)
    state.setdefault('detours', []).append({'action': action, 'receipt': receipt,
        'reconciled_without_reexecution': True, 'observation': observation})
    state.pop('inspection_pending')
    return state


def handle_checkpoint(state, adapter, reasoner, path, *, now=time.time, max_calls=3):
    """Called only at visual exceptions; reasoner(packet) must inspect images.

    Adapter adds inspection_capabilities(), inspect(action), and
    observe_after_review(packet): fresh images + independently checked scene
    continuity. No transport/model credentials are hardcoded into motion code.
    """
    if not applicable(state) or state.get('inspection_pending') or state.get('reasoning_pending'):
        return None
    if type(max_calls) is not int or max_calls < 1:
        return None
    while state['llm_calls'] < max_calls:
        try:
            obs = adapter.observe()
            if obs.get('stop_requested') or obs.get('native_guard_fault'):
                checkpoint(state, 'operator_stop_or_native_fault_during_review', obs, terminal=True, reasoning=False)
                atomic_json(path, state)
                return None
            packet = build_request(state, obs, adapter.inspection_capabilities(), now())
            folder = Path(path).parent/'interventions'
            folder.mkdir(exist_ok=True)
            stem = folder/packet['id']
            atomic_json(stem.with_suffix('.request.json'), packet)
            state['llm_calls'] += 1
            state['reasoning_pending'] = packet['id']
            atomic_json(path, state)
            decision = reasoner(copy.deepcopy(packet))
            atomic_json(stem.with_suffix('.decision.json'), decision)
            state.pop('reasoning_pending')
            state['reasoning_finished_at_s'] = now()
            atomic_json(path, state)
            fresh = adapter.observe_after_review(packet)
            if fresh.get('stop_requested') or fresh.get('native_guard_fault'):
                checkpoint(state, 'operator_stop_or_native_fault_during_review', fresh, terminal=True, reasoning=False)
                atomic_json(path, state)
                return None
            if decision.get('choice') == 'review':
                recovered = apply_review(state, packet, decision, fresh, now())
                atomic_json(path, recovered)
                return recovered
            if decision.get('choice') == 'inspect':
                perform_inspection(state, packet, decision, fresh, adapter, path, now)
                continue
            if decision.get('choice') != 'unresolved':
                raise ValueError('Unknown intervention choice')
            check_response(state, packet, decision, fresh, now())
            state.setdefault('intervention_errors', []).append({'reason': decision['reason'], 'unresolved': True})
            atomic_json(path, state)
            return None
        except Exception as exc:
            state.setdefault('intervention_errors', []).append({'error': str(exc)})
            atomic_json(path, state)
            if (not state.get('inspection_pending') and not state.get('reasoning_pending') and
                    str(exc) in ('Fresh scene continuity after reasoning is required',
                                 'Visual review expired',
                                 'Arm moved or aperture changed during review',
                                 'A newer capture after reasoning is required')):
                # A changed scene invalidates this answer, not the entire task.
                # Reobserve and ask again within the same bounded call budget.
                continue
            return None
    state.setdefault('intervention_errors', []).append({'error': 'reasoning_budget_exhausted'})
    atomic_json(path, state)
    return None
