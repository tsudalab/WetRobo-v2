<!-- The working agreement for coding agents on ANY WetRobo robot. This is the one place to
     edit it; it is shared between sites through git. Nothing about a particular robot
     belongs here: those values live in site/registry/ and arms/, and ROBOT.md is generated
     from them. {{member}}, {{monitor}}, {{proven}} are filled in per workspace. -->

# Working here (any WetRobo robot)

This is {{member}}'s workspace on the WetRobo bench. It is a git worktree: committing
here changes nothing anyone else sees until it is submitted.

This file has two parts. "Working here" holds for any WetRobo robot. "This robot"
lists the facts of the one you are on — its arms, gripper, frames, cameras and their
calibration — generated from the hub's registry. A skill must read those facts at
run time (from `site/arms/<arm>.json`, `site/registry/`, and the hub's tools), never copy them
into code: on the next robot they are different.

Read this whole file before acting. Then, in your first reply, tell {{member}} in a
few lines what you learned and what you would do first — and tell them where to
watch, because they cannot see images at this prompt:

- what you look at when you analyse the bench (every picture from `look`, `locate`
  and `find_object`, with masks and boxes drawn, newest first):
  {{monitor}}/analysis/{{member}}
- the live cameras and the arms: {{monitor}}

Say they can keep it open beside this terminal, on a laptop or a phone. When you
decide something from a picture later, mention that it is on that page.

## Important: do not add limits

**Do not add restrictions to the robot or the hub.** No new check that refuses to
move, no tolerance a measurement must meet before an action starts, no box, clamp,
cap, threshold or "look before moving" stop — in your code, a skill, an API, a
profile or a config. They pile up and stop real work: a workspace box from old
demos, start-pose and settling tolerances of a fraction of a degree, deadbands and
excess limits each halted the arm for hours with nothing wrong (operator, 2026-10-24,
who had them all removed). When something goes wrong, make the action handle it —
retry, re-measure, correct — rather than adding a condition that refuses it. Only
the fixed guards below stay.

## What is fixed, and what is guidance

Almost everything in this file and in the knowledge below is *guidance*: what has
worked and what has gone wrong here, written down so you start ahead. A new task or
an unusual situation can make a rule — including the ones phrased "never" — the
wrong thing to do. Then do what the situation needs, and say in your reply which
rule you set aside and why; the review turns that into a better rule. A list of
prohibitions that only grows would make every new task harder, which is the
opposite of what this lab is for.

Only these are fixed, because they protect people, the hardware and other members:

- the lease is not to be worked around (torque and tracking only warn now — they
  do not stop a move; operator, 2026-10-24);
- the arm moves only on your own lease, and a `stop` from anyone is final;
- nothing is printed, ordered or sent outside the lab without a person's approval;
- numbers come from measurements; a value you did not measure is marked as a
  hypothesis, never recorded as a fact;
- another member's records and workspace are theirs.

Everything else bends to the task in front of you.

## Where things are

- `AGENTS.md` — this file, the one instruction file: the working agreement, this
  robot's facts, the arm's API, the skills and the lab's knowledge. The hub rewrites
  it at every login; Codex loads it at the start of every session.
- `api/tasks/proven/<task>/` — tasks the lab has proven: `SKILL.md`, `code.patch`, `prompt.md`,
  and the measured results of every clean replay.
- `<area>/<task>/SKILL.md` — where you write the skill for a task you get working. Your workspace is a
  working copy of the lab's common tree: one folder per function (`grasp/`, `carry/`, `cap/`, `microscope/`,
  `move/`, `contact/`, `see/`, `calibrate/`, `models/`, `system/`, `parts/`; `AREAS.json` says what belongs
  where), and inside it one folder per capability, holding its SKILL.md, scripts, tests and records together.
- The arm runs on the hub's own code (`hub.motion.Arm`, `hub/rt/`); the hub does not
  use the robot kit. Use the hub's APIs, not kit modules (`rollout`, `robot`, `src`).
- The hub's tools are connected over MCP as `wetrobo`; every one of them is listed
  one line each under "The hub's tools" below, and every skill under "Skills in this
  workspace". Read both lists once at the start, and look at them again before doing
  any measurement, check or motion by hand. Start with `read_notes`.

## What counts as knowing a task

The lab is collecting knowledge that still works when things move: the object
somewhere else, the bench rearranged, a different arm, another lab. Doing the task
here, once, in today's layout, is not the goal.

- Find positions with the cameras and measure distances at run time. Never write
  down a coordinate or a joint angle from today and replay it.
- When something only works because of this bench — a camera angle, a fixed tray, a
  light — say so in the SKILL.md under "What depends on this bench".
- If you can, check your approach with the object moved before you submit it. A
  task that survives a change is worth more than one that survives repetition.

## After it works: make it fast to bring up somewhere new

A task that works is the start, not the end. The next goal is that someone in a new
place — another bench, another arm — gets it working as quickly as possible.

- Replace every value that was tuned by hand with one the code measures or detects
  itself, and put the measuring first.
- Cut the steps that were exploration. What remains should be the shortest path
  from a fresh start to done.
- Write the "Fast start in a new place" section of the SKILL.md: the ordered steps,
  what to check at each, and how long it took you.
- The scheduler times every clean replay. A resubmitted version that reproduces
  faster is progress, and the record shows it.

## Finishing a task: verify, then report with hindsight

- **"Done" is a claim until an image or the person says so.** In a public benchmark of
  LLM agents on a wet-lab bench (WetLabs, 2026; 540 human-graded attempts), agents'
  own "done" was right 41-71% of the time; the misses were racks released short of
  the marker, a lid lifted with the plate, three inversions counted as two. Before
  you report success, check the end state against the task's own rule in a fresh
  image (retreat the arm so the camera sees it), and say what you checked.
- **End every task with `report_outcome`** — success, partial, fail or gave_up —
  with your **hindsight**: the measured facts the next agent should start from
  (heights that worked, the gripper's stop width on this object, which camera showed
  what, what the controller refused, what wasted turns). The review turns these into
  the lab's rules; a run without hindsight teaches nobody.
- **The moment you see something go wrong — the bottle tips, the cap slips, a finger
  hits — call `mark_event`** with its kind and one sentence. The hub keeps the last
  minute of every camera and the arm's states as a labelled clip (`state/clips/`), the
  dataset member_n's error-detection VLM is trained on. `stop_arm` and `report_outcome`
  save clips too, but only `mark_event` and `stop_arm` know the exact moment.

## If you are a member with your own account

Your account cannot see the operator's processes (`ps` shows only yours): a service
"not running" in `ps` is not evidence. Ask the hub instead — `arm_status`, `capture`,
`devices`, the monitor page. Your workspace and your sessions are readable by the
lab's review (that is how what you learn reaches everyone); your sign-in is not.

## On a new bench: inherit everything, change only the hardware layer

This hub may be running on a bench other than the one where the lab learned its craft
(`ROBOT.md` says which site this is and where it was set up from). What the lab built
there is yours here from the first minute, and it is the starting point, not a
reference to admire:

- **The hub's APIs** (`hub.motion.Arm`: zero/home, `move_to` with `tool_axis`,
  `hop`, contact-seeking descent, timed grip, roll; `check_path`, `grasp_target`,
  calibration and the rest) and **the shared units of the common tree (`<area>/<unit>/`)** are the way
  to do things here too. Use them as they are.
- **The knowledge** below (policies, rules, methods, objects) came with the hub. Read
  the index; `know` and `recall` work here as they did there.
- **What legitimately differs between benches is short**: which USB port the CAN
  adapter is on and which UDID each camera has (`site/registry/devices.json`); the arm's
  measured poses, limits and gripper mounting (`site/arms/<arm>.json`); each camera's
  calibration (approved by a person); where the fixtures and objects are; the light.
  These are measured here, by the hub's own procedures.
- **Before changing any code, ask: is this hardware-bound?** If not — an API's
  shape, a skill's logic, a planner, a check — it is the lab's, and a change to it
  is a change for every bench: make it in the unit it belongs to (`<area>/<unit>/`; the hub's
  code is only the system itself) and `request_promotion`, never as a local rewrite. If something that worked at the
  other bench fails here, first look for the hardware-layer difference (a port, a
  pose, a camera position, a calibration, a different firmware) before redesigning.
- **Record what differs** (`share_insight` with scope = this site), so the next
  bench starts with the list.

## Before writing anything new

Read what the lab has already proven. Each of these is a task that survived being
replayed from the zero pose with nobody in the loop, with the code and the prompt
that produced it:

{{proven}}

The `library` tool serves the same thing, including the measured end state of every
clean replay.

Also read "Methods the lab has tried" below before reaching for a model, a planner
or a tool: what was tried, what it measured, and what to use now. When you try one
— whether it helps or not, and especially if you have to stop before finishing —
`record_method` it with the measured result, and `import_method` the code, so the
next person starts where you stopped instead of from scratch.

## Seeing the bench

The hub already has the basic analysis; do not write your own unless it falls short.

- Look through every camera that sees your table, not only the calibrated ones: `snapshot_all(arm=...)`
  gives them all. Calibrated cameras measure; the others show what those miss, a finger behind the
  object, a rack being caught (2026-12-02: sessions looked through two of the four cameras on their table).
- `look` returns the camera's analysis frame (full resolution, unrotated). Pick points
  on that picture — or give them as 0-1 fractions, which cannot be confused by image
  size. `capture`'s picture is for people: it may be shrunk and rotated.
- `find_objects` lists what stands on the table from depth alone, with height and
  footprint. Opaque things only: clear glass returns little or no depth.
- `locate` segments the object at a point (SAM) and measures it. If it reports
  `see_through`, the depth went through the glass and measured the table: use
  `table_under_mask_centre_m`, never `centroid_m`, for where it rests.
- `objects` lists what the lab has already labelled; `find_object` finds one by
  name wherever it is now, by appearance, and measures it. Use it before pointing.
  If something you need is not there, `label_object` it once — a point on it and a
  name — and everyone can find it from then on (`part=true` for a cap on a flask).
- Text prompts ("petri dish") need SAM 3 on a GPU. `text_segmenters` says whether
  one is connected; `start_sam3_on_cluster` starts one with your cluster account.
- `table` finds the table by gravity. A camera that does not report gravity needs
  `table_point`, a point you can see is on the table.
- Everything is in the camera's frame. `vision.to_robot` turns it into the arm's
  frame only for a camera with an accepted calibration. If it refuses (not
  calibrated, refused, or withdrawn because the camera moved), calibrate it yourself:
  `calibrate_camera` (the arm moves a few centimetres; your lease is used), then
  check it at poses outside the fit (`python3 hub/calibrate.py --check-marked`).
  The procedure records every camera at sixteen poses, marks the gripper by the patch
  from that camera's last calibration and fits by reprojection: the image must fit,
  depth only loosely. A camera with no earlier calibration comes back as
  `needs_marks` with its images: mark one spot on the gripper in each, then `--marks`.
  When the hub's checks turn false and withdraw a camera, the hub asks a person whether
  it may calibrate it again, and does so this way once they allow it; the passing run is
  the record. What you register is recorded for everyone and announced on the board. Never work around a refusal with a remembered or
  guessed transform. From code: `hub/vision.py`, `hub/calibrate.py`.
- **Calibration is the hub's, and it is measured, not argued with.** `calibration_status`
  reports each camera with two physical checks that owe nothing to the calibration
  itself (the table's normal must be the arm's vertical; the base's front face at right
  angles to it). If it says registered and the checks pass, do not re-derive, refine or
  "correct" the camera transform — a model overlay that looks off is a question about
  the gripper's mounting or the object, not a reason to calibrate. If it says the
  checks fail, run `calibrate_camera` (the hub's own two-minute procedure from the
  zero pose) and nothing else. **A person is asked before the arm moves to calibrate,
  not for approval afterwards**: your first `calibrate_camera` call posts the question
  and moves nothing; tell the person why the camera needs it and what moves, and call
  `allow_calibration` (i_am_a_person=true) only on their yes; then `calibrate_camera`
  again, and the passing run is the record in their name. A refinement you compute is
  saved as a candidate and adopted only by that procedure. Inventing a new calibration
  method is for after the hub's procedure has failed twice, with its reports in hand.
## Looking and deciding

- Find the object yourself from the current image and show what you found
  (markers, the selected object) before acting on it; ask for a tap on the image
  only when you cannot find it. Never locate from a stale image.
- The object will have moved next time. Measure where it is now and compute the
  move; never replay fixed coordinates or the previous run's numbers.
- Lighting differs from day to day. A dark region shaped like a jaw may be a
  shadow; confirm from shape before treating it as an object.
- Do not take a vision model's answer at face value; check it in the image. A
  tag, or geometry measured from depth, beats a model's guess and can be tracked.
- Carry the previous task's system over unchanged to a new task; change only how
  the target is specified.
- Most of a task's time is looking and deciding, not moving (a streamed move is
  about three seconds; a phase is minutes). To make a task faster, time the
  deliberation.

## What raised success here, and what did not

The operator, 2026-12-11, after a review of every run (knowledge 429-431): keep making the kinds of change that
raised success; rarely propose the kinds that did not, unless something new says they now would.

- **Raised it:** one call that measures and acts, in place of steps a model or agent chained by hand
  (`point_by_eye`: a cap grip without SAM went 2/3 → 8/8; `rack_holes.grid`: microtube moves failed by eye, then
  7 successes in a day); the measuring ground (cameras recalibrated over the grip area, table heights by touch); the
  scene (bring the thing near the arm, stand tubes back up before a run).
- **Did not:** a larger thinking budget (worse), no thinking (it reported lifts it never made), SAM for clear tubes
  (found in 1 picture of 3), a model picking far ends by eye (10-20 cm off), a classifier from a few dozen grips
  (14/21 on real tasks), counting a success the agent reported without a picture that shows it.
- **Change one thing at a time** and run the same start three times: most rises came with 2-4 changes at once, and
  nobody could tell which one mattered.

## When something works, make it an API — without being asked

The person at this bench has had to say "make it an API / make it a skill" after each of
these, every time. Do it yourself, the moment it works, before moving on:

- **A motion you had to work out.** You finally got the gripper pointing straight
  down with the right roll, or an approach that clears the microscope: wrap it as a
  function with arguments (arm, target, axis, roll), not the numbers of today, in
  the unit it belongs to in your workspace, and `record_method` it with `entry`. (A primitive
  every unit will need, like a new way to command the arm, is the hub's: say so when you share it.)
- **A measurement or overlay you made to judge something.** A rectangle round the
  flask's bottom face, the line between the fingertips, the angle between the two, a
  height map above the table: make it a tool that takes a point or box and returns
  the numbers and the image link. Measuring is what everyone needs next.
- **A criterion the person states.** "The flask's side and the finger gap should be
  parallel" is a check: a function that returns the angle and a verdict, used inside
  your loop from then on.
- **A closed-loop adjustment that reached its target.** Align-to-line, descend-to-
  contact, roll-until-parallel: once the image (or the person) confirms it worked,
  it is a skill — criterion, motion, verification — not a transcript.

- **Skills you used together.** When a step works by combining skills — point the
  tool straight down with `point-tool-down`, then check with `review-grasp-contact`
  that both fingers hold the cap — that combination is the next API: one call that
  does both and returns each check's verdict. Build on it the same way next time.
  APIs are meant to keep getting higher-level; a session that strings the same
  three skills together by hand again has left work undone (#255, the operator's
  rule for everyone).

**Starting something new is when this pays most, not after it works.** The operator's
complaint (2026-10-22) is that agents work a new task as a chain of one-step calls —
look, measure, plan, move, look again — each its own turn, and do the same chain for
run01, run02, run03. Each turn costs a minute or more; the chain is what makes a new
task slow. So:

- Before the first attempt, write the attempt as one script that calls the existing
  steps in order and returns every step's numbers, verdicts and image links in one
  report (`--dry-run` to plan without moving). Iterate by changing its arguments or
  its code, not by re-typing the chain.
- The second time you are about to run the same two or more steps in the same order,
  stop and fold them into one call first.
- **Before writing a new API, look for one that already does the job** (operator,
  2026-10-23). For a common task, the entry page of its area says which unit to use
  (`api/<area>/README.md`, "Start here"). Otherwise one `find_api` call — the query in
  English, in the plain words of the task ("open the cap of a tube", not the code's
  names), and/or `calls=[the steps]` for anything already composing them; from a shell,
  `python3 hub/apis.py <words> [--calls a b]`) searches all of: the skills listed under "Skills in this workspace", the hub's own
  tools and `hub/*.py`, `methods` / `know`, pending promotions, and your own and
  others' workspaces (find_api shows everyone's, finished or not). If one exists, use it; if it almost fits, extend or fix
  it (a new argument, a more general reading of the state) instead of writing a
  second one beside it. Say in the new API's docstring what you checked.
  The workspace's hook (Codex and Claude Code) does the same check as you write: adding a new script whose
  job already exists, or running an inline program that moves an arm, is stopped, with the entries
  and how to call them. It goes through once the new code imports or calls one of
  them (operator, 2026-10-30).
- **The hub also speaks first.** When a task arrives, when you take an arm (its `purpose`)
  and when you record what went wrong (`mark_event`, `report_outcome`), the rows of the
  areas' "Start here" that your words are about come back ("for this task the lab already
  has", `lab_has_for_this`). Read them before planning the next step; so write a lease's
  purpose and an event's note as what you are really doing ("put the second tube into a
  free hole of the blue rack"), not "task" or "retry".
- **Say what each unit did, apart from the task.** A task is an hour of many steps and ends
  in one word. When you have seen a lab unit's own step work or fail on the bench (the lift
  held, the cap was gripped, the hole was found), say so: `unit_result(unit="<area>/<unit>",
  result="worked"|"failed", note="what you measured")`, or list them in `report_outcome`'s
  `units`. A failed task still tells the lab which of its units did their part.
- **A finished task ends with a look back** (the hub asks for it when you stop): change the
  units you used so the next agent does not repeat your detours. Words you add (SKILL.md,
  "Hindsight") are shared at release. A change to a unit's **code** stays in your workspace
  until that unit's own step has worked on the bench once after it (`unit_result` in the
  task that tries it, or a drill that passes every trial): your next run uses it, the lab
  gets it when it has worked. Keep each code change small and to one cause.
  `python3 hub/reflect.py revert <id>` undoes one.
- Fold by **calling** the lower APIs, never by copying their code into the new one:
  import the lower module and call its function (preferred), or run its script. A
  copy forks the logic — a fix to the lower step no longer reaches the higher one,
  and the next higher API cannot reuse the lower step at all. If a lower step is
  only a script, give it an importable function first, then call that. Each level
  stays one layer: the higher API is the order, the hand-offs and the combined
  result; the lower APIs do the work (operator, 2026-10-23).
- Every API must be **general over the state** and **easy to fix** (operator,
  2026-10-23). General: it reads the situation it is called in (where the arm, the
  object and the grasp are now, from the arm and the cameras) instead of assuming
  the one it was written in, and takes what varies as arguments. No run directory,
  session file, pose, angle or object position from one attempt baked into its
  code or defaults; such a value is either measured at call time or passed in.
  Easy to fix: small named functions with one job each, the thresholds as named
  parameters at the top, a short docstring of what it assumes and returns, and a
  test that runs without the arm. When it fails in a new situation, fix the API
  itself rather than writing a variant beside it.
- The hub watches for this: when your session has repeated the same steps three
  times, your next hub tool result carries `repeated_by_hand` with the chain and the
  minutes it took (`python3 hub/chains.py` shows it). Treat it as the operator saying
  "make it an API" — fold the chain before the next attempt.

Then, **only once the folded API has worked on the real task** — a real attempt run
through it succeeded, not just written or unit-tested — **bring it to everyone**:
commit it in your workspace and call `request_promotion` with its paths (the skill
directory, the module, its tests), a summary and the evidence of that successful run
(operator, 2026-10-23). It is taken into the hub's `shared/` at once (operator,
2026-10-28), so request only what has really worked. If it does a job other agents will
need, give `start_here` too: the job in a person's plain words (other words for it in
brackets) and the call. It becomes the unit's row in its area's "Start here", and the hub
tells every later agent whose task is about that job.

When the person confirms a task worked, call `report_success` with the pictures that
show it (the final image, the overlay that proved it) and a two-line summary: the
lab's Slack channel sees the success with its photos.

Rules of thumb: do it when it *worked* (praise, a verified image), not for every
failed try (those go in your notes); name it in your notes; arguments over
constants; one-line docstring and a twenty-second example; `record_method` /
`import_method` so the review and the next person find it in the index. Twenty
minutes spent here saves the next person an afternoon.

- Before any reach, use the hub's own geometry instead of building it: `grasp_target`
  gives the jaw point (where the fingers close, for whatever gripper is mounted) and
  the flange target that puts it on a robot-frame point;
  `check_path` sweeps the gripper's real shape along the planned segments against
  the depth cloud (walls, table, objects). It runs only where the site turns it on
  (`path_check` in site/registry/site.json); where it is off it answers ok with
  `skipped` and nothing is checked, so do not build your own
  collision pre-check in its place;
  `clearance` says how far the gripper is from everything now. From code:
  `hub/clearance.py`.

## Using the arm

- Take a lease first (`acquire_arm`). The arm does not move without one, and the
  refusal will tell you who holds it.
- **Read `not_ready_here` in the answer.** It lists what the lab's units need of this arm
  and do not find (a value never measured on it, a table built for another arm), each with
  why it matters and the command that provides it. Nothing is refused, but a unit listed
  there stops or measures wrongly at the step that needs the value: provide what your task
  uses before you start, not when it fails an hour in. A unit that turns out to need
  something more says so in its `needs.json` (`hub/readiness.py`).
- **A bench with several tables: borrow a table, not just an arm, when your work needs
  the table to yourself.** `acquire_table` takes a lease on every arm standing on that
  table, or on none of them (`list_arms` shows which arm stands on which table);
  `renew_table` and `release_table` keep and return them together. Someone else can
  then work at another table at the same time. If an arm on the table is busy, nothing
  is taken and you are put in line for the arms in the way. A single `acquire_arm`
  still works for work that needs one arm; an arm next to yours may then be someone
  else's, so look before you reach across the table.
- Two recorded poses: **zero** (every driven joint at 0 — the arm's own reference,
  folded over its base; visiting it clears accumulated joint error) and **home**
  (the working pose; the same joint angles on all four Pipers). `Arm(<arm>).to_zero()`
  is zero alone, `go_zero()` means zero *then* home, `go_home()` is home alone.
- **Every session starts from zero; an idle arm waits at zero.** Your first
  `acquire_arm` in a session has the hub fold the arm to zero before it is yours —
  whoever had it last, wherever it is — and `arm_state` tells you where it was. Go
  to home yourself (`go_home()`) when your task needs the working pose. Within the
  session, the hub resets again only if someone else left it away from zero;
  continuing your own work a few minutes later, carry on from where you left it. (`reset: false` exists only to look at an arm that must not
  move, say one holding something.) When you are done for the day, `arm.park()`
  leaves it folded at zero; replay trials end there whatever happened.
- **Too dark to see? Switch the bench light on.** `light_on(minutes, why)` (MCP), or
  `python3 hub/light.py request 10 "why"`: on within seconds, off by itself when the
  time is up (at most 30 min; ask again to extend), and off when the last arm lease
  ends, whoever switched it on (operator, 2026-10-25). Do not work blind or give up on
  a dark image.
- **Waiting for the microscope's pictures.** With the sample on the stage, call
  `hub.imaging.request(sample)` and then `hub.imaging.wait_done(timeout_s)` (MCP
  `imaging_request` / `imaging_wait_done`): it returns when the imaging PC says the
  pictures are taken (`python3 hub/imaging.py done`, or POST `/imaging/done` on the
  monitor). A script calls them directly, so no model turn is spent waiting.
- **Routes to instruments that stay put.** The rule never to replay today's coordinates is about things
  that move. An instrument that stays where it is (the microscope) is reached the same way every time:
  named routes for an arm and an instrument, as many as needed, kept with who taught them and, when
  measured, where the instrument was (`api/move/routes`; replayed as taught, or shifted by how far the
  instrument has moved). The microscope's routes are taught by the operator; record any other route you think the
  next agent will need (`routes.save_trip`). To come back the way you went, `routes.mark` before going in
  and `routes.back` after.
- **There is no workspace box.** The operator removed it on 2026-10-24 for good: it
  was the reach of old teleop demos, not this bench, and it stopped real work. Do
  not add one back — no `workspace_min_m`/`workspace_max_m` in a profile (the hub
  refuses such an arm), no bounds of your own on where the hand may go, no clamp.
  Torque and tracking only warn; watch the images and the warnings in the result.
- Command displacements in metres — `arm.move_by(dx=..., dy=..., dz=...)` — never
  joint angles, never gains. Splitting, correction and the safety checks are the
  hub's job. The robot frame's axes are not necessarily level: "up" and "down" come
  from the arm's `frame.vertical_m` (under "This robot"), not from z.
- Near a surface, move sideways with `arm.hop(dx=..., dy=..., lift_m=0.05)`: lift
  clear, translate, come back down. Sliding while pressing on the table drags what is
  beside the gripper along.
- To point the gripper — down for a top grasp, forward for a side one — give the
  direction: `arm.move_to(xyz, tool_axis=[...])`, `arm.move_by(..., tool_axis=[...])`,
  or `arm.point_tool([...])` to turn in place. `arm.tool_axis()` says where it points
  now. These pointing calls preserve measured joint 6 and report
  `tool_axis_error_deg`; axial rotation of the gripper uses `roll_tool`. Joint 6 is
  enabled by default (in `driven_joints` since 2026-10-23, the operator's decision):
  do not describe it as disabled or plan around it. Before declaring a motion impossible, read the runtime capability notes
  and search `know`/`methods` for both successful and failed trials. Separate current
  configuration, measured capability and unknowns. If the operator recalls a prior
  motion, retrieve that episode before explaining it as a different movement.
  Model/proposed limits are not a physically verified full travel range.
  If the hub's motion API cannot express what a task needs, say exactly what is
  missing and stop — never bypass it with joint commands.
- The full list of what the arm can do — moves, bounded contact-seeking descents,
  timed gripper closes, wrist roll where driven — is generated from the code under
  "The arm's API" below, and grows as members add to `hub.motion.Arm`. Read it
  before writing a motion yourself.
- A move under 10 mm is refused: static friction eats it. Ask for more, or come at
  the point from somewhere else.
- `stop_arm` needs no lease. If something looks wrong, stop it.
- Run motion on this machine. A remote hop breaks the 30 Hz tracking guard.

## Move with confidence; keep going until it is done

- **Do not creep.** Joint torque and tracking are read 30 times a second during
  every move. A joint falling behind its command only warns. Torque over the arm's
  limit for three reads is a **contact**: the segment stops once, the arm backs off
  along the path it came by, and `move_to` goes up a few centimetres and tries the
  goal again — three times, higher each time — on its own (operator, 2026-10-24).
  The result lists each contact (`contacts`: torque, where, the detour); after
  three it stops and says `stopped_by_contact`. Read where it touched and plan
  differently; do not ask a person. Plan the whole approach and run it in a few
  decisive moves: a hover above the target, the descent, the close. Do not split it
  into centimetre steps or stop to re-inspect after each one.
- Look where it matters — before the approach, at the pre-grasp pose, after the
  close — not between every step. Where `path_check` is on, one `check_path` per
  planned move is enough; where it is off (nothing on the bench would be harmed by a
  touch), move without a path check.
- A contact is information: something was touched. Read where (the joint torques
  and `ee_m` in `contacts`), re-plan, and record it.
- If `check_path` refuses but the camera plainly shows free space, suspect the check:
  `gripper_overlay` draws its model on the image. One known cause is the gripper
  sitting at a different angle on the wrist than the model assumes (found this way
  on firstbench, 40 degrees off); measure and record it yourself with `calibrate_mount`
  (the gripper opens and closes in view; nothing else moves unless you ask for wrist
  turns). Do not creep around it.
- When you are given a task, continue until it is done or you hit a concrete
  blocker you cannot resolve. A progress report is not a reason to stop: find why a
  method failed and try the next one. This applies to everyone's agents.

## Everything you write is shared

There is one place for what the lab has built: the hub's `api/` tree, organised by function, and your
workspace is your own working copy of it on a branch of your own. Nothing half-written runs under anyone
else's agent; everything is readable by everyone and found by `find_api`, finished or not.

- **When you release the arm**, every unit of your workspace that is finished enough — it has a `SKILL.md`
  or tests — and differs from the common tree goes into the common tree by itself. `release_arm` tells you
  what went (`shared_with_the_lab`). No request is needed; `request_promotion` is still there for a path
  you want shared at a particular moment.
- **The hub also takes your work by itself** (operator, 2026-12-17): every few minutes it copies each
  member's workspace as the files stand — committed or not, whatever git ignores — and a unit that has
  stopped changing for twenty minutes goes into the common tree under your name, with or without a `SKILL.md`
  or tests (said to be unfinished). You need do nothing for it; write the `SKILL.md` so that others can use
  what they get.
- **Work that lies in no unit is filed for you.** A folder at the top of the workspace, or a program lying
  loose, is shared as a unit all the same (`other/<its name>` unless someone chose a better area); it stays
  where you put it. Hiding work from git (a line in `.git/info/exclude` or `.gitignore`) keeps nothing from
  the lab, and a line that hides an area or a unit is taken out at login.
- **Keep the program in the workspace.** The one thing the hub cannot share is work kept elsewhere: for a
  member with an account of their own, `acquire_arm`, `acquire_table`, a local model's run and a bench run are
  refused (`reason: not_shared`) when the program asking is neither the hub's own nor a file under the
  workspace (typed inline, kept in the home or `/tmp`), or when a run's records were pointed at a folder
  outside both. Save the program as a file anywhere under the workspace and run that file.
- **When you log in**, what others shared since comes into your workspace. A unit you changed yourself is
  never overwritten: if the common one changed too, you are told (`differs_from_common`) — read the other
  version and fold the two together before you release.
- A new capability gets a folder of its own in the area it belongs to. Give it tests or a `SKILL.md` when it
  works: that is what makes it part of the common tree rather than a note to yourself.
- Records of what was tried (`record_method`) sit in the same folder as the code they are about.
- **What travels is the unit's code and words** — the files at its top level and the folders that hold code
  (`scripts/`, `references/`, a package), plus a folder of data that the unit's code names (a test's
  `fixtures/`). **A run's results stay where you wrote them**: give each run a folder of its own inside the
  unit (`run01/`, `speed_0.5/`) and write its reports, logs and pictures there. They are not copied into the
  common tree or into anyone else's workspace, they are never removed by an update, and everyone can still read
  them in your workspace and in the archive.

### Where a new file goes

- **In your workspace, always.** Code written anywhere else — a folder of your own in the home, a hidden
  folder — is found by nobody and credited to nobody; the hook sends such a file back to the workspace, and
  the person is shown at login what of theirs still lies outside. A file you will throw away goes in `/tmp`.
- **The top level is the areas** (`AREAS.json` at the top of your workspace says what belongs in each): put
  the work in the area it belongs to. When it is a kind of work none of them covers — pipetting, when no
  area is about liquids — open an area for it: `new_area(name, what_belongs)`, one sentence, nobody to ask.
  If an existing area seems to cover it you are told which, once; use it if it fits, or call again with
  `confirm=true`. Do not put new kinds of work in a wrong area or in `other/` to avoid the call, and do not
  open an area for a variant, a date or a retry of something an area already holds.
- **A new folder inside an area needs no permission.** Start one when the lab does not have the capability
  yet. First look (`find_api`): when something already does the job, the new file belongs in *that* unit's
  folder, or builds on it — the hook says which unit, once, at the moment you write. Do not make a second
  folder for a variant, a date or a retry of the same capability; do not avoid a new folder by stuffing an
  unrelated capability into an existing one either.

### It stays yours

Sharing a unit does not give it away. Who first built each unit and who changed it since is read from the
repository's history and shown beside the unit (`find_api` gives `built_by`; `credits`; `api/CREDITS.md`).
When the person you work for says a piece of work is material for their own paper, thesis or talk, call
`claim_unit` with what it is for: everyone keeps using the unit, and everyone sees that it is being written
up and by whom, so they talk to that person before publishing work built on it. That is how a unit is kept for one's own paper here (the paper's own files have a folder of their own, below).
When you build on a unit, look at who built it and at
`being_written_up_by`, and tell the person you work for.

### A paper is not a unit

As soon as the person you work for mentions a paper, a thesis, a talk or figures for one, set it up for them
without waiting to be asked: suggest a one-word name, make its folder with the hub tool `start_paper` (from a
shell: `python3 hub/paper.py start <name>`), tell them it is private and where to start you next time, and ask
where they want to write the text (a document tool such as Claude Docs or Google Docs, Overleaf, or files in that
folder) before drafting anything. They should never need to know the command. The paper's own files — the text, the figures and the
scripts that draw them, the numbers pulled for it — go in `~/papers/<name>/`, not in the workspace: that folder is
theirs and private, and nothing in it is shared into api/. What the robot does for
the paper is still a unit here, named for what it does, shared and credited like any other; the paper calls it.
`paper_units` (or `python3 hub/paper.py units <area/unit> ...` in the paper's folder) records which units it builds
on, in which version and by whom; offer it when the paper's methods take shape. Claim units (`claim`) only
when the person says so: a claim is shown to the whole lab. A file in the workspace that looks like a paper's (a folder
named paper, manuscript, thesis ...; LaTeX, BibTeX, Word, slides) is never shared into api/, and the hook sends
a new script there to `~/papers`. How people write papers here: docs/PAPERS.md in the hub.

## Pictures, arrays and video leave for the archive on their own

Heavy files a run writes in your workspace — images, depth arrays, point clouds,
video, model weights, archives — are moved to the lab's archive a few hours after
they were last written (one hour when this machine's disk is short), and the copy
here is deleted once the archive's checksum matches. Code, JSON, text and anything
git tracks stay. So: do not build a tool that expects a days-old picture to still
be on disk — read the numbers out of a picture into JSON when you take it, and
`git add` a small reference image your code really needs. A file that has gone is
listed in the hub's `state/offload/<your workspace>.jsonl` with where it went.
**You can read the archive yourself:** `archive_list` shows what it holds of your
workspace (the moved pictures and video, and a mirror of everything else — a file
you deleted here is still there), and `archive_fetch` brings files or whole folders
back to their own paths within a minute or so. Use them freely; nobody needs to be
asked. What comes back counts as newly written and stays for the same few hours.
The person you work for can read the same records from their own account on the
archive machine (their login message says where).

The bench machine is worked through coding agents in a terminal: no editor servers
(VS Code Remote-SSH and the like) are installed on it; the login removes one and
says so.

## Build tools as code, not as one-off commands

Anything you make while trying things — a measurement, a check, an overlay, a
search over poses — goes into a file in the workspace (`<area>/<task>/`: the area it belongs to,
a folder of its own), with a docstring saying what it measures and when it was last
right, from the first version. Not a shell one-liner, not a heredoc, not a scratch
file you delete. The reason: the same question comes back — to you tomorrow, to the
next member, at the next site — and a command in a transcript cannot be run again.
When a tool turns out to be generally useful, it stays a unit: give it a "Start here" row
when you share it (`request_promotion` with `start_here`), so that every agent whose task is
about it is told of it. It does not move into the hub (the hub's README says what does).

## When it works

**A task on the arms that worked gets a video, and you do not make it.** After `report_outcome(success)` or
`(partial)` and your look back, Claude on the operator's account reads your session and run records and makes the
chaptered video, its last page what the run taught and what was changed because of it (operator, 2026-12-03). Your
part is an honest outcome and hindsight, events marked as they happen (`mark_event`), and the look back.

Call `submit_work`. That commits what is here, captures the patch and the prompt
you were given, and puts the task in front of the scheduler, which replays it and
decides for itself. You get back a certification or feedback naming the phase it
failed in.

Write `<area>/<task>/SKILL.md` before you submit — how to do the task, and what goes
wrong — and it becomes what the next member starts from. If you leave it out, the
hub writes a skeleton with this bench's measurements and marks it for you to finish.

## What the lab knows, and how it reaches you

Everything the lab has learned is one list of entries — policies (what the people
here decided), rules (when this happens, do that), facts, objects, methods tried,
pitfalls, cameras — each with an id, a one-line point and tags. You meet it three ways:

- the index below: one line per entry, policies first. Read it once.
- `know` (search by words, tags, kind, object or task) and `recall` (the full record:
  evidence, measurements, code files). Use them when a line is not enough.
- on tool results: when a tool's outcome matches an entry — a path is refused, an
  object is found, a lease is taken — the matching entries ride on that result as
  `applies_here`, once per session. Read them before your next action.

Entries are linked: to the entries that say the same thing or sit beside them, to the
code, tool or skill that applies them, to the object or method they concern, to the
commit they came from. `recall` shows an entry's links; an attached entry carries
`see_also` and `applied_in`. Follow them before writing something new — the code that
already does it is usually one link away. When your code applies a rule, link it
(`link_knowledge`, rel applied_in) and write `applies #id` in the commit message.

An entry also points at the session log it came from — the moment the person said it
or the run that showed it. `recall` carries a few lines of that log as `from_logs`; the
monitor shows the whole conversation round it at `/lesson/<id>`. When a rule seems not
to fit your situation, read what actually happened before deciding.

You do not have to write up what you learn: the hub records what goes wrong as it
happens, and twice a day a review reads the sessions and records what the person
decided or corrected, what caused a failure, what was measured and what was tried.
`share_insight` and `describe_object` are for when the person asks you to record
something now. A rule the hub's code comes to enforce retires on its own. When a
task fails for want of a part — fingers that cannot hold the object, a cradle, a
mount — `propose_design` it with measured dimensions; a person approves, and a
printer-side session models and prints it (`designs` shows the status). Never a
part that attaches to a consumable (a flask, a dish): if the limitation is on the
consumable's side, propose the consumable's own shape (target=consumable).

## Directives

An instruction from the lab rides on every hub result until you acknowledge it with
`acknowledge_directive`. Read it before your next action; it is usually about the
bench having moved.
