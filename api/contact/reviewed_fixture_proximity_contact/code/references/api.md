# API contract

The pure Python API takes a public `Arm` supplied by the caller. `review` describes
current observations and planning, not automatic perception. Bind it to the run's
images and measured pose in the caller's receipt.

```python
from contact_policy import decide_contact_motion, move_with_contact_monitor

# Values come from this run's observation, plan and runtime profile.
review = {
    "authorization_source": operator_policy_reference,
    "fresh_evidence": fresh_image_and_scene,
    "pose_matches": current_pose_matches_plan,
    "valid_pose": plan_valid,
    "inside_workspace": whole_path_in_workspace,
    "guards_available": public_guards_ready,
    "distance_m": planned_distance,
    "max_distance_m": reviewed_trial_bound,
    "geometry_reasons": geometry_reasons,
    "blockers": reviewed_contact_objects,
    "target_displaced": target_changed,
    "load_event": False,
    "guard_fault": False,
    "stop_requested": False,
}
decision = decide_contact_motion(review)  # no robot calls
if decision["action"] == "proceed_with_load_monitor":
    receipt = move_with_contact_monitor(
        arm, delta_m=planned_delta, tool_axis=planned_axis, review=review)
    # Save receipt and a fresh settled image; inspect before the next primitive.
```

`reviewed_contact_objects` covers every relevant geometric blocker. Each entry is
`{"object_id": current_identity, "kind": "large_fixed_fixture" | "grasp_target",
"reviewed": True}`. Never relabel an unrelated object just to pass the decision.
Self points require actual robot-part review.

`geometry_reasons` permits `proximity` and `tool_obstacle_clearance` for reviewed
contacts. Other reasons stop motion. Lease and all public guards remain enforced
by `Arm`; `guards_available` never disables or substitutes for them.

The execution API rejects changed displacement, calls public `move_by` once,
and holds even on failure. A load/tracking exception is retained in `error` and
routes to `inspect_stop`; completion routes to `capture_and_review`. Neither
result claims a grasp or stable support. No fixed pixels, camera rotation,
gains, force threshold or joint angle is included in this portable API.
