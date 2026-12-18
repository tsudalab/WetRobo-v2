# native-cartesian-path-capture

**Status: in_use**

Extend Arm with current-state Cartesian waypoints through the existing native executor; existing move_reviewed composes planning, own-lease motion, attachment monitor and shared snapshot_all.

## Setup

Runtime driven joints and measured initial site rotation, public native path executor and own lease. Existing --preserve-rotation argument; original axis-only callers unchanged. Source patch move/cartesian_path/hub.patch.

## Measured results

Actual body642 empty50mm upward trial after fresh640 and641preview: native6.4764428s; adapter including three-camera evidence9.1235093s; endpoint residual1.5480353mm, full rotation0.8253314deg from measured joints. All camera images show empty hand clear, flask unchanged on table. Forty robot-free tests pass. Historical branch-refusal test corrected to operator-authorized warning behavior; no guard reinstated.

## Verdict

Empty full-orientation translation verified. Joint interpolation between knots can still rotate; full-rotation residual is advisory. Loaded carry and ten-second removal/return remain unverified. No promotion for this extension yet.

## Earlier results and verdicts

- 2026-10-25 (labowner, results): Actual loaded runs path429 and inward436: each public route8.51s, combined adapter+capture11.05/11.07s; grip0.52 unchanged and fresh three-view images show retained flask. table433: public route10.385s, endpoint1.69mm, whole measured approach14.378s. Contact434 stopped about83mm down; bottom near table edge/cable, not supported release. Corrected inward via436. 33 robot-free tests pass.
- 2026-10-25 (labowner, verdict): Useful current-state multiwaypoint carry; no full10s removal/return cycle or arbitrary-flask success established. No duplicated controller, camera or contact-review logic.
- 2026-10-25 (labowner, setup): Entry carry/bottle_to_front/move_reviewed.py --waypoint-deltas CURRENT_JSON --duration-s SECONDS; hub diff in move/cartesian_path/hub.patch. Table approach reads current camera plane and runtime vertical. Commit509a5f6a.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-25.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cartesian_path`).

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (native-cartesian-path-capture) tried: Loaded path429 took 8.506 s motion and 11.047 s adapter time with 2.64 mm residual; inward436 took 8.511 s and 11.073 s with 2.86 mm residual. Images retained the same flask. Promotion 20261024-labowner-60a495 covered successful loaded carries, not complete removal and return. Use for reviewed Cartesian carries where the route and payload envelope are established; continue to time and verify the entire transfer through supported release.
- 2026-10-25 (labowner): what (as this caller put it): Existing Arm.plan_path/move_path and move_reviewed capture adapter, extended with optional current full-rotation objective in the existing pointing solver; no copied controller.
