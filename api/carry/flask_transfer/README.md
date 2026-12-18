# Flask transfer — approach executed, transfer pending

## Latest actual approach

After the operator explicitly requested arm motion again, two 30 mm approach
commands were executed through the unchanged hub displacement surface. Both had
fresh accepted-camera flask measurements, passing hub path checks, converged IK,
and an open gripper. Measured total displacement was approximately **58 mm toward
the flask**, with endpoint errors of 2.08 mm and 0.99 mm for the two steps.
The flask remains on the table and has not been grasped or transferred.

Evidence is in `approach_run/first_step_result.json`, the timestamped step
directories, and `approach_run/status.json`. `approach_step.py` performs one fresh
measurement and approach check; `--execute` sends the displacement only after
those checks pass. It targets an observation checkpoint 150 mm above support,
not a grasp pose, and never closes the gripper. It reads tool and frame geometry
from the hub at run time. Start a new reproduction from verified zero; the script
itself is a continuation primitive, not a complete transfer skill.

The third step was only planned. Its path check passed, but IK did not converge
for the requested pose, so that step was not executed. The arm is paused at the
last measured approach pose, rather than at zero. The projection discrepancy
below remains unresolved; no physical tabletop collision is claimed.

## Correction after operator review

The operator disputed the claimed physical tabletop interference. A fresh,
read-only reprojection confirms that the hub model is not aligned with the
observed tool silhouette. **The earlier physical-collision conclusion and claim
that a downward wrist rotation is required are withdrawn.** A checker rejection
with an unverified model does not establish that the real gripper will collide.

`geometry_review/hub_model_projection.jpg` overlays the exact current hub model
in red on the current RGB frame. Its housing extends below the visible tool.
`geometry_review/lowest_point_review.json` records a specific inconsistency:
the lowest housing vertex projects to camera depth 0.8179 m, but depth at that
pixel observes background at 1.3184 m. The associated point is drawn in
`geometry_review/lowest_point.jpg`, also published on the operator analysis page.
The source model's lowest housing point is 68.7 mm below its declared jaw point.

This establishes a model/observation disagreement; it does **not** yet distinguish
the mesh identity, its mounted rotation, or camera/tool-frame registration as the
cause. The installed housing mesh matches the kit's URDF asset byte-for-byte,
and that URDF declares an identity flange-to-housing transform. Do not invent an
offset, shrink the model, lower the margin, or register a guessed transform just
to make the checker pass. No motion was commanded during this review.

`geometry_review/project_tool.py` reproduces the read-only current-model overlay.
The next step is to reconcile the observed tool with the collision geometry and
then re-evaluate the current approach. A wrist-orientation API is **not an
established prerequisite** based on the evidence so far.

## Earlier execution: 2026-10-09, after tool geometry installation

The operator's new stock Piper tool model, refined side-camera transform and
`hub.clearance` checker are installed and usable. Those earlier missing-geometry
gates are cleared. The accepted camera transform now includes the measured table
normal and a mesh-surface translation refinement; the older visible-centre-only
description below is historical.

`bash src/check_setup.sh` passed. After a fresh RGB-D gripper sweep and the hub's
`check_path` both passed, arm1 was leased and **`Arm.go_zero()` was executed**.
Measured driven-joint error was 0.0105 rad, inside its 0.02 rad criterion; the
gripper remained open (0.9914). This is actual robot motion, not a simulation.
The flask has **not** been grasped or transferred.

Evidence in `geometry_ready/`:

- `zero_audit.json`: sampled tool rotation/translation sweep minimum clearance
  52.8 mm; the hub's path check also passed with its unchanged 20 mm margin.
- `zero_result.json`: command result and measured before/after states.
- `reach_audit.json`: fresh flask support point and seven diagnostic height
  candidates, calculated from the current image and physical vertical.
  Jaw heights 150/120/100 mm pass the fixed-orientation clearance check;
  80 mm fails (12.5 mm clearance), and 60/40/20 mm approach the table to
  0.9/0.4/0.3 mm. These are diagnostic heights, **not measured flask grasp heights**.
- `ik_preview.json`: the three higher approach poses also did not satisfy the
  IK solver's convergence test (position residuals 4.5–12.6 mm). No such reach
  command was sent. Solver convergence must not be inferred from path clearance.

The initial interpretation was that a change of wrist orientation was needed.
That inference is withdrawn by the projection review above. The diagnostic
numbers remain as historical checker outputs, not verified physical clearances.
Independently, do not command joint angles directly or treat an unconverged IK
solution as a valid grasp. Any approach must preserve the physical welded sixth
joint, tracking and torque guards.

All images used for this decision, including the actual post-zero image, are on
http://100.64.0.1:8090/analysis/labowner. Execution is paused at the initial pose;
no contact, gripper closure, lift or transfer occurred. No successful-transfer
skill or replay certification is claimed.

## Historical check after camera calibration, before tool installation

The current `registry/calibration/side.json` is accepted. Read-only
`hub/calibrate.py --arm arm1 --cameras side --check` passed at 4.3 mm, and the
saved repeat passed at **3.8 mm**. This clears the camera-registration blocker.
The historical `preflight.json` below remains unchanged as an audit record.

Fresh source/destination evidence and the exact calibration used are in
[after_calibration/preflight.json](after_calibration/preflight.json).
[candidate_preview.jpg](after_calibration/candidate_preview.jpg) shows a tabletop
candidate 100 mm from the current flask, calculated from the current support
plane rather than saved coordinates. Depth at the candidate is 3.15 mm from that
plane; this is support evidence, not a complete swept-path collision audit.

No lease or motion command has been issued. `motion_ready` is still false:

- This calibration maps the gripper's **visible centre**, with its offset folded
  into translation. It does not independently locate the jaw contact centre.
- Two fresh point-prompted SAM attempts merged the jaws and housing; their depth
  extents (415–432 mm) include other surfaces and cannot establish pad geometry.
- The exact installed tool/contact frame and the complete path collision audit
  remain unverified. The generic six-joint planner also needs an adapter preserving
  arm1's welded sixth joint; the hub profile drives only joints 1–5.

`prepare_after_calibration.py` reproduces this read-only check, fresh hub detection,
metric candidate and phone-page publication. It intentionally never commands motion
or marks a pose preview as a collision-approved route. The remaining dependency is
validated jaw/tool geometry and a current scene/path audit, **not another request
for permission to move the flask**. The transfer is already authorized.

## Earlier preflight (before calibration)

The operator requested grasping the culture flask and placing it about 10 cm away
on nearby clear tabletop. `preflight.json` contains the fresh SAM detection,
RGB-D/table evidence, measured start, robot profile, and exact blocked gates.
The detection overlay is also on http://100.64.0.1:8090/analysis/labowner.

No lease was taken and no movement or gripper command was sent. The requested
transfer has **not** been completed. The API evaluation continued only on saved
images and did not authorize robot actions.

`hub.vision.to_robot('side', ...)` rejects the target because
`/home/user/src/google/wetrobo-hub/registry/calibration/side.json` is missing.
The measurement is in camera coordinates; the transparent flask's depth
centroid is not a physical grasp target. Use its table-ray intersection for
support position only after a valid transform exists.

Required before a grasp:

1. Obtain synchronized current-camera RGB-D and measured joints at sufficiently
   varied stopped poses through a validated capture procedure. The reconstruction
   skill's CAD calibration route requires at least five distinct poses including
   a withheld pose, explicit physical-arm mapping, and exact installed tool CAD.
2. Fit and validate the transform with held-out measurements and current camera
   identity. Register an accepted transform with provenance; do not flip the
   acceptance flag on historical fits.
3. Build/review the current semantic table, object and obstacle scene and its
   collision audit. Calibrate gripper axes, jaw span and tool offsets for this arm.
4. Deploy the existing contact-placement pipeline for this bench, derive start
   and goal from fresh observations, and require `motion_ready=true`.
5. Lease arm1, start from verified zero, execute the guarded approach, show the
   operator the detection and contact checkpoint, then grasp/transfer/release
   with fresh visual and support/contact evidence.

The deployment sources were found in `/home/user/src/google/robot/`, including
`src/run_contact_placement_pipeline.py` and `src/calibrate_head_robot_from_cad.py`.
Their example profile is for a different camera/dual-arm arrangement and has
`accepted=false`; it is not a ready configuration for this single-arm bench.
Historical JE V fits under `/home/user/src/google/wetrobo-jev/artifacts/` are
read-only evidence and do not establish current side-camera or tool calibration.

The applied [contact-placement skill](/home/user/.codex/skills/run-contact-placement/SKILL.md)
requires “Do not execute unless `motion_ready=true`.” The
[scene reconstruction skill](/home/user/.codex/skills/reconstruct-3d-scene/SKILL.md)
separately requires accepted calibration and collision evidence. These gates,
not a missing operator authorization to move the flask, block execution.
