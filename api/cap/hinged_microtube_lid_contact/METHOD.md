# hinged-microtube-lid-contact

**Status: tried**

Try closing one hinged 1.5mL microtube lid in its rack using closed-finger scoops and inward/downward Cartesian passes, calling existing right_capped_tube phases, reviewedPhase snapshots and detailed_phase metrology. Existing screw-cap rotation loop is not applicable to hinge closure.

## Setup

arm1 only; registered head/phone5 transforms reused; current-scene target, no calibration. Records cap/supported-cap-loop/run_hinged_20261204; no screw-cap loop executed.

## Measured results

Closure not achieved. Tube remained upright in purple rack; no visible collateral displacement. Initial mouth correspondence gave10.086mm ray residual per view; reselected hypothesis0.871mm. Actual fingertip triangulation1.557mm ray residual and approximate few-mm agreement with public geometry. Near-target moves reported1.6–2.9mm endpoint residual and below1deg incremental rotation errors; those do not prove hinge control. Initial lid hanging beside tube changed position, but several folds/presses and a final separately settled press left it open. Final60mm upward withdrawal completed.

## Verdict

Not a working lid-closing method. Small stereo ray residual does not certify correct transparent landmark; one view's apparent upright lid was misleading. Closed-finger pushing did not establish controlled hinge contact or snapping. No new reusable success or promotion.

Tried by labowner on 2026-12-04; last updated by labowner 2026-12-04.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/cap/supported-cap-loop/run_hinged_20261204`; left behind: contact_detail01/detail0/flask-cap-depth-cells.png, contact_detail01/phase/tip/head-raw.png, contact_detail01/phase/tip/head-review.png, contact_detail01/phase/tip/phone5-raw.png, contact_detail01/phase/tip/phone5-review.png, correspondence01/head-plane-review.png, correspondence01/phone5-plane-review.png, detail_head/flask-cap-depth-cells.png, detail_head02/flask-cap-depth-cells.png, detail_phone5/flask-cap-depth-cells.png, lid_correspondence/detail0/flask-cap-depth-cells.png, lid_correspondence/phase/head-plane-review.png, lid_correspondence/phase/phone5-plane-review.png, measure01/lid/head-raw.png, measure01/lid/head-review.png, measure01/lid/phone5-raw.png, measure01/lid/phone5-review.png, measure01/mouth/head-raw.png, measure01/mouth/head-review.png, measure01/mouth/phone5-raw.png).
