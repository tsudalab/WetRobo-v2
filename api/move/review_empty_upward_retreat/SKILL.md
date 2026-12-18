---
name: review-empty-upward-retreat
description: Diagnose an empty gripper already inside the usual planning margin and review a bounded upward escape.
---

Use only with an observed empty, open gripper, own lease, accepted camera and
fresh native/nominal articulated checks. This is an explicit exception to the
ordinary planning margin at an occupied start, never to runtime guards.

`calibrate/position_calibration/clearance_retreat.py` requires a 25 mm minimum
upward flange component and an 80 mm maximum displacement. Before crossing the
ordinary margin, clearance must never fall below its initial value; a 0.1 mm
nearest-vertex oscillation allowance is an experimental review hypothesis.
After crossing it must remain above the margin and finish at least 5 mm beyond.
Apply the articulated sampling allowance. Reject target/support-contact modes.
These numeric limits are conservative experiment bounds, not measured accuracy.

Use `move_capture.py --review-empty-upward-retreat` with measured runtime axes
and a fresh reviewed direction. Any attached-part masks must be pose-bound and
visually exclude external objects. Review the settled image and measured result.
Do not use for a payload or as ordinary approach permission.

2026-10-18 evidence: camera-near flask run02/escape_up_left3 passed this review.
The public move achieved approximately [29.9,34.6,32.9] mm robot-frame change,
2.52 mm endpoint residual and 0.5 degree pointing residual. The fresh image
showed the empty fingers lifted away; the flask remained upright. This was a
continuation recovery, not a flask transfer or zero-start replay.

Fast start elsewhere: inspect runtime vertical/tool, identify the actual source
of the refusal, search a bounded empty retreat, run both fresh checks, then
review actual motion. Never reuse this bench's pixels or poses. Site setup and
clean replay time are not established. Eight pure predicate tests cover initial
approach, re-entry, missing margin, nonfinite values and vertex oscillation.
