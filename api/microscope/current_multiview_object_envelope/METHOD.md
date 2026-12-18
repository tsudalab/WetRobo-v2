# current-multiview-object-envelope

**Status: tried**

Read-only current_view_hull.py: capture current cameras once, import existing saved-frame and silhouette-halfspace/intersection APIs, solve finite intersected envelope without old rigid grasp transforms, publish outline overlays and vertex/height bounds.

## Setup

microscope/stage_support_review/current_view_hull.py, test_current_view_hull.py, CURRENT_VIEW_HULL.md; actual microscope_to_table_20261024/hull259

## Measured results

Commit0770f452b adds minimum horizontal translation across all support alternatives, named margin/limit,9 robot-free geometry tests. b733f9697 adds exact-capture composition. Hull272 indicated36-42mm overhang, suggested54.9mm horizontal correction; actual center275 rotated the object so current hull276 still indicated35-41mm overhang. Combined282 after native stopped center281: current envelope height0.567217–0.721203m; margins -39.418/-33.381mm, lowest gaps24.335/7.472mm across stage height alternatives. Shows why translation prediction cannot replace actual body review.

## Verdict

Conditional current envelope and centering candidate only; cap pivot/rotation invalidate rigid predictions. No stability/contact/release certification and no promotion.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): Actual hull245 had32vertices and robot-vertical height interval .554204–.710198m from head+side2px padded envelopes. Current overlays visually enclose whole flask including hidden cap region. Measurement is conditional, not calibrated uncertainty or support proof. Prior base238 point correspondence was rejected8.780mm raydistance>5mm. This avoids relying on one uncertain transparent corner.
- 2026-10-24 (labowner, verdict): Useful measurement hypothesis while diagnosing supported placement. Current stage estimates differ17mm; envelope near either plane is not release authorization. No actuation or promotion.
- 2026-10-24 (labowner, setup): Entry microscope/stage_support_review/current_view_hull.py, commitdcf7d8601. Runtime arm vertical, accepted camera transforms, current normalized whole-object polygons; named padding/age/span thresholds. Three robot-free geometry tests pass.
- 2026-10-24 (labowner, results): Commit3e5ed2fb7;6 robot-free geometry tests including rotated frames and nonhorizontal-support rejection. Actualhull259 aftercontact258: current lower bound.535796m; two supportheight alternatives.542882/.559745m produce whole-volume margins -92.835/-95.183mm. Overlay shows much of projected flask outside left stage edge, changing next action from further downward probing to lift and horizontal reposition. This is whole volume, not a base-contact footprint; support contains holes/fixture and no 
- 2026-10-24 (labowner, verdict): Use optional support selection to diagnose current overhang while retaining competing measured height estimates. No camera calibration changes, stored run pose or no-slip assumption. Physical placement not verified, no promotion.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/stage_support_review`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4 in `api/microscope/metric_support_envelope_review/code/`, 2 in `api/microscope/single_view_stage_support_release/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Current silhouette-cone intersection without an old rigid attachment transform. Optional current support audit imports planar_margins and projects the measured envelope by runtime gravity onto explicit support-height alternatives; annotated overlay and signed margins, never release authority.
- 2026-10-24 (labowner): what (as this caller put it): Current simultaneous silhouette hull and measured support projection, extended with propose_centering and measure_captured_hull. Reuses existing footprint geometry and exact captured frames; no old attachment transform or new capture required for composed analysis.
- 2026-10-24 (review, from a session): (current-multiview-object-envelope) tried: Hull245 contained 32 vertices. Later exact-frame compositions ran successfully, but search_hull286 reported footprint margins of -41.570 and -35.532 mm; these conditional hulls did not establish supported placement. Use to inspect a reviewed whole-object envelope, with uncertainty tied to the selected outlines; do not treat hull completion as support proof.
