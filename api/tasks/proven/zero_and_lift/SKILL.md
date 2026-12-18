# zero_and_lift

Return to the zero pose, raise the gripper 50 mm, hold, and come back.

## Before you start

- Take a lease on the arm (`acquire_arm`) — it will not move without one.
- Return to the zero pose first: `Arm("arm1").go_zero()`.
- Use displacement commands in metres. Do not set joint angles or gains.

## How to do it

1. 
2. 
3. 

## What it looked like when it worked

- end-effector rose 49.0–131.7 mm
- returned within 1.8 mm of where it started
- certified from 3 clean replay(s) on this bench

## Fast start in a new place

The shortest path from a fresh start somewhere else to the task done: ordered
steps, what to measure or check at each, and how long each took.

1. 
2. 
3. 

## What depends on this bench

Anything this relies on that another lab or another day may not have: camera
positions, a fixed tray, lighting, this arm's reach, an object that never moved.

- 

## What to re-measure when the setup changes

What the next person should measure or re-detect before running this anywhere
else — and how. Positions come from perception at run time, never from here.

- 

_Certified on one bench so far: that shows it reproduces there, not that it transfers._

## What goes wrong

- 

_First made to work by rin. Edit this before submitting: the numbers come from the hub, the judgement has to come from you._
