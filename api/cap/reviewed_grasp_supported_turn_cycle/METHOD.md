# reviewed_grasp_supported_turn_cycle

**Status: in_use**

entry: cap/cap_rotation/grasp_turn_cycle.py. Resumable top-grasp closure and capture -> supported turn/credit/release/empty move; explicit actual-image continuation, fresh observation and durable dispatch intent. prepare_next_grasp composes measured empty reset and reference approach.

## Setup

Runtime hub public motion/lease/guards and three-camera snapshots. Locked cap rotates entire supported bottle. Supported task policy may accept21degree pointing only with explicit evidence; real lid opening remains separate.

## Measured results

Outbound speed360 completed359.3039898358263deg in15 visually reviewed loaded strokes, residual.6960101641736856deg within1deg endpoint tolerance; final-journey-audit.json lists receipts. Final10.597deg stroke22.281s, logged motor steps1.730s, no5sec360 claim. Final pointing20.984deg. Combined9 regrasped in place from combined8 release with remaining wrist travel, omitting retreat/reset/reapproach; actual pre/postclose reviews retained. Final supported release and40mm empty retreat inspected all3/rawside: upright independent bottle, empty separated gripper. Image http://100.64.0.1:8090/analysis/labowner/snapshot-1792678930947546127.png . Commits f0aea5451 and0ca931c3d document transition API and final limits.

## Verdict

Goal angle reached by encoder sum plus visible body co-rotation; no independent bottle-angle metrology. Still slow: native aperture freshness often interrupts after~27deg then~18deg; stale/settling pose reviews add calls. Only side resolves contacts; other views crop cap. Native torque/tracking/workspace/lease and command limits preserved.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): 97 offline tests pass. Actual closure via combined3b, guarded refusals preserved without reclosure. next3b empty reset-59.494deg79.440s + guarded reference approach19.653s. Single-leg journey64.807deg verified before active next turn;360notyetcomplete.
- 2026-10-22 (labowner, verdict): Use composed APIs from next trial; remaining latency includes physical per-segment overhead and actual image review. Fresh exact robot-part masks critical; broad housing alternative can include background clamp.
- 2026-10-22 (labowner, setup): Runtime arm/camera from grasp/session; exact current3-camera snapshots and per-finger reviews. Native guards remain active; no image judgment automation.
- 2026-10-22 (labowner, results): Commit3af41779e;68 offline tests. next5b empty reset -59.517995degrees79.988s + approach19.767s. combined5 preparation1.576s + close/capture8.235s, measuredpointing17.051deg. Loadedfirst28.212deg stopped on true aperture shift .0114; actualbodycorotationreviewed; continuation under existing policy. Correct combined5 postclose image: http://100.64.0.1:8090/analysis/labowner/snapshot-1792675543332117595.png . This corrects the mistakenly transcribed URL in promotion20261022-labowner-0e0aca; its art
- 2026-10-22 (labowner, verdict): Composed entrypoints physically exercised; full360 still in progress, no threaded cap opening or independent bottle-angle measurement claimed. Promotions await person; native guards unchanged.
- 2026-10-22 (labowner, setup): Own lease and runtime calibration/profile. Locked supported bottle-body rotation only; actual3camera sheets reviewed, only side resolves cap contact. Configured robot self labels require actual mask review. No copied joint targets.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/composed_grasp_cycle`).

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Entry cap/cap_rotation/grasp_turn_cycle.py composes current-pose TopGrasp preparation, actual-contact closure/capture and supported turn/release/retreat. Entry find_and_prepare_grasp.py composes hub find_object masks with empty reset/reference approach; both use actual visual-review boundaries, measured receipts and durable dispatch intent.
- 2026-10-22 (labowner): what (as this caller put it): Entry cap/cap_rotation/grasp_turn_cycle.py::advance composes current-pose top-grasp review, actual-contact closure and supported measured roll/release/empty retreat with explicit image boundaries and durable no-replay receipts.
- 2026-10-23 (review, from a session): (reviewed_grasp_supported_turn_cycle) tried: Fifteen strokes accumulated 359.3039898358263° of measured wrist rotation, leaving 0.6960101641736856° under the declared 1° tolerance. Images supported body co-rotation and upright release. The final 10.597° stroke took 22.281 s, so rapid operation remained unmet; independent bottle-angle metrology and directly vertical cap threading were not demonstrated. Evidence supports this reviewed supported-body trial, not fast continuous bottle rotation, a complete 720° journey or cap-opening capability.
- 2026-10-24 (review, from a session): (reviewed_grasp_supported_turn_cycle) tried: A live trial measured 29.494° wrist rotation with visible bottle following before real cap slip to aperture 0.0014. The bottle was upright on the desk after withdrawal; the 360° speed loop was not completed. Commit 2dd30279d and promotion 7376ff were reported. Use the composed recovery entry for reviewed supported trials, but stable cap retention remains unproven.
