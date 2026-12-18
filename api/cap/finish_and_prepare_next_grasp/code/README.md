# Reviewed grasp and regrasp compositions

Entry points are `experiments/cap_rotation/grasp_turn_cycle.py::advance` and
`experiments/cap_rotation/find_and_prepare_grasp.py::advance`. `code.patch` records
the implementation and tests relative to the existing WetRobo kit, including
dependencies introduced in these composition commits. Apply from a compatible
kit root; existing public hub motion, multiview, object finding and workspace
motion adapters are required. This is not a standalone hardware driver.

Each API returns decisions, measured values, timing and exact image paths. Review
actual images at its returned boundary, then resume the same run. A Python
callback can provide actual judgments during a single call. Never invent future
reviews. Current-pose preparation reuses fresh images and checks pose/aperture;
mask review is bound to the exact detection generation and current pose. Unknown
physical dispatches retain intent instead of replaying.

Live evidence: speed360/next5b used detection, actual review, empty reset
-59.518degrees/79.988s and approach19.767s. speed360/combined5 used current-pose
preparation1.576s and close/capture8.235s. Correct postclose image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792675543332117595.png
This corrects the transcribed image URL in promotion20261022-labowner-0e0aca;
that promotion's workspace receipt paths are correct.

These are supported locked-bottle body trials, not threaded lid opening. Only
side resolves cap contact; head/RealSense crop it. Empty reset angles do not count
toward the bottle journey. The full360degree task is recorded separately in the
journey ledger; this package does not claim completion or cross-bench replay.

`finish_and_prepare_next.py::advance` additionally composes cycle completion and
next-grasp detection/preparation, inferring actual turn/release receipts. Eight
focused tests passed. Live transition8 completed an empty reset in64.588s and
returned the subsequent approach's pre-motion refusal without replaying either
stage. Combined receipts retain all timings, measurements and image evidence.
Promotion20261022-labowner-a4fc18 carries this extension. The patch includes the
composition, offset and motion-free preparation recovery updates through
f0aea5451; dependencies on existing hub guarded motion remain explicit.
