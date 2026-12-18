# Imported grasp, contact and release compositions: 2026-10-25

The goal is repeated microscope-to-table and table-to-microscope legs within
10 seconds each. Two consecutive round trips751–754 met this timing, but755
missed its regrasp, so reliable continued repetition remains incomplete.
Timings below include the
existing transfer API's fresh pre-capture, current measurement, public grip,
public Cartesian path, release and post-capture unless stated otherwise.
Manual image review and point selection between calls are outside these times.
No unattended repeated-cycle or cross-bench certification is claimed.

## Reuse and implementation

Extended the existing `TopGrasp` class, not a new motion controller.
`seek_support` imports `contact/contact_seek/run.py::main(argv)`;
`release_support` captures current views, binds an actual reviewer interpretation,
and imports `microscope/microscope_stack/release_reviewed_support.py::main(argv)`.
These lower CLIs now return their existing report and remain directly callable.
Their native classifications, measured numbers and image links are retained.
Neither load alone nor opening alone certifies independent support.

The previously implemented `--event-before EVENT_JSON` calls the existing
`move_reviewed._event_api` / `hub.clips.request` before the selected grasp action.
Trial748 used it on747's actual contact, followed by `refresh-transfer` without
replaying the physical dispatch. Its sequence receipt is
`body747_timed_down/grasp-search-1792932366018813372.json`.
The event stage returned `recorded`; the grasp stage preserved the historical
`contact` verdict and added separate current stationary images. Subsequent
reviewed recovery was handed off through the same continuation entry.

Search audit: find_api searched the mark_event/grasp pair and contact-search
composition; no extra indexed composition was returned. Existing TopGrasp,
the native event adapter, contact_seek and reviewed support release supplied
the needed lower operations. Support-release discovery also identified the
pending visual-contact-release implementation; it was reused, not copied.

Validation: 107 arm-free tests passed across all grasp-from-above scripts plus
contact capture and supported release tests. Tests cover import order, one
dispatch, saved failure outcomes, real-frame review binding, event-write
uncertainty, and stage receipt/image retention. No new motion limits were added.

## Physical findings

-725 compared stationary closed/open actual images. The long black rear bar
  previously selected as a fingertip was static hardware. Actual moving pads
  were identified by their image difference. See `body725_finger_comparison/`.
-727/728 corrected the actual pad midpoint relative to the body and seated it.
 729 closed to56.3mm and lifted the same flask47.7mm; all views showed attachment.
-731's full-orientation path stalled at q6 approximately-0.927rad with5.57Nm.
  Current axis-only public paths retained measured q6 and succeeded. This
  deliberately set aside full-orientation preservation, not public guards.
-732's old table pixel had become occupied by the arm. Re-selecting visible bare
  wood corrected the support-plane interpretation; no calibration was changed.
-735 public contact search measured52.30mm descent and returned
  `load_event_unclassified`.736 separately reviewed fresh object/fixture images,
  then opened through the existing release adapter. Actual post-open images
  showed independent stage support. This is real qualification of these imported
  support operations, not a timed whole transfer.
-740 and742 closed on nothing. The existing composition reopened and recorded
  missed_grasp without sending a payload path.741 depth-only correction did not
  solve the error.742's enlarged original head pixels showed the body beyond
  the moving-pad gap.743 lifted clear, translated the measured relative gap to
  the body, and lowered, retaining approximate orientation.744 then grasped
  the body at30.1mm and transferred it successfully.
-747's extra repeat stopped at joint2 torque-4.423Nm after six streamed targets,
  with tracking lag reaching0.623rad. It retained the object at aperture0.3986
  and skipped opening. No external collision source was established.748's
  fresh stationary images showed the flask still attached above the stage.
  Acceleration on the0.5s commanded route is a hypothesis.749 remeasured the
  current held state and completed a new1.2s route to independent table support;
  this recovery omitted regrasp and is not a qualifying whole timed leg.

## Whole-call measurements and image evidence

| Trial | Leg | Seconds | Actual result |
|---|---|---:|---|
|737|down|10.298758|Released onto table; over10s|
|738|up|10.044837|Released onto stage; over10s|
|739|down|9.520853|Released onto table|
|740|up|4.402699|Empty grasp; reopened; no payload path|
|742|up|4.309481|Empty grasp; reopened; no payload path|
|744|up|9.820290|Released onto stage, actual images reviewed|
|745|down|9.651187|Released onto table, actual images reviewed|
|746|up|9.570865|Released onto stage, actual images reviewed|
|747|down|7.247250|Native contact; did not finish or release|
|750|up|9.844154|Released onto stage; trajectory1s, close observation0.6s|
|751|down|9.963334|Released onto table; same1s trajectory|
|752|up|9.737802|Released onto stage; trajectory0.9s|
|753|down|9.696484|Released onto table; trajectory0.9s|
|754|up|9.669382|Released onto stage; trajectory0.9s|
|755|down|3.936419|Empty grasp; automatically reopened and recorded; no path|

The outer `act_and_continue` grasp-stage timers, including its receipt handling,
were9.989938/9.750934s for751/752 and9.709547/9.695720s for753/754.
Do not count only the native trajectory or round a value over10s down to10.
755's original images show release/closure displacement leaving the body outside
the next closing gap. The current axis-only route preserves q6 but does not keep
the complete finger/body orientation invariant across repeated paths. Reducing
release opening to a measured body-relative clearance is a next trial hypothesis,
not an implemented or validated improvement. Similarly, moving to a different
reviewed axial angle to leave wrist travel for full-orientation carrying is only
a hypothesis; no new roll was commanded here.

756 withdrew the verified empty/open hand80mm with the existing current-state
path API. Fresh stationary head/side/RealSense images show the whole flask still
on the microscope stage, visibly separated from the fingers. Final independent
support is established; repeated ten-second automation is not. Snapshot:
`snapshot-1792933118015069578.png`. Both CLI processes completed normally;
no pending continuation or motion remains. Arm remains at this measured empty
hover on labowner's own lease for continuation of the active goal.

Receipts: `bodyNNN_timed_up/transfer/report.json` or
`bodyNNN_timed_down/transfer/report.json`. Each links original images and its
combined sheet. Examples on the analysis page:

-744: `snapshot-1792932169389089261.png`
-745: `snapshot-1792932222778207625.png`
-746: `snapshot-1792932267058582561.png`
-748 stationary refresh: `snapshot-1792932366028674285.png`
-749 recovery: `snapshot-1792932459528472782.png`
-751: `snapshot-1792932615653390870.png`
-752: `snapshot-1792932673677149898.png`
-753: `snapshot-1792932717067981844.png`
-754: `snapshot-1792932791306453299.png`
-755 empty-grasp recovery: `snapshot-1792932837213328074.png`

Current-run point files and height/clearance hypotheses are inputs, never API
defaults. Head/side registration passed fresh independent checks; RealSense was
used for RGB review only because its registration remains refused. This success
depends on the current small flask fitting the stock jaws, accepted camera
registration, visible support, and manually reviewed actual pad/body geometry.
