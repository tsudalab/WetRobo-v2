---
name: carry-reviewed-payload
description: Carry a visually verified grasp through bounded Cartesian and pointing changes, checking the whole object envelope and reviewing each resulting image. Use after a real lift, before separately verified supported placement.
---

# Carry a reviewed payload

Entry: `experiments/microscope_stack/payload_move.py`. The runtime workspace must
also supply its `molmo_er_grasp`, `flask_cycles`, and `position_calibration`
dependencies. This CLI is a guarded experimental adapter, not automatic grasp
or placement certification.

Capture the supported post-close object and measure its support with accepted
camera calibration. Review the whole object silhouette, including hidden parts,
and declare conservative height and padding hypotheses. Verify a real lift in
an unchanged image before any transfer. Opening alone is insufficient.

For each bounded 10--120 mm displacement, provide a fresh reviewed observation,
the supported attachment observation, measured support, and current silhouette
box. The tool checks the unchanged aperture and pose, native path, articulated
tool sweep, and rigid payload envelope before public `move_to`. A pointing
change is supplied as `--axis-reference` JSON containing `tool_axis`; never
replace it with joint commands. `axis_waypoint.py` can interpolate measured
directions and positions as explicit hypotheses, without actuation.

```bash
python experiments/microscope_stack/payload_move.py --hub-root HUB \
  --source POSTCLOSE --support SUPPORT/report.json --review CURRENT \
  --raw-box U0 V0 U1 V1 --height-bound HEIGHT --envelope-padding-m PADDING \
  --delta DX DY DZ --axis-reference AXIS.json --output RUN --execute
```

Inspect the actual flask after every carry: still between pads, rising/moving
with the hand, and clear of the surroundings. Rigid attachment is a hypothesis;
slip or pivot requires remeasuring it. If native and articulated checks disagree,
inspect the saved blockers and replan; a passing payload check cannot overrule
a failed tool check. Do not release until a separate supported-placement review.

Freshly identified carried parts may be passed with `--payload-part-label`.
They belong to the attached envelope throughout the path, rather than stationary
obstacles. Never put the support, microscope, or an uncertain detection in that
list. Review every detected part on the actual current image first.

## Fast start in a new place

Read the site's calibration, vertical, tool and lease protocol; obtain supported
attachment and lift observations; measure an envelope; preview one carry; then
execute and inspect. Setup time across sites has not been measured. Pixels,
poses, depth planes and height hypotheses from this bench are not defaults.

## Evidence and limitations

Run09 on 2026-10-17 visually verified a cap grasp, about70 mm lateral carry, and
about78 mm upward flange motion while changing the tool direction by about30
degrees. Public guards and both tool/payload checks passed. The next route
toward the microscope was refused before dispatch by native path geometry,
despite an articulated pass, and was replanned. This proves bounded carrying
with orientation changes; it does not prove stage placement or zero-start replay.

Later in the same trial, release failed and the flask fell to the table beside
the microscope. Projected bottom/stage overlap and an unclassified load event
had been mistaken for support. The historical footprint audit rejects that
release. In addition, maintaining the same tool axis did not maintain the full
object orientation; axial rotation and possible cap pivot invalidated an
unverified rigid attachment assumption. Revalidate the entire object projection
after pointing or substantial Cartesian moves. The proposed metric release
gate in `experiments/stage_support_review/` remains unproven on hardware.
