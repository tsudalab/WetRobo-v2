# cap-rotation

**Status: interrupted**

Directly-above cap approach, all-camera finger contact review, independent local image correction and guarded empty-wrist travel measurement.

## Setup

Firstbench arm1, accepted head/side/RealSense calibration. Run03 retains the normal five-joint configuration and measured q6. Operator permits relocation grasp before a separate directly-above cap grasp.

## Measured results

Run03: direct relocation approach refused before motion (14.4 mm native clearance). A 40 mm cap-hover approach passed geometry but stopped on additional approach baseline-load rise 0.513 Nm at joint4; no grasp. Reviewed pose-bound actual-tool mask resolved subsequent self-cloud refusals. Hover completion measured 0.82 mm Cartesian residual and 0.8 deg axis residual; all-camera images showed one-sided cap proximity and bottle displacement, so no closure. Empty 60 mm upward retreat completed with 0.66 mm residual and 0.5 deg axis residual using the existing positive monotonically increasing clearance criterion (roughly15.7 to75 mm). Fresh head/side cap-top correspondence residual4.323 mm each. Current-pose top-support search20 candidates failed. Corrected hypothetical-home search30 candidates at20 mm pad-depth also failed normal1.5 mm/2 deg criteria, with wrist pitch frequently at model1.2 rad. Earlier hypothetical-home searches retained the current posture regularizer and are superseded by top_support_home_consistent. No cap grasp, bottle lift, lid turn, loaded wrist test, or physical endpoint measurement in run03. Prior run02 empty wrist -45 trial achieved -44.158 deg but reached=false; not a hard-stop measurement.

## Verdict

Relocation-first remains a valid operator-approved strategy, but neither a verified grasp nor a reachable final top-grasp route has been established for this episode. Current pose/IK/model-limit failures are not proof of mechanical impossibility. Preserve strict multiview review and native guards; do not replay current pixels or weaken acceptance to claim success.

## Earlier results and verdicts

- 2026-10-21 (labowner, results): run02: top approach axis0.952deg,residual2.41mm but visually displaced/missed cap; no close. Fresh target ray consistency0.54/0.68mm did not certify jaw center. Local map holdout1.417px; independent goal2.656px and prediction2.917px failed2px criterion. Negative q6 qualification-0.04245rad. One roll_tool_by(-45) measured-44.158deg in97.43s, remaining-0.842deg, refused correction_no_bounded_progress. Other5joints/aperture unchanged; temporaryprofile restored. No bottle grasp/turn or mechanical en
- 2026-10-21 (labowner, verdict): Above-target requirement now enforced; manipulation remains blocked by unverified actual jaw/cap alignment and failed local correction validation. Do not reuse failed maps or call insufficient progress a hardstop.
- 2026-10-21 (labowner, setup): Ownlease, accepted camera calibration unchanged, all nativeguards kept. All three actual cameras reviewed around contact and wristtrial. Code/evidence cap/cap_rotation/run02 and grasp/grasp-from-above; commitdf350df2e.

Tried by labowner on 2026-10-21; last updated by labowner 2026-10-21.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`; left behind: run01/after_qualification/frame.npz, run01/after_qualification/raw.png, run01/after_qualification/upright.png, run01/after_roll_views/side-raw.png, run01/after_roll_views/views-side-1792456848183097652.png, run01/axis_fit_contact/before.png, run01/axis_fit_contact/observation/frame.npz, run01/axis_fit_contact/observation/raw.png, run01/axis_fit_contact/observation/upright.png, run01/axis_fit_nearest.png, run01/axis_fit_preflight/sweep/articulated-sweep-1792457279896940262.gif, run01/axis_fit_preflight/sweep/articulated-sweep-1792457279896940262.jpg, run01/axis_fit_preflight/sweep/articulated-sweep-1792457279896940262.npz, run01/baseline/side-raw.png, run01/baseline/views-side-1792456058179425933.png, run01/calibration_base/frame.npz, run01/calibration_base/raw.png, run01/calibration_base/upright.png, run01/cap_depth/target-cells.png, run01/cap_depth/target-regions.jpg).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 2 in `api/carry/deterministic_object_transfer_workflow/code/`, 2 in `api/move/measured_tool_angle_goal_api/code/`.

## Update notes (from the weekly refresh)

- 2026-10-21 (labowner): what (as this caller put it): Reviewed directly-above lid manipulation and relocation-first planning through public Cartesian and wrist APIs, with every available camera inspected before closure.
- 2026-10-22 (review, from a session): (cap-rotation) tried: Relocation and later supported release were verified, but no cap closure or wrist-turn command followed the final approaches. Verified cap/bottle rotation remained 0 of 720 degrees. The final audit found an open stationary gripper, upright supported bottle and 3.753 degrees downward error; the proposed 5-degree acceptance change had no operator reply. Resume only from fresh views and verified top-grasp conditions; successful empty-wrist qualification does not complete the bottle task.
