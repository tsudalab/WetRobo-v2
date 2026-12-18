# Green reset3: microtube reset with rim-snag recovery

Run on 2026-12-11, arm3 only. **No final upright placement was verified.** The initial near-rim grasp, lift and
in-hand righting worked, but two insertion releases missed the green rack.
Later imagery revealed a tube retained by its rim or hinge despite a
near-zero aperture reading. The snag_recovery sequence righted that tube,
remeasured its actual tip, lowered it into the rack and released it. It
appeared upright but toppled during parking; cable contact is suspected,
not proven. A later body regrasp did not produce a usable upright attachment.
The return release left the tube standing inverted, cap-down. A final side
approach stopped on contact and displaced it. See final_record.json for the final state.

## Reusable entry

`python run.py --config CURRENT.json --phase PHASE --output NEW_DIRECTORY`

This imports the existing green_reset2 composition, which calls the current
hub right_capped_tube, rack-holes and tip-in-cameras APIs. Use
reviewed_phase.js with review_detail.js to pair actions with fresh published
snapshots. The additional predict_held phase displays a rigid-attachment
hypothesis from measured poses; it does not measure the current tube.
inspect_fallen.js composes public look and report_fallen; inspect_point.js
composes look and point_by_eye. Both return the lower tools' evidence.

## What worked and what failed

- Accepted front/side arm3 calibration checks passed; no calibration started.
- rack-holes measured a 5 by 16 grid at 12.8–12.9 mm pitch,
  deck height 27.9 mm, with fit RMS 0.63–0.73 mm.
- Initial rack-top tube grasp stopped at 8.5 mm. Recovery1 held at
  9.7 mm; recovery2 at 8.4 mm. Lifts retained the tube.
- Recovery1 righting gave a visible bottom-down tube, approximately
  33.5 mm between selected rim and tip. The rigid attachment assumption
  was not valid for every later posture.
- First placement used wrongly identified landmarks on the wrist-camera
  assembly. A small triangulation ray gap did not establish identity.
- Second attempt remeasured the actual tube but a low carry contacted and
  displaced the rack. grid02 refreshed its pose. The final descents were
  short; opening at the presumed hole left the tube on the table.
- Subsequent opposite-roll regrasp attempts read 0–0.8 mm aperture.
  Requested final motions often stopped 8–27 mm short. Intentional tabletop
  pressing did not resolve every short motion or failed grasp.
- Direct manual paired correspondence gave rim ray gap 0.7 mm and
  fingertip gap 0.5 mm in recovery5/paired01. Even the resulting correction
  was initially judged unsuccessful, but the tube was later seen retained
  by its rim or hinge. The local model also selected unrelated objects
  (one rim attempt gave 167.8 mm ray gap); inspect its images.
- The black hanging wrist-camera assembly is not a finger. Distinguish it
  from the actual long gripper fingers in both fixed views.
- After parking, a close-up showed a retained tube despite the 0.2 mm
  aperture reading. Fresh paired endpoint measurements in snag_recovery
  had 0–2.1 mm ray gaps. Righting from this attachment left the camera
  beside the fingers and the tube hanging below them.
- snag_recovery/held03 measured the actual tip with 0.1 mm ray gap and
  rim with 0.8 mm gap. place_from_tip targeted a tip 8 mm below the deck;
  native motion ended 15.1 mm short, but the image showed insertion.
  Opening to 0.22 (measured 14.9 mm) and lifting 80 mm left the tube
  apparently standing. During park02 it toppled. No destination hole is
  certified by this transient state.
- rack_retry regrasped the tube at 8.9 mm and lifted it 140 mm. The tube
  settled lengthwise within the fingers. Aperture changes to 11.2,12.5,
  and13.5 mm and wrist rolls did not create a bottom-down attachment.
- The public measured90-degree roll achieved89.612 degrees but returned
  final_jaw_position_residual (2.43 mm). A continuous45-degree roll
  achieved44.929 degrees, reached=true,12.07 s total, without failed
  criteria. These are wrist results, not tube righting.
- Returning with the earlier measured grasp rotation retained the tube;
  opening to27.4 mm released it onto the rack. A requested180 mm empty
  retreat was IK-unreachable after release; a100 mm retreat executed.
- Final unobstructed imagery showed that return release left the tube
  inverted, with its pointed bottom up. A measured side approach toward
  the lower rim was attempted. The camera mount was below the hand;
  joint5 load rose2.27 Nm, the native guard stopped and backed off0.053 rad.
  No grasp was made. A100 mm empty retreat executed; the inverted tube
  was no longer at its previous rack position. Do not count this as success.

## Evidence and bench dependence

tube1 contains the first failed release; recovery1 contains the recovered
grasp and second failed insertion. recovery2–recovery5 contain later
attempts. snag_recovery contains the later retained-tube recovery and
supported release. Every phase has current-state/native receipts and image review
was published at the bench analysis page. final_record.json retains final
image paths and the outcome.

One rack-top tube was dropped onto the table immediately in front/right of
the green rack and then recovered; the rack shifted toward the yellow
rack and rotated during an earlier low carry. The tube was subsequently
returned inverted to the rack and displaced again by the final side approach.
No destination row/column is claimed.
Other arms were not leased, moved or stopped. No Slack publication.

## Fast start in a new place

This is a visually supervised recovery, not a clean replay-certified
procedure. Reuse the green_reset2 workflow with fresh source/rack measurements.
Review actual rim, tip, fingers and wrist camera separately; validate
independent standing after release. Do not reuse these pixels, poses or
height hypotheses. A near-zero jaw width does not establish an empty hand:
look beyond the fingertips for a rim or hinge snag before declaring it empty.
