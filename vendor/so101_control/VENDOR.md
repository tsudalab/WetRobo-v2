# vendor/so101_control — the SO-101 low layer as partnerlab runs it

labb's so101_control (the HTTP API on :8091 that hub/so101.py drives), from the site/labb snapshot
of 2026-11-04, as it stands on partnerlab on 2026-11-07, so that a bench set up from GitHub has
everything in this repository (operator: 「ちゃんと完結するように」). Changes made on partnerlab:

- control_policy.json `positive_wrist_roll_block_above_deg` (null here; labb's arm: -98) replaces the
  hard-coded block of positive wrist roll near -96 degrees, which belonged to labb's arm (operator, 2026-11-07).
- enable_holding.py: holding torque at the present position (goal first, then torque), API stopped.
- record_ranges.py: re-measure joint ranges by hand, keeping homing.
- guarded_so101.py: the arm model is vendor/so_arm100/SO101/so101_new_calib.urdf (this repository),
  the state folder is ~/.local/state/so101-control for whoever runs it.

Run (arms/<arm>.json server_argv): sg dialout -c "cd <hub>/vendor/so101_control && python api_server.py --no-cameras"
with the lerobot environment. The excluded parts are labb's run evidence (20 MB) and backups.
