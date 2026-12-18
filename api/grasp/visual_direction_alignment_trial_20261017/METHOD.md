# visual_direction_alignment_trial_20261017

**Status: tried**

Evidence archive and experimental runners for the operator-approved original-image flask-bottom/finger-line alignment. Read-only local projection/pointing search, one existing guarded public move_to hover adjustment, and fresh overlay assessment.

## Setup

Experimental runner depends on this workspace's molmo_er_grasp public pose predictor and existing execute_hover_alignment adapter, plus destination hub. For reuse begin with shared method visual_grasp_direction_alignment / skill align-grasp-direction; do not replay saved scene coordinates.

## Measured results

See run01/summary.json and approval.json. Image angle 21.86 -> 0.50 degrees; labowner approved. Trial ranking reproduced by portable API. Side camera only; actual tilt 14.33 deg; FK jaw drift 1.74 mm. Motion executor's legacy 3D alignment fields used initial-axis diagnostics; the hash-bound before/after image reports are the actual visual criterion.

## Verdict

Approved visual trial; no grasp or autonomous replay. All original photos, manual landmarks, predictions, path/motion receipts and operator approval retained.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/grasp_alignment`; left behind: demo/detail.png, demo/source.jpg, run01/after/frame.npz, run01/after/raw.png, run01/after/upright.png, run01/after_overlay/detail.png, run01/after_overlay/source.png, run01/before/frame.npz, run01/before/raw.png, run01/before/upright.png, run01/before_overlay/source.png, run01/pointing_move/articulated-sweep-1792219016154704608.npz, run01/pointing_search/source.png, run01/pre_move_views/side-raw.png, run01/pre_move_views/views-side-1792219001889783670.png).
