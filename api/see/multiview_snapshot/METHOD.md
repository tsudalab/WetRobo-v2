# multiview_snapshot

**Status: in_use**

entry=hub.multiview.snapshot_all; MCP snapshot_all. One read-only invocation captures live task cameras in parallel, publishes one labeled image and original images with times and optional raw-pixel crops.

## Setup

Runtime registry camera names and rotations. Optional arm endpoint pose comparison. Explicit cameras fail if missing/stale; discovery records unavailable views. Shared hub commit d6d31910, workspace commit 4cb8930ff.

## Measured results

Two direct MCP response validations returned exactly one image block with all3 specified views. Latest run02 elapsed2.1854s, composition0.2102s, timestampspan45.76ms, endpoint jointchange0. Saved frame.npz/report.json bundles were reused by placement adapter without recapture. Model review speed is not measured.

## Verdict

Default combined snapshot review per operator policy258; inspect every panel and original-pixel crop when fine contact unclear. Not hardware synchronization, endpoint stationarity only. Explicit required missing cameras fail. Shared hub deployed; snapshot-only kit promotion approved under user's explicit everyone-default instruction.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): Real head/side/realsense MCP tools/call dispatch returned exactly one PNG image block matching saved snapshot. Total1.9087s, composition0.2095s, timestamp span0.06569s, endpoint joint change0.0rad. All3 originals retained. Existing15 top-grasp tests passed. Evidence see/multiview_snapshot/run01.json.
- 2026-10-22 (labowner, verdict): Default combined-first review per operator policy258. Inspect every panel; use originals/crops for unresolved contact. Rendering speed is measured; model review latency is not.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/multiview_snapshot`).

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): One-call shared hub.multiview.snapshot_all and MCP snapshot_all: parallel camera reads, labeled combined PNG, retained original RGB-D observation bundles.
- 2026-10-22 (review, from a session): (multiview_snapshot) in_use: Two live three-camera runs took 1.9087 s and 2.1854 s end to end, with composition times of 0.2095 s and 0.2102 s and timestamp spans of 65.69 ms and 45.76 ms. All panels were visually inspected; the MCP response returned exactly one PNG. Required unavailable views fail explicitly. Hub commit d6d31910 and kit commit 75d0f987 record implementation and promotion. Use as the default initial multiview review, then inspect original pixels or crops for contact detail. End-to-end human review speed versus separate images was not measured.
