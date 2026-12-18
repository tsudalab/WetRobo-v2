# Failed support review and proposed metric gate

Run09's first stage release failed: image overlap plus an unclassified load
event had been mistaken for actual support. The flask fell to the table at the
microscope front-right. `single-view-stage-support-release` is rejected.

The release adapter now requires a separate fresh metric footprint report,
uncertainty containment, and agreement with the actual object image. The new
read-only audit transforms the supported-source payload envelope to the measured
current pose, checks a reviewed complete silhouette, and compares its entire
horizontal footprint with a measured support polygon. It never moves the robot.
Run from a workspace supplying experiments/molmo_er_grasp and flask_cycles, or
pass --workspace-root. These are experimental components, not a proven placement
skill.

Operator correction, 2026-10-17: keep the fingers closed and check whether the
load rises exactly when the carried flask is expected to reach the stage.
Predict a contact-descent interval BEFORE descending, using the flask's lowest
surface, stage plane and stated measurement uncertainty. Compare the measured
descent at load onset against that interval. Do not widen the interval afterward
to make a detected load fit. Early load suggests an obstruction; missing or
late load leaves support unconfirmed. Keep all native bounds and guards active.
Here joint-load change is a proxy, not a direct pressure measurement.

`contact_timing.evaluate_contact_timing(review)` implements this input check.
The release review now requires its nested `contact_timing` object: expected
descent min/max, observed load-onset descent (metres), prediction/load timestamps,
`gripper_remained_closed`, prediction evidence, descent/load trace, and uncertainty
basis. Input provenance is reviewed by the caller. A timing match is necessary
but does not distinguish flask support from finger contact; the existing image
and footprint reviews still apply. This new check has not been validated by a
successful physical placement.

Offline audit of the actual failed prerelease reports no containment, no verified
rigid attachment, and projected silhouette disagreement. The conservative volume
extends outside the stage by0.330m; this is a volume-hypothesis bound, not a measured
flask overhang. Three geometric tests cover a contained body, a contained centre
with overhanging corners, and zero uncertainty margin on a support edge.

No new stage placement has validated the proposed metric gate. A successful
numeric report remains conditional on the measured support, complete silhouette,
rigid attachment and explicit uncertainty; it must accompany actual supported
release and post-withdrawal verification.
