# per-finger-contact-reviewed-cap-grasp

**Status: in_use**

Apply operator correction: alignment and total load do not prove bilateral contact. At one-finger cap overlap lift clear, shift gap in image, descend under public guards, review each fingertip before a one-second close.

## Setup

firstbench arm1, side-only run08_finger_review; runtime calibration and all actuator guards unchanged. Local physical probe2.536px failed2px; existing <=3px exception only at40mm hover.

## Measured results

Run09 live integration: reviewed both fingers, one-second closure opening0.378571, actual fresh image showed flask lifted from table. Four criterion tests pass. Earlier run08 lifted49.568mm and carried70mm then returned. Microscope placement remains pending.

## Verdict

Reusable reviewed criterion and guarded close integration; single-view inference explicit, no claim of automated contact sensing or zero-start certification.

## Earlier results and verdicts

- 2026-10-17 (labowner, results): One-sided initial contact did not trigger closure. After50mm lift and20px reviewed gap correction, separately reviewed fingertips at cap/neck. Close opening0.378571 vs empty0.0014. Actual flask lifted49.568mm;70mm outward carry and69.3mm return confirmed with stable opening.100mm upward carry refused before dispatch at joint5=1.2rad. Level40mm destination hover hypothesis has no workspace-feasible yaw; minimum required flange z1.12816m exceeds1.102m bound. Stack incomplete; controlled return in 
- 2026-10-17 (labowner, verdict): Grasp/lift continuation succeeded; no clean replay or stacking certification. Plan destination feasibility before choosing final grasp; do not relabel unclassified load events as table contact.
- 2026-10-17 (labowner, setup): firstbench arm1; side camera only, current accepted physical-check calibration. run08_finger_review. Local physical image-goal probe2.536px failed2px; existing <=3px exception used only at40mm hover. No transform, mount, joint-drive profile or actuator guard change.
- 2026-10-17 (labowner, results): Right-finger-only contact was left open. Corrected gap after50mm retreat. One timed close reached0.378571 vs empty0.0014; actual flask rose49.568mm. Outward70mm/return69.3mm carry retained grasp.100mm upward carry refused before dispatch at wrist limit. Under attachment hypothesis, level40mm destination hover minimum flangez1.12816 exceeds1.102 workspace. Returned within~2mm of postclose supported pose, visually reviewed support, opened and verified flask remained on table; empty hand retreated.
- 2026-10-17 (labowner, verdict): Successful grasp/lift/carry/return continuation, not successful stacking or replay certification. Current validated manipulation route ends at supported table return. Resolve grasp-pair route and source/target metrology before another stack attempt.
- 2026-10-17 (labowner, setup): firstbench arm1 side-only run08_finger_review. Accepted camera calibration unchanged; local physical probe2.536px FAILED2px. Existing <=3px exception only at40mm hover. No changes to mount, drive layout or actuator guards.
- 2026-10-17 (labowner, results): Initial one-sided contact left open. Corrected gap after50mm retreat. One1s close opening0.378571 vs empty0.0014; same flask lifted49.568mm and carried~70mm outward/69.3mm return. Upward100mm carry refused before dispatch at wrist limit. Returned within~2mm of actual supported source pose, released, verified flask stayed on table, empty arm retreated. Alternative256-direction grasp/placement search and direct/in-place/high route refusals archived. FINAL EVIDENCE: after empty-arm park, final_stag
- 2026-10-17 (labowner, verdict): Grasp/lift/carry/return continuation succeeded; stack incomplete and destination identity awaiting operator clarification. Reestablish destination before further planning. Do not claim exact zero, successful2px calibration, certified3D payload geometry, or replay success.
- 2026-10-17 (labowner, results): run08 physical continuation: one-sided top/rim contact left open, corrected after clear retreat, closed1s to0.378571 versus empty0.0014, actual49.568mm lift and~70mm lateral carry, supported return. New pure evaluator rejects stale/replaced evidence, hidden finger, and one-sided top contact;4 behavioral tests pass. Evaluator packages manual image judgement; not automated contact sensing or independent depth proof. Operator now confirms original destination flask absent and requests placing on ba
- 2026-10-17 (labowner, verdict): Successful grasp-review criterion packaged before next attempt, to be used inside next close loop. Stage placement unproven. Previous destination-flask hypothesis retired by operator correction; do not infer contact from global torque or line alignment.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/review-grasp-contact`).

## Update notes (from the weekly refresh)

- 2026-10-17 (labowner): what (as this caller put it): Per-finger visual contact review, clear vertical retreat before lateral image correction, native bounded descent, one-second public close, and actual-image lift verification.
- 2026-10-17 (labowner): what (as this caller put it): Per-finger contact review, clear retreat before image correction, timed public close, actual-image grasp/lift verification, and supported return.
- 2026-10-17 (labowner): what (as this caller put it): Reusable review criterion and skill. Entry: grasp/review-grasp-contact/scripts/contact_review.py::evaluate_contact_review(review, now_s=...). CLI: python grasp/review-grasp-contact/scripts/contact_review.py --review RUN/contact-review.json --output RUN/contact-decision.json. Published skill: grasp/review-grasp-contact/SKILL.md.
- 2026-10-17 (labowner): what (as this caller put it): Entry: grasp/review-grasp-contact/scripts/contact_review.py::evaluate_contact_review, bind_review.py; integrated with finish_grasp.py --contact-review. Individual finger placement and hash-bound image freshness gate closure candidates; actual lift image verifies grasp.
- 2026-10-18 (review, from a session): (per-finger-contact-reviewed-cap-grasp) tried: A right-finger-over-cap approach was not closed. After approximately 50 mm retreat and a 20 px lateral correction, further bounded descents brought the cap between the fingers. Closure stopped at approximately 38% opening, and imagery confirmed the flask rose approximately 50 mm with the fingers; a subsequent lateral carry covered approximately 70 mm. Use bilateral visual contact review followed by a real lift to verify the grasp; nonempty closure alone is insufficient.
