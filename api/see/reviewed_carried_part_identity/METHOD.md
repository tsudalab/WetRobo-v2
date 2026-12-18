# reviewed_carried_part_identity

**Status: in_use**

Pose-bound fresh point/box SAM identity resolver for explicitly reviewed carried parts; entry calibrate/position_calibration/reviewed_payload_parts.py:reviewed_payload_parts, carry adapter --payload-review. Leaves native guards and obstacle construction unchanged.

## Measured results

Run04 carry6_preview: reviewed cap/tag/neck masks correct. Native tool clearance156.4mm, articulated147.3mm; payload16.949mm below required21.126mm correctly refused with box retained. Three no-hardware tests passed. No placement certification.

## Verdict

Use for reviewed same-pose attached parts when appearance search misidentifies small transparent parts. Rebind after motion and inspect first mask preview.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/review-carried-parts`).
