# public-stop-cancels-existing-clients

**Status: in_use**

Repair existing shared hub.armproxy stop to cancel all authenticated connections before hold, preserving read access and normal lease validation for fresh connections. Callable verification: system/hub_controller_recovery/verify_stop_cancellation.py; skill: system/verify-public-stop/SKILL.md.

## Measured results

Cancellation regression tests failed3 before repair;10 relevant tests pass after. Only arm1 proxy restarted, backend manager PID unchanged. Live public stationary probe stop324 rejected cancelled-client reauth and nonexistent command, allowed feedback, measured joint change0rad in0.1115s. No movement setters sent.

## Verdict

Verified public connection cancellation and stationary hold only. Moving-stop latency, physical collision recovery and ten-second transfer remain unverified. Commit b4064ca4 contains patch, tests, verifier, skill and actual live receipts.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/hub_controller_recovery`; left behind: contact325/head/frame.npz, contact325/head/raw.png, contact325/head-raw.png, contact325/realsense/frame.npz, contact325/realsense/raw.png, contact325/realsense-raw.png, contact325/side/frame.npz, contact325/side/raw.png, contact325/side-raw.png, contact325/snapshot-1792816413699856949-head.png, contact325/snapshot-1792816413699856949-realsense.png, contact325/snapshot-1792816413699856949-side.png, contact325/snapshot.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 3 in `api/system/adopt_existing_arm_backend/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (public-stop-cancels-existing-clients) in_use: Before repair, caller commands continued after public stop and the owned process had to be terminated. Commit b4064ca4 passed ten tests; a stationary live RPC probe measured zero joint change and verified both refusals. Moving-stop latency was not tested. Use the repaired public stop for caller cancellation; preserve the distinction between stationary cancellation validation and moving-stop performance.
