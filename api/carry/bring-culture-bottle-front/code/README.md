# Source snapshots

These files are copied from `experiments/bottle_to_front/` after the measured
supported-transfer, lifted carry, placement and empty-withdrawal trials. Run them from their original
workspace path, or restore this directory there. They depend on the workspace's
`experiments/molmo_er_grasp/validate_pose.py`,
`experiments/position_calibration/` observation, self-review and settling helpers,
and the public hub checkout selected by `--hub-root`.

Motion entry: `move_reviewed.py --help` (dry-run unless `--execute`).
Closing and supported release are explicit motion adapters; inspect their required
current-image review inputs before running. No historical candidate file is a new
motion authorization. Live delivery was achieved with image review; a clean
autonomous replay has not been established. See the skill's measured outcome.

Payload moves use the normal public motion guards without the approach-phase
load-rise monitor. `place_contact.py` separately measures support arrival;
`release_supported.py --contact-report` requires independent supported-tag height
agreement and explicit footprint/tool-clearance evidence before opening.

`dependencies/` snapshots the changed helpers at these original locations:

- `execute_reviewed_contact.py`: `experiments/camera_near_flask/`
- `validate_pose.py`: `experiments/molmo_er_grasp/`
- `contact_policy.py`: `skills/reviewed-fixture-contact/scripts/`

These support grasp-target classification and matching requested motion duration;
they do not alter runtime guard thresholds. Review and merge changes into an
existing workspace; do not overwrite unrelated local changes automatically.
