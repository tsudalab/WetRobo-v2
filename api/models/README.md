# models/ — outside AI models and their evaluation

Come here before using an AI model made outside the lab (one that looks at a picture and answers, points, draws a
path, or outputs robot moves). Most folders are the record of one model that was tried, with what was run and the
verdict, or the working folder behind such a record (`*_offline`, `*_scene`). Read the verdict before trying the
same model again: by these records neither of the two action models (MolmoAct, MolmoAct2) can drive this arm as
published, and the grasp trials that followed a Molmo2-ER path ended without a pickup. Only the two units under
"Start here" are meant to be used again.

## Start here

| you want to | use | how |
|---|---|---|
| ask a vision model (Molmo2-ER) to draw a path in the camera picture from the gripper to a target, then turn that path into arm positions and check it before any move (image route, pointing, path proposal; experimental) | [`molmo-er-route`](molmo-er-route) | read `SKILL.md` |
| before connecting a robot-action model trained on another robot: find out what its recorded action numbers mean (a step to the next position or a speed, in which frame) | [`source_episode_action_semantics_audit`](source_episode_action_semantics_audit) | open `code/audit_source_episode.py` (it downloads one recorded episode of the model's public training data; no robot and no model call) |

## All units

| unit | in plain words | state |
|---|---|---|
| [`agent_robot_review`](agent_robot_review) | A study (written in Japanese, 2026-10-09) of how to let a coding agent run the real arm: what published work suggests, a menu of bench experiments, and reading-only checks (is the picture usable, did the plan hold) started with `bench.sh quickcheck`. | unclear (no method record; has tests; its README calls it an investigation, not a report of a successful grasp) |
| [`decisions_api`](decisions_api) | Asks an outside service (OpenAI's Decisions API) yes/no questions about bench pictures, such as "is the flask on the table", and scores the answers against labels checked by hand, with the picture upright, sideways, cropped, and left out. | record of a trial (2026-10-13); verdict: answers changed with how the picture was turned or cropped; cannot tell whether the gripper holds something; has tests |
| [`molmo2_er`](molmo2_er) | The record of the flask-grasp trials that used Molmo2-ER, a model that points at things and draws paths in a picture; the path was turned into arm moves with measured start and end points. | interrupted (2026-10-10, last checked 2026-12-01); verdict: the last close came up empty; the model's output does not prove finger contact or a hold |
| [`molmo2_er_offline`](molmo2_er_offline) | Working folder for running Molmo2-ER, and the first MolmoAct2 tests, on saved pictures on the GPU cluster: scripts, test cases, results, and the checks of what recorded robot actions mean. | unclear (no method record of its own; has tests); its results are recorded in `molmo2_er`, `molmoact2` and `source_episode_action_semantics_audit` |
| [`molmoact`](molmoact) | A trial of MolmoAct, a model that draws a 2D motion path on the picture and can output robot actions; run on saved pictures only. | record of a trial (2026-10-10, last checked 2026-12-01); verdict: no path usable for a grasp; the record points to `molmoact2` for actions and to Molmo2-ER (`molmo2_er`) for paths in the picture |
| [`molmoact2`](molmoact2) | A trial of MolmoAct2, the follow-up model that outputs robot actions; its public versions are made for other robot arms. | interrupted (2026-10-10, last checked 2026-12-01); verdict: cannot drive this lab's arm as published; it would first need short recorded moves of this arm to adapt on |
| [`molmoact_offline`](molmoact_offline) | Working folder of the MolmoAct trial: scripts to run it on saved pictures on the GPU cluster, the cases and the result pages. | unclear (no method record of its own, no tests); its result is recorded in `molmoact` |
| [`molmo-er-route`](molmo-er-route) | How to ask Molmo2-ER for a path in the camera picture from the gripper to a target, turn it into arm positions with measured start and end points, and check it before any move. | in use as an experiment (has `SKILL.md`, which says of itself: experimental, not certified, no pickup recorded) |
| [`source_episode_action_semantics_audit`](source_episode_action_semantics_audit) | Reads one recorded robot episode and tests what its action numbers mean (a step to the next position, a speed, or a step in the tool's own direction) before a model trained on another robot is connected to this arm. | in use (2026-10-13); for the data tested: position steps in a fixed frame, not speeds; axes, units and gripper sign still open |
| [`spatiallm`](spatiallm) | A review of SpatialLM, a model that turns a 3D point cloud of a room into walls, doors, windows and boxes around objects; its code and the lab's saved depth data were examined, the model was not run. | record of a trial (2026-10-10, last checked 2026-12-01); rejected: not for locating a 3 cm see-through flask; possibly useful later for mapping the bench layout |
| [`spatiallm_scene`](spatiallm_scene) | Working folder of the SpatialLM review: a script that lists what depth data the lab has saved, and notes on the official model. | unclear (no method record of its own, no tests); its result is recorded in `spatiallm` |
