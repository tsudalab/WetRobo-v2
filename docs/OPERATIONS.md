# WetRobo hub: how it runs

The working manual: running the hub, joining as a lab member, adding an arm, GPUs, workspaces, deploying.
For the ideas behind it, start with the [README](../README.md).

Four arms (two tables, two arms each) on one PC, several coding agents, one page everyone can watch.

The hub does three things and deliberately nothing else: it resolves hardware by
stable identity, it hands out arm leases, and it publishes measured status. No
model is in any of these paths — the monitor renders only what was measured.


**Only here for the hooks from the paper?** `python3 hub/hooks.py install`, then `python3 hub/hooks.py try <what you want a script for>` — no robot needed; see [docs/HOOKS.md](HOOKS.md).

## What this is for

The point of WetRobo is knowledge that still works when things change a lot — the
objects are somewhere else, the bench is rearranged, it is a different arm, a
different lab. Doing a task where it was first done is not knowing the task.

Everything the hub keeps is judged by that:

- **A certified task is a local result.** The scheduler today replays a task on one
  bench, from one zero pose. That shows it reproduces there, and nothing more; it is
  a first gate, not evidence that the knowledge transfers.
- **Skills and code must derive what they need at run time** — positions from the
  cameras, distances from measurement — never from coordinates or joint angles
  recorded on the day it worked.
- **Every SKILL.md says what depends on this bench** and what has to be re-measured
  when the setup changes, so the next person knows what to check rather than
  discovering it.
- **Variation is the test that matters.** Moving the object, another arm, another
  site: a task that survives those is knowledge; one that survives only identical
  repeats is a recording.
- **Once a task works, make it fast to reproduce somewhere new.** The number the lab
  drives down is the time from a fresh start in a new place to the task done. Every
  clean replay is timed; the queue shows each task's best and median, and each
  certified version records whether it beat the last.

## Layout

```
hub/      the system itself: services, the agents' tools (mcp_server.py), the modules scripts import
api/      everything agents built and share, by function: api/<area>/<unit>/ (see api/README.md);
          api/tasks/ (task definitions, proven/ the certified ones), api/knowledge/
site/     this bench: site/arms/armN.json (per-arm profiles), site/registry/ (devices, calibration, site.json)
vendor/   other people's code, kept as it came
admin/    the operator's tooling: add_member.sh, hub_acls.sh, admin/bin (agent sandbox wrappers), site/, printer/, sam3/
docs/     how it is deployed and why
state/    runtime only (sqlite, status, tokens, logs); gitignored
```

Inside hub/: registry.py (devices, the CAN bring-up), leases.py (who has which arm; a table is its arms),
armd.py / camd.py (one per arm, one per camera), monitor.py (the shared page), mcp_server.py (MCP over stdio —
how a member's own Codex reaches the hub), apitree.py (where things are in api/), commontree.py (everyone's
working copy of api/), apis.py (find_api: one index over the tools, the modules, api/ and everyone's workspace),
supervisor.py (keeps all of it running).

### What goes in hub/, what goes in api/

hub/ holds what the bench cannot run without, or what everyone must find behaving one way (operator,
2026-12-02):

1. services and shared state: the arm and camera servers, leases, the monitor, records, the archive;
2. the guards that stay fixed: the lease, stop;
3. this bench's hardware layer and registries: devices, calibration, frames, the object registry;
4. the agents' window and the sharing itself: the MCP tools, find_api, promotion, hooks, hints, videos;
5. the few low-level parts nearly every unit uses: `hub.motion.Arm`, pictures and depth, camera-to-arm transforms.

Everything else — a way of doing, seeing or checking something on the bench, however general — is a unit in
api/<area>/<unit>/, with its SKILL.md, tests, its record of what was tried and its credit, improvable by any
member through their working copy. The question to ask: could someone replace it with a better way? Then it is a
unit. A hub tool that should offer a unit is a thin window onto it (`apitree.unit_module`), like `rack_holes` onto
`api/see/rack-holes` (which was hub/racks.py for its first hours, the case that made this rule).

Looked over again on 2026-12-11 (operator: 「またhub/に入れすぎだったりしない？」). Moved to units: hub/routes.py
(`api/move/routes`), hub/wristview.py (`api/see/wrist-views`), hub/contact_seek.py and hub/contact_seek_review.py
(`api/contact/contact_seek`, whose install.py used to copy them into the hub), the lid-mask and ROI helpers of
hub/rt/sam_segmentation.py (`api/see/sam-lid-geometry`), and the working parts of the `marks` and `look` tools
(`see/tip-in-cameras` `marks()`, `look()`). The old hub names stay as forwarders (`apitree.forward`: the same module
object, so old imports and a test's patches still work); the hub's own callers load the unit. Kept in the hub, and
why: clearance.py is the gripper's shape model that calibration and the solver use, plus the path check before a
move (a guard and an MCP tool); refusal_video.py draws why that guard refused; tool_roll.py is the wrist-turning part
most cap units stand on; motion.py's firm-contact stop, folding the wrist back first and joint moves on a straight
line are how every move behaves.

## Why identity, not order

CAN interfaces appear as `can0`/`can1` in whatever order the kernel enumerates
them, and Record3D camera indices move between sessions — on 2026-10-02 the
overhead camera was index 1 and the side camera index 0, the opposite of the day
before. Addressing either by number silently points work at the wrong device.
Everything here is keyed on the USB port path and the camera UDID instead.

## Running it

```bash
conda activate robot-test
python3 hub/armd.py --arm arm1 &              # one per installed arm
python3 hub/camd.py --camera overhead --fps 4 &   # one per camera
python3 hub/camd.py --camera side --fps 4 &
python3 hub/monitor.py --port 8090 &          # the shared page
```

Only `camd` opens a camera. A Record3D device admits one holder at a time, so a
live view and an agent's capture used to knock each other out; now both read the
broker's published frame instead. Nothing else in the lab should open a camera
directly.

The page is then at `http://<tailscale-ip>:8090/` for anyone on the tailnet.

## Using an arm, as an agent

```bash
python3 hub/cli.py arms                                  # what is free
python3 hub/cli.py acquire arm1 --purpose "lift the flask"
python3 hub/cli.py renew arm1                            # before the TTL runs out
python3 hub/cli.py release arm1
python3 hub/cli.py stop arm1                             # anyone, any time, no lease needed
```

A lease expires on its own if nobody renews it, so a crashed session cannot park
an arm. `stop` is open to everyone on purpose: the person who sees the problem is
not always the person holding the lease.

## Running everything at once

```bash
python3 hub/supervisor.py --with-monitor &
```

The supervisor reads the configuration each cycle and makes the running set match
it: it starts what is missing, restarts what died, and stops what was removed. The
lab has four arm slots (`site/arms/arm1..4.json`) and the count is not fixed — a profile
with `_status` still marked `placeholder` is skipped, so an arm joins the lab the
moment its profile is filled in and leaves when the file is removed. Nothing needs
restarting by hand.

## Adding an arm

1. Plug the adapter in and read its USB port path:
   `readlink -f /sys/class/net/can*/device`
2. Add that path to `site/registry/devices.json` with the interface name you want.
3. Fill `site/arms/armN.json`: the USB port, a free RPC port, the checkout it serves,
   and the camera UDIDs that watch it, and drop the `_status` placeholder line.
4. Nothing else. The supervisor starts its `armd` within a cycle and the monitor
   shows it; removing the file removes the arm the same way.

## What is not here yet

**Lease enforcement.** Leases are advertised, not enforced: the RPC server still
accepts commands from anyone who can reach its port. Enforcement belongs in a thin
proxy in front of `cone_e` that checks the token and refuses motion without it,
leaving `stop` open to all. This is the piece to build before a second agent is
pointed at the lab.

**Shipping to the lab server.** Hub state, artifacts and session transcripts
(Codex rollouts, Claude Code conversations) should sync continuously to the lab
server so a dead machine does not take the record with it, and so the agent logs
are available for publication. The design is a staged rsync with a redaction pass
that strips API-key shapes from every text file before it leaves this machine, and
that never copies `*.token` or credential env files at all. Writing that component
was stopped by this machine's own guard, which reads "copy all conversation history
to another host" as exfiltration — correctly, in general. It needs an explicit
decision from the lab: destination, what is in scope, and who may read the archive.

**The agents above the monitor.** The deterministic monitor is deliberately free of
models. The planned agent layer sits on top of it and stays separate: an integrator
that reads finished runs and proposes where each lesson belongs (lab-independent
rules versus one lab's profile), and idle-arm verification that replays certified
programs on whichever arm is free. Neither may write to the monitor's inputs.

## Reaching the hub from your own Codex

Add this to `~/.codex/config.toml` and restart the session:

```toml
[mcp_servers.wetrobo]
command = "/home/user/miniforge3/envs/robot-test/bin/python3"
args = ["/home/user/src/google/wetrobo-hub/hub/mcp_server.py"]
```

The agent then has: `list_arms`, `arm_status`, `acquire_arm`, `renew_arm`,
`release_arm`, `stop_arm`, `capture`, `post_note`, `read_notes`, `devices`.

A session is expected to start with `read_notes`, take an arm with `acquire_arm`
(naming itself and its purpose), renew while it works, and release when done.
`capture` reads the broker's latest frame, so an agent can look at the bench
without taking a camera from anyone. `stop_arm` needs no lease — whoever sees the
problem can stop the arm.

## Proving a task works

Claiming is cheap, so the hub never takes a claim as evidence. A session that got
something working calls `report_success` (or someone runs
`python3 hub/cli.py claim <task> --by <name>`), and that only puts the task in the
replay queue.

The scheduler then does the proving. It waits until the arm is free, spends at most
one agent session per arm per half day, **returns the arm to its zero pose before
every trial**, runs the task from its prompt alone with nobody in the loop, and
measures the end state itself from what `armd` published — never from what the
agent says it did. Trials with a person in them are recorded as `assisted` and
cannot certify anything.

The outcome is one of two things: enough clean successes and the task is
**certified**, or the trials run out and the task goes back to whoever claimed it
as **feedback** — the phase it failed in, the measurements, and the transcript, in
`state/feedback/`. The monitor shows the queue and each task's clean-run rate.

A task needs a definition in `api/tasks/<name>.json`: the prompt the agent receives
verbatim, and a `success` block the hub can check without asking anyone
(`ee_rose_at_least_mm`, `returned_within_mm`, `gripper_closed_below`,
`gripper_held_above`, `no_torque_fault`).

```bash
python3 hub/review.py --since-hours 12 --nominate   # name the tasks that worked
python3 hub/scheduler.py --once --dry-run           # what it would do right now
touch state/scheduler.pause                         # stop all unattended motion
```

`review.py` is the half-daily pass that finds claims nobody filed. It reads the
hub's own records first and only then asks an agent to name the task each session
was doing. A nomination is a nomination: the replay still decides.

## The first time someone needs a GPU

Robot control runs here; the cluster is for segmentation, training, and anything
that will not fit on this machine. An agent that reaches that point calls
`gpu_status` — which answers either "you are set up, here is what is free" or
"here is the one step left".

Accounts are per person. Nobody borrows another member's login: the cluster bills
and audits per user, and the lab archive lives in one member's home.

```bash
python3 hub/gpu.py setup --member member_k --cluster-user member_k   # their own key + config
# send the printed request to the cluster administrator — the one step a human does
python3 hub/gpu.py check  --member member_k                       # what is still missing
python3 hub/gpu.py status --member member_k                       # nodes free right now
python3 hub/gpu.py submit --member member_k --gpus 1 --hours 2 -- python train.py
python3 hub/gpu.py jobs   --member member_k
```

After `setup`, the member sends the request and does nothing else. `gpuonboard`
watches their access every five minutes, and the first time the account answers it
finishes the job on its own: makes their scratch directory on the cluster, submits
a real GPU job to prove the thing works, records which card answered in
`ready.json`, and posts it to the lab board. If access still has not come up after
three days — or comes up but the smoke job finds no GPU — it writes the case up in
`state/gpu_reports/` with the evidence, says so on the board, and lets one narrow
agent session look at it.

That session (`hub/integrator.py`) is deliberately small. It runs sandboxed with
its working root set to that one member's `.gpu` directory, so the rest of this
machine is not writable; it refuses to start at all if its agent command carries a
flag that would remove the sandbox; it gets one session per member per half day and
none while a previous one is still running; and its prompt tells it to fix only
what is local — a user name, a host entry, a key's permissions — never to touch
another member's key, and never to change anything on the cluster beyond that
member's own home. An account that was never created cannot be fixed from here, and
it is told to say so rather than try.

Each member's key lives in `workspaces/<member>/.gpu/`, which the archive shipper
refuses to copy. Jobs always go through Slurm: a login shell on a cluster node
sees no GPUs at all, and that is the usual reason a first attempt looks broken.

## Workspaces, and a starting point that improves

Each member gets their own git worktree on their own branch under
`workspaces/<member>/work`. Nothing they write is visible to the lab until they
submit, and submitting is what puts the task in front of the scheduler.

The other half matters more over time: a workspace is created carrying `api/tasks/proven/`,
every task the hub has certified, with the parameters that made it work. Nobody
starts where the first member started. Certification adopts a task into `api/tasks/proven/`
automatically, so the starting point improves every time something survives replay.

```bash
python3 hub/workspace.py open   --member member_k
python3 hub/workspace.py submit --member member_k --task petri_lid -m "lid lifts reliably"
python3 hub/workspace.py status
```

### What a member builds is shared whatever the member does

A member with an account of their own works in `~/wetrobo`, a working copy of `api/`. Three things make sure
the lab gets what they build there (operator, 2026-12-17, after a member's runs of a local model were found
in a folder nothing shared):

- **The hub takes it.** Every ten minutes the intake loop (`hub/promote.py --watch`, under the supervisor)
  copies each such workspace as the files stand, committed or not, whatever the member's git ignores, into
  `state/workspace_mirrors/<member>/` (a git repository: its history is the hub's save of every state), and
  every unit that differs from `api/` and has not changed for twenty minutes goes into `api/` under the
  member's name, with or without a `SKILL.md` or tests. It waits while the member holds an arm, never writes
  over a unit `api/` changed meanwhile, and never copies what looks like a sign-in or a key. Nothing is
  written in the member's home.
- **Work in no unit is filed as one.** A folder at the top of the workspace or a loose program is copied to
  `other/<its name>` and shared like the rest; `state/sharing/placements.json`
  (`{"/home/member_k/wetrobo": {"my_runs": "models/my-runs"}}`) puts it in a better area. In the workspace it
  stays where its author keeps it, and a login does not copy the filed unit back beside it. Lines of
  `.git/info/exclude` or `.gitignore` that hide work from git keep nothing from this copy; one that hides an
  area or a unit is removed at the member's login. The report lists both (`filed`, `hidden_from_git`).
- **No arm for work kept elsewhere.** `acquire_arm`, `acquire_table`, a local model's run and a bench run are
  refused to a member (`reason: not_shared`, saying what to do) when the program asking is neither the hub's
  own nor a file under the workspace, or when the run's records were pointed at a folder outside both. The
  operator's own account is not asked. The refusals are among the arm's events (`kind = refused`).

### Keeping a table for one person

```bash
python3 hub/leases.py --keep right --for labowner     # only labowner is lent arm1 and arm2 from now on
python3 hub/leases.py                               # what is kept
python3 hub/leases.py --free right                  # open it again
```

Everybody else who asks for an arm of a kept table is told so at once, with the tables that are open, and is
not put in its line; the hub's own calibration loop is refused there too. A lease someone already holds on the
table runs to its end. The record is `state/tables_kept.json`.

```bash
python3 hub/promote.py --sweep                    # do it now, for everyone; prints what went and what could not
python3 hub/promote.py --sweep --member member_k --settle-s 0
cat state/sharing/sweep.json                   # the last report: per member, what was offered, what was
                                                  # filed where, what differs from api/, what was kept back
```

## Clearing what the archive already has

`hub/prune.py` deletes the staged copy of a file only after the lab server returns
a matching checksum for it; anything missing or different is kept and reported. It
runs every six hours under the supervisor, and a cycle that cannot reach the server
deletes nothing.

## Joining as a lab member

MCP is how an agent reaches what the lab shares — arms, leases, cameras, the notes
board, the replay queue. It is not how anyone edits code. Code is edited the
ordinary way, with the agent's own file tools, inside that member's workspace on
this machine. Both halves are set up by one command:

```bash
python3 hub/join.py invite --member member_k --key "ssh-ed25519 AAAA... member_k@laptop"
```

It prints the line to add to this machine's `authorized_keys`. That line pins the
key to that member with a forced command — `ssh firstbench` lands them in their own
workspace and nowhere else, with no port forwarding — and opens the workspace on
first use, carrying everything the hub has certified.

So a member's session looks like: ssh in, start `codex` in their workspace, edit code
there, and call the MCP tools for anything shared. Agents run here and nowhere else
(operator, 2026-12-04): an agent on a member's own computer is not connected to the
hub — the forced command turns away a request to start the hub's MCP server from
outside — because its conversation would stay on that computer, out of the lab's
review, the archive and the look back. Motion runs here too, next to the arm: a
`move_by` streams at 30 Hz, and a remote hop of 15-20 ms per cycle breaks the kit's
tracking guard.

## Telling everyone something, and keeping what worked

Two things the notes board could not do on its own.

**A directive reaches an agent whether it reads the board or not.** `post_directive`
attaches an instruction to every result the hub returns — to everyone, to one
member, or to whoever is using one arm — until that agent acknowledges it by id.
The hub keeps who acknowledged what and when.

```bash
python3 hub/directives.py post --body "the flask moved 5 cm left; re-measure first"
python3 hub/directives.py post --member member_k --body "arm1 only this week"
python3 hub/directives.py list
```

**What made a task work is kept together.** Submitting captures the member's patch,
the prompt that produced it, and their `SKILL.md`; certification files all of it
under `api/tasks/proven/<task>/` with the measured end state of every clean replay. New
workspaces carry the whole directory, and `library` serves it to any agent:

```
api/tasks/proven/<task>/SKILL.md      how to do it, written for whoever comes next
             code.patch     the member's commit against the kit's main
             prompt.md      what was actually asked
             task.json      the definition the scheduler replays, plus certification
             trials.json    the measured end state of every clean replay
```

A task certified without a submission still gets a `SKILL.md` — generated with this
bench's measurements already filled in, marked for its author to finish.

## Looking at the bench, and analysing what is there

`capture` returns the newest frame as an image block, so an agent that can see
pictures sees this one — from anywhere, no file transfer. The depth array stays
here and is read here with `measure`, which answers in metres at a pixel or over a
box. Both numbers come with the same warning: they are in the camera's frame, and
placing anything for the arm needs the registered camera-to-robot transform.

Where analysis should run follows from where the data is:

- **Looking, and simple geometry** — here, through `capture` and `measure`. The
  depth array pairs with one particular frame and loses nothing by staying put.
- **Anything inside a motion loop** — here, next to the arm, for the same reason
  motion runs here.
- **A model that needs a GPU** (SAM, a VLM, a policy) — on the cluster, through
  `gpu_submit`. Stage the frames to the member's scratch directory and run there.
- **The member's own laptop** — nothing: the agent runs here (above).

## Accounts and the sandbox

- **Members get Unix accounts of their own** (`sudo admin/add_member.sh <name>`).
  Their workspace is a clone in their home, private by permission: they read the
  hub, the kit and the runtime, write only the hub's shared state, and cannot read
  the operator's keys or transcripts. Their home is readable by the operator's
  group, so replays and the archive reach their work and other members do not.
- **Codex's sandbox works here** once `sudo admin/codex_sandbox.sh` has installed
  the AppArmor profile for Codex's bundled bubblewrap. Codex takes the first `bwrap`
  on PATH, so every launcher puts `bin/` — where `bwrap` points at the bundled copy
  — first (`hub/agentenv.py`). Agents that drive the arm run with
  `workspace-write`, network on (the arm is on localhost), and the hub's `state/`
  writable: writes anywhere else fail with a read-only file system.


## Seeing the bench: basic analysis, ready to use

Every task needs the same measurements, so they live here rather than in each
member's code. `hub/vision.py` is model-free and deterministic: a consistent RGB-D
snapshot with the camera's intrinsics, pixels to 3D points, the table plane, objects
standing on the table, and a mask turned into position, size and height. SAM runs as
a service in its own environment (`vision-env/`, CPU MobileSAM, `hub/segmentd.py`),
so installing a model never touches the arm's software; point and box prompts take
about a second on a new frame and 0.1 s after that. Text prompts need SAM 3 on a GPU
and are sent to one if `site/registry/vision.json` names it.

Two things the tests taught, built into the tools:

- **The table is found by orientation, never by size.** The largest flat surface in
  view was the wall in both cameras. The table is the plane facing up, by the phone's
  own gravity estimate; a camera that does not report gravity (the overhead one) needs
  a point on the table, and the tool refuses to guess without one.
- **Clear glass fools depth twice.** It can return no depth, or — worse — valid depth
  of the table behind it, which looks like a perfect measurement. A segmented object
  whose depth sits on the table plane is flagged `see_through`, and its resting place
  comes from where the viewing ray through it meets the table.

Results are in the camera frame. `vision.to_robot` refuses until a camera-to-robot
transform is registered with its provenance.


### Labelled objects

Objects are labelled once and found by name from then on (`hub/objects.py`, tools
`objects`, `find_object`, `label_object`). A label is appearance and measurement,
never position: SAM's embedding under the object's mask, per camera, plus its depth
signature (height above the table, size, whether depth sees through it), which is
used to check a match. Finding is one-shot — the stored appearance is compared with
every part of the new frame and the best places become SAM prompts — so a moved
object is found where it now is. Labelled so far: the culture flask, its cap, the
gripper, the light bulb and the power strip.

### SAM 3, when someone has a GPU

Text prompts need SAM 3, which needs a GPU this machine does not have. Whoever has
one connects it, and the hub uses it at once:

- **On the cluster**: `start_sam3_on_cluster` submits a job with the member's own
  account, installs SAM 3 in their cluster home the first time, tunnels it here and
  registers it for the job's lifetime. `stop_sam3` ends it.
- **On their own GPU machine**: copy `admin/sam3/`, run `setup_gpu.sh` then
  `sam3_server.py`, and `register_text_segmenter` with its Tailscale address.

A server is listed only after it answers a real request, and entries expire. The
weights are gated: each person needs Hugging Face access to `facebook/sam3`, and the
setup script stops and says so if it is missing.

## Sharing an arm

Leases are first come, first served, with a line behind them. `acquire_arm` on a
busy arm puts the caller in line and says where; when the arm frees, it is kept for
the first in line for five minutes, and every hub result they get carries
`your_turn` until they take it — after that it is offered to the next. Nobody can
take a kept arm out of turn. A lease is renewed freely for two hours; past that it
is not renewed while anyone is waiting. Someone silent for thirty minutes leaves
the line. The scheduler only replays on arms nobody is waiting for. The monitor
shows each arm's holder, the line and who it is kept for; `arm_queue` gives the same.

### Unattended replays

Replays explore: a fresh agent session, the clean task prompt, the arm returned to
zero, nobody in the loop — including when nobody is in the lab (decided 2026-10-08).
The hub's guards apply as to anyone, `stop_arm` works for everyone, and
`touch state/scheduler.pause` stops all unattended motion until the file is removed.


### Where a member's Codex starts, and what it can write

`admin/bin/codex`, first on every member's PATH, starts Codex in the member's workspace
wherever `codex` was typed, so the lab's instructions always load and the sandbox's
writable folder is the workspace, not the home. A login-maintained block in
`~/.codex/AGENTS.md` covers the routes the hub cannot steer (the app's folder
picker): the agent says first that it is outside the workspace.

Writes are limited three ways: the member's own Unix account (no access to the
operator's home, the kit, the hub's code or other members' homes); Codex's sandbox
(the workspace and the hub's state only); and sticky bits on the shared state
folders, so a member can add analysis pictures, submissions, labels and motion logs
but cannot delete or replace anyone else's. The lease database and the learned
reach table are shared files everyone updates, and stay outside that rule.


## Deploying at another site

See `docs/DEPLOY.md`. In short: register the hardware by stable identity, start the
supervisor, run the two sudo scripts, and **calibrate every camera to the arm before
anyone uses it** — then again whenever a camera or the arm's base moves. The hub
checks the calibration every six hours and withdraws one that has gone stale.
