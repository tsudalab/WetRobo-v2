# Task-scoped tabletop contact

Operator policy, 2026-10-10: when retrieving a light stable object from a table,
contact with that target and the table is allowed. Do not reject solely because
the gripper enters the table's geometric clearance margin. Use actual load
feedback to stop harmful loading, and retain checks relevant to other obstacles,
workspace limits, tracking and absolute torque. A collision-check exception for
one task does not make every obstacle contact-permitted.

## Fast start in a new place

1. Read runtime robot facts, accepted camera calibration, tool geometry and load
   statistics. Check setup and acquire the appropriate arm lease. Continuing a
   paused grasp uses the measured current pose, not an unrelated zero/home reset.
2. Observe the target and support with the hub. Plan the meaningful whole motion:
   raised alignment, descent, close, or withdrawal. Use actual vertical, not +z.
3. For a support-contact phase use `clearance.check_path(...,
   allow_table_contact=True)`. Only inliers of the freshly measured support plane
   are excluded (the existing table fitter's 6 mm inlier band). Unrelated objects
   remain checked with the ordinary margin. Target contact is separately expressed
   with `final_ignore=[target_name]`.
4. Execute the checked public Cartesian action inside
   `with arm.tabletop_contact(phase) as load_guard:`. This reuses the existing
   local executor and adds arm-load monitoring to its actual torque samples;
   absolute torque, tracking and workspace guards stay active.
5. Save `load_guard.report()` even on failure. A load stop invokes the executor's
   measured-pose hold. Read the image and load record, then withdraw and replan;
   do not interpret a joint-load rise as proof that the object is held.
6. During finger closure, the same contact context monitors arm torque while
   measuring jaw opening. Where available, `hub.gripperfb.read(arm)` supplies
   separate finger motor effort and sample age. This is not calibrated pressure.
   Compare against empty closure and visually verify the object before lifting.
7. Re-measure displacement around contact. A moved target invalidates the old
   goal. Missing target imagery may block a targeted descent/close, but should
   not prevent a checked withdrawal or opening empty fingers clear of the table.

The first live 50 mm withdrawal achieved 48.88 mm (1.58 mm endpoint residual).
The public motion reported 3.45 seconds; perception, baseline acquisition and
segmented execution add time. This is one verification, not a certified replay.

## What the load signal means

The monitor takes 30 quiet samples. It stops on three consecutive load rises
beyond twice the site's measured normal-motion rise, or six baseline noise MADs,
whichever is greater; absolute torque stops remain active. Those multipliers are
provisional detection sensitivity, not calibrated force limits. Pose changes,
tracking error and contact can all change joint torque. There is no exact
table-versus-flask contact classification from that signal alone.

Use phase context: before fingers close, a wrist-load rise is not gripping force.
During closure, finger opening plus images provides grasp evidence; arm-load
monitoring still guards against pushing the support or another object.

## Measured outcome and limits

- First retreat: 48.88 mm up, no load stop.
- Opening: 0.9914 measured opening, estimated target shift 0.37 mm.
- Descent: geometry passed, wrist load rose 0.672 Nm above baseline with fingers
  still open; monitoring stopped and held the arm. Contact identity remains uncertain.
- Withdrawal from that stop: 47.26 mm up, no load stop, residual 2.93 mm.
- Flask grasp is not yet complete. Transparent body and cap both return tabletop
  depth; their above-table geometry requires a height estimate or measurement.

## What depends on this bench

The stock gripper meshes, camera registration, tool mounting, measured normal-load
statistics and availability of finger motor telemetry are site-specific. Load all from
the current profile; the runner must not replay positions or joint angles. The
executor underneath the current hub supports this robot's right arm.

`recover.py` checks retreat IK against a 1-degree rotation convergence tolerance
and independently validates the frozen-joint endpoint, joint limits and pointing
error. The public API's pointing tolerance is 2 degrees. An earlier internal
0.057-degree convergence flag rejected a candidate with 0.103-degree pointing
error; increasing the convergence tolerance within the task requirement allowed
the independently checked retreat, which finished with 0.2-degree pointing error.

Regression checks: 12 geometry/contact tests, 4 rejected-path reporting tests,
12 target-displacement/perception tests, 3 camera-reference tests and 3 stillness
tests. See `grasp/gripper_geometry/test_table_contact.py` and
`grasp/flask_grasp/test_*.py`.
Every geometric refusal still requires the exact predicted-path video via the
separate `system/path_refusal_video/SKILL.md` reporting procedure.

## Continuation after authorized calibration repair

See `grasp/flask_grasp/product_height_result.md` for the current outcome.
An independently checked CAD silhouette correction was registered; it does not
certify grasp accuracy. A tilted approach reached its endpoint but closed empty.
Later observations measured 33.8 mm cap displacement and invalidated that goal.
A second descent stopped on actual start-pose drift, followed by a successful
49.24 mm withdrawal. Flask grasp remains incomplete.

The stationary observation pair must use one fresh support plane, so fitting
noise is not mistaken for object movement. Body and cap markers are distinct;
never compare their centres as displacement. If a weak observation still has a
position, retain its diagnostic distance but do not authorize motion from it.
Fresh image points may recover a cap after the named finder fails; never reuse
the pixel prompt after movement. Dark-image segmentation remained unstable here.

Require stillness over an actual time interval before a motion baseline. Two
back-to-back reads can contain the same cached pose while the wrist is creeping.
The corrected hub wait has offline regression coverage; physical validation of
this change remains pending. Do not increase torque, tracking or start-pose limits.

Choose opening from the target dimensions and pose uncertainty. A fully open
gripper may reach the flask shoulder while targeting its cap. A 35 mm opening
was set here, but its approach was not executed because localization uncertainty
exceeded the remaining jaw clearance. This is a hypothesis awaiting a grasp test.
Gripper CAN effort samples also showed inconsistent opening/status values; reject
such samples rather than using them as evidence of pressure or successful grasp.
