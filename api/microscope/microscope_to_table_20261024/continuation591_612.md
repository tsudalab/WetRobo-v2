# Continuation 591–612, 2026-10-25

Goal remains active: microscope/table transfer in ten seconds per leg. No such
transfer or body grasp succeeded in these trials. Prefer the body when it fits,
per operator. Do not optimize an accepted orientation for a smaller numeric error.

## Observations and failed approach

- Head/side accepted calibration passed; RealSense extrinsics remained refused.
  Use RealSense RGB/camera-frame depth, never its refused robot transform.
- Head black-finger depth was unreliable. Side table point at raw431,671 selected
  the table; an earlier side selection at410,527 selected a foreground bottle.
- Body593 same-camera depth-relative approach did not center the gap in head.
- Retreat597 (back50mm/up40mm) succeeded after pure-up planning failures.
- Local598 completed five physical calibration/test moves. Held-out prediction
  error0.634px; image-goal error2.040px; measured-feedback prediction2.481px.
  It missed its original2px criterion. Later explicit3px probe review did not
  rewrite that result or camera calibration. Its tracked features are invalid
  after subsequent orientation changes; do not reuse its old jaw anchor.
- Body600 zero-vertical image correction reached a useful hover. Body601 requested
  45mm down, underreached by19.13mm, joint4 load rose0.808Nm, and the flask moved.
  No closure. Restoring the old accepted orientation was insufficient because
  the flask itself had turned after the reference photograph.
- Contact602 used capture_and_mark_event to record the actual collision review.
  The event time preceded submission by more than a minute; video-buffer coverage
  was not verified. Retreat603 raised the empty gripper40mm.

## Current orientation and state

- Body604 negative roll requested66.237deg and achieved65.626deg; q6 ended near
  -2.08373rad. Native reached=false from0.611deg residual. No micro-correction.
  Head projected difference changed78.06deg to47.41deg. Positive crossing of the
  previously observed q6 plateau near-0.935rad remains a failed direction; do not
  blindly retry it. Runtime command bounds are not verified mechanical bounds.
- Body605 was a read-only pointing search. Body606 chose a20degree tilt instead
  of the more numerically aligned30degree option. Actual axis error0.8deg,
  position residual1.68mm. Original report records a post-review KeyError from
  a missing projected angle when fingertips were marked unknown; preserve it.
  The adapter now leaves unavailable angle improvement null. It also now forwards
  requested duration into pointing planning/execution (previously omitted).
- Body607 stationary open-close-open identified actual moving fingers in all
  cameras. Empty, no flask contact, no camera or mount registration written.
  Native mount estimator returned30deg as a diagnostic candidate, NOT adopted.
  Use paired changed-pixel images to distinguish pads from cable/housing.
- Body608 capture/event composition reviewed current empty hand, kind=null.
- Body609 side black-pad samples reported69/77mm height but inconsistent metric
  spacing; do not promote them into exact finger geometry. Body height12mm is
  a hypothesis throughout.
- Body610 preview/body611 live hover used same-camera height-plane hypotheses
  (pads70mm, body12mm) and relative point arithmetic. Requested delta roughly
  [21,-27,+27]mm is almost horizontally level in this robot frame. Body611 took
  10.798s including capture. No grasp, no descent, no new observed collision.
- Latest physical state is body611/body612: open empty hand above table flask;
  microscope stage empty. q=[-0.23787,2.15152,-1.81294,0.35584,1.18836,-2.08148],
  ee=[0.4476,-0.0224,0.8768]m, aperture0.9914. These are historical measurements,
  never defaults or commands. Remeasure on continuation. Lease holder labowner.

## New requested compositions

- capture_views.capture_and_mark_event extends the existing durable event flow;
  real event branch contact602 and no-event body608 executed. Seven unit tests pass.
- Directive117: reviewed_vertical_move.capture_and_measure / --observe-only
  calls existing capture/event/search and measure_scene. The latter now accepts
  an exact retained observation, importing face_plane.load_observed_frame.
  One review file supplies current event judgment and named point selections.
  No second capture, no robot movement, no code-copy implementation.
- Body612 used this composition on the real scene. status=measured/event reviewed;
  exact capture/measurement timestamp1792862460.4833736; measurement0.367s;
  whole call43.756s including review. Cap-depth sample returned table-like0.5mm
  height, not useful physical cap height. Body12mm remained hypothetical.
- Related new/regression tests91 passed; alignment suite13 passed. No promotion,
  physical grasp/transfer certification or ten-second success claimed.

Current image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792862459382742521.png
Measurement:
http://100.64.0.1:8090/analysis/labowner/measurement-head-1792862460483373568.png

Continue the physical task from current images and the now-identified pads.
Do not repeat separate capture→measure or capture→event calls. Use the new
observation composition, then the existing TopGrasp body flow for final approach
and closure/capture/event review. Opposing body contact and a real lift are still
unverified; arm-load rise alone does not establish either.
