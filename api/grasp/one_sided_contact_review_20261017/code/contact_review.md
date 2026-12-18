# Operator correction: one-sided fingertip contact

2026-10-17. The operator marked the image-right distal fingertip in the supplied
photograph and stated: 「ここ**だけ**接触中。なぜそれが分からなかったのか反省して次に活かして」.
Source: `/tmp/codex-remote-attachments/00000000-0000-7000-8000-000000000030/05625DC3-D095-4DCB-B99D-CF3947E22E87/1-写真1.jpg`.

The preceding closure finished at opening 0.0043 (empty reference 0.0014).
Post-close upright evidence shows the flask remaining on the table and shifted
rightward. The empty hand then retreated roughly 50 mm before further correction.
No object lift or successful body grasp occurred.

Decision error: a global load event and projected finger/object overlap were
treated as enough to justify an in-place close. Neither established that both
fingers had reached opposing sidewalls or that the body occupied the closing
gap in depth. The earlier user-approved parallel lines established direction,
not grasp readiness. The image-right contact was visible and should have been
reviewed independently from the other finger before closing.

Next attempt: separately review both actual fingertips, intended sidewalls,
vertical overlap and depth uncertainty. When only one finger touches a rim/top,
lift clear, remeasure the moved object, and correct position/depth or height
asymmetry. Do not press farther or repeat closure without resolving that geometry.
Keep single-view ambiguity explicit; encoder opening and torque cannot supply
the missing contact location. The reusable alignment and inspection skills now
include this handoff criterion.

## Recovery checkpoint

After retreat the empty fingers were reopened through the guarded public API.
A fresh local image-motion collection completed without contact; the held-out
model error was 0.786 pixels, but the separate physical image-goal probe missed
by 3.258 pixels (criterion 2 pixels; measured-feedback prediction error 2.525).
The workflow correctly reported `review_required`. This did not change the
accepted global camera calibration. No subsequent approach, descent or close
was dispatched from this failed local map. Final checkpoint is
`recovery_map/image_goal01/pose`: empty open hand away from the tabletop flask.
The body grasp and microscope stack remain unfinished. Further motion needs a
resolved local correction and a per-finger grasp-geometry review; do not replay
the old grasp pixels or the failed closure.
