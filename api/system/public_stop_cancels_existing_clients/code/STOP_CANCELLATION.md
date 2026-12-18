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
