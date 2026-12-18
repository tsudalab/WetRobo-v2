# parts/ — designs of printed parts

Come here for two things: ideas for parts to print for the bench, and the shape of fixed equipment the arm must keep clear of. The four design folders are proposals only: each `DESIGN.md` gives the problem seen during a session, the part that might fix it, how it would mount and how to test it, and each has the status "proposed"; no file says any of them was printed or tried. One of them is not a printed part but a changed flask (a consumable). `fixtures` is different: it holds shape files, imported from CAD, of the VK-X1100 head and controller, which the hub reads for keeping the arm clear of them. A path in the "how" column is inside the unit's own folder.

## Start here

| you want to | use | how |
|---|---|---|
| find the size or outer shape of the fixed equipment on the bench (the VK-X1100 head and controller) to keep the arm clear of it, avoid hitting it, plan a path around it | [`fixtures`](fixtures) | Open `<name>/fixture.json` for the size (a box in metres); `<name>/<name>.hull.stl` is the simplified outer shape. Shape only: where the equipment stands comes from the cameras, never from these files. |

## All units

| unit | in plain words | state |
|---|---|---|
| [`bench_mounted_camera_cable_guide`](bench_mounted_camera_cable_guide) | Idea for a guide fixed to the table that holds a camera cable out of the way of the place where the flask is picked up | unclear — the file says "proposed" (2026-10-29); sizes still to be measured; nothing says it was printed or tested |
| [`finger_pads_with_additional_vertical_grasp_overlap`](finger_pads_with_additional_vertical_grasp_overlap) | Idea for replacement finger pads with taller gripping faces, so the cap or flask stays between the fingers when the gripper closes at a tilt | unclear — the file says "proposed" (2026-10-12); nothing says it was printed or tested |
| [`fixtures`](fixtures) | Shape files (meshes and a size record) of the VK-X1100 head and controller, imported from CAD, for keeping the arm clear of them | in use — the hub reads them (`hub/workspace.py`) and `ROBOT.md` lists their sizes; imported 2026-11-04 |
| [`microscope_stage_flask_catch_tray`](microscope_stage_flask_catch_tray) | Idea for a removable tray with walls at the back and sides on the microscope stage, so a flask that tips over stays on the stage instead of falling behind it | unclear — the file says "proposed" (2026-10-19); sizes still to be measured; nothing says it was printed or tested |
| [`opaque_grip_band_flask`](opaque_grip_band_flask) | Idea for a culture flask with a dark, matt band on its narrow sides, so the cameras can see where the fingers are against the clear body; a changed consumable, not a printed part | unclear — the file says "proposed" (2026-10-25); nothing says it was made or tested |
