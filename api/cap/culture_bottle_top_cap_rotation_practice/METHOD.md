# culture_bottle_top_cap_rotation_practice

**Status: interrupted**

Resume operator-requested top-down bottle-cap rotation using historically qualified public axial roll, fresh camera depth and per-finger contact review.

## Setup

2026-10-20 firstbench arm1, own lease, side camera registered and independent check passed (table/vertical2.59deg). Original user asks360-degree practice, no second hand. Normal guards unchanged, temporary roll profile restored after each call.

## Measured results

2026-10-20 cap/cap_rotation/run01: isolated wrist qualifications +0.04684 and -0.04399 rad, other five joints unchanged, temporary profiles restored. Empty +60 degree request measured about +44.7 before insufficient progress. Initial approaches stopped on joint segment limit and additional approach monitor J2 rise about +1.3844 Nm. Actual local map validation failed unchanged 2 px criterion (goal 2.632 px, prediction 2.492 px). Cylinder-axis hypothesis approach completed without load fault, 5.17 mm position residual / 4.5 degree axis error, but image showed bottle displaced and cap outside fingers. No closure or cap rotation. Revised empty upward retreat passed fresh increasing-clearance reviews, completed without fault, 3.21 mm residual; bottle upright. Public park folded arm without exception but exact zero NOT reached (worst driven-joint error 0.0537 rad). Own lease released true in release.json. Code compilation and whitespace checks passed. Workspace commit 1435a310f contains diagnostic code, evidence notes and capability-record correction.

## Verdict

360 degree cap rotation NOT achieved. Next prerequisite is verified actual jaw-centre/closing-direction alignment against current cap imagery and passing independent motion validation. Normal joint exclusion is not mechanical locking; partial empty wrist success does not establish full range or loaded cap rotation. Original runtime profile restored; final arm empty, folded and stationary, bottle upright. Documentation promotion 20261020-labowner-362282 awaits human review; no task success submitted.

## Earlier results and verdicts

- 2026-10-20 (labowner, results): Fresh +0.05rad isolated qualification measured+0.04684rad; other five joints unchanged. Empty top approach reached20-degree tilted hover. Vertical approach first stopped at segment0.15rad guard; reviewed public recovery succeeded. Second top-down approach stopped on extra align load-rise monitor (joint2 peak+1.3844Nm), no grasp; bottle remained upright. Empty jaw withdrew50mm under both passing path checks. Subsequent+60deg empty roll moved q6 from-1.71507 to-0.93429rad (~44.7deg), then insuffic
- 2026-10-20 (labowner, verdict): Ongoing: no cap grasp or cap rotation claimed. Inspect after partial roll; do not push farther into repeated positive endpoint. Verify reverse response and solve per-finger cap centering before closure.
- 2026-10-20 (labowner, results): 2026-10-20 run01: isolated empty wrist qualification measured +0.04684 rad and -0.04399 rad with other joints unchanged; all temporary profiles restored. Empty +60 degree command stopped after about +44.7 degrees for insufficient progress, not proof of a hard mechanical stop. Two top-down approaches stopped on segment limit and additional approach load rise (J2 about +1.3844 Nm). Local image map actual validation failed the unchanged 2 px criterion: goal 2.632 px, prediction 2.492 px. Revised cy
- 2026-10-20 (labowner, verdict): Requested 360 degree cap rotation NOT achieved. Do not equate normal-control joint exclusion with mechanical locking, empty-wrist rotation with cap rotation, or fitted cylinder parameters with verified cap geometry. Resolve actual jaw/cap alignment and pass independent motion validation before another grasp. Never replay these recorded poses.

Tried by labowner on 2026-10-20; last updated by labowner 2026-10-20.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`; left behind: run01/after_qualification/frame.npz, run01/after_qualification/raw.png, run01/after_qualification/upright.png, run01/after_roll_views/side-raw.png, run01/after_roll_views/views-side-1792456848183097652.png, run01/axis_fit_contact/before.png, run01/axis_fit_contact/observation/frame.npz, run01/axis_fit_contact/observation/raw.png, run01/axis_fit_contact/observation/upright.png, run01/axis_fit_nearest.png, run01/axis_fit_preflight/sweep/articulated-sweep-1792457279896940262.gif, run01/axis_fit_preflight/sweep/articulated-sweep-1792457279896940262.jpg, run01/axis_fit_preflight/sweep/articulated-sweep-1792457279896940262.npz, run01/baseline/side-raw.png, run01/baseline/views-side-1792456058179425933.png, run01/calibration_base/frame.npz, run01/calibration_base/raw.png, run01/calibration_base/upright.png, run01/cap_depth/target-cells.png, run01/cap_depth/target-regions.jpg).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-10-20 (labowner): what (as this caller put it): Attempted top-down cap grasp before requested in-place 360 degree rotation using measured targets, existing guarded wrist qualification, fresh path review, and actual-image contact assessment.
- 2026-10-20 (labowner): what (as this caller put it): Top-down culture-bottle cap grasp and requested 360 degree rotation practice. Preserve public guards and distinguish empty wrist response from actual cap motion.
- 2026-10-20 (review, from a session): (culture_bottle_top_cap_rotation_practice) tried: One approach stopped on load with a fingertip overlapping the cap top; another displaced the bottle without a load stop. No cap grasp was established and the 360° rotation was not performed. Further trials require resolving the discrepancy between actual fingertip position and the grasp goal before closure. Use instead: review-grasp-contact with corrected, visually verified fingertip-to-cap alignment.
