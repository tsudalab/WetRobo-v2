# native_path_contact_audit

**Status: in_use**

Extend existing contact_seek/analyze_run.py to unwrap composed native move_path receipts, retain native guard results and image links, compare signed loads and commanded/measured joint tracking in one offline batch. Uses no RPC or actuator; legacy FK now imports hub native model.

## Measured results

Executed on seven actual recorded microscope trials; two offline regression tests pass. Near-stage21,22,25,29 final q5 measured-minus-command errors -0.0464,-0.0477,-0.0461,-0.0483rad and maximum unloading+0.715,+0.711,+0.716,+0.680Nm. Free lower24 q5error+0.00892rad/unloading+0.0757Nm. Native rising-load faults remained null in those near-stage moves.

## Verdict

Evidence supports possible supporting contact and argues against increasing downward commands to overcome residual. Does not identify touched fixture, establish grasp/support, or prove causality. Full microscopy task remains incomplete.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/contact_seek`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 42 in `api/contact/bounded_signed_contact_seek/code/`, 4 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-11-10 (review, from a session): (native_path_contact_audit) tried: A 40-waypoint vertical preview sampled 362 poses at 30 Hz and found a 17.6639 mm CAD-vertex distance to a measured landmark. A 122-sample horizontal preview increased distance to that landmark from 59.9 to 81.8 mm, but the home endpoint remained 19–23 mm from plate points and 13.19 mm from a cable, below the selected 50 mm margin. Four no-arm tests passed; no physical recovery was attempted. Use measured landmark proximity to reject candidate routes or endpoints; sparse CAD-vertex checks and native endpoint validity do not certify complete collision clearance. Use instead: Remeasure rel
