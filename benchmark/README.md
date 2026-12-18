# benchmark/ — how well does a local model work the bench?

The operator's aim (2026-12-07): the bench operated by a model that runs on the lab's own machine (an RTX PRO 6000
class card, no cloud service), and many models tried over time. This folder is the yardstick: the same tasks, any
model, counted the same way.

    python3 benchmark/run.py list
    python3 benchmark/run.py run --models gemma4-31b,qwen38-27b --tasks zero_and_lift,gripper_look --repeats 3
    python3 benchmark/run.py report --markdown

## What a run is

`hub/localagent.py` does the work: it starts the hub's own tool server, offers the model a few of its tools as they
are, runs the Python the model writes against `hub.motion.Arm` inside a sandbox, and keeps everything under
`state/analysis/localagent/<run>/`. For a task with a rule, the hub brings the arm to its start pose before the
model begins, samples the arm's published state while it works, judges that by the task's rule
(`hub/scheduler.judge`), and parks the arm afterwards. **The verdict never comes from what the model says.**
One line per run goes to `state/benchmark/results.jsonl`; `report` reads it.

## Adding a model

A model is an OpenAI-compatible chat endpoint with tool calling. Name it in `site/registry/site.json`:

    "local_models": {"<name>": {"base_url": "http://127.0.0.1:<port>/v1", "model": "<served name>", "note": "..."}}

Nothing else changes. A model that writes its tool calls into its answer as text (`<tool_call>...`) is read too.
Serve it however the lab serves models; `site.json` says how this lab reaches its own.

## How fast is the server itself

    python3 benchmark/speed.py run --models qwen38-27b-rtx6000 --label "fp8, prefix cache, mtp"
    python3 benchmark/speed.py report

Apart from any task: tokens per second for one stream and for 4, 8, 16 at once, the same long prompt read
twice (a prefix cache shows as a second read near zero), and what one agent-like turn costs as the model is
configured (a model that thinks at length before its first tool call shows here). `--label` says what was
different about the server that day; rows go to `state/benchmark/speed.jsonl`. Run it whenever the way a
model is served changes, before the task runs: a task's "model s" only means something beside it.

A model entry may carry `"request"` (fields added to every request, e.g. `{"reasoning_effort": "medium"}`)
and `"plain_request"` (what makes it answer without thinking, used for the server measurements). The same
server under two entries with different `"request"` is how thinking depths are compared on the same tasks.

## Adding a task

One file in `tasks/<name>.json`:

| key | meaning |
|---|---|
| `what` | one line for people |
| `prompt` | what the model is asked (or `task_dir`: a proven task of the lab, whose prompt, arm and rule are used) |
| `arm` | the arm it works with (none: nothing moves) |
| `tools` | the hub tools it is offered (default: lease, status, facts, find_api); `run_python` and `finish` always |
| `success` | the rule for the arm's measured state, as `hub/scheduler.judge` reads it: `ee_rose_at_least_mm`, `returned_within_mm`, `gripper_held_above`, `gripper_closed_below`, `gripper_min_between`, `rose_while_closed_at_least_mm`, `no_torque_fault` |
| `needs` | what must be true of the bench before the task is run (a person or an agent checks it) |
| `writable`, `script_timeout_s`, `max_steps` | for a task whose own tool writes somewhere or takes minutes |

Keep a task small enough that its rule can decide it, and say in `needs` what the scene must look like: a
benchmark run on a table that is not as the task expects measures the table.

## The tasks so far

| task | what it asks of the model | decided by |
|---|---|---|
| `ask_arms` | call tools and answer; nothing moves | whether it finished (read the answer) |
| `zero_and_lift` | lease, write one script (up is not +z), release | rise and return of the end-effector |
| `gripper_look` | pictures in the loop; act between looks | gripper open then closed; what it says it saw is read by a person against the saved pictures |
| `hold_tube` | grip a tube whose place is given, lift it, hold, set it down | closed on something, and rose while closed |

## What the numbers do not say

- `judged ok` is about the arm's motion, not about what the model wrote. Read the reports for the rest.
- Speed depends on how the model is served (one card or split over two, context length): compare speeds only
  between runs served alike. `hub_commit` is in every line: the harness changes too.
- One bench, one arm, a handful of repeats: differences of one run mean nothing.
