# Run05: supported release and downward approach, 2026-10-22

The active goal remains 720 degrees of verified object rotation. No cap turn
has been commanded in this run; credited object rotation is zero. Use the
existing `Arm.roll_tool_by`, not an improvised joint command, once the top grasp
is verified. Empty wrist rewind and passive wrist drift do not count.

The bottle was placed on the bare table and released. Same-cap-top height
against an independently image-confirmed supported baseline differed by
-0.704 mm along runtime vertical. Fresh side/head/RealSense images established
base contact and stability after opening. Evidence: `run05/support-review.json`,
`run05/release/report.json`, `run05/released/report.json`. This is combined visual
and landmark evidence; neither encoder load nor matching height alone proves
support. `support_landmark.py` validates this alternative independently of tags.

The new opt-in public `Arm.move_to(..., solver='position_axis')` fixes the
non-driven joint during bounded position/direction optimization. It removes
the unnecessary axial orientation objective and legacy gain overshoot for this
option only. Existing actuator, branch, lease and workspace guards remain.
`hub/pointing.py` is a shared pure solver; the workspace preview and execution
adapter both select the same solver. Legacy behavior remains the default.

The first actual approach reached 5.277 degrees downward error with 7.27 mm
Cartesian residual. The bottle moved during this open approach. Images and
fresh head/side rays showed approximately 36 mm horizontal displacement;
the side cap-rim depth had measured background. Ray correspondence residual
was 0.050 mm, which is consistency, not independent absolute accuracy.

At the new target, 20 and 30 mm pad-depth hypotheses were numerically refused
(4.371 and 2.297 degree model errors). A reviewed 33 mm proximal-pad hypothesis
passed numerical planning. Native and articulated self-obstacle false positives
were inspected in exact saved images. A bounded SAM mask removed only a small
black fingertip patch; no bottle shoulder or table exclusion was adopted.
The subsequent actual move passed fresh geometry and reached 3.877 degrees
downward error and 5.77 mm residual. The bottle displaced again, requiring final
position review independently of downward direction.

`TopGrasp.refine_pose(scene_review)` rechecks the existing underreached endpoint
from the unchanged open pose with fresh geometry; it retains history and captures
all views. The actual correction commanded a roughly 5.77 mm adjustment but
reported 0 mm movement, with all six joint readings unchanged. Do not blindly
repeat this correction. The 2-degree pointing criterion was not relaxed, no
closure was attempted, and the result remains `needs_pose_correction`.

Final pose/evidence: `run05/top_axis33_self/receipt.json` and its final snapshot,
`views-1792601178729334558/snapshot.png`. Bottle is upright on table, arm empty/open.
The registered model bounds and small-motion response constrain this approach;
these observations do not establish the arm's full physical range. A new route
must resolve the small-motion plateau and review actual cap overlap, rather than
replaying the old target or using an oblique cap turn.

Offline validation: 61 tests passed across position-axis solving/dispatch,
public downward APIs, independent top-grasp gates/refinement, and supported
landmark validation. No successful top grasp, loaded rotation, or cross-bench
replay is claimed.
