# capture-and-triangulate-reviewed-point

**Status: in_use**

Entry see/molmo_er_grasp/capture_views.py::capture_and_triangulate. Imports existing snapshot_all and triangulate_reviewed_point; lower triangulation can load exact saved RGB/depth/intrinsics/timestamps via capture_report. One result holds arm/aperture capture, stage verdicts, measured point/ray residuals and image references; no motion.

## Setup

microscope/microscope_to_table_20261024/bottom416_selection.json; bottom416/composition.json and measurement/report.json

## Measured results

Latest trial bottom416 captured stationary views at1792836129 and attempted transparent far-bottom corner correspondence. Both rays missed the fitted point by33.1296mm; usable_candidate=false under unchanged5mm diagnostic. Marked source images inspected; transparent rim identity remains uncertain. No physical motion or calibration edits. Prior method successes are not superseded by this rejected point selection.

## Verdict

Use candidate only after consistent physical landmark identity and ray fit. bottom416 cannot measure stage-contact gap or authorize release. Current held flask still needs independent support observation.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): 8 new robot-free tests,38 related total pass. Actual integrated composed73 took2.4595s; stationary captured arm, exact head/side frame timestamps reused, residual1.2606mm per ray, condition2.4378. Marked points inspected on same small flask pink cap in both views. Commit dc978bfc6.
- 2026-10-24 (labowner, verdict): Combined real-camera measurement verified. No automatic identity, grasp, contact, support or absolute metric accuracy claim. Use from next measurement; outputs never overwritten, capture evidence survives measurement failure. Default5s frame age and0.5s span are explicit named evidence thresholds.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp`; left behind: calibration-audit-20261012-home/comparison.png, calibration-audit-20261012-home/comparison_zoom.png, calibration-audit-20261012-home/evidence.npz, calibration-audit-20261012-home/raw.png, resume_20261012/er-resume-overlay-1791761226939780549.jpg, resume_20261012/er-resume-view-1791761226935767606.jpg, run01/anchors.jpg, run01/frame_0.npz, run01/frame_1.npz, run01/hover-search-1791644599279834734/er-target-1791644600685608019.jpg, run01/hover-search-1791644599279834734/er-target-1791644602037581058.jpg, run01/prepare-hover-1791644509822026684/er-target-1791644511271245724.jpg, run01/prepare-hover-1791644509822026684/er-target-1791644512666119017.jpg, run01/prepare-hover-1791644526583996264/er-target-1791644528037561590.jpg, run01/prepare-hover-1791644526583996264/er-target-1791644529408006037.jpg, run01/prepare-hover-1791644626766621103/articulated-sweep-1791644698643216750.npz, run01/prepare-hover-1791644626766621103/er-target-1791644628149948738.jpg, run01/prepare-hover-1791644626766621103/er-target-1791644629476712258.jpg, run01/prepare-hover-1791644715307629401/articulated-sweep-1791644808497518589.npz, run01/prepare-hover-1791644715307629401/er-target-1791644716722007040.jpg).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 418 in `api/models/molmo2_er/code/`, 112 in `api/carry/deterministic_object_transfer_workflow/code/`, 1 in `api/see/reviewed_robot_self_depth/code/`, 16 in `api/move/guarded_tool_roll/code/`, 10 in `api/grasp/timed_gripper_close/code/`, 1 in `api/contact/bounded_signed_contact_seek/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (capture-and-triangulate-reviewed-point) in_use: Illuminated composed73 completed in 2.4595 s with 1.2606 mm ray residual; eight offline tests and 38 related tests passed. Composed74 took 1.8043 s and reproduced the residual using dark images, so it was rejected as measurement evidence. Commit dc978bfc6; promotion 20261024-labowner-d98c60 pending. Use matched saved frames from registered cameras, followed by explicit landmark-visibility and correspondence review; ray agreement alone is insufficient.
- 2026-10-24 (labowner): what (as this caller put it): Existing capture_views.py::capture_and_triangulate composes snapshot_all and exact-frame triangulate_reviewed_point. No new implementation this continuation.
- 2026-10-24 (review, from a session): (capture-and-triangulate-reviewed-point) tried: Cap correspondences produced about 1.26–1.33 mm ray disagreement; corrected base-corner correspondence improved from 16.080 to 0.708 mm. Fingertip and transparent bottom-corner selections produced rejected disagreements of 35.6, 35.48 and 33.13 mm. Use only matched physical features in the exact reviewed frames; rejected ray agreement cannot establish contact gaps or authorize a reach.
- 2026-11-10 (review, from a session): (capture-and-triangulate-reviewed-point) tried: Nine offline tests passed; selected rays differed by 1.5 mm and suggested an 18 mm fingertip/model offset, but the subsequent grasp was empty at opening 0.0014. Use the saved-frame reader to preserve reviewed image correspondence; independently verify landmark identity before using its coordinates for contact. Use instead: Identify the actual moving pads and verify opposing contact before closing..
