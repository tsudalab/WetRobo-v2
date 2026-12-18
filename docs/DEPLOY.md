# Setting up WetRobo hub at a new site

For the operator (admin) bringing the hub up on a new robot machine, and for anyone
changing the hardware later. Members never do these steps.

## Once, at the start

1. **Hardware identities** — `site/registry/devices.json`: each CAN adapter by its USB port
   path, each camera by its UDID and name. Never by enumeration order.
2. **Arms** — one `site/arms/<arm>.json` per arm: rpc ports, checkout, limits, the zero
   pose (`zero_q_rad`) and which joints are driven.
3. **Services** — start the supervisor (`python3 hub/supervisor.py --with-monitor`);
   it starts and adopts everything else.
4. **Sudo, once** — `sudo admin/codex_sandbox.sh` (lets Codex's sandbox start), then
   `sudo admin/add_member.sh <name> "<their public key>"` for each member.
5. **Cameras that cannot sense gravity** (e.g. a front TrueDepth camera) — give them a
   `table_point` in `site/registry/devices.json`: a point on the table as 0-1 fractions of
   that camera's analysis frame.
6. **Calibrate every camera to the arm** — see below. Until this is done, nothing a
   camera sees can be used to move the arm, and the kit's placement skills refuse
   (`motion_ready` false).

## The tool, once per gripper

`site/arms/<arm>.json` → `tool` records where the jaws close relative to the flange, with
its source. For the stock Piper gripper it comes from piper_description (121 mm along
the tool axis, meshes in `hub/assets/piper_stock_gripper`). A different gripper needs
its own measured value and meshes; until then `grasp_target` and `check_path` are
wrong for it, so replace both before anyone reaches for anything.

## Calibration: first, and whenever the setup changes

```bash
python3 hub/calibrate.py --arm arm1                 # all streaming cameras
python3 hub/calibrate.py --arm arm1 --cameras head  # one camera
python3 hub/calibrate.py --status                   # registered / refused / not calibrated
```

The arm moves its end-effector through eleven poses within 4 cm of where it is,
translating only, and each camera finds the gripper by its label and depth; a rigid
fit gives the camera-to-arm transform. Before starting: the gripper must be labelled
(`label_object` "gripper", per camera), visible to the cameras, and there must be
4 cm of free space around it on every side.

Right after the fit, the same run tightens it without moving (`--refine` repeats
this on its own): the table's normal, measured from thousands of depth points, must
be the arm's true vertical (its joint-1 axis — **not** +z: the kit's model tilts the
robot frame 45°), which fixes a tilt the small pose set leaves loose (6° here); then
the gripper's meshes are fitted to its depth so camera points sit on true surfaces
(1 cm here). This assumes the arm's base sits flat on the table.

**Then validate it** at a few poses that were not in the fit (move the arm, then
`python3 hub/calibrate.py --check`). A camera whose error there exceeds 25 mm must be
refused — the fit residual alone can look fine while the camera is unusable, as the
overhead camera here did (8 mm fit, 48 mm at an unseen pose). Calibrate near where
the work happens: a fit made high above the table can be worse at table level.

**Redo it when** a camera is moved, bumped, re-mounted or replaced; the arm's base
is moved or re-mounted; a camera's resolution or Record3D mode changes; or a new
camera or arm is added.

**The hub watches it for you.** Every six hours it checks, without moving the arm,
that the gripper is where each registered transform puts it. Two failures in a row
withdraw that camera's registration (fail closed), post a note and a directive, and
the monitor header shows the camera as refused until an admin calibrates again.

## What a new bench measures itself (the additions of December 2026)

Each line of the December work that holds a number measured at firstbench, or needs a permission, is listed here
with what to do at another bench: the command, what you should then see, and what to do if you do not. Do
them after the steps above (hardware detected, the hub running, zero and home checked, cameras calibrated),
in this order, with a person watching whenever an arm moves. `new_site.sh` (through `hub/newsite.py`) already leaves out
everything measured on the arm its profile is copied from (2, 3 and 10 among them), so that nothing wrong is
inherited silently.

Piper only: 2-5 use `Arm.move_path`, `Arm.watching` and the pointing planner, which the SO-101 adapter does
not have.

**1. Orbbec camera (Dabai DC1): permission for its depth sensor, and the maker's SDK** — once per machine,
only if an Orbbec is plugged in.

```bash
sudo cp admin/site/81-wetrobo-orbbec.rules /etc/udev/rules.d/ && sudo udevadm control --reload
for d in /sys/bus/usb/devices/*; do [ "$(cat $d/idVendor 2>/dev/null)" = 2bc5 ] && sudo udevadm trigger --action=add $d; done
sleep 1; ls -l $(lsusb -d 2bc5: | sed -E 's|Bus ([0-9]+) Device ([0-9]+).*|/dev/bus/usb/\1/\2|')
```

You should see `root plugdev` on every line. If it still says `root root`, unplug the camera and plug it in
again. Type these lines as they stand: a leading `!` belongs to the Claude Code prompt, and in a shell it
negates the first command, so that everything after the first `&&` is skipped without a word (firstbench,
2026-12-05: the rule was copied and nothing else ran).

The Dabai DC1 speaks the older OpenNI protocol: the maker's current SDK (v2, `pyorbbecsdk2`) lists it and
matches nothing, and v1 has no working Linux package (the `pyorbbecsdk` 1.3.2 wheel on PyPI holds macOS
binaries), so v1 is built from the maker's source, outside the hub and its environment's packages:

```bash
git clone --depth 1 --branch v1.3.4 https://github.com/orbbec/pyorbbecsdk.git ~/orbbec_sdk/v1src
cd ~/orbbec_sdk/v1src && mkdir -p build && cd build
PY=~/miniforge3/envs/robot-test/bin
$PY/cmake -Dpybind11_DIR=$($PY/python3 -c "import pybind11; print(pybind11.get_cmake_dir())") -DPython3_EXECUTABLE=$PY/python3 ..
make -j6 && make install        # ends with "Installing: .../install/lib/pyorbbecsdk.cpython-310-x86_64-linux-gnu.so"
```

Then give the camera's entry in `site/registry/devices.json` `"kind": "orbbec"` and
`"sdk_path": "<home>/orbbec_sdk/v1src/install/lib"` (firstbench's is under `orbbec_sdk_try`), and restart its
broker (`pkill -f "camd.py --camera orbbec"`; the supervisor starts it again). After half a minute:

```bash
python3 -c "import json; m = json.load(open('state/frames/orbbec.json')); print(m['depth'], m['depth_valid_fraction'], m['intrinsics'] is not None)"
```

should print `registered to colour`, a fraction (0.63 on firstbench's left table) and `True`. `none (...)` gives
the reason in the brackets, and the colour picture goes on meanwhile; the depth is tried again every minute.
What this depth is: structured light at 640 x 400, drawn by the broker into the colour picture's pixels. On
firstbench it covers the arms and what stands on the table, and not the white table top itself seen at a low
angle, nor thin dark things (cables, a tripod). The camera still has to be calibrated to an arm before its
depth places anything for that arm.

**2. How far each arm's wrist really turns** — once per arm, and again after its gripper or cable is changed.

```bash
python3 hub/cli.py acquire arm1 --purpose "wrist reach"
python3 admin/site/measure_wrist_reach.py arm1 --write     # five minutes; keep 15 cm free around the gripper
python3 hub/cli.py release arm1
```

You should see a last line `RESULT {"reach_rad": {"6": [low, high]}, ...}` and `written into site/arms/arm1.json`.
The planner's model allows about ±3 rad; none of firstbench's four arms turns that far (one stops 1.3 rad
from zero), and a plan made without this number ends in a stalled wrist mid-task. If a direction stops
within half a radian of the home angle, look at the gripper's cable before any work. If the script ends
early, the steps so far are in `state/analysis/joint6_<arm>_<date>/steps.jsonl`; run it again.

**3. The table's height for each arm, and whether this arm can measure by touch** — once per arm, and again
when its base or the table changes.

```bash
python3 hub/cli.py acquire arm1 --purpose "table height"
# bring the closed gripper over a bare spot of the table, 3-15 cm above it (go_home, or from the monitor)
python3 admin/site/measure_table_height.py arm1 --write --drill 10
python3 hub/cli.py release arm1
```

You should see three touches agreeing (`"span_mm"` under 1.5), `written into site/arms/arm1.json`, and
`DRILL {"ok": 10, "trials": 10, ...}`. Heights above the table (rack decks, the reach ring) are counted from
this number; the fallback, 0.3895 m, is firstbench's and was 5 mm off even for firstbench's arm1.
- `nothing was met`: the gripper started too high (six descents of 4 cm are tried); start lower.
- The touches disagree, or the drill is not 10 of 10: something soft or movable is under the fingertips, or
  this arm's joints follow a descent differently from firstbench's arm1, on which the rule was settled
  (`api/contact/touch-height/SKILL.md`, "How it decides"). Every descent is in
  `state/analysis/table_height_<arm>_<date>/touches.jsonl` as rows of time, measured and commanded height:
  look there before trusting a touch from this arm, and do not write the number.

**4. Where each arm can come down on something from above** — once per arm; again after 2 or 3 change, or
the gripper does.

```bash
python3 api/move/top-down-reach/top_down_reach.py build --arm arm1
python3 api/move/top-down-reach/top_down_reach.py ring --arm arm1 --tip-height-mm 100
python3 api/move/top-down-reach/top_down_reach.py draw --arm arm1 --camera <a calibrated camera> --tip-height-mm 100 --output state/analysis/reach_arm1
```

`build` takes seconds for a Piper with the stock finger length (the table is shared) and about half an
hour for any other `tool.jaw_tip_link6_m` or joint ranges: set those in the profile first. `ring` should
print `"reachable": true` with `r_min_m` and `r_max_m` (0.14 and 0.35 for the stock gripper at 100 mm: the
cap of a 50 mL tube). Open the pictures `draw` wrote: the green band is where a rack or a tube must stand
for that arm to grip its cap from straight above. Arrange the bench by it before the first task; at
firstbench two attempts spent an hour each on a tube standing outside it. `KeyError: no reach table for arm1`
means `build` has not been run for this arm.

**5. Depth: what each camera really gives** — once per camera, nothing to install.

```bash
python3 -c "
import json, glob
for f in sorted(glob.glob('state/frames/*.json')):
    m = json.load(open(f))
    if not m.get('camera'): continue
    print(m.get('camera'), '| sensor', m.get('sensor') or m.get('source'), '| depth in', m.get('depth_valid_fraction'),
          '| confidence', (m.get('depth_confidence') or {}).get('fraction_low_medium_high'), '| usb', m.get('usb'), m.get('depth_settings') or '')"
```

- A LiDAR phone should show three confidence fractions. `None` means the phone or its Record3D app sends no
  confidence map: depth readings from it then carry no warning on small things, so place caps, rims and
  fingertips from two cameras' pictures always (`api/see/README.md`).
- A RealSense should show `depth in` above 0.5 on an ordinary scene and `{'visual_preset': 4.0, 'laser_power': 360.0}`
  (the broker sets both). Much less: check `usb` (2.x means a USB 2 port or cable; use a USB 3 port), and
  that nothing stands closer than 30 cm.

**6. Tables, on a bench with more than one arm** — in `site/arms/<arm>.json` give each arm its `"table"`
(a name of your choosing); a camera calibrated to an arm then belongs to that arm's table, and a camera
calibrated to none gets `"tables": ["<name>"]` in `site/registry/devices.json`. Check with
`python3 -c "import sys; sys.path.insert(0, '.'); from hub import registry; print(registry.tables(), registry.camera_tables())"`:
every arm under its table, every camera with the tables its picture shows. `snapshot_all(arm=...)`, the
whole-table lease and the task videos (one table per video) go by this.

**7. Racks** — once per kind of rack on the bench.

```bash
python3 api/see/rack-holes/rack_holes.py record <rack name> --colour blue --deck-height-mm 54.8 --by <your name>
```

The deck height is the top plate above the table: a ruler, or two touches by the same arm (the table, then
the deck; `touch_height.height_between`). Without the record, `rack_holes` answers `<rack> has no rack facts yet`.

**8. Counts do not travel.** `state/drills/` (success rates per unit version) and `state/reflect/` (what
look-backs changed and whether it was tried) are the bench's own and start empty. A rate measured at firstbench
says nothing about another arm: before relying on a drilled step, run its drill here
(`python3 api/tasks/drill/drill.py tally` shows what this bench has counted).

**9. Videos and feedback** — optional; a new bench starts without them and the hub runs the same.
Task videos are composed, and comments under them in Slack answered, by Claude Code run headless as the
hub's user: `claude --version` must work for that user and be logged in. Posting needs a Slack app's bot
token with `chat:write`, `files:write` and, for reading the comments, `channels:history`, with the app
invited to the channel:

```bash
python3 hub/slackpost.py set-token --channel <the channel's ID>     # asks for the token without echo
python3 hub/slackpost.py say "hub at <site>: test"
```

You should see the test line in the channel. `{"posted": false, "reason": ...}` says what is missing.
Videos go to two channels of their own, what worked and what failed (`"slack_video_channels": {"success": "C...",
"fail": "C..."}` in `site/registry/site.json`, the app invited to both); the lab channel gets only each run's text
summary. Without them the videos are made and wait.

**10. The early stop on a firm contact** — once per arm (Piper), after it has moved about a little (a camera
calibration run is enough); again after a gripper or a cable is changed.
A move toward something ends early when the joint torques rise by more than free motion makes them
(`hub/rt/firm_contact.py`): the arm backs off 0.05 rad and the move returns `contact` with kind `firm_rise`.
It works with its defaults at once. Two measurements make it fit the arm:

```bash
python3 admin/site/fit_torque_model.py <arm> --write          # moves nothing: reads the arm's own motion logs
python3 hub/cli.py acquire <arm> --purpose "free rise"
python3 admin/site/measure_free_rise.py <arm> --spot 0.20 0.00 --write   # a clear patch: metres forward, left
python3 hub/cli.py release <arm>
```

You should see, from the first, a scale of about 0.2-0.4 for joints 2 and 3 and 0.2-0.9 for joints 4 and 5
(how much of the model's gravity torque each joint reports), and from the second `"raised": []`: the arm's own
free motion stays under the defaults (0.7, 0.9, 0.85, 0.6, 0.9 N m for joints 1-5). A joint listed under
`raised` rises more than that by itself; look at the arm there (at firstbench a cable loop at arm3's wrist) -
until it is put right the stop is that much less sensitive on that joint. If moves toward things stop in free
air with `firm_rise`, run the second command again over the place where it happened.

## What belongs to a lab, and where it lives

Everything that is one lab's own is in two places, and the code under `hub/` and `admin/` names none of it
(operator, 2026-12-07: "so that nothing at all goes wrong when this is taken to another lab"):

- **`site/`** — what the lab *is*. In git, one copy per lab (a bench set up from another keeps its own with
  `git update-index --skip-worktree`).
- **`state/`** — what the bench *produced*: frames, recordings, leases, run records, the knowledge database,
  secrets (`state/secrets/`, mode 600). Never in git; it is not carried to another lab.

| file | holds |
|---|---|
| `site/registry/site.json` | the lab's name and role; where the monitor is reached; its archive, GPU cluster, Slack channels, relay; who its operator is |
| `site/registry/devices.json` | CAN adapters and cameras by USB path / UDID; which table each camera sees; wrist cameras; each table's default cameras; cameras left out of videos |
| `site/registry/calibration/` | each camera's transform to each arm |
| `site/registry/light.json` | the bench light, if there is one |
| `site/arms/<arm>.json` | each arm: its adapter, table, ports, and everything measured on it |

`site/registry/relevance.json` and `site/registry/capabilities/` are the lab's shared knowledge and travel with
the code (`hub/sync.py` CODE_PATHS).

Keys in `site.json` that a lab sets when it has the thing; without the key the hub runs and that part is off:

| key | what it is | without it |
|---|---|---|
| `archive` `{destination, offload, cold, system_logs}` | `host:path` places where records go when they leave the bench | nothing is sent and nothing is deleted; the shipper, prune, offload and archive services are not started |
| `gpu` `{jump_host, default_node, admin, key_name}` | the GPU cluster members reach | the gpu tools answer "no GPU cluster is set for this lab" |
| `slack_channel`, `slack_video_channels`, `slack_lab_channel_posts` | where posts and videos go (tokens are in `state/secrets/`) | nothing is posted |
| `relay` `{host, remote_port}` | a jump host for members who cannot reach the bench | no tunnel |
| `digest_remote` | another bench whose day is added to the digest | this bench's day only |
| `record_sessions`, `record_min_free_gb` | record the cameras while an arm is leased | no session recordings (and no task videos from them) |
| `operator_member` | the member name the operator's own work is kept under | the account that owns the hub |
| `same_person` | other names (git authors) that are one of the lab's members | names are taken as they are |
| `robot_part_labels` | labels made here that name a part of the robot | the common ones only |
| `local_model` `{base_url, model}` | a model served on the lab's own machines (OpenAI-compatible, tool calling), for working the bench with no cloud service in the loop (`hub/localagent.py`) | that harness says no local model is set |
| `home_name`, `home_host`, `home_hub_path` | a member site's home | code and knowledge come from the hub branch on GitHub |

In `devices.json`: a camera's `"tables"`, `"wrist_of"` (the arm whose wrist it is on), `"rotate_cw_deg"`,
`"in_videos": false`, and at the top `"table_cameras": {"<table>": [...]}` (the cameras a table is looked through
and filmed with by default).

Two tests keep it so, at whatever lab they run (`hub/tests/test_portable.py`): no string the code acts on holds
a name from this lab's `site/` files (its hosts, channels, people, adapters, cameras' identities), and a new
lab written by `hub/newsite.py` from a copy of this one inherits none of them. When a new setting is this
lab's own, give it a key here and read it with `registry.site()`.

## What a new site inherits

Knowledge is rows with a scope: `general` entries (policies, rules, methods) hold on
any WetRobo robot and are what a new site starts with; entries scoped to a site —
its cameras, calibrations, objects, pitfalls — stay there. Copy `state/lessons` rows
with scope general and the `methods/` directory; everything else is measured anew.

## A new bench (another lab, another machine)

Each bench runs its own hub (the arm's control loop and the cameras must be on the
machine they are plugged into); the code, skills and knowledge come with one clone of this
repository. Nothing else is fetched: the arm runs on the hub's own code (`hub/rt/`), and what older scripts under
`api/` import of the robot kit by the kit's own names is in `vendor/kit/` (the arm profile's `checkout`).

On the new machine (Ubuntu 22.04):

```bash
git clone <this repository> wetrobo
bash wetrobo/admin/site/new_site.sh <site> --robot piper   # or --robot so101
```

It installs what that robot needs, writes the bench's own registry
(`hub/newsite.py`: written key by key, so nothing of the lab the clone came from is kept; once, never reset on a
re-run, and refused on a hub that has already run under another name), imports the lab's knowledge, writes the agents'
instructions into the operator's workspace, configures Codex (MCP server, started in that workspace) and a
systemd user service. It moves nothing. Then, with the arm and cameras plugged in:

1. `python3 admin/site/detect_hardware.py --write` (CAN adapter by USB path, iPhones
   by UDID); check the camera names by looking.
2. SO-101 only: start the bench's own SO-101 API, set `home_deg` / `rest_deg` in
   `site/arms/arm1.json` from its recorded poses.
3. `systemctl --user enable --now wetrobo-hub`; the monitor is http://localhost:8090.
4. With a person watching: zero then home, the gripper's mounting angle (Piper:
   `python3 hub/calibrate.py --mount --record`), camera calibration and its approval
   (`--approve <camera>`).
5. Start the agent in the workspace the script printed (`cd <workspace> && codex`).

What differs between benches, and nothing else: `site/registry/devices.json`,
`site/arms/arm1.json` (measured values; `"driver": "so101"` for an SO-101, whose low layer
stays the bench's own and is reached through `hub/so101.py`), calibration, fixtures,
light. Agents are told so ("On a new bench" in the working agreement); anything else
they build goes back as a promotion. Home refreshes the knowledge that travels with
the code with `python3 hub/sync.py --write-snapshot` before pushing `hub`.

**What makes a new bench use what the lab already has** (2026-11-04, after labb's agents
mostly rewrote instead of reusing): `new_site.sh` builds the API index over everything
the clone brought and shows one `find_api` search working; the workspace's `.codex/hooks.json`
carries the member, so the "this already exists" and "fold these" hooks act there too
(Codex asks once to trust them — say yes); the skills list in AGENTS.md marks, on an
SO-101 bench, every skill whose code calls what that arm does not have, so an agent
adapts instead of discovering it mid-task. `hub/so101.py` now provides `hop`,
`roll_tool`, `descend_until_contact` and `plan_contact_descent` on the API's own ops;
what remains unavailable (`point_tool` / `tool_axis` pointing, `plan_path`, `down_axis`)
is refused by name.

Not on a new bench yet: an archive (it has none until its own `site.json` names one), the 12-hourly review
and unattended replays (they stay at the home site).
