# Current-state recovery and event-before integration, 2026-10-25

The ten-second microscope transfer goal remains active and incomplete. This
continuation achieved no new transfer or qualified alignment. Earlier751–754
timings do not establish reliable repetition after755 missed grasp.

## Reused composition

Catalog searches for `mark_event` + `grasp_from_above` and grasp + vertical move
returned no additional entry. Existing `TopGrasp.act_and_continue(event_before=...)`
and CLI `--event-before` were reused, not reimplemented. The current focused
offline suite (`test_grasp_search_continue.py`) passes17 tests.

Real executions767 and769 recorded an event, captured/reviewed the current arm
through the existing grasp API, and returned one durable sequence with every
stage verdict, measurement and image link. Neither result certifies a grasp.
The769 receipt is:
`body769_displacement_review/grasp-search-1792934886553530365.json`.
Its stages returned `mark_event: recorded`, `grasp: needs_body_face_review`.
The earlier761 sequence retained its event and capture despite a later763
argument error. No event was separately replayed through MCP.

## Observations and failures

-757 refreshed the raised open hand and independently supported stage flask.
 Head/side physical calibration checks passed; refused RealSense remained RGB
 evidence only. No transform was modified.
-758 measured body/pad translation used explicit height hypotheses. Endpoint
 residual10.57mm;759 closed on nothing and auto-reopened without payload travel.
-76020mm seating retained q6=-0.94407rad but q4 changed -0.26557→0.36823rad.
 Actual hand orientation changed. Fixed q6 plus fixed tool axis is not full
 orientation preservation; do not treat it as preserving face alignment.
-762 empty80mm upward retreat completed.763 captured only: tolerance90 was an
 invalid existing argument; no correction dispatched.764 negative-roll search
 selected zero within its measured runtime command range(-65.91deg available).
-765 jaw-preserving pointing partly executed, then its runner exited143.
 Native segment1792934377.367 completed;1792934383.609 ends at holding. The
 final composition receipt was missing.767 recorded that uncertainty and
 reviewed current state without replaying the old command. Long interactive
 command lifetime near300seconds is a timeout hypothesis, not proven cause.
-767 clearer distal pad endpoints superseded earlier interior-surface landmarks.
 Alignment remained unconfirmed.768 replanned from current feedback using the
 existing pointing adapter. Native endpoint residual10.01mm, axis error1.3deg;
 API returned reached=false. Postimages show the microscope shifted/rotated
 relative to bench background in head, side and RealSense. Swept-arm contact is
 suspected; the contacting link is unknown. The flask remained on the stage.
 **Old fixture positions and pre768 target pixels are invalid.**769 recorded a
 collision event and new current images through the combined API.
-770 failed before motion because the Python waypoint API expects arrays, not
 a filename.771 passed the measured-direction retreat array directly, moving
 backward80mm along the current achieved tool axis while preserving full
 rotation. It completed in10.1398seconds including captures; this was empty
 recovery, not a timed transfer. Fresh all-camera images show the empty hand
 clear and flask independently supported on the displaced stage.
-772 observed that clear pose. Matching distal points on both fingers could not
 be reliably distinguished in the selected head detail. The reviewer sent
 SIGINT only to the waiting Python process before any correction dispatch.
 `body772_clear_face/review_observation.json` records this without manufacturing
 a successful face review. No pending correction or continuation remains.

## Current state and next work

Latest physical action771: open aperture0.97, q approximately
[-1.13686,1.91349,-1.57809,1.43895,1.10003,-0.99604], flange
[0.2523,-0.1381,1.1387]m. These are historical measured evidence, never replay
targets. Re-read state and images before continuing. The object is supported on
the **displaced** microscope. All this continuation's runners have ended.

Final verified image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792935060348870617.png

Establish reliable corresponding fingertip landmarks and body-face geometry at
the clear pose. Do not repeat the large pointing sweep beside the microscope or
reuse an old fixture pose. After a satisfactory alignment, retain full measured
orientation in the approach/transfer and independently review opposing contact.

The uncommitted `open_remaining_fraction` extension in move_reviewed and its
offline tests remain physically unqualified:759 missed before the release call,
so no fractional release actually ran. The earlier135-test run passed; this is
not promotion evidence. No new promotion was requested in this continuation.
