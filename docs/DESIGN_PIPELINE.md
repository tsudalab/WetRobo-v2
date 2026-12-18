# Printed parts: from a failure on the bench to a part in the gripper

## What the hub does

- The review (twice a day) proposes a part when a session shows a task failed for
  want of one — fingers that cannot hold the object, a cradle, a mount, a cap tool —
  with every dimension taken from a measurement (object catalogue, gripper geometry,
  calibration) and its source named. Agents can propose directly (`propose_design`).
- A proposal is status `proposed` until a person sets `approved` (`design_status`
  with `i_am_a_person`), unless `site/registry/site.json` has `"auto_print": true`.
- Approved proposals appear as one JSON each in `state/design_requests/` — the outbox
  the printer side polls — and leave it when their status moves on.
- Parts that come back go to `api/parts/<slug>/parts/` (STL/3MF/STEP, print settings,
  photos); the first trial with the part sets `tested` with the measured result,
  which is what makes the design knowledge rather than an idea.

## Tools and consumables

A proposal names its target. A **tool** mounts on the gripper or the bench. A
**consumable** proposal is the shape of the consumable itself — a flask with a flat
grip zone, a dish with a lip, a base that cannot tip — keeping what makes it usable
(cell-culture material, vented cap, sterility, volume), so it can be printed for
trials or ordered as the thing itself. Parts that attach to a consumable are refused:
fitting pieces to every flask is not practical. The object catalogue marks what is a
consumable (`facts.consumable`).

## The printer side (a separate machine with Blender and a Bambu Lab printer)

Its own Claude session, with its own tools, does:

1. Poll `state/design_requests/*.json` on the robot machine (over Tailscale, as a
   member account made with `admin/add_member.sh printer "<key>"`; the hub's state is
   group-writable, so it can read requests and write results).
2. Model the part in Blender from `part`, `dims_mm` and `mount` — parametric, so a
   dimension change is a re-run, not a redraw. Mounting interfaces known to the hub:
   the stock Piper finger pads (`hub/assets/piper_stock_gripper/link7.stl`, `link8.stl`),
   the gripper's camera tab (two M3 inserts 12 mm apart — see
   `~/wetrobo_cad/piper-camera-mount/README.md`), the table.
3. Fit check before printing (optional but cheap): put the part's mesh on the gripper
   in the kit's MuJoCo scene (`robot/cone-e-description/robot-welded-base-and-lift.mjcf`)
   and run the hub's clearance sweep with it — does the arm still reach the object with
   the part on, does the part clear the housing when the fingers close. MuJoCo answers
   geometry (reach, interference, opening width); it does not answer grip on glass,
   flex or friction — the first real trial does.
4. Slice and print on the Bambu printer; copy STL/3MF/settings/photos into
   `api/parts/<slug>/parts/` and set the status (`printed`) through the hub.
5. Someone fits the part; the next session's trial records `tested` with the result.

## Why the person is in the loop by default

A print costs an hour and some filament; a wrong mount can also hurt the gripper.
The proposal carries its evidence and sources so the decision takes a minute.
