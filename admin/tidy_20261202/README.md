# The tidy-up of 2026-12-02

After the re-layout (admin/layout_20261201): what the common tree imported but had never received, identical
copies, and tests that looked for the hub in the wrong place (operator: fix duplicates and bugs; what the paper
names is kept — unit and script names the paper's figures and data mention were not renamed, moved or removed).

- `bring.py`: 35 files (22 modules with their tests) that shared scripts import — `validate_pose` alone by 23 of
  them — existed only in the operator's workspace. They are now in the unit they belong to, with their references
  rewritten for the layout; `render_routes.py` came with them as `api/models/molmo2_er_offline/`.
- Identical copies became one file and a pointer (a module of a few lines that loads the one file under the old
  name): `clearance_retreat.py`, `body_contact.py`, `contact_timing.py`.
- `validate_pose` used a private copy of a hub function (`roll_api.tool_roll`); it now uses the hub's.
- Tests: `Arm.__new__` now takes the arm's name (bare instances are made with `object.__new__`), two tests found
  the hub by counting folders or needed an environment variable, one wrote arm profiles to the old place.
- Left as they are and listed: tests of behaviour the hub changed on purpose (`api/TESTS.md`); 22 files in skills'
  own `code/` bundles that differ from the working file of the same name (which is right needs the unit's owner);
  frozen `baseline/` and `proposed/` copies of hub modules kept with the proposals they document.
