# Held-flask control stop, 2026-10-24

The complete microscope/table transfers remain unverified in both directions,
and neither direction has achieved10seconds. The retained larger clear flask
has not been independently supported or released. Do not reset/home/park/open,
replay an interrupted move, or retry native startup faults automatically.

Current authoritative post-stop state (`lift303/move/report.json`):

- EE [0.3930,0.0307,1.1488] m; q
  [-0.65731,2.17683,-2.65913,0.66138,1.30036,-1.81326] rad.
- Gripper0.5243, same retained flask in current head and side images.
- `Start-pose guard failed after gain ramp`; started1792810198.349307,
  hold completed1792810238.0030797 (39.654 seconds).
- Stopped after partial50mm vertical lift; measured flange rise is approximately
  35.6mm along runtime gravity. This is not measured object travel or support.

Native log `/home/user/src/google/wetrobo-hub/state/motion/arm1-1792810232.033`
records gain-ramp displacement [0,0,0,0.0006283,-0.0194952,0.0554316] rad against
0.005 rad permitted startup displacement. The following internal attempt
`arm1-1792810235.762` records [0,0,0,0.0021991,-0.0179420,0.0306828] rad and the
same native stop. No torque limit, gain or start-pose threshold was altered.
`hub.motion.Arm._stream` currently classifies strings containing `Start-pose
guard` as transient; this includes the after-gain-ramp fault. That existing
internal retry can accumulate physical startup movement. Root cause of the
loaded startup motion is unresolved; it is not safe to treat it as harmless
baseline noise or waive the guard. No further movement was issued after lift303.

Earlier progress this turn:

- center288/290: no movement. First fit failed position criteria; second had
  1.132mm jaw error but5.799degree sampled body tilt against5degrees.
- center291: oblique lift/centering physically moved, but endpoint error8.43mm
  and axis4.3degrees;49.037seconds from native dispatch to hold. Actual body
  orientation changed more than the rigid prediction. Exact-frame hull was
  remeasured and did not establish support.
- upright295: partial lift/pointing, native segment-size refusal; fresh images
  showed retained flask. New image-line body direction was44.229degrees from up.
- Ordinary pointing about the current body-to-gravity rotation axis changes
  little because that axis nearly coincides with mounted tool z. Axial roll is
  the relevant public capability; a new compositional adapter records current
  body/hull measurements and delegates to existing public angular APIs.
- roll299/300: no rotation; full-object support-height sweep below10mm criterion.
- lift301: no motion; body-preserving fit failed. lift303 attempted upward
  clearance acquisition through the existing public fixed-axis adapter, then
  hit the startup guard described above.

The operator removed the Cartesian workspace box during this turn; hub source
and registry state reflect that update. It was not changed by this agent. The
earlier workspace-bound blocker was resolved and is distinct from this new
startup-control stop. This is the first goal turn with this new blocker, not
completion and not a three-turn blocked audit.

The integrated `fit_capture_hull --find-api-query ...` path was used in current287
and current297; directive100 acknowledged. No duplicate discovery composition
was made. The new payload-roll adapter has128 passing combined robot-free tests,
but no successful physical loaded rotation. No promotion requested.
