# Current-state grasp composition, 2026-10-25

Extended existing TopGrasp and its imported vertical-move/capture/event APIs.
The catalog search for mark_event + grasp_from_above returned no composition;
`--event-before` now imports move_reviewed._event_api, the native clips backend,
before the selected action. The durable sequence retains both complete receipts.
No retry of an uncertain event write and no new physical motion restriction.

## Measured trials

- 716/717 used fresh paired body/tool landmarks, retaining the roughly40.7mm
  absolute ray disagreement as uncertainty. 717 selected a distant wrist branch
  and stalled at6.704Nm, ending53.897mm from the requested point and38.753degrees
  from the intended full orientation. It was labelled stalled; no close occurred.
- Full-rotation selection now considers position-valid local candidates even
  when their orientation is approximate. The prior angular rejection excluded
  a0.088rad local candidate in favour of a4.27rad distant one. Angular error is
  still optimized and reported. Axis-only behavior is unchanged. The workspace
  hub.patch contains the shared-runtime change; the selection regression is
  arm-free evidence, not proof of accurate physical full-orientation motion.
- 718 requested50mm empty upward travel: residual1.932mm, orientation error
  14.46degrees. Lighting expired during capture; public light request plus the
  existing refresh-transfer recovered current evidence without replaying motion.
- 719 integrated positive56degree face roll stalled: actual-0.031degrees,
  peak5.487Nm. 720's opposite-direction search selected no improving candidate.
- 721 reused jaw-preserving pointing correction. Public tool-axis error0.5degree,
  but the observed projected face error changed33.947 to29.319degrees versus
  the model's0.508degree prediction. Approximate approach alignment was reviewed;
  neither precise parallelism nor a grasp was established.
- 722 requested70mm downward approach: position residual6.880mm and orientation
  error1.845degrees, no reported contact fault. 723 requested a further25mm down,
  also without a reported contact fault. These are not support/contact proofs.
- 724 composed close and40mm verification lift. At0.35s the public close returned
  aperture0.12 /8.3mm and holding_something=true. After the lift it read0.0014;
  side and RealSense showed the flask still on the table, with changed orientation.
  This was a failed retained grasp. Position residual4.803mm, rotation4.636degrees,
  lower motion6.036s, complete upper call8.643s. No successful transfer occurred.
- The new event-before entry then recorded this failure and called
  TopGrasp.refresh_transfer in one invocation. Event stage0.00144s, observation
  stage3.360s. It did not repeat closure or lift. This validates the event/observe
  handoff only, not a successful grasp-transfer or promotion qualification.

724 action evidence:
`body724_grasp_lift/transfer/report.json`, image
http://100.64.0.1:8090/analysis/labowner/snapshot-1792877708742723441.png

Event/current-observation combined receipt:
`body724_grasp_lift/grasp-search-1792877744936148433.json`, image
http://100.64.0.1:8090/analysis/labowner/snapshot-1792877744951296342.png

The short close observation may be transient; it does not establish a retained
body grasp. Use the existing public grip observation parameter and actual lifted
object evidence, not an added aperture threshold. The grasp remained uncertain
because projected overlap did not reliably identify both pads at insertion depth.
Re-identify the moving finger surfaces before another body approach. Do not reuse
these pixels, deltas, poses or angles as API defaults.

## Software and remaining work

145 arm-free tests passed across full-rotation/native path, pointing, capture
waypoint handoff, vertical move, grip/capture, grasp continuation and event review.
The waypoint measurement now consumes its own retained camera observation via
the existing measure_scene API; propagation/order are unit tested. Live execution
of that particular measurement branch has not yet been exercised after this change.

Latest state: gripper empty and closed above the displaced flask on the table.
All722–724 continuations and the event/refresh process terminated normally; no
pending continuation or motion remains. Ten-second repeatable whole transfer is
unfinished. No promotion requested for these changes.
