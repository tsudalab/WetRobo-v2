# head_camera_microtube_grid_review

**Status: interrupted**

Arm-specific gripper overlay, single-camera vertical-edge deck estimate, reviewed image region, local contrast and three rim looks using the existing microtube transfer and rack grid.

## Setup

See carry/right-bottle-from-reviewed-cap/blue_demo_1215, see/rack-holes/blue_demo_1215. Apply workflow.patch to the recorded base for the trial code. Re-select the image regions on new images.

## Measured results

Arm2, blue rack. 5 x 16 visually. Head depth-plane edges 27.4 and 27.2 mm, table RMS 2.37 mm. Projected edges 31.0/30.7. Initial default chose larger stand. Region and contrast recovered partial fits only (5x11, 5x14, 5x13). Final three marked different tubes at 67.0 mm spread. Home arm2-specific overlay visibly displaced. 35 offline tests passed.

## Verdict

Unverified grid addresses, no reach to a tube. Review head/arm2 registration before another trial. Do not use the saved candidate positions.

Tried by labowner on 2026-12-15; last updated by labowner 2026-12-15.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/carry/right-bottle-from-reviewed-cap/blue_demo_1215/method_source`).
