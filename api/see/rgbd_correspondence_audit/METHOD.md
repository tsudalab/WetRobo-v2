# rgbd-correspondence-audit

**Status: tried**

Read-only frozen RGB-D native-cell and discontinuity overlays plus a synthetic publication-interleaving reproduction using the actual hub snapshot reader.

## Measured results

Run11 side RGB 720x960 / depth192x256 mapping reviewed at scale3.75 with both rotated90CW for display. Large opaque contours broadly agree; left-finger patch depth changes .98145 to .84814m after correction while right changes .91455 to .92212m. Left-finger depth contour absent/blended before correction, visible after. Real vision.snapshot accepts synthetic new-RGB/old-depth pair with unchanged metadata counter. No proof race occurred in archived trial. No hardware motion.

## Verdict

RGB pixel containment is insufficient to assert finger or transparent-flask surface depth. Jaw-centre depth/control gate remains unverified. Fix generation-atomic publication and establish native pairing; retain confidence and validate surface identity before using depth feedback.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/rgbd_correspondence`; left behind: run11/correspondence-detail.png, run11/correspondence-overview.jpg, run11/depth_body_hover-detail.png, run11/depth_body_hover-overview.jpg, run11/depth_hover_corrected-detail.png, run11/depth_hover_corrected-overview.jpg, run11/depth_hover_repeat-detail.png, run11/depth_hover_repeat-overview.jpg, run11/depth_pointing-detail.png, run11/depth_pointing-overview.jpg, run11/final-detail.png, run11/final-overview.jpg, run11/start-detail.png, run11/start-overview.jpg).

## Update notes (from the weekly refresh)

- 2026-10-18 (review, from a session): (rgbd-correspondence-audit) tried: Unrotated RGB at 720×960 and depth at 192×256 used a 3.75 scale in both axes. No gross pixel-mapping failure was established, but finger-surface correspondence was unreliable and mixed-age RGB-D publication was reproduced; its occurrence in the saved trial remained unproven. Use to distinguish coordinate mapping, surface-measurement and temporal-pairing failures. Use instead: Require matched capture pairs and surface-consistent depth before relying on depth-derived motion..
