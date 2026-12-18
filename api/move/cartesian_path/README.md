# Cartesian routes through the existing hub executor

`hub.patch` extends `Arm.plan_path` / `Arm.move_path` and the native executor's
minimum-jerk sampler. It is the diff applied in the hub checkout for the tests
and live runs below. It adds no separate controller, gains, or limits. Existing
single-target callers retain their sampler output and executor cleanup.

The reusable task entry is the existing
`carry/bottle_to_front/move_reviewed.py::move_path_and_capture`:

```sh
python carry/bottle_to_front/move_reviewed.py --hub-root HUB \
  --arm ARM --camera CAMERA --waypoint-deltas CURRENT_DELTAS.json \
  --duration-s SECONDS --motion-phase payload --authorization 'current review' \
  --output NEW_RUN --execute
```

Omit `--execute` to plan. Deltas are relative to the measured current flange.
The arm and gripper state, pointing direction and own lease come from runtime
APIs. `check_path` follows site policy. Between Cartesian knots the executor
interpolates in joint space; straight Cartesian path checks do not prove the
entire carried-object clearance. Inspect the actual route and returned views.
The native attachment monitor only detects aperture change, not every slip.
Contact stops and backs off via the native executor; this wrapper does not
resume later knots or open the gripper.

The existing `table_approach.py --path-duration-s SECONDS` also composes this
adapter, measuring the table plane now, translating at current height, then
descending to an explicitly supplied jaw-height hypothesis. Neither an IK
result, that height, nor a load event establishes object support.

Reuse audit: catalog search returned `check_path`, `carry-reviewed-payload`,
`reach-reviewed-fixture-pose`, and reviewed single-waypoint moves. The former
checks geometry; the latter compose recorded fixture/individual goal workflows.
This extends their public motion layer and existing adapter with multiple knots
and a single native bring-up/settle. Contact review and empty retreat are left
to their existing APIs. Camera capture calls `hub.multiview.snapshot_all`.

Live evidence, 2026-10-24:

- `microscope_to_table_20261024/path429`: two-point loaded carry, grip 0.52
  unchanged; no contact fault; measured endpoint residual 2.64 mm. Public move
  8.506 s, complete adapter with images 11.047 s. Images show flask retained.
- `table433`: current measured table approach, two-point loaded route; endpoint
  residual 1.69 mm; grip 0.52. Public move 10.385 s, adapter 11.648 s, including
  table measurement and initial views 14.378 s. Placement was not completed.
- Subsequent `contact434`, using the existing signed-load descent, stopped after
  about 83 mm. The bottom was near the rear edge/cable; no release or support
  claim was made. This is a placement limitation, not proof of a transfer cycle.

No complete removal/return under 10 seconds or cross-bench replay is established.

## Full orientation objective, 2026-10-25

`Arm.plan_path` and `Arm.move_path` now accept `preserve_rotation=True`.
The existing `move_reviewed.py` path adapter exposes `--preserve-rotation`.
It measures the current full site rotation and passes it into the existing
`hub.pointing.solve_position_axis` solver as an explicit rotation objective.
Only runtime driven joints participate; ordinary axis-only calls still retain
measured q6. This addresses body attitude changes observed during `body635`,
where preserving only pointing did not preserve the flask's face orientation.
No controller, gain, lease rule, contact behavior or new motion gate is added.
For full-rotation paths, plan validity uses the existing position criterion and
selects the nearest position-valid branch; angular residuals remain reported.
Ordinary axis-only calls retain their position/axis verdict. This fixes trial717:
the prior selector discarded a local solution with0.595mm position residual and
5.49degree angular error, then chose a4.27rad distant wrist branch. That physical
trial stopped at joint6 torque6.704Nm, with38.75degree measured rotation error.
The correction removes that angular rejection in full-rotation mode; it adds no
motion bound and does not claim exact orientation. A regression test exercises
the nearby imperfect and distant exact alternatives. Joint-space interpolation can still rotate
between knots, and the observed endpoint residual is not a physical payload
support or attachment certificate.

Actual empty-gripper test `body642_rotation_up`, following fresh all-camera
review and read-only `body641_rotation_preview`, requested50mm upward with
1.5s trajectory duration. Native movement took6.476s; movement plus camera
evidence took9.124s. Endpoint position residual1.548mm, full rotation error
0.825degrees computed from measured joints. All three images showed the empty
hand higher with similar orientation and the tabletop flask unchanged:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792866571529060411.png
The event-only continuation recorded a null event with this actual review.
Loaded carrying and the ten-second transfer remain unverified; this addition
has not been promoted on the basis of the empty test.
Native sampler, contact/fault cleanup, relative-state orchestration and failure
receipt tests run without an arm:

```sh
python -m pytest -q move/cartesian_path \
  cap/cap_rotation/test_table_approach.py
```

Apply the patch to a matching hub checkout before those tests. For a new bench,
read its calibration, camera and arm facts; measure the current object and route,
plan without execution, then inspect a loaded physical trial. Recorded run
coordinates and image selections are evidence only, never API defaults.

## Observed event composition

The same `move_reviewed.py` now provides `move_capture_and_mark_event`.
The path entry also accepts `tool_axis` (`--tool-axis X Y Z`) to forward an
explicit reviewed pointing direction to the existing public planner/executor.
Omitting it retains the measured direction. No model bounds or guards change.

Live `microscope_to_table_20261024/recovery451` used this exact composition for
an empty upward withdrawal with a small pointing correction. All three returned
images showed empty fingers clear of the table and the flasks still supported;
the event-only continuation recorded that actual observation without another
move. Endpoint residual was0.5543mm, native movement6.8685s, movement/capture
adapter9.3043s. Human/model review and later event recording are additional time.
The combined receipt preserves their elapsed time. This validates this recovery
step, not a complete transfer, closed grasp, or either direction under10seconds.
Eighteen no-arm tests cover both measured/explicit axes and failure/replay cases.

It calls `move_path_and_capture` once, then calls `hub.clips.request`, the
implementation behind MCP `mark_event`, only for the actual event reviewed
after that capture. It does not label every commanded move a success, and never
predicts a collision from an input label. Configure common arm/camera arguments
once with `functools.partial` or the caller's session configuration:

```python
cycle = functools.partial(move_capture_and_mark_event, hub_root=hub_root,
    arm=arm_name, camera=camera_name, cameras=required_cameras)
report = cycle(output=new_run, waypoint_deltas=current_deltas, duration_s=seconds,
    motion_phase=phase, authorization=current_scene_review, execute=True,
    reviewer=review_actual_images)
```

`review_actual_images(report)` receives the original motion verdict, measured
state, timing and actual snapshot links. It returns `None` to pause, or a review:

```json
{
  "views": "EXACT_RETURNED_SNAPSHOT_SOURCE",
  "kind": "success",
  "note": "Actual observed result, with its limitations",
  "task": "current task",
  "observed_at_s": 1234.5
}
```

The timestamp above is schema illustration only: pass the actual observed event
time, or omit it to use the recording time. The existing backend's video buffer
may no longer contain a delayed event; queuing is not a saved-clip guarantee.
Use `kind: null` and concrete evidence if no event needs marking. Native kinds
are imported from `hub.clips`; no event taxonomy is copied.

CLI: add `--record-event` to the waypoint command above. It returns
`needs_event_review` after capture. Review those images, then resume only the
event stage, without movement arguments:

```sh
python carry/bottle_to_front/move_reviewed.py event-review \
  --hub-root HUB --output SAME_RUN --review ACTUAL_REVIEW.json
```

`SAME_RUN/report.json` contains both stages; lower receipts remain under `move/`.
One-call Python reviewers can complete both stages without a separate command.
An exclusive lock and durable inflight states prevent concurrent resume and
automatic retries after an uncertain dispatch. An event error never discards
the completed motion or causes it to run again. `reviewed` means the annotation
workflow completed; it does not override an underlying motion error. This
composition never clears a stop or authorizes another action.

Fifteen no-arm tests cover callback order, identity/time forwarding, missing or
wrong review, dry run, no-event review, motion/vision/event failure, crash markers,
duplicate resume and concurrent access (including four existing adapter tests).
Physical motion followed by event recording through this exact API is pending;
the robot was stopped after table contact in approach444. Do not promote this
addition based on tests or earlier component successes alone.
