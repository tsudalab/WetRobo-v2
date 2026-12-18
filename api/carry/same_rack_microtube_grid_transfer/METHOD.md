# same-rack-microtube-grid-transfer

**Status: tried**

Agent-reviewed indexed rack transfer composed from rack_holes.grid, tip_in_cameras, grip_cap, top_down_reach and hub.routes. Entry carry/right-bottle-from-reviewed-cap/microtube_grid_transfer.py.

## Setup

Only arm3 leased/moved. Existing accepted side/front calibration used; module wrist verifies empty hole. No calibration, new motion restrictions or Slack post.

## Measured results

2026-12-11 arm3: green rack row4,col3 to previously empty row4,col0, upright after release and arm retreat. Held10.4-10.5mm;37.0mm extraction;23.9mm successful seating. Rack shifted; additional former corner upright tube disturbed (suspected knockover1211-0033-1). First seat load rise1.451Nm backed off. Corrected actual tip alignment succeeded. Three-point route reverse completed; park visibly folded but reached=false0.0494rad residual.

## Verdict

Transfer demonstrated with image review and collateral disturbance; not a clean autonomous replay. Grid indexing worked; openness and semantic matching require actual image review. Existing native park residual reported, not altered.

Tried by labowner on 2026-12-11; last updated by labowner 2026-12-11.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/carry/right-bottle-from-reviewed-cap`; left behind: green_transfer_20261211/background.pkl, green_transfer_20261211/finish01/placed_tube/eye.jpg, green_transfer_20261211/measure02/eye/eye.jpg, green_transfer_20261211/measure03/eye/eye.jpg, green_transfer_20261211/orient02/aim.jpg, green_transfer_20261211/placement_measure01/destination_eye/eye.jpg, green_transfer_20261211/placement_measure01/held_tip/eye.jpg, green_transfer_20261211/tip_hover03/held_tip/eye.jpg, green_transfer_20261211/tip_hover04/held_tip/eye.jpg, purple_transfer_20261211/measure01/eye/eye.jpg, purple_transfer_20261211/measure02/eye/eye.jpg, purple_transfer_20261211/review_measure01/head.png, purple_transfer_20261211/review_measure01/phone5.png, purple_transfer_20261211/review_measure02/head.png, purple_transfer_20261211/review_measure02/phone5.png, purple_transfer_20261211/review_measure03/head.png, purple_transfer_20261211/review_measure03/phone5.png, purple_transfer_20261211/review_measure04/head.png, purple_transfer_20261211/review_measure04/phone5.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 492 in `methods/right_table_microtube_relocation/code/`, 69 in `methods/sealed_bottle_pretend_pour/code/`, 1715 in `methods/right-bottle-from-reviewed-cap/code/`, 378 in `methods/left_table_capped_tube_righting/code/`.
