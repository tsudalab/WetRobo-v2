# Reviewed move followed by API discovery

`reviewed_vertical_move.py::reviewed_move_and_find_api(session, query=..., **changes)`
reuses `reviewed_vertical_move` and imports `hub.apis.search`, the implementation
behind MCP `find_api`. No motion or catalog algorithm is copied. Search never
executes a returned candidate and never retries a move. Existing single-move
callers remain supported.

Keep hub root, arm and camera in the existing session's `config`. Supply the
current scene review, distance, phase and search query on each call. Optional
lateral displacement and pointing changes remain explicit inputs. The motion
adapter measures current arm/gripper state and captures current images; image
interpretation of the object/grasp still requires the caller's fresh review.
There is no automatic object-contact classifier or saved pose replay.

```sh
python cap/cap_rotation/reviewed_vertical_move.py \
  --session SESSION.json --output NEW_TRIAL_DIRECTORY \
  --distance-m DISTANCE --motion-phase PHASE --scene-review CURRENT_REVIEW \
  --find-api-query QUERY --find-api-limit 7 --execute
```

Use `--plan-only` to omit execution. `--planning-margin-m` is the existing named
threshold; native guards and the lower adapter's bounded-motion limits still
apply. Run once per new trial directory. After interruption inspect the saved
receipt and actual arm state before continuing; changing directories is not
recovery from an unknown dispatch.

The returned `composition.json` contains `stages.move` (all planning, path,
measured-motion and image evidence) and `stages.find_api` (query, results,
elapsed time or error). Its top-level status is the unchanged motion verdict:
catalog success cannot establish motion or visual success. `report.json` stays
the independently reusable motion receipt. A catalog error is recorded without
erasing completed movement. A process interruption leaves a running search
stage and the already durable motion receipt. After reviewing its images, use
the same command's search-only continuation instead of a separate MCP call:

```sh
python cap/cap_rotation/reviewed_vertical_move.py \
  --resume-find-api TRIAL_DIRECTORY/composition.json \
  --find-api-query NEW_QUERY --find-api-limit 5
```

The equivalent importable entry is
`find_api_for_reviewed_move(receipt, query=..., limit=5, hub_root=None)`.
It imports the same catalog API and appends to `search_history` under an
exclusive receipt lock, updating `stages.find_api` to the latest attempt.
It never calls the robot or repeats movement. All original motion measurements,
image links, status and unknown-outcome flags remain intact. Historical images
are not refreshed or treated as current motion authorization. Search errors,
including import errors, are saved as search errors. Older composition receipts
are supported; pass `--hub-root` if their hub module is not on Python's path.
The original `elapsed_s` measures the initial combined call; each appended search
has its own start time and elapsed time. Motion/session/execute flags are rejected
in search-only mode. New moves still require a fresh distance and scene review.

Validation: robot-free tests cover combined evidence, native interruption,
catalog failure, output reuse, invalid inputs and unknown-dispatch blocking.
Physical trial on 2026-10-24: `microscope/microscope_to_table_20261024/composed55`
ran an empty hover approach, captured all three views, and returned seven search
hits in 20.874 seconds total. The controller measured 2.95 mm position residual,
1.7 degrees axis error, no motion fault, and `within_tolerance=false`. Images
show open fingers and the flask still on the table. This proves integration was
exercised, not requested pose attainment, grasp, placement, or a 10-second cycle.
The original receipt says `needs_image_review`; after this finding, the adapter
now explicitly returns `goal_unconfirmed` when native attainment is false or
missing. The historical receipt is preserved unchanged.

Subsequent physical trial `microscope/microscope_to_table_20261024/clear57`
used the combined API for a necessary 80 mm empty upward retreat to clear the
flask and inspect another grasp orientation. It reached 0.95 mm position
residual, 0.8 degrees axis error and `within_tolerance=true`, with no native
fault. All three post-move images were inspected: the fingers are open and clear
of the small flask, which remains on the table. Search returned normally.
Total wall time was 20.701 seconds. This verifies the combined retreat/search
operation, not a 10-second transfer cycle or grasp/placement automation. This
physical result, rather than tests alone, is the promotion evidence (#255, #259).

2026-10-24 continuation validation: 32 robot-free tests passed. The search-only
entry appended a five-hit query to the actual `point159/composition.json` in
0.873 seconds. The saved move was compared with `point159/report.json` and was
identical; the original query remains in history. No robot operation ran in this
validation. This validates continuation on a real receipt, not a new physical
trial of the updated combined entry. No new promotion was requested for this
extension from that search-only check.

The next necessary physical trial, `point166`, used the updated combined entry
for a reviewed fixed-jaw five-degree toward-down correction. It returned motion,
three-camera imagery and catalog results in 14.757 seconds. Native feedback
reported 1.57 mm residual, 0.9 degree axis error, no fault and
`within_tolerance=false`; the result correctly remains `goal_unconfirmed`.
Images show an open empty hand and the flask on the table. No grasp or transfer
was attempted in this trial. This exercises the updated physical composition but
does not qualify as confirmed motion success; no new promotion was requested.
