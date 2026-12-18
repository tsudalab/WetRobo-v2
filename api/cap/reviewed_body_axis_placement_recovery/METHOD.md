# reviewed-body-axis-placement-recovery

**Status: tried**

Existing review_body_vertical.py plus plan_vertical_translation body_axis_review, followed by existing public move_reviewed adapter, used to diagnose upright flask placement from current images. No calibration/guard changes.

## Setup

microscope_to_table_20261024/hull253,descent254,base255,base256_projection,base257,contact258; contact258_prediction.json recorded12-39mm provisional support-arrival interval before movement. Native contact log /home/user/src/google/wetrobo-hub/state/motion/arm1-contact-1792802385629078777.jsonl. Calibration side.50deg/head.83deg independent checks passed; transforms unchanged.

## Measured results

Current hull253 lowest silhouette height.599925m. Descent254 requested30mm down using fit_move_capture; total19.374s, native endpoint residual1.76mm/.5deg, goal_unconfirmed. Base255 wrong corner pairing rejected16.080mm ray distance; existing project_height_hypotheses disambiguated actual side corners. Corrected base257 head514,572 and side175,437 yielded .708mm ray residual, point[.4778799,-.15762435,.97341746]m, verticalheight.576853m. Headpoint corresponds upper-image side base corner, not side176,461. Contact258 maximum20mm downward probe dispatched, stopped by Lowest finger exceeded bounded descent; no signed-load event. FinalEE[.3427,.0740,1.0446]m,q[-.40637,1.6072,-1.65084,.23555,.87406,-2.01528],aperture.5243. Whole flask retained. No support/release verified.

## Verdict

Do not repeat downward probing blindly or relax native limits. Resolve current footprint relative to stage and the17mm stereo/depth support-height discrepancy. Actual side view now shows base at/below projected stage edge; could be overhang or depth ambiguity, not established support. Existing audit_support_envelope assumes old rigid attachment; current_view_hull measures current whole-object volume and can inform a current support audit. Pending full transfer <=10s goal remains unachieved.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): 15mm contact240 refused before dispatch: joint4delta.311rad exceeds.14rad singlecontactsegment. contact241 refused stalepose before dispatch. Fresh6mm contact243 achieved4.459mm without event; next6mm contact244 achieved2.096mm, lowesttiponly.295mm and final.4s stalled, no event. Fitted60mm upward retreat sequence247 used combinedAPI: native residual1.92mm/.3deg,12.669s start-hold,19.874s fit/move/capture, goal_unconfirmed. Actual whole flask retained. Body248 two-viewaxis26.12deg fromvertical. 
- 2026-10-24 (labowner, verdict): Do not repeat downward pressure at a stalled branch or treat loadabsence/constantopening as support. Current images show retained whole flask clear above stage, but rigid attachment prediction failed visual check. No release, complete transfer, or10seconddirection verified. Next action must remeasure actual body/support and resolve cap/body orientation response, not replay savedposes.
- 2026-10-24 (labowner, setup): Runtime head/side accepted checks passed0.36/0.48deg. Active own arm1 lease, cap-held flask. Evidence under microscope/microscope_to_table_20261024: contact240/243/244, hull245, sequence247, body248, upright249.json, upright250, body251.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Current-state whole-flask review, bounded fitted descent and public signed-load support search near microscope; distinguish image overlap, measured height hypotheses, native bounds and actual support. No release without independent support.
- 2026-10-24 (review, from a session): (reviewed-body-axis-placement-recovery) tried: Upright250 observed 26.12°→29.95° from vertical despite a model prediction of 16.84°. Tilt409 observed 51.09°→69.27°, short of horizontal, over 80.619 s and 11 native segments. Sixty-one related robot-free tests passed. Use the line measurements to review actual orientation changes; recheck cap attachment and selected lines before another model-based correction.
