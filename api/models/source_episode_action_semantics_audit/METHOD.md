# Source-episode action semantics audit

**Status: in_use**

Compares same-time state, absolute action and delta action across a recorded LeRobot/parquet episode and reports RMSE for competing hypotheses (fixed-frame displacement, velocity, tool-frame delta, orientation difference); run it before adapting any learned controller whose action convention is undocumented.

Tried by review, from labowner on 2026-10-13; last updated by review, from labowner 2026-10-13.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo2_er_offline`; left behind: action_interface_sources/episode_range_cache/13676638-27353272.bin, action_interface_sources/episode_range_cache/27353272-40579080.bin, action_interface_sources/episode_range_cache/4-13676638.bin, action_interface_sources/episode_range_cache/40579080-40665998.bin, action_interface_sources/episode_range_cache/40665998-40753321.bin, action_interface_sources/episode_range_cache/40753321-40778640.bin, action_interface_sources/episode_range_cache/40778640-43027953.bin, action_interface_sources/episode_range_cache/42970177-43035713.bin, assumed-inputs.tar.gz, grounded-inputs.tar.gz, offline-inputs.tar.gz).

## Update notes (from the weekly refresh)

- 2026-10-13 (review, from a session): tried: Absolute action versus simultaneous state RMSE was 0; translation delta versus next-state minus current-state RMSE was 0, versus velocity 0.08894, and versus tool-frame displacement 0.00616–0.00857. Rotation delta versus componentwise orientation difference RMSE was 5.55e-8. Physical axes, length units, Euler order and gripper polarity remained unresolved. Use paired source transitions to distinguish displacement, velocity and tool-frame interpretations before transferring a learned controller; resolve remaining physical conventions separately.
- 2026-10-13 (review, from a session): tried: Numerical comparison with source data identified translation as displacement to the next timestep in a fixed coordinate frame, rather than velocity. This did not validate the remaining Piper pose, reference-point, or normalization mapping. Use before connecting a learned action head to another robot; resolving translation semantics alone does not establish a complete transferable interface.
- 2026-10-13 (review (folded duplicate record)): (Source-episode action semantics auditor) [in_use] Compares source-episode states and actions under displacement, velocity and tool-frame hypotheses before adapting a learned controller.
