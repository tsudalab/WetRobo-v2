# public-arm-client-transport-diagnosis

**Status: tried**

Distinguish caller TCP permission denial from public Arm RPC timeout using a read-only transport diagnostic and imported hub.armclient feedback. Reuse audited verify-public-stop, armproxy, armd and calibrate; their different scopes are documented in the script.

## Measured results

Shell TCP setup to the runtime public port returned PermissionError errno1 Operation not permitted in0.0015s before RPC dispatch; MCP arm_status(fresh=true) at1793092237 returned live state. Three offline tests passed. No lease, stop or motion requested by the diagnostic.

## Verdict

Immediate shell execution-network restriction identified. No robot service fault established, no workaround attempted. Physical recovery remains pending; possible upper-microscope contact means the prior upward plan must not be automatically retried.

Tried by labowner on 2026-10-27; last updated by labowner 2026-10-27.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/rpc_diagnostics`).

## Update notes (from the weekly refresh)

- 2026-10-27 (review, from a session): (public-arm-client-transport-diagnosis) in_use: Recovery843 timed out before any motion command after16.508s. A focused diagnostic then identified errno1 TCP denial in0.0015s while MCP reads succeeded. After the operator restored Full access, the same read-only public RPC diagnostic returned measured joints in0.105s; no robot motion was requested. Use when one client context cannot reach Arm RPC but another can; establish the failing layer before changing clients or restarting services.
