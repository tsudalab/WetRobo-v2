# Reviewed movement and current-view refresh

`reviewed_move_and_capture(session=None, capture_output=..., selections=None,
query=None, limit=7, **changes)` reuses `reviewed_vertical_move` (or the existing
move/search composition) and imports `capture_views` / `capture_and_triangulate`.
No motion, camera, calibration or triangulation implementation is copied.
Common hardware arguments can stay in the existing session's `config`.

## Direct stage calls and measured timing

The lower reviewed movement orchestration now imports `capture_views`,
`plan_vertical_translation`, and `move_reviewed` and calls their functions directly.
All three existing stage receipts, current-state replanning, native/articulated
checks, payload/contact guards and post-motion captures remain in place. The
adapter records `adapter: imported_api`, elapsed time and exception details per
stage instead of subprocess log/exit-code fields. No cached path is reused.

The motivation is the measured `hover217/move/report.json`: 14.109 s total,
including 2.508 s capture-before, 1.626 s planning and 9.974 s movement adapter
(the last includes motion and post-motion evidence). Separate Python startup and
imports were repeated in these stages.

The direct-call implementation passes 63 robot-free lower/fitting tests. A real
connection **plan-only** trial, `import_preview228/report.json` under
`experiments/microscope_to_table_20261024/`, returned `planned`,
`motion_commanded: false`, in 2.451 s: capture 1.781 s, planning 0.240 s,
movement preflight 0.231 s. This is not a matched movement benchmark or evidence
of a ten-second transfer. Lighting was dark, and the trial authorized no motion.
After visibility returned, the actual `lift231` trial used these imported APIs:
23.514 s movement orchestration, including 2.121 s initial capture, 0.238 s
planning, 20.948 s movement adapter (including 0.951 s after-capture).
Native command start to completed hold was 18.978 s; its reported 4.8 s pass
duration is not elapsed wall time. Residual was 3.51 mm, axis error 0.4 degrees,
and `goal_unconfirmed` was preserved. Actual images showed the whole flask
retained. This confirms physical execution through direct imports but supplies
neither a matched speedup benchmark nor a complete ten-second transfer.

```sh
python experiments/cap_rotation/reviewed_vertical_move.py \
  --session SESSION.json --output NEW_MOVE_DIRECTORY \
  --distance-m DISTANCE --motion-phase PHASE --scene-review CURRENT_REVIEW \
  --capture-output NEW_CAPTURE_DIRECTORY --execute
```

The movement adapter already includes immediate post-motion imagery. An explicit
`capture-output` requests the additional current observation formerly invoked as
a separate command. It is optional: ordinary movement retains its existing cost.
Add `--capture-selections POINTS.json` for measurement from the exact newly captured
frames. Selections remain manually reviewed hypotheses, never contact proof.
Optional `--find-api-query QUERY` retains catalog discovery in the same result.

For a later refresh, including after time spent reviewing/planning, use:

```sh
python experiments/cap_rotation/reviewed_vertical_move.py \
  --resume-capture MOVE_DIRECTORY/composition.json \
  --hub-root HUB --arm ARM --capture-output NEW_CAPTURE_DIRECTORY
```

`capture_for_reviewed_move(receipt, output=..., hub_root=None, arm=None, ...)`
also accepts the original reviewed vertical move `report.json`, preserving it and
creating or updating its sibling `composition.json`. Historical receipts may need
explicit hub/arm arguments. Mismatched arm, reused output and simultaneous receipt
updates are refused. This entry does not call motion or require a new scene-review
authorization. Camera capture measures the actual current pose and gripper state.

`stages.move` and its verdict remain unchanged. `capture_history` preserves every
refresh, with `stages.capture_refresh` referring to the latest one. Each stage has
its own timestamp, duration, report, measurements and image links, or error with a
partial receipt path. A fresh image does not certify an earlier movement, settle
an unknown dispatch, or prove attachment/support. Inspect the actual object.

Both importable composition and refresh APIs expose ray tolerance, frame age/span and conditioning
limits as named arguments, forwarding them to the existing measurement API.
No poses, object identities, run paths or camera transforms are embedded.

## Search then refresh in one call

`find_api_then_capture_for_reviewed_move(receipt, query=..., output=..., limit=7,
hub_root=None, arm=None, selections=None, ray_tolerance_m=.005,
max_frame_age_s=5., max_frame_span_s=.5, max_condition_number=100.)` calls the
existing `find_api_for_reviewed_move` then `capture_for_reviewed_move`. Those
adapters import the MCP catalog implementation and current capture/triangulation
APIs. It requires a movement **composition** receipt, including when invoked via
`--resume-capture`; the capture-only API continues to accept a raw move report.

```sh
python experiments/cap_rotation/reviewed_vertical_move.py \
  --resume-capture MOVE_DIRECTORY/composition.json \
  --find-api-query 'independent supported placement reviewed flask base footprint contact' \
  --find-api-limit 4 --capture-output NEW_CAPTURE_DIRECTORY
```

`--resume-find-api` with the same capture arguments calls the same function.
Supply `--hub-root` and `--arm` only when the receipt lacks them, and optionally
`--capture-selections` for reviewed correspondences on the new frames. Query,
output and named measurement limits are validated before either stage. Catalog
failure is retained and capture still runs; capture failure preserves the catalog
result. Each stage persists under the existing receipt lock. The result includes
both histories, stage durations, current arm/gripper measurements, search results
and image links. It never dispatches suggestions or repeats historical motion.

Live validation on 2026-10-24: the command above, using `hover217/move/composition.json`
and new output `current218` under `experiments/microscope_to_table_20261024/`,
returned four support/contact API candidates in 0.922 s and captured current
stationary views in 2.427 s. Current gripper ratio was 0.5271; actual side and head
views showed the whole flask still held above/near the microscope stage. The
original `goal_unconfirmed` verdict remained unchanged. The first catalog hit was
an archived failed experiment, illustrating why search results require review.
No motion or release was requested by this invocation. This proves the search and
fresh-capture composition, not supported placement or a ten-second transfer.
[Actual current views](http://100.64.0.1:8090/analysis/labowner/snapshot-1792788953930144901.png).
The extended lower suite plus fitting composition now pass 63 robot-free tests,
including both CLI forms, ordered calls, independent failures and invalid limits.

Validation: 45 robot-free tests across move, search and capture composition passed.
They cover failure preservation, no movement on refresh, arm binding, receipt
locking, output conflicts including session configuration, and measurement-limit
validation/forwarding before dispatch.

## Live validation, 2026-10-24

`experiments/microscope_to_table_20261024/carry193/composition.json` records an
actual guarded payload translation followed by the imported fresh capture API.
The measured target residual was 1.22 mm, tool-axis error 0.2 degrees, and the
gripper ratio remained 0.5271. The actual side and RGB overview images showed the
same whole flask still retained at its cap and clear of support after the move.
The current head view partly occluded the body; it alone was not the grasp proof.
Movement orchestration took 20.183 s (reported motion pass 4.17 s); the additional
capture took 2.357 s. The code retains `needs_image_review`; this visual review
is separate evidence, not an automatic success upgrade.

[Post-move views](http://100.64.0.1:8090/analysis/labowner/snapshot-1792787336794036430.png)
and the receipt establish the bounded movement/capture composition only. They do
not establish supported microscope placement, a ten-second complete transfer,
rigid attachment under other rotations, or cross-bench replay. Earlier refresh
`current191` took 2.348 s and correctly preserved `carry188`'s `no_valid_plan`
verdict. These paths and measurements are evidence, never replay defaults.
## Capture before a current-relative Cartesian route

The existing `reviewed_vertical_move` now accepts `waypoint_deltas` instead of a
single vertical distance. It calls `capture_views` (or `capture_and_find_api`
with `search_first=True`), then the existing `move_capture_and_mark_event`.
The latter reuses public `Arm.plan_path/move_path`, fresh camera capture and
event-only review. Both complete lower receipts, stage timings, arm/gripper
measurements and image links remain in `OUTPUT/report.json`.

```sh
python3 experiments/cap_rotation/reviewed_vertical_move.py \
  --hub-root HUB --arm ARM --camera head --cameras head side realsense \
  --find-api-query 'current task search terms' --find-api-limit 3 --search-first \
  --output NEW_OUTPUT --waypoint-deltas CURRENT_DELTAS.json --duration-s 2 \
  --motion-phase empty_free --authorization 'Actual current scene review' --dry-run
```

Replace `--dry-run` with `--execute` for an authorized reviewed movement. Each
delta is relative to the flange measured by the lower API at dispatch, not the
preceding waypoint. No route or tool axis is inherited from a session. Optional
`--tool-axis X Y Z` forwards the existing public pointing argument. With no axis,
the lower API preserves its measured current direction. Search hits are evidence
only and are never executed. Object identity/support still require actual image
review; a commanded route and an aperture measurement do not prove a grasp.

The historical `--find-api-query` retains its after-move meaning unless
`--search-first` is present. The function equivalent is
`reviewed_vertical_move(..., waypoint_deltas=[...], find_api_before_query=...,
find_api_limit=3, cameras=[...])`.

After reviewing the returned images, continue only the event stage using
`move_reviewed.py event-review --hub-root HUB --output NEW_OUTPUT/move
--review ACTUAL_REVIEW.json`. This does not replay movement. A null event kind
records an uneventful review; use a native kind for an observed failure.

When a next movement is already planned, add `--previous-event-output
PREVIOUS_OUTPUT/move --previous-event-review ACTUAL_REVIEW.json` to that next
call. The same existing event API resumes with **only** review arguments before
current capture and the new movement. `stages.previous_event` retains its whole
receipt. The previous motion is never replayed, and these arguments are never
inherited from a session. The review describes the preceding images; current
`--authorization` describes the next intended move. `--dry-run` prevents the
new motion but still records an explicitly supplied prior review.

Python callers may alternatively provide `event_reviewer(report)` to review the
new after-images within the call. It is forwarded to the existing lower event
API; returning `None` leaves review pending. Never manufacture a future image
review or assume movement completion means a successful grasp.

Validation: 88 offline tests passed, including a state change during capture,
no-motion planning, interruption persistence, and prevention of output replay.
The real `microscope_to_table_20261024/point468` trial used this exact composition
for an empty-hand 50 mm upward withdrawal with downward pointing. All three
returned images showed the empty fingers clear of the supported flask, pointing
down. Native flange residual was 1.678 mm; full search/capture/move took 12.059 s,
of which movement plus after-capture took 9.066 s. The event-only continuation
recorded the actual uneventful review without another move. This validates that
withdrawal/pointing step, not grasping or the ten-second flask-transfer goal.
Approach466 and approach469 also used this API but displaced the target; their
collision reviews remain failures, not successful grasp evidence.

The prior-event handoff was physically used in `withdraw478`: it recorded the
actual historical approach475 review, captured the current empty closed hand,
then executed a current-relative inward/upward withdrawal. Three returned views
show the empty hand clear above the independently supported flask. Residual was
2.809 mm, total 11.553 s, lower movement/capture 9.187 s. This successful
withdrawal verifies the added handoff; close476 had already failed and was
separately marked `missed_grasp`. A no-event approach review is not a successful
grasp or transfer. `withdraw472` used the same handoff but did not move because
its public pointing plan was unavailable; it is not success evidence.
