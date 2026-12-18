---
name: flask-level-grasp
description: Approach and grasp a small lying flask by leveling the gripper closing axis, using fresh calibrated images and measured closure geometry; supervised experimental workflow.
---

# Flask grasp with a near-horizontal closing axis

Status on 2026-10-12: **one supervised grasp and lift observed; not certified or cleanly replayed**. The VIOLAMO flask rose with the gripper in the Run17 side-camera review. This establishes this trial's object lift, not calibrated support contact, repeatable grasp reliability, or a complete placement task.

## Fast start in a new place

1. Read runtime arm, tool, vertical, camera calibration, empty-gripper baseline and native capabilities. Acquire your own lease. For a clean replay start from the recorded zero/home routine; the successful experiment below continued from an existing hover, so zero-start bring-up time is unmeasured.
2. Find the flask/cap in fresh calibrated images. For transparent walls, depth may measure the support behind them; use the visible cap and contour at the intended grasp height. Preserve the operator's anchored image-space approach, and remeasure after any target movement.
3. At a clear hover, evaluate public tool-axis candidates around the measured jaw position with joint 6 fixed when the runtime arm does not drive it. Rank closing-axis horizontality, joint-limit margin, jaw displacement and approach feasibility. For a round cap, an azimuth change can be acceptable; assess the actual target rather than preserving the old flask-axis direction at any cost. Do not copy this trial's angles or coordinates.
4. Preview the public one-pass plan and articulated sweep using current aperture and tool model. Resolve visible self-depth with exact frozen hash/pixels and fresh stationary image/state review; retain the original passing hub path and all unreviewed obstacles. Use [execute_hover_alignment.py](../../see/molmo_er_grasp/roll_api/execute_hover_alignment.py), then measure actual jaw drift and axis tilt. Relocalize the target after leveling.
5. Use the bounded public descent API from [contact-seek](../contact-seek/SKILL.md), measuring the remaining distance from fresh target/support evidence. Inspect `closure_height_prediction`: closing a tilted gripper can raise its lowest finger enough to undo the descent. Native guards remain fixed. A torque event or modeled near-zero height is not table-contact proof. Stop and assess a load event rather than continuing until a hard stall.
6. Once fresh images show the object between the fingers, close over approximately one second through the public gripper API. Compare the measured opening to the runtime empty baseline and inspect object identity. Empty closure calls for lift, reopen and a new target; do not drag along the support.
7. After visual grip review, perform one bounded vertical lift with current path/geometry and load guards. Verify the flask rises with the jaw in fresh images and the opening remains stable. Jaw travel or encoder width alone is insufficient. Handle the requested destination with a separately measured placement plan; this skill does not establish placement success.

The trial's shortest causal sequence was clear hover → level closing axis → relocalize → bounded descent → reviewed final approach → timed close → reviewed lift. Total clean replay and new-site setup times remain unmeasured. Scripts retain exploration facilities; do not repeat the earlier empty-grasp experiments as setup.

## Measured evidence

In [Run17](../../see/molmo_er_grasp/run17_contact_reference/), leveling reduced measured closing-axis tilt from 12.852° to 3.837°, with 5.142 mm jaw displacement. Two bounded descents achieved 36.171 mm and 17.088 mm; neither detected a sustained load event. Final lowest-finger model height was 4.302 mm above the selected support, not a measured air gap.

The approximately one-second close stopped at ratio 0.382857 (about 26.8 mm for the runtime stock opening range), above the empty baseline. Every measured arm joint stayed unchanged during the native closure log; the model's lowest finger rose only 0.888 mm due to aperture change. Later joint 4 settled by 3.83 mrad before lifting. A requested 40 mm lift produced measured jaw rise 38.113 mm and lateral motion 2.353 mm; ratio stayed 0.3771 before/after lift. No arm-load guard fault was recorded. Public position residual was 2.64 mm, outside the requested 1.5 mm positioning tolerance; visual object-lift success does not erase that shortfall.

The [post-lift side image](http://100.64.0.1:8090/analysis/labowner/views-side-1791792290759784762.png) shows the flask held off the support; it was reviewed separately from encoder evidence. Durable audits: [audit_level_grasp.py](../../contact/contact_seek/audit_level_grasp.py), [level_grasp_audit.json](../../see/molmo_er_grasp/run17_contact_reference/level_grasp_audit.json), and [level_close_drift_audit.json](../../see/molmo_er_grasp/run17_contact_reference/level_close_drift_audit.json).

### Supervised return after the lift

After offering the operator an end-state choice and receiving no change, the flask was returned toward its measured pre-lift support pose. `return_execute/report.json` records 37.147 mm guarded descent with no sustained load event; the jaw was 4.034 mm from its measured pre-lift point. The caller reviewed fresh side imagery before `release_after_return.py` opened over 1.005 s. An empty-hand 40 mm retreat followed. This is one observed return, not calibrated touchdown or autonomous placement certification. The [actual return recording](http://100.64.0.1:8090/analysis/labowner/actual-side-1791792483137001787.gif) covers the held flask being lowered; it does not cover the later release. Do not label the post-lift recording as a complete lift video: recording coverage of the lift itself was incomplete.

## What depends on this bench

This trial used a registered side camera, stock Piper finger geometry/mount, a five-driven-joint public motion adapter, runtime empty-close measurement and a lying vented flask with a visible cap. Camera error, support selection, joint friction/holding behavior and object accessibility matter. Validate these at another bench; the transparent body and calibration uncertainty limit depth-only decisions. Closed-loop target reacquisition, zero-start replay, object relocation, payload/slip robustness and placement are still unproven. Keep the hub's native guards, lease and final stop semantics throughout.
