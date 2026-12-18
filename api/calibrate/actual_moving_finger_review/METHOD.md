# actual-moving-finger-review

**Status: in_use**

Entry grasp/flask_grasp/calibrate_mount_run.py::record_mount imports native stationary mount_rotation with zero wrist turns and record=False, adding concurrent companion camera evidence. Existing microscope_to_table/review_fingers.py compares actual open/closed/open frames or imports stationary capture-pair comparison. Identifies moving fingers visually without changing camera/tool calibration.

## Measured results

Earlier137-143 finger identification and whole-flask lift remain recorded. Extension811 (2026-10-27) captured13frames per head/side/realsense and composed head/side comparisons in one call. Endpoint joint change0.00063rad, final aperture0.9914, calibration unchanged. Image comparison showed white upper mark is stationary microscope hardware; moving finger roots can be distinguished, but distal contact remains unverified. Five related arm-free tests passed. Commit6149fc3b.

## Verdict

Reused and extended existing method. Physical diagnostic811 completed; this does not establish a successful10second transfer or qualify promotion.

## Earlier results and verdicts

- 2026-10-27 (labowner, results): Native137 at reviewed clear empty pose captured13frames per head/side, unchanged endpoint joints, reopened0.99. Coarse35deg mount estimate was NOT adopted. Head-right long black housing previously mistaken for tip was largely static; actual moving pads below wrist identified. Corrected tip correspondence138 ray residual0.983mm; hover139, descent140, relocalized review141, close142 ratio0.5086, whole larger-flask lift143 verified in side image.26 related hardware-free tests passed. Code commit845
- 2026-10-27 (labowner, verdict): Physical finger identification and this grasp/lift verified; image thresholds do not automatically identify fingers, endpoint stillness is not continuous-state proof. No microscope placement or10second transfer yet.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-27.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/flask_grasp`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 5 in `api/calibrate/position_calibration_sam_cad/code/`, 2 in `api/microscope/microscope_to_table_preflight/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (actual-moving-finger-review) tried: Paired images137 showed the supposed head-right fingertip was largely static housing. Updated tip138 had 0.983 mm ray residual and required a 29.55 mm local correction. Grasp142 stopped at aperture 0.5086 versus empty 0.0014; lift143 visibly raised the whole flask about 35 mm for a 40 mm request in 14.119 s. No mount or camera transform was adopted. Use differential finger motion to resolve ambiguous tool landmarks before image-guided contact; successful lift still requires continued retention checks.
- 2026-10-27 (labowner): what (as this caller put it): Entry grasp/flask_grasp/calibrate_mount_run.py::record_mount reuses native stationary mount_rotation with zero wrist turns and record=False. Optional review_boxes imports the existing microscope_to_table/review_fingers.py::main(argv) for per-camera aperture comparisons; no duplicate image-processing implementation.
- 2026-10-27 (review, from a session): (actual-moving-finger-review) in_use: Diagnostic811 produced 13 frames per camera with endpoint joint change 0.00063 rad and final opening 0.9914; the white upper mark was identified as static microscope hardware. Five arm-free tests passed. Promotion 20261027-labowner-f5edff was submitted after physical review. Use to distinguish moving finger features from housing or fixture features; uncertain distal-tip correspondence must remain unresolved.
