# Next task (left by the operator; start here)

Continue the Decisions API evaluation in models/decisions_api/ (you are labowner; your previous pilot is committed on this branch). An API key now exists at ~/.config/openai/key; the client already reads it from there. Never print it.

First real calls, made by hand on frame side_000 (flask with its pink cap clearly on the table), with your questions:
- as captured (the side camera's analysis frame is sideways; the table looks like a wall): flask_on_table 0.02, pink_cap_on 0.01 — wrong.
- rotated upright, as the monitor shows it (the camera's display_rotated_cw_deg in state/frames/<camera>.json): flask_on_table 0.53, pink_cap_on 0.05.
- upright crop around the hub's flask box (2x the box, 384 px): flask_on_table 0.81, pink_cap_on 0.07 (still wrong).
- Each call took 0.36-0.6 s, ~850-1400 input tokens, 0 output tokens; three repeats gave identical probabilities.

Do now:
1. Send images upright (rotate by the camera's display rotation) by default; keep the sideways variant as one condition, since orientation is itself a finding.
2. Add a crop condition: crop around the hub's own detection (find_object / locate box), upright.
3. Fix the evaluation's weakness: every ground truth so far is "yes". Add questions whose answer in these frames is known to be "no" (e.g. a blue cap present, the gripper holding the flask, a petri dish on the table), and re-collect frames now: the scene has changed (the flask is gone from the overhead camera, which gives real negatives there — but report "not found" carefully, since clear glass is hard to see).
4. Run the full evaluation for real: per question and condition (sideways / upright / crop / text-only), agreement with ground truth, calibration (mean probability on yes vs no cases), latency p50/p95, input tokens and actual cost. Keep the total under $1.
5. Write results JSON and an honest report; say which questions this API can and cannot answer here. share_insight the orientation finding and anything else non-obvious.
Do not move the arm and do not take a lease.
