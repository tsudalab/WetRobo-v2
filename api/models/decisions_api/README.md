# Decisions API bench evaluation — labowner

The real follow-up evaluation is **partial: blocked by the account’s 50 requests/day limit**. It is in [REPORT.md](REPORT.md), with saved
per-question/per-condition/per-camera metrics for completed calls and responses in
[evaluation_run/results.json](evaluation_run/results.json). The original
all-positive pilot remains in `data/` and `dry_run/`; it is not the current run.

## Reproduce the saved evaluation

```bash
python -m unittest discover -s models/decisions_api -p 'test_*.py' -v
python models/decisions_api/evaluate.py --dry-run --out /tmp/decisions-dry
python models/decisions_api/batch_evaluate.py --out /tmp/decisions-live
```

Default data is `evaluation_data/`. Default conditions are upright, raw sideways,
upright detection crop, and text-only. Use `--modes upright` for upright only.
Each output must be new. Dry runs never read credentials or call the network.
The live client reads `OPENAI_API_KEY`, then `~/.config/openai/key`; it never
prints, persists, or embeds the key in a request artifact. TLS verification is
on and authorization redirects are disabled. No arm API or lease is used.

The full run batches all eight independent questions per frame/condition because
the account permits only 10 requests/minute. Its per-question latency and input
tokens are the shared batch measurements; equal-share cost is explicitly an
allocation, not a measured marginal cost. Total spend counts each batch once.
The partial `single_question_pilot/` retains directly attributable measurements.
`evaluate.py` remains available for individual-question calls (use `--interval-s 6.2`).
The condition order rotates across question and frame index. Calls are sequential. The batch runner paces starts 6.2 seconds apart and honors
HTTP 429 `retry-after` up to five short retries; daily quotas or waits above 60 seconds stop immediately. Rate-limit attempts are logged. Other
errors stop immediately. Both runners support explicit `--resume` without repeating
completed calls. A failed request preserves partial results;
completed batch responses are appended to `responses.jsonl`, and summaries
checkpoint after each response (individual runner: `records.jsonl`, per frame). Exact wire bodies are gzip-compressed under git-ignored
`requests/`. Prompt text contains no labels, measurements, filenames, or current
scene descriptions. Text-only removes just the image and is a prior-only control.

## Collect in a new place

1. Read the lab notes and inspect both current `look` frames. Do not move the arm.
2. Select a table point from the current overhead **analysis** frame if its camera
   lacks gravity. Do not reuse the old point without inspection.
3. Run the collector against a new output directory:

   ```bash
   python models/decisions_api/collect.py --count 20 --out /tmp/new-data --table-point overhead=X,Y
   python models/decisions_api/review.py --data /tmp/new-data
   ```

4. Inspect every upright frame and available crop on `/tmp/new-data/review/*_sheet.jpg`.
   Author explicit labels using the structure in `evaluation_data/review_labels.json`,
   bound to the **new** frame IDs and image hashes. Do not copy today's answers.
   Missing detections are unknown, never automatically false. Record unknown when
   glare, transparency, occlusion, or cropping prevents the required observation.
5. Apply the reviewed labels, then run dry/live evaluations:

   ```bash
   python models/decisions_api/review.py --data /tmp/new-data --apply /tmp/new-review.json
   python models/decisions_api/evaluate.py --data /tmp/new-data --dry-run --out /tmp/new-dry
   python models/decisions_api/batch_evaluate.py --data /tmp/new-data --out /tmp/new-live
   ```

Dependencies are in `requirements.txt`. Collection uses local hub camera brokers,
SAM, NumPy/OpenCV/ZeroMQ, and the existing object catalogue. Set `WETROBO_HUB_ROOT`
or `--hub-root` elsewhere. This bench's camera names, object exemplars, table point,
lighting and display rotations are dependencies, not portable constants.

## Evidence and transforms

Collection calls the exact `hub.objects.find` / `hub.vision.objects_on_table`
implementations behind MCP `find_object` / `find_objects`, all on one frozen frame.
It requires age <3 seconds, advancing timestamps and unique RGB hashes. Raw JPEG,
depth, intrinsics, candidate masks, measurements, overlays and camera metadata
are preserved. Overlays are published on
[labowner's analysis page](http://100.64.0.1:8090/analysis/labowner).
The original hub-derived labels survive review in `hub_ground_truth` and
`manifest_before_review.jsonl`; the manifest stores explicit review provenance.
The visual reviewer is the Codex agent, **not an independent human annotator**.

`display_rotated_cw_deg` is saved at collection, never recovered from today's
metadata for an old frame. Side is 90° clockwise; overhead is 0°. Consequently
“sideways” means raw/as-captured and is identical to upright for overhead; do not
interpret pooled camera results as an orientation-only experiment.

Crops use the unique accepted flask bounding box, expanded 2× in each dimension
and clamped to the source image. If no unique flask exists, use a unique accepted
gripper box. If neither exists, skip, with the reason in results. Crop in original
coordinates, rotate upright, then resize preserving aspect ratio to a longest side
of 384 pixels. Store anchor, original detection box, crop box and output size.
This predeclared fallback preserves some negative views but creates camera-dependent
crop content; crop results are conditional on detection success. A crop changes
context, scale, and JPEG encoding, not just object size. Upright side images are
also JPEG re-encoded after rotation. API images have no boxes or annotations.

## Questions and labels

| Question | Reference and limitations |
|---|---|
| `flask_on_table` | Side: agent visual judgment of apparent support, informed by upright image and crop. Hub depth is a proxy because transparent glass returns table depth. Overhead: unknown. No independent contact verification. |
| `pink_cap_on` | Side: pink cap visibly at flask neck. Overhead: unknown. Cannot establish tightness or seal. Original hub box-overlap proxy is retained separately. |
| `closest_object` | Hub nearest bounding-box centre in image pixels among **all** catalogue choices, unique detections and >5 px winner margin required. Not physical distance. Unknown if ambiguous or in crop. |
| `visual_proximity` | Hub centre distance / flask longest box side: far ≥2, near ≥1 and <2, very near <1; unknown within 0.1 of boundaries. Unknown in crops. Not collision clearance. |
| `blue_cap_visible` | Explicit agent review for visibly identifiable blue cap; cables do not count. No positive examples in this scene. |
| `gripper_holding_flask` | Explicit review for visible holding between jaws; empty jaws and a separate resting flask are negatives. No positive holding examples. |
| `petri_dish_visible` | Explicit review for visibly identifiable Petri dish on the imaged tabletop; false does not prove physical absence of glassware. No positive examples. |
| `flask_visible` | Visible identification: side yes, overhead no. Overexposure and clear glass prevent concluding physical absence. Both classes occur, but class and camera are confounded. |

Crops have separate ground truth. Questions about full-image geometry are unknown
when the crop loses objects. Unknown labels and refusals are excluded from agreement,
with coverage/refusal counts retained. Missing crop input causes no API call.

Agreement: predicate probability ≥0.5, exact choice, or nearest score index (half-up).
Metrics include Brier score, mean P(true) on yes versus no, class counts and balanced
accuracy when both classes exist, score MAE, and p50/p95 HTTP wall time (linear
interpolation, excluding preprocessing). Single-class means are not calibration
validation. Twenty repeated frames per camera are one stationary arrangement,
not 40 independent scenarios or a generalization benchmark.

## API and cost

[Official Decisions guide](https://developers.openai.com/api/docs/guides/decisions),
checked 2026-10-09: `gpt-6-luna`, `POST /v1/decisions`, predicate/choice/score questions,
$0.10 per million input tokens and no output/cache charges. Regional processing
premiums and long-context multipliers may apply. This client uses the global endpoint,
short requests, and inline JPEGs. We did not query a billing invoice; reported cost
is **actual response input tokens × the published standard rate**, not the old
heuristic estimate. This study does not test the advertised Responses speed ratio.

The evaluator defaults to a $0.90 run budget, reserves at least $0.01 before each
call (or 20× the high token heuristic if greater), debits actual reported tokens,
and stops on any API/accounting error. The reservation is conservative local policy,
not an API-enforced billing limit. It caps attempts at 2,000 and never retries in the individual runner; the batch runner retries only explicit 429 responses.
The individual-runner budget applies per invocation. The batch runner includes the saved `single_question_pilot/results.json` cost in its $0.90 check; include any other runs separately.
Preflight estimates use text bytes/4 plus 32×32 patches, explicitly uncalibrated.
Local image/request caps are client policies, not claims about the API limits.
