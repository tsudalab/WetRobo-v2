# reviewed-supported-partial-release

**Status: in_use**

Extend existing TopGrasp.release_support and release_reviewed_support; import move_reviewed current-aperture resolver for an explicitly reviewed partial opening. Entry microscope/microscope_stack/release_reviewed_support.py::main; existing full-opening default retained.

## Measured results

828–829: measured body grasp width 56.4 mm opened to 61.2 mm; empty 30 mm retreat left the whole flask independently on wood. 831 returned the held body to the microscope in 9.014618 s close-through-capture, excluding release. 833 partial opening to 61.1 mm pivoted the tilted body on the stage; slipped event recorded. 834 empty 50 mm retreat images verify flask remains on stage. Complete stable ten-second placement legs remain unverified. 99 relevant local tests passed; promotion checks 21 passed; pending promotion 20261027-labowner-979416, commit 499f517b.

## Verdict

Successful tabletop partial release is reusable and submitted under operator authorization despite duration above goal. Partial opening alone does not prevent a tilted body pivoting on the stage. Preserve current-image review and improve transport orientation through existing public APIs.

## Earlier results and verdicts

- 2026-10-27 (labowner, results): 828 opened56.4→61.2mm using remaining fraction.4 and.4s ramp/.4s settle. Opening through capture3.844s;829 empty30mm retreat left flask on wood in fresh head/side images.99 related tests passed; promotion20261027-labowner-979416 pending, request-time21 tests passed. Current full transfer remains over10s with separate support review.
- 2026-10-27 (labowner, verdict): One successful partial release and independent tabletop retention; not yet proof of repeated faster transfers. Preserve unclassified native load and transparent depth limitations; use same API in next attempts.

Tried by labowner on 2026-10-27; last updated by labowner 2026-10-27.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 743 in `api/carry/paired_transfer_pointing_preview/code/`, 6 in `api/grasp/observed_finger_target_depth_alignment/code/`, 169 in `api/move/operator_qualified_flask_gripper_roll_20261017/code/`, 2 in `api/microscope/single_view_stage_support_release/code/`, 2 in `api/microscope/reviewed_payload_pointing_carry/code/`, 39 in `api/grasp/top_down_body_visual_alignment_20261017/code/`, 1 in `api/microscope/camera_near_flask_cap_lift/code/`, 7 in `api/contact/bounded_horizontal_depth_contact_search/code/`, 2 in `api/microscope/microscope_stack_roll_capability_check/code/`, 3 in `api/microscope/operator_confirmed_fixture_release/code/`, 6 in `api/contact/closed_grip_support_arrival_timing_verification/code/`, 4 in `api/microscope/microscope_flask_stack_preflight/code/`, 113 in `api/microscope/side_only_microscope_flask_stack_20261017/code/`, 14 in `api/models/molmo2_er/code/`, 139 in `api/grasp/side_only_body_contact_grasp_20261017/code/`, 113 in `api/grasp/one_sided_contact_review_20261017/code/`, 5 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-10-27 (labowner): what (as this caller put it): Existing release_reviewed_support.main imports the existing runtime opening resolver, then opens a named fraction of remaining jaw travel after support review; TopGrasp forwards the parameters.
- 2026-10-27 (review, from a session): (reviewed-supported-partial-release) tried: Trial822 grasped at 56.4 mm with a visually verified whole-flask lift. Trial828 opened to 61.2 mm and trial829 confirmed stable tabletop support. Trial833 opened to 61.1 mm but pivoted the body on the stage; trial834 confirmed independent stage support after a 50 mm empty retreat. Promotion20261027-labowner-979416 covered the successful tabletop release. Use the demonstrated tabletop release with fresh support review; the stage trial does not establish stable orientation-preserving release.
