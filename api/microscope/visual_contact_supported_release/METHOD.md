# visual-contact-supported-release

**Status: in_use**

Extend existing microscope/microscope_stack/release_reviewed_support.py with --visual-contact-support. Current image review supplies support judgment; native unclassified load evidence is retained unchanged. Imports existing public gripper/capture. No new operator quote or force-only support certification.

## Measured results

Large flask release506 and empty retreat507 verified independent microscope-stage support. Second small flask close531/lift532→native fitted carry540→contact541/543→seat544→fresh support546→release547 opened0.3771 to0.99 in5.302s including settling and all-camera capture. Empty retreat548 visibly left flask on stage. Final image snapshot-1792855377340006658.png. Release545 stale-image attempt did not move. Two no-arm evidence tests; combined targeted suite45passed+16subtests.

## Verdict

Verified supervised supported release for two flasks, not automatic contact classification or ten-second complete transfer. Code a5d3d162, extra live evidence e764eec5. Preserve failures and fresh image judgment. Existing pending request00a159 covered earlier operator-quote mode; new visual-contact evidence is a later extension.

Tried by labowner on 2026-10-25; last updated by labowner 2026-10-25.

## Update notes (from the weekly refresh)

- 2026-10-25 (review, from a session): (visual-contact-supported-release) in_use: Small flask released onto the microscope stage (547/548); open and capture 5.3 s, empty retreat 9.9 s; promotion 3e83b8 requested. Use when support is shown in original pixels; edge-supported releases tipped.
- 2026-11-10 (review, from a session): (visual-contact-supported-release) tried: Release changed aperture from 0.3871 to 0.9914, and retreat imagery showed the flask remaining flat on the table. The preceding disengagement required human microscope relocation. Use fresh placement and post-withdrawal images to establish supported release; report human assistance separately from autonomous recovery.
