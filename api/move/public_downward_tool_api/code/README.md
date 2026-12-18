# Public downward pointing API

Installed in shared `hub.motion.Arm` on 2026-10-17 at labowner's request.
Available to fresh Python imports and automatically listed in each member's
generated API instructions on their next workspace login. Existing long-running
Python processes must import the updated module in a fresh process.

```python
axis = arm.down_axis()                 # Read only, from this arm's profile.
result = arm.move_to_down(flange_goal)  # Measured flange target, robot-frame metres.
result = arm.point_down()              # Alternative: turn at current flange target.
```

The motion methods delegate to existing `move_to`, retain its reports/refusals,
and require the usual lease, scene review and path checking. They neither choose
an axial roll nor certify a grasp. Jaw/finger motion around the flange must be
checked before an in-place turn. `point_down` defaults to 4 mm flange tolerance;
`move_to_down` retains `move_to` defaults. Both allow ordinary movement options,
but reject an explicit `tool_axis` override. Missing/invalid vertical refuses.

`plan_tool_roll` / `roll_tool` remain the separate axial-roll API, subject to
registered capabilities. No arm profile, drive inclusion, guard or gain changed.

Validation: 24 tests passed on the prepared source and 24 on the installed source;
`public_smoke.json` confirms actual shared imports, runtime vertical and automatic
documentation discovery without RPC construction or motion. Skill validation and
diff whitespace checks passed. The underlying top-down operation reached 0.4 deg
pointing error in run05, but these convenience wrappers have not been physically
replayed. No body-grasp, stack or replay-certification claim is made.

`installation/` preserves the baseline, proposed source, exact patch and hashes.
The installer refuses changed baselines. `SKILL.md` is a packaged copy of the
workspace's `skills/point-tool-down/SKILL.md` for other members using this method.

Re-run software tests with the destination hub and Python environment:

```bash
WETROBO_HUB_ROOT=/path/to/hub python -m pytest -q test_api.py
python smoke.py --hub-root /path/to/hub --arm ARM --output smoke.json
```

The tests never initialize an Arm controller. An optional `WETROBO_DOWN_MOTION`
environment variable selects the prepared motion source before installation.
