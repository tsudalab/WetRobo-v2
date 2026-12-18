# Per-finger review before closure

First physical continuation: 2026-10-17, labowner, firstbench arm1, side camera only.
This is an experimental grasp procedure, not a certified stacking skill.

Review the two fingertips separately: object side, tip height, depth ambiguity,
and whether the target is within the closing gap. Parallel image lines and a
global arm-load rise do not establish bilateral contact. An occluded side is
unknown. Do not close merely because one finger touches the rim or cap top.

After one-sided contact, lift clear through the public guarded adapter, reobserve
the target, then apply a bounded image correction at fixed physical height. The
copied `shift_after_contact_review.py` requires the executed retreat and matching
fresh state; its image map is a local hypothesis, not calibration certification.
It delegates to `calibrate/position_calibration/move_capture.py`, retaining
native and articulated path checks. `review_finger_geometry.py` is read-only CAD
evidence; it does not establish actual fingertip contact.

Inspect again before a timed public close. Opening above the empty baseline is
only a holding candidate. Verify the same object rising in a real image and
remaining held after motion before transferring it.

The trial skipped closure at one-sided cap contact, lifted 50 mm, corrected the
gap by a measured local-image hypothesis, and descended under native guards.
One 1-second close reached opening 0.378571 versus empty reference 0.0014. The
same flask rose 49.568 mm and survived approximately 70 mm outward and return
translations. These are run measurements, never replay coordinates or defaults.

The independent local image-goal probe was 2.536 px and FAILED its 2 px criterion.
The pre-existing up-to-3 px exception was used only at a 40 mm hover. No camera
transform, mounting reference, drive capability or actuator guard was changed.

The grasp did not complete stacking: an upward carry hit the numerical wrist
limit before dispatch, and the level destination hover was outside the sampled
workspace under the attachment hypothesis. The flask was returned to its actual
original supported pose, released, and seen remaining on the table. Plan both
grasp and placement before committing to a grasp, including payload and support
uncertainty. New grasp-pair search and all refusals remain in
`microscope/microscope_stack/run08_finger_review/`.

Final unobscured-stage review could not identify the destination flask; operator
confirmation is pending. The earlier destination geometry is therefore an
unconfirmed hypothesis. This is another reason to verify object identity and
both endpoints before grasping, and to recheck after occlusion clears.

These scripts depend on the lab's guarded Python adapters and runtime registry.
In a new place, read its robot protocol, accepted camera calibration, tool model,
vertical and own lease; reselect actual image points and remeasure any invalid
local image map. Never transfer this trial's pixels, arm angles, limits or sizes.
