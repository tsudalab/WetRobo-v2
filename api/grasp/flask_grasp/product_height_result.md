# VTC-F25V height-informed continuation, 2026-10-10

The earlier calibration blocker below was superseded by the operator's next
"やって" instruction. The authorized continuation fitted the tool silhouette,
validated it at an independent pose, and registered the correction. See the
continuation section at the end; neither that correction nor this document is a
successful flask-grasp certification.

Operator identified the AS ONE VIOLAMO vented 25 cm2 culture flask and estimated
its height at about 30 mm. The official series listing gives 53.8 x 25.9 x 93.2 mm:
https://axel-search.as-1.co.jp/asone/g/QR000140/
The official drawing notes these dimensions are not guaranteed values.

Used 13 mm as an explicit hypothesis for the full silhouette centre's height,
not as a measured top surface. Intersected the registered camera ray at that
height instead of treating tabletop depth through the transparent body as its
centre. No camera transform or tool mounting correction was changed.

## Actual outcomes

- Raised alignment: 21.49 mm requested lateral correction, endpoint residual
  1.76 mm, pointing residual 0.4 degrees, no load stop.
- Vertical descent to nominal 20 mm pad height: endpoint residual 2.33 mm,
  pointing residual 0.2 degrees, no load stop. The object then became occluded;
  no closure was issued.
- Public guarded withdrawal: 49.86 mm achieved, endpoint residual 0.59 mm,
  no load stop. Fingers remained open at 0.9914.
- After withdrawal, target displacement estimated from table-ray proxies was
  30.90 mm, combined repeatability 3.00 mm. Old goal invalidated and replacement
  observation recorded; the 13 mm centre-height hypothesis is not proven.
- All geometric path checks passed with the task-scoped table-contact policy.
  No rejected-path animation was required in this continuation.

## Concrete remaining issue

The current open-tool overlay does not coincide with the physical finger and
housing silhouette. `pose_audit.py` saves the full-resolution evidence and calls
the hub's existing read-only mesh/depth comparison without applying any shift.
Its 34.6 mm post-fit median residual and 25.1 mm inter-frame shift spread mean
the fitted translation cannot be treated as a reliable calibration correction.
This does not establish that the camera moved. The observed table normal agrees
with the registered robot vertical.

Workspace instructions assign mounting corrections to the administrator through
`hub/calibrate.py --mount`; do not add a guessed offset to force another grasp.
Check pose-dependent tool alignment before resuming. Arm left raised and open,
object on table, grasp incomplete. No successful grasp or replay certification.

Evidence: `align-1791614647109541069.json`, `descent-1791614756942800793.json`,
`lift-1791614781771240570.json`, `post-contact-1791614810170457707.json`,
`pose-audit-1791614891776133144.json` and its JPG.

The hub now exposes separate finger motor effort via `gripperfb.read`, including
sample age. The close/open runner records that separately from arm torque. No
grasp-force classification was validated here because no closure was attempted.

Validation: setup check passed; 8 displacement-tracker tests passed; modified
motion scripts compile. The <=5 degree initial downward-pointing tolerance
allows at most 1.3 mm lateral offset over the 14.8 mm pad-to-tip span; the
descent's frozen-joint IK still requires <=2 mm position error, <=2 degree
pointing error and valid joint limits, with live load/tracking guards unchanged.

## Authorized calibration and grasp continuation

`calibration-registration-1791617049204673794.json` archives the previous camera
and tool records and the accepted refinement. The camera rotation was retained;
translation changed by 29.9 mm and the tool-axis mounting estimate became 42.10
degrees. These are measured site records, not portable task constants.

The fit used open/closed/reopened finger silhouettes at one stationary pose.
At an independent pose displaced 40.1 mm through the public Cartesian API, the
unchanged candidate achieved mean image-region IoU 0.640 and symmetric 95th
percentile distances of 2 pixels for both opening and closing regions. This
validates image alignment for those poses, not full 3D grasp accuracy. Depth-only
fitting failed because too few finger-depth points were available.

`calibration_hub.patch` preserves the common-hub changes: an undriven wrist is
not commanded by mounting calibration, and a registered translation refinement
updates the legacy visible-centroid reference without suppressing subsequent
camera drift. Three tests cover legacy behavior, a real 30 mm drift and invalid
reference data.

Straight-down body and cap approaches encountered incomplete endpoints or a
tracking stop. A 15 degree wrist lean subsequently reached the cap goal with
2.54 mm position error and 0.4 degree pointing error, without a load stop.
Closing at the reached pose still closed to the empty baseline (0.0014 opening).
Target movement while hidden could not be measured before that stationary test;
the test must not be treated as a verified grasp or permission to lift an object.

After checked withdrawal, fresh cap observations resolved 33.8 mm movement with
0.744 mm combined repeatability. The old goal was invalidated. This is a table-ray
proxy displacement, with systematic error unbounded. Paired observations now
share one freshly fitted support plane so independent plane-fitting noise cannot
appear as motion within that stationary pair.

One upward path was geometrically rejected. Its exact saved obstacle pixels
projected onto the wrist and finger, respectively 105 and 56 mm above the table.
A fresh, visually checked gripper label restored the existing self-exclusion;
the same 50 mm retreat then passed and achieved 48.97 mm. No margin was lowered.
Evidence: `20261010-164607-path-refused-fcf34640-inspect.jpg`; the exact predicted
animation is on the member analysis page. It is not actual movement or physics.

Finger CAN samples intermittently reported contradictory opening/status values
(including 1.0 and 5.253 Nm during otherwise empty closure). Those samples are not
valid pressure evidence. RPC opening, arm-load monitoring and images remain
separate checks; do not claim calibrated contact force from these logs.

## State at the end of this continuation

The raised alignment to the displaced cap succeeded (1.15 mm endpoint error).
The following descent passed its geometric check but stopped during actual
execution with `Start pose moved during baseline`; no closure was issued.
`cap-approach-1791618883836346869.json` contains that failure and the actual pose.
The following public, checked withdrawal achieved 49.24 mm, without a load fault
(`lift-1791618970147414103.json`).

Code inspection found `_wait_still` could return immediately from consecutive
reads with no time separation. The common hub now requires one second below
the stillness tolerance, measures cumulative change from an anchor, and refuses
dispatch if settling times out. Three regression tests cover cached reads,
slow cumulative drift and eventual settling. The kit's start-pose, torque and
tracking thresholds were not changed. The fix has not yet been verified during
a subsequent physical approach. `motion_hub.patch` captures the shared working
diff, including the existing contact integration; review against the target hub
before applying, rather than stacking it blindly over an earlier patch.

A smaller 35 mm opening was set while raised. The hypothesis is that fully open
fingers can hit the flask's shoulder while aiming at the cap; this is not proven.
No approach with the smaller opening was executed. Darker illumination made the
latest two pointed cap masks differ by 9.19 mm in their table-ray locations
(4.59 mm spread), leaving insufficient alignment certainty for that opening.
The arm was held raised with fingers approximately half open, empty; the flask
remains on the table. Better illumination was requested. Grasp remains incomplete.

Validation: setup passed; 18 focused regression tests passed; all workspace
flask scripts compile; workspace diff whitespace check passed. No successful
grasp or clean replay was submitted for certification.
