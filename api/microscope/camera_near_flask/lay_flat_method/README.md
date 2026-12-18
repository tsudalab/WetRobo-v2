# Cap-supported broad-face placement preparation

Interrupted on 2026-10-19 before grasp. This is not a proven transfer or placement.

Operator selected holding the cap while laying the upright flask onto the microscope. Keep the cap from pointing straight down. Horizontal is allowed.

Successful empty withdrawal used `plan_empty_withdrawal.py` followed by workspace `experiments/position_calibration/move_capture.py`, requiring fresh native and articulated checks, own lease, public Cartesian motion and fresh post-motion images. Values come from each run, never replay joint vectors.

Cap reach and flat endpoint search use runtime geometry. `search_flat_placement.py --face` additionally checks the broad-face normal, since a horizontal long axis alone does not prove broad-face support. Its sampled endpoints and approximate body centre are hypotheses; actual full footprint, route, support contact and release still require independent checks.

Current run: `experiments/camera_near_flask/run11/outcome.json`. The cap standoff approach ended with measured joint 5 at -1.215848684 rad against model lower bound -1.2 rad. `diagnose_joint_bounds.py` records runtime bounds without changing them. No further movement or closure was issued. An approved guarded recovery is needed before continuing. Never reset/home/park blindly near this fixture.

Dependencies: workspace motion/calibration adapters, `experiments/molmo_er_grasp/validate_pose.py`, accepted hub calibration, public `Arm`, own lease, pose-bound self masks. Read workspace AGENTS and manipulation skills before use. Scripts are read-only except the documented public motion adapter.
