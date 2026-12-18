# Register once, return quickly

The first approach still uses current images and model-based planning. After an
actual successful arrival, call the registration API with its existing receipt
and image review. Plan-only results and native contact/unknown outcomes cannot
be registered as successful arrivals.

```python
from reviewed_vertical_move import register_fixture_success, approach_fixture

reference = register_fixture_success(
    hub_root=hub_root, arm=arm_name, target=task_description,
    receipt=successful_entry_receipt, review=success_review,
    output=local_reference_directory,
    camera_patches=reviewed_fixture_and_overhead_patches,
    large_shift_fraction=task_large_shift_fraction,
    fixture_model=current_fixture_model_spec,
)

result = approach_fixture(
    hub_root=hub_root, arm=arm_name, target=task_description,
    reference=reference["receipt"], output=new_attempt_directory,
    offset_m=requested_jaw_height, duration_s=requested_duration, mode="plan",
    reconstruction_options=local_reconstruction_options,
)
```

The `reference` branch preserves the registered successful offset and orientation;
`offset_m`, `keep_level`, and `tool_axis` describe the ordinary fallback, not a
modification of the cached goal. Use a separate reference for a different task
goal. Choose `mode="execute"` on an authorized own lease to dispatch; it does not
acquire a lease, reset, home or grip. `mode="observe"` only compares the scene.

`success_review` contains `kind="success"`, `payload_state="empty"`, a concrete
`note`, and `views` equal to the exact post-motion capture report. A returned
`needs_image_review` alone is not success. The registration copies the required
images and intrinsics locally so the original capture can be archived. Historical
FK uses the current matching hardware configuration: if the hardware changed
since the episode, register a new physical success instead.

`camera_patches` is a mapping such as:

```json
{
  "LOCAL_CAMERA": [
    {"name": "support", "box": [0.2, 0.4, 0.4, 0.6]},
    {"name": "overhead", "box": [0.5, 0.1, 0.7, 0.3]}
  ]
}
```

Those example boxes are schematic, not defaults. Select visible distinct parts
of the actual fixture in the **upright** recorded view. Include the stage/support,
upper structure and relevant side constraints; avoid movable robot links or
shadows. Multiple viewpoints help expose depth-direction or isolated part motion.
Templates do not measure a metric six-axis fixture displacement or certify the
unobserved path. For tagged fixtures the native object-displacement API remains
the more direct measurement source; the backend boundary can supply its result.

The fractions are routing hypotheses chosen for the local task. For example,
`large_shift_fraction=.02` means14.4px in a720px-short-side image and9.6px in a480px
image, **not** a measured millimetre allowance. The implementation retains every
patch score and shift, camera-intrinsic drift and matching image. Camera, site,
arm profile, tool/aperture or payload changes use the remeasurement route rather
than adding an actuator guard. The API remains empty-hand-only.

`reconstruction_options` configures automatic fallback through the existing scene
pipeline. Any old `capture` is removed so this branch captures the current scene;
its new model then supplies the centre calculation. A custom `fallback(context)`
can use another current-geometry workflow and returns its full receipt. With only
an old `model`, the API returns `needs_remeasurement` and the evidence instead of
pretending the model moved with the fixture.

A native plan always starts at current feedback. Registered entrance and final
Cartesian poses are passed together to one native path; orientations include roll.
Interior knots of the completed native plan are retained as Cartesian poses and
explicitly labelled planned hypotheses, not measured intermediate positions.
This keeps the reviewed route shape rather than replacing it with an endpoint
chord. No historical joint targets are sent. The existing whole-tool height description
and site path-check policy still apply. One dispatch does not mean the controller
uses one interpolation segment, nor does a good endpoint prove the path from a
different start is clear. Planned pose samples and unknown geometry remain in
the receipt. No automatic retry follows a dispatched contact or lost reply.

CLI equivalents accept the same function arguments as JSON:

```bash
python skills/reach-reviewed-fixture-pose/scripts/reach_reference.py register --spec registration.json
python skills/reach-reviewed-fixture-pose/scripts/reach_reference.py cached --spec return-attempt.json
```

The `cached` CLI exposes the quick branch alone. Use `approach_fixture` with
`reconstruction_options` for automatic ordinary-path fallback. References and
site measurements belong in the destination lab; transferable packages contain
code and tests, not source-lab coordinates or calibration files.

## Native dependency and qualification

The native `Arm.plan_path` / `move_path` need the optional `tool_rotations`
argument, which forwards each Cartesian knot's full rotation to the existing
`hub.pointing.solve_position_axis(rotation=...)`. The incremental
[native patch](tool-rotations.patch.txt) is included for hubs with the matching
base implementation; inspect/apply it in that hub's normal code workflow. It is
not automatically applied by the skill or exporter. A driver without this
capability reports it and selects the ordinary route. The patch adds no motor,
lease, stop or contact implementation. Tests are in
`experiments/cartesian_path/test_cartesian_path.py` and
`test_move_path_capture.py`; the isolated package tests mock the hardware.

Final live read-only trial:6.35s for current runtime, all-camera capture, six
patch comparisons, native18-knot planning, and whole-tool model description.
The two-knot prototype took3.26s but is superseded by retaining the successful
route's intermediate shape. Neither time includes physical movement. The final
plan was valid and used the site's native `path_check=off` policy; `ok/skipped`
was not an executed collision check. No fast-return execution or other-robot
physical qualification was performed in this software task.
