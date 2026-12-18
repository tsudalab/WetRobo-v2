# Capture and review an event

`capture_views.py::capture_and_mark_event` extends the existing
`move_reviewed.move_capture_and_mark_event` with capture-only operation. It imports
the existing snapshot/search APIs and the same `hub.clips.request` backend used by
MCP `mark_event`. No camera, event recorder, controller or visual classifier is
copied into this entrypoint.

```sh
python3 experiments/molmo_er_grasp/capture_views.py \
  --hub-root /path/to/hub --output /path/to/new-observation \
  --arm arm1 --cameras head side realsense --review-event \
  --search-first --find-api-query 'current task and observation'
```

The query and search are optional. The command emits `event-request.json` with
the exact captured image links. Its reviewing agent writes `event-review.json`
containing `views` (the emitted source receipt), `kind` (a native event kind or
JSON null for no event), `note`, and optional `task` and `observed_at_s`. Review
the actual images; a gripper ratio alone does not identify a grasp or an error.
This file handoff is agent image review, not a request for human permission.

Python callers can pass `reviewer(result)` to perform the same handoff in one
function call. `report.json` returns current arm/aperture, capture and optional
search results, timings, original images, review and event recording outcome.
Individual lower APIs remain callable. No run pose or object coordinate is fixed.

After interruption, `--resume-event /path/to/review.json --output SAME_OUTPUT`
resumes event recording only. It does not recapture or repeat a recorded or
uncertain event dispatch. A historical timestamp does not guarantee the video is
still in the recorder's buffer.

Validation, 2026-10-25: seven arm-free integration tests cover both search modes,
ordering, captured-image identity, no-event review, capture failure and resume
after successful or uncertain recording. Live `contact602` recorded the reviewed
collision via this composition; `body608_current` captured and reviewed the actual
empty hand with no new event. The former was a failed grasp approach, not a
successful transfer; video-buffer coverage was not verified. No promotion or
ten-second transfer success is claimed.

```sh
python3 -m pytest -q experiments/molmo_er_grasp/test_capture_and_mark_event.py
```
