# visual_lift

**Status: tried** — use instead: Track a body region visible after grasping or use another viewpoint, and validate separation from the support surface.

Evaluate image tracking as auxiliary evidence that a grasped object was lifted.

## Measured results

All four real-image cases returned unknown because the fingers occluded the cap and tracking failed. Twelve tests passed, including image/camera movement, occlusion, NaN and missing reverse tracking; thresholds were not relaxed to obtain success.

## Verdict

Use only as auxiliary evidence; these results cannot automatically approve lift or support.

Tried by review, from a session on 2026-10-13; last updated by review, from a session 2026-10-13.

## Update notes (from the weekly refresh)

- 2026-10-13 (review, from a session): (visual_lift) in_use: Body-image review distinguished three successful grasps and one empty grasp across four recordings previously marked indeterminate by cap tracking. In the live trial, loss of 18 cap features triggered review that confirmed lift; a later re-grasp lift of about 49 mm also received body-image confirmation. Use when the cap is hidden but the body is visible in suitable before/after images; retain an unknown outcome when usable object evidence is absent.
