# Cap and flask recovery: incomplete, stopped

Observed 2026-10-24. Immediate user request was to lower the detached cap and
the remaining microscope flask. The original ten-second transfer goal remains
unachieved. No further physical movement is authorized by this record.

The detached cap slipped in cap310_clear_hover; aperture changed from occupied
to approximately 0.0014 without an opening command. It was then seen resting
beside the tabletop flasks. This was not successful controlled placement.
Empty312 opened the empty jaws, but its retreat did not dispatch. Empty313 also
failed planning without motion. Empty314 executed an 80 mm upward hypothesis
with a 12 degree pointing change; endpoint receipt remained goal_unconfirmed.

Home316 reached the runtime home via public Arm.go_home in 100.238 s. Fresh
images showed the tabletop large flask displaced; the cable crossing its cap
suggests contact, but the exact contact instant was not measured. This is not a
clean recovery success and must not be promoted as such.

Neck317/318 used manually reviewed open-neck correspondence. Neck318 ray
residual was 7.144 mm; only the 50 mm hover hypotheses accepted the existing
10 mm coarse-hover option. No closure was dispatched. Tilt45--90 candidates
failed; tilt30/yaw0 produced an endpoint candidate. Endpoint feasibility did
not establish a collision-free physical trajectory. Site path_check was off.

Hover321's moving side image showed fingertips near stage/body level rather
than the intended space above the neck. Native joint2 torque warnings reached
-4.46 Nm. Public stop returned stopped, but the caller continued issuing
commands: measured q6 changed from -1.09006 to -0.96703 after the first stop.
The exact owned Python process (PID8961) was terminated, then stop repeated.
Do not replay hover321 or infer success from its incomplete dispatch receipt.

Stopped322 fresh three-camera evidence shows the microscope shifted/rotated;
the uncapped flask remains on its stage. The gripper is open beside the stage.
Status at unix1792815714.865: stationary, q=[-0.60977,2.24861,-2.18381,
0.43548,1.32680,-0.96649], gripper=1.0, EE=[0.4199,-0.1021,1.0343] m.
These are historical measured state, not replay targets. Native camera checks
after contact still passed: head table angle0.21deg, side0.83deg; this does not
certify tool position or negate the observed fixture displacement.

Code diagnosis: hub/armproxy.py __stop__ calls hold_now and logs, but retains
the authenticated tokens map, so the same active caller can send another
motion command immediately. No stop-cancellation repair was installed here.
The arm must remain stopped pending recovery of the actual fixture/contact
state and resolution of cancellation behavior. No zero/home/park/release
command was sent after the final stop.

The requested snapshot_all -> find_api composition already exists as
capture_and_find_api in see/molmo_er_grasp/capture_views.py. It was
reused in current311, body315 and stopped322; directive101 was acknowledged.
Tests run this continuation:22 passed across capture/search, payload-roll and
table-approach tests; reviewed_home mock tests2 passed. These tests do not
certify a successful flask transfer. No new promotion is justified.

Current-turn changes include the optional retreat in open_empty_recovery,
explicit-angle payload-roll mode, table_approach and reviewed_home. None is
certified for this recovery task. table_approach now preserves lower attachment
faults in its status and reads the durable lower receipt even on adapter error.
