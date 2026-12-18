---
name: flask-cycles
description: Experimentally grasp, carry a lying flask about 50 mm, release on verified support, and reacquire it for the next grasp using fresh images and native guarded Cartesian APIs.
---

# Repeated measured flask transfers

Status 2026-10-13: supervised warm-start trials, not certified zero-start replay or new-site reliability. Read `experiments/flask_cycles/run*/review.json` and `metrics.json` for completed versus pending outcomes. Never turn an encoder hold or jaw displacement into an object-success claim.

Two transfer/regrasp cycles completed with supervision, including one regrasp retry: three visually successful grasps from four close/lift attempts. Cap-reference displacement was 48.613 mm outbound and 58.095 mm on return, using the same height-plane hypothesis and calibration (not exact full-object pose). A frozen nonempty aperture was a false holding candidate in the failed attempt. The successful retry descended another measured 6.228 mm, from roughly 8.5 mm modeled lowest-finger height to 2.037 mm, then closed at ratio 0.3814 and visibly lifted the flask. This supports measuring grasp depth before closure; it does not prove a universal 2 mm target or force-certified table contact.

Recorded primitive totals were 176.2 s outbound and 287.9 s return/recovery, including preflight and failures but excluding development/review gaps; one return empty-retreat recording is missing. These are incomplete timing baselines, not a demonstrated speedup or comparable clean-cycle benchmarks. The local appearance exemplar automatically reacquired the first destination; both tested exemplars missed the acceptance threshold at the return destination, requiring manual fresh SAM points. Recovery localization later succeeded with the newly reviewed exemplar.

## Fast start in a new place

1. Read runtime robot facts, tool mounting geometry, driven joints, vertical, workspace, accepted camera calibration and empty-close baseline. Obtain an own lease. Use `flask-level-grasp` for a fresh approach; these trials started at an existing clear hover, so full zero-start setup time is unmeasured.
2. Use the named object finder first. If it fails, visually identify the cap and use fresh normalized SAM positive/negative points with `experiments/molmo_er_grasp/prepare.py`. Inspect the published mask and save its NPZ as a run-local exemplar. The grasp-height plane is a declared hypothesis until measured; transparent depth may see the table.
3. At each subsequent placement, rerun `prepare.py --exemplar-frame <reviewed NPZ>` with a fresh frame and accepted calibration. This reuses the hub's appearance model across the full frame, with match/SAM/area checks and two-frame metrology. It does not replay the previous pixel. A missing/ambiguous detection means relocalize, not close at the old target. The first successful destination used no manual point; this is not recognition of an unseen flask in another lab.
4. Keep the closing axis nearly horizontal with joint-limit margin. Preview bounded descent and aperture-dependent finger height, descend through the public contact API, review the pregrasp, then close over about one second. Inspect the held object before lifting.
5. Plan the lifted payload as well as the tool. `experiments/flask_cycles/translate.py` takes a reviewed source silhouette box, a declared object-height upper bound, the current episode's pre-lift pose and a relative table-plane direction. It constructs a convex ray/support volume attached to the flange, audits the full nominal articulated path against the retained cloud and support, and keeps native lease/workspace/tracking/torque guards. Bounds are hypotheses, not measured flask dimensions. Verify no visible slip.
6. Choose a lift sufficient for the entire payload after orientation changes. The first direction passed after about 37 mm measured lift; the reverse direction required an additional guarded lift because the conservative payload volume would approach the table. Do not copy either height to another setup. Plan needed height before lifting to avoid this retry; that speed improvement has not yet been independently timed.
7. Carry about 50 mm with public `move_to(..., passes=1)` only after current pose/path/payload checks pass. `place.py` remeasures the current jaw height relative to this episode's grasp height, then runs at most two bounded descents on the same continuous support. Any load event ends the sequence. This is not a general multi-height placement planner: remeasure destination support if its level differs.
8. Review the flask resting on the new support. `release_after_return.py --translation-report <carry report>` checks same-episode provenance, measured displacement and pose before a timed opening. Verify the object remains on support before empty retreat. Reacquire it and demonstrate a fresh grasp/lift to complete the trial.

## Evidence and timing

Wrap each primitive with `experiments/flask_cycles/record_primitive.py --hub-root <runtime hub> --camera <registered camera> --output <new directory> -- <primitive command>`. Recording spans the child process and post-cleanup frames; it does not stop at a fixed short duration. GIFs are actual camera evidence; geometry refusals have separate predicted animations. Record frame timestamps, hashes, gaps and command exit status.

Update a trial review with independent `lift`, `supported_release`, `fresh_relocalization` and `regrasp_lift` evidence. `metrics.py --reviews <reviews...> --output <metrics.json>` counts every supplied attempt, leaves unknown/pending outcomes in the denominator, compares object-reference observations separately from jaw travel, and preserves intervention records. Primitive elapsed time includes planning/cleanup but excludes between-command review/development gaps; neither is pure actuator speed. Adaptive supervised trials do not establish a population success rate.

Run `python -m unittest discover -s experiments/flask_cycles -p test_cycles.py` for geometry/accounting invariants. Full images/NPZ/GIFs remain in the run directories and phone archive; git keeps source, JSON evidence/provenance and review records.

## What depends on this bench

The observed trials used stock fingers, a five-driven-joint public adapter, one registered side camera, the same flat table and a visible cap on a lying flask. Current native geometry adapters recognize this finger model. Payload silhouette review and support/held-object verification still require a caller. The approximately 30 mm operator-reported flask height was conservatively enclosed by a 40 mm hypothesis; no exact new object dimensions or force calibration were established. Rotation/slip, occlusion, different supports, new objects and new arm geometries require validation. No absolute camera pixels, joint targets or global robot-frame goals belong in the reusable workflow.
