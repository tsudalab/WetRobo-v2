---
name: reviewed-payload-contact-retreat
description: Audit a purely upward payload retreat from a visually reviewed shallow occupied start, keeping normal tool and actuator guards.
---

# Reviewed contact retreat

Entry: `carry/flask_cycles/reviewed_contact_retreat.py:audit_contact_retreat`,
called by `microscope/microscope_stack/payload_move.py --contact-retreat-review REVIEW`.

Use only after fresh unchanged imagery identifies the occupied-start contact
region. Review native tool and articulated sweeps separately. The payload audit
keeps every obstacle point. A 20–60 mm vertical lift may start within the explicit
envelope padding only when every below-margin point is in the reviewed image
region, signed separation monotonically improves until clear, and the endpoint
reaches the ordinary free-space margin. It does not allow sideways contact,
deeper penetration, a new obstacle, or release. No hardware guard is modified.

Example: preview a lift using `payload_move.py`, inspect its saved blockers,
then supply a JSON review with `prior_report`, `delta_m`, normalized raw image
`raw_normalized_boxes`, `evidence`, and `operator_authorization`. The current
pose must match the refusal. Rebind fresh image evidence and inspect after motion.

## Fast start in a new place

Read runtime vertical, tool geometry, accepted camera calibration and lease
rules; inspect the current grasp and contact region; preview the upward route;
review signed separation; execute through the normal public Cartesian adapter;
inspect the actual lifted payload. Cross-site setup time is not measured.

## Evidence and limitations

2026-10-18 run06/lift1d requested40 mm up and achieved approximately35.5 mm
flange rise. The actual image showed the flask lifted clear. The shallow modeled
occupied start was within5 mm envelope padding, with improving separation and
a clear endpoint. Constraint tests reject lateral motion, deeper motion,
unreviewed points and an uncleared endpoint. This is one lift, not placement.
Pixels, padding and source rigid attachment are reviewed hypotheses for this
bench. Side-camera transparent-object depth still needs per-region inspection.

The subsequent inward transfer was interrupted by communication failures;
the flask remained held. Do not replay its pending displacement without a fresh
state/image after communication and storage have been restored.
