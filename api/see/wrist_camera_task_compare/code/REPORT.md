# Wrist-only task success on arm4, left table · 16 December 2026

[Every trial and its photographs](TRIALS.md) · [Machine-readable rows](run/results.json) · [CSV](run/results.csv) · [Protocol and dated changes](PROTOCOL.md) · [Rerun instructions](SKILL.md)

**Pooled result** · Module2 completed 8/10 cap returns and D405 completed 4/10. On the clear body they completed 2/10 and 1/10. Neither difference was statistically significant. [Pooled tables and tests](#pooled-grasps)

## First block · Five attempts per camera and task

**Module2 completed four cap returns and one body return. The D405 completed one cap return.** Both missed the 5 mm positioning circle five times. The 30-attempt checkpoint took almost the full two hours including setup, shakedown and restoration, leaving no time for a second block. M denotes module2 and D denotes D405.

Times in seconds are arithmetic means including supervised review and interruptions. Errors in mm are medians across observed values. Missing descents have no motion error.

|Task|Camera|Success|Wilson 95%|Pictures to action|Total|Camera XY|Camera absolute Z|EE hover|Motion XY|Motion absolute Z|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|circle|M|0/5|0.0%–43.4%|53.0|136.3|7.9|1.5|4.8|2.1|6.2|
|circle|D|0/5|0.0%–43.4%|19.7|103.4|4.8|3.4|4.1|4.2|1.1|
|cap|M|4/5|37.6%–96.4%|23.0|172.2|4.7|3.7|2.6|2.4|0.5|
|cap|D|1/5|3.6%–62.4%|24.6|134.4|3.9|7.7|1.8|1.3|0.4|
|clear|M|1/5|3.6%–62.4%|30.9|136.2|13.0|17.1|2.1|3.8|0.4|
|clear|D|0/5|0.0%–43.4%|17.9|109.4|6.3|17.0|1.6|—|—|

## Second block

|Task|Camera|Success|Wilson 95%|Pictures to action|Total|Camera XY|Camera absolute Z|EE hover|Motion XY|Motion absolute Z|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|cap|M|4/5|37.6%–96.4%|30.7|186.2|8.9|9.8|2.0|3.4|0.5|
|cap|D|3/5|23.1%–88.2%|23.6|175.0|4.0|9.2|2.1|2.9|0.1|
|clear|M|1/5|3.6%–62.4%|42.6|157.0|8.7|22.3|2.6|3.5|0.4|
|clear|D|1/5|3.6%–62.4%|28.4|145.4|6.9|12.0|2.3|4.0|0.5|

## Pooled grasps

|Task|Camera|Success|Wilson 95%|Pictures to action|Total|Camera XY|Camera absolute Z|EE hover|Motion XY|Motion absolute Z|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|cap|M|8/10|49.0%–94.3%|26.9|179.2|8.3|5.2|2.2|2.8|0.5|
|cap|D|4/10|16.8%–68.7%|24.1|154.7|3.9|9.1|1.8|2.8|0.1|
|clear|M|2/10|5.7%–51.0%|36.7|146.6|11.8|18.0|2.3|3.8|0.4|
|clear|D|1/10|1.8%–40.4%|23.2|127.4|6.8|14.9|2.0|4.0|0.5|

|Task|M success / miss|D success / miss|Two-sided Fisher p|
|---|---:|---:|---:|
|cap|8 / 2|4 / 6|0.169802|
|clear|2 / 8|1 / 9|1.000000|

**Ten attempts per camera did not establish a difference on either grasp task.** Module2 completed 40 percentage points more cap returns (8/10 versus 4/10, two-sided Fisher p = 0.170) and 10 points more body returns (2/10 versus 1/10, p = 1.000). The intervals are wide. These data do not establish equivalence either. I would try module2 first on this particular cap. For this clear body I would use supervised colour stereo on a distinct surface landmark and expect frequent misses with either setup.

We left the circle at **0/5 each**. Arm4's own placement error and inconsistent table arrival limited the 5 mm test, so repeating it would not have isolated the cameras. The pooled tables cover only grasps. Fisher tests use the two rows of success and failure counts shown above for each task. The reported p-values are unadjusted. Wilson intervals describe each success rate separately.

### Afternoon survey and execution

The [side](run/fixed2/side0.png) and [Orbbec](run/fixed2/orbbec0.png) survey and raised [module2](run/raised2/module20.png) and [D405](run/raised2/d4050.png) views showed a pink-capped flask lying flat by the dish and red rack, in the same area as before. I chose this matching flask for both tasks. Individual identity cannot be verified among similar unlabelled flasks. The cap face was about 15 mm horizontally from the first block's initial hover reference. I used the arm4-specific overnight fixed records for framing, not the afternoon arm3 records. Front was excluded. Survey images were outside the trials.

C11–C20 and then B11–B20 each followed **D M M D D M M D M D**. New views used indices 10–19. The reviewed runner retained the final first-block settings, including 9 mm cap and 18 mm body insertion, a one-second close with the same side-only release monitor, and a 30 mm commanded lift. No side-camera position went into a grasp. Each attempt used fresh marks from its assigned wrist. The whole review image was saved. Module2 sometimes cropped one or both open pads, so pad clearance was inferred from the visible outlines and measured span where necessary. Partial body outlines make some audit marks approximate. I used a 24 mm cap review plane from the upper rib surface in the raised survey and the same nominal 27 mm body review plane. Neither supplies the grasp height.

* **Cap.** The D405 used depth only on [C18](run/C18/review.jpg), despite 100% coverage on all five cap patches. The other four failed the 10 mm agreement rule and used stereo. [C15](run/C15/scored.jpg) and [C20](run/C20/scored.jpg) projected the right pad near the shoulder with just 1.7 and 0.7 mm of planned table clearance. I withdrew open. [C19](run/C19/review.jpg) triggered release during a shallow module2 close, with a peak tracked shift of 3.6 px. The seven completed returns rose 26.0–27.0 mm and ended within 1.6 mm horizontally by hand feedback.
* **Clear body.** Seven estimates put the fingertips 3.0–18.1 mm below table level. Each counted as a hover miss. [B14](run/B14/review.jpg) triggered release on a transient 6.1 px shift that returned to baseline. A patch alarm alone does not prove sustained object motion. The successful returns [B17](run/B17/review.jpg) and [B18](run/B18/review.jpg) held 55.8 and 55.5 mm at lift and rose 26.6 and 26.9 mm. B18 had 86% valid depth at about 0.05 mm above table level. Both conditions used colour stereo throughout. Across both blocks, 15 of the 20 body trials ended before descent, so these rates tell little about retention once the fingers close.
* **Motion and timing.** Processes exited with status 143 on C13–C16, C18, C20, B11, B12, B15, B17, B18 and B20. The cause is unresolved. I checked the native logs, current pose and assigned wrist before continuing the unfinished phase. C13 and C15 stopped before hover motion. C14 also paused at its reached hover. C14, C16, C18, B17 and B18 had extra time at lift before return. The remaining interruptions were during empty recovery. No grasp or lift was replayed. The totals include delays. See [individual misses, distances and image links](TRIALS.md) and [diagnostics](run/diagnostics.csv). No flask left the table.

The pooled comparison is descriptive. The first block included changes to insertion depth and return correction. Both blocks used one unblinded marker and similar poses at one site, with little object translation. Repeated observations may be correlated. Depth was selected in only two of ten D405 cap trials. The counts compare supervised pipelines and cannot isolate a depth sensor effect or predict performance after distillation.

### End of the second block

The [park receipt](run/folded2/result.json) reports that arm4 reached its folded pose. The final [side](run/folded2/side0.png) and [Orbbec](run/folded2/orbbec0.png) images show the empty hand and the flask resting on its broad face beside the dish. Nothing left the table. Only arm4 was leased. The cap face moved about **13 mm horizontally** from [survey](run/fixed2/xyz.json) to [final check](run/folded2/xyz.json), estimated from fixed images outside the trials. The flask remained at the same site but the original pose was not reproduced exactly. The per-trial return errors measure hand position, so they do not bound object drift when the pads close or open.

## First-block observations

For this lying opaque cap I would start with module2 stereo and the shallower approach, then verify that the ribbed band is between the pads.
For this clear body I would use two colour views of a distinct surface feature with supervised review, since only one module2 body trial succeeded and neither setup was reliable.
For 5 mm placement I would use neither pipeline as tested.

D405 gave one useful direct cap depth and a wider view of open pads. On the clear body, 43–100% of depth pixels in the small patch were valid but the reported height was only 0.4–4.1 mm. I would exclude these patches from surface-depth supervision without a separate check of surface identity. This is relevant to the paired recordings, although no model was trained or evaluated.

### What failed

* **Circle** · Every measured centre lay outside the tolerance. Three attempts also lacked confirmed table arrival.
* **Cap** · M had one slide alarm. D had two open-descent rolls and two withdrawals near the shoulder. All five cap successes retained 26.3–26.9 mm separation and rose 26.0–27.2 mm on a 30 mm command.
* **Clear body** · M had three unsafe height estimates, a slide alarm and one lift at 55.7 mm closed width with 26.7 mm rise. D had five unsafe height estimates. Those eight solutions would have sent the fingertips below table level. They count as task misses, with no inference about retention after closing. [B04](run/B04/review.jpg) shows the successful return and [B07](run/B07/scored.jpg) illustrates how a near-centred horizontal estimate can fail vertically.

## First-block protocol and interpretation

Each task restarted in M D D M order, with a new position and tilt on each approach. M used module2 colour motion stereo. D used D405 alone, taking the median of valid depths in a 7 × 7 patch on opaque surfaces when coverage was at least 50% and height agreed with stereo within 10 mm. Otherwise D used colour stereo. Both used colour stereo throughout the clear block. I marked the same feature in each of two views, then registered the patch independently to another exposure from the same pose using normalized cross-correlation. For grasps I also marked the long axis in A. No cross-wrist image or coordinate entered a trial. Side and Orbbec were available to survey the initial hover. Front was excluded.

The only other fixed-camera use during trials was a **side-camera slide alarm**, identical in both conditions. During the one-second closing ramp and half-second settle, it tracked a visible end of the flask in image pixels. A 3 px shift, correlation below 0.55 or loss of the monitor commanded reopening. No side coordinates entered the grasp. Frame rate limits detection. Specular edges and moving fingers can cause false releases. No retry, touch search or realignment within a trial. A withdrawal for unsafe alignment counts as failure.

### Fit and free-space control

The [first six attempts on the empty large blue hole near the arm4 corner](shakedown/results.csv) had zero clean entries. They are shakedown only. H07 had already started at the changeover and is excluded too. The [profile and measured rims](fit.json) explain why. At 0.5 mm penetration the closed tips span 20.36 × 14.03 mm and need a 23.58 mm circumscribing circle. At 13 mm the envelope grows to 26.54 × 16.41 mm and needs 30.15 mm. Green holes were about 11 mm. The small blue opening was about 15.8 mm. The largest empty blue opening measured 28.88, 29.17 and 29.12 mm, leaving only about 2.7 mm radial clearance initially and negative clearance at depth.

For the substitute task the circle was an image overlay on a real triangular speck between the dish and blue rack. Its 33.6 mm diameter allowed **5.0 mm** of radial error for the closed midpoint. I required both table arrival and a centre error within this radius. The post-withdrawal wrist view shows the recorded tip footprint projected onto the table, not a simultaneous direct sighting through the tool. The fleck disappeared at P08. I registered the original centre to nearby marks in that condition, including on P09–10, so those scores have extra uncertainty. Seven of ten had evidence of arrival. All ten missed horizontally, by 6.35–10.88 mm.

I measured settling after Arm.move_to, then ran one short straight stroke with the tool directed down. A direct approach drifted. I used a staging move and measured feed-forward for both conditions, with 1.6 s settling and a second sample 0.45 s later. [Free-space check](run/air4/drill.json) at the circle had 4.19 mm flange residual and 5.43 mm tip residual at hover, with zero measured final drift. From a nominal 39 mm to 10 mm above the table, travel was (+2.21, −1.40, −31.58) mm. The tip ended (+0.17, +2.65, +0.40) mm from the requested endpoint, **2.69 mm** overall. The separate [grasp rehearsal](run/capair2/drill.json) ended 3.10 mm from its target with a 2.06 mm flange hover residual. These were local checks, not a guarantee of accuracy in contact.

### Grasp and return

The standing blue caps were outside the usable vertical approach. With the operator's substitution I used the same lying flask between the red and green racks, beside the dish, for both grasps. The nearby second flask was left alone. Task 2 targeted the pink ribbed cylinder. Task 3 targeted the upper face between parallel walls towards the heel, closing low across the body, away from the tapered shoulder. I inspected the assigned wrist for the alignment. The narrower module2 frame sometimes cropped one or both open pads. In those cases I inferred the open gap from the outline, calibrated finger line and measured aperture. I required bilateral evidence after closing before lifting.

Success means the flask came up with the hand on a single 30 mm lift command, retained the expected opening, and was returned lying on its broad face at the pickup site. Lift heights are encoder travel, not independent optical metrology of the whole flask. No successful cap lift attained exactly 30 mm. Hand return offsets are reported as a proxy, not a bound on flask rotation or slip.

C01 triggered release. C02 and C06 rolled the flask onto its side on the open approach. I restored it between trials by the parallel walls using monitored recovery outside the comparison. Its heading and neck elevation changed. C03 and C10 were withdrawn from hover near the shoulder. From C05 onward I compensated lateral error of the lift on the reverse stroke. C04 had returned with 8.2 mm hand displacement. The other successful cap returns were within 1.5 mm horizontally. In the final balanced D M M D block, insertion below the cap mark was reduced from 12 to 9 mm. Only C07 used direct depth. The other four D cap trials used the predeclared fallback. The observed contrast therefore includes the effect of that switch.

### Reading the error columns

All distances use millimetres in a table-aligned arm frame. Camera error compares the initial wrist solution to a separate assigned-wrist mark, projected at a review height. This is an **image-based proxy** with correlated hand-eye error, not independent ground truth. I used the post-withdrawal mark at table height for positioning. For the grasp audit I used a pre-descent mark on the ribbed band at approximately 19 mm (C01–02 and C07–10) or 25 mm (C03–06), and a nominal 27 mm body plane. These are review assumptions. Oblique rays, neck angle, the two visible layers of clear plastic and manual marking can change the apparent offset by several millimetres. A good fit between two rays is insufficient to identify the surface.

Motion error is the encoder endpoint minus the intended task endpoint. Travel is the change from the measured pre-descent pose to that endpoint. The trial JSON contains goal, before, endpoint and travel vectors. Each directory includes the commanded path and feed-forward separately. For a hover-only withdrawal, the observation is a projected horizontal offset at hover. There was no descent to measure. The linked table suppresses the unexecuted motion error. Times start after the first view motion, before settling and capture, and end at the start of the approach for pictures-to-action. Total spans the trial launch through empty withdrawal and observation, including manual decisions and interruptions, excluding separate recovery of displaced objects and final scoring.

The [diagnostic export](run/diagnostics.csv) includes patch correlation, stereo ray separation, aligned depth coverage and height, hover drift, motion and alarm data. C01 and B01 requested opening about 3 and 10 ms after the tracker identified movement, respectively. These are software reaction times. The side stream sampled roughly every quarter second and the gripper takes time to open. The heel patch on B01 returned to within one pixel of baseline, so the alarm alone cannot prove sustained sliding. C02 and C06 required out-of-trial restoration. Nothing went off the table.

### Limits

The sample is five attempts per camera per task, with one operator marking the images and one scene. Wilson intervals describe the individual counts. Shared errors, repeated views of the same object, protocol changes and the association between condition and particular hover poses make the trials less independent than a binomial model assumes. Scoring is unblinded. The experiment cannot establish a general camera ranking, how a different picker would do, or the effect of a trained model. It also cannot separate depth quality from how often the rule selected depth. Do not interpret a shorter average time for a condition with many early withdrawals as faster successful manipulation.

Process interruptions affected P04, P10, C02, C05, C06, C08, B02, B04 and B05. I reconciled saved receipts with measured arm state and resumed the unfinished phase or captured the missing end frame. No trial got a second action. See the per-trial recovery entries and timing, particularly P04. Original poses were not restored exactly after the rolls. This is a comparison of two supervised wrist pipelines on one arrangement with little translation, not a clean isolation of sensor hardware.

The full trial record lives under `see/wrist-camera-task-compare/run` in labowner's workspace. The lab may archive image files independently. Use archive_fetch on the linked workspace path if an image has moved. The small tables, geometry and JSON records retain the measurements.

### End of the first block

Arm4 reached its recorded folded pose and was stationary. The [side](run/folded/side0.png) and [Orbbec](run/folded/orbbec0.png) images after parking show the flask lying beside the dish near the red rack and an empty hand. Only arm4 was leased.
