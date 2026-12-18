# reviewed-move-capture-and-event

**Status: tried**

Extend carry/bottle_to_front/move_reviewed.py with move_capture_and_mark_event: call existing move_path_and_capture, obtain a post-capture image review, then call the same hub.clips.request backend as MCP mark_event. Resume only event review, never replay movement.

## Setup

Existing-API search found no composition of both steps; reviewed vertical move, fixture return and payload carry remain lower APIs. Entry: carry/bottle_to_front/move_reviewed.py:move_capture_and_mark_event; CLI --record-event and event-review. Implementation commit a81ad6a6.

## Measured results

15 no-arm tests passed, including interrupted/failed event handling, duplicate resume and concurrency. Runtime recovery446_preview read current arm state without execution and returned no_motion/plan_unavailable (60mm upward hypothesis, axis residual2.61893deg). No motion or event dispatched by this trial. Actual movement-plus-event success remains unverified.

## Verdict

Use this composition for the next authorized trial. Robot stopped after approach444 table contact; no further movement. Do not request promotion until this exact combined API succeeds on the real task.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/bottle_to_front`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 837 in `api/move/empty_public_tool_axis_withdrawal/code/`, 3 in `api/carry/deterministic_object_transfer_workflow/code/`, 8 in `api/carry/culture_medium_bottle_front_transfer/code/`.

## Update notes (from the weekly refresh)

- 2026-10-26 (review, from a session): (reviewed-move-capture-and-event) tried: The initial move_reviewed.py extension passed15 arm-free tests but its60mm retreat preview failed before motion. Later TopGrasp compositions completed live event/action trials767 and769 and the empty upward retreat801 with event recording;801 took6.870s for motion and8.048s for move/capture. These results did not establish a new successful loaded transfer. Use for reviewed action/event sequences and interruption recovery, preserving each action's measured outcome and requiring review before classifying the event.
- 2026-10-26 (review, from labowner): (reviewed-move-capture-and-event) Runs existing reviewed motion and capture, pauses for actual-image review, and resumes event recording without repeating the movement.
- 2026-11-07 (review, from labowner): (Capture details and record a reviewed event) Captures requested image regions and records an event tied to the exact reviewed images, including unresolved outcomes.
- 2026-11-07 (review, from a session): (reviewed-move-capture-and-event) in_use: Eight tests and live149 succeeded; commit e3922880 was promoted as promotion20261107-labowner-fc7eb1. Event149 documented held withdrawal, while151 and153 documented unresolved errors. Use to preserve reviewed evidence and outcome distinctions after motion; successful event recording does not certify placement or complete the microscope cycle.
