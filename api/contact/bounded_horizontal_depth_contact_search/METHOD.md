# bounded-horizontal-depth-contact-search

**Status: interrupted**

Operator-authorized small empty-gripper position search with side RGB, runtime camera-horizontal depth offsets and native bounded descent; explicit per-finger review before any closure.

## Measured results

Run12: camera independent checks passed. Requested20mm descent stopped at16.2278mm with signed joint3 load change+0.502Nm; post-hold load relaxed and visual contact remained unresolved. Empty vertical retreat approximately49mm, then requested20mm deeper search with approximately19mm measured translation (exact calculation retained in outcome.json). Next30mm descent refused before dispatch at microscope-support clearance15.73mm vs20mm margin. Both blocking pixels reviewed as white microscope support and retained. Shallower12mm candidate refused before motion at same occupied starting margin. No gripper close or lift. Public park completed folded/stopped, exact zero false(worst.0541rad); own lease released.

## Verdict

Contact localization is unproven. Further contact search needs a fresh approach leaving whole-tool clearance beside microscope and independent finger/contact evidence. Code/receipts preserved; no physical success or replay submission.

## Earlier results and verdicts

- 2026-10-18 (labowner, results): Run12: camera independent checks passed. After guarded staging/orientation and20mm lateral candidate, requested20mm descent stopped at16.2278mm with signed joint3 load change+0.502Nm; post-hold load relaxed and visual contact remained unresolved. Empty49.29mm vertical retreat; requested20mm deeper search measured19.03mm translation. Next30mm descent refused before dispatch at microscope-support clearance15.73mm vs20mm margin. Both blocking pixels reviewed as white microscope support and retained

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/bounded_contact_search`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/contact/closed_grip_support_arrival_timing_verification/code/`.
