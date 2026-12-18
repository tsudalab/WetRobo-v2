# reviewed-turn-and-capture-session

**Status: in_use**

Entry cap/cap_rotation/turn_and_review.py::turn. Retain common settings and current grasp/history, run existing guarded angle adapter plus integrated all-camera capture once, return review/path/rotation/capture in one result; no automatic retry or visual approval.

## Measured results

7offline tests pass. Actual run11/outbound32_6d_api: native path min39.53mm after exact robot-housing identity review, achieved-17.571deg of-32.9deg before task pose precision stop, profile restored, fresh3camera snapshot in same result; actual images confirm body co-rotation. Separate stale-review case captured newviews without motion/retry/history corruption.

## Verdict

Use this API for subsequent turns. No manual turn-to-capture chain. Rotation goal completion and bottle angular metrology remain independent of successful API orchestration.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): 6offline tests passed. First actual integration run11/outbound32_6_api: requested-32.9deg, native sweep refused before movement, achieved0deg, profile restored, same invocation returned fresh side/head/RS images and partial/failure status. Empty state refresh also used through observe; no manual turn/capture chain.
- 2026-10-22 (labowner, verdict): Unified result works for live refused motion and preserves all native checks. Actual successful rotation through new wrapper still to be verified. Code and tests included in promotion; avoid importing full cap_rotation artifact tree.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Entry cap/cap_rotation/turn_and_review.py::turn(session,angle_deg,review). One guarded turn plus current all-camera result; common config/history retained, actual visual review required each time; stale-input refusal returns fresh evidence without retry.
- 2026-10-22 (review, from a session): (reviewed-turn-and-capture-session) in_use: Implemented in commit 8c24bb26c and used on loaded turns; related integration verification reported 39 tests plus four subtests. The API returns stage verdicts, measured angles, original/composite image links and pending review; unreviewed turns remain uncredited. Use for repeated reviewed turns with shared configuration; explicitly credit actual object-following evidence and exclude empty resets.
- 2026-10-24 (review, from a session): (reviewed-turn-and-capture-session) in_use: Seven tests passed; live calls returned pre-dispatch refusals with 0° movement and images, and later approximately 17.6° and 14.7° physical turns with stop reasons and images. Promotion 20261022-labowner-a47dd8 requested; the full rotation task remained incomplete. Use for reviewed supported turns and their outcome capture; the combined receipt does not certify completion of the bottle rotation goal.
- 2026-10-30 (review, from a session): (reviewed-turn-and-capture-session) tried: Sessions 00000000-0000-7000-8000-000000000001, 00000000-0000-7000-8000-000000000002 and 00000000-0000-7000-8000-000000000003 reported fresh side images confirming both label directions and an upright released bottle at its original visible footprint. Two planned approximately 53° turns; one reported a held aperture ratio of 0.6243. Exact metric placement restoration was not established. Use for supervised closed-bottle label orientation when opposing cap contact and whole-body lift are visually verified; retain the pre-approach baseline and check the final footprint independently. Use i
