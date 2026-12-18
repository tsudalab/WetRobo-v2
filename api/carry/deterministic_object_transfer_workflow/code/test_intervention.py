"""Exception-only visual reasoning and guarded re-entry tests, 2026-10-13.

Synthetic adapter and reasoner doubles; no real robot or LLM API is called.
"""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from test_workflow import FixtureAdapter, PROFILE, TASK
from workflow import atomic_json, initialize, run_loop


class InspectableAdapter(FixtureAdapter):
    def __init__(self, *args, continuity=True, stop_during_review=False,
                 inspect_failure=False, **kw):
        super().__init__(*args, **kw)
        self.inspections = []
        self.continuity = continuity
        self.stop_during_review = stop_during_review
        self.inspect_failure = inspect_failure

    def inspection_capabilities(self):
        return ['capture_alternate_view', 'inspect_visible_body', 'inspection_lift']

    def observe(self, receipt=None):
        obs = super().observe(receipt)
        if (receipt is None and self.actions and
                self.actions[-1]['phase'] in ('verify_support', 'verify_release')):
            extra = super().observe()
            extra['frames'][0]['captured_at_s'] = obs['frames'][0]['captured_at_s'] + .01
            obs['frames'] += extra['frames']
            obs['publication']['frame_keys'] += extra['publication']['frame_keys']
        return obs

    def observe_after_review(self, packet):
        obs = self.observe()
        obs['review_continuity'] = {'request_id': packet['id'], 'scene_unchanged': self.continuity,
            'method': 'SYNTHETIC continuity fixture',
            'evidence_frame_keys': obs['publication']['frame_keys']}
        if self.stop_during_review:
            obs['stop_requested'] = True
        return obs

    def inspect(self, action):
        self.inspections.append(action)
        if self.inspect_failure:
            raise RuntimeError('Synthetic uncertain inspection completion')
        audit = {k: True for k in ('native_guards_enforced', 'own_lease_confirmed',
            'start_state_matched', 'workspace_ok', 'path_ok', 'articulated_sweep_ok',
            'current_calibration_confirmed')}
        audit.update(start_state_sha256=action['start_state_sha256'], evidence_paths=['synthetic.json'])
        return {'action_id': action['id'], 'status': 'completed', 'hardware_actions': False,
                'audit': audit, 'aperture_unchanged': True}


def review(packet, verdict=None):
    phase = packet['phase']
    verdict = verdict or {'verify_lift': 'held', 'verify_support': 'supported',
                         'verify_release': 'released'}[phase]
    return {'request_id': packet['id'], 'choice': 'review', 'actor': 'SYNTHETIC reasoner',
        'reason': 'SYNTHETIC: body provides evidence while cap detector is occluded.',
        'viewed_frame_keys': [f['camera']+':'+f['frame_id'] for f in
                             packet['before_frames']+packet['current_observation']['frames']],
        'verdict': verdict, 'visible_evidence': {'visible_region': 'body', 'ambiguous': False,
            'description': 'SYNTHETIC visible body movement or supported object.',
            'object_identity_confirmed': True, 'object_moves_with_gripper': verdict == 'held',
            'clear_of_support': verdict == 'held', 'object_on_support': verdict != 'held',
            'gripper_empty': verdict in ('empty', 'released'),
            'at_intended_destination': True, 'stable_on_support': True,
            'gripper_separated_from_object': True}}


class InterventionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'state.json'
        self.profile = dict(PROFILE, reasoning_max_age_s=120, inspection_lift_max_m=.03)
        atomic_json(self.path, initialize(self.profile, TASK))

    def run_case(self, callback=review, budget=6, **kw):
        adapter = InspectableAdapter(self.tmp.name, **kw)
        calls = []
        def reasoner(packet):
            calls.append(packet)
            return callback(packet)
        result = run_loop(self.path, adapter, reasoner=reasoner,
                          max_reasoning_calls=budget, clock=adapter.clock)
        return adapter, calls, result, json.loads(self.path.read_text())

    def test_normal_path_never_calls_reasoner(self):
        _, calls, result, state = self.run_case()
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(calls, [])
        self.assertEqual(state['llm_calls'], 0)

    def test_cap_failure_body_review_rejoins_carry_without_reclosing(self):
        adapter, calls, result, state = self.run_case(unknown_lift=True)
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(len(calls), 2)
        self.assertEqual(state['llm_calls'], 2)
        self.assertEqual([a['phase'] for a in adapter.actions].count('close'), 2)
        self.assertEqual([e['resume_phase'] for e in state['interventions']], ['carry', 'carry'])

    def test_llm_empty_grasp_returns_to_bounded_regrasp(self):
        first = True
        def decide(packet):
            nonlocal first
            verdict = 'empty' if first else 'held'; first = False
            return review(packet, verdict)
        adapter, calls, result, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(len(calls), 3)
        phases = [a['phase'] for a in adapter.actions]
        start = phases.index('recover_clear')
        self.assertEqual(phases[start:start+3], ['recover_clear', 'recover_open', 'observe'])

    def test_alternate_view_detour_then_returns_to_original_phase(self):
        first = True
        def decide(packet):
            nonlocal first
            if first:
                first = False
                return dict(review(packet), choice='inspect', inspection='capture_alternate_view')
            return review(packet)
        adapter, calls, result, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(adapter.inspections), 1)
        self.assertEqual(state['detours'][0]['action']['phase'], 'capture_alternate_view')

    def test_support_review_uses_distinct_images_and_resumes_release(self):
        _, calls, result, state = self.run_case(unknown_support=True)
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(len(calls), 4)
        self.assertEqual([e['resume_phase'] for e in state['interventions']],
                         ['release', 'retreat', 'release', 'retreat'])

    def test_unknown_or_missing_body_evidence_cannot_pass(self):
        def decide(packet):
            decision = review(packet)
            decision['visible_evidence']['ambiguous'] = True
            return decision
        adapter, _, result, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(state['status'], 'checkpoint')
        self.assertNotIn('carry', [a['phase'] for a in adapter.actions])

    def test_old_or_forged_request_id_cannot_resume(self):
        def decide(packet):
            return dict(review(packet), request_id='wrong-id')
        _, _, _, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(state['status'], 'checkpoint')
        self.assertIn('hash mismatch', state['intervention_errors'][-1]['error'])

    def test_scene_change_during_reasoning_requires_new_review(self):
        adapter, _, _, state = self.run_case(unknown_lift=True, continuity=False)
        self.assertEqual(state['status'], 'checkpoint')
        self.assertNotIn('carry', [a['phase'] for a in adapter.actions])

    def test_stop_arriving_during_reasoning_is_final(self):
        adapter, _, _, state = self.run_case(unknown_lift=True, stop_during_review=True)
        self.assertEqual(state['status'], 'stopped')
        self.assertNotIn('carry', [a['phase'] for a in adapter.actions])

    def test_inspection_failure_never_repeats_on_restart(self):
        def decide(packet):
            return dict(review(packet), choice='inspect', inspection='inspection_lift', lift_m=.02)
        adapter, calls, _, state = self.run_case(decide, unknown_lift=True, inspect_failure=True)
        self.assertIn('inspection_pending', state)
        result = run_loop(self.path, adapter, reasoner=decide, clock=adapter.clock)
        self.assertEqual(len(adapter.inspections), 1)
        self.assertEqual(result['kind'], 'checkpoint')

    def test_inspection_lift_has_explicit_bound_and_native_audit(self):
        first = True
        def decide(packet):
            nonlocal first
            if first:
                first = False
                return dict(review(packet), choice='inspect', inspection='inspection_lift', lift_m=.02)
            return review(packet)
        adapter, _, result, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(result['kind'], 'complete')
        action = adapter.inspections[0]
        self.assertTrue(action['requires_native_preflight'])
        self.assertFalse(action['hardware_authorized'])
        self.assertEqual(action['parameters']['displacement_robot_m'], [0, 0, .02])
        self.assertTrue(action['parameters']['keep_gripper_aperture'])

    def test_unbounded_llm_move_never_dispatches(self):
        def decide(packet):
            return dict(review(packet), choice='inspect', inspection='inspection_lift', lift_m=10)
        adapter, _, _, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(adapter.inspections, [])
        self.assertEqual(state['status'], 'checkpoint')

    def test_reasoning_budget_bounds_repeated_inspection(self):
        def decide(packet):
            return dict(review(packet), choice='inspect', inspection='inspect_visible_body')
        adapter, calls, _, state = self.run_case(decide, budget=2, unknown_lift=True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(adapter.inspections), 2)
        self.assertEqual(state['intervention_errors'][-1]['error'], 'reasoning_budget_exhausted')

    def test_unknown_native_dispatch_never_calls_reasoner_to_guess_success(self):
        _, calls, _, state = self.run_case(throw_phase='lift')
        self.assertEqual(calls, [])
        self.assertEqual(state['status'], 'checkpoint')

    def test_stopped_state_cannot_be_downgraded_by_observer_failure_on_restart(self):
        adapter, _, _, state = self.run_case(unknown_lift=True, stop_during_review=True)
        self.assertEqual(state['status'], 'stopped')
        def fail(*args):
            raise RuntimeError('Must not observe or reason after final stop')
        adapter.observe = fail
        result = run_loop(self.path, adapter, reasoner=fail, clock=adapter.clock)
        self.assertEqual(result['kind'], 'stopped')
        self.assertEqual(json.loads(self.path.read_text())['status'], 'stopped')

    def test_same_review_frame_is_not_a_new_post_reasoning_capture(self):
        adapter = InspectableAdapter(self.tmp.name, unknown_lift=True)
        def stale(packet):
            obs = copy.deepcopy(packet['current_observation'])
            obs['review_continuity'] = {'request_id': packet['id'], 'scene_unchanged': True,
                'method': 'synthetic', 'evidence_frame_keys': obs['publication']['frame_keys']}
            return obs
        adapter.observe_after_review = stale
        result = run_loop(self.path, adapter, reasoner=review, clock=adapter.clock)
        state = json.loads(self.path.read_text())
        self.assertEqual(result['kind'], 'checkpoint')
        self.assertTrue(any('newer capture' in e.get('error', '') for e in state['intervention_errors']))
        self.assertNotIn('carry', [a['phase'] for a in adapter.actions])

    def test_inspection_pending_blocks_old_resolution_and_direct_review(self):
        from intervention import applicable
        from workflow import resolve
        def decide(packet):
            return dict(review(packet), choice='inspect', inspection='inspection_lift', lift_m=.02)
        adapter, _, _, state = self.run_case(decide, unknown_lift=True, inspect_failure=True)
        self.assertFalse(applicable(state))
        with self.assertRaisesRegex(ValueError, 'Outstanding intervention'):
            resolve(state, {'name': 'retry_perception', 'actor': 'test', 'reason': 'retry'},
                    adapter.observe(), now=adapter.clock())

    def test_contradictory_visual_claims_cannot_resume_carry(self):
        def decide(packet):
            result = review(packet)
            result['visible_evidence']['object_on_support'] = True
            return result
        adapter, _, _, state = self.run_case(decide, unknown_lift=True)
        self.assertEqual(state['status'], 'checkpoint')
        self.assertNotIn('carry', [a['phase'] for a in adapter.actions])

    def test_inspection_reconciles_durable_receipt_without_another_move(self):
        from intervention import reconcile_inspection
        def decide(packet):
            return dict(review(packet), choice='inspect', inspection='capture_alternate_view')
        adapter, _, _, state = self.run_case(decide, unknown_lift=True, inspect_failure=True)
        action = state['inspection_pending']
        # Simulate a journal recovered after the adapter call lost its response.
        receipt = {'action_id': action['id'], 'status': 'completed', 'hardware_actions': False}
        state = reconcile_inspection(state, receipt, adapter.observe(), now=adapter.clock())
        self.assertEqual(state['status'], 'checkpoint')
        self.assertNotIn('inspection_pending', state)
        atomic_json(self.path, state)
        result = run_loop(self.path, adapter, reasoner=review, clock=adapter.clock)
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(len(adapter.inspections), 1)

    def test_wrong_phase_packet_is_rejected_even_with_valid_request_digest(self):
        from intervention import build_request, check_response
        from workflow import digest
        adapter, _, _, state = self.run_case(lambda p: dict(review(p), choice='unresolved'),
                                             unknown_lift=True)
        packet = build_request(state, adapter.observe(), [], adapter.clock())
        packet['phase'] = 'verify_support'
        packet['id'] = digest({k: v for k, v in packet.items() if k != 'id'})
        with self.assertRaisesRegex(ValueError, 'phase changed'):
            check_response(state, packet, review(packet), adapter.observe_after_review(packet), adapter.clock())

    def test_missing_native_inspection_audit_blocks_any_review_reentry(self):
        from intervention import validate_inspection_receipt
        action = {'id': 'test', 'phase': 'inspection_lift', 'start_state_sha256': 'start'}
        with self.assertRaisesRegex(ValueError, 'audit incomplete'):
            validate_inspection_receipt(action, {'action_id': 'test', 'status': 'completed',
                                                'aperture_unchanged': True})

    def test_transient_scene_change_triggers_new_review_then_completes(self):
        adapter = InspectableAdapter(self.tmp.name, unknown_lift=True)
        original = adapter.observe_after_review
        seen = []
        def once_changed(packet):
            obs = original(packet)
            obs['review_continuity']['scene_unchanged'] = bool(seen)
            seen.append(packet['id'])
            return obs
        adapter.observe_after_review = once_changed
        result = run_loop(self.path, adapter, reasoner=review, max_reasoning_calls=4, clock=adapter.clock)
        state = json.loads(self.path.read_text())
        self.assertEqual(result['kind'], 'complete')
        self.assertEqual(state['llm_calls'], 3)
        self.assertNotEqual(seen[0], seen[1])


if __name__ == '__main__': unittest.main()
