# Recovery 843: operator inspection resolved; execution transport unavailable

The operator answered `ない` to the pending question about finger, microscope,
or cable entanglement. The hidden-entanglement blocker from collision842 is
therefore resolved; do not ask the same question again.

Fresh MCP snapshot1793091399622570593 showed the empty open hand at the
displaced microscope stage and the flask separately supported. MCP arm_status
at1793091393.376 and1793091464.664 showed identical stopped joints and flange
[0.467,-0.0308,1.0155]m, aperture0.8757. These are observations, not replay targets.
The side camera passed its physical check (0.76degrees); head failed
(13.63degrees), and RealSense remained refused for metric use.

The existing reviewed_vertical_move API was invoked for a runtime-vertical
50mm upward empty retreat, preserving measured rotation, duration2s. The distance
was a recovery plan, not an achieved displacement. Its first capture/state read
timed out after15000ms before any motion stage or command. See recovery843/report.json
and recovery843.log: adapter_error, motion_commanded=false,
motion_outcome_unknown=false, elapsed16.508s. No motion retry was dispatched.

MCP live state remained reachable. The shell uses hub.armclient at localhost and
cannot currently complete its RPC read. Network inspection with ss also returned
Operation not permitted; this session has restricted networking and no escalation.
This does not establish a robot-service outage. No alternate transport, joint
command, guard change, or calibration change was used to work around it.

Resume through the existing combined API when the authorized execution transport
is available. Refresh state and images, retreat upward first, and remeasure the
moved fixture and target. Do not replay842 or stale image coordinates. The
ten-second complete transfer goal is still unachieved. This unsuccessful attempt
is not promotion evidence; successful components may be submitted even above10s,
as explicitly authorized by the operator.

Subsequent correction: the operator raised possible contact with the upper
microscope unit. The unconditional upward-retreat recommendation above is
withdrawn; inspect the upper unit and hand before choosing a recovery direction.
See system/rpc_diagnostics/diagnosis.md for the fresh images and the
confirmed OS-level TCP permission error. No upward movement was executed.
