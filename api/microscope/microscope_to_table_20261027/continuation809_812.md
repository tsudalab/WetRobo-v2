# Continuation 809–812, 2026-10-27

The requested goal remains repeatable microscope/table transfers within ten
seconds per direction. These diagnostic actions are not transfer successes.

- 809: existing TopGrasp -> reviewed_vertical_move composition moved the empty
  hand upward from the measured pose, preserving rotation. Requested 60 mm,
  reported target residual 1.850 mm, rotation error 0.513 degrees, total 11.078 s.
  All-camera images show the flask still independently on the stage.
- 810: automatic positive roll requested 142 degrees and measured 31.727 degrees
  before a joint-6 load stop (5.679 Nm). Recorded a stalled event immediately.
  Subsequent review withdrew the initial finger correspondence: the upper white
  mark was stationary fixture hardware, not a finger. No grasp followed.
- 811: reused actual-moving-finger-review / record_mount with native stationary
  open-close-open, zero wrist turns and record=False. Thirteen frames per camera;
  maximum endpoint joint change 0.00063 rad; final aperture 0.9914. No calibration
  or mount value adopted. Head/side comparison distinguishes moving sliders and
  fingers from the stationary white mark. Distal contact remains unverified.
- 812: fresh images reselect matching moving finger roots as direction landmarks.
  This does not establish fingertip contact. Negative direction is selected to
  avoid the positive wrist plateau. Requested -66.213 degrees, achieved -65.591
  degrees, with no internal stops and 0.239 Nm peak wrist torque. The lower API
  records endpoint_underreach (0.622 degrees remaining); no extra correction was
  commanded just for that tolerance. Final image still does not reliably resolve
  matching distal fingertips, so alignment remains unknown. Hand is empty/open,
  flask still on stage. q6 is now -2.08354 rad; use fresh state for the next action.

## Reuse change

find_api and methods(name='actual-moving-finger-review') confirm that
microscope/microscope_to_table/review_fingers.py is already part of that method.
It now accepts main(argv); record_mount optionally imports it for current
per-camera review_boxes. No image-comparison algorithm was copied. Rendering
errors are retained in the aperture receipt without repeating physical actions.
Five related arm-free tests passed. Trial811 exercised this composition on the
real empty hand.

Operator clarification after this record: successful work should be submitted
even before the ten-second transfer objective is reached. The existing transfer
composition already has pending request20261025-labowner-dfb5b0 (and dependent
earlier requests). Submit the newly successful aperture/review composition811
with its evidence; do not claim that the failed alignment810/812 or repeatable
ten-second transfer has succeeded.

Evidence: fingers811/report.json, fingers811/head-finger-review/fingers.png,
fingers811/side-finger-review/fingers.png, face810/report.json and face812/.
