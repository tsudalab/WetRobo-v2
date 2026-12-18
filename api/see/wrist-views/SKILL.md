---
name: wrist-views
description: Draw into an arm's wrist-camera picture the line its pads close on, the two fingertips for the present opening and a 10 mm scale at the pads' depth, so a thing can be judged as between the pads or not.
---

# wrist-views — the closing line and a scale in a wrist picture

A wrist picture looks along the fingers and has no depth (`api/see/WRIST_VIEWS.md`): on 2026-12-07 a cap that
looked between the fingers met a close of 0.0 mm. What can be drawn truly is where the two fingertips are for the
gripper's present opening, the line between them, and how long 10 mm is at that depth. A thing is between the pads
only if it lies on that line between the two marks *and* looks as large as its size says on the ticks: larger means
nearer than the pads, smaller farther.

`snapshot_all` (hub/multiview.py) draws this on every wrist view it returns, through this unit.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/see/wrist-views")     # or your workspace's see/wrist-views
import wristview                                                 # `from hub import wristview` is this same module
wristview.draw("picture.jpg", "module3", "arm1")    # draws into the file; None without a calibration or an opening
cal = wristview.calibration("module3")               # the fit, measured with the fingers themselves
m = wristview.marks(cal, wristview.jaw_width_mm("arm1"))   # fingertips (fractions of the upright picture), ten_mm
```

The calibration is per wrist camera: `python3 admin/site/calibrate_wrist_view.py <arm> --write` (about two minutes,
the gripper opened in steps at the working pose; look at its `check.jpg`) writes
`site/registry/calibration/wrist/<camera>.json`. All four wrist cameras have one (module = arm3, module2 = arm4,
module3 = arm1, module4 = arm2).

## What is known

- Sideways the line is true; it says nothing certain about depth. Before closing, find the thing between the pads in
  a view across the fingers too (the other hand's wrist camera or a fixed camera).
- Used by see/wrist-centre (the pads' middle and pixels per mm) and cap/grip-cap-from-above (`wrist_picture`).
- This was hub/wristview.py from 2026-12-07 to 2026-12-11; it became a unit because it is a way of seeing that a
  better drawing may replace (docs/OPERATIONS.md, "What goes in hub/"). Tests: `test_wristview.py`.
