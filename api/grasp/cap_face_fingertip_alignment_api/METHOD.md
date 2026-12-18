# cap_face_fingertip_alignment_api

**Status: tried**

Reusable cap-face/fingertip alignment composition: exact-image reference-line measurement, runtime projected-roll candidates, native preview/public leased roll, fresh post-motion measurement. Extends existing inspect-grasp-alignment and align-grasp-direction skills rather than duplicating geometry or controller.

## Setup

Current held main large flask; head calibrated reference, RealSense same-camera geometry only. Preserved source hashes, all-stage numbers and images; no stored pose defaults.

## Measured results

106 robot-free tests passed. cap381 integrated mandatory approximate review and opposing-pad review closed at aperture0.5257; lift382 actual head/side/RealSense images show whole same flask rises off table. carry38380mm upward request and carry386 oblique40mm-up hypothesis both retain flask. carry385 rejected pre-dispatch due9.56degree axis residual; smaller move with5degree pointing adjustment succeeded. New catalog-search extension has offline tests but no full physical grasp replay yet.

## Verdict

Approximate criterion physically supported by grasp/lift. Do not restore unqualified5degree face-angle gate. Next grasp command should include current find_api query if discovery is required. No promotion of final catalog-integrated version until physical trial succeeds. Microscope transfer and10s each-direction goal remain incomplete.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): 36 offline tests passed, including original geometry, interrupted-move recapture, stale image selections, target identity changes, reversal invariance and dry-run no dispatch. Live read-only trial cap366_api_preview captured head/side/RealSense and exercised runtime projection and command-range APIs. Initial 33.27-degree manual result used unequal pad landmark levels and was rejected on magnified review; corrected distal-edge selection reports about19.95deg with several-pixel uncertainty. Negati
- 2026-10-24 (labowner, verdict): Software API and live observation integration implemented. Realignment through the new composed API remains unqualified; no promotion or physical-success claim. Actual landmark review remains essential; a model prediction or angular endpoint alone cannot establish parallelism or grasp.
- 2026-10-24 (labowner, setup): Entry: grasp/align-grasp-direction/scripts/face_alignment.py::align_face_to_fingers. HubAlignmentAdapter supplies runtime hardware layer; run_face_alignment.py provides live CLI. Reviewer/detector callback supplies image-hash-bound actual cap and matching finger landmarks. RealSense included among live review cameras; accepted head/side extrinsics used for projection.
- 2026-10-24 (labowner, results): cap373_reveal public continuous roll stopped when actual fingertips/gap became visible: measured -43.358 deg, no descent or closure. Vision-to-stop latency produced additional motion after first visible snapshot. cap374_grasp_flow current-pose call imported detail + plane + finger-depth stages: 211 front-disk samples, plane RMS0.826 mm, line/plane angle24.413 deg; returned needs_cap_face_alignment under explicit provisional5deg criterion. No grasp succeeded. Offline geometry/composition/contact 
- 2026-10-24 (labowner, verdict): Use the grasp flow for mandatory orientation measurement, not a separate optional alignment step. Current cap is not aligned; arm remains stopped as requested. Plane normal and manual pad points have unresolved accuracy; no successful physical grasp through this modified flow, so no promotion requested.
- 2026-10-24 (labowner, setup): Runtime arm and all cameras, current exact-image manual face_polygon/finger_points; camera-frame RGB-D comparison needs no extrinsics. Explicit face_tolerance_deg is a trial criterion, not universal geometry. review_face and optional pre-descent correct_face callbacks keep review/correction inside grasp call. Current RealSense transform remains refused and unused.
- 2026-10-24 (labowner, results): Operator explicitly accepted approximate current alignment. 74 offline tests pass, including missing/nonideal numeric-angle acceptance and mandatory review ordering. Integrated physical cap377 30mm and cap378/cap379 15mm downward approach requests completed with fresh multiview evidence; lower residuals around2.45mm retained, not chased. No grasp/transfer yet.
- 2026-10-24 (labowner, verdict): Use existing TopGrasp flow. Do not continue rotating to satisfy the prior unqualified5degree numeric gate. Require separate opposing-finger contact and actual lift evidence. No promotion until successful physical task through composition.
- 2026-10-24 (labowner, setup): Current target is large lying flask with circular pink cap front. RealSense same-camera RGB-D used without refused robot extrinsics; head remains approach camera.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/grasp-from-above`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/grasp/grasp_from_above_reviewed_pointing_tolerance/code/`, 1 in `api/grasp/grasp-from-above/code/`, 2 in `api/grasp/triangulate_and_top_grasp/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Mandatory cap-front plane / actual fingertip-line check integrated inside TopGrasp, grasp/grasp-from-above/scripts/grasp_from_above.py. Existing alignment composition imports audit_calibration_depth.pixel_zoom, inspect-grasp-alignment face_plane and refactored measure_body_plane.fit_observed_plane; no copied controller. Checked before final approach and remeasured before closure. A 2D projected l
- 2026-10-24 (labowner): what (as this caller put it): Mandatory cap FRONT plane / fingertip-line approximate visual review embedded in TopGrasp before approach and close, importing existing face_alignment, depth estimator and pixel_zoom. Current-image approximately_parallel plus evidence determines orientation acceptance; angle/depth are advisory.
- 2026-10-24 (labowner): what (as this caller put it): TopGrasp mandatory current-image approximate cap-front/fingertip parallelism before descent and closure. Numerical angle/depth advisory. Imports face_alignment, existing pixel_zoom, existing depth-plane estimator; optional find_api_query/find_api_after_query imports hub.apis.search and returns catalog plus grasp stages in same receipt.
- 2026-10-24 (review, from a session): (cap_face_fingertip_alignment_api) tried: The observation pipeline ran across head, side and RealSense. A visibility roll measured -43.358°; subsequent camera-frame measurement gave a 24.413° line-plane angle using 211 face-depth samples with 0.826 mm plane RMS. Later approximate visual acceptance was integrated into a grasp that achieved an image-verified whole-flask lift. Use actual current-image landmarks and the intended front disk; retain unknown for hidden tips and do not equate plane-fit RMS with normal accuracy.
