# top_down_body_visual_alignment_20261017

**Status: interrupted**

Side-only top-down body-grasp continuation with native down API, measured wrist-roll qualification and operator-reviewed projected bottom-face/finger alignment.

## Measured results

Run06: public move_to_down reached 0.8 deg pointing error, 2.22 mm flange residual (default tolerance not met; distant hover). Positive qualification passed, first +60 deg retained about59.3 deg but endpoint correction refused; next positive request failed insufficient_joint6_progress. Negative qualification passed; reverse turn interrupted by fresh scene geometry, reviewed remaining-angle continuation passed unchanged checks. All temporary profiles restored. Current q6 -2.02116 rad; empty open stationary hover. 50mm native contact descent request refused before actuation because maximum is40mm; no grasp or close in run06. Operator confirmed bottom means short end face opposite pink cap and requested exact rectangular overlay. Original JPEG embedded unchanged in SVG; four manual image corners and their edge-midpoint direction recorded in run06_aligned_body/bottom_overlay/annotation.json. Generated prior explanatory images are not measurement evidence. Robot held while operator reviews this rectangle. Task remains pending, not successful.

## Verdict

Continue from fresh current image/state after bottom-face/line review; no certified grasp or stack. Use <=40mm native bounded descent. Preserve original load/roll refusal receipts.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`; left behind: run01/base/frame.npz, run01/base/raw.png, run01/base/upright.png, run01/support_depth/detail.png, run01/support_depth/regions.png, run01/targets_crop.png, run02/aperture/observation/frame.npz, run02/aperture/observation/raw.png, run02/aperture/observation/upright.png, run02/base/frame.npz, run02/base/raw.png, run02/base/upright.png, run02/close-1792205949720384847/er-close-after-1792205953600151641.jpg, run02/close-1792205949720384847/er-close-after-1792205954039198840.jpg, run02/close-1792205949720384847/er-close-before-1792205949744258940.jpg, run02/contact_detail.png, run02/contact_retreat/before.png, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-first.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-worst.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973.gif).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 173 in `api/move/operator_qualified_flask_gripper_roll_20261017/code/`, 116 in `api/microscope/side_only_microscope_flask_stack_20261017/code/`, 141 in `api/grasp/side_only_body_contact_grasp_20261017/code/`, 2 in `api/microscope/microscope_stack_roll_capability_check/code/`, 4 in `api/microscope/microscope_flask_stack_preflight/code/`, 14 in `api/models/molmo2_er/code/`.

## Update notes (from the weekly refresh)

- 2026-10-17 (review, from a session): (top_down_body_visual_alignment_20261017) interrupted: An approximately 23 mm descent reached near the body without detected contact; a later load stop followed approximately 0.3 mm additional descent. Closure missed and displaced the flask right; the retry again stopped above the table. The supplied session ends before the proposed opening-direction change is tested. The tested top-down approach did not establish opposing finger contact or a grasp; inspect finger placement and opening direction before repeating descent. Use instead: Per-finger contact review and a reviewed opening-direction adjustment before another closure..
