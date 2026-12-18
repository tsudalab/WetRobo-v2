# Landmark composition trial, 2026-10-24

Entry: `scripts/move_and_plan_grasp.py::plan_landmark_and_move`.
Search before implementation: `find_api(calls=[plan_from_landmark, move_reviewed])`
returned no exact composition; the existing `move_and_plan_grasp_composition`
was extended. Lower planning and movement algorithms remain separately callable.

Run root: `microscope/microscope_to_table_20261024/` (evidence, not defaults).
Accepted side/head camera transforms were reused. The landmark was freshly
remeasured before each call. Runtime arm, tool axis, aperture and guards were
read by the lower stages. Site geometric path checks were already disabled by
operator policy; this code did not change that policy or actuator guards.

| Run | Lift hypothesis | Time | Native residual | Combined verdict |
| --- | ---: | ---: | ---: | --- |
| composed24 | 15 mm | 30.0599 s | 3.14 mm | goal_unconfirmed |
| composed27 | 0 mm | 34.0231 s | 9.00 mm | goal_unconfirmed |

Both dispatched once without motion errors and returned measured state plus
all-view images. The second reached a visually usable pregrasp, despite native
underreach. Contact28 reviewed each finger. Close29 stopped at 27 mm aperture
(ratio 0.3871 versus empty baseline 0.0014). Lift30 raised the flange about
20.4 mm in settled feedback; the image showed the same complete flask lifted
from its stage. This is the reviewed physical success of the approach
continuation. It is not exact pose attainment or an autonomous grasp claim.

- [Composed approach24](http://100.64.0.1:8090/analysis/labowner/snapshot-1792770786551582331.png)
- [Verified lifted flask30](http://100.64.0.1:8090/analysis/labowner/snapshot-1792771011898359834.png)
- [Attached carry31](http://100.64.0.1:8090/analysis/labowner/snapshot-1792771082694432846.png)

Robot-free validation covers parameter forwarding and automatic candidate
handoff, rejection, expired measurement before dispatch, underreach, guard
interruption, partial receipts after capture errors, unknown dispatch outcome,
and output-directory reuse. No saved pose, run path, image pixel or angle is
embedded in the reusable entry. A fresh visual review remains necessary if
the target moves; timestamp freshness alone cannot establish target identity.
