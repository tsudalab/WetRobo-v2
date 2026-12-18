"""Synthetic offline state-machine tests, last checked 2026-10-13.

Fixture vectors/images are invented inputs, never measurements of the bench.
These tests certify transition behavior only, not visual perception or hardware.
"""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from workflow import (MOTION, advance, atomic_json, claim, digest, initialize,
                      resolve, run_loop, verify_files)


PROFILE = {"physical_arm": "fixture_arm", "owner": "fixture_owner",
           "required_cameras": ["fixture_camera"], "vertical_robot": [0, 0, 1],
           "frame_max_age_s": 2, "frame_max_skew_s": .1,
           "target_uncertainty_max_m": .003, "target_move_threshold_m": .005,
           "goal_tolerance_m": .01, "min_lift_m": .025,
           "motion_agreement_m": .01, "support_tolerance_m": .003,
           "safe_open_clearance_m": .04, "max_grasp_retries": 1, "max_replans": 2}
TASK = {"object_id": "fixture_object", "relative_delta_robot_m": [.05, 0, 0]}


class FixtureAdapter:
    """No hardware imports: deterministic observation-contract fixture."""

    def __init__(self, directory, *, fail_lifts=0, unknown_lift=False,
                 unknown_support=False, move_on_descent=False, throw_phase=None):
        self.directory = Path(directory)
        self.now = 1000.
        self.counter = 0
        self.actions = []
        self.receipts = {}
        self.fail_lifts = fail_lifts
        self.unknown_lift = unknown_lift
        self.unknown_support = unknown_support
        self.move_on_descent = move_on_descent
        self.throw_phase = throw_phase
        self.offset = 0.
        self.source = [1., 2., 0.]

    def clock(self):
        return self.now

    def observe(self, receipt=None):
        self.counter += 1; self.now += .1
        path = self.directory / f"synthetic-frame-{self.counter}.bin"
        path.write_bytes(f"SYNTHETIC TEST FRAME {self.counter}".encode())
        key = f"fixture_camera:{self.counter}"
        if receipt:
            receipt["result"]["evidence_frame_keys"] = [key]
            if receipt["result"].get("target"):
                receipt["result"]["target"]["evidence_frame_keys"] = [key]
            self.receipts[receipt["action_id"]] = copy.deepcopy(receipt)
        measured = {"q_rad": [0., 0., 0., 0., 0., 0.], "gripper_ratio": .3}
        obs = {"physical_arm": "fixture_arm", "lease": {"id": "fixture_lease",
                "owner": "fixture_owner", "valid_until_s": 2000},
                "calibration": {"status": "registered", "id": "fixture_calibration"},
                "scene_revision": "fixture_scene", "measured_state": measured,
                "measured_state_sha256": digest(measured), "frames": [{
                    "camera": "fixture_camera", "frame_id": str(self.counter),
                    "captured_at_s": self.now, "path": str(path), "usable": True,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}],
                "publication": {"available": True, "url": "http://fixture.invalid",
                                "frame_keys": [key]}, "receipt": receipt}
        if receipt and self.actions[-1]["phase"] in ("verify_support", "verify_release"):
            self.counter += 1; self.now += .01
            second = copy.deepcopy(obs["frames"][0])
            second["frame_id"] = str(self.counter)
            second["captured_at_s"] = self.now
            second["path"] = str(self.directory / f"synthetic-frame-{self.counter}.bin")
            Path(second["path"]).write_bytes(f"SYNTHETIC TEST FRAME {self.counter}".encode())
            second["sha256"] = hashlib.sha256(Path(second["path"]).read_bytes()).hexdigest()
            second_key = "fixture_camera:"+str(self.counter)
            obs["frames"].append(second)
            obs["publication"]["frame_keys"].append(second_key)
            receipt["result"]["evidence_frame_keys"].append(second_key)
        return obs

    def execute(self, action):
        self.actions.append(copy.deepcopy(action))
        phase = action["phase"]
        if phase == self.throw_phase:
            raise RuntimeError("Synthetic unknown outcome after dispatch")
        if phase == "descend" and self.move_on_descent:
            self.offset = .012; self.move_on_descent = False
        point = [self.source[0] + self.offset + (.048 if action["leg"] else 0),
                 self.source[1], self.source[2]]
        target = {"object_id": TASK["object_id"], "unique": True,
                  "position_robot_m": point, "uncertainty_m": .001, "on_support": True,
                  "evidence_frame_keys": ["assigned-by-observe"]}
        result = {"target": target, "at_hover": True, "grasp_alignment_verified": True,
                  "gripper_empty_visual": True, "gripper_open_verified": True,
                  "motion_ready": True, "exact_cad": True, "collision_audit_ok": True,
                  "plan_path": "synthetic-plan.json", "target_sha256": digest(action["parameters"]["target"]),
                  "aperture_settled": True, "jaw_rise_m": .04,
                  "payload_attached_visual": True, "at_destination_hover": True,
                  "bounded_descent_completed": True, "open_verified": True,
                  "lowest_finger_clearance_m": .05, "vertical_retreat_verified": True,
                  "method": "calibrated_visual_geometry", "object_id": TASK["object_id"],
                  "object_visible": True, "identity_unique": True, "object_rise_m": .04,
                  "uncertainty_m": .001, "support_gap_m": .04, "stable_frames": 3,
                  "over_intended_support": True, "position_robot_m": action["parameters"]["goal_robot_m"],
                  "object_remains_after_open": True}
        if phase == "verify_lift" and self.unknown_lift:
            result = {"gripper_ratio": .38, "aperture_settled": True, "jaw_rise_m": .04}
        elif phase == "verify_lift" and self.fail_lifts:
            self.fail_lifts -= 1
            result.update(object_on_original_support=True, gripper_empty_visual=True,
                          support_gap_m=.0005, object_rise_m=0)
        elif phase in ("verify_support", "verify_release"):
            result["support_gap_m"] = .0005
            if self.unknown_support:
                result = {"torque_event": True, "stalled": True, "jaw_rise_m": 0}
        audit = {k: True for k in ("native_guards_enforced", "own_lease_confirmed", "start_state_matched",
                 "current_calibration_confirmed", "workspace_ok", "path_ok", "articulated_sweep_ok")}
        audit.update(start_state_sha256=action["start_state_sha256"], evidence_paths=["synthetic-audit.json"])
        receipt = {"action_id": action["id"], "status": "completed", "result": result, "audit": audit}
        self.receipts[action["id"]] = copy.deepcopy(receipt)
        return receipt

    def reconcile(self, action):
        return self.receipts.get(action["id"])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "state.json"
        self.addCleanup(self.temp.cleanup)
        atomic_json(self.path, initialize(PROFILE, TASK))

    def run_fixture(self, **kwargs):
        adapter = FixtureAdapter(self.temp.name, **kwargs)
        result = run_loop(self.path, adapter, clock=adapter.clock)
        return adapter, result, json.loads(self.path.read_text())

    def test_full_roundtrip_has_no_llm_and_uses_original_measured_return_goal(self):
        adapter, result, state = self.run_fixture()
        self.assertEqual(result["kind"], "complete")
        self.assertEqual(len(state["completed_legs"]), 2)
        self.assertEqual(state["llm_calls"], 0)
        self.assertEqual(state["origin"], [1., 2., 0.])
        returns = [a for a in adapter.actions if a["leg"] == 1 and a["phase"] == "carry"]
        self.assertEqual(returns[0]["parameters"]["goal_robot_m"], [1., 2., 0.])
        # Return pickup was measured at +48 mm, not replayed from the +50 mm request.
        self.assertEqual(returns[0]["parameters"]["target"]["position_robot_m"], [1.048, 2., 0.])
        self.assertEqual([a["parameters"]["duration_s"] for a in adapter.actions if a["phase"] == "close"], [1., 1.])
        self.assertTrue(all(a["hardware_authorized"] is False for a in adapter.actions))
        self.assertTrue(all(a["requires_native_preflight"] for a in adapter.actions if a["phase"] in MOTION))

    def test_encoder_false_hold_never_reaches_carry(self):
        adapter, result, state = self.run_fixture(unknown_lift=True)
        self.assertEqual(result["reason"], "object_lift_unknown_encoder_is_not_proof")
        self.assertNotIn("carry", [a["phase"] for a in adapter.actions])
        self.assertEqual(state["completed_legs"], [])

    def test_visually_empty_grasp_lifts_before_open_then_relocalizes(self):
        adapter, result, state = self.run_fixture(fail_lifts=1)
        self.assertEqual(result["kind"], "complete")
        phases = [a["phase"] for a in adapter.actions]
        idx = phases.index("recover_clear")
        self.assertEqual(phases[idx:idx+4], ["recover_clear", "recover_open", "observe", "plan"])
        self.assertEqual(phases.count("close"), 3)
        self.assertEqual(state["llm_calls"], 0)

    def test_recovery_budget_prevents_infinite_retry(self):
        adapter, result, _ = self.run_fixture(fail_lifts=5)
        self.assertEqual(result["reason"], "empty_grasp_budget_exhausted")
        self.assertEqual([a["phase"] for a in adapter.actions].count("close"), 2)

    def test_target_displacement_near_surface_retracts_and_replans(self):
        adapter, result, state = self.run_fixture(move_on_descent=True)
        self.assertEqual(result["kind"], "complete")
        phases = [a["phase"] for a in adapter.actions]
        idx = phases.index("descend")
        self.assertEqual(phases[idx+1:idx+5], ["recover_clear", "recover_open", "observe", "plan"])
        self.assertEqual(state["replans"], 1)

    def test_stall_and_torque_alone_do_not_authorize_release(self):
        adapter, result, _ = self.run_fixture(unknown_support=True)
        self.assertEqual(result["reason"], "support_unknown_no_release")
        self.assertNotIn("release", [a["phase"] for a in adapter.actions])

    def test_dispatch_exception_records_unknown_and_never_retries(self):
        adapter, result, state = self.run_fixture(throw_phase="close")
        self.assertEqual(result["reason"], "dispatch_outcome_unknown_do_not_repeat")
        count = len(adapter.actions)
        again = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(again["kind"], "checkpoint")
        self.assertEqual(len(adapter.actions), count)
        self.assertEqual(state["pending"]["status"], "claimed")
        self.assertTrue(self.path.with_name("state.checkpoint.json").exists())

    def test_crash_after_claim_without_receipt_stops_before_any_dispatch(self):
        adapter = FixtureAdapter(self.temp.name)
        state, _ = advance(initialize(PROFILE, TASK), adapter.observe(), now=adapter.clock())
        state, _ = claim(state, state["pending"]["id"], now=adapter.clock())
        atomic_json(self.path, state)
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result["reason"], "dispatch_outcome_unknown_do_not_repeat")
        self.assertEqual(adapter.actions, [])

    def test_repeated_claim_does_not_issue_second_reservation(self):
        adapter = FixtureAdapter(self.temp.name)
        state, _ = advance(initialize(PROFILE, TASK), adapter.observe(), now=adapter.clock())
        action_id = state["pending"]["id"]
        state, _ = claim(state, action_id)
        state, result = claim(state, action_id)
        self.assertEqual(result["reason"], "dispatch_already_reserved_do_not_repeat")

    def test_stop_is_final_even_when_other_observation_fields_are_missing(self):
        state, result = advance(initialize(PROFILE, TASK), {"stop_requested": True}, now=1000)
        self.assertEqual(result["reason"], "operator_stop_is_final")
        adapter = FixtureAdapter(self.temp.name)
        later, _ = advance(state, adapter.observe(), now=adapter.clock())
        self.assertEqual(later["status"], "stopped")
        self.assertIsNone(later["pending"])

    def test_native_fault_is_terminal(self):
        state, result = advance(initialize(PROFILE, TASK), {"native_guard_fault": "tracking"}, now=1000)
        self.assertEqual(result["reason"], "native_guard_fault")
        self.assertEqual(state["status"], "stopped")

    def test_stale_camera_expired_lease_and_refused_calibration_fail_closed(self):
        for change, reason in (
            (lambda o: o["frames"][0].update(captured_at_s=900), "stale_or_future_frame"),
            (lambda o: o["lease"].update(valid_until_s=900), "own_live_lease_required"),
            (lambda o: o["calibration"].update(status="refused"), "accepted_calibration_required"),
            (lambda o: o["publication"].update(frame_keys=["old"]), "phone_evidence_not_current"),
            (lambda o: o["frames"][0].update(usable=False), "unusable_image"),
        ):
            with self.subTest(reason=reason):
                adapter = FixtureAdapter(self.temp.name)
                obs = adapter.observe(); change(obs)
                state, result = advance(initialize(PROFILE, TASK), obs, now=adapter.clock())
                self.assertEqual(result["reason"], reason)
                self.assertIsNone(state["pending"])

    def test_changed_measured_state_hash_is_rejected(self):
        adapter = FixtureAdapter(self.temp.name)
        obs = adapter.observe(); obs["measured_state"]["q_rad"][0] = .01
        _, result = advance(initialize(PROFILE, TASK), obs, now=adapter.clock())
        self.assertEqual(result["reason"], "measured_state_hash_mismatch")

    def test_missing_motion_audit_blocks_progress(self):
        class MissingAudit(FixtureAdapter):
            def execute(self, action):
                result = super().execute(action)
                if action["phase"] == "approach":
                    result["audit"]["native_guards_enforced"] = False
                return result
        adapter = MissingAudit(self.temp.name)
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result["reason"], "motion_audit_incomplete")
        self.assertNotIn("descend", [a["phase"] for a in adapter.actions])

    def test_modified_evidence_file_is_rejected(self):
        adapter = FixtureAdapter(self.temp.name)
        obs = adapter.observe()
        Path(obs["frames"][0]["path"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Missing/changed"):
            verify_files(obs)

    def test_budget_yield_resumes_prepared_action_without_replaying_completed_actions(self):
        adapter = FixtureAdapter(self.temp.name)
        result = run_loop(self.path, adapter, max_actions=3, clock=adapter.clock)
        self.assertEqual(result["kind"], "budget_yield")
        first_ids = [a["id"] for a in adapter.actions]
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result["kind"], "complete")
        all_ids = [a["id"] for a in adapter.actions]
        self.assertEqual(len(all_ids), len(set(all_ids)))
        self.assertEqual(all_ids[:3], first_ids)

    def test_nonhorizontal_task_and_nan_rejected(self):
        with self.assertRaises(ValueError):
            initialize(PROFILE, {**TASK, "relative_delta_robot_m": [0, 0, .05]})
        with self.assertRaises(ValueError):
            initialize({**PROFILE, "min_lift_m": float("nan")}, TASK)

    def test_retry_unknown_perception_keeps_verification_gate(self):
        adapter, result, state = self.run_fixture(unknown_lift=True)
        self.assertEqual(result["reason"], "object_lift_unknown_encoder_is_not_proof")
        resolution = {"name": "retry_perception", "actor": "fixture_reasoner",
                      "reason": "Take a fresh unoccluded view"}
        state, result = resolve(state, resolution, adapter.observe(), now=adapter.clock())
        self.assertEqual(result["action"]["phase"], "verify_lift")
        atomic_json(self.path, state)
        # Still-ambiguous replacement evidence cannot be promoted by the resolution.
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result["reason"], "object_lift_unknown_encoder_is_not_proof")
        self.assertNotIn("carry", [a["phase"] for a in adapter.actions])

    def test_motion_unknown_cannot_use_perception_retry_or_terminal_resolution(self):
        adapter, _, state = self.run_fixture(throw_phase="close")
        with self.assertRaisesRegex(ValueError, "non-motion"):
            resolve(state, {"name": "retry_perception", "actor": "fixture_reasoner", "reason": "retry"},
                    adapter.observe(), now=adapter.clock())
        stopped, _ = advance(initialize(PROFILE, TASK), {"stop_requested": True})
        with self.assertRaisesRegex(ValueError, "terminal stop"):
            resolve(stopped, {"name": "retry_perception", "actor": "fixture_reasoner", "reason": "retry"},
                    adapter.observe(), now=adapter.clock())

    def test_durable_completion_reconciles_unknown_dispatch_without_reexecution(self):
        adapter = FixtureAdapter(self.temp.name)
        state, _ = advance(initialize(PROFILE, TASK), adapter.observe(), now=adapter.clock())
        state, _ = claim(state, state["pending"]["id"], now=adapter.clock())
        receipt = adapter.execute(state["pending"])
        state, result = advance(state, adapter.observe(), now=adapter.clock())
        self.assertEqual(result["reason"], "dispatch_outcome_unknown_do_not_repeat")
        obs = adapter.observe(receipt)
        state, result = resolve(state, {"name": "reconcile_receipt", "actor": "fixture_adapter",
                               "reason": "Recovered durable receipt"}, obs, now=adapter.clock())
        self.assertEqual(result["action"]["phase"], "plan")
        self.assertEqual(len(adapter.actions), 1)

    def test_occupied_or_unopened_gripper_cannot_start_approach(self):
        class Occupied(FixtureAdapter):
            def execute(self, action):
                receipt = super().execute(action)
                if action['phase'] == 'observe':
                    receipt['result']['gripper_empty_visual'] = False
                return receipt
        adapter = Occupied(self.temp.name)
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result['kind'], 'checkpoint')
        self.assertEqual([a['phase'] for a in adapter.actions], ['observe'])

    def test_stability_count_cannot_substitute_for_second_actual_capture(self):
        class SingleCapture(FixtureAdapter):
            def observe(self, receipt=None):
                obs = super().observe(receipt)
                if receipt and self.actions[-1]['phase'] == 'verify_support':
                    obs['frames'] = obs['frames'][:1]
                    obs['publication']['frame_keys'] = obs['publication']['frame_keys'][:1]
                    receipt['result']['evidence_frame_keys'] = receipt['result']['evidence_frame_keys'][:1]
                return obs
        adapter = SingleCapture(self.temp.name)
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result['reason'], 'support_stability_needs_distinct_capture_times')
        self.assertNotIn('release', [a['phase'] for a in adapter.actions])

    def test_empty_booleans_without_metric_uncertainty_do_not_reopen(self):
        class UncertainEmpty(FixtureAdapter):
            def execute(self, action):
                receipt = super().execute(action)
                if action['phase'] == 'verify_lift':
                    receipt['result'].pop('uncertainty_m', None)
                return receipt
        adapter = UncertainEmpty(self.temp.name, fail_lifts=1)
        result = run_loop(self.path, adapter, clock=adapter.clock)
        self.assertEqual(result['reason'], 'object_lift_unknown_encoder_is_not_proof')
        self.assertNotIn('recover_open', [a['phase'] for a in adapter.actions])


if __name__ == "__main__":
    unittest.main()
