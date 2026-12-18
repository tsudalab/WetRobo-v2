# Fixture entry on another robot

The public API is `reviewed_vertical_move.approach_fixture`. Its implementation
in `cap/cap_rotation/fixture_entry.py` composes existing APIs. It does not
acquire an arm, calibrate a camera, move to home, grasp an object or place a load.
The current task is an **empty gripper above a fixture's centre**.

For subsequent visits after a verified success, use `register_fixture_success`
and `approach_fixture(reference=...)`; see the
[successful-reference fast path](../../reach-reviewed-fixture-pose/references/fast-reference.md).
This skips reconstruction/LLM selection when fresh fixture and overhead matches
support reuse. The code transfers; saved Cartesian references stay local.

## Fast start

1. Use the destination hub's hardware registration: its arm profile, measured
   vertical, gripper mounting/geometry, native driver, and accepted calibration.
   Follow that workspace's empirical-image-calibration prerequisite. The library
   never substitutes a guessed camera transform.
2. Reconstruct the fixture **in this lab** using `reconstruct_object`; give this
   API its pipeline receipt. Alternatively pass `reconstruction_options` and it
   calls the same reconstruction API first. A model in another robot's frame is
   not a portable target. The horizontal support part must have
   `plane_height_m` in the model's measured level frame.
3. Call `mode='observe'` to capture all cameras, select a usable camera and
   support/opening boundaries, intersect their rays with the model plane, and
   inspect the marked result. The visual reasoner checks its computed marker,
   corrects a bad selection, and remeasures the **same retained exposure**.
4. Use `mode='plan'` for the native route and whole-tool height description.
   It neither loads nor renews a lease. `mode='execute'` uses an existing own
   lease and the same public executor. The endpoint and captured images are
   evidence; neither a returned path nor a model box certifies collision freedom.
5. For withdrawal, call `retreat_fixture` with this attempt's receipt and a
   **current** scene review. It measures the current jaw, proposes horizontal
   withdrawal toward the measured entrance, then an explicitly requested rise.
   Choose/review the entrance outside overhead fixtures; a start point alone
   does not establish an unobstructed route.

```python
from reviewed_vertical_move import approach_fixture, retreat_fixture

result = approach_fixture(
    hub_root=hub_root, arm=arm_name, output=new_attempt_directory,
    target=task_description, model=local_reconstruction_receipt,
    offset_m=requested_jaw_height_above_surface,
    duration_s=requested_duration, mode="plan",
)

# After a reviewed entry, with new observation evidence:
retreat = retreat_fixture(
    entry_receipt=result["receipt"], hub_root=hub_root, arm=arm_name,
    output=new_retreat_directory, duration_s=requested_duration,
    lift_m=requested_rise_after_exit, scene_review=current_exit_review,
    execute=False,
)
```

The helper also has a CLI; `--help` lists the same arguments:

```bash
python cap/cap_rotation/fixture_entry.py \
  --hub-root "$HUB_ROOT" --arm "$ARM_NAME" \
  --target "$TASK_DESCRIPTION" --model "$LOCAL_SCENE_RECEIPT" \
  --offset-m "$JAW_OFFSET_M" --duration-s "$MOVE_DURATION_S" \
  --mode observe --output "$NEW_ATTEMPT_DIRECTORY"
```

No dimensions shown here are task defaults. `offset_m` is a desired offset, not
a measured clearance. `keep_level=True` uses the profile's
`pose_preserve_joints` and native jaw target; it does not assume a sixth joint.
`keep_level=False` preserves the measured full tool orientation. An optional
`tool_axis` is passed to the existing planner for a deliberate pointing change.
The API does not search automatically over all possible entry routes/orientations.

A model manifest can travel within a package using relative paths:

```json
{
  "completion": "corrected/completion.json",
  "scene_report": "report.json"
}
```

Moving that directory preserves references. Moving it to a different physical
bench still requires reconstruction/registration there.

## What is automatic

- Current arm/aperture feedback, hardware vertical and profile-held joints.
- Camera choice from the current manifest, including native calibration status.
  A refused depth camera can help with RGB interpretation, not metric conversion.
- Surface/opening identification and current normalized boundary points.
- Metric midpoint or polygon centroid **after projection onto the plane**.
  Pixel averaging under perspective would give a different target.
- Annotated selection review and corrections, with hashes, timestamps and each
  reasoning result retained. The same 3D point is reprojected into all accepted
  cameras for cross-view review. Archived SAM pixels/camera names are excluded
  from the new selection prompt. `max_selection_rounds` controls deliberation only.
- Current-jaw translation, existing native planning/execution, final snapshots,
  own-lease renewal after actual motion, and unknown-outcome preservation.
- Housing/finger height bounds at current and native planned poses. Native
  path-check policy remains the hub's; these descriptions add no motion gate.

The selection review can still be wrong. `needs_selection_review` preserves the
evidence when it cannot resolve the target; it is not a successful measurement.
Likewise, `needs_image_review` after execution is not verified arrival, support,
release or collision-free motion. The returned images must establish the task's
end state. No contact-placement success is inferred.

## Hardware boundary

`backend=` accepts an adapter with these methods. The default `HubFixtureBackend`
calls native hub APIs; it does not implement a second controller.

| Method | Contract |
|---|---|
| `runtime()` | Current `arm`, `profile`, `state`, measured `up_robot`, `geometry.jaw_point_m`, `measured_at_s`, `missing_motion_apis`; errors stay explicit. |
| `capture_measure(**kwargs)` | Existing `capture_and_measure` contract, including selector and annotated measurement reviewer; expose source frames and verdicts. |
| `manifest(capture)` | Existing `image_manifest` result: actual images, sizes, hashes, timestamps and native metric authority. |
| `describe(specification, **kwargs)` | Whole-tool model description; failures remain description errors, not another motion guard. |
| `project(measured, captured, output)` | Optional cross-view projection using current native camera authority and the retained frames; unavailable projections remain explicit. |
| `move(**kwargs)` | Existing `reviewed_vertical_move` contract: public Cartesian waypoints, native lease/stop/guard handling, status, images, motion and uncertainty fields. |

For a custom tool, `HubFixtureBackend(..., geometry_provider=provider)` lets the
same description code consume the correct registered shape. The provider takes
`(arm, plan=None, opening_ratio=None)` and returns:

```python
{
    "source": "registered hardware mesh provenance",
    "opening_ratio": measured_or_requested_ratio,
    "scope": "which tool/arm surfaces are actually included",
    "poses": [
        {"pose": pose_name, "vertices_robot_m": vertices_at_this_pose},
    ],
}
```

Vertices are in the current robot frame. A provider can include upstream links;
the default stock Piper provider includes wrist link6, housing and both fingers.
Another driver/replacement tool is never silently assigned that stock mesh.
`describe_tool_vertices` is pure geometry, independent of joint count, world-up,
camera name, or gripper shape. Reported vertical differences and signed XY box
separations are **not nearest-surface distances**; gaps between trajectory knots,
hidden surfaces and unprovided geometry are not certified.

At the time of this implementation the native SO101 adapter exposes Cartesian
`move_to`/`move_by` but lacks `plan_path`/`move_path` and this workflow's jaw/mount
geometry. The observation stages remain usable; motion returns
`hardware_api_unavailable`. Implement the missing native hardware interfaces
there, or supply a tested backend; do not replay Piper joints or use raw servo
commands. No physical SO101 fixture-entry claim is made.

## Results and verification

One `report.json` retains runtime readings, model provenance, exact image
selection/reviews, measured target, relative delta, tool-height descriptions,
native move report, final image links and errors. An exception after dispatch
sets `motion_outcome_unknown`; there is no automatic motion retry. A new call
captures again instead of inheriting pixels, coordinates or decisions.

Offline tests cover different joint counts and held-joint sets, rotated gravity,
renamed cameras, changed jaw feedback during reasoning, custom meshes and jaw
offsets, negative headroom descriptions, missing driver APIs, failure receipts,
same-exposure selection repair and horizontal-then-up retreat. These are
software/adapter tests, not measured performance on those robots.

Run the tests without an arm:

```bash
python -m pytest -q cap/cap_rotation/test_fixture_entry.py \
  carry/bottle_to_front/test_height_point.py \
  microscope/microscope_free_space/test_model_scene.py
```

The original lower-layer entry/retreat was physically verified on this Piper.
Qualification of this new automatic selection composition and timing belongs
in [validation.md](validation.md); another lab must verify its own physical run.

## Transfer package

Use the hub's existing exporter, not a copied runtime or arm configuration. The
fixture-entry bundle contains this skill, the reconstruction/alignment skills,
the imported source dependencies and focused tests. It requires an installed
destination hub with its hardware drivers and Python dependencies (NumPy,
SciPy, Pillow and OpenCV). Optional reconstruction also requires that skill's
semantic-scene source checkout; the model API receives its location explicitly.
The default visual reasoner uses the destination hub's configured read-only
Claude client; Python callers can supply their own `reasoner` callable.

```bash
python "$HUB_ROOT/hub/export_package.py" check "$BUNDLE"
python "$HUB_ROOT/hub/export_package.py" install "$BUNDLE" --into "$DESTINATION/skills"
```

From the destination directory:

```bash
python -m pytest -q cap/cap_rotation/test_fixture_entry.py \
  carry/bottle_to_front/test_height_point.py
python cap/cap_rotation/fixture_entry.py --help
```

The manifest records exact file hashes and source commits. Arm profiles, camera
calibration, credentials, model coordinates and trial captures are not bundled.
This is a supervised qualification bundle; new execution branches have not been
promoted as physically proven workflows.
