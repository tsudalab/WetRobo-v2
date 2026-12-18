# Contextual robot-self depth review

Checked2026-10-12, Run15. These scripts extend the existing Molmo2-ER flask task;
run them from its experiment directory with the other existing task adapters on
PYTHONPATH. Runtime hub, camera calibration and own lease remain required.

`inspect_path_blockers.py` and `inspect_sweep_blockers.py` project every rejected
cloud point for visual review. `audit_path_gripper_masks.py` replays current
retrieval on the exact saved image; it is not proof of the original masks.
`execute_reviewed_sweep.py` is an explicit, manually reviewed contextual correction
of individually identified self/phantom points, never an automatic ignore mode.
It preserves the native guards and original rejection, checks every other cloud
point against the unchanged margin and requires unchanged state plus fresh image
and target review. See its docstring and Run15 self_depth_review.json for scope.

Measured trial: two exact reviewed points removed; residual clearance23.620mm,
required21.220mm. Independent bad-hash, unmatched-pixel and duplicate-pixel checks
rejected. Public descent completed; subsequent timed grasp closed empty. New
post-close retreat refusal is separate evidence and was not overridden. No task
success or portability certification is claimed.

Do not replay saved coordinates, pixels, masks or reviews after the arm or scene
changes. For another bench, measure geometry, inspect the identified robot part,
and use accepted calibration. Full source and execution records remain in the
member workspace's experiments/molmo_er_grasp/ and run15_timed_grasp/.
