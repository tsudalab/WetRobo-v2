# Decisions bench evaluation — labowner

Status: dry_run; complete: True. 40 frames, 320 requests built.
No API call was made. Accuracy, latency and billed tokens are unmeasured.

| Question | Mode | Scored / total | Agreement | p50 / p95 seconds | Input tokens | Nominal USD |
|---|---|---:|---:|---:|---:|---:|
| closest_object | image | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| closest_object | text_only | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| flask_on_table | image | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| flask_on_table | text_only | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| pink_cap_on | image | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| pink_cap_on | text_only | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| visual_proximity | image | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |
| visual_proximity | text_only | 0 / 40 | unmeasured | unmeasured / unmeasured | unmeasured | unmeasured |

Heuristic estimate: 126,000 input tokens, $0.012600. This is not measured usage or a billing bound.

Ground truth coverage (one label per frame):
- flask_on_table: proxy/True: 20, unknown/None: 20
- pink_cap_on: proxy/True: 20, unknown/None: 20
- closest_object: measured/culture_flask: 19, unknown/None: 21
- visual_proximity: measured/0: 20, unknown/None: 20

Predicate labels are geometric proxies, not verified support or attachment. Unknown labels are excluded from agreement. Refusals are counted separately. See README.md for derivations.
Repeated stationary frames are correlated; this is an acquisition/integration pilot, not evidence of generalization. Text-only requests contain exactly the same text and choices with the image removed; no hub measurements or answers are sent.
The score measures image-space proximity, not safe physical clearance. This experiment does not control motion. The advertised 10x Responses speedup is not tested by this baseline.
