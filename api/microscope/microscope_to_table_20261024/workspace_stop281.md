# Workspace stop after partial centering — 2026-10-24

## Update: public recovery succeeded

The operator installed `Arm.back_inside()` after the investigation below.
`recover_payload.py --workspace` now delegates to that public API, with the
existing fresh-image, unchanged-pose and retained-grip checks. On 2026-10-24,
`recovery285/report.json` records workspace excess [0,0,2.3] mm becoming
[0,0,0] mm. Measured EE after recovery is [0.3828,0.0327,1.0985] m, 3.5 mm below
the robot-z upper boundary. Aperture remained 0.5243 and fresh head/side images
show the whole flask still retained. This resolves the workspace recovery
blocker. No zero/home, release, raw joint goal or guard modification was used.

[Recovery images](http://100.64.0.1:8090/analysis/labowner/snapshot-1792808840891809679.png)

The goal tool currently reports the original ten-second transfer goal paused;
recovery and API validation do not establish placement or complete that goal.
Search/capture/hull trial `search_hull286` is read-only and records the new held
state. Do not replay the old interrupted move or use its outlines as current.
The unavailable-recovery discussion below is historical and superseded.

## Original stop evidence

The ten-second complete microscope/table transfers remain unverified. The current
whole clear flask is retained by its cap at aperture 0.5243. No support or release
has been verified. Do not reset, home, park, release the grip, or replay center281.

`center281/composition.json` is the public combined API receipt. Its first stage
executed partially, then stopped with `Joint FK target outside workspace`.
The native workspace guard remained active. The earlier nominal audit passed
(241 samples), but that prediction did not cover the actual feedback path.
Measured post-stop EE was [0.3954, 0.0155, 1.1043] m, 2.3 mm above the registered
robot-z maximum of 1.102 m. This is robot z, not gravity-up. Measured joints were
[-0.56102, 1.90754, -2.01383, 0.45204, 0.82427, -2.01528] rad, only evidence, never
new targets. Live status confirmed stopped, no drift, own labowner lease, roughly
2.08 Nm minimum torque headroom. No retry was dispatched.

`combined282/composition.json` accepted the public combined receipt directly and
refreshed the actual current state. Its hull used those exact saved camera frames.
Current whole-volume boundary margins remain negative (-39.418/-33.381 mm), and
lowest envelope gaps are 24.335/7.472 mm for the two stage-height alternatives.
Neither outer footprint nor a load event alone would establish stable support.

[Actual held state](http://100.64.0.1:8090/analysis/labowner/snapshot-1792804500583313474.png)

Recovery investigation: `find_api`, connected tools, and hub.motion.Arm expose
`recover_joint_bounds`, which only changes joints outside their angular limits.
It does not recover a Cartesian workspace excess. Ordinary `move_to` ultimately
uses the native executor's normal workspace guard; this start already violates
that guard. The lower kit executor has an explicit monotonic-workspace recovery
mode, but no public Cartesian adapter exposes it. It was not invoked via raw
joint targets. No bounds, gains, guard, camera calibration, or robot protocol
were changed. Safe continuation needs an operator recovery under the lab's
procedure or an authorized public Cartesian recovery facility. This is the
first goal turn with this concrete blocker; the goal is not complete or marked
blocked.

API work: commits 0770f452b and b733f9697 add measured centering and the imported
fit/refresh → exact-frame hull → centering composition, with actual outline
review callback/resume and 112 robot-free tests. The actual refresh/hull path
worked; the physical combined move did not. No new promotion was requested.
