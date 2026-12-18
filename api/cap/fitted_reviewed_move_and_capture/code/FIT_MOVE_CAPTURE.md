# Current-state fit, reviewed movement and capture

## Fit or refresh, then measure the current hull

`fit_capture_hull.py::fit_capture_and_hull` imports this fitter/refresh API and
`current_view_hull.measure_captured_hull` / `propose_centering`. Each stage's
verdict, numbers and image links remain in one `composition.json`. The exact
post-operation capture is reused; there is no second camera capture for the hull.

```sh
python experiments/cap_rotation/fit_capture_hull.py \
  --receipt PRIOR_FIT/composition.json --output NEW_COMPOSITION
# Review the returned current images and select their full object outlines:
python experiments/cap_rotation/fit_capture_hull.py \
  --output NEW_COMPOSITION --resume --selections CURRENT_OUTLINES.json
```

To begin with a new fitted movement, replace `--receipt` with
`--fit-options CURRENT_FIT_OPTIONS.json`. This JSON contains the normal fitter's
variable arguments, including the reviewed scene, displacement and explicit
`execute` flag; the composition owns its output path. A Python image-review
integration can supply `reviewer(prepared_result)` returning the new outline
selection dictionary and complete the sequence in one function call. Static
pre-movement outlines are refused: the observed flask can pivot while carried.

Before measuring, current pose/aperture must still match the prepared capture.
Frame age (120 seconds for interactive review), frame span, pose/aperture bounds,
pixel padding, centering margin and maximum translation are named arguments.
Resume retains the original thresholds and never repeats the first stage.
Capture failure or uncertain motion prevents the hull stage. Failed hulls retain
all earlier evidence; no automatic retries or motion from centering proposals.
`movement_status` preserves the original movement verdict. The combined status
`needs_hull_result_review` requires checking the new overlays, and never means
support or release has been verified. Promotion still requires successful actual
use of the intended combined workflow.

Actual use on 2026-10-24: `combined279` refreshed the current held pose and reused
those exact frames for the hull and centering, completing in 14.487 seconds
including the image-review interval. No motion was dispatched by this refresh.
`center280` used the new fitted composition and preserved a pre-motion refusal.
`center281` dispatched motion but stopped with the native error "Joint FK target
outside workspace" after partial progress; its settled flange z was 1.1043 m
against the runtime 1.102 m maximum. No guard was changed or retry dispatched.
`combined282` accepted `center281/composition.json` directly and refreshed current
images for the interrupted movement. These runs verify receipt handoff and
preservation of failures; they do not constitute a successful combined physical
trial. No new promotion is requested. The relevant suites pass 112 robot-free
tests. Current displacement proposals and these observations are run evidence,
not defaults for another robot or flask.

`fit_move_capture.py` imports `paired_reach.preview_current_transfer` and
`reviewed_vertical_move.reviewed_move_and_capture`. It fits one current model-jaw
displacement, derives pointing arguments using runtime vertical, then delegates
the fresh plan, guarded movement and capture. It never dispatches joint targets.

```sh
python experiments/cap_rotation/fit_move_capture.py \
  --hub-root HUB --arm ARM --camera CAMERA --reviewed-views CURRENT/report.json \
  --delta-m DX DY DZ --scene-review ACTUAL_REVIEW --output NEW_RUN --execute
```

Omit `--execute` for preview. Fit and movement results, numbers and image links
are retained in `NEW_RUN/composition.json`; reuse of a run directory is refused.
Named limits control nominal plane tilt, jaw error, review age, pose and aperture
agreement. A changed or stale review, failed fit, or ordinary lower-level refusal
cannot authorize movement. An interrupted dispatch is not permission to retry.
The optimized flange position is passed through exactly, with a separately
bounded `--max-command-adjustment-m` from the requested jaw displacement. Small
vertical components are permitted only when the oblique translation as a whole
still meets the existing 10 mm movement minimum.

Nominal body-normal preservation assumes an initially upright, rigidly attached
object. Real cap pivot invalidates that assumption. Current whole-object image
review remains required before and after each carry; no contact, support, release,
automatic identity or placement certification is supplied.

When a current multiview measurement supplies the object's actual direction,
`--source-normal NX NY NZ` (Python `source_normal`) passes it to the existing
pointing fitter instead of assuming runtime up. It must correspond to the
reviewed current images. This constrains that measured direction under a rigid
attachment hypothesis; it does not constrain the whole orientation or prevent
physical cap pivot. The saved result records the supplied normalized direction.

## Refresh from the public result

The fitter already calls reviewed movement and capture in one operation. For a
later observation, use `refresh_fit_capture(receipt, output=..., selections=None,
query=None, limit=7, ...)` instead of locating its internal movement receipt:

```sh
python experiments/cap_rotation/fit_move_capture.py refresh \
  --receipt PRIOR_FIT/composition.json --output NEW_OBSERVATION
# A sequence result is also accepted directly:
python experiments/cap_rotation/fit_move_capture.py refresh \
  --receipt PRIOR_SEQUENCE/sequence.json --output NEW_OBSERVATION
```

Optional `--selections` and named triangulation limits pass through to the
imported capture API. `--find-api-query` and `--find-api-limit` search the catalog
after capture/measurement, including after a rejected measurement.
The actual lower receipt supplies the arm and hub; current state and images are
measured again. A mismatched movement receipt or reused output is refused. No
fitting or movement is dispatched. `--help` only prints documentation.

`NEW_OBSERVATION/composition.json` contains the full original stages under
`stages.source` and the new observation under `stages.refresh`. Its `status`
preserves the historical verdict; `refresh_status` describes the new capture.
`motion_commanded=false` describes this read-only call, while
`historical_motion_commanded` and `historical_motion_outcome_unknown` retain the
source's motion flags. New images do not retroactively confirm a past movement.
Capture failures are saved without retry; CLI success means images are ready
for review, not that movement or placement succeeded. The underlying capture API
also appends its usual history to the stored lower movement composition.

Actual use on 2026-10-24: `refresh252` accepted `sequence247/sequence.json`,
resolved its recorded lower API receipt, and captured the current state after
the later `upright250` motion. The fresh EE was [0.3398, 0.1114, 1.0814] m;
gripper ratio 0.5243, stationary across all three views. Refresh took 3.017 s,
issued no movement, and preserved historical `goal_unconfirmed`. Actual images
show the whole flask still held above the microscope; support/release is not
verified. These are evidence values, not API defaults.

[Refresh252 actual images](http://100.64.0.1:8090/analysis/labowner/snapshot-1792801936700839336.png)

The two modules now pass 82 robot-free tests, including fit/sequence resolution,
no motion replay, unknown historical outcomes, fresh-result and measurement-limit
handoff, failed capture/search, mismatched receipts and output reuse. This proves
the read-only refresh path in actual use; it does not supply the successful
combined physical trial required for a new promotion. No new request was made.

## Find APIs after the operation

Both the normal fitted operation and `refresh` accept `--find-api-query TEXT`
and `--find-api-limit N` (Python: `query`, `limit`). The normal sequence can put
those arguments in its fit-options JSON. No search phrase is hard-coded.

```sh
python experiments/cap_rotation/fit_move_capture.py refresh \
  --receipt PRIOR_FIT/composition.json --output NEW_OBSERVATION \
  --selections CURRENT_POINTS.json \
  --find-api-query 'reviewed support arrival signed load descent' --find-api-limit 4
```

The operation finishes first; then imported `append_api_search` from
`reviewed_vertical_move` invokes the implementation behind MCP `find_api`.
`stages.find_api` holds its query, results, timing and any error. Search failure
does not discard captured evidence, retry motion or change its verdict. Rejected
fits and failed captures can still return search results. Invalid search arguments
are rejected before fitting, capture or a sequence's first movement. Search hits
are suggestions and are never executed. A `--help` invocation runs neither stage.
The earlier refresh search-before-capture order is now capture-before-search to
match this requested workflow; the lower search-before-capture API remains usable.

Actual combined use: `base257` on 2026-10-24 captured fresh current state,
triangulated the reviewed base corner, then returned four catalog hits in one
3.351 s operation. Ray distances were 0.708 mm; the candidate was accepted for
image review, historical movement stayed `goal_unconfirmed`, and no new motion
was commanded. This corrects the prior `base255` corner pairing rejected at
16.080 mm; it does not certify physical support. The source receipt is
`descent254/composition.json`, and all stage evidence is in
`base257/composition.json`. No new promotion is requested: the fitted physical
movement has not yet passed its endpoint criterion or completed a transfer.

The fit and reviewed-movement test suites now pass 90 robot-free tests. Added
coverage checks stage order, rejected fits, capture/search failures, preservation
of unknown motion outcomes, exact argument handoff, and pre-dispatch validation.

## Reviewed first stage and fitted continuation

`reviewed_then_fit_move_capture(output=..., fit_options=..., resume_capture=...,
first_move=None, capture_output=None, selections=None, reviewer=None)` imports the
existing movement/refresh adapters, then passes their exact capture report into
the existing fitter. Choose either `resume_capture` (read-only refresh) or
`first_move` (variable arguments for a new reviewed movement, including its own
scene review and explicit execute flag). Common hub/arm/camera arguments come
from `fit_options`; positions and runtime orientation are never saved as defaults.
The fit options are the existing function's named arguments, including delta,
motion phase and named review/fit thresholds.

Preparation returns `needs_review`. After reviewing its actual images, resume the
same sequence; no source path needs to be copied and the first stage is not repeated:

```sh
python experiments/cap_rotation/fit_move_capture.py sequence \
  --output NEW_SEQUENCE --fit-options CURRENT_FIT_OPTIONS.json \
  --resume-capture PRIOR_MOVE/composition.json
python experiments/cap_rotation/fit_move_capture.py sequence \
  --output NEW_SEQUENCE --resume --scene-review ACTUAL_NEW_IMAGE_REVIEW --execute
```

For a new first movement use `--first-move CURRENT_FIRST_MOVE_OPTIONS.json` instead
of `--resume-capture`. `--capture-output` and `--selections` are optional. The
capture report is bound automatically, and lower freshness/pose/aperture checks
run again before fitting. Failed/unstable capture or rejected triangulation stops
the sequence. An attempted fit cannot be replayed through `--resume`; inspect its
receipt and create a new reviewed sequence. `sequence.json` preserves both full
stage results, their numerical evidence, image links and original verdicts.

A Python caller with an actual image reviewer can supply `reviewer(result)` to
complete the composition in one function call. It must inspect the newly returned
images and return `{'scene_review': ..., 'execute': bool}`. This is an integration
hook, not an implemented automatic vision verifier. A static text string is not
a substitute for reviewing the first stage's new images.

The sequence tests cover exact capture handoff, single first-stage invocation,
both movement and refresh preparation, stale reviews, capture failures, callback
review, preservation of both results, and refusal of repeated dispatch. The two
modules together pass 72 robot-free tests, including interrupted dispatch and
invalid downstream arguments being refused before the first movement.

The combined API was used for `microscope_to_table_20261024/sequence234` on
2026-10-24: refresh of `carry233/move/composition.json`, review of the newly
captured images, then fitted motion and capture. The sequence automatically
passed `first_capture/report.json` to its fitter; resume did not repeat the first
stage. Both stage results are in `sequence234/sequence.json`. The requested
75 mm horizontal displacement produced a native endpoint residual of 9.1 mm
and axis error of 4.7 degrees. The returned `goal_unconfirmed` is preserved.
Fitting/movement/capture took 73.511 s, with 63.225 s between the native movement
receipt's start and completed hold. The native reported pass duration of 3.78 s
is not elapsed wall time. Actual images show the whole flask still retained,
at aperture 0.5243; they do not verify support or release.

[Sequence234 actual after images](http://100.64.0.1:8090/analysis/labowner/snapshot-1792800062443088572.png)

This validates the composition's actual handoff and execution, but not successful
arrival or a ten-second transfer. No new promotion is requested for this
extension until a successful combined physical trial is verified. The existing
pending promotion `20261024-labowner-2139a9` covers the earlier fitted adapter;
its earlier successful trial below does not certify this new sequence.

On 2026-10-24, `microscope_to_table_20261024/carry200/composition.json` executed
30 mm upward plus 80 mm horizontal requested jaw displacement. Fit predicted
4.378 degrees of body-normal change. Actual native endpoint residual was 1.13 mm,
axis error 0.6 degrees, gripper ratio stayed 0.5271, and actual side/RGB views
showed the same entire flask retained and clear of support. Total fit/move/capture
was 24.143 s, movement orchestration 20.001 s, native motion pass 4.32 s, and the
extra capture 1.035 s. This is a successful bounded carry, not a ten-second
complete transfer or verified microscope placement.

[Actual after images](http://100.64.0.1:8090/analysis/labowner/snapshot-1792787809712687318.png)

Eight robot-free tests cover runtime-frame angle conversion, rejected fits,
stale review, lower-result preservation and uncertain-dispatch replay refusal.
They also cover exact fitted-position handoff and refusal of excessive adjustment.
Together with the existing movement suite: 54 tests passed.

The first carry211 was refused without motion because reconstruction from the
original displacement exceeded the workspace bound by 2.69 mm. This exposed the
position handoff defect; it was corrected without changing workspace bounds.
Carry213 then exposed a 29 micrometre mismatch between rounded report positions
and full-precision `ee()`. Conversion now uses the same full-precision reference
as the lower planner. Carry215 passed the original bounds and executed: residual
3.08 mm, axis error1.2 degrees, same0.5271 aperture and visible whole-flask
retention. Its returned `goal_unconfirmed` is retained because the native position
tolerance was not reached; total fit/move/capture22.464 s, native pass3.32 s.
# Search before fit/capture/hull

`fit_capture_hull.py` now accepts `--find-api-query QUERY --find-api-limit N`
on both preparation and `--resume`. The Python equivalent is
`fit_capture_and_hull(..., query=QUERY, limit=N)`. It imports the existing
`append_api_search` adapter, which calls the same `hub.apis.search` implementation
as MCP `find_api`; it does not implement another catalog or select actions from
search results. Each search precedes the requested next stage. Search failure
prevents that stage; resume preserves the saved motion verdict and never repeats
the prepared movement. Queries are supplied for the current question, not fixed
to one run. All search attempts, motion/refresh results, metrics and image links
remain in the single `composition.json` result.

Example, using caller-supplied paths and a current question:

```bash
python experiments/cap_rotation/fit_capture_hull.py \
  --receipt "$PREVIOUS_RECEIPT" --output "$NEW_OUTPUT" \
  --find-api-query "$CURRENT_QUESTION" --find-api-limit 4
python experiments/cap_rotation/fit_capture_hull.py \
  --resume --output "$NEW_OUTPUT" --selections "$REVIEWED_CURRENT_OUTLINES" \
  --find-api-query "$CURRENT_REVIEW_QUESTION" --find-api-limit 4
```

New motion uses `--fit-options CURRENT_OPTIONS.json` instead of `--receipt`.
An actual image-review callback still permits one Python call through the hull
stage; CLI resume is necessary when the caller must inspect newly captured
images before selecting outlines. There is no automatic scene-understanding
claim. Search does not relax freshness, pose, aperture, motion or release gates.

Actual trial on 2026-10-24: `microscope_to_table_20261024/search_hull286` used
search then refresh, followed by search then current-outline measurement on
resume. Searches took 0.877 and 0.870 s; hull/centering took 0.438 s. Total 40.001 s
includes the intervening image review. Both returned four catalog entries. No
motion was commanded in this trial. The previous source's `motion_interrupted`
verdict remains historical; it was not changed into motion success by capture.
The new outlines enclose the retained flask in actual head/side overlays.
Conditional whole-volume margins are -41.570/-35.532 mm for the two measured
support-height alternatives, so stable support/release remains unverified.
The four relevant test modules pass 120 robot-free tests, including search order,
failure before dispatch, invalid arguments and no-replay resume. This extends
the existing method; no new promotion is requested for the motion composition
until successful physical execution is verified.
