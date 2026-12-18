---
name: review-carried-parts
description: Bind carried-part identities to reviewed current camera points when native appearance search confuses small or transparent parts.
---

# Reviewed carried parts

Entry: `experiments/position_calibration/reviewed_payload_parts.py`, context
manager `reviewed_payload_parts(arm, camera, review_path, output)`.
The carry adapter accepts this as `--payload-review`.

Review a fresh real image of a verified grasp. Select a bounded normalized box
and point for each named attached part. Bind the image hash, observation path,
and explicit attachment evidence with `bind_attachment_review.py --payload-parts`.
At the unchanged pose, use fresh SAM masks clipped to those reviewed boxes for
the named labels. Other object searches are unchanged. Native depth boundary
handling, collision margins, full tool/payload sweeps and actuator guards remain.
Inspect the saved actual-image masks before first execution with a new selection.
Never include fixtures or uncertain objects. Rebind after every physical move.

Fast start: verify site camera/lease protocol; acquire a settled observation;
review part identities; bind the review; preview carry and inspect masks; execute
only after all geometry and orientation checks pass; inspect the real result.
Setup time in a new lab has not been measured. Boxes and points are runtime
review inputs, not reusable scene coordinates.

Evidence 2026-10-18: named appearance searches for a transparent flask neck
returned unrelated parts at match 0.803. Point-bound masks correctly isolated
cap, tag and neck in unchanged RGB. Native minimum tool clearance changed from
2.4 mm to 156.4 mm, articulated minimum to 147.3 mm. The complete payload check
still refused a 16.949 mm box clearance, proving fixture points remained.
Three no-hardware tests cover mask bounds, unchanged unrelated searches,
pose-change refusal, context restoration and camera-mask projection.
This is identity correction, not grasp, support or placement certification.
