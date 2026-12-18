# Molmo2-ER

**Status: interrupted**

Preserved operator-confirmed anchored image-space approach with fresh target recovery, guarded reverse tool roll, and public tool-axis alignment.

## How to reuse it

In order — each a file in code/ with a docstring and a test:
1. prepare.py — fresh frames, the named cap by SAM, the measured jaw projected into the image: the START/TARGET anchors, with provenance.
2. molmo2_er_offline/infer_saved.py (api/models/molmoact2/code) — the pinned model call with the anchored prompt; keeps generated text, image hash, prompt.
3. lift_route.py — the 2D route onto table-height planes by motion phase (hover, descent, grasp).
4. anchored_adapter.py — endpoint constraints (measured jaw start, measured target, true 50 mm lift) kept separate from the model's points.
5. execute_route.py — validation (calibration, target displacement, IK, hub check_path) then Arm.move_to; stops before closing. assess_pregrasp.py — two-frame cap/jaw check before any close.
What transfers: steps 1, 3, 4, 5 are hub-generic (any camera with an accepted calibration, any named object). What is bench-specific: the cap height hypothesis and the wrist-roll limits (see guarded_tool_roll).

## Setup

Pinned revision dab22564; Transformers 4.57.1 in its own environment (4.56.2 fails: the checkpoint calls DynamicCache.is_initialized); about 9.7 GB BF16 weights; still images only; inference on an A100 (experiments/molmo2_er_offline/infer_saved.py). Anchors from hub tools: grasp_target (jaw), find_object('flask_cap') (target). Code and run records in code/ (run01-run11).

## Measured results

Run12 retained58.527deg reverse roll and hover pointing alignment. Run13 partially descended then tracking stopped; targetshift19.73mm promptednewgoal. Run14 operator-requested close in place was attempted after fresh side/overhead review, no Cartesian reach. Public grip under close-phase arm-load guard completed empty: settledratio .0071429 (~.5mm gap), baseline.0014, flask visibly remains ontable. No contact-load fault. Immediate grip return .6086/holding=true was transient during closing; subsequent settledreading .0071 disproved grasp. J4 settled ~20mrad with ~3mm flange change during hold. Postclose capSAM .641806 uncertain/occluded; incremental displacement not established. Currentjaws closed, no lift/reopen commanded. Evidence run14_close_in_place plus run13_aligned_grasp/point_source/close-1791780058575600832/report.json. Reviewcompatibility7 offline tests passed.

## Verdict

In-place closure can be evaluated separately from stalled arm correction with fresh visual review and existing guards; in this pose it closed empty. Images suggest cap below fingertips, not a confirmed quantified height error. Do not repeat old target or treat transient gripper holding flag as grasp proof; lift before reopening/replanning.

## Earlier results and verdicts

- 2026-10-12 (labowner, what): Preserve operator-confirmed anchored Molmo2-ER approach and correct final closing direction through public guarded wrist-roll API.
- 2026-10-12 (labowner, setup): see/molmo_er_grasp/README.md; run10_roll/feedback_summary.json andalignment_after/report.json.
- 2026-10-12 (labowner, results): Run12 actual reverse roll retained58.527deg, coupledpointing reduced estimated planarclosingerror to.839deg before descent. Run13 measuredhover tool≥59.67mm over support, widened gap55.5mm, freshSAM targetchecks passed then publicdescended partially. Native no-tracking stop on final segment: J4+29.34mrad requested, no measured response. Geometry/contact-load checks passed, no closing/grasp performed. Fresh same-plane target displacement19.7326mm, repeatability allowance1.8615mm, >10mm threshold.
- 2026-10-12 (labowner, verdict): Reverse rotation and pointing alignment physically work; grasp remains unfinished due native tracking failure. Do not retry the old target, close blindly, or classify this as simulated collision rejection. Investigate controller response, then freshly replan with lift before lateral movement.

Tried by labowner (sessions of 2026-10-10, recorded by the operator) on 2026-10-10; last updated by labowner 2026-10-12.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp`).

## Upstream

- https://huggingface.co/allenai/Molmo2-ER

## Update notes (from the weekly refresh)

- 2026-10-11 (review): no change since 2026-10-10: the latest model revision remains dab2256 (2026-05-21, logo asset addition), with no newer release, successor or breaking change found in the checked upstreams. The route-proposal verdict remains provisional: the model card describes embodied perception and pointing, but supplies no validation of this bench's calibrated execution or safety. [History](https://huggingface.co/allenai/Molmo2-ER/commits/main), [model card](https://huggingface.co/allenai/Molmo2-ER).
- 2026-10-11 (review, from labowner's sessions (folded from a sub-record)): [tried] Evaluated gripper, finger-center, flask and cap grounding on five saved bench cases. Results: Coarse gripper location agreed in 5 cases; finger-center grounding mistook another joint in one dark case. Flask localization returned a position in only 1 case. Cap grounding matched in 1 of 5 cases, with existing annotation assistance; other predictions selected the body, robot base or a white bulb-like object. Next-operation responses were generic across all 5 cases. Verdict: The tested conditions support coarse gripper localization more than precise flask or cap grounding; verify any proposed point independently.
- 2026-10-12 (review, from a session): in_use: The historical control reproduced its five-point route exactly. A home-pose observation yielded no route across seven conditions. A closer observation produced six-point routes with approximately 52 px grasp-endpoint error for both raw and SAM inputs. On a later observation, raw input achieved 0 px grasp-endpoint error and 1.92 px start error, while SAM input missed the grasp endpoint by 77.65 px. An earlier corrected candidate physically reached three model intermediate points with approximately 3 mm error and an added 50 mm hover, without load stops or large target displacement. Desc
- 2026-10-12 (operator): 2026-10-12: the flask's lying axis measured from two image points (ray-plane at the flask's height) and the closing direction aligned by tool_axis tilt/azimuth search: 0.35 deg in-plane error predicted, all joints within limits (run12); aligned grasp (run13) not yet executed.
- 2026-10-12 (labowner): what (as this caller put it): Anchored flask approach with fresh localization, reverse tool roll, coupled pointing, and reviewed gripper-only close after partial descent.
- 2026-10-13 (review, from a session): in_use: Across five baseline scenes, coarse gripper location matched in all five, one dark scene misidentified the jaw center, and flask localization returned a position in only one. Cap localization matched in one of five, with annotation assistance. Explicit route requests returned no points in all five scenes; six grounded control inputs also returned empty routes. A later run produced a grasp endpoint about 52 px from the cap. Three model approach points and a controller-added hover were executed, but grasp success was not established. Use as an advisory image-space proposal source with in
- 2026-10-13 (review, from a session): tried: Baseline gripper-region localization agreed in five cases, but one dark image confused the finger midpoint with another joint; flask localization returned a position in only one case, and cap localization matched in one of five cases with annotation assistance. Five explicit route requests and six initial grounding comparisons returned empty routes. Fresh run01 abstained in seven conditions while an older successful image reproduced its five-point route exactly. Run02 raw and SAM inputs both produced six points but missed the grasp anchor by about 52 px. Run04 raw input had grasp-anchor
- 2026-10-13 (review, from a session): in_use: Initial recognition evaluation covered 29 questions; cap-specific prompts misidentified four of five examples. Unanchored route requests returned no route on five images, and six coordinate/marker conditions also abstained. Assuming the supplied endpoints were correct produced routes on two images, with one grasp endpoint approximately 41 px off. Later trials reproduced a known five-point route, executed three model intermediate points at approximately 3 mm error, and reached a measured target hover. Another raw-image run had 0 px endpoint error. Physical attempts reached object contac
- 2026-10-20 (review): no change since 2026-10-10: latest model revision dab2256 (2026-05-21) only adds a logo, and its linked paper remains v2 (2026-05-08); no newer release, successor, or breaking change found ([revision](https://huggingface.co/allenai/Molmo2-ER/commit/dab22564403d2607855bb1fffb0721285b445081), [paper](https://arxiv.org/abs/2605.02881)). Nothing upstream changes the recorded empty closure or supplies evidence of a successful grasp, so the visual-review and lift-verification verdict stands.
- 2026-10-27 (review): no change since 2026-10-10: latest checkpoint revision dab2256 (2026-05-21) only added a logo, and no newer release, successor, or breaking change was found ([history](https://huggingface.co/allenai/Molmo2-ER/commits/main)). It remains an embodied-perception VLM; nothing upstream changes the recorded empty closure or the need for fresh visual review and lift-based grasp verification ([model card](https://huggingface.co/allenai/Molmo2-ER)).
- 2026-11-04 (review): no change since 2026-10-10: the latest checkpoint-repository revision remains dab2256 (2026-05-21, logo addition), with no newer model release, successor, or breaking change found ([history](https://huggingface.co/allenai/Molmo2-ER/commits/main)). Nothing upstream changes the observed empty closure or establishes grasp success; fresh contact review and lift verification remain necessary.
- 2026-11-11 (review): no change since 2026-10-10: the latest checkpoint-repository revision is dab22564 (2026-05-21, logo addition), and its linked paper remains v2 (2026-05-08); no newer ER checkpoint, successor, or subsequent breaking change was found ([model history](https://huggingface.co/allenai/Molmo2-ER/commits/main), [paper](https://arxiv.org/abs/2605.02881)). It remains an embodied-perception VLM, and nothing upstream changes the need for fresh contact review and lift-based grasp verification.
- 2026-11-24 (review): no change to Molmo2-ER since 2026-10-10: its latest checkpoint commit is dab22564 (2026-05-21), with no ER successor or breaking change identified ([history](https://huggingface.co/allenai/Molmo2-ER/commits/main)). A related model, Molmo2-4B-tb, was uploaded on 2026-11-05 for block-stacking plans and image points with a separate low-level controller; it is not an ER replacement and does not change the requirement for fresh contact and lift verification ([model card](https://huggingface.co/allenai/Molmo2-4B-tb)).
- 2026-12-01 (review): no change since 2026-10-10: the checkpoint remains at dab2256, last updated 2026-05-21, with no newer embodied-reasoning successor or breaking change found ([history](https://huggingface.co/allenai/Molmo2-ER/commits/main)). Nothing upstream changes the local grasp verdict: model output does not establish finger contact, a quantified height error or successful payload retention.
