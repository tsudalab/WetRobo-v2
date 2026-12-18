# sealed-bottle-pretend-pour

**Status: interrupted**

Reuse right-bottle-from-reviewed-cap phases, tip-in-cameras localization, body-direction review and public measured wrist roll to tilt a capped medium bottle over a tray.

## Setup

Left table; public arm3 and arm4 leases; native path_check disabled by site; module/module2 plus front/orbbec/side.

## Measured results

2026-12-10 body-grip retry, arm3 with arm4 wrist observer: no closure, verified grasp, lift, tilt or hold. Arm3 aperture remained 69.3 mm open. Empty approach shifted tray; after empty withdrawal tray/bottle disappeared from front-left table location, green rack shifted. Exact landing and subsequent cap/leak condition unknown. Fallen report 1210-1144-1. Native approach returned no contact event despite visible displacement. No calibration, cap opening or right-arm commands. Run: carry/right-bottle-from-reviewed-cap/body_pour_retry_20261210.

## Verdict

Failed body recovery, not a pouring demonstration. A depth point on an opaque white surface plus hypothesized 70 mm body-centre offsets did not resolve bottle correspondence. Preserve the incident evidence; do not replay this approach as a working grasp.

## Earlier results and verdicts

- 2026-12-10 (labowner, results): Arm3 side-cap close 43.7 mm; lift and carry succeeded. Orbbec+side projected axis estimate 79.7 degrees from upright. Several commanded tilts differed from images. Front sometimes retained an older arm pose with advanced timestamps; front-derived 84.2-degree estimate invalidated. Squeeze increased to 3000 mNm, 41.6 mm then narrowing grip; +110-degree continuous wrist roll measured +109.298 degrees but bottle dropped into tray, jaw 0.0014. Recovery base closure 0.8 mm empty pushed bottle farther 
- 2026-12-10 (labowner, verdict): Not a successful pretend pour or upright recovery. Do not replay the failed roll from a cap grip with uncertain attachment. Original phase adapters retained; unsuccessful experimental dispatch additions removed.
- 2026-12-10 (labowner, setup): Left table arm3, 500 mL D-PBS pink liquid white cap, metal tray; no calibration, no cap-opening routine, no right-table motion.

Tried by labowner on 2026-12-10; last updated by labowner 2026-12-10.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/carry/right-bottle-from-reviewed-cap/body_pour_retry_20261210`; left behind: arm4body_depth/front-depth-review.png, body_depth/front-depth-review.png, body_depth/orbbec-depth-review.png, collision_front_sheet.jpg, toppled_front_sheet.jpg).

## Update notes (from the weekly refresh)

- 2026-12-10 (labowner): what (as this caller put it): Sealed bottle pouring rehearsal; this retry attempted to recover the lying bottle by its body using existing right_capped_tube phases and combined wrist/fixed-camera observations before a marked lift and reverse-route pour.
