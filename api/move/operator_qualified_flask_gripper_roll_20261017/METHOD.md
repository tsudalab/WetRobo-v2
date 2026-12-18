# operator_qualified_flask_gripper_roll_20261017

**Status: interrupted**

Operator-authorized requalification of joint6 and public axial roll following photo suggestion to move the pictured right finger toward the base. Existing commissioning procedure temporarily registers joint6 under own lease, then restores original profile; native torque/tracking/workspace/collision guards unchanged.

## Setup

microscope/microscope_stack/run04_roll_trial/{trial,positive_trial,alignment_roll,alignment_finish}/report.json; side camera only; own lease b02970...; wrapper qualified_roll.py preserves existing public safety checks.

## Measured results

Both bounded +/-0.05rad tests responded; retained +44.548deg tool roll, original native drive profile restored. First close empty; corrected second close0.372857 vs empty0.0014. Rank3 local map held-out0.514px and independent actual image goal1.783px. Real side images confirm49.07mm initial lift and additional100mm upward carry. No lateral carry: near-stage source-ray payload enclosure and fresh depth failed normal/monotonic escape checks, gaps about10--21mm; no exception dispatched. Reversed prior vertical path with native guarded moves and fresh visual review. Released on original table at4.11mm from actual pre-lift flange; flask remained after empty-hand retreat. Public park completed, exact zero not reached: worst driven-joint error0.0546rad, stable empty opening0.9786. Review/video preserved in run04, video22seconds of labelled actual checkpoints, not continuous motion. Eight existing geometry/profile-restoration tests passed; compileall and diff check passed.

## Verdict

Grasp/lift/return continuation succeeded; original stacking task remains incomplete. No overhead, accepted transform/mount changes, direct joint commands or native actuator-guard overrides. Requires reliable payload/stage clearance before stacking; no success submission.

## Earlier results and verdicts

- 2026-10-17 (labowner, results): At empty raised home pose, -0.05rad requested produced -0.0430398rad; +0.05rad requested produced +0.0447851rad. Other five joints unchanged. Subsequent +45deg sweep passed with >=140mm observed clearance. Roll stopped after ~37.638deg on fresh-start state mismatch (no torque/tracking fault reported); after fresh stationary image review, replan of remaining7.361997deg succeeded, final original-target error0.451997deg, total retained44.548deg. Profile restored after every call. Photo-direction hy
- 2026-10-17 (labowner, verdict): Current bidirectional small response and larger positive roll demonstrated. Do not describe joint6 as physically welded. Permanent enablement not established. Grasp/stack remains pending; actual fingertips and cap need review after approach.
- 2026-10-17 (labowner, results): Measured bidirectional +/-0.05 rad qualification; retained total +44.548 degree tool roll. Native profile restored after each roll. Initial photo-correspondence close was empty. New rank3 local image map held-out error0.514 px; independent image-goal error1.783 px. Corrected second close measured aperture0.372857 vs empty0.0014, and fresh side images show small flask lifting with gripper by approximately49mm. Further100mm guarded upward carry completed; aperture unchanged. Original stacking task
- 2026-10-17 (labowner, verdict): Actual grasp and lift achieved in continuation. Not zero-pose replay or completed stack. No overhead used; accepted calibration/mount unchanged; native guards remain active.
- 2026-10-17 (labowner, results): Both +/-0.05rad qualification directions responded. Retained total +44.548degree roll with native drive profile restored after each operation. First photo-pose close empty. New rank3 local map held-out0.514px; actual independent image-goal1.783px. Second close aperture0.372857 vs empty0.0014; real images show49.07mm initial lift plus further100mm upward carry. No lateral transfer dispatched: source-ray payload envelope required15mm expansion and silhouette refinement; held-object native appearan
- 2026-10-17 (labowner, verdict): Grasp/lift/return achieved in continuation; original microscope stacking incomplete. No overhead, no calibration/mount change, no direct joint command, no actuator-guard bypass. Preserved receipts in microscope_stack/run04_roll_trial; no success submission.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`; left behind: run01/base/frame.npz, run01/base/raw.png, run01/base/upright.png, run01/support_depth/detail.png, run01/support_depth/regions.png, run01/targets_crop.png, run02/aperture/observation/frame.npz, run02/aperture/observation/raw.png, run02/aperture/observation/upright.png, run02/base/frame.npz, run02/base/raw.png, run02/base/upright.png, run02/close-1792205949720384847/er-close-after-1792205953600151641.jpg, run02/close-1792205949720384847/er-close-after-1792205954039198840.jpg, run02/close-1792205949720384847/er-close-before-1792205949744258940.jpg, run02/contact_detail.png, run02/contact_retreat/before.png, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-first.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-worst.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973.gif).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 117 in `api/microscope/side_only_microscope_flask_stack_20261017/code/`, 2 in `api/microscope/microscope_stack_roll_capability_check/code/`, 4 in `api/microscope/microscope_flask_stack_preflight/code/`, 4 in `api/models/molmo2_er/code/`.

## Update notes (from the weekly refresh)

- 2026-10-17 (labowner): what (as this caller put it): Operator-authorized joint6 requalification through existing temporary-profile public roll adapter, followed by side-only image-corrected flask grasp.
- 2026-10-17 (labowner): what (as this caller put it): Operator-authorized joint6 requalification through existing temporary-profile public roll adapter, followed by side-only image-corrected flask grasp and return.
- 2026-10-17 (labowner): what (as this caller put it): Operator-authorized joint6 requalification using temporary native public roll capability, then side-only image-corrected grasp, lift and table return.
- 2026-10-17 (review, from a session): (operator_qualified_flask_gripper_roll_20261017) tried: Approximately 44.5° total roll was achieved, with replanning after a stop at approximately 37.6°. The first closure missed; subsequent fingertip alignment led to a cap grasp verified by the flask lifting from the table. The tested roll enabled a successful grasp after further alignment; roll alone did not guarantee contact, and stacking remained unverified.
