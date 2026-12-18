# Decisions bench evaluation — labowner

Status: live; complete: False. 40 frames, 25 requests built.
One question per request: latency and cost are attributable to that question.

| Question | Mode | Scored / total | Agreement | p50 / p95 seconds | Input tokens | Nominal USD |
|---|---|---:|---:|---:|---:|---:|
| blue_cap_visible | crop | 1 / 1 | 1 | 0.3016 / 0.3016 | 314 | 3.14e-05 |
| blue_cap_visible | sideways | 1 / 1 | 1 | 0.3762 / 0.3762 | 884 | 8.84e-05 |
| blue_cap_visible | text_only | 0 / 1 | unmeasured | 0.2496 / 0.2496 | 26 | 2.6e-06 |
| blue_cap_visible | upright | 1 / 1 | 1 | 0.2762 / 0.2762 | 884 | 8.84e-05 |
| closest_object | crop | 0 / 1 | unmeasured | 0.2706 / 0.2706 | 318 | 3.18e-05 |
| closest_object | sideways | 1 / 1 | 1 | 0.3896 / 0.3896 | 888 | 8.88e-05 |
| closest_object | text_only | 1 / 1 | 1 | 0.1984 / 0.1984 | 197 | 1.97e-05 |
| closest_object | upright | 1 / 1 | 0 | 0.2904 / 0.2904 | 888 | 8.88e-05 |
| flask_on_table | crop | 1 / 1 | 1 | 0.2407 / 0.2407 | 310 | 3.1e-05 |
| flask_on_table | sideways | 1 / 1 | 0 | 0.2699 / 0.2699 | 880 | 8.8e-05 |
| flask_on_table | text_only | 0 / 1 | unmeasured | 0.2163 / 0.2163 | 26 | 2.6e-06 |
| flask_on_table | upright | 1 / 1 | 1 | 0.5741 / 0.5741 | 880 | 8.8e-05 |
| gripper_holding_flask | crop | 1 / 1 | 1 | 0.2763 / 0.2763 | 316 | 3.16e-05 |
| gripper_holding_flask | sideways | 1 / 1 | 1 | 0.3776 / 0.3776 | 886 | 8.86e-05 |
| gripper_holding_flask | text_only | 0 / 1 | unmeasured | 0.5418 / 0.5418 | 26 | 2.6e-06 |
| gripper_holding_flask | upright | 1 / 1 | 1 | 0.3165 / 0.3165 | 886 | 8.86e-05 |
| petri_dish_visible | crop | 0 / 1 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| pink_cap_on | crop | 1 / 1 | 0 | 0.2635 / 0.2635 | 322 | 3.22e-05 |
| pink_cap_on | sideways | 1 / 1 | 0 | 0.2671 / 0.2671 | 892 | 8.92e-05 |
| pink_cap_on | text_only | 0 / 1 | unmeasured | 0.2675 / 0.2675 | 26 | 2.6e-06 |
| pink_cap_on | upright | 1 / 1 | 0 | 0.303 / 0.303 | 892 | 8.92e-05 |
| visual_proximity | crop | 0 / 1 | unmeasured | 0.325 / 0.325 | 323 | 3.23e-05 |
| visual_proximity | sideways | 1 / 1 | 0 | 0.3979 / 0.3979 | 893 | 8.93e-05 |
| visual_proximity | text_only | 0 / 1 | unmeasured | 0.2384 / 0.2384 | 26 | 2.6e-06 |
| visual_proximity | upright | 1 / 1 | 0 | 0.37 / 0.37 | 893 | 8.93e-05 |

Actual reported usage: 12,876 input tokens; standard-rate cost $0.001288. Invoice not queried.

Heuristic estimate: 12,400 input tokens, $0.001240. This is not measured usage or a billing bound.

Ground truth coverage (one label per frame):
- flask_on_table: unknown/None: 20, visual_review/True: 20
- pink_cap_on: unknown/None: 20, visual_review/True: 20
- closest_object: measured/culture_flask: 16, unknown/None: 24
- visual_proximity: measured/0: 20, unknown/None: 20
- flask_visible: visual_review/False: 20, visual_review/True: 20
- blue_cap_visible: visual_review/False: 40
- gripper_holding_flask: visual_review/False: 40
- petri_dish_visible: visual_review/False: 40

| Predicate | Condition | Yes n | Mean P on yes | No n | Mean P on no | Brier |
|---|---|---:|---:|---:|---:|---:|
| blue_cap_visible | crop | 0 | unmeasured | 1 | 0 | 0 |
| blue_cap_visible | sideways | 0 | unmeasured | 1 | 0 | 0 |
| blue_cap_visible | upright | 0 | unmeasured | 1 | 0 | 0 |
| flask_on_table | crop | 1 | 0.92 | 0 | unmeasured | 0.0064 |
| flask_on_table | sideways | 1 | 0 | 0 | unmeasured | 1 |
| flask_on_table | upright | 1 | 0.86 | 0 | unmeasured | 0.0196 |
| gripper_holding_flask | crop | 0 | unmeasured | 1 | 0.03 | 0.0009 |
| gripper_holding_flask | sideways | 0 | unmeasured | 1 | 0 | 0 |
| gripper_holding_flask | upright | 0 | unmeasured | 1 | 0 | 0 |
| pink_cap_on | crop | 1 | 0.05 | 0 | unmeasured | 0.9025 |
| pink_cap_on | sideways | 1 | 0 | 0 | unmeasured | 1 |
| pink_cap_on | upright | 1 | 0 | 0 | unmeasured | 1 |

Predicate labels combine explicit agent visual reviews with hub geometric proxies; neither verifies physical support, seal, or absence of transparent glassware. Unknown labels are excluded from agreement. Refusals are counted separately. See ../README.md for derivations.
Repeated stationary frames are correlated; this is an acquisition/integration pilot, not evidence of generalization. Text-only requests contain exactly the same text and choices with the image removed; no hub measurements or answers are sent.
The score measures image-space proximity, not safe physical clearance. This experiment does not control motion. The advertised 10x Responses speedup is not tested by this baseline.
