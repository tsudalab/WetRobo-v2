# Table placement verified; return attempt stopped (2026-10-24)

The operator's newest “乗ってる” answered the question about table438. With a
new own lease acquired using reset=false (the arm was holding), search_capture439
confirmed current unchanged placement. release440 used the existing operator
support branch: opening0.52→0.99, command ramp1.0046s, opening/capture5.2807s.
All three images showed the same large flask settling onto the table. The input
quote's parenthetical identifies the placement; the actual verbatim quote is
only “乗ってる”. It is independent of the earlier stage417 support confirmation.

Empty retreat441 and subsequent stationary search_capture442 independently
showed the large flask remaining on the table, separate from the smaller flask.
Thus microscope-to-table placement succeeded as a slow continuation. Neither
direction under10seconds nor an autonomous repeatable full cycle is established.

Return attempt: approach443 left the cap below the open gap. The next requested
35mm descent/15mm negative-x correction in approach444 produced table contact
instead of opposing cap contact. Fresh RealSense showed fingertips pressing the
table; q5 increased1.06179→1.24985 and q6 shifted about0.06rad. No close command
was sent. The native approach load monitor reported no fault despite the actual
contact. Its scalar load-rise result is not object-contact or no-contact proof.

Collision event was recorded at1792845459.7957, then stop_arm was called. No further
motion is authorized by this note. Respect the stop; do not reset or home to
recover or replay the failed descent. Read current hardware and obtain an actual
resume instruction before any continuation.

stopped445 all-camera capture was stationary at endpoints, max joint change0.
Measured q=[0.74368,2.09965,-0.60872,-1.70864,1.27428,-1.91812], opening0.9914,
flange[0.2514,0.0163,0.651]m. These are evidence, not target defaults. The flask
is independently on the table and the gripper is empty/open. The wrist values
changed after commanded motion ended; one snapshot alone does not establish
long-term stability. Later current status should be compared to this record.

Directive110 requested move_reviewed→mark_event composition. Existing adapter
now has move_capture_and_mark_event, using its existing lower motion/capture
function and hub.clips.request, with post-image callback or event-only resume.
No motion/event implementation was copied. Fifteen no-arm tests passed. Physical
validation of this exact composition remains pending due to the stop; it is not
eligible for promotion based on earlier path429/436 component success.

Later read-only status at1792845775.2233 matched stopped445's rounded joint
values, about274s apart; this is sampled evidence, not continuous monitoring.
recovery446_preview exercised the new composition without --execute: the public
planner returned plan_unavailable for a hypothetical60mm upward displacement
preserving the current tool axis (position residual0.00014137m, axis error2.61893
degrees). The outer result was no_motion and no event was dispatched. Its fresh
q6 reading was-1.91646rad, so do not claim every subsequent sample was identical.
This preview establishes neither a viable recovery nor physical success of the
motion-to-event composition. No movement followed stop_arm.
