---
name: top-down-reach
description: Where on its table an arm can come down on something from straight above - the ring around its base in which fingertips at a given height are reachable - as numbers, as an answer for one point, and drawn on the cameras' pictures for placing racks and tubes. Model only; nothing moves.
---

# top-down-reach — can this arm come down on that from above?

A Piper pointing its gripper straight down keeps its wrist 14 cm above the fingertips, and its wrist bends
only 69 degrees. So the higher the thing stands, the narrower the ring around the arm's base in which the
fingertips reach it from above. With the stock gripper, straight down:

| fingertips above the table | reachable between (from the base axis) |
|---|---|
| 0 cm (the table) | 6 - 48 cm |
| 6 cm | 7 - 42 cm |
| 9 cm | 12 - 37 cm |
| 10 cm (the cap of a 50 mL tube, gripped 2 cm deep) | 14 - 35 cm |
| 11 cm | 17 - 32 cm |
| 12 cm | 22 - 28 cm |
| 13 cm and higher | nowhere |

On 2026-12-05 both tables' cap-opening attempts failed with the tube standing outside this ring (on the
right table 15-20 cm outside arm1's), after an hour each of approaches that could not have worked. Ask
first.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/move/top-down-reach")
import top_down_reach as reach
reach.where("arm1", grip_point_m)        # robot frame, where the fingertips should be:
                                         #   inside, radius_m, r_min_m, r_max_m, move ("15 cm nearer the arm's base, at least"),
                                         #   smallest_lean_that_reaches_deg
reach.ring("arm1", 0.10)                 # the ring for fingertips 10 cm above the table
reach.draw("arm1", ["head", "phone5"], 0.10, "NEW_DIR")   # the ring drawn on the pictures (green), base axis magenta
reach.hold_point("arm3", cap_top_m, holder="arm4")        # out of reach: lift_m (out of the rack), held_cap_top_m,
                                         #   turner_grip_point_m (turner's frame), holder_frame (the same points in the
                                         #   holder's frame, through a camera calibrated for both; None if there is none)
```

From a shell: `python3 top_down_reach.py hold --turner arm3 --holder arm4 --cap-top X Y Z`,
`python3 top_down_reach.py ring --arm arm1 --tip-height-mm 100`,
`... draw --arm arm1 --camera head --camera phone5 --tip-height-mm 100 --output NEW_DIR`.

- `where` answers for both arms of a table in a second: choose the turner by it (the arm that comes down on
  the cap), and let the other hold from the side, where the reach is wider.
- Outside the ring, the holding arm takes the tube out of its rack: it grips the body from the side above
  the rack, lifts it straight up until the bottom clears the rack, carries it into the turner's ring and
  holds it upright, low, while the turner grips the cap from straight above (operator, 2026-12-05:
  "届かない時は普通に、支える腕がチューブをラックから抜くのが常識"). `hold_point` says how far to lift and
  where to hold it; afterwards it goes back into its hole the same way. A person moving the rack is not
  the default.
- `lean_deg` leans the gripper outward. 10 degrees widens the ring to 11-48 cm at 10 cm height, 20 degrees
  reaches 20 cm high. Lean for picking up and pushing; a cap turned by a leaning wrist is turned about the
  wrong axis.
- An answer of "outside" refuses nothing. It is the planner's own answer, known beforehand.

## Where the numbers come from

`reach_table.json`: `hub.pointing.solve_position_axis` (the gripper within 2 degrees of the wanted direction
and 1.5 mm of the point) asked along one radius for every centimetre of height (0-22 cm) and six leans
(0-30 degrees), from two starting poses; 138 rows, about half an hour of computing, done once per arm
geometry by `build(arm)`. Firstbench's four Pipers share one geometry (same finger length in their profiles,
same first five joint ranges), so `build` for another arm only records its base axis. The ring is the
table's `r_min`-`r_max` at that height, taken around the joint-1 axis and cut by joint 1's range; between
tabulated heights the narrower neighbour's. Heights are above the profile's table (`frame.table_up_m`,
default 0.3895 m along the arm's vertical); `contact/touch-height` found arm1's table 5 mm higher than that
at one spot.

Hardly checked against the arm: these are plans, not moves. One thing the first moves showed (arm1,
2026-12-05): the table is made from the home pose's side, and the planner answers from where the arm
stands. From a pose low over the table, 3 cm inside the ring's outer edge (36 cm out, 8 cm up), its nearest
answer ran joint 5 to its limit and missed by 1.5 degrees, though from home the same point is reached. Near
the outer edge come down from above (from home), and go back up through home. A different gripper (other `tool.jaw_tip_link6_m`) or changed joint
ranges make a new geometry: run `build`.
