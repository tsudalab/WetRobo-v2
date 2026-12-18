# Integrated grip, movement and capture, 2026-10-25

Reuse: extended `TopGrasp.transfer_reviewed` -> `reviewed_vertical_move` ->
`move_path_and_capture`, importing public `Arm.grip` and `Arm.move_path`.
`TopGrasp.refresh_transfer` imports `capture_for_reviewed_move` for read-only
refresh after interrupted lighting. Search for the existing composition returned
no additional hit; no new motion or camera implementation was copied.

## Evidence and timing

- 703/704: folded lower grip/path/open composition moved the same small flask
  table to microscope stage and back. Final images showed the body on each
  support and open fingers. Complete lower calls9.178/8.821s, grip through final
  capture8.568/8.149s, upper calls10.464/11.622s. These supervised legs exclude
  preceding image interpretation; they are not ten-second autonomous cycles.
- 705: first new TopGrasp transfer entry missed, closed aperture0.0057, travelled
  empty. This is a failed transfer, irrespective of its duration.
- 708: public empty-close verdict triggered reopening to measured initial
  aperture and current capture in the same call, with no payload move. Lower
  call2.285s, upper3.656s. This physically exercised recovery, not successful grasp.
- 710: side-derived insertion correction finished but post image was dark.
  Public light request restored illumination. `refresh-transfer` subsequently
  captured current state without any arm/gripper command. Its result retains
  the historical motion and separate `current_observation` with image links.
  Lit images showed flask displacement on the table and fingers off centre;
  suspected contact was labelled with mark_event, not declared from load alone.
- 711/712: TopGrasp preview and continuation imported the same lower path API;
  current head-selected points generated an approximately83mm horizontal
  correction with50mm upward clearance. Fresh images showed projected body/gap
  overlap. The edge depth selection was unreliable: one fingertip sample was
  5.6mm below the measured tabletop, despite the side image showing it above.
- 713: close returned `closed on nothing`, aperture0.0043. Same API reopened
  and recaptured; no lift occurred. Head overlap was not pad-depth evidence.
- 714/715: one TopGrasp continuation performed downward approach then reviewed
  close/lift attempt. Requested descent45mm, measured vertical change about38mm;
  native position residual7.673mm, rotation residual2.952 degrees, no contact
  fault. 715 again closed on nothing (0.0171), reopened, did not lift; body
  shifted slightly on the table. Upper call2.911s is recovery time, not transfer.

Body15mm above table was always a labelled hypothesis, not a measured dimension.
Do not repeat these pixels, poses, or deltas. Preserve sufficient face alignment;
remeasure the actual body and distinguish solid pad surfaces from background
depth at their image edges. Projected gap overlap did not establish insertion.

Latest actual state: flask on table, gripper open, no running continuation. Last
images: `body715_grasp_lift/transfer/move/move/views/report.json`, published at
http://100.64.0.1:8090/analysis/labowner/snapshot-1792876119701916468.png

120 arm-free tests passed across grasp handoff, native path/grip/capture,
vertical move and event composition. No successful grasp-transfer through the
new entry has been demonstrated; do not promote it as such. The ten-second
cycle goal remains unfinished. No motion bounds or new numerical grip gates
were added; recovery uses the existing public empty-close verdict.
