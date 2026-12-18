# Trials802–808 and directive131 composition

2026-10-26. The transfer goal was found paused during the continuation audit.
No new physical trial was launched after that check. The old process was waiting
for808 event review; its historical stalled event was handed to the existing
composer, the continuation was set to null, and process2827 exited with code0.

## Recorded physical results

-802: requested negative37deg axial roll, measured negative36.319deg; native
  endpoint incomplete. Image/body direction still disagreed with level-model rank.
-803: requested negative29.89928deg roll, measured negative29.298deg; native
  endpoint incomplete. Approximate image alignment only, not a grasp.
-804: runtime relative approach preview. Body/pad plane heights were explicit
  hypotheses, not measured transparent-body surfaces. Translation-first route
  proposed an unfavorable intermediate;805 used a direct diagonal instead.
-805: direct empty approach, measured14.3889mm residual and5.3122deg orientation
  error. Image review identified target displacement; recorded through event API.
-806: fresh face review remained false (diagonal). Tried a short body closure
  based on projected gap overlap while keeping that disagreement in the receipt.
-807: closure aperture0.00142857, native `closed on nothing`. Existing composer
  reopened to about0.96, recorded missed_grasp, and omitted the payload lift.
-808: existing contact descent stopped after0.007029307m measured descent,
  status `load_event_unclassified`. Gripper remained open0.9614. The settled
  load relaxed; no verified support contact. Gain-transition artifact is a
  hypothesis, not a diagnosis. Do not repeat this as a proven contact strategy.

Last historical overview:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792941625697969806.png
Native evidence: `body808_contact_descent/contact/report.json` and its views.
The small pink-cap flask remained on the stage in this image; no verified lift.
These are historical observations; remeasure before any later manipulation.

## Existing API changes

`TopGrasp.act_and_continue(query_before=...)` now records the pre-action catalog
query as an ordered stage using its existing hub.apis.search import. The CLI
routes `--find-api-query` here instead of searching in the constructor outside
the sequence. Nest the existing continuation for search/action/search/action.
No per-run poses, paths or angles are defaults. Catalog suggestions never execute.

The existing face correction receives detail-box/scale options. Contact-runner
`multiview` evidence now reaches the same raw-pixel detail renderer. The existing
contact runner's optional stationary motion-gain reference is forwarded by
`seek-support --motion-gain-baseline`; no detector threshold or guard is changed.
This option has not been physically qualified through this new forwarding.

Arm-free tests exercise actual nested CLI parsing, ordered searches, separate
runtime action receipts, interruption without replay, advisory search failures,
existing contact-option forwarding and original-pixel provenance.
All121 tests in `grasp/grasp-from-above/scripts` passed. The skill validator and
`git diff --check` also passed. A stale test double was updated to accept and
verify the newly forwarded detail options; no physical guard changed.
No promotion: failed grasp and unclassified load are not task success.
