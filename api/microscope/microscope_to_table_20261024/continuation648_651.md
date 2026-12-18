# Continuation 648–651 (2026-10-25)

Goal remains microscope/table transfers in ten seconds per leg. Neither leg
has been demonstrated at that speed. The small pink-cap flask remains on its
side on the table, independently supported; hand open, empty and stationary.

## Existing API extended

`grasp/grasp-from-above/scripts/grasp_from_above.py` now exposes
`TopGrasp.act_and_find(action, query, limit, continue_with=None)`. Existing CLI
`--find-api-after-query` calls it. Stages import the existing catalog API and
call existing grasp actions; no copied motion/vision implementation. Optional
continuation receives actual first action/search results and explicitly invokes
the next action. A new approach needs a fresh TopGrasp run; closure resumes its
own reviewed run. No search suggestion executes itself, no uncertain action is
replayed, and all stage receipts/timings/image links share `api_sequence`.

83 robot-free tests passed, including catalog failure, partial first action,
continuation, exception persistence, face-correction receipts and image detail.
Directives120 and121 acknowledged. No promotion requested for these additions.

`--face-auto-roll` imports the existing image-directed axial roll composition
inside TopGrasp. Both axial and pointing adapters now use the selected face
camera. Failed detail publication can retry publishing the same pixels.

## 648: actual axial correction, then honest partial result

Run `body648_axial_face`. Reused existing `HubAlignmentAdapter`, not guessed
screen-angle-to-wrist motion. Requested47deg in3s, achieved37.3029996deg;
remaining9.6970004deg. Stream8.3607502s; full native operation9.6569915s.
Native `reached=false`, endpoint_underreach, internal_stops0. Final TopGrasp
status `face_correction_interrupted`; no descent or closure. Approximate actual
projected face alignment accepted on fresh side pixels, not native angle success.
Both pads remained offset from body. Preserve this orientation during centering.

Final q: [-.82247,1.53863,-.54864,-.57275,-.53046,-.9364],
ee [.2138,-.1198,.9369], aperture .9914 at measured status1792867858.62.
These are historical evidence, not replay commands. Own labowner lease was active.

Image: http://100.64.0.1:8090/analysis/labowner/snapshot-1792867936410519424.png

## 649: real review/search composition

Run `body649_review_search` used the new `act_and_find` through the CLI.
Fresh head/side/RealSense review, no physical movement. Result
`needs_contact_review`; pointing error65.5846535deg, explicitly reviewed75deg
criterion for oblique BODY inspection, not lid handling. Side approximate face
alignment retained. Search returned in0.762838s. Action44.794025s includes agent
image-selection time; do not count this as a fast grasp/transfer.

Combined receipt:
`body649_review_search/grasp-search-1792868096797516367.json`.
Image: http://100.64.0.1:8090/analysis/labowner/snapshot-1792868100759841856.png

Only observation/search ran successfully. Three-stage continuation is tested
offline, not yet successful on the physical transfer. No new promotion eligible.

## 650–651: correspondence problem diagnosed; no translation executed

650 uses existing capture/measurement/native-path-preview composition with
preserve_rotation. Head pixel429,670, on the near pad silhouette, returned table
depth: height5.05mm. Far pad pixel432,619 returned120.64mm. This apparent span
is inconsistent with the observed open hand, so its relative-path preview MUST
NOT be treated as a measured pad-midpoint approach. Planned delta was
[-.012895,-.006504,.002201]m only; no motion executed.

Sampling inside the near black pad at415,658 and405,654 still returned table
heights1.73mm and1.37mm. Far pad interiors returned139.55/158.98mm. Black-pad
depth is unreliable in this view; averaging its background depth into a jaw
centre is wrong. Body20mm height in these files is an explicit hypothesis.

651 reused capture+search+triangulation. Proposed near-pad correspondence:
head429,670 and side247,346. Ray residual10.98653mm in each view, condition2.1700,
`usable_candidate=false`. No movement. Recheck actual landmark correspondence
or use the other actual finger/accepted current relative-image workflow. Do not
change accepted camera registration merely to fit this point. Head/side
registration was previously passing; RealSense robot transform remains refused.

No live processes remain after these scripts; no stop request was issued.
