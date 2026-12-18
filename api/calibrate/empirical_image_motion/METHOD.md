# empirical_image_motion

**Status: superseded** — use instead: For local positioning, remeasure actual gripper image response and validate both a held-out displacement and an actual image-defined goal. Do not infer global depth accuracy or flask-transfer success from this result.

Learn local image-position response from the actual gripper's tracked features and measured Cartesian feedback; validate a held-out displacement and an actual image-defined goal, without fitting CAD to the image.

## Setup

Own arm1 lease, zero/home handover, fresh side camera and SAM tool mask. Three independent guarded motions plus a held-out pose; affine optical tracking with forward/backward, RANSAC and stationary-background checks. Fifth guarded motion used the measured image Jacobian. Code: calibrate/position_calibration/{empirical_motion,collect_empirical,probe_image_goal,summarize_empirical,park_arm}.py. Skill: calibrate/empirical-image-calibration/SKILL.md. Current gripper recognition example updated to actual tool.

## Measured results

Historical 2026-10-16: rank3, heldout0.520px, actual image goal1.232px, feedback prediction2.616px, background<=0.225px, baseline-to-goal751.39s including diagnosis; no global metric or transfer claim. 2026-10-17 microscope retrieval06 exposed stationary-background failure: rank3 and 0.0786px heldout despite <0.4px response to centimetres of travel. Bounded probe rejected before actuation. Correct tool-only masks, sequential/initialized/dense LK and masked template alternatives failed replacement validation. Added reviewed-box intersection, baseline-mask preview and response-versus-tracking/background variation rejection before fit. Three no-hardware regressions passed. Saved evidence at microscope/microscope_to_table/retrieval06; no new successful local map or grasp.

## Verdict

Retain superseded-for-camera-calibration status under policy #141. A small fit residual and rank3 do not prove feature identity. Inspect actual tracks and require observable tool response; this revision has regression evidence, not a new successful physical calibration replay.

## Earlier results and verdicts

- 2026-10-16 (labowner, verdict): Use actual image features and measured response for local image corrections. Re-measure when camera/tool orientation/region changes. This establishes local visual positioning, not absolute depth or global metric camera calibration.
- 2026-10-17 (labowner, results): Excitation rank 3. Held-out image prediction error 0.520 px. Image-goal real move ended 1.232 px from requested marker, 45 feature inliers, tracking p95 .752 px. Prediction from that move's measured Cartesian feedback differed 2.616 px, so no uniform subpixel-accuracy claim. Maximum background displacement .225 px. Baseline to completed image-goal observation 751.39 s including implementation/refusals; not clean replay timing. Similarity-only and sequential endpoint tracking failed; direct affin
- 2026-10-17 (labowner, verdict): Local image-position correction demonstrated, not global metric camera calibration. Public park completed with reached=true/resting_on_stops=true; lease released. submit_work attempted (commit 9c08dc15), refused because task definition absent. Current scheduler judge lacks independent image-error checks; no weakened motion-only success definition installed. Clean replay certification remains pending an image-evidence judge.

Tried by labowner on 2026-10-16; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`; left behind: current01/capture.npz, current01/masks.npz, current01/overlay.png, current01/raw.png, current01/sam_overlay.png, empirical01/base/frame.npz, empirical01/base/raw.png, empirical01/base/upright.png, empirical01/image_goal01/move/after.png, empirical01/image_goal01/move/before.png, empirical01/image_goal01/move/sweep/articulated-sweep-1792135333366179369.npz, empirical01/image_goal01/pose/frame.npz, empirical01/image_goal01/pose/raw.png, empirical01/image_goal01/pose/upright.png, empirical01/image_goal_check/tracking-1.png, empirical01/image_goal_check/tracking-2.png, empirical01/image_goal_check/tracking-3.png, empirical01/image_goal_check/tracking-4.png, empirical01/image_goal_check/tracking-5.png, empirical01/image_goal_result.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 61 in `api/calibrate/empirical_calibration_workflow/code/`, 37 in `api/calibrate/position_calibration_sam_cad/code/`, 30 in `api/calibrate/post_motion_settling/code/`.

## Update notes (from the weekly refresh)

- 2026-10-16 (operator): Superseded for calibration on 2026-10-16: the camera transform is written only by the hub's measured calibration (calibrate_camera from the zero pose, rotation fixed by the table normal, judged by table-normal and base-face checks; policy #141). This record stays for its measurements (settling time, image-motion tracking) but is not a way to calibrate or to 'correct' the transform.
- 2026-10-17 (labowner): what (as this caller put it): Learn local image-position response from actual gripper features and measured Cartesian feedback, with independent image validation; never write or correct native camera calibration.
- 2026-10-18 (review, from a session): (empirical_image_motion) tried: Separate checks produced approximately 1.1 px, 3.26 px and 2.54 px arrival errors against a 2 px criterion. The 3.26 px result stopped renewed descent and closure; the later 2.54 px result was used only for an existing procedure's image-reviewed approach at least 30 mm from the target. Use to assess local image correction at the current pose; an approach permitted at a distance does not establish precision for contact or grasping.
- 2026-10-20 (review, from a session): (empirical_image_motion) rejected: Four measurement moves were completed. Broader tool-feature tracking recovered analysis of the saved images; held-out error was about 1.07 pixels, but the physical validation error was about 2.6 pixels against a 2-pixel limit. This candidate correction failed acceptance and should not guide the subsequent grasp as a validated correction. Use instead: A local correction that passes an independent physical validation under the hub calibration procedure.
- 2026-11-07 (review, from labowner): (Level-jaw empirical image-motion collection) Runs the existing calibration collector, tracker and physical validation with level-jaw motion options and continuation after post-capture settling.
