# microscope_imaging_cycle_coordinator

**Status: tried**

Full deterministic inventory/pick/initial-pose/stage/PC-wait/regrasp/unload coordinator calling existing flask-cycles atomic journal and hub.imaging APIs. Runtime site backend owns measured recipes and physical verification; no hardware binding installed.

## Measured results

10 coordinator tests plus7 isolated real imaging handshake tests and4 shared release/search tests passed (21total). Tests establish ordering, matching-request wait/resume, no blind redispatch after uncertain action, and 3cm/scene-change relocalization callbacks. No arm motion or real imaging request was made. Fresh actual snapshot1793153760340491254 corrects prior cap visibility claim: foreground flask cap visible in head RGB after parking, outside accepted side/RS metric views. Head remains refused. User cannot reposition.

## Verdict

Software-only progress. Missing site detector, grasp/support/centering verifiers and measured whole-route recipes prevent physical autonomous execution. No promotion or completion claim.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/microscope-imaging-cycle`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 2 in `api/microscope/microscope_imaging_cycle_commissioning/code/`, 1 in `api/microscope/level_jaw_two_view_stage_approach/code/`, 1 in `api/microscope/microscope_level_route_commissioning/code/`.

## Update notes (from the weekly refresh)

- 2026-10-28 (review, from a session): (microscope_imaging_cycle_coordinator) tried: Commit 400e5ea0 added the coordinator and release/search composition with 21 offline tests. The coordinator covers request-ID resume, no uncertain-action redispatch and relocalization on substantial change or motion over 0.03 m, but has no commissioned physical site backend or completed cycle. Use as integration scaffolding once real localization, movement receipts and visual verifiers are bound and physically validated.
