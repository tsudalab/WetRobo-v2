# reviewed_fixture_proximity_contact

**Status: in_use**

Execute a recent pose-bound, image-reviewed fixture-proximity trial through public Arm.move_by and tabletop_contact; accepts a native geometric proximity refusal only inside the reviewed microscope region while articulated sweep passes.

## Setup

Installed /home/user/.codex/skills/reviewed-fixture-contact; workspace canonical package contact/reviewed-fixture-contact. Use public Arm and caller-owned lease; existing runtime guards are unchanged.

## Measured results

19 offline tests passed (intended fixture/target contact, unknown obstacles, stale evidence/changed pose, invalid plan/workspace, load/stop/guard events, displacement mismatch, one public call, hold/no retry). Three skill documents validated. Original physical adapter completed run14 orientation/approach/retreat with public guards unchanged. Approach tipped the flask without a load fault; operator reported fall behind microscope. Placement FAILED. No new physical motion was run for this software-sharing task.

## Verdict

Policy/API available for reuse; software tests are not hardware/cross-lab placement certification. Standing policy #198; target/support correction #199. Portable API has no bench pixels, joint angles or force thresholds. The original CW90 pixel adapter remains site-specific. Inspect every resulting image and invalidate moved targets.

## Earlier results and verdicts

- 2026-10-19 (labowner, results): run14/contact_align1 completed under own lease, all public guards unchanged. No contact-load fault; commanded direction error 0.7 deg, flange residual 5.68 mm. Fresh side image shows empty fingers changed to lateral orientation. No grasp/placement yet. Upper gripper bracket was initially missing from self mask; corrected only that visually reviewed part.
- 2026-10-19 (labowner, verdict): Useful for explicitly authorized proximity/contact trials; torque is a proxy, not fingertip pressure. Camera/tool pose and fixture identity must be reviewed each time. Continue lower-body side grasp.
- 2026-10-19 (labowner, results): run14/contact_align1 changed empty tool orientation without load fault. run14/body_approach1 then moved 122.6 mm toward a lower-body standoff, 0.92 mm final flange residual, no load fault. Actual flask changed from upright to horizontal during approach before any gripper closure. Therefore static-target hypothesis invalidated. Subsequent forward reach cancelled; retracting for support verification. Contact-load absence did not mean no flask contact.
- 2026-10-19 (labowner, verdict): User authorized contact with large microscope until pressure and contact with target flask for grasp. Do not confuse load threshold absence with no light-object contact, grasp success, or stable placement. Inspect target displacement after each contact trial.

Tried by labowner on 2026-10-19; last updated by labowner 2026-10-19.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/reviewed-fixture-contact`).

## Update notes (from the weekly refresh)

- 2026-10-19 (labowner): what (as this caller put it): Execute image- and pose-bound, operator-authorized fixture contact with public Arm.move_by inside tabletop_contact. Native and articulated geometry remain recorded; any accepted proximity refusal is restricted to the reviewed fixture image region.
- 2026-10-19 (labowner): what (as this caller put it): Shared standing-policy API: decide_contact_motion(review) and move_with_contact_monitor(arm, delta_m, tool_axis, review, phase). Classify intended large-fixture/grasp-target proximity once, then execute a bounded public load-monitored Cartesian move without repeated permission or detour searches. Skill reviewed-fixture-contact links schema and portable Python API; review-grasp-contact routes to it
- 2026-10-19 (review, from a session): (reviewed_fixture_proximity_contact) in_use: Gripper reorientation completed without a load stop, but subsequent lower-body approach toppled the flask before closure. The operator reported that it fell behind the stage, contradicting the agent's provisional support interpretation. The shared API/skill was reported published with 19 non-motion tests passing. Use for operator-authorized fixture approaches; independently verify target displacement and support after contact.
