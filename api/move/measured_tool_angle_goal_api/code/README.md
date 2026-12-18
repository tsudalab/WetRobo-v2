# Measured tool-angle goal API

`Arm.roll_tool_by(angle_deg, camera, **options)` reaches a signed relative tool
angle from measured joint feedback. One call fixes one unwrapped endpoint;
normal underreach is corrected within the original checked angular interval.

```python
from hub.motion import Arm
from hub.tool_roll import ToolRollRefused

# Own lease, runtime rotation capability and reviewed scene are prerequisites.
arm = Arm("arm1")
try:
    result = arm.roll_tool_by(30, camera="side", timeout_s=120)
except ToolRollRefused as exc:
    result = exc.report
print(result["reached"], result["achieved_angle_deg"], result["remaining_angle_deg"])
```

The runtime must register the sixth joint and its command limits. The API neither
enables a joint nor changes its profile. Angle inputs are degrees about mounted
tool z, positive by the right-hand rule. Supported requests are at least 0.02 rad
in magnitude and at most one full turn; every request must also fit the actual
registered interval. A request for 360 degrees is not reduced to zero. Planning
checks the whole swept interval before any segment. Current physical ability to
perform a full turn is **not established** by these software tests.

Options:

- `tolerance_deg=0.5`, in `(0, 0.5]`: required measured endpoint tolerance.
- `timeout_s=120`: budget including planning, checked before each further
  segment. An active guarded segment is allowed to finish/stop; this is not a
  hard wall-clock cancellation or a total-duration request.
- `segment_duration_s=2`: duration of each internal movement, not total time.
- `max_segments=64`, `max_corrections=3`: finite movement/correction budgets.
- Existing geometry/contact options retain their original checks.

Success requires stable feedback after `hold()` and is verified again, including the measured unwrapped angle,
other-joint drift, tool orientation, jaw position and gripper opening. The receipt
contains `reached`, signed `requested_angle_deg`, `achieved_angle_deg`,
`remaining_angle_deg`, `elapsed_s`, `failed_criteria`, and underlying evidence.
Angles are `None` when a trustworthy start/target was not established. A failure
raises `ToolRollRefused` with this receipt in `.report` and retains the originating
exception as `__cause__`. No guard refusal is retried. When a stream was attempted,
the API attempts to hold even on unexpected driver or vision failures; failed
holding/measurement is explicit and cannot become success.

This uses the existing segmented executor. It does **not** implement uninterrupted
360-degree travel in five seconds, remove the 0.15-rad executor guard, or establish
that an attached cap rotated without slipping. Those are separate capabilities.

## Integration and validation

`proposed/hub/` contains the new implementation and public Arm method;
`baseline/hub/` preserves the exact inspected source for the patch. The live hub
receives only those two reviewed files after tests pass. `api.patch` is the same
change for review/application to a matching baseline; do not overwrite a newer
hub implementation with the archived full files.

Run without hardware:

```sh
python -m pytest -q experiments/angle_target_api
```

2026-10-20: 64 mocked tests passed, including the existing roll regressions and
new goal-API cases. Coverage includes signed underreach, full-turn accounting,
range refusal before motion, disabled joints, unchanged legacy guard exceptions,
partial-motion receipts, timeout, stalled/reversed response, camera failure and
post-hold drift/failure. No real arm motion was executed for this API change.

## Physical verification, 2026-10-21

After operator-approved camera calibration, one public `roll_tool_by(30)` call
reached +29.936999 degrees with +0.063001 degrees remaining, settled after hold.
Its receipt reports 45.593 seconds, four internal segments, no failed criteria
and no separate final correction pass. Other five joints and aperture did not
change. This is an empty-gripper encoder-based angle verification with matching
before/after camera evidence, not a 360-degree or loaded-cap trial.

The existing temporary qualification procedure first measured +0.044314 rad from
a +0.05 rad request. Every temporary profile was restored. The wrapper now accepts
`--goal-api`; its qualification and bounded-angle requirements remain unchanged.
The full signed interval is checked before execution. See
`run_20261021/goal30/report.json`, `qualification_head/report.json`,
`goal_before/`, `goal_after/`, and `skills/reach-tool-angle/SKILL.md` for scope.

Two earlier RealSense preflights refused without movement. A cross-camera
appearance error selected the microscope as gripper; native relabelling fixed
the RealSense mask, but a near-tool depth point still refused. Side masks also
included the microscope. Head imagery separated the fixtures and correctly
identified robot parts; its standard sweep passed. No distance margin or camera
transform was changed. Keep these perception limitations with the successful
result rather than treating it as proof that every camera now supports motion.

Post-trial parking folded the empty arm and verified stationary feedback/images,
but the zero-pose receipt reported `reached=false`, worst driven-joint residual
0.0539 rad; it is not an exact zero return. Joint 6 remained at its measured
post-trial value under the restored profile. The own lease was released.
Validation after updating the registry test's mocked camera list: 67 tests passed.
