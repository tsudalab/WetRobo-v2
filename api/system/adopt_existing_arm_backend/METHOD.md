# adopt-existing-arm-backend

**Status: in_use**

Extend shared hub.coned to adopt an existing listening arm RPC backend using read-only feedback before CAN setup or spawning. Search identified coned as existing owner. Avoids duplicate backend constructor/damping side effects.

## Setup

Shared hub commit27d9cf61; workspace regression tests and review patch under system/hub_controller_recovery. Runtime port comes from arm registry.

## Measured results

Six robot-free tests pass. Existing PID237741 owned backend while repeated hub.rt.cone_e children failed bind and logged damping on exit. After startup-manager reload, PID4179580 reports adopted=true; public six-joint feedback identical at1792813670.782 and1792813704.552. No task motion performed. Calibration lease remains pending operator-authorized release.

## Verdict

Live adoption works; addresses demonstrated repeated CAN-client startup issue. Does not certify payload support, all previous controller failures, or requested ten-second transfers.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/hub_controller_recovery`).

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (adopt-existing-arm-backend) in_use: The investigation found repeated second-backend spawning followed by port-bind failure and damping on exit. Commit 27d9cf61 adopted the existing backend; six regression tests passed locally and in promotion, and three successive six-joint feedback samples were unchanged. Use the shared backend-adoption path to avoid competing initialization; unchanged samples after repair do not retrospectively prove payload support.
