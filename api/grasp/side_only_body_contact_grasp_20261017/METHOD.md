# side_only_body_contact_grasp_20261017

**Status: interrupted**

Operator-authorized top-down small-flask body grasp with bounded native tabletop contact search, exact pixel support review, and qualified axial roll. Original microscope stacking goal remains incomplete.

## Measured results

Run05 evidence: microscope/microscope_stack/run05_body_contact/review.json. No verified grasp, lift, table contact, or stack. One timed close reached empty baseline (0.00142857 opening) and slightly displaced the source. Three descents stopped as load_event_unclassified after 0.341, 3.883, and 1.422 mm; last modeled finger height 28.092 mm with calibration uncertainty 9.4 mm. Local map holdout 1.613 px; physical goal 2.241 px failed default 2 px criterion; explicit >=30 mm hover-only 3 px exception used once. Two positive wrist qualification trials failed; negative trial measured -0.04422 rad for -0.05 rad, then public -60 degree roll completed with 0.383 degree residual. Original drive profile restored. Empty vertical retreat completed; final side image confirms small flask on tabletop and open empty gripper. Native park call completed and stationary gate passed, but exact zero not attained (worst driven error 0.0542 rad). Python compilation and git diff --check passed. No overhead camera used.

## Verdict

Interrupted: repeated early load events could not distinguish object/rim contact from drive/friction effects or certify tabletop support. Further pressing was not justified by available evidence. Task remains incomplete.

## Earlier results and verdicts

- 2026-10-17 (labowner, results): Run05: native side registration passed physical checks; no overhead camera. True-down hover axis error0.4deg. Local map rank3 holdout1.613px but independent image goal2.241px failed2px experiment; one explicit>=30mm hover-only3px task criterion used, no calibration claim. Two25mm descents completed, later15mm request stopped after0.341mm unclassified load. One1.005s close empty0.001429 and small flask displacement. Repositioned descent stopped3.883mm at predicted28.99mm support height. Positive 
- 2026-10-17 (labowner, verdict): Body/table contact versus early controller/friction load is unresolved. Do not interpret unclassified load as table pressure or press farther blindly. Re-measure actual fingertip footprint and matched free-motion load before resuming. run04 cap grasp is separate evidence.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`; left behind: run01/base/frame.npz, run01/base/raw.png, run01/base/upright.png, run01/support_depth/detail.png, run01/support_depth/regions.png, run01/targets_crop.png, run02/aperture/observation/frame.npz, run02/aperture/observation/raw.png, run02/aperture/observation/upright.png, run02/base/frame.npz, run02/base/raw.png, run02/base/upright.png, run02/close-1792205949720384847/er-close-after-1792205953600151641.jpg, run02/close-1792205949720384847/er-close-after-1792205954039198840.jpg, run02/close-1792205949720384847/er-close-before-1792205949744258940.jpg, run02/contact_detail.png, run02/contact_retreat/before.png, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-first.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-worst.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973.gif).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 173 in `api/move/operator_qualified_flask_gripper_roll_20261017/code/`, 116 in `api/microscope/side_only_microscope_flask_stack_20261017/code/`, 2 in `api/microscope/microscope_stack_roll_capability_check/code/`, 4 in `api/microscope/microscope_flask_stack_preflight/code/`, 8 in `api/models/molmo2_er/code/`.

## Update notes (from the weekly refresh)

- 2026-10-17 (labowner): what (as this caller put it): Side-camera-only top-down body grasp of the small tabletop flask using measured image alignment, native bounded load-aware descent, and qualified wrist roll.
