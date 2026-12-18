# side_only_microscope_flask_stack_20261017

**Status: interrupted**

Side-camera-only attempt to pick the user-confirmed small tabletop pink-cap flask and stack it on the flask on the microscope, using native Cartesian motion, support-aware path checks, articulated sweeps and local image-motion correction.

## Setup

firstbench arm1 stock gripper, registered side camera only. User excludes overhead. All native torque/tracking/workspace/lease guards retained.

## Measured results

No grasp/lift/placement. One empty close: ratio 0.00142857, baseline 0.0014, ~1.005 s command ramp. Local fit rank 3, held-out error 1.791 px; independent probe image-goal error 0.959 px, measured-feedback prediction error 2.143 px. Later approach touched/pushed source (approx upright cap 649,445 to 664,459); no closure followed. Empty-hand vertical recovery achieved [0.6,34.1,33.6] mm in robot frame, residual 2.26 mm, no load fault. Native stationary mounting diagnostics 55 and 60 degrees (1266/1253 changed pixels) differ from registered42.104deg; no reference changed. Endpoint reach and footprint hypotheses do not establish complete payload route.

## Verdict

Interrupted: actual fingertip/cap depth overlap unresolved despite free-space image calibration. Source remains on tabletop and moved slightly. Require fresh source observation, independently validated tool geometry and actual fingertip alignment before another reach. Parking in progress; final report in run02/final_park.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`; left behind: run01/base/frame.npz, run01/base/raw.png, run01/base/upright.png, run01/support_depth/detail.png, run01/support_depth/regions.png, run01/targets_crop.png, run02/aperture/observation/frame.npz, run02/aperture/observation/raw.png, run02/aperture/observation/upright.png, run02/base/frame.npz, run02/base/raw.png, run02/base/upright.png, run02/close-1792205949720384847/er-close-after-1792205953600151641.jpg, run02/close-1792205949720384847/er-close-after-1792205954039198840.jpg, run02/close-1792205949720384847/er-close-before-1792205949744258940.jpg, run02/contact_detail.png, run02/contact_retreat/before.png, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-first.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-worst.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973.gif).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4 in `api/microscope/microscope_flask_stack_preflight/code/`.

## Update notes (from the weekly refresh)

- 2026-10-17 (review, from a session): (side_only_microscope_flask_stack_20261017) interrupted: A cap grasp and lift were visually verified. Carry planning remained unresolved near the microscope base, so stacking was abandoned and the flask was returned to the table and released. This run establishes grasp, lift and table return, but not successful transport to or support on the stacking destination.
