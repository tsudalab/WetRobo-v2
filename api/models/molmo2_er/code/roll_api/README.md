# Mounted-tool roll API

Reviewed workspace patch, applied to the shared hub by the root agent on
2026-10-12. **No profile changes, hardware motion, capture or controller
construction were performed.** The installed public-wrapper smoke test passed
for both methods; evidence is `public_smoke.json`. Current
`arm1` lacks driven joint index 5, so both public methods refuse before camera/FK
work. This patch never enables a joint or changes a registry file.

```python
plan = arm.plan_tool_roll(angle_deg=84, camera="side")
result = arm.roll_tool(angle_deg=84, camera="side")
```

Positive angle follows the right-hand rule around the mounted tool's local z.
These are public Cartesian-tool operations; the adapter alone derives the sixth
hinge target. Existing `move_to`, `move_by` and fixed joint-6 behavior are unchanged.

`tool_roll.py` is the reviewed source. `build_patch.py` snapshots
the shared baseline and produces `proposed/hub/` plus `code.patch`. It changes
only `hub/tool_roll.py`, two lazy `Arm` wrappers in `hub/motion.py`, and optional
rotational-snapshot rendering in `hub/refusal_video.py`. Baseline copies are for
review and translation-renderer regression tests, not replacement deployment.
Do not rerun the builder against the already-patched shared source: its original
baseline and patch are intentionally retained as the application record.

The capability gate requires driven joint 6, the registered stock Piper tool,
an axial jaw offset, a limited sixth model hinge, and a verified command range.
Either `limits.tool_roll_joint_rad` with `tool_roll_limit_source`, or a full
`joint_position_rad`/`joint_position_source`, must be present. The explicit range
is intersected with the runtime FK model. Missing command bounds cannot silently
fall back to MJCF. `limit_profile_proposal.json` contains a software-limit proposal
only; its sources do not prove physical drivability or read the active instance.

Before dispatch, FK checks the hinge's sign, every sampled orientation and fixed
jaw position. Saved runtime-model perturbations in `runtime_fk_audit.json` found
positive q6 to be positive mounted-z rotation and jaw displacement below 2e-16 m;
this proves the model relationship, not an energized actuator response.

The preflight captures one obstacle frame and uses public `clearance.obstacles`
with the existing support/ignore behavior. It sweeps the unrounded mounted
`tool_parts` vertices at measured opening. Maximum vertex travel between samples
is 1 mm; an additional 1 mm allowance preserves the normal 20 mm margin. This is
the hub's surface-vertex/depth-cloud check, not a continuous triangle collision
or occlusion-free environment model. The full requested roll is checked before
the first command. Rejections retain exact rotating world-mesh snapshots, the
cloud and rendered refusal evidence; they are not images of actual movement.

The dispatch path checks the captured scene age, start joints, finger opening and
active load guard when support contact is permitted. Balanced segments are at
most 0.14 rad and respect smaller runtime limits. Targets hold the original
q1–q5 values. Every segment goes through `arm._stream`, including its existing
lease, torque and 30 Hz tracking guards; exceptions propagate unchanged. After
each segment, measured q6 must respond in the requested direction with at least
25% of requested progress and 0.005 rad. Endpoint underreach is recoverable:
the next command uses the measured remaining angle. Final endpoint tolerance is
0.0087266463 rad, exactly the existing 0.5-degree full-orientation tolerance.
Between segments, full orientation must match the orientation predicted from
actual measured q6 (not the unachieved command) within 0.5 degrees,
jaw position within 2 mm and held joints within 0.003 rad. These additional checks
are **between segments**, not an added 30 Hz pose guard. Orientation and jaw are
encoder-plus-FK results, not independent visual measurements. Failed feedback
does not dispatch the next segment, and no stop is suppressed or retried here.

Tests cover a capable mock arm, disabled capability, unknown/mismatched limits,
non-axial geometry, missing/wrong/partial sixth-joint response, held-joint drift,
full-orientation mismatch despite good encoder response, unchanged torque-stop
propagation, stale start, invalid timestamps/opening/segment limits, support-load
guard requirement and collision at an intermediate rotation. Ordinary translation
refusal rendering is pixel-identical to the snapshot baseline. A 0.15 rad request
is split into two 0.075 rad segments to avoid leaving a deadband tail.

```bash
# Reproduction against the pre-application baseline only:
python3 experiments/molmo_er_grasp/roll_api/build_patch.py --hub-root /home/user/src/google/wetrobo-hub
python3 -m pytest -q experiments/molmo_er_grasp/roll_api/test_tool_roll.py experiments/molmo_er_grasp/roll_api/test_roll_review.py experiments/molmo_er_grasp/roll_api/test_refusal_renderer.py
git -C /home/user/src/google/wetrobo-hub apply --check /home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp/roll_api/code.patch
```

Validation before application: 24 tests passed and `git apply --check` passed.
The post-application smoke import verified the actual shared `hub.motion.Arm`
and `hub.tool_roll`, with no state reads or actuator dispatch.

The incremental `precision.patch` was separately tested (27 tests), checked and
applied to the shared module on 2026-10-12 under the root agent's authorization.
It unifies the q6 endpoint and loop-completion tolerances with the existing
0.5-degree full-orientation tolerance and records explicit failed criteria and
tolerances. It changes no native torque/tracking, direction-of-response, held
joint or jaw-position guards. `precision_public_smoke.json` confirms disabled
runtime capability remains refused through both installed public methods.

The commissioning trial moved q6 by 0.0445931 rad for a 0.05 rad request. Its
0.0054069 rad residual was only 0.30979 degrees, so the original 0.005 rad test
contradicted the already-accepted full-orientation precision. Exact mesh review
found maximum distance to the roll axis 73.0565 mm, including housing: a 0.5-degree
pure-roll error moves any vertex at most 0.63754 mm. The observed underrotation
stayed inside the checked sweep. This bound does not apply to arbitrary-axis
rotation or jaw translation; full-flange-radius arbitrary rotation could exceed
1 mm. The trial's subsequent saved state agreed with its held endpoint after
35 seconds to 1e-5 rad recording precision. Evidence is in
`../run10_roll/endpoint_precision_audit.json`; original trial refusal is preserved.

`feedback.patch` was then separately reviewed, tested and applied to the shared
module under explicit root authorization. Validation: 62 tests passed, including
independent correction-loop review, exact-distance equality cases and the
unchanged translation-renderer regression. Shared module SHA256 after application:
`cb21c6fd7fb4a677ec252ca59b96308f48af31c5dc71d2e153d2f592bcd70b11`.
Installed public-wrapper smoke remains in `feedback_public_smoke.json`.

Self-correction is bounded by 64 total guarded segments and three deadband
backoff cycles by default. A remaining angle between 0.5 degrees and the 0.02 rad
tracking deadband triggers a fresh sweep, then an internal 0.025 rad backoff
(limited to the original swept interval) and reapproach. If that interval lacks
a trackable backoff, the API returns a precise refusal. Completed correction
cycles must improve the residual by at least 0.001 rad unless already within
tolerance. No-response, reverse motion, insufficient progress, substantial
command overshoot, measured q6 outside the original swept interval, jaw drift
and inconsistent orientation remain failures. Every command holds q1–q5 at
their original values. Native exceptions still propagate without suppression.

Before subsequent segments, scene age over ten seconds triggers a fresh sweep
of the remaining path; a replacement scene older than fifteen seconds refuses
the next segment. Every deadband correction also gets a fresh sweep. These are
checkpoint updates, not continuous visual tracking during a segment. Reports
retain every measured response, recoverable command residual, correction cycle,
scene refresh, tolerance, budget and failed criterion.

The distance optimization removes only exactly duplicate mesh vertices (no
rounding). An exact nearest-distance seed bounds a conservative obstacle box;
all remaining unique vertices are queried against every cloud point that could
beat that bound. This preserves the global minimum and its actual mesh/cloud
pair, while avoiding exhaustive queries against distant irrelevant points.
Tests cover duplicate vertices, unsampled closest vertices, zero/tiny distances,
ties and randomized clouds. The original patch and precision baseline are
retained; do not regenerate them against the now-updated shared source.

Physical capability clarification and hub review remain separate from this
implementation. Nothing here treats a registry edit as evidence that a welded
or disabled joint can move.

After application, `smoke_public_wrappers.py --hub-root ... --output ...` imports
the installed shared `Arm` methods but uses `Arm.__new__`, without `__init__` or
an RPC client. It requires the actual profile still to omit joint6, traps every
state/stream call, and verifies both public wrappers return the capability error.

Run12 (`../run12_reverse_range/`) confirms a larger negative turn: -45 degrees
requested, -44.501 degrees retained, 0.499-degree endpoint error. Eleven guarded
segments included two internal backoff/reapproach cycles. Peak joint6 torque was
0.27124 Nm, other five joints were unchanged, and there were no native faults or
torque strikes. All rotational geometry checks passed; the profile was restored.
This demonstrates reverse motion and API self-correction, not a completed grasp.
The fresh image-axis solution wanted -79.385 degrees; its full endpoint lies
outside the conservative registered limits, so only the explicit -45-degree
partial goal was sent. `align_tool.py --direction negative --max-turn-deg 45`
preserves direction and bounds, and records the unachievable full roll separately.
There is no fallback to the positive direction that previously stalled.

Continuation: an additional -15-degree request retained -14.026 degrees after
settling. It stopped at `correction_no_bounded_progress`; its peak q6 torque was
0.24153 Nm, with no native fault or geometric refusal. Combined retained reverse
roll was -58.527 degrees. A subsequent public tool-axis hover adjustment, checked
against URDF/MJCF intersection plus both hub path and exact articulated sweep,
reduced the estimated support-plane closing-axis error to 0.839 degrees. Full 3D
error was 6.691 degrees (closing-axis tilt 6.639 degrees), measured pointing error
1.2 degrees, jaw drift 5.098 mm. These orientation errors use measured FK and a
manual image-axis/planar hypothesis, not independent image metrology. The API's
strict 1.5 mm Cartesian tolerance was not met (2.76 mm flange residual). The
flask remains on the table and must be freshly localized before descent.
See `../run12_reverse_range/alignment_sequence.json` and actual checkpoint GIF.
