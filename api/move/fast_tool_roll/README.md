# Maximum angle goal and timing controls

Created 2026-10-22. The proposed hub files extend the public API; `api.patch`
contains changes from the saved installed baseline. `install_reviewed.py` refuses
an altered baseline. Native executor guards and segment bounds are unchanged.

```python
selection = arm.maximum_tool_roll(-1, angle_limit_deg=60)  # read-only
receipt = arm.roll_tool_max(
    -1, camera='head', angle_limit_deg=60,
    segment_duration_s=1, tolerance_deg=1,
    endpoint_review='Actual reviewed task accepts one degree residual',
    max_corrections=0,
)
```

Selection intersects current measured angle, verified runtime/model limits,
FK-derived roll sign and the caller's reviewed angular ceiling. It does not
measure physical hard stops, enable an excluded actuator, or certify cap travel.
The full sweep is checked before dispatch; native faults are not retried.
Failure receipts retain selection and measured progress. Only a duplicate sweep
at exactly the same measured start and first command is omitted; aged scenes and
changed poses still require fresh checks.

`segment_duration_s` is a command interval, not total elapsed time. The executor
still stops and prepares between segments. This is not continuous wrist rotation.
An explicit endpoint tolerance up to one degree is a task criterion; default
half-degree behavior is unchanged. Timing receipts separate initial planning,
fresh sweeps, guarded streams and post-stream settling. Stream time includes
native baseline/hold overhead. Final hold contributes to total elapsed time.

The loaded command is `cap/cap_rotation/turn_and_review.py --session ...
--maximum-direction -1 --review ... --output ...`. Session configuration stores
duration, endpoint tolerance/review and correction budget. `supported_turn_cycle.py`
accepts the same maximum direction and composes reviewed release and empty retreat.
Every new goal needs actual current three-view attachment judgement. Empty resets
use `rewind_empty_wrist.py`; they are excluded from bottle travel.

Tests: run pytest on this directory plus the turn-and-review and supported-cycle
tests in `cap/cap_rotation`. `test_goal_regression.py` rebinds the earlier
goal contracts to the new implementation, not the archived implementation.

Baseline: `cap/cap_rotation/speed01/baseline-latency.json` audits an earlier
16.395-degree loaded trial: 67.351 seconds adapter time, five guarded segments,
approximately 15 seconds logged command phases. Two segments were endpoint
backoff/reapproach after already reaching within one degree.

Physical empty trial `speed01/empty_max_negative/report.json`: selected -60 degrees,
measured -59.568006, remaining -0.431994, reached true. Angle API100.608 seconds:
planning8.875, fresh sweeps25.498, guarded streams56.055, post-stream settling9.082.
Three fresh images show empty pad rotation, unchanged bottle support and no carried
object. Encoder angle is not independently image-measured. This proves maximum-goal
execution and reduced endpoint correction, not improved wall time versus an equal
baseline, nor loaded performance. Continuous five-second full-turn behavior remains
unimplemented; native per-segment preparation/settling is still the main constraint.

## Exact distance acceleration

Closest-pair search now queries the mesh tree from obstacle points within the
same conservative expanded bounding box. The minimum is symmetric; no points,
poses, collision margins or sampling allowances are removed. Both the public
straight-path check and articulated audit use this query. The blocker-image
generator also retains every blocking point while pruning provably distant boxes.

`capture_sweep_inputs.py` saves a read-only live audit's geometry. On saved
6,008-vertex,43,215-obstacle,3,481-pose data,32 sampled poses gave exactly equal
distances: old2.425449s, reverse0.360079s. The full live audit before/after was
234.578975s/48.269559s. These use different fresh depth frames, so their minimum
clearances differ(6.525mm/2.988mm); both correctly refused their configured margin.
The saved-data comparison isolates algorithm equivalence; live timings include
cloud processing. `benchmark_distance.py` always loads the archived baseline.
No end-to-end cap-cycle speed claim follows from this computation benchmark.

## Loaded maximum-goal trial and retained-contact continuation

`speed01/loaded_max_cycle4` selected +60 degrees, with238.425 degrees of command
travel available. The60-degree ceiling is the reviewed experiment range, not a
measured mechanical limit. It achieved28.208005 degrees in44.636 seconds and
stopped on changed gripper aperture. Actual three-view review retained cap
contact and upright bottle pose; the two secondary cameras crop the cap, so only
the side image resolves both pads. Body orientation changed consistently with
the wrist; the numeric angle remains encoder-derived.

The supported-turn wrapper permits an explicitly reviewed inward closure change
up to0.02ratio from the ORIGINAL closure, only with retained opposing contact,
standing support, and at most0.01change from the immediately preceding receipt.
It never resets the cumulative closure baseline. Opening, larger changes, absent
review, empty closure and native faults remain refusals. Each new public roll
still plans from its current measured aperture with its unchanged freshness
check. This is a reviewed continuation, not automatic retry or grasp proof for
lifting. Test boundary, cumulative drift, opening and missing-evidence cases in
`cap/cap_rotation/test_reviewed_closure.py`.

After the first loaded stroke, downward error settled to15.18degrees. The
supported locked-cap continuation explicitly accepts16degrees, separately from
actual screw opening or a true vertical grasp. That choice is recorded in the
run session and is not a default to copy to another bench.

The reviewed continuation `speed01/remaining_cycle2/turn/report.json` requested
31.791995 degrees and measured31.267001 in51.809905 seconds. Endpoint residual
was0.524994degree, but full-orientation2.278degrees, jaw8.416mm and held-joint
2.148degrees exceeded the existing task precision bounds. Its receipt correctly
remains `reached=false`; no further rotation followed. Total encoder travel
across the two dispatched calls was59.475006 degrees in96.446028 seconds of
angle-API time, excluding between-call review and recovery. This is not a
successful one-call loaded60degree goal, physical maximum, or continuous turn.

The five continuation segments spent only4.326seconds in logged command phases.
Executor logs also recorded5.386seconds baseline acquisition,2.562seconds gain
ramps and8.226seconds settling curves. Additional fresh geometry took12.702seconds.
These explain why a one-second segment setting does not make the full stroke
fast; removing native preparation or guards was not attempted. See
`speed01/remaining-latency.json` for the complete phase accounting.

Supported release used the composed cycle, with an explicit support-continuity
review because all cameras cropped the base. Post-release images confirmed the
bottle standing independently with both pads clear. The fixed-axis40mm retreat
plan refused at4.03degrees solver residual; the same high-level movement API with
a reviewed5degree empty-tool pointing change passed and retreated. Its measured
images are in `speed01/empty_retreat2/move/views/`.
# Exact aperture boundary,2026-10-22

The loaded speed360 trial stopped when0.6242857142857143 became0.6142857142857143:
the intended0.01 difference evaluated slightly above0.01 in binary arithmetic.
Fresh-start and goal-backoff comparisons now add1e-12 numerical slack to the
same0.01 criterion. A regression accepts that exact boundary and refuses another
0.000001 beyond it. Torque/tracking/workspace/lease and attachment thresholds
are unchanged. This is numerical boundary handling, not a wider physical limit.
