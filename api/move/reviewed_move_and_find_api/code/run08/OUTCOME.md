# Run08: failed cap alignment, 2026-10-22

Operator authorized final downward error up to5degrees and independently reviewed
opposing fingers in head, side and RealSense before a cap turn. No closure or roll
command was issued. Verified object roll remains0degrees.

Side/head calibration passed native independent table checks0.33/0.41degrees.
RealSense calibration remained withdrawn and was used for RGB review only.
An owned lease performed normal zero/home before approach.

The initial direct approach was rejected before motion: all69 below-margin cloud
points projected onto the white cap. Refreshing the cap-only appearance label
allowed the ordinary native/articulated path checks to pass with a reviewed5mm
planning buffer. The resulting approach reached1.9526degrees downward error,
but displaced the upright bottle; all3 actual views showed cap outside one finger.
No closure followed.

An empty60mm jaw-lift with a20degree temporary tilt cleared the hand. Fresh
head/side rays localized the moved cap (2.2565mm ray residual). Pure-down numerical
planning missed the old2degree target at2.2787degrees. A candidate requested within
the approved5degree cone passed the ordinary planner and path checks and executed.
Final measured downward error3.6994degrees and position residual2.38mm passed
task acceptance, but the bottle toppled during this approach. The precise contact
point/time was not observed; attributing the failure solely to angle is unsupported.
Afterward head/side show the bottle lying on its side, cap attached; RealSense
loses the bottle beyond its right image edge. No visible pool in the available
head/side views is not a leak inspection or seal certification.

The native approach load monitor had no fault. Peak rises in joint order were
[0.2859,0.3243,0.0467,0.0968,0.0139,0.0120]Nm. Thus normal torque protection does
not establish object stability or successful contact; it can miss a bottle tip.

Called stop_arm after the failed-image review. Open empty arm held at its measured
pose; do not replay any saved pose or target. Physical recovery needs a new reviewed
plan or operator restoration and inspection before the cap-turn task resumes.

Evidence: top35b/receipt.json, empty_lift/report.json,
top_realign5/receipt.json and after_tip_views/snapshot.png. All new scripts used
the public Cartesian API; native torque/tracking/workspace/lease guards remained.

Next implementation work: constrain target-contact exemption to a reviewed terminal
approach and detect target displacement during approach; ignoring the whole cap
through a changing-orientation sweep does not protect its stability. Keep downward
acceptance and actual opposing-contact review as independent gates. Fold fresh
triangulation and approach into one reusable call before another repeated attempt
(hub repeated-chain feedback). No safe recovery or720degree task success claimed.
