# Public stop cancellation repair

The preceding goal turn made progress by reproducing the stop defect with
robot-free routing tests (3 failed,1 passed). This continuation repaired the
shared `hub/armproxy.py` implementation and verified it on the live public
connection without requesting movement.

`__stop__` now cancels all authenticated connections before its existing hold.
Cancelled connections retain read access but cannot send commands or
reauthenticate. An explicitly resumed task uses a new connection and the
ordinary valid own lease. No lease is released or bypassed; no motion envelope,
torque threshold, tracking threshold, gain or geometric limit is changed.
This enforces the workspace's existing fixed rule that stop is final.

Tests cover two active clients, commands queued after stop, reauthentication,
read access, anonymous/repeated stop, failed backend hold, and fresh connection
lease validation. `pytest -q test_armproxy_stop.py test_coned_existing.py`
passed10 tests. Three cancellation cases failed before the change.

Only proxy:arm1 was restarted: verified old PID4186333 -> supervisor replacement
PID18114, started unix1792816320.125. coned remained PID4179580 with unchanged
start time1792813683.710. No backend restart, init, zero/home, grasp or Cartesian
move occurred in this continuation.

Live verification stop324 called public stop, then tested the cancelled client's
authentication and a deliberately nonexistent command, never a motion setter.
Both were refused by the proxy; feedback still worked. Joint difference across
that probe was0rad. Actual receipt: stop324/report.json. stop323 first proved
reauthentication rejection but its verification script caught Python
PermissionError instead of the transport's RPCException; the corrected verifier
retains both receipts. Moving-arm cancellation latency is untested.

The manipulation remains blocked by actual contact recovery. contact325 images
still show the shifted microscope with open gripper overlapping the stage and
the uncapped flask still supported above it. The images do not expose all
finger/stage contact surfaces. Physical confirmation of clearance is still
needed; no operator response has arrived across the original failure and two
goal continuations. No flask transfer or10-second achievement is claimed.

## Fast start in a new place

1. Read the destination runtime arm profile and existing own lease. Do not reset
   an arm holding something merely to run this test.
2. Run the robot-free proxy tests against the shared implementation.
3. When the arm is already intentionally stopped, run
   `verify_stop_cancellation.py --hub-root HUB --arm ARM --output NEW_DIR`.
   It uses public hold and feedback, never a movement target. The successful
   live probe took0.1115s here; service reload and physical inspection are separate.
4. Inspect the receipt's refusal types and measured state. This verifies routing
   and stationary hold, not a moving stop or suitability to resume manipulation.

The method uses no bench-specific coordinates. Backend/service ownership and
physical fixture contact must be assessed at the destination. The patch is a
review artifact for the shared module, not a fork of proxy logic.

## Contact-blocker revalidation, continuation 326

The preceding goal turn made progress by activating and verifying stop
cancellation. This continuation rechecked authoritative arm status, accepted
camera checks, and fresh head/side/RealSense RGB views. No motion, lease reset,
zero/home, park, or release was requested. This is not a running-process wait.

At unix1792816814, the three-view snapshot measured identical before/after
joint readings (maximum endpoint change0rad), open gripper ratio1.0, and a
camera timestamp spread0.08393s. Head and side calibration checks passed
(table/vertical0.08deg and0.87deg respectively). RealSense remains refused
for metric use and contributed RGB only. Current image evidence:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792816814143439446.png
The source report and originals are retained under
state/analysis/labowner/snapshot-1792816814143439446/ in the hub.

The uncapped flask remains visible on the displaced microscope stage. Open
fingers overlap the stage edge; even the three original-pixel crops do not
expose all underside contact surfaces. Whether a finger is caught beneath the
edge remains unknown. Camera registration does not answer that contact question.
Requested an onsite visual check without touching the arm; no answer had
arrived when this audit was recorded. Reuse the current-state recovery APIs
once actual contact is resolved; do not replay hover321 or recorded poses.

The same physical-contact blocker has persisted from recovery322 through the
stop-repair continuations and this revalidation (at least three consecutive
goal turns). Software repair has been exhausted as a remedy for that hidden
physical condition. Neither direction has a verified complete transfer within
10seconds, and repeated successful cycles are absent. The objective remains
unchanged and unachieved; the goal is blocked pending the physical observation.

## Operator clarification and failed recovery327--331

Labowner subsequently confirmed that the fingers were not hooked. This resolved
the preceding missing-observation blocker. An own lease was renewed with
reset=false to avoid zero/home while beside the stage.

Retreat327 requested60mm vertical translation with current pointing. Its public
pose prediction failed with joint envelope and position/axis residuals; no
motion dispatched. Existing search_empty_retreat328 returned no candidates.
Current measured q5=1.326799rad exceeded the runtime model upper1.2rad by
0.126799rad. Public recover_joint_bounds through recover_empty329 produced no
measured motion and faulted with No tracking response. The native log shows q5
torque around-2.20Nm near the fault, compared with roughly-0.74Nm at rest.
This establishes load without response; it does not establish motor failure.

Extended existing recover_empty with a measured-tool-axis Cartesian withdrawal,
dry-run and one combined before/after snapshot receipt. Dry-run330 requested
60mm opposite the current axis, with52.445mm upward component. No stored pose,
raw joint target, gain, model bound or native guard was changed. The old
observation is provenance/arm identity; current snapshot is acquired each call.

Withdrawal331 failed. The legacy public move requested[-26.9,29.2,44.9]mm,
but the first pass achieved[-8.4,-2.3,-3.5]mm before contact. Native q2 contact
torque reached-4.489Nm. The public API automatically attempted an upward30mm
detour, which also reported contact. Final reported target residual65.23mm;
the8.469s call is a failed retreat, NOT a flask transfer or speed achievement.
Fresh head imagery showed the microscope shifted again. Issued public stop and
mark_event(collision); the command process was already terminal(exit0).
Neither this path nor the wrist-only recovery is a proven recovery method.

Stopped evidence:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792817211445827352.png
Measured state at unix1792817211 and1792817269 remained
q=[-0.61861,2.20309,-2.05502,0.46002,1.29245,-0.9623], aperture1.0.
These are historical feedback values, not replay targets. The uncapped flask
remains visible on the stage; no grasp or release was performed. Do not park or
reset from this contact state merely to finish the session.

The adapter now classifies native contacts separately from image review and
incomplete endpoints; the historical331 receipt retains its original status,
which must be read alongside contacts and within_tolerance=false. Four offline
tests pass for measured-axis direction, contact status, no-actuation dry-run,
and no automatic redispatch after a raised motion fault. Native detours remain
the public API's behavior. No successful-recovery promotion is justified.

Labowner confirmed a person can recover the scene, but has not yet reported
completion. Requested notification when recovery is complete and the person
is outside the arm's operating area. Keep motion stopped pending that fact.
Afterward inspect fresh scene and arm state, use normal public handover when
clear, remeasure source/support, then resume the unchanged bidirectional
ten-second transfer goal. The renewed physical-contact audit starts here;
do not reuse the earlier three-turn blocked count after user clarification.
