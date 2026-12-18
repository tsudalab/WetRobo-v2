"""Deterministic transfer/return coordinator; last checked offline 2026-10-13.

This file NEVER imports the hub or moves hardware. It advances measured JSON
observations into named adapter requests. A hardware adapter remains necessary;
an issued request is explicitly not motion authority. Normal transitions and a
bounded, visually proven empty-grasp recovery need no LLM. Ambiguous perception,
contact or uncertain dispatch produce a checkpoint instead of guessed success.

CLI state writes are atomic and locked. Claim before dispatch; never retry a
claimed action without its durable completion receipt. This is at-most-once
dispatch reservation, NOT a claim that distributed physical execution can be
made exactly once. A crash between reservation and completion remains unknown.
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import time
from typing import Protocol
import uuid


SCHEMA = "object-transfer-workflow-v1"
MOTION = {"approach", "descend", "close", "lift", "carry", "place", "release",
          "retreat", "recover_clear", "recover_open"}
NEXT = {"observe": "plan", "plan": "approach", "approach": "descend",
        "descend": "close", "close": "lift", "lift": "verify_lift",
        "verify_lift": "carry", "carry": "place", "place": "verify_support",
        "verify_support": "release", "release": "verify_release",
        "verify_release": "retreat", "recover_clear": "recover_open",
        "recover_open": "observe"}
ADAPTERS = {
    "observe": "molmo_er_grasp/prepare.py (+ instance_find.py)",
    "plan": "molmo_er_grasp/validate_pose.py (plan_pose + audit_sweep)",
    "approach": "hub.motion.Arm.move_to via a calibrated grasp adapter",
    "descend": "contact_seek/run.py",
    "close": "molmo_er_grasp/finish_grasp.py close",
    "lift": "molmo_er_grasp/finish_grasp.py retreat",
    "verify_lift": "MISSING: automatic object-vs-jaw visual motion verifier",
    "carry": "flask_cycles/translate.py",
    "place": "flask_cycles/place.py (same measured support only)",
    "verify_support": "MISSING: automatic support/goal agreement verifier",
    "release": "contact_seek/release_after_return.py",
    "verify_release": "MISSING: automatic object-remains-on-support verifier",
    "retreat": "molmo_er_grasp/finish_grasp.py retreat",
    "recover_clear": "molmo_er_grasp/finish_grasp.py retreat",
    "recover_open": "molmo_er_grasp/widen_measured_hover.py",
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def vector(value):
    return isinstance(value, list) and len(value) == 3 and all(finite(v) for v in value)


def distance(a, b):
    return math.sqrt(sum((x-y)**2 for x, y in zip(a, b)))


def initialize(profile, task):
    """Require a runtime/site profile; numerical policy bounds are not measurements."""
    required = ("physical_arm", "owner", "required_cameras", "vertical_robot",
                "frame_max_age_s", "frame_max_skew_s", "target_uncertainty_max_m",
                "target_move_threshold_m", "goal_tolerance_m", "min_lift_m",
                "motion_agreement_m", "support_tolerance_m", "safe_open_clearance_m",
                "max_grasp_retries", "max_replans")
    for key in required:
        if key not in profile:
            raise ValueError("Missing runtime/profile field: " + key)
    for key in required[4:12]:
        if not finite(profile[key]) or profile[key] <= 0:
            raise ValueError("Positive finite policy bound required: " + key)
    if not finite(profile["safe_open_clearance_m"]) or profile["safe_open_clearance_m"] <= 0:
        raise ValueError("Positive safe opening clearance required")
    for key in ("max_grasp_retries", "max_replans"):
        if type(profile[key]) is not int or not 0 <= profile[key] <= 10:
            raise ValueError("Bounded integer budget required: " + key)
    if (not vector(profile["vertical_robot"]) or
            abs(distance(profile["vertical_robot"], [0, 0, 0])-1) > .001):
        raise ValueError("Runtime vertical must be a unit vector")
    if (not profile["physical_arm"] or not profile["owner"] or
            not profile["required_cameras"] or
            len(set(profile["required_cameras"])) != len(profile["required_cameras"])):
        raise ValueError("Explicit arm, owner and unique required cameras are necessary")
    delta = task.get("relative_delta_robot_m")
    if not vector(delta) or distance(delta, [0, 0, 0]) <= 0:
        raise ValueError("Task needs a finite nonzero relative translation")
    if abs(sum(a*b for a, b in zip(delta, profile["vertical_robot"]))) > 1e-6:
        raise ValueError("This workflow version transfers on one support plane")
    if not task.get("object_id"):
        raise ValueError("Semantic object identity is required")
    return {"schema": SCHEMA, "run_id": str(uuid.uuid4()), "mode": "offline_adapter_requests",
            "profile": copy.deepcopy(profile), "task": copy.deepcopy(task), "phase": "observe",
            "leg": 0, "sequence": 0, "pending": None, "status": "running", "origin": None,
            "goal": None, "target": None, "calibration_id": None, "scene_revision": None,
            "lease_id": None, "used_frames": [], "last_capture_s": {}, "grasp_retries": 0,
            "replans": 0, "completed_legs": [], "history": [], "llm_calls": 0}


def checkpoint(state, reason, observation=None, *, terminal=False, reasoning=True):
    state["status"] = "stopped" if terminal else "checkpoint"
    state["checkpoint"] = {
        "reason": reason, "phase": state["phase"], "leg": state["leg"],
        "requires_reasoning": reasoning, "hardware_action": "none",
        "instruction": "Do not dispatch or replay an action. Preserve native hold/stop state.",
        "pending_action": copy.deepcopy(state["pending"]),
        "observation_sha256": digest(observation) if observation else None,
        "evidence": copy.deepcopy((observation or {}).get("frames", []))}
    return {"kind": "checkpoint", **state["checkpoint"]}


def evidence_error(state, obs, now):
    p = state["profile"]
    if obs.get("physical_arm") != p["physical_arm"]:
        return "physical_arm_mismatch"
    lease = obs.get("lease", {})
    if (not lease.get("id") or lease.get("owner") != p["owner"] or
            not finite(lease.get("valid_until_s")) or lease["valid_until_s"] <= now):
        return "own_live_lease_required"
    if state["lease_id"] and lease["id"] != state["lease_id"]:
        return "lease_changed_requires_reconciliation"
    calibration = obs.get("calibration", {})
    if calibration.get("status") != "registered" or not calibration.get("id"):
        return "accepted_calibration_required"
    if state["calibration_id"] and state["calibration_id"] != calibration["id"]:
        return "calibration_changed"
    if not obs.get("scene_revision"):
        return "scene_revision_required"
    if state["scene_revision"] and state["scene_revision"] != obs["scene_revision"]:
        return "scene_changed_replan_required"
    if not obs.get("measured_state") or not obs.get("measured_state_sha256"):
        return "measured_state_required"
    if digest(obs["measured_state"]) != obs["measured_state_sha256"]:
        return "measured_state_hash_mismatch"
    frames = obs.get("frames", [])
    if not isinstance(frames, list) or not frames:
        return "fresh_frames_required"
    frame_keys, cameras, times = [], [], []
    for frame in frames:
        if not isinstance(frame, dict):
            return "invalid_frame"
        camera = frame.get("camera")
        key = camera + ":" + frame.get("frame_id", "") if isinstance(camera, str) else ""
        stamp = frame.get("captured_at_s")
        sha = frame.get("sha256", "")
        if (not key or not frame.get("frame_id") or not finite(stamp) or
                not isinstance(sha, str) or len(sha) != 64 or
                any(c not in "0123456789abcdef" for c in sha) or not frame.get("path")):
            return "invalid_frame"
        if key in state["used_frames"] or key in frame_keys:
            return "reused_frame"
        if not 0 <= now-stamp <= p["frame_max_age_s"]:
            return "stale_or_future_frame"
        if stamp <= state["last_capture_s"].get(camera, -math.inf):
            return "non_monotonic_frame"
        if frame.get("usable") is not True:
            return "unusable_image"
        frame_keys.append(key); cameras.append(camera); times.append(stamp)
    if not set(p["required_cameras"]).issubset(cameras):
        return "required_camera_missing"
    if max(times)-min(times) > p["frame_max_skew_s"]:
        return "unsynchronized_images"
    publication = obs.get("publication", {})
    if (publication.get("available") is not True or not publication.get("url") or
            set(publication.get("frame_keys", [])) != set(frame_keys)):
        return "phone_evidence_not_current"
    return None


def target_error(state, target):
    if not isinstance(target, dict):
        return "target_missing"
    if (target.get("object_id") != state["task"]["object_id"] or target.get("unique") is not True or
            not vector(target.get("position_robot_m")) or not target.get("evidence_frame_keys")):
        return "target_identity_or_geometry_ambiguous"
    uncertainty = target.get("uncertainty_m")
    if (not finite(uncertainty) or uncertainty < 0 or
            uncertainty > state["profile"]["target_uncertainty_max_m"]):
        return "target_uncertainty_too_large"
    return None


def visual_result(state, result, kind):
    """Tri-state quantitative evidence; stable encoder width is deliberately ignored."""
    p = state["profile"]
    if (result.get("method") != "calibrated_visual_geometry" or
            result.get("object_id") != state["task"]["object_id"] or
            result.get("object_visible") is not True or result.get("identity_unique") is not True or
            not result.get("evidence_frame_keys")):
        return "unknown"
    if kind == "lift":
        if (result.get("object_on_original_support") is True and
                result.get("gripper_empty_visual") is True):
            gap, uncertainty = result.get("support_gap_m"), result.get("uncertainty_m")
            if (finite(gap) and finite(uncertainty) and uncertainty >= 0 and
                    abs(gap)+uncertainty <= p["support_tolerance_m"]):
                return "empty"
            return "unknown"
        fields = ("object_rise_m", "jaw_rise_m", "uncertainty_m", "support_gap_m")
        if not all(finite(result.get(k)) for k in fields) or result["uncertainty_m"] < 0:
            return "unknown"
        error = result["uncertainty_m"]
        if (result["object_rise_m"]-error >= p["min_lift_m"] and
                result["support_gap_m"]-error >= p["min_lift_m"] and
                abs(result["object_rise_m"]-result["jaw_rise_m"])+error <= p["motion_agreement_m"]):
            return "verified"
        return "unknown"
    fields = ("support_gap_m", "uncertainty_m", "stable_frames")
    if not all(finite(result.get(k)) for k in fields) or result["uncertainty_m"] < 0:
        return "unknown"
    if (not vector(result.get("position_robot_m")) or result["stable_frames"] < 2 or
            result.get("over_intended_support") is not True or
            abs(result["support_gap_m"])+result["uncertainty_m"] > p["support_tolerance_m"] or
            distance(result["position_robot_m"], state["goal"])+result["uncertainty_m"] > p["goal_tolerance_m"]):
        return "unknown"
    if kind == "release" and result.get("object_remains_after_open") is not True:
        return "unknown"
    return "verified"


def fresh_result_refs(obs, result):
    """Predicates must cite the exact fresh frames in this transition."""
    keys = {f["camera"]+":"+f["frame_id"] for f in obs["frames"]}
    refs = result.get("evidence_frame_keys", [])
    return bool(refs) and set(refs).issubset(keys)


def consume(state, obs, receipt):
    """Validate one completed primitive; no missing predicate silently passes."""
    action = state["pending"]
    phase = action["phase"]
    result = receipt.get("result", {})
    if not fresh_result_refs(obs, result):
        return "result_not_bound_to_fresh_frames"
    if phase in MOTION:
        audit = receipt.get("audit", {})
        required = ("native_guards_enforced", "own_lease_confirmed", "start_state_matched",
                    "current_calibration_confirmed", "workspace_ok", "path_ok", "articulated_sweep_ok")
        if any(audit.get(k) is not True for k in required):
            return "motion_audit_incomplete"
        if audit.get("start_state_sha256") != action["start_state_sha256"]:
            return "motion_start_changed"
        if not audit.get("evidence_paths"):
            return "motion_audit_artifacts_missing"
    if phase == "observe":
        target = result.get("target")
        error = target_error(state, target)
        if error:
            return error
        if not fresh_result_refs(obs, target):
            return "target_not_bound_to_fresh_frames"
        if (target.get("on_support") is not True or result.get("gripper_empty_visual") is not True or
                result.get("gripper_open_verified") is not True):
            return "start_requires_supported_target_and_visibly_empty_open_gripper"
        state["target"] = copy.deepcopy(target)
        if state["origin"] is None:
            state["origin"] = target["position_robot_m"][:]
        state["goal"] = ([a+b for a, b in zip(state["origin"], state["task"]["relative_delta_robot_m"])]
                         if state["leg"] == 0 else state["origin"][:])
    elif phase == "plan":
        if (result.get("motion_ready") is not True or result.get("exact_cad") is not True or
                result.get("collision_audit_ok") is not True or not result.get("plan_path") or
                result.get("target_sha256") != digest(state["target"])):
            return "grasp_plan_not_motion_ready"
        state["plan_path"] = result["plan_path"]
    elif phase in ("approach", "descend"):
        target = result.get("target")
        error = target_error(state, target)
        if error:
            return error
        if not fresh_result_refs(obs, target):
            return "target_not_bound_to_fresh_frames"
        if phase == "approach" and result.get("at_hover") is not True:
            return "approach_not_reached"
        shift = distance(target["position_robot_m"], state["target"]["position_robot_m"])
        if shift > state["profile"]["target_move_threshold_m"]:
            state["replans"] += 1
            if state["replans"] > state["profile"]["max_replans"]:
                return "target_keeps_moving"
            state["target"] = copy.deepcopy(target)
            state["phase"] = "recover_clear" if phase == "descend" else "plan"
            state["recovery_reason"] = "target_moved"
            return None
        if phase == "descend" and result.get("grasp_alignment_verified") is not True:
            return "grasp_alignment_unknown"
    elif phase == "close":
        if result.get("aperture_settled") is not True:
            return "closure_unsettled"
    elif phase == "lift":
        if not finite(result.get("jaw_rise_m")) or result["jaw_rise_m"] < state["profile"]["min_lift_m"]:
            return "lift_motion_not_reached"
    elif phase == "verify_lift":
        verdict = visual_result(state, result, "lift")
        if verdict == "empty":
            if state["grasp_retries"] >= state["profile"]["max_grasp_retries"]:
                return "empty_grasp_budget_exhausted"
            state["grasp_retries"] += 1
            state["recovery_reason"] = "visually_empty_grasp"
            state["phase"] = "recover_clear"
            return None
        if verdict != "verified":
            return "object_lift_unknown_encoder_is_not_proof"
    elif phase == "carry":
        if result.get("payload_attached_visual") is not True or result.get("at_destination_hover") is not True:
            return "carry_or_payload_unverified"
    elif phase == "place":
        # Even native 'contact' or stalled motion cannot skip verify_support.
        if result.get("bounded_descent_completed") is not True:
            return "placement_descent_unresolved"
    elif phase in ("verify_support", "verify_release"):
        kind = "support" if phase == "verify_support" else "release"
        reference_keys = set(result["evidence_frame_keys"])
        capture_times = {f["captured_at_s"] for f in obs["frames"]
                         if f["camera"]+":"+f["frame_id"] in reference_keys}
        if len(capture_times) < 2:
            return "support_stability_needs_distinct_capture_times"
        if visual_result(state, result, kind) != "verified":
            return "support_unknown_no_release" if kind == "support" else "released_object_unverified"
    elif phase in ("release", "recover_open"):
        if result.get("open_verified") is not True:
            return "opening_unverified"
    elif phase in ("retreat", "recover_clear"):
        clearance = result.get("lowest_finger_clearance_m")
        if (not finite(clearance) or clearance < state["profile"]["safe_open_clearance_m"] or
                result.get("vertical_retreat_verified") is not True):
            return "retreat_clearance_unverified"
        if phase == "retreat":
            state["completed_legs"].append({"leg": state["leg"], "goal": state["goal"][:],
                                            "receipt_id": receipt["action_id"]})
            if state["leg"] == 1:
                state["status"] = "complete"
                state["phase"] = "complete"
            else:
                state["leg"] = 1
                state["grasp_retries"] = 0
                state["phase"] = "observe"
            return None
    state["phase"] = NEXT[phase]
    return None


def request(state, obs):
    phase = state["phase"]
    state["sequence"] += 1
    parameters = {"object_id": state["task"]["object_id"], "goal_robot_m": state["goal"],
                  "target": copy.deepcopy(state["target"]), "vertical_robot": state["profile"]["vertical_robot"]}
    if phase == "close":
        parameters["duration_s"] = 1.0  # Explicit operator preference, not inferred measurement.
    if phase in ("lift", "recover_clear", "retreat"):
        parameters["minimum_clearance_m"] = state["profile"]["safe_open_clearance_m"]
    action = {"id": f'{state["run_id"]}:{state["sequence"]}', "phase": phase,
              "leg": state["leg"], "status": "prepared", "hardware_authorized": False,
              "adapter": ADAPTERS[phase], "parameters": parameters,
              "start_state_sha256": obs["measured_state_sha256"],
              "lease_id": state["lease_id"], "calibration_id": state["calibration_id"],
              "scene_revision": state["scene_revision"], "input_observation_sha256": digest(obs),
              "input_frames": copy.deepcopy(obs['frames']),
              "requires_native_preflight": phase in MOTION,
              "requires_llm": False}
    state["pending"] = action
    return {"kind": "adapter_request", "action": copy.deepcopy(action)}


def advance(state, observation, now=None):
    """Pure transition over copied state; persist returned state before using action."""
    state = copy.deepcopy(state)
    obs = copy.deepcopy(observation)
    now = time.time() if now is None else now
    if state["status"] != "running":
        return state, {"kind": state["status"], "checkpoint": state.get("checkpoint")}
    if obs.get("stop_requested") is True:
        return state, checkpoint(state, "operator_stop_is_final", obs, terminal=True, reasoning=False)
    if obs.get("native_guard_fault"):
        return state, checkpoint(state, "native_guard_fault", obs, terminal=True)
    error = evidence_error(state, obs, now)
    if error:
        return state, checkpoint(state, error, obs, reasoning=error != "own_live_lease_required")
    state["calibration_id"] = obs["calibration"]["id"]
    state["scene_revision"] = obs["scene_revision"]
    state["lease_id"] = obs["lease"]["id"]
    pending = state["pending"]
    receipt = obs.get("receipt")
    if pending:
        if pending["status"] == "prepared":
            if receipt:
                return state, checkpoint(state, "receipt_without_dispatch_reservation", obs)
            # No new action ID and no dispatch. The caller may claim this exact request.
            return state, {"kind": "awaiting_claim", "action": copy.deepcopy(pending)}
        if not receipt:
            return state, checkpoint(state, "dispatch_outcome_unknown_do_not_repeat", obs)
        if receipt.get("action_id") != pending["id"]:
            return state, checkpoint(state, "receipt_action_mismatch", obs)
        if receipt.get("status") != "completed":
            return state, checkpoint(state, "primitive_failed_or_uncertain", obs)
        if min(f["captured_at_s"] for f in obs["frames"]) < pending["claimed_at_s"]:
            return state, checkpoint(state, "receipt_images_predate_dispatch", obs)
        error = consume(state, obs, receipt)
        state["history"].append({"action": copy.deepcopy(pending), "receipt": copy.deepcopy(receipt),
                                 "frames": copy.deepcopy(obs["frames"]),
                                 "observation_sha256": digest(obs), "error": error})
        if error:
            return state, checkpoint(state, error, obs)
        state["pending"] = None
    elif receipt:
        return state, checkpoint(state, "unexpected_receipt", obs)
    for frame in obs["frames"]:
        state["used_frames"].append(frame["camera"]+":"+frame["frame_id"])
        state["last_capture_s"][frame["camera"]] = frame["captured_at_s"]
    if state["status"] == "complete":
        return state, {"kind": "complete", "completed_legs": state["completed_legs"],
                       "note": "Observation-contract completion; not hardware certification."}
    return state, request(state, obs)


def claim(state, action_id, now=None):
    """Reserve once before an external adapter dispatches; repeat claims fail closed."""
    state = copy.deepcopy(state)
    action = state.get("pending")
    if state["status"] != "running" or not action or action["id"] != action_id:
        raise ValueError("No matching running action")
    if action["status"] != "prepared":
        return state, checkpoint(state, "dispatch_already_reserved_do_not_repeat")
    action["status"] = "claimed"
    action["claimed_at_s"] = time.time() if now is None else now
    return state, {"kind": "reserved_offline_request", "action": copy.deepcopy(action),
                   "warning": "No hardware adapter is installed by this CLI; this is not motion authority."}


def resolve(state, resolution, observation, now=None):
    """Resume named reasoning checkpoints with new evidence; never waive a predicate.

    retry_perception reruns only a non-motion primitive. reconcile_receipt feeds
    a durable completion receipt through the SAME gates as normal execution.
    refresh_before_start reacquires a lease/calibration/scene only before any
    action was reserved. Stop/native-guard terminal states cannot be resolved.
    """
    state = copy.deepcopy(state)
    if state["status"] != "checkpoint":
        raise ValueError("Only a reasoning checkpoint can be resolved; terminal stop is final")
    if state.get('inspection_pending') or state.get('reasoning_pending'):
        raise ValueError('Outstanding intervention must be reconciled before resolution')
    name = resolution.get("name")
    if not resolution.get("reason") or not resolution.get("actor"):
        raise ValueError("Resolution requires a reason and actor for the audit trail")
    pending = state.get("pending")
    if name == "retry_perception":
        if not pending or pending["phase"] in MOTION:
            raise ValueError("Retry is limited to non-motion perception/planning/verifiers")
        if observation.get("receipt"):
            raise ValueError("Retry needs a fresh observation, not an old receipt")
        state["pending"] = None
        state["phase"] = pending["phase"]
    elif name == "reconcile_receipt":
        receipt = observation.get("receipt", {})
        if (not pending or pending["status"] != "claimed" or
                receipt.get("action_id") != pending["id"] or receipt.get("status") != "completed"):
            raise ValueError("A matching durably completed receipt is required; never infer one")
    elif name == "refresh_before_start":
        if pending or state["history"] or state["sequence"]:
            raise ValueError("Context can only be rebound before the first request")
        state["calibration_id"] = None
        state["lease_id"] = None
        state["scene_revision"] = None
    else:
        raise ValueError("Unknown resolution; choose retry_perception, reconcile_receipt or refresh_before_start")
    state.setdefault("resolutions", []).append({"resolution": copy.deepcopy(resolution),
                                               "checkpoint": state.pop("checkpoint")})
    state["status"] = "running"
    # Fresh evidence and every existing gate apply again. Resolution has no
    # special authority to call an unknown lift/support condition successful.
    return advance(state, observation, now=now)


def verify_files(observation):
    for frame in observation.get("frames", []):
        path = Path(frame["path"])
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != frame.get("sha256"):
            raise ValueError("Missing/changed evidence file: " + str(path))


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name+".tmp-"+str(uuid.uuid4()))
    try:
        with temporary.open("x") as stream:
            json.dump(value, stream, indent=2, allow_nan=False)
            stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


class Adapter(Protocol):
    """Site binding, intentionally absent from this offline experiment.

    observe publishes current frames and returns the envelope checked above;
    execute owns deterministic target/pose planning, native guarded motion and
    automatic measurement. It MUST perform fresh native preflight from measured
    q, calibration and own live lease. Returned requests never waive a guard.
    execute must durably record its receipt BEFORE returning. reconcile may only
    read that receipt; it must never execute, infer success from elapsed time, or
    replay. Native stop/lease/torque/tracking remain active during execute.
    """

    def observe(self, receipt: dict | None = None) -> dict: ...
    def execute(self, action: dict) -> dict: ...
    def reconcile(self, action: dict) -> dict | None: ...


def run_loop(state_path, adapter: Adapter, *, max_actions=100, clock=time.time,
             reasoner=None, max_reasoning_calls=3):
    """Own normal execution without LLM calls; return only on completion/checkpoint.

    A caller supplies a tested site adapter, never arbitrary shell commands.
    Restart with a claimed action first reconciles a durable receipt; missing
    evidence enters dispatch_outcome_unknown, so an uncertain move is not sent
    twice. The action budget yields after persisting the latest completed result.
    KeyboardInterrupt/SystemExit propagate: restart reconciliation remains
    mandatory and the native adapter owns physical cancellation/hold semantics.
    """
    if type(max_actions) is not int or max_actions < 1:
        raise ValueError("Positive action budget required")
    path = Path(state_path)
    with path.with_suffix(path.suffix+".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text())
        if state.get("schema") != SCHEMA:
            raise ValueError("Unsupported state schema")
        if state['status'] in ('stopped', 'complete'):
            return {'kind': state['status'], 'checkpoint': state.get('checkpoint')}
        started = clock()
        executed = 0
        receipt = None
        pending = state.get("pending")
        if pending and pending["status"] == "claimed":
            receipt = adapter.reconcile(copy.deepcopy(pending))
        while True:
            try:
                obs = adapter.observe(receipt)
                verify_files(obs)
                state, result = advance(state, obs, now=clock())
            except Exception as exc:
                result = checkpoint(state, "adapter_observation_failed", reasoning=True)
                state["checkpoint"]["error"] = f"{type(exc).__name__}: {exc}"
                result["error"] = state["checkpoint"]["error"]
            state.setdefault("timing", {})["latest_run_elapsed_s"] = max(0, clock()-started)
            atomic_json(path, state)
            if state["status"] != "running":
                if state.get("checkpoint"):
                    atomic_json(path.with_name(path.stem+".checkpoint.json"), state["checkpoint"])
                if reasoner is not None and state['status'] == 'checkpoint':
                    from intervention import handle_checkpoint
                    recovered = handle_checkpoint(state, adapter, reasoner, path,
                        now=clock, max_calls=max_reasoning_calls)
                    if recovered is not None:
                        state = recovered
                        receipt = None
                        continue
                    atomic_json(path.with_name(path.stem+'.checkpoint.json'), state['checkpoint'])
                    return {'kind': state['status'], **state['checkpoint']}
                return result
            if executed >= max_actions:
                return {"kind": "budget_yield", "actions_completed_this_run": executed,
                        "pending": state["pending"], "llm_calls": state["llm_calls"]}
            action_id = state["pending"]["id"]
            state, reserved = claim(state, action_id, now=clock())
            atomic_json(path, state)  # Reservation is durable BEFORE adapter execute.
            if reserved["kind"] == "checkpoint":
                return reserved
            action = reserved["action"]
            action_started = clock()
            try:
                receipt = adapter.execute(copy.deepcopy(action))
            except Exception as exc:
                # A failed function return cannot establish that no movement occurred.
                result = checkpoint(state, "dispatch_outcome_unknown_do_not_repeat")
                state["checkpoint"]["error"] = f"{type(exc).__name__}: {exc}"
                atomic_json(path, state)
                atomic_json(path.with_name(path.stem+".checkpoint.json"), state["checkpoint"])
                return result
            state.setdefault("primitive_elapsed_s", []).append({
                "action_id": action_id, "phase": action["phase"],
                "elapsed_s": max(0, clock()-action_started)})
            # Persist the receipt before acquiring post-action evidence. Reconcile
            # remains the adapter's source on restart and must return this same receipt.
            state["pending"]["returned_receipt"] = copy.deepcopy(receipt)
            atomic_json(path, state)
            executed += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--profile", type=Path, required=True)
    init.add_argument("--task", type=Path, required=True)
    step = sub.add_parser("advance")
    step.add_argument("--observation", type=Path, required=True)
    reserve = sub.add_parser("claim")
    reserve.add_argument("--action-id", required=True)
    resolution = sub.add_parser("resolve")
    resolution.add_argument("--resolution", type=Path, required=True)
    resolution.add_argument("--observation", type=Path, required=True)
    for command in (init, step, reserve, resolution):
        command.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    args.state.parent.mkdir(parents=True, exist_ok=True)
    # Readers/mutators in this CLI serialize on the same stable lock inode.
    with args.state.with_suffix(args.state.suffix+".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "init":
            if args.state.exists():
                raise ValueError("Refusing to overwrite an existing run")
            state = initialize(json.loads(args.profile.read_text()), json.loads(args.task.read_text()))
            result = {"kind": "initialized", "run_id": state["run_id"], "mode": state["mode"]}
        else:
            state = json.loads(args.state.read_text())
            if state.get("schema") != SCHEMA:
                raise ValueError("Unsupported state schema")
            if args.command == "claim":
                state, result = claim(state, args.action_id)
            else:
                observation = json.loads(args.observation.read_text())
                verify_files(observation)
                if args.command == "resolve":
                    state, result = resolve(state, json.loads(args.resolution.read_text()), observation)
                else:
                    state, result = advance(state, observation)
        atomic_json(args.state, state)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
