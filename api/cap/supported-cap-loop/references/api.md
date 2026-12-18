# API and data contract

Create a `HubBackend` with the current arm/configuration and a `CapLoop` with a
new run directory. `start()` performs read-only setup and capture; no arm motion.
`run_to_angle()` owns all later handoffs. If a reviewer returns `None`, it returns
the current review boundary without dispatching the next physical phase.

```python
backend = HubBackend.from_config(config)  # existing own lease and runtime capability
loop = CapLoop(backend, new_run)
loop.start(360, mode="observed")
result = loop.run_to_angle(reviewer=inspect_actual_images)
```

The same state is available through `turn_to_limit`, `release_and_lift`,
`rewind_to_limit` and `lower_and_regrasp`; each stops before the next group.
Completed runs return their receipt without executing again. On faults, do not
delete intent or restart the same physical action. Diagnose current hardware and
create a new observed run only after establishing its actual initial state.

CLI equivalent:

```sh
python cap/supported-cap-loop/scripts/cap_loop.py start \
  --config CONFIG.json --run RUN --angle-deg 360
python cap/supported-cap-loop/scripts/cap_loop.py run \
  --config CONFIG.json --run RUN --review ACTUAL_REVIEW.json
```

Individual phase commands are `turn`, `release_lift`, `rewind`, and `regrasp`.
After one actually reviewed complete regrasp cycle, `run` can receive
`--batch-empty-reset-review TEXT`. This batches release, lift and empty rewind
without intermediate photo review, but still captures and requires review before
close, after close and after the loaded turn. Such runs do not qualify endpoint-only mode.

For a stable **current run**, `--batch-stable-cycles-review TEXT` can continue to
the final boundary after three consecutive successful reset/turn cycles. It
requires real hardware receipts, the actual lower/close/turn image reviews, a
pending fresh current post-turn review, no repairs, unchanged scene/configuration
and a run younger than30minutes. The continuation expires after15minutes and keeps
the original cycle budget, pose/aperture envelope and every native guard. An
exception revokes batching and returns fresh images; it never retries itself.
This local stability criterion replaces the need to finish three separate360deg
replays for this same-run continuation only. It creates no reusable certificate,
does not claim independent slip detection, and does not fabricate skipped reviews.

`empty_hover_deviation_deg` optionally supplies a reviewed empty-hand tilt away
from down; its lifted jaw goal is computed from the runtime jaw offset and current
grasp axis. It avoids first discovering a known fixed-axis lift infeasibility by
faulting, while keeping fresh native Cartesian planning at every lift/lower.
The value is bounded to20degrees and requires a nonvertical axis defining a tilt
direction. The global loaded anchor is unchanged.

Recovery APIs preserve failures and never automatically repeat an interrupted move:
`repair_hover --max-deviation-deg DEG --reason TEXT` plans a jaw-preserving empty
lift after an undispatched lift-plan refusal. `accept_pointing --review FILE`
accepts a reviewed change to cycle pointing tolerance only after a pre-dispatch
pointing-envelope refusal. `accept_partial --review FILE` credits measured settled
rotation only after a specific aperture interruption, current all-camera evidence,
`body_followed: true` and `cap_seated_further: true`. It proceeds to supported release,
not another loaded turn. Its release-only measured width is discarded after opening;
loaded aperture bounds remain unchanged. Opening, narrowing over 0.05 ratio, pose
drift and other faults are rejected. The 0.05 recovery bound is a task policy,
not a physical grip reliability measurement. Repaired runs cannot qualify endpoint mode.
`accept_release --review FILE` similarly recovers only an undispatched supported
release refused by its original width envelope. It adds no angle credit, verifies
unchanged state and independently reviewed support, and discards the temporary
release width after opening. Native stops and ambiguous dispatch receipts stay latched.

Continuous roll accepts `aperture_tolerance` (default 0.02, reviewed maximum 0.03)
through the shared hub API. Deploy the matching canonical module from
`move/reach-tool-angle/references/hub/continuous_roll.py`; the loop calls it and
does not contain a copy of its implementation. The usual native guards remain active.

The CLI consumes a review once; it never applies it to a future image. Use the
Python callback to complete multiple actual reviews in one invocation.

If a pending image ages out, `loop.observe()` or CLI `observe --config CONFIG.json
--run RUN` refreshes only that image. It requires the same measured pose and
context; it does not repeat a completed motion or reset the original anchor.

Required config keys:

| Key | Meaning |
| --- | --- |
| `hub_root`, `workspace_root` | Current hub/kit checkout paths |
| `arm`, `camera`, `cameras` | Runtime arm, registered motion camera, all review cameras |
| `scene_key` | Identity of this unchanged reviewed object/support/layout |
| `artifacts` | Directory for fresh path evidence, not prior geometry |
| `self_labels` | Actual initially reviewed robot-part identities |
| `target_contact_labels` | Cap contact identities; do not exclude the bottle body or unrelated fixtures from empty approach geometry |
| `envelope_review` | Actual evidence for the entire supported rotation/open/lift/reset/descend envelope |
| `task_kind` | `locked_supported_body` only for the explicitly authorized wider pointing policy |
| `policy` | Optional task thresholds, documented below |
| `precision_policy` | Optional existing public-roll precision policy with its evidence |
| `roll_mode` | `goal` (default) or `continuous`, using public `Arm.roll_tool_continuous` for both loaded strokes and empty rewinds |

In continuous mode, `policy.segment_duration_s` is the duration of the entire
minimum-jerk stroke, not a subdivision. Native torque, tracking, workspace and
lease guards remain active. Underreach or a stop faults the cycle without a
segmented fallback or automatic repeat. Choose the stroke ceiling from physically
verified travel; registered model bounds alone do not establish a clear range.

Defaults are a 360 degree stroke ceiling (clipped to registered runtime travel),
40 mm lift, 4 mm position tolerance, 5 degree downward pointing acceptance,
2 degree axis drift, 1 degree angle endpoint tolerance, 0.005 rad between-review
joint drift, 0.02 aperture change, 0.98 open ratio, 1 second command segments and
grip ramps, 12 regrasp cycles, 10 mm geometry margin, and 120 second roll timeout.
These are task policies, not measured hardware constants;
select them from the actual scene/runtime capabilities. Native limits always
apply. The first stroke starts at the measured angle. The default ceiling uses
the full registered interval and the empty rewind reaches its opposite endpoint.
A narrower task ceiling defines a smaller reviewed interval, rather than a
claimed mechanical limit. Inspect the returned setup endpoints before motion.

Every pending boundary provides `evidence.snapshot`, `evidence.cameras`, timestamp
and, at start, `evidence.self_masks` with actual detection overlays. A review must
identify the exact `snapshot.source` in its `snapshot` field and include:

```json
{
  "snapshot": "EXACT_RETURNED_REPORT_PATH",
  "reviewed_cameras": ["ACTUAL_CAMERA_NAMES"],
  "accepted": true,
  "bottle_supported": true,
  "sweep_clear": true,
  "both_pads_on_cap": true,
  "evidence": "Actual observations, including unresolved/cropped views"
}
```

For open/empty stages replace `both_pads_on_cap` with `empty_gripper: true`.
Initial review also lists every actually inspected self-mask name in
`reviewed_self_masks`. Endpoint mode's initial review must additionally confirm
`scene_unchanged: true`. Final review establishes an upright independently
supported bottle and separated empty gripper. A cropped secondary view is not
independent proof of cap contact; state that limitation.

Qualify only from complete physical observed-run reports:

```sh
python cap/supported-cap-loop/scripts/cap_loop.py qualify \
  --reports REPLAY1/report.json REPLAY2/report.json REPLAY3/report.json \
  --output QUALIFICATION.json
python cap/supported-cap-loop/scripts/cap_loop.py start \
  --config CONFIG.json --run NEW_RUN --angle-deg 360 \
  --mode endpoints --qualification QUALIFICATION.json
```

Qualification checks distinct run IDs (copied files are not new replays), retained
observation/camera/contact/freshness evidence, all start/stage reviews, exact stage ordering, actual
successful hardware receipts, measured loaded-angle accounting, matching
configuration/scene/calibration, interval and pose, and recent evidence. It
rejects simulated, interrupted, turn-only or incomplete records. Certificates
retain source paths and content hashes; edited/expired evidence cannot silently
authorize the mode. Requested angle and regrasp count cannot exceed the observed
envelope. On a successful endpoint-mode run, only start and final review captures
are made; an exception adds its own capture and returns a fault.

For a motion-free native integration check, run `scripts/inspect_runtime.py` with
`--hub-root`, `--workspace-root`, `--arm`, `--camera` and `--output`. It requires an
existing own lease, reads current capability/calibration/feedback and tests the
Cartesian planner on a frozen real model. Its hypothetical six-joint layout
never changes a registry file or enables an actuator. The result is not a replay.
# Site collision policy

The backend and shared Cartesian audit follow `hub.clearance.path_check_enabled()`.
When false, depth collision sweeps, self-mask detection and visual sweep-clearance
requirements are skipped. Measured support and pad-contact reviews remain, as do
native torque, tracking, workspace and lease guards. The site setting is part of
the run binding, so changing it invalidates a saved cycle qualification.
# Reviewed closure and empty recovery

`cap/cap_rotation/grasp_turn_cycle.py::close_and_prepare_recovery`
extends the existing grasp/turn composition. `find_api` found no existing combined
empty-close recovery; this entry imports `TopGrasp.close_with_evidence` and
`recover_empty_close.recover`, keeping the lower implementations authoritative.

```sh
python cap/cap_rotation/grasp_turn_cycle.py --run NEW_RESULT \
  --empty-recovery-config CONFIG --grasp-run REVIEWED_GRASP \
  --contact-review ACTUAL_CONTACT_JSON
```

It returns `needs_turn_review` only for a nonempty measured closure, or
`needs_recovery_review` with the current empty-closure snapshot. Neither is a
grasp-success claim. An interrupted or unknown closure cannot recover automatically.
Supply a review of that returned snapshot to the same run with `--recovery-review`
and either `--depth-m` (10–20 mm) or `--retreat-m` (30–60 mm). A depth correction
may include a reviewed `--lateral-delta` hypothesis (at most 40 mm in the table
plane), or `--toward-camera-m` derived from the currently registered primary
camera optical axis projected onto the runtime table plane. No transform is edited.
The output contains every lower receipt, actual aperture, native motion decision
and image link. `--observe` refreshes only the unchanged, undispatched recovery
boundary. Recovery never closes again; inspect the new pose separately.

Real test `fast-combined20` (2026-10-23) executed closure, detected empty ratio
0.0014, returned all-three-view recovery evidence, then used the supplied actual
review to open and perform the bounded correction. This proves the composition
and recovery handoff, not successful reacquisition or a stable rotation loop.
## Speed and recovery observations, 2026-10-23

`fast-loop06` reached86.781993degrees over three loaded strokes; the next
closure measured the empty reference0.0014. It did not complete360degrees.
Two reviewed cap observations differed about27mm horizontally, including
intervening failed closures. This is a manual triangulation estimate, not proof
that loaded rotation alone caused that displacement. Fixed tool coordinates
must not be treated as proof that the supported bottle stayed fixed.

`fast-combined20` and `fast-combined22` exercised the imported close/recovery
composition physically: each detected an empty close, returned fresh images,
then performed the separately reviewed correction or retreat. Neither established
a successful regrasp. Same-run stable batching remains software-tested only.

The empty90degree/1.5second trial `fast-empty25` stopped on native joint tracking
after19.827998degrees. Its remaining70.172002degrees were not automatically
retried. A shorter successful empty stroke does not establish the same duration
for a larger stroke. A subsequent session must measure the current pose and lease;
the old partial angle is not a new-session command.
