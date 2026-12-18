# find_and_prepare_supported_grasp

**Status: in_use**

Entry cap/cap_rotation/find_and_prepare_grasp.py::advance: native hub find_object -> actual mask review -> existing empty reset and checked reference reach, one result and durable resume.

## Setup

Runtime session config holds arm/camera/self_labels; current all-camera capture and exact mask-review generation; normal own lease and native guarded movement. Optional reviewed reference vertical offset is a hypothesis, max80mm.

## Measured results

71 related tests passed. next5b detector+reset -59.518deg/79.988s + reference19.767s. next6 reset -46.610deg/63.708s + offset approach34.621s; actual opposing pads reviewed, no separate seating descent. Methods package grasp/composed_grasp_cycle; promotions0e0aca,c3cf27.

## Verdict

Used on successive physical trials. Mask identity remains actual image judgment; next grasp receives output snapshot directly. Unknown dispatch cannot replay. No universal timing or full task completion claim.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/composed_grasp_cycle`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 2 in `api/cap/reviewed_grasp_supported_turn_cycle/code/`.
