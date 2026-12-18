# Transfer continuation 305, 2026-10-24

Goal remains both microscope-to-table and table-to-microscope transfers within
10 seconds, repeatedly verified. No transfer was executed in this continuation.
Previous turn made progress by repairing duplicate backend adoption.

## Current evidence

Public status at unix 1792813859.562 and 1792813943.553 has identical reported
six-joint values and gripper ratio 0.4671, matching the earlier recovery record.
This adds an 84-second unchanged endpoint interval, not continuous stability
or a verified attached payload. Shared coned status at 1792813909.117 reports
`running=true, adopted=true, initialised=true`.

Calibration lease acquired/renewed at 1792813445.309, TTL 1800 seconds, still
belongs to calibration. Its expected expiry is 1792815245.309 unless renewed.
The replacement calibration watcher PID 4179143 exists. Its latest log result
at 1792813663 says both camera checks lacked visible anchors. Do not describe
the old calibration run as live just because this replacement watcher exists.
No other owner's lease has been changed. Labowner is first in the public queue.

Fresh three-camera evidence:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792813909691742554.png

The gripper has a visible pink feature. The complete flask body cannot be
confirmed attached from these views; earlier commentary saying the flask was
still retained was corrected. Multiple flasks are visible near/on the microscope.
Do not infer an empty gripper or a supported release from this uncertainty.
No fall was observed. Side/head remain registered, but live independent checks
are refused for lack of this caller's lease. RealSense remains refused and was
used only for RGB review. No calibration transform changed.

## Verified running wait

`watch_arm_availability.py` calls only the public lease queue API. It keeps the
existing viewer present in line and logs availability every 30 seconds. It does
not acquire, release, reset, hold, or command the arm. It exits when availability
is offered to this viewer or its 1800-second observation window ends.

Started unix 1792813981.224; exec session **92678**. Log:
`experiments/hub_controller_recovery/availability305.jsonl`.
Poll this exact handle before starting anything else; a timeout does not mean
it stopped. Once available, acquire normally with reset=false for physical-state
inspection, since payload status is unresolved. Freshly identify the object and
support before a recovery motion. Never reuse the diagnostic pose as a target.

## Timing evidence for the next optimization

Existing `profile_turn_latency.py` was run on center291's actual move receipt;
output is `experiments/microscope_to_table_20261024/center291_latency.json`.
The call took 49.037 seconds across eight native log segments. Logged `step`
time was 7.079 seconds, baseline 8.615, gain ramp 4.104, settling curve 12.007;
11.073 seconds remained outside native log spans. Endpoint error was 8.43 mm,
`within_tolerance=false`. This is a failed individual positioning call, not
either complete transfer time. Repeated initialization and ineffective endpoint
correction are concrete optimization candidates after current control recovery
and supported placement work. Changing only nominal trajectory duration would
not remove most of this measured time. No speedup is claimed yet.
