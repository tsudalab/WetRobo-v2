# vendor/piper_robot — firstbench's scene modules, inside the hub

The part of firstbench's robot repository (piper_robot) that the lab's
microscope 3D-model code imports: shared/experiments/microscope_free_space (model_scene.py,
object_pipeline.py) and shared/skills/reconstruct-3d-scene use rollout.scene_volume,
rollout.semantic_scene_pipeline, src.build_multiview_semantic_scene, src.build_semantic_scene and
src.calibrate_head_robot_from_cad, and what those import. Copied from firstbench's disk at commit
e405bfb on 2026-11-07 (rollout/sam_segmentation.py, rollout/controller.py and
rollout/agentic_collection.py carried uncommitted edits there; copied as on disk), so a bench
set up from GitHub has everything in this repository (partnerlab, operator: 「ちゃんと完結するように」).

One change: rollout/__init__.py loads the Piper policy controller only when asked for, so the
scene modules import without firstbench's hardware layer (the repository's robot/ package).

model_scene.default_scene_root() finds this folder first; WETROBO_SCENE_ROOT overrides it.
Outside libraries: numpy, scipy, opencv, mujoco, plotly, pyzmq (admin/site/requirements-robot-test.txt).
Edit the original in the robot repository and copy again; do not develop here.
