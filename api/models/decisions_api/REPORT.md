# Decisions API evaluation: real calls, incomplete due to account quota

**The full 40-frame evaluation is not complete.** The account returned HTTP 429: `requests per day (RPD): Limit 50, Used 50, Requested 1`, with `retry-after: 1728` (28m48s for one further request). Earlier it enforced 10 requests/minute. Increasing the monetary budget would not resolve these request limits. No background retry remains running.

Captured and reviewed 40 fresh frames, 20 per camera. The full design has 160 frame/condition batches, of which four have no unambiguous crop anchor: **156 paid calls planned**. Completed **15 batches / 120 answers**, covering 4 frames (two side, two overhead). The earlier single-question attempt completed 24 calls on side_000. Results retain `complete: false`; no missing result was filled in or extrapolated.

## Measured findings

| Question | Raw sideways | Upright | Upright crop | What this supports |
|---|---:|---:|---:|---|
| flask_on_table | 0% (2 scored) | 50% (2 scored) | 100% (2 scored) | Two positive side frames only; cropping helped apparent table support. |
| pink_cap_on | 0% (2 scored) | 0% (2 scored) | 0% (2 scored) | Failed on both visibly capped side frames in every image condition. |
| flask_visible | 0% (2 scored) | 0% (2 scored) | 0% (2 scored) | Both visible side flasks missed at threshold 0.5; overhead no-identification cases were correctly negative. |
| petri_dish_visible | 100% (2 scored) | 0% (2 scored) | 50% (2 scored) | False positives despite no identifiable dish; cannot use as an absence/presence gate. |

In the batched side views, mean P(flask_on_table) was 0.005 raw, 0.580 upright, and 0.930 cropped. Mean P(pink_cap_on) was 0.020, 0.000, and 0.030 respectively despite visible attachment. This reproduces the operator’s orientation finding without rescuing cap judgment. The single-question side_000 values for table support were 0.00 / 0.86 / 0.92.

The upright batch on side_000 gave P(flask_on_table)=0.86 but P(flask_visible)=0.04, and P(petri_dish_visible)=0.63. Independent predicates can be semantically inconsistent; they are not a coherent scene model. These calls cannot authorize a grasp, determine cap attachment, or establish physical clearance.

Blue-cap and held-flask questions correctly rejected all sampled image negatives (11/11 each across image conditions), but **there are no positive examples** for either question. This is specificity evidence on a tiny scene, not proof that they can detect a blue cap or a successful grasp. Petri-dish negatives were correctly rejected 8/11 times; the three false positives are material.

Closest-object matched the hub image-space reference on 2/2 sideways frames, 1/2 upright frames, and 2/2 text-only controls. The matching text prior defeats a claim of useful visual reasoning from this sample. The proximity score matched 0/2 scored frames in each full-image orientation. Crop geometry is unscored because objects needed for the comparison are outside the crop.

Text-only returned refusals for six of eight questions on all four frames. It selected culture_flask for closest-object and P(flask_visible)=0.05 regardless of camera. Refusals are counted explicitly and excluded from agreement/calibration; they are not scored as false.

## Actual usage, latency and cost

| Run | Successful calls | Input tokens | Output tokens | p50 / p95 HTTP seconds | Cost USD |
|---|---:|---:|---:|---:|---:|
| Individual-question pilot | 24 | 12876 | 0 | 0.2834 / 0.5202 | 0.0012876 |
| Eight-question batches | 15 | 20366 | 0 | 0.3425 / 0.5506 | 0.0020366 |
| Total this task | 39 | 33242 | 0 | — | **0.0033242** |

Cost uses actual response input usage × $0.10/million at the published [Decisions standard rate](https://developers.openai.com/api/docs/guides/decisions), checked 2026-10-09. No invoice was queried; regional/long-context premiums are not included. The global endpoint and short inputs were used. The operator’s earlier hand calls are not included because their complete usage was not supplied. HTTP 429 responses provided no usage and are not assigned fabricated billed tokens.

Latency is wall time of successful HTTP calls, including connection and transfer; it excludes image preparation, the 6.2-second pacing interval, and failed calls/backoff. For eight-question requests it is shared response latency, **not individual question computation time**. The table below reports the cost of entire batches containing each question; do not sum these costs across questions. `equal_share_allocated_cost_usd` in JSON divides by eight for bookkeeping only.

| Question | Condition | Scored / answers | Agreement | Refusals | p50 / p95 s | Shared input tokens | Shared cost USD |
|---|---|---:|---:|---:|---:|---:|---:|
| blue_cap_visible | crop | 3 / 3 | 1.0000 | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| blue_cap_visible | sideways | 4 / 4 | 1.0000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| blue_cap_visible | text_only | 0 / 4 | — | 4 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| blue_cap_visible | upright | 4 / 4 | 1.0000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| closest_object | crop | 0 / 3 | — | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| closest_object | sideways | 2 / 4 | 1.0000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| closest_object | text_only | 2 / 4 | 1.0000 | 0 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| closest_object | upright | 2 / 4 | 0.5000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| flask_on_table | crop | 2 / 3 | 1.0000 | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| flask_on_table | sideways | 2 / 4 | 0.0000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| flask_on_table | text_only | 0 / 4 | — | 4 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| flask_on_table | upright | 2 / 4 | 0.5000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| flask_visible | crop | 3 / 3 | 0.3333 | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| flask_visible | sideways | 4 / 4 | 0.5000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| flask_visible | text_only | 4 / 4 | 0.5000 | 0 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| flask_visible | upright | 4 / 4 | 0.5000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| gripper_holding_flask | crop | 3 / 3 | 1.0000 | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| gripper_holding_flask | sideways | 4 / 4 | 1.0000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| gripper_holding_flask | text_only | 0 / 4 | — | 4 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| gripper_holding_flask | upright | 4 / 4 | 1.0000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| petri_dish_visible | crop | 3 / 3 | 0.6667 | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| petri_dish_visible | sideways | 4 / 4 | 1.0000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| petri_dish_visible | text_only | 0 / 4 | — | 4 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| petri_dish_visible | upright | 4 / 4 | 0.5000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| pink_cap_on | crop | 2 / 3 | 0.0000 | 1 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| pink_cap_on | sideways | 2 / 4 | 0.0000 | 1 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| pink_cap_on | text_only | 0 / 4 | — | 4 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| pink_cap_on | upright | 2 / 4 | 0.0000 | 1 | 0.5036 / 0.6261 | 7313 | 0.0007313 |
| visual_proximity | crop | 0 / 3 | — | 0 | 0.3054 / 0.3991 | 4268 | 0.0004268 |
| visual_proximity | sideways | 2 / 4 | 0.0000 | 0 | 0.3511 / 0.3690 | 7313 | 0.0007313 |
| visual_proximity | text_only | 0 / 4 | — | 4 | 0.3368 / 0.3970 | 1472 | 0.0001472 |
| visual_proximity | upright | 2 / 4 | 0.0000 | 0 | 0.5036 / 0.6261 | 7313 | 0.0007313 |

## Calibration summary

Mean P(true) on scored yes and no labels; — means no scored examples of that class. Refusals and unknown labels are excluded. Single-class values do not establish calibration. Only flask-visible has both classes, confounded with camera; crop additionally selects frames with successful hub detections.

| Question | Condition | Yes n | Mean P on yes | No n | Mean P on no | Brier |
|---|---|---:|---:|---:|---:|---:|
| blue_cap_visible | crop | 0 | — | 3 | 0.0000 | 0.0000 |
| blue_cap_visible | sideways | 0 | — | 4 | 0.0000 | 0.0000 |
| blue_cap_visible | text_only | 0 | — | 0 | — | — |
| blue_cap_visible | upright | 0 | — | 4 | 0.0000 | 0.0000 |
| flask_on_table | crop | 2 | 0.9300 | 0 | — | 0.0050 |
| flask_on_table | sideways | 2 | 0.0050 | 0 | — | 0.9900 |
| flask_on_table | text_only | 0 | — | 0 | — | — |
| flask_on_table | upright | 2 | 0.5800 | 0 | — | 0.2548 |
| flask_visible | crop | 2 | 0.3300 | 1 | 0.0000 | 0.3059 |
| flask_visible | sideways | 2 | 0.0000 | 2 | 0.0000 | 0.5000 |
| flask_visible | text_only | 2 | 0.0500 | 2 | 0.0500 | 0.4525 |
| flask_visible | upright | 2 | 0.0950 | 2 | 0.0000 | 0.4110 |
| gripper_holding_flask | crop | 0 | — | 3 | 0.0100 | 0.0003 |
| gripper_holding_flask | sideways | 0 | — | 4 | 0.0050 | 0.0001 |
| gripper_holding_flask | text_only | 0 | — | 0 | — | — |
| gripper_holding_flask | upright | 0 | — | 4 | 0.0050 | 0.0001 |
| petri_dish_visible | crop | 0 | — | 3 | 0.3767 | 0.2652 |
| petri_dish_visible | sideways | 0 | — | 4 | 0.0225 | 0.0008 |
| petri_dish_visible | text_only | 0 | — | 0 | — | — |
| petri_dish_visible | upright | 0 | — | 4 | 0.3250 | 0.2018 |
| pink_cap_on | crop | 2 | 0.0300 | 0 | — | 0.9413 |
| pink_cap_on | sideways | 2 | 0.0200 | 0 | — | 0.9608 |
| pink_cap_on | text_only | 0 | — | 0 | — | — |
| pink_cap_on | upright | 2 | 0.0000 | 0 | — | 1.0000 |

## Evidence and limits

- Fresh frame hashes, depth, masks, intrinsics, full hub measurements and display rotation are in `evaluation_data/`. All 40 frames and all available crops were inspected before these API calls; explicit agent visual labels are bound to image hashes in `review_labels.json`. This was not independent human annotation.
- Side raw is rotated 90° clockwise for upright. Overhead display rotation is zero, so raw and upright are identical there. Use the side-only metrics to assess orientation; camera-specific metrics are retained in JSON.
- The upright crop uses the accepted flask box expanded 2× per dimension; a unique accepted gripper box is the predeclared fallback. It is resized to a 384-pixel longest side. Four overhead frames lack a unique crop anchor; they are skipped, not silently replaced by full images.
- “No flask visible” in the overexposed overhead view is a negative for visible identification, not proof of physical absence. Support/attachment questions remain unknown there. Clear glass frequently returns table depth.
- The scene was stationary. Repeated frames do not supply independent object arrangements, camera positions, lighting, cap-off cases or positive grasp/dish/blue-cap cases. No confidence intervals or broad accuracy claims are justified.
- The report compares preprocessing conditions, not Decisions versus Responses performance. It does not measure the advertised 10× speed ratio.

## Resume

Raise the account’s effective request allowance, or wait for sufficient capacity, then run:

```bash
python models/decisions_api/batch_evaluate.py --resume
```

The runner checks the saved manifest hash, skips completed requests, preserves raw responses, includes the individual-question pilot in the $0.90 budget, and stops on daily or >60-second rate limits. No successful request needs to be repeated. The narrative above describes this partial run and must be reassessed if new results change its conclusions.

## Requested flask transfer

The operator subsequently authorized picking up the flask and placing it about 10 cm away on nearby clear tabletop. Current SAM detection succeeded, but `hub.vision.to_robot` refused because `registry/calibration/side.json` is absent. No accepted current scene collision audit or calibrated contact-placement tool profile exists. Historical calibration candidates are unaccepted or lack current camera identity/tool validation. No lease or movement command was issued. See [transfer preflight](../flask_transfer/preflight.json) for current measurements and exact blocked gates. The API’s visual predictions were not used to bypass them.


**Later transfer update:** after the operator registered the side camera, the fresh check passed at 3.8 mm. Camera registration is no longer the blocker. Jaw-contact geometry and the current complete collision audit remain unverified; see [updated transfer status](../flask_transfer/README.md). No robot motion was commanded.
