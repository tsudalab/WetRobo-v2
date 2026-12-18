---
name: flask-grasp-and-lift
description: Replay the registered flask grasp/lift task using measured cap localization, a near-level closing axis, timed closure and independently reviewed lift evidence.
---

# Registered grasp/lift replay

Follow [flask-level-grasp](../flask-level-grasp/SKILL.md) from runtime zero/home and fresh localization. Do not replay the supervised warm-start joint coordinates. Preserve public Cartesian motion, calibrated geometry and native guards.

The 2026-10-13 continuation in [flask-cycles](../flask-cycles/SKILL.md) additionally exercised grasping after approximately 50 mm object relocation. Its `instance_find.py` can supply a run-local reviewed cap exemplar when the shared named finder fails. Complete each replay with visual evidence that the flask itself rose, supported release, and an empty retreat; gripper aperture alone is insufficient.

The registered scheduler task's numerical watcher covers arm lift, aperture and torque only. It cannot certify object identity, supported release, complete transfer/regrasp cycles, or cross-site generalization. The actual camera evidence must be reviewed independently. These supervised observations are candidates for zero-start replay, not evidence that zero-start replay has already passed.
