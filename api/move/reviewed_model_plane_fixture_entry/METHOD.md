# reviewed_model_plane_fixture_entry

**Status: in_use**

Existing reconstruct_and_move -> measure_scene(model_plane selection) -> model_scene.part_plane_in_camera -> native ray_to_plane -> current jaw geometry -> public level-closing path -> all-camera evidence. Generic horizontal reconstructed part reference, tested for empty microscope-stage entry.

## Setup

Firstbench arm1, empty gripper; current side RGB boundary review with accepted side/RealSense transforms; head RGB only. Previously reviewed structural microscope model. Runtime wrist held at its measured value; no saved pose replay. Caller supplies current boundaries, model paths, part names, aperture and target height. New lab must reconstruct fixture and reselect current boundaries.

## Measured results

placement03/centre04_entry reached middle stage opening with native jaw residual5.646mm, closing tilt0.215degrees, aperture0.4043, contact_load fault null. All cameras reviewed: central entry and upper/lower gaps, no fixture displacement. Full housing/link6/fingers vs archived lamp underside height difference73.832mm at endpoint. Unexecuted down-pointing plan minimum15.44mm; executed shallower objective planned minimum75.8mm. centre06_retreat left lamp footprint before rising100mm, native residual2.210mm; fresh images show withdrawal and unchanged stage.121 no-arm tests pass.

## Verdict

Real combined centre/height/approach API succeeded for empty hovering and withdrawal. Heights are model bounds, not certified nearest collision distance. Stage support contact, flask carrying and another-lab replay remain unverified. Reuse existing reviewed_vertical_move options and new current centre_pixels/fixture_model inputs.

## Earlier results and verdicts

- 2026-10-29 (labowner, results): 2026-10-29: initial side table-plane re-fit selected non-table normal[0.14566,0.54253,-0.82731], producing wrong target and empty hand moved opposite scope (empty_stage22, event recorded). Fixed existing API to use reviewed model stage plane0.185943m and current side ray; live24 returned to stage+80mm with2.85mm encoder residual. Live25 lowered vertically to requested jaw+25mm and opened0.9886; residual7.44mm, closing tilt0.157deg, load faultnull, visible gaps in side/RS, microscope unchanged. L
- 2026-10-29 (labowner, verdict): Verified one empty near-stage entry/opening/withdrawal via existing combined API. Not forceful seating, independent millimetre clearance, payload transfer or cross-lab reproduction. General inputs are current pixel, part name, reconstruction/frame paths and caller offset; do not replay this run's coordinates.
- 2026-10-29 (labowner, setup): User explicitly requested leaving the foreground flask supported and testing empty gripper entry using the 3D model. Accepted side/RealSense; head RGB only. Scene completion and plane source passed as run arguments; current camera calibration and arm state read at call time. Path checking off at site; no custom collision gate. Held measured wrist index used to avoid previously measured positive wrist-roll plateau; not a disabled joint or portable angle.

Tried by labowner on 2026-10-29; last updated by labowner 2026-10-29.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/bottle_to_front`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 835 in `api/move/empty_public_tool_axis_withdrawal/code/`, 3 in `api/carry/deterministic_object_transfer_workflow/code/`, 6 in `api/carry/culture_medium_bottle_front_transfer/code/`, 2 in `api/carry/reviewed_move_capture_and_event/code/`.

## Update notes (from the weekly refresh)

- 2026-10-29 (labowner): what (as this caller put it): Existing reconstruct_and_move -> measure_scene current boundary centre projected onto model_scene part plane -> native current-jaw level-closing path -> full tool/model height descriptions before and after -> all-camera review. Extends prior point-based fixture entry with centre_pixels (opposite-boundary midpoint or planar polygon area centroid) and fixture_model dimensions through hub.clearance t
- 2026-10-29 (review, from a session): (reviewed_model_plane_fixture_entry) tried: After trial22 selected a wrong plane, trials24–26 completed empty approach, full opening and retreat. The recorded endpoint had 7.44 mm native residual, 0.157° closing tilt, opening 0.9886 and no contact-load fault; side and RealSense images showed gaps and no visible microscope displacement. No payload passage or support contact was tested. Use a reviewed model plane for geometric guidance when fresh plane selection is ambiguous, while retaining current image review and the model's incomplete-geometry limitations. Use instead: Remeasure or reconstruct when the fixture or accepted refer
