# triangulate-and-top-grasp

**Status: in_use**

Import composition of fresh reviewed multi-camera triangulation and existing TopGrasp. One result includes stage decisions, ray/pose numbers and image links. Hover stages require new localization before descent; actual contact review remains independent.

## Setup

Accepted metric camera transforms, own arm lease, empty open gripper, runtime arm/camera session and actual matching cap disk selections. Native torque/tracking/workspace/lease guards retained.

## Measured results

Hardware resume-top09 completed in16.91s: ray disagreement5.46mm under explicit6mm trial hypothesis, measured down10.19deg, position3.45mm. Fresh post-settling resume-contact10 closed to0.6471 versus empty0.0014. continuous-loop13 then turned actual locked bottle42.436deg wrist in2.965s, internal_stops0; all3 label orientation changed. Second loaded stroke cumulative84.324deg.53 focused tests passed. Commit9e7a64761.

## Verdict

Physical measurement-to-approach integration works on current bench and led to verified opposing cap grip and actual body rotation. Exact bottle angle/slip and cross-site performance not independently measured.

Tried by labowner on 2026-10-23; last updated by labowner 2026-10-23.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/grasp-from-above`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/grasp/grasp_from_above_reviewed_pointing_tolerance/code/`, 1 in `api/grasp/grasp-from-above/code/`.
