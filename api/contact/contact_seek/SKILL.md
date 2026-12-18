---
name: contact-seek
description: Experimental bounded downward search that stops on signed joint-load changes while preserving native guards; contact identity remains unverified.
---

# Bounded contact search

2026-12-11: the code lives only in this skill's sibling unit, `api/contact/contact_seek/contact_seek.py`.
`arm.plan_contact_descent` and `arm.descend_until_contact` load it from there; `hub.contact_seek` is the same
module. Nothing is installed into the hub any more (the patches and `install.py` below are history): improve it
in your working copy of contact/contact_seek and promote it.

2026-10-23 compatibility update: the public hub planner also accepts the registered
six-driven-joint right arm. It calls the shared position/axis solver and preserves
measured joint 6; all bounded-descent and native execution guards remain. With the
site's path check disabled, it skips collision clouds and sweeps while retaining
workspace checks and a fresh support-plane measurement for load interpretation.
The installable hub delta is `contact-six-axis.patch`. The offline six-axis/site
policy tests passed; the first physical 15mm search stopped after measured2.739mm
with a load event, not verified support. Do not treat this as contact certification.

Status: **experimental, not certified**, 2026-10-12. Use this prototype when a gripper needs a bounded support-approach motion with a fixed aperture. It detects a sustained joint-load change; it does not measure fingertip pressure, certify table contact, or prove a grasp. The full API contract and evidence are in [the experiment README](../../contact/contact_seek/README.md).

## Runtime requirements

Read the current workspace protocol, hub notes/directives, `proven/zero_and_lift/SKILL.md`, and robot facts. Resolve arm, camera, true vertical, mounted tool geometry, aperture, calibration, workspace, driven joints, and load envelope at runtime. Do not replay saved joint angles or coordinates.

The current adapter requires the registered five-driven-joint right arm, stock Piper tool, and native right-only executor. A different robot needs adapter validation. Metric placement requires an accepted camera calibration; refused or withdrawn calibration must not be bypassed with a saved transform.

Acquire your own lease for execution. Native torque, tracking, workspace, lease, and stop protections always remain active. Anyone's stop is final. Keep the opening fixed during support search and assess closing separately. Lift before lateral motion or reopening when the fingers could drag a nearby target.

## Workflow

1. Capture fresh usable images and measure the support separately from the target. Transparent flask depth may be the table behind it. Review the real mounted fingers at the actual aperture, including whichever tip is lowest.
2. Use `arm.plan_contact_descent(max_descent_m, camera, duration_s=...)`. This is an unexecuted plan; preserve its geometry evidence and uncertainty. The public API follows runtime true vertical, uses one native segment, and does not compensate by aiming past the requested endpoint.
3. Check a bounded free-space control before relying on a contact event. Use `arm.descend_until_contact(...)` only with a fresh valid plan and your own lease. There is no correction loop or automatic retry after stopping. Requested distance has explicit model/observed allowances; read the report rather than assuming exact travel.
4. Interpret the result conservatively. `contact_not_detected` means no qualifying event in the bounded motion, not proof of free space. `contact_candidate` or `load_event_unclassified` means a load change stopped motion, not confirmed table touch. A stalled arm alone is not contact evidence. Faults and cleanup errors remain faults.
5. Inspect recorded motion, measured state, both useful camera views, and settled torque before making a new motion decision. Re-localize a moved target; do not reuse a stale endpoint. Independent support-contact evidence is required before using this stop as a height reference or claiming touch.
6. Treat a later close and lift as separate actions with fresh pregrasp review, runtime empty-close baseline, and visual evidence of the flask rising with the fingers. No such success has been demonstrated by this skill.

The signed detector uses a frozen stationary baseline and a runtime free-motion/noise threshold with at least 100 ms host-time dwell on the same joint/sign. Native checks take precedence on the trigger observation. The event exits through native measured-pose hold and holding gains. Do not disable guards or reduce a threshold just to get an event.

## Geometric refusals

Publish and inspect the saved prediction and exact blocker pixels. Predicted animation is not actual robot motion or physical collision simulation. Table/target contact permission is contextual; unrelated obstacles remain checked.

An explicit `reviewed_scene` can exclude measured self-depth or an operator-authorized contact target while retaining the original refusal. Run16 excluded nine reviewed flask-cap points. It binds the original NPZ hash and exact unique raw pixels to unchanged arm/camera/tool, current pose/aperture, source RGB-D age at most 300 seconds, and stationary visual review at most 120 seconds; dispatch uses a tighter review-age check. The accepted calibration must still match. Only the listed points are removed. Every remaining cloud point participates in a mounted-tool sweep with the original margin plus sampled vertex travel allowance. This does not certify hidden surfaces, full-arm geometry, or unsampled joint-curve excursions.

Every new scene or pose requires a new review. Never copy prior exclusion pixels or silently widen margins. See `contact/contact_seek/reviewed_scene.py` and its offline tests.

## Measured Run16 outcome

The public API physically completed a 7.667 mm free-space descent of 10 mm requested and a 34.132 mm approach of 38 mm requested, with no load event. A subsequent 18 mm bounded search stopped after 11.635 mm on joint 3's +0.483 Nm signed change, using a 0.46 Nm threshold. Native hold cleanup completed; no separate native torque/tracking fault occurred. The model placed the lowest finger 5.240 mm above support, within substantial calibration uncertainty. Table touch and grasp remain unverified.

The signal is confounded: joint 3 previously changed +0.304 Nm and +0.435 Nm during the earlier motions. About 25 seconds after stopping, the same reported pose had a joint 3 residual only +0.055 Nm from baseline. Servo/gain/friction transients could explain the event. Side and overhead images do not resolve actual table contact.

The follow-up three-second read-only post-hold revision was installed in `installation05`. It reports `load_relaxed_contact_unresolved`, `pose_changed_unresolved`, or `load_persists_identity_unresolved`; relaxed load or changed pose demotes the API result to `load_event_unclassified`. It never sets `table_contact_confirmed`, resumes descent, or closes the fingers. At Run16 completion it had only recorded-data/offline evidence; **Run17 subsequently exercised it in physical motion**, with unresolved results below. Three seconds may be insufficient for relaxation, so persistence also needs independent contact identification. Preserve historical trial results separately.

Evidence: [Run16 reports](../../see/molmo_er_grasp/run16_contact_seek/), especially `free_trial2`, `approach_trial`, `contact_reviewed2`, and `postcontact`. [Actual final load-stop video](http://100.64.0.1:8090/analysis/labowner/actual-side-1791788251803825281.gif). `analyze_run.py` audits signed residuals, host observation timing, native cleanup, descent bounds, and optional later stationary torque without hardware access.

## Run17: baseline and closure findings

Execution optionally accepts `motion_gain_baseline=True`, default false. At a verified clear start it collects at least 30 stationary native observations after final motion gains/hold and before the streaming deadline, preserving the original pre-gain reference. Both references stay frozen during descent. Do not rebase at a pose that may already be loaded, since that can hide existing contact. Native guards and thresholds remain unchanged.

The clear-space control collected 33 samples over 1.176 s. Joint 3's baseline shifted only −0.000591 Nm, yet moving residual reached +0.401625 Nm: a stationary gain offset did not explain that transient. An 18 mm request achieved 16.071 mm without an event. Subsequent searches achieved 35.710 mm of 40 mm and 2.671 mm of 10 mm before load events. The support search's post-hold result was `pose_changed_unresolved` after 4.34 mrad drift and relaxed joint 3 residual +0.07915 Nm. Neither event establishes table touch. The final search's lowest modeled finger descended only 1.696 mm despite 2.671 mm flange motion.

Near the end of the final search, zero measured progress for 0.2 s coincided with only approximately 0.16 mm additional command. Across 0.4 s the fingers still moved; the clear-space control also plateaued near its endpoint. Small-command stalling plus load cannot identify table contact. Preserve the first-load stop and use directional motion evidence for classification, not as permission to push until a hard stall.

Two subsequent/preceding near-flask closures remained empty. Every gripper command held the same joint target, but measured joint 4 drifted −29.618 and −37.193 mrad. The jaw rose approximately 3.1/3.0 mm and moved laterally 4.8/5.4 mm. Including aperture change, the lowest finger rose 7.191/7.452 mm. In the second close, aperture change alone at a fixed arm pose accounts for a modeled 4.471 mm rise; arm drift alone at fixed opening accounts for 2.918 mm. Counterfactual components need not sum exactly.

A clear-hover empty-close control held every measured joint unchanged, while aperture change alone still raised the lowest modeled finger 6.162 mm. The near-flask drift is therefore not inevitable for all closes, but different poses prevent identifying its cause as contact rather than pose-dependent holding/friction. Plan and inspect the full opening-to-closing geometry, not only open-finger or flange height. Any tool-axis leveling must preserve fresh target alignment through the public API and a new path check; no such correction is proven by these measurements alone.

Evidence: [Run17 reports](../../see/molmo_er_grasp/run17_contact_reference/), `directional_stall_audit.json`, and `grip_drift_audit.json`. [Second near-flask closure](http://100.64.0.1:8090/analysis/labowner/actual-side-1791790438711001528.gif); [clear-hover closure control](http://100.64.0.1:8090/analysis/labowner/actual-side-1791790638121954791.gif). The motion-baseline directory test run passed 22 tests and 14 subtests. No successful flask grasp or clean task replay is claimed.

The later closure-height helper was installed in `installation07`; hub motion stayed unchanged. Successful plans report `closure_height_prediction` for both endpoints over nine apertures to the runtime empty-close baseline, with sampled lowest-height bounds and closure-induced rise. It is static CAD geometry, excludes arm drift/contact force, and commands nothing. Missing or inapplicable baseline metadata yields an unavailable prediction. Three focused geometric tests were added; the targeted helper/native-wrapper/motion-baseline suite passed 16 tests plus 15 subtests. No physical trial of this installed revision is claimed.

## Later Run17 grasp/lift observation

After leveling the closing axis from 12.852° to 3.837°, fresh bounded descents achieved 36.171 mm and 17.088 mm without load events. This physically exercised installation07. A one-second close retained approximately 26.8 mm stock-jaw opening; all native observed arm joints stayed fixed during closure, and modeled aperture-only finger rise was 0.888 mm. A subsequent requested 40 mm lift achieved jaw rise 38.113 mm with stable ratio 0.3771. The [post-lift side image](http://100.64.0.1:8090/analysis/labowner/views-side-1791792290759784762.png) was independently reviewed and shows the flask lifted with the gripper.

This supersedes the earlier no-grasp status for the complete Run17 sequence. It is **one supervised lift**, not calibrated table-touch detection or a zero-start/relocated-object replay. Public lift endpoint error remained 2.64 mm. See [flask-level-grasp](../flask-level-grasp/SKILL.md) for the runtime recipe and `level_grasp_audit.json` / `level_close_drift_audit.json` for the preserved measurements. Placement and payload robustness remain unproven here.

## What depends on this bench

The physical trials used firstbench's right-only Piper executor, stock tool meshes, accepted side camera, tilted robot frame, and recorded normal-load envelope. The current side-camera held-out error around 12 mm prevents a modeled zero height from establishing touch. No calibrated fingertip pressure, external wrench estimate, or hardware torque timestamp is available to this detector. Read all numeric hardware facts at runtime; the values in trial reports are historical evidence, not portable control settings.

## Fast start in a new place

1. Check adapter compatibility, instructions, lease ownership, runtime guards, and the proven zero/lift method. Measure calibration and the actual mounted tool/opening geometry.
2. Capture fresh support and target evidence, verify true vertical, and run the offline detector/review tests before planning.
3. Preview one bounded clear-space motion; inspect refusal evidence if needed. Execute only through the public API, then audit progress, timing, and cleanup.
4. Establish matched free-motion controls before approaching support. Keep opening fixed, stop on the first load event, and compare immediate versus settled torque and independent contact evidence.
5. Verify touch independently before deriving a height reference. Test grasp separately and repeat with the object moved before claiming a reusable task.

New-site bring-up duration and clean replay time are unmeasured. No completed grasp or certified task replay is claimed. Do not submit this prototype as proven work.
