# Timed gripper closure

Last checked: 2026-10-12. Run15 physically exercised closure: commanded ramp
1.004687 seconds, 28 commands, maximum command gap 0.038933 seconds. Encoder
feedback reached 90% of observed travel between 0.836699 and 0.874589 seconds
after the first command. These host-sampled times do not identify physical
contact time or bound feedback latency. No guard fault occurred. Final gap was
about 0.5 mm and images confirmed an empty grasp. Actual recording and metrics:
`../run15_timed_grasp/closure_clip/report.json` and `timed_close_metrics.json`.

The installed public API accepts `arm.grip(0, duration_s=1.0)`. It ramps the
commanded opening from current feedback to the requested opening using a
minimum-jerk curve over about one second. The default subsequent feedback
observation budget is 1.2 seconds. This is a command-ramp duration, not a promise
of physical travel time. Callers omitting `duration_s` retain legacy behavior.
The flask task's `finish_grasp.py close` now requests one second by default
(`--close-duration-s` overrides it).

The implementation uses the leased public RPC and existing native torque,
tracking and workspace guards, plus the table/target contact-load guard. It
checks hub stop events during the ramp and observes the full settling interval.
Unsettled, unchanged or wrong-direction feedback cannot count as a grasp. A
stable aperture is only a holding candidate: confirm the object in fresh images.
Nominal sampling is 30 Hz; slow reads stretch command intervals, which are
recorded. No catch-up command bursts are sent.

Validation: 10 independent offline timed-grip tests and 7 flask-task tests passed;
the public API dispatch smoke test passed without constructing an Arm or making
hardware calls. Installation evidence and the exact patch are in `installation/`.
`install.py` verifies the reviewed module hash and refuses unexpected source or
an existing destination. `smoke_public.py` tests dispatch with a fake callee.

Next grasp: obtain fresh state and images, lift clear before reopening near the
flask, remeasure the target and align fingertip height. Record ramp timing,
measured aperture and settled images during the next authorized grasp. The
Run15 preceding checked retreat achieved 47.8 mm and the subsequent descent
tracked without native faults; this demonstrates response on those motions,
not the cause of the earlier Run13 stalled tail. Additional post-close retreat
was geometrically refused before dispatch. The arm remains closed near the
flask. Height and along-finger offset both remain possible causes of the miss.
