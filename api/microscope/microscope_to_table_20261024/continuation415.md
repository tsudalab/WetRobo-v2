# Held flask, microscope approach through contact415

2026-10-24. The active task remains repeated microscope removal/replacement in
at most ten seconds per direction. No completed qualifying cycle is claimed.

The existing fitted move/capture composition now forwards a desired object
direction to the existing level_destination optimizer. review_body_vertical
exposes its existing direction-plane measurement as an importable function;
an optional second measured direction gives a face-normal hypothesis. The
reuse audit in its docstring distinguishes capture, 2D alignment, depth surface
fitting, empty-tool adjustment and camera registration. No calibration changed.

61 robot-free tests passed across test_fit_move_capture, test_level_destination,
test_paired_transfer and test_review_body_vertical. These verify numerical
geometry and API handoffs, not physical support or attachment rigidity.

Actual trials retained the cap grip at ratio 0.5257:

- lift397: requested 60 mm rise; native call 6.011 s, composition 14.218 s,
  flange residual 5.29 mm. Image showed the flask lifted clear of the stage edge.
- carry401: requested 60 mm inward plus 20 mm sideways; composition 33.643 s,
  native call 25.301 s in four segments, flange residual 2.29 mm.
- tilt409: body-axis hypothesis changed from 51.09 to 69.27 degrees from up;
  requested 90 degrees was not achieved. Native call 80.619 s in eleven
  segments, composition 89.201 s, residual 10.33 mm and axis error 5.7 degrees.
- tilt413: further direction adjustment plus requested 40 mm descent;
  composition 28.073 s, native residual 1.12 mm and tool-axis error 0.7 degrees.
  Visual near-level appearance is not a measured broad-face support claim.
- approach414: requested 50 mm sideways, 40 mm inward and 40 mm down;
  composition 23.443 s, residual 3.22 mm. Body projected over stage interior.
- contact415: public contact descent stopped after 21.356 mm and 0.295 mm
  lateral travel. Detector classified load_event_unclassified, joint 3 signed
  load increase 0.503 Nm. Post-hold load relaxed and pose changed 1.81 mrad.
  Neither this load nor the modeled table height establishes stage support.

Latest reviewed images: snapshot-1792835847478793349 under
/home/user/src/google/wetrobo-hub/state/analysis/labowner/.
Head shows the body over the black stage; side shows its underside close to
the stage top. Transparent contact remains ambiguous. A factual operator
question about actual support is pending; no opening or further descent was
commanded. The archived failed_broad_face release criterion was inspected and
has not been reused. Current arm is holding the flask; do not home or park it.

Timing logs show repeated baseline, gain bring-up and settling per native
segment. Merely reducing requested trajectory duration does not establish a
ten-second complete transfer. No public controller was modified or bypassed.
