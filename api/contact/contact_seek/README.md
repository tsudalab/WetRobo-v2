# Bounded contact-search prototype

Status on 2026-10-12: **experimental; load-event stopping demonstrated, table touch and grasp unverified**. This extends the public Cartesian motion API for the operator's request to lower the fingers until they lightly reach the support. It does not measure fingertip pressure or calibrated contact force.

## Public API

```python
# Read arm/camera names and capabilities from the current hub registry.
plan = arm.plan_contact_descent(max_descent_m, camera, duration_s=5.0)
result = arm.descend_until_contact(max_descent_m, camera, duration_s=5.0)
```

`plan_contact_descent` plans without actuator commands. `descend_until_contact` builds a fresh plan and executes one bounded native segment. Optional arguments are `ignore`, `table_point`, and `reviewed_scene`. Execution also supports explicit `motion_gain_baseline=True` (default false): at a verified clear start, collect a second stationary reference after final motion gains, before the native streaming deadline. It preserves the original reference and freezes both before descent; it must not be used to normalize away unknown existing contact. Call through `hub.motion.Arm`; never dispatch the saved joint solution yourself. Motion requires the caller's own live lease. Read current notes/directives and runtime arm/camera facts before use.

The current adapter supports the registered five-driven-joint right arm and stock Piper tool. It reads true vertical, mounted geometry, aperture, limits, and motion-load envelope at runtime. It preserves current orientation within explicit model tolerances, freezes joint 6, and refuses solutions requiring more than one native segment. There is no learned overshoot compensation, endpoint correction loop, or automatic retry after stopping.

The requested descent is a planning bound with explicit tolerances: predicted flange travel may exceed it by up to 1.5 mm; observed flange/lowest-finger travel is stopped outside a 2 mm allowance. Lateral/orientation bounds and model limitations remain in the report. This is not a promise of exact millimetre positioning or a certified continuous collision envelope.

The signed detector freezes at least 30 stationary torque observations. It detects sustained positive or negative changes on the same joint/sign for at least 100 ms of host time. Thresholds combine the runtime free-motion envelope with baseline noise. This heuristic is not gravity/friction compensation or a force calibration. Duplicate RPC readings have no hardware sensor timestamps, so host dwell does not establish independent sensor samples.

Results distinguish `contact_not_detected`, `contact_candidate`, `load_event_unclassified`, and faults. `table_contact_confirmed` remains false. A candidate requires additional geometry/progress criteria, but does not identify what was touched. No result establishes a grasp. Keep the aperture fixed during a support search; closing is a separately reviewed phase.

## Guards and cleanup

Native torque, tracking, workspace, lease, and stop protections remain active. Native observation checks run before the task detector, so a simultaneous native fault takes precedence. A load event exits through the native executor's measured-pose hold and holding-gain cleanup. Its native log contains an expected `fault` record for the event exception; that alone is not a torque/tracking trip. Cleanup failure, external stop, and lease failure must propagate rather than become successful contact.

Table/target contact permission changes contextual geometry interpretation, not native guards. A stationary arm alone is not evidence of support contact. Near a surface, lift before lateral movement or reopening when the opening could push the target. Re-measure the target after a meaningful displacement; never reuse a recorded coordinate as a goal.

## Run16 measured evidence

All three trials were continuations of the existing flask approach on firstbench, not clean task replays. Distances below come from encoder feedback and the runtime FK model.

| Trial | Requested descent | Final descent | Result | Model lowest finger above support |
| --- | ---: | ---: | --- | ---: |
| `free_trial2` | 10 mm | 7.667 mm | No load event | 49.583 mm |
| `approach_trial` | 38 mm | 34.132 mm | No load event | 15.793 mm |
| `contact_reviewed2` | 18 mm | 11.635 mm | Load-event candidate, held | 5.240 mm |

The first two runs exhausted their single-segment endpoint/settling budget without a load event. The final run stopped during the descent on joint 3: signed residual +0.483131 Nm against a 0.46 Nm threshold, peak +0.491400 Nm. Eight final host observation records span about 123.7 ms. No other native torque/tracking fault was recorded, and measured-pose hold plus holding gains were logged.

The final run had 124 post-command step observations, median interval 33.29 ms and maximum 38.95 ms. These timestamps follow command writes; they are not exact command-write times or hardware sample timestamps. Actual descent peaked at 11.709 mm before the reported held endpoint. The reported geometric 5.240 mm height is not a measured physical air gap.

This event does **not** establish table contact. Joint 3 already changed by +0.304172 Nm in the free-space trial and +0.435291 Nm in the preceding approach. Approximately 25 seconds after the event, the arm had the same reported joint pose but joint 3 torque returned from immediate-after −0.534 Nm to −0.944 Nm; its residual from the search baseline was then only +0.055338 Nm. Servo/gain/friction effects remain a plausible explanation. The side image shows the open fingers beside the cap but does not resolve actual table touch; overhead imagery cannot resolve the vertical gap. No closure, grasp, or lift success is claimed for Run16.

Do not lower thresholds merely to produce an event. These trials provide neither a calibrated minimum detectable contact force nor a validated false-positive rate. Establish matched free-motion controls and independently verified contact observations before making stronger claims.

Evidence is under [`../molmo_er_grasp/run16_contact_seek/`](../molmo_er_grasp/run16_contact_seek/): each trial has `report.json` and `contact_run_audit.json`; `postcontact/report.json` records the later stationary torque and both camera views. Native logs are referenced by those reports.

- [Actual final load-stop video](http://100.64.0.1:8090/analysis/labowner/actual-side-1791788251803825281.gif)
- [Actual free-space trial video](http://100.64.0.1:8090/analysis/labowner/actual-side-1791787890406706888.gif)
- [Actual approach video](http://100.64.0.1:8090/analysis/labowner/actual-side-1791788057261020640.gif)
- [Reviewed side image after stopping](http://100.64.0.1:8090/analysis/labowner/views-side-1791788264655403801.png)

Earlier `preview` and `free_trial` reports are geometric refusals before dispatch. They are not executed negative controls. Predicted refusal animations must not be described as physical motion or contact simulation.

## Post-hold classification revision

The follow-up API revision, installed in `installation05`, adds a three-second read-only stationary torque readback after native hold cleanup. `assess_held_load` distinguishes `load_relaxed_contact_unresolved`, `pose_changed_unresolved`, and `load_persists_identity_unresolved`. Relaxed load or changed pose demotes the API result to `load_event_unclassified`; it never establishes `table_contact_confirmed`, resumes descent, or closes the gripper. Preserve the historical `contact_candidate` result from the physical trial and record the revised interpretation separately.

At the end of Run16 this revision had only recorded-data replay and offline tests. **Run17 subsequently exercised post-hold readback during real movement**, as documented below; this does not retroactively change Run16 results. Three seconds may be insufficient for load relaxation, so a persistent result must remain unresolved too. A joint-load change does not identify the contacted surface or separate all gravity/friction effects.

## Run17: reference and closure controls

Run17 continued the same flask task with fresh views and target measurements after empty closure. Evidence is in [`../molmo_er_grasp/run17_contact_reference/`](../molmo_er_grasp/run17_contact_reference/). Both near-flask closures remained empty; there is still no verified table touch or grasp.

The explicit motion-gain baseline option was physically exercised at a clear hover. Its one-shot hook samples through native monitored observations after the final gain refresh/hold, before native start-displacement validation and the streaming deadline. It neither changes native gains nor updates a reference during motion. The free-space trial collected 33 samples over 1.176 s; joint 3's reference changed only −0.000591 Nm, yet moving residual reached +0.401625 Nm. This trial rules out a large stationary gain offset as the explanation for that moving transient; dynamic tracking, friction, posture, or other effects remain unresolved. No event occurred. Actual descent was 16.071 mm of 18 mm requested; native cleanup completed, and step-observation intervals remained approximately 33.34 ms median, 36.94 ms maximum without a catch-up burst.

| Run17 descent | Requested | Flange descent at stop | Result |
| --- | ---: | ---: | --- |
| `free_reviewed` | 18 mm | 16.071 mm | No event; clear-space control |
| `support_reviewed` | 40 mm | 35.710 mm | Load event, post-hold unresolved |
| `final10_reviewed` | 10 mm | 2.671 mm | Load event, unresolved |

`support_reviewed` triggered on joint 3's +0.474863 Nm residual against the motion-gain baseline. This reference had shifted −0.066150 Nm from the original pre-gain baseline: the moving peak is +0.525656 Nm against the active reference but only +0.459506 Nm against the original one, below the unchanged 0.46 Nm threshold. Baseline phase therefore affects event timing. Post-hold readback measured 4.34 mrad pose drift and only +0.079150 Nm joint 3 residual against the original reference; it correctly returned `pose_changed_unresolved` and API status `load_event_unclassified`.

The separately reviewed final 10 mm search used the original pre-gain reference, without rebasing at a possibly loaded pose. It stopped on +0.483131 Nm joint 3 residual after 2.671 mm flange travel; the actual-opening lowest-finger model descended only 1.696 mm. The final approximately 0.2 s had zero measured flange/tip progress while the already-sent command advanced only 0.161/0.156 mm. Over 0.4 s, the flange/tip still advanced 0.607/0.487 mm. The clear-space trial also stopped progressing near its endpoint. Such small late-trajectory command increments and directional stalling do not distinguish support contact from friction/controller response. Keep the load stop; use stall evidence for classification, not as a requirement to keep pushing until contact stops all movement.

### Closing can undo the approach geometry

`grip_drift_audit.json` audits the two near-flask closes and one clear-hover empty close. Every logged gripper command held exactly the same arm joint target within each trial; there was no command-target ratchet. The joint drift below is measured feedback. Positions and lowest-tip changes are runtime FK/CAD calculations.

| Closure | Joint 4 drift | Jaw-center rise | Jaw lateral shift | Lowest-finger rise |
| --- | ---: | ---: | ---: | ---: |
| First near flask | −29.618 mrad | 3.119 mm | 4.828 mm | 7.191 mm |
| Second near flask | −37.193 mrad | 3.028 mm | 5.365 mm | 7.452 mm |
| Clear-hover control | 0 in all native joint samples | 0 | 0 | 6.162 mm |

The first and second near-flask closes ended at approximately 0.5 mm and 0.3 mm aperture, consistent with empty closure. In the second close, the arm-drift-only counterfactual raises the lowest finger 2.918 mm; closing at a fixed initial arm pose raises it 4.471 mm because the closing direction is tilted relative to the table. These counterfactuals need not sum exactly because the lowest mesh vertex can change. The second close's 7.452 mm total tip rise exceeds the preceding final search's 1.696 mm tip descent and moves the jaw laterally by about 5 mm.

The second wrist drift first exceeded 1 mrad approximately 0.234 s after the first command, while the aperture was still about 54 mm. The first close's analogous onset was approximately 0.539 s at about 25.2 mm aperture. Onset thresholds are descriptive, not contact detectors. The clear-hover control completed a 1.0045 s command ramp and closed empty to approximately 0.1 mm; all measured joints stayed exactly unchanged. Therefore arm drift is not an inevitable effect of every timed close, but the control uses a different pose and does not isolate object reaction from pose-dependent holding/friction. Do not claim that the near-flask drift proves table or flask contact.

The clear-hover control still raises the lowest modeled finger 6.162 mm solely through aperture change. Approach planning must therefore evaluate finger height throughout the intended closing interval, not just the initial open pose or flange height. Any leveling/pointing correction must be expressed through the public Cartesian/tool-axis API, preserve fresh target alignment, and receive a complete new mounted-tool path check. No correction is proven by these audits alone.

- [Actual Run17 free baseline trial](http://100.64.0.1:8090/analysis/labowner/actual-side-1791789915863378675.gif)
- [Actual support search](http://100.64.0.1:8090/analysis/labowner/actual-side-1791790083179637120.gif)
- [Actual final 10 mm search](http://100.64.0.1:8090/analysis/labowner/actual-side-1791790285619982137.gif)
- [Actual second near-flask closure](http://100.64.0.1:8090/analysis/labowner/actual-side-1791790438711001528.gif)
- [Actual clear-hover closure control](http://100.64.0.1:8090/analysis/labowner/actual-side-1791790638121954791.gif)

Durable audits: `analyze_run.py` records active versus pre-gain residuals and readback; `audit_directional_stall.py` compares flange/full-finger progress using already-sent commands; `audit_grip_drift.py` separates fixed-command arm drift from aperture geometry. `inspect_blocker_depth.py` preserves neighbor/plane evidence for reviewed mixed-depth hypotheses without changing exclusions. The motion-baseline revision's directory test run passed 22 tests and 14 subtests; physical trials above provide separate, limited execution evidence.

The subsequent closure-height helper, installed in `installation07` with hub motion unchanged, adds `closure_height_prediction` to successful descent plans. At the planned start and end it samples nine apertures from the current opening to runtime `profile.gripper.empty_closed_ratio`, reporting the lowest finger height at each aperture, sampled minimum/maximum, endpoint rise, and maximum rise/drop. Missing or inapplicable empty-close metadata is reported as unavailable. This is fixed-pose CAD geometry: it predicts neither arm drift nor contact force or grasp success, and it never commands a close or changes a guard. Three new geometric tests cover tilted versus horizontal closing, translated poses/support-plane distances, and unavailable baselines; the targeted helper/native-wrapper/motion-baseline run passed **16 tests plus 15 subtests**. This installed revision has no new physical execution evidence. Installed source SHA-256: `c5f15bd3e2a58b1c192e40450fcaa4356a69a8c086a59b22dd1e1d355cdb23ea`.

## Explicit frozen-scene geometry review

`reviewed_scene.py` (until 2026-12-11 installed as a copy, `hub.contact_seek_review`; now loaded from here) handles explicitly reviewed depth exclusions. These may be measured self-depth or an operator-authorized contact target; Run16's final review excluded nine points on the flask cap. It requires an absolute original refusal-report path, exact NPZ SHA-256, explicit raw pixel coordinates, and a fresh stationary `capture_views` report. Each pixel must match exactly one cloud point within 0.01 px, without duplicates. Source RGB-D age is at most 300 seconds; selected-camera visual review age is at most 120 seconds; dispatch applies the API's tighter review-age check. Current arm/camera/tool, pose within 1 mrad, and aperture within .002 must match. The installed planner also checks accepted calibration against the saved transform.

Only those reviewed points are removed; all remaining points and the original refusal stay recorded. No semantic identity is inferred automatically. The complete mounted-tool vertex sweep is rechecked with the original margin plus maximum corresponding vertex travel between adjacent samples. That allowance is measured between supplied poses, not a certified bound on an unsampled joint curve. Unseen surfaces and full-arm collisions are not certified by this visible-cloud tool audit.

Do not copy the recorded review pixels to a new image or pose. Inspect and publish every new refusal and its exact blocker projections. A fresh failure does not inherit an earlier exception. Table permission does not authorize removal of arbitrary nearby objects.

## Tools and offline verification

- `contact_seek.py`: public adapter implementation source; `install.py` saves reviewable installation baselines and reports.
- `run.py`: preview by default; explicit `--execute` calls the public API under the caller's lease and records images/state.
- `reviewed_scene.py`: exact frozen-cloud review and sampled articulated audit.
- `test_contact_seek.py`: signed dwell, transient/gain-ramp exclusion, native fault precedence, event cleanup, cleanup failures, and external stop using fake RPC/time.
- `test_reviewed_scene.py`: hash/pixel/state/age refusal and sweep allowance tests.
- `analyze_run.py`: no-RPC archived-log audit; optional `--post-review` compares later stationary torque. `--declared-free-space` labels an experimental condition, not independent contact proof.

Example offline audit from the workspace:

```bash
/home/user/miniforge3/envs/robot-test/bin/python contact/contact_seek/analyze_run.py --report see/molmo_er_grasp/run16_contact_seek/contact_reviewed2/report.json --hub-root /home/user/src/google/wetrobo-hub --post-review see/molmo_er_grasp/run16_contact_seek/postcontact/report.json
```

The final offline checks passed **24 tests plus 12 subtests**, including the independent detector/review tests and four added post-hold tests with the recorded Run16 case. No task submission or certified replay has been performed. Method `bounded_signed_contact_seek` is recorded as tried; the lease was released without further motion.

## Run17 supervised grasp and lift after leveling

The later leveling strategy produced **one visually observed flask grasp and lift**, not a certified replay. The [post-lift side image](http://100.64.0.1:8090/analysis/labowner/views-side-1791792290759784762.png) was reviewed by the acting and independent agents: the flask is held off the support. Preserve that observer judgment separately from the action reports' original `pending_visual_review` fields.

`level_reviewed_execute2` reduced closing-axis tilt from 12.852° to 3.837°, with measured jaw displacement 5.142 mm. The runtime planner's full articulated sweep retained the original passing hub path and excluded only explicitly reviewed self-depth pixels, with source hash, stationary images, current plan/FK/mesh and calibration checks. The two subsequent bounded descents (`level_descent_execute`, `level_final20_execute`) achieved 36.171 mm and 17.088 mm. Both returned `contact_not_detected`; final modeled finger height was 4.302 mm, not proof of table touch. These movements exercised the installed closure predictor; the earlier statement that installation07 lacked physical execution evidence describes its pre-trial status.

The 1.006 s close (`actions/close-1791792136813960779`) retained ratio 0.382857, approximately 26.8 mm stock-jaw separation. Native commands and all measured joint positions stayed constant during closure. The modeled lower finger rose only **0.888 mm** from aperture change, versus 7.191/7.452 mm combined aperture/arm rises in the prior unsuccessful closes. Joint 4 subsequently settled by 3.83 mrad before lift. This is consistent with the usefulness of leveling, but the trials also changed pose and object engagement, so they do not isolate a sole causal variable.

The requested 40 mm lift (`actions/retreat-1791792255226245558`) achieved jaw rise **38.113 mm**, lateral travel **2.353 mm**, and stable measured opening ratio **0.3771** before/after. No load guard fault was recorded. The public endpoint residual was 2.64 mm, exceeding the requested 1.5 mm tolerance; visual lift success does not imply exact positioning. No zero-start replay, relocated-object trial, placement result, calibrated contact sensitivity or long-duration payload stability is established.

Reproducible offline evidence: `audit_level_grasp.py`, Run17 `level_grasp_audit.json`, and `level_close_drift_audit.json` from `audit_grip_drift.py`. The shortest runtime recipe is [flask-level-grasp](../../grasp/flask-level-grasp/SKILL.md). No hardware was commanded by these auditors and no task submission was made.

## What depends on this bench

This implementation currently depends on the right-only Piper native executor, its stock tool meshes, the accepted side-camera calibration, the registered tilted robot frame, and the site's recorded load envelope. A side-camera held-out position error around 12 mm prevents geometry alone from certifying a zero gap here. Stock mesh mount/aperture and true vertical must always come from runtime registry data. The detector has no calibrated fingertip pressure sensor and no hardware torque timestamps.

On another arm/site, validate the executor semantics, torque sign/reference, latency, frame, geometry, calibration, and safe bounded contact policy before enabling this adapter. Do not copy firstbench joint angles, target pixels, pressure thresholds, or successful-looking motion distances.

## Fast start in a new place

1. Read workspace instructions, hub notes, runtime robot facts, and the proven zero/lift procedure. Confirm the adapter actually supports the robot; acquire your own lease only for motion.
2. Verify current accepted camera calibration and tool/opening geometry. Capture usable fresh views, identify a clear support patch and target separately, and publish reviewed images.
3. Run offline tests and inspect an unexecuted bounded plan. Review the complete path and any exact refusal evidence; resolve self-depth with measurements, not copied exceptions.
4. Execute one bounded free-space control at a visibly clear height through the public API. Audit actual progress, command-observation pacing, native cleanup, and false load events before approaching support.
5. Approach from fresh measurements with the opening fixed; keep every native guard active. Stop at the first bounded load event, inspect both immediate and settled torque plus images, and keep unknown contact identity explicit. Re-plan from current measurements after any refusal or target motion.
6. Independently verify table touch before using it as a height reference. Only afterward evaluate a separately reviewed closure and object-following lift.

New-site bring-up time, detector sensitivity, completed grasp latency, and clean replay time are **unmeasured**. This prototype is not ready for task certification or unattended replay; do not submit it as a proven grasp.
