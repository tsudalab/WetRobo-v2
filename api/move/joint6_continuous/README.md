# Enabled wrist and continuous real-robot validation, 2026-10-23

Operator request: enable joint 6 and verify continuous rotation on hardware.
Joint 6 remains enabled in the runtime registry. The conservative +/-2.0944 rad
command interval comes from the retained source audit, not measured hard stops.
Own lease, native torque/tracking/workspace guards and calibrated head depth
sweeps were used throughout; side/head calibration checks passed at 0.30/0.82 deg.
RealSense supplied RGB only. No bottle was grasped or moved in this validation.

| Run | Requested | Measured | Outcome |
| --- | ---: | ---: | --- |
| probe01 | +5 deg | +4.825 deg | Existing segmented goal reached |
| continuous30 | +30 deg | +1.947 deg at fault | An added 0.15 rad lead check stopped the trial; that duplicate tracking restriction was removed |
| continuous30b | +30 deg | +0.515 deg at fault | Native 0.30 rad tracking stop near the previously observed -0.94 rad positive plateau |
| reverse15 | -15 deg | -14.292 deg | Continuous trajectory completed, outside its initial 0.5 deg endpoint criterion |
| reverse45 | -45 deg | -44.493 deg | Native trajectory completed; post-hold scene-age check incorrectly rejected result, now fixed |
| forward45 | +45 deg | +44.602 deg | Reached, 1 deg task endpoint criterion |
| reverse45b | -45 deg | -44.236 deg | Reached, same criterion |

The last two each executed 150 continuously streamed commands over 4.965/4.966 s,
with maximum sample gaps 38.45/36.77 ms and no intermediate commanded holds.
Other five joint readings were unchanged. Wrist peak absolute torque was
0.205/0.211 Nm. Full public-API elapsed time was 14.263/13.806 s; the 5 s trajectory
does not include planning, baseline, gain ramp, settling or image review.
`evidence/summary.json`, `evidence/trajectories.png` and each retained native log
give measured numbers. All-camera images show empty-hand rotation in free space.

The failed positive trials are retained, not treated as qualified endpoints.
The cause of the directional plateau is unresolved; it is not proof of a hard
mechanical stop. A single 360-degree turn is outside the registered command span.
Loaded continuous rotation, physical full range and a complete 360-degree bottle
regrasp loop remain unverified.

`snapshot_all -> verify.py` is now the shared
`move/reach-tool-angle/scripts/reviewed_trial.py` API, with an explicit image
review callback and one result containing capture, judgment, motion, numbers and
final image links. The short alias below stores invariant options in session.json
and was used for reverse45, forward45 and reverse45b:

```sh
python move/joint6_continuous/reviewed_trial.py --angle-deg -45 --output NEW_RUN
```

The CLI prints its snapshot and waits for a bound reviewer record. The agent
views all three panels and writes review.json; missing/refused review never
dispatches motion. A native fault never triggers an automatic retry.

Software changes are the native continuous axial mode, public
Arm.roll_tool_continuous, explicit fixed-pose wrist preservation, and combined
trial API. The shared hub patch/source are in the skill's references. Regression
validation: 98 tests and 5 subtests passed; skill metadata validated. The shared
kit is awaiting promotion; the verifier explicitly loads the workspace executor.

After testing, public park retained the wrist at -1.95541 rad while folding the
other joints near zero. Native park reports reached=false, worst residual about
0.0546 rad, so exact zero is not claimed. Final three-view images show the empty
arm near its base with the bottle separate. `pose_preserve_joints=[5]` preserves
the enabled wrist in fixed-pose moves because wrist-zero travel would cross the
unresolved positive plateau; it does not disable the actuator.
