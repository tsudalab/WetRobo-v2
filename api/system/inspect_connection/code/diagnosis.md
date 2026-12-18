# Local execution transport diagnosis, 2026-10-27

The shell-side public Arm client connects to localhost at the runtime profile's
rpc_port. Its ZeroMQ receive timed out after15s in recovery843, before movement.
MCP arm_status(fresh=true) calls hub.armd.read_arm, which also connects to
localhost at that public port and performs real feedback reads. Therefore these
are not different robot protocols; they are different execution contexts.

The read-only diagnostic returned an OS-level PermissionError, errno1,
Operation not permitted, during TCP setup in0.0015s. It never reached its
imported hub.armclient state-read stage. MCP live read at1793092237 succeeded.
Together with this session's restricted-network configuration, this identifies
the shell execution restriction as the immediate cause of recovery843's timeout.
It does not establish hardware, service, lease, or motor failure. No service was
restarted, no proxy or guard was modified, and no alternate network path was used.
The session cannot request execution escalation. Available robot MCP tools
provide status, images and stop, but no general Cartesian retreat command.

Three robot-free tests passed: transport denial does not dispatch RPC, RPC
failure after TCP success is distinguished, and successful reads retain their
actual result. This is diagnostic evidence, not a successful recovery or transfer.

## Updated physical concern: upper microscope contact

After the earlier no-entanglement answer, the operator suggested that the hand
may touch the microscope's upper part. Fresh snapshot1793092268271810648 shows
the black hand and white upper unit overlapping in the head view. Side and
RealSense show fingertips near the stage but do not reveal the full hand/upper
unit gap. Contact with the upper unit remains possible; absence of entanglement
does not establish free vertical travel. The earlier50mm upward recovery plan
must be reconsidered, not automatically retried when connectivity returns.

All views were stationary across this snapshot. No motion or new lease was
requested during this diagnostic. Use fresh evidence and the existing public
recovery APIs to select a direction away from the actual contact after the
authorized motion execution context is available. Do not reuse collision842's
route or infer a safe retreat from a hidden gap.

Image: http://100.64.0.1:8090/analysis/labowner/snapshot-1793092268271810648.png

## Resolved through Remote Control permissions

The operator reported that this chat was set to Custom (config.toml), then
selected Full access in the Remote Control permissions menu. The active
execution context changed to network-enabled. The same read-only diagnostic
then succeeded at1793093782.076: TCP connected and public RPC returned current
joints in0.1051s. See after_full_access.json. Concurrent MCP fresh feedback
matched and reported moving=false, drift0, lease=null. No motion was requested.
No CLI resume, fork, daemon restart, proxy change or robot-service repair was
needed. This resolves the communication blocker in the existing Remote Control
conversation. The physical upper-microscope contact assessment remains separate.
