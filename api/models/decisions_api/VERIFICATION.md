# Verification — 2026-10-09 follow-up

- `bash src/check_setup.sh`: all checks pass; no hardware bringup or movement.
- `python -m unittest discover -s models/decisions_api -p 'test_*.py' -v`:
  11 tests pass. Includes camera rotation direction/crop bounds, unknown/refusal
  exclusion, real-usage versus estimated cost, no-network/no-key dry run,
  budget reservation, batch accounting counted once, no repeated successful
  calls on resume, and immediate stop on daily/long rate limits.
- Full offline design: 40 fresh frames, 8 questions, 4 conditions, 1,280 planned
  answer slots, 32 skipped slots because four overhead frames have ambiguous crop
  anchors. Ground truth was visually reviewed before paid calls and is hash-bound.
- Live: 24 individual-question calls, then 15 eight-question batch calls (120
  answers over four frames). 33,242 reported input tokens total; zero output;
  standard-rate usage cost $0.0033242. Recovery probes are included once in the
  individual-question results, not additional uncounted calls.
- Actual server accepted predicates, choices and scores. Text-only refusals and
  image misclassifications are retained. Actual full evaluation remains incomplete:
  HTTP 429 at 50 requests/day, `retry-after=1728` seconds. No background retry.
- Requests/response bodies and hashes saved. Results expose coverage, per-camera
  metrics, yes/no probability means, Brier/MAE, latency and token/cost accounting.
  Batch latency and costs are shared; equal allocations are not marginal billing.
- User subsequently requested a flask transfer. Read-only preflight saved in
  `../flask_transfer/`; no lease or motion commands. Missing registered transform
  and accepted current collision scene prevent a motion-ready plan.

No claim of full evaluation completion, validated grasp policy, generalization,
independent human ground truth, cap tightness, physical absence of transparent
objects, or motion certification is made. `submit_work` was not used because it
would queue a robot replay for this incomplete evaluation/transfer.
