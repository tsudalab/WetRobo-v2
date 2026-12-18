# reviewed_robot_self_depth

**Status: tried**

Exact rejected-cloud projection and separately labelled robot-finger segmentation, with an explicit hash/pixel-bound contextual correction to the supplemental articulated audit.

## Setup

Code package see/molmo_er_grasp/geometry_self_review; dependencies existingMolmo2ERtaskadapter. Evidence see/molmo_er_grasp/run15_timed_grasp.

## Measured results

Run15: 12 originalpath blockersprojected ontoinnerfinger/gap; named wholegripper replay omittedfinger evenafteraddingexample because retrievalaveragesembeddings. Trialadditionsreverted; separategripper_finger label retrievedmatch0.995. Hubtranslatedpathpassed; extrarotatingsweepcontained2visuallyreviewedphantom/selfpoints. Only2exacthashboundpointsremoved, remainingmin23.6197mm >= required21.2201mm. Badsha/unmatched/duplicatepointtestsrefused. Guardedpublicdescentcompleted withoutnativefault; timedgraspempty. Laterretreatnewgeometryrefusalnotcovered.

## Verdict

Useful diagnosis and narrowly reviewed contextual geometry correction; not automaticcollisionwaiver, notcertifiedgrasp. Do notreuseafterstate/scenechange. Everytorque/tracking/workspace/leaseguardpreserved.

Tried by labowner on 2026-10-12; last updated by labowner 2026-10-12.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp/geometry_self_review`).

## Update notes (from the weekly refresh)

- 2026-10-12 (review, from a session): in_use: One reviewed two-point exclusion left 23.620 mm clearance against a required 21.220 mm. A later rotation check involving 14 identified gripper or housing points passed with approximately 36 mm clearance against approximately 21 mm required, followed by a physical pose change. Use for image-supported self-depth failures with exclusions tied to the reviewed frame and pose; the evidence does not justify broad obstacle removal.
- 2026-10-13 (review, from a session): in_use: One offline review removed exactly two reviewed points, leaving 23.620 mm clearance against a required 21.220 mm. Incorrect hashes, unmatched pixels and duplicate pixels were rejected. Later revisions added capture-time pose/opening checks, current-plan geometry checks and exclusion provenance; those revisions passed offline checks without a new hardware trial. Use for narrowly reviewed self-depth artifacts when evidence remains applicable to the current scene; visual classification alone does not authorize exclusion.
- 2026-10-13 (review, from a session): tried: The helper passed five offline tests; a later binding revision passed two tests plus three subtests. Checks cover source hashes, exact unique pixels, camera identity, pose, opening, tool, evidence age and current-plan geometry. Boundary-depth audits supported an artifact interpretation without proving it. Use only for explicitly reviewed points whose evidence still matches the current scene and plan. Use instead: If evidence binding fails, obtain fresh observations and review the blockers again..
- 2026-10-13 (review, from a session): tried: Offline review removed exactly two reviewed points and produced 23.620 mm remaining clearance against a required 21.220 mm. Incorrect hashes, unmatched pixels and duplicate pixels were rejected. The review itself made no hardware calls. Use for narrowly evidenced self-depth corrections tied to the exact checked frame; the offline result alone does not establish successful motion.
- 2026-10-13 (review, from a session): in_use: Review of two mixed-depth points left approximately 23.6 mm clearance against a required approximately 21.2 mm. A later review limited to 14 points on fingers and housing left approximately 36 mm clearance against approximately 21 mm and enabled the checked posture change. Use when a refusal can be tied to specific points in a fresh matching image; retain obstacle checks on all remaining points.
- 2026-10-13 (review, from a session): (reviewed_robot_self_depth) in_use: A saved lift sweep had nine blocking points within a reviewed 10-point region; correcting the confirmed points passed the remaining-cloud check and enabled the lift. Later payload-edge reviews did not establish final placement success: an articulated sweep still found a blocker with 20.340 mm clearance against 20.529 mm required. Use for attributable self-depth or confirmed held-object classification errors; preserve genuine background points and require the full articulated tool/payload audit to pass.
