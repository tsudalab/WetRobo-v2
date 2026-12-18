"""SO101 adaptation of Piper's pure per-finger contact review.

Source: ../wetrobo-jev/skills/review-grasp-contact/scripts/contact_review.py
The caller supplies honest image interpretation; this is not a vision detector.
Adds measured-pose binding. Never sends hardware commands.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path


def evaluate(view, judgment, current_state, *, camera="wrist", now_s,
             max_age_s=120, pose_tolerance_deg=1, aperture_tolerance_percent=1):
    reasons = []
    image = view.get("images", {}).get(camera, {})
    frame_s = image.get("received_unix_s")
    if (isinstance(frame_s, bool) or not isinstance(frame_s, (int, float))
            or not math.isfinite(frame_s) or not 0 <= now_s - frame_s <= max_age_s):
        reasons.append("stale_or_missing_frame")
    path = Path(image.get("path", ""))
    expected_hash = view.get("image_sha256", {}).get(camera)
    if not path.is_file() or not expected_hash or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
        reasons.append("image_binding_failed")
    before = view.get("state", {}).get("position", {})
    after = current_state.get("position", {})
    for name in ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"):
        a, b = before.get(name), after.get(name)
        tolerance = aperture_tolerance_percent if name == "gripper" else pose_tolerance_deg
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in (a, b)):
            reasons.append("missing_pose:" + name)
        elif abs(a - b) > tolerance:
            reasons.append("pose_changed:" + name)
    if current_state.get("stopped") is not False or current_state.get("active_job") is not None:
        reasons.append("stopped_or_busy")
    placements = []
    for name in ("left", "right"):
        finger = judgment.get("fingers", {}).get(name, {})
        placements.append(finger.get("placement", "unknown"))
        if not isinstance(finger.get("evidence"), str) or not finger["evidence"].strip():
            reasons.append(name + "_evidence_missing")
    if placements != ["beside_target", "beside_target"]:
        reasons.append("opposing_finger_geometry_unknown")
    for field in ("target_in_gap", "opposing_sides", "bounded_trial_justified"):
        if judgment.get(field) is not True:
            reasons.append(field + "_not_established")
    if judgment.get("target_moved") is not False:
        reasons.append("target_moved_or_unknown")
    if not isinstance(judgment.get("depth_limitations"), str) or not judgment["depth_limitations"].strip():
        reasons.append("depth_uncertainty_not_recorded")
    recovery = None
    if "on_top_or_rim" in placements:
        recovery = "lift_clear_then_relocalize"
    elif judgment.get("target_moved") is True:
        recovery = "relocalize"
    return {
        "closure_candidate": not reasons, "grasp_confirmed": False,
        "reasons": reasons, "recovery": recovery,
        "image_path": str(path), "image_sha256": expected_hash, "frame_s": frame_s,
        "interpretation": judgment,
        "scope": "Explicit image judgment, not automatic contact sensing or measured depth.",
    }
