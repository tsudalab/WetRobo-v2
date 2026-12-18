---
name: align-grasp-direction
description: Adjust an empty gripper so its finger-to-finger line aligns with a reviewed object-face reference in a real camera image. Uses current robot capabilities, bounded axial roll or jaw-preserving pointing changes, guarded execution, and post-motion visual review. Use for physical direction adjustment, including flask-bottom alignment; annotation alone belongs to inspect-grasp-alignment.
---

# Align grasp direction

This method adjusts orientation at a clear hover. It does not perform a descent,
grasp or transfer. Continue those only when they are part of the active request.
Read the active workspace's manipulation protocol and calibration skill first.
Keep the user's camera restrictions and success criteria.

## Observe the actual lines

Capture a fresh, settled image with the current measured pose and aperture.
Use `inspect-grasp-alignment` to retain the original image, image hash, bottom-face
corners and matching actual fingertip landmarks. If that annotation skill is
unavailable, make an equivalent exact-image overlay and record the coordinates.

For a flask, the bottom is the short end face opposite the cap. The reference
joins the midpoints of its two opposing side edges. The finger line joins matching
physical points, such as the midpoint of each visible distal fingertip edge.
Keep raw/rotated image conventions consistent. Record uncertainty when a landmark
is blurred or occluded. Do not replace real finger points with a model silhouette.

## Plan the direction change

Read runtime tool geometry, vertical, driven joints, verified joint limits and
accepted camera calibration. Reuse a passing calibration; an image/model mismatch
does not justify rewriting it.

Prefer a pure axial roll when the public API supports it, the target fits verified
limits, and the current direction has reliable measured response. Image angle is
not wrist rotation angle. Project the current and candidate modeled closing axes
through the accepted camera, and apply only their predicted angular change to the
observed finger angle. Evaluate both equivalent finger-line directions, while
respecting previous stalls and the actual swept path. Do not enable a missing
joint capability or expand limits as an implicit fallback.

If axial roll cannot reach the alignment, consider a pointing change while
preserving the jaw centre, provided a tilt is compatible with the user's task.
If exact vertical pointing is required, a tilted solution does not meet it.
Keep the tilt allowance explicit. At this bench an approximately 15-degree tilt
worked; that is evidence from one scene, not a universal command or limit.

For an axial jaw offset `d`, a proposed tool axis `a` gives flange goal
`current_jaw - d*a`. For a non-axial offset, use the complete candidate rotation
and runtime gripper geometry. Use the public motion predictor with current
feedback and its real compensation/interpolation. Reject numerical pose failures,
joint-bound violations and excessive predicted jaw displacement. Rank feasible
poses by the smallest tilt that meets the task's image-angle tolerance, then by
predicted error. If none meet it, treat the best remaining candidate as a bounded
correction hypothesis, not a successful solution.

The dependency-free [Python API](scripts/direction_alignment.py) provides
`predicted_image_error(...)` and `choose_pointing_candidate(...)`. Read
[references/api.md](references/api.md) for its input contract. It ranks runtime
predictions; it is not a controller or a substitute for motion checks.

## Execute and verify

1. Bind the chosen candidate to its original image, measured pose, aperture,
   runtime geometry and calibration. Refresh and replan if those changed.
2. Verify the whole articulated gripper path with the destination's native
   path checks. A translation-only check cannot validate rotating fingers.
3. Under the caller's own lease, use the public `roll_tool` or
   `move_to(flange_goal, tool_axis=axis)` adapter with its unchanged guards.
   A stall requires fresh diagnosis; do not repeatedly command the same failure.
4. Hold, obtain fresh settled feedback and a new real image, and reselect or
   reliably track the same physical landmarks. Compare actual lines again.
   Report observed angle, landmark uncertainty, pointing tilt and jaw drift
   separately. Model drift is not independent metric metrology.
5. When the user requests success judgment, show the actual overlay and obtain
   that judgment before declaring success or promoting the procedure. If further
   adjustment is needed, replan from the new observation.

## Handoff to grasping: check each finger separately

Parallel image lines establish direction only. Before a descent or close, inspect
both actual distal fingers separately: their tips, intended opposing object
surfaces, vertical overlap, and whether the object is inside the closing gap in
depth. A finger overlapping the object's top/rim in one image is not evidence
that it has reached the outside sidewall. Mark hidden geometry unknown.

In the 2026-10-17 continuation, labowner marked only the image-right fingertip as
touching the flask; the other finger had not reached a useful opposing grasp
position. The arm-load event did not localize that contact. Closing anyway was
empty and shifted the flask. Do not promote this alignment success into grasp
readiness. With one-sided contact, lift clear before changing lateral position,
re-observe the displaced target, and resolve centering/depth or finger-height
asymmetry before another close. Do not automatically substitute a cap grasp for
diagnosing the one-sided body contact.

## Fast start elsewhere

Save a current image and pose; annotate the face and fingers; read the destination
robot's capabilities; generate and check bounded candidates; execute one selected
adjustment; review a new overlay. The reusable part is this workflow and the
geometry/ranking API. A destination needs its own camera projection, public pose
predictor and guarded motion adapter. Never replay this bench's pixels or angles.

## Validated example and limits

Labowner approved the 2026-10-17 post-motion overlay with:
“揃っている。この方法をAPI・スキル化して”. Manual image-angle difference changed
from 21.86 degrees to 0.50 degrees after one public pointing adjustment. Measured
tool tilt from down was 14.33 degrees; encoder/FK jaw drift was 1.74 mm. Native path
and articulated sweep passed, and no robot profile was modified. Only the side
camera was used. The fingers remained open and no grasp was attempted.

The 0.50-degree computed difference is not subdegree measurement accuracy; manual
landmarks have several-pixel uncertainty. This is one operator-approved visual
alignment, not an autonomous replay or cross-lab validation. Site-specific factors
are camera visibility, mounting geometry, reachable tilt and controller response.
The retained trial summary is [references/approved_trial.json](references/approved_trial.json).

Twelve offline API tests passed; replaying candidate ranking on the saved physical
trial selected the same executed pointing candidate. Run `python -m pytest -q tests`
with pytest installed. This software replay does not move or revalidate the robot.
