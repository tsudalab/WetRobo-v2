# Current handoff, 2026-10-23 late-session speed attempt

Latest loaded run `resume45-loop` measured29.49399993deg and all3 images showed
bottle following. Then the cap slipped out while stationary: live aperture0.0014,
confirmed by snapshot1792767163215044568. The next call refused changed aperture
before release dispatch. **Do not resume this loop or count it as360degrees.**
The bottle is upright, locked cap, on the table. `resume46-retreat` opened and
withdrew40mm; `resume47-park` is the subsequent public parking receipt. Read that
receipt and fresh lease/state before any further motion; do not replay saved poses.
Final all3 snapshot1792767395152706181 confirms upright bottle and withdrawn
empty arm. Parking returned reached=false, residual0.0543rad; withdrawal is
verified, exact zero is not. Own lease released after the final image.

New composed API `grasp_turn_cycle.close_and_prepare_recovery` calls lower
TopGrasp/recover functions. Physical `resume32-combined` empty0.0014 -> reviewed
open0.9714/40mm retreat; `resume44-combined` nonempty0.6357 -> needs turn review.
Commit2dd30279d, promotion20261023-labowner-7376ff pending. Full rotation speedup
and stable-loop batch mode remain unproven. No automatic post-turn aperture
relaxation: this latest change was a real lost grasp, not harmless seating.

Observed fore/aft miss: fingers closed behind cap in resume32. Horizontal30mm
toward accepted side-camera direction in resume42 yielded a real but unstable
grasp. The bottle also shifted during open-finger approach/alignment; fixed tool
coordinates do not imply a fixed bottle. Cap/body following angle is not independently
measured from wrist angle.

Read runtime wrist notes **before** angle selection: positive response plateaus
near-0.94rad. Empty resume36 requested90deg/5s, stopped after35.514deg at
q6=-0.929999rad; torque rose0.11->2.89Nm as motion stalled, then native tracking
stop at0.3022rad. Negative resume37 goal-60 reached-59.601deg. Do not push through
the known positive plateau;30deg strokes from around-113deg were used in resume45.

Calibration side/head physical checks passed0.47/0.28deg; RS remains RGB-only.
Local empirical workflow resume38 collected four physical poses after correcting
move_capture to plan/execute through existing position_axis API when an axis is
explicit. Original legacy preflight refused driven-joint layout without moving.
Collection42.53s, but withheld image prediction error9.467px: map was rejected,
no image-goal probe and no transform edits. Do not treat it as calibrated success.

reviewed_vertical_move now permits bounded horizontal-only10--80mm translations
through the same downstream plan/motion guards; previously distance_m=0 was
rejected even with a30mm lateral vector. Twelve tests passed and resume42 exercised
the fix physically. Overall closure/recovery suite148passed1skipped before final
small changes; promotion reran47tests successfully.

## Earlier completed rotation (separate from current incomplete speed trial)

`continuous-loop13/report.json` is complete: **359.7580724275416deg loaded wrist**
for360deg target, residual0.24192757245839402deg, nine regrasps, ten strokes.
All3 image reviews confirmed body following; final `views-57-final/snapshot.png`
shows upright supported bottle, closed locked cap and empty raised fingers.
This is wrist accumulation with visual body following, not independent bottle-angle metrology.

Four aperture interruptions were preserved and credited only after actual review.
Cycle-pointing and supported-release recovery were also needed. No clean-replay
or endpoint-only qualification. Three-second trajectories; successful public calls
9.3–10.2seconds; complete development run2641seconds including repair/review.
Whole-task high speed remains unproven.

Loop/recovery APIs committed as0a1a3df3c; promotion20261023-labowner-afa3aa
requested after hardware success, pending person. Tests78passed1skipped.
Earlier top-grasp composition9e7a64761, promotion20261023-labowner-327958.
Both call lower APIs rather than copying their implementation.

Empty public park at `continuous-loop13-park/report.json` withdrew the arm;
image `after.png` confirms bottle untouched and gripper empty. Exact park target
was not reached: residual0.0546rad, q6 preserved by normal pointing profile.
Do not describe this as every joint at zero. Read current lease/state before next
motion; reacquisition follows the public protocol. No stored pose here is replay input.

The notes below are historical and superseded by the result above.

## Historical handoff after the three-stage API integration

New API and promotion: commit913abe2a3, request20261023-labowner-db688f.
Its measure_scene/plan_grasp callable dependencies are in the earlier
request20261023-labowner-117f94; promote that dependency as well.
Use move_and_plan_grasp for subsequent translation/move/remeasure sequences.

Bottle was delivered inward and released standing (release37, lift38).
No loaded cap rotation has occurred. Grasp47 closed empty (0.0014), despite
its optimistic image interpretation; never reuse it as contact evidence.
The current gripper remains open after align56. Grasp58 is only a fresh
current-pose review, measured downward error7.9516degrees, no closure.

Align55 and align56 both exercised the new imported three-stage API on hardware.
Align55:10.1772seconds overall; residual1.6mm, goal_reached=false retained.
Align56: actual displacement[-15.7,15.0,0.1]mm, residual3.0mm.
Inspect the complete original side/head/RealSense images before any closure.
Current files: grasp58/receipt.json and grasp58/views-1792691385069654787/.

Unresolved geometry: side cap depth and the actual cap disk's two-view ray
estimate cap52 differ about44mm. Accepted calibrations were not modified.
The head landmark for cap52 was the visible marked cap disk at raw142,325,
not the occluded neck. Body did not visibly shift during align55/56.
Later wrist occlusion prevents freshly confirming that head landmark.
Manual fingertip hypothesis361,523/285,641 failed the existing model-height
consistency check (41.8degree direction error,152.7mm width error); these pixel
identities/model-height assumptions are not valid evidence for another motion.
Do not silently turn those rejected values into calibration corrections.

The continuous-loop config is explicitly marked draft. Native workspace,
torque, tracking and lease guards remain enabled; site path_check=false is
the operator's policy. Read fresh state and lease before resuming; no pose
or target coordinates in this note are replay instructions.
