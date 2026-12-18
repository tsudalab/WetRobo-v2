# Tests of the units in api/

    python -m pytest api -q --continue-on-collection-errors      # from the hub's root

State on 2026-12-02, run one file per process: 1641 pass in 195 files, 24 do not. Before the re-layout it was
1056 and 43. The difference is code the common tree had never received: first the modules its scripts imported
(the tidy-up of that night), then everything else the workspace it was written in still held — 999 programs,
notes and the data they name (`admin/tidy_20261202/level_operator.py`) — and tests that looked for the hub in
the wrong place. Every file gives the same result here as in that workspace.

## The ones that do not pass, and why

None of these is a fault in what the bench does today: each was written against behaviour the hub has since
changed on purpose — mostly refusals and limits that were taken out (the hub warns instead of refusing) — or
against an older shape of a hub result. They are left as they are, as the record of what was expected then;
bring one up to date when its unit is next worked on.

- `cap/cap_rotation/test_capture_waypoint_move.py` (3): written against an older Arm.plan_path result (no 'waypoints_m' key, 'planned' status)
- `carry/reviewed_payload_contact_retreat/code/test_reviewed_contact_retreat.py` (1): loads only when run from its own folder (same file name as the test beside carry/flask_cycles)
- `grasp/gripper_geometry/test_geometry.py` (2): expects a bad opening and an open-finger obstacle to be refused; the hub no longer refuses these
- `grasp/gripper_geometry/test_table_contact.py` (5): expects the arm to stop on a load rise; since 2026-10-24 the hub only warns unless stop_on_contact is asked for
- `move/joint6_continuous/test_aperture_policy.py` (4): expects apertures outside reviewed bounds to be refused before the arm is touched; that refusal is gone
- `move/reach-tool-angle/scripts/test_native_api.py` (2): expects refused geometry and a review requirement for wider endpoints; both were removed
- `move/reach-tool-angle/scripts/test_reviewed_trial.py` (1): expects a stand-in arm to report 'reached'; the hub's roll result changed shape
- `system/hub_controller_recovery/test_armproxy_stop.py` (2): expects the older sequence of calls on stop
- `system/hub_controller_recovery/test_coned_existing.py` (1): expects the older adopt-an-existing-server call
- `system/path_refusal_video/test_integration.py` (2): written against an older hub/refusal_video interface

Two files came in on 2026-12-02 failing exactly as they do in the workspace they were written in, and are not
tests of a changed behaviour: `contact/contact_seek/test_six_axis_site_policy.py` cannot import `hub.rt` (a module
of its own named `hub` is found first), and `models/molmo2_er_offline/test_condition_inputs.py` asks for pictures
by their old `experiments/flask_grasp/...jpg` paths; the pictures are in the archive, not in git.
