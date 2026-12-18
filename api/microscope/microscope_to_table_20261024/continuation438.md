# Current continuation after table438 (2026-10-24)

The same large clear flask is still held by its pink cap; gripper ratio is 0.52.
No opening has been commanded since the verified stage release417/regrasp424.
Latest actual motion is table438; all its processes completed. No motion is
pending or running. Do not home, park, reset, or release a holding arm.

Latest images and state: `table438/move/views/report.json` and `snapshot.png`.
Arm feedback at end: flange [0.2642,0.0301,0.6653] m, q recorded in the report.
These numbers are evidence, never replay targets. Own lease is loaded by normal
hub identity APIs. Query current state and renew before a continuation.

The operator's earlier quote “乗ってる” referred to the microscope stage at
release417, not this new table placement. A new text question is pending asking
whether the flask currently rests on the table. Do not reuse that old quote as
support evidence for table438. The image cannot yet establish lower-face contact
independently; grasp has therefore been retained. No full 10-second cycle claimed.

Continuation since lift425:

- search_capture427 used existing search-first capture composition, 2.880 s.
- path429: 20 mm upward then 60 mm outward command, same object carried;
  motion8.506 s; whole adapter11.047 s; endpoint residual2.64 mm.
- table431_preview: distant table target could not preserve pointing; no motion.
- table432_preview: nearer target planned successfully.
- table433: measured table approach, grip retained, motion10.385 s, whole
  measurement/approach14.378 s; endpoint residual1.69 mm.
- contact434: signed-load stop after about83 mm descent; fresh RealSense showed
  body near rear edge/cable, not established table support. Event recorded.
- inward436: lifted60 mm and translated120 mm in robot negative x; images
  showed full body over the interior. Grip0.52; motion8.511 s, whole11.073 s.
- contact437: signed-load event after about35 mm despite image still showing
  body elevated; event is not support proof.
- table438: measured jaw/table height109.93 mm, requested60 mm hypothesis,
  public descent motion6.953 s, residual5.56 mm; retained grasp. Await actual
  support information before opening. Do not repeat the entire route.

Latency logs show one native stream per composed route. path429: trajectory
3.50 s, baseline1.08 s, final settling1.63 s, total call8.516 s. table433:
trajectory4.00 s, settling3.00 s, total10.394 s. Existing latency profiler wrote
`path429_latency.json` and `table433_latency.json`. This is per-route timing,
not grasp-to-release timing.

Reusable changes committed as509a5f6a. Root hub changes are preserved in
`move/cartesian_path/hub.patch`, applied in the running hub checkout.
Native executor cleanup/lease/contact behavior remains; only waypoint sampling
is added. Existing move_reviewed and table_approach import those public APIs and
snapshot_all. 33 robot-free tests passed. Successful actual loaded routes429/436
preceded promotion request20261024-labowner-60a495 (recorded, not automatically
adopted). Earlier search/release API request20261024-labowner-00a159 remains.

Many unrelated dirty/untracked files and deleted demos remain in the worktree;
do not stage them. Do not send Slack success messages for this unfinished task.
