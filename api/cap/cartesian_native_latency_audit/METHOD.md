# cartesian-native-latency-audit

**Status: in_use**

Extended cap/cap_rotation/profile_turn_latency.py::profile_cartesian(receipt,motion_logs), read-only native-log phase attribution by arm and dispatch interval. No motion or guard changes.

## Setup

Exclusive own labowner lease, lift394/move/move/report.json dispatch interval matched against hub state/motion/arm1-*.

## Measured results

lift394: public move-to-hold39.6271s,6 native segments,logged31.1204s,unattributed8.5067s. Baseline6.4698s,step5.9742s,settling_curve10.8847s,gain_ramp3.0794s,holding1.7867s,mit_refresh1.8267s. Nominal reported pass duration4.55s is not elapsed motion API wall time. Exact artifact microscope/microscope_to_table_20261024/lift394_latency.json.

## Verdict

Repeated segment preparation/settling dominate this observed move. Reducing image measurements (0.098s) cannot achieve10s whole transfer. No controller, gains, native guard or joint-command changes were made; whole grasp-to-supported-release timing remains unmeasured.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): lower61 nominal pass3.0s but actual call37.7019s,6 native segments, all plateau at about9.5mm final error. Summed baseline6.2718s, settling10.6199s, unlogged7.7588s. clear57 successful80mm retreat actualcall12.1904s,2 segments,0.95mm residual; full composition20.701s.
- 2026-10-24 (labowner, verdict): Useful measured evidence for optimizing repeated setup and identifying ineffective endpoint repetition. These are individual move timings, not full transfer timings. Shortening nominal duration alone cannot eliminate measured baseline/settling overhead; native guards unchanged.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Reuse cap/cap_rotation/profile_turn_latency.py::profile_cartesian to attribute public Cartesian calls to native logged phases without moving hardware.
- 2026-10-24 (review, from a session): (cartesian-native-latency-audit) in_use: Center291 took 49.037 s over eight native segments: step time 7.079 s, baseline 8.615 s, gain ramp 4.104 s and settling 12.007 s. Later single-stream path429 took 8.506 s motion and 11.047 s for the adapter, showing a substantial reduction without proving a complete ten-second transfer. Use measured end-to-end phase timing to find repeated lower-executor overhead; reducing nominal duration alone does not remove initialization and settling.
