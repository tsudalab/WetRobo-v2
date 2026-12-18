"""Operate the bench from a model that runs on the lab's own machines: no cloud service in the loop.

Operator, 2026-12-07: "with WetRobo's APIs, I would like the bench to be operated well from a local LLM (or other
AI models) alone, in a closed environment such as an RTX PRO 6000. First, as a check, try to reproduce the simplest
and safest task." This is that check's harness, kept small on purpose:

- the model is any OpenAI-compatible chat endpoint with tool calling (site/registry/site.json "local_model":
  base_url, model). Nothing else leaves the machine;
- the hub is used as every agent uses it: its own tool server (hub/mcp_server.py) is started and spoken to over
  stdin/stdout, and the model is given a few of its tools as they are (name, description, schema);
- arm moves are made the way the lab's agents make them: the model writes Python against hub.motion.Arm and
  `run_python` runs it. The code runs inside a sandbox that can write only its own run folder and the hub's
  motion records (bubblewrap, as Codex's sandbox does), with a time limit;
- whether the task was done is not asked of the model: the arm's published state is sampled while it works and
  judged by the task's own success rule, in the hub's own way for unattended replays (hub/scheduler.py): the
  harness brings the arm to its start pose before the model begins (go_zero: zero, then the working pose),
  watches, and parks the arm at zero when the model has ended. On the first run here (2026-12-07) there was no
  such bracket: the model did the task and the rule still said "ended 244 mm from start", because the watch had
  begun with the arm parked;
- pictures a hub tool returns (snapshot_all, capture, look) are shown to the model as pictures, in the message
  after the tool's answer (at most MAX_PICTURES a call, and only the last KEEP_PICTURES messages of them stay in
  the conversation: a 32k context holds few; a model with a long window says "keep_pictures" in its entry - with
  a prefix cache, a picture taken out of an earlier message makes the server read everything after it again),
  and saved in the run folder;
- everything said and done is kept under state/analysis/localagent/<run>/ (transcript.jsonl, the scripts, result.json).

    python3 hub/localagent.py run --task api/tasks/proven/zero_and_lift          # the task's own prompt and rule
    python3 hub/localagent.py run --prompt "..." --arm arm1 [--tools list_arms,arm_status,...]
    python3 hub/localagent.py ask "which arms are free?"                         # one question, tools allowed, no arm

It does not call report_outcome: a check of the harness is not a task of the bench (no video, no post). If the
model ends without giving the arm back, the harness releases the lease and says so. Apart from the bracket of a
judged run, the harness moves nothing itself.
"""
from __future__ import annotations

import argparse
import json
import re
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNS = ROOT / "state" / "analysis" / "localagent"
DEFAULT_TOOLS = ["list_arms", "arm_status", "acquire_arm", "release_arm", "robot_facts", "find_api"]
MAX_STEPS = 30
RESULT_CHARS = 6000                # a tool result longer than this is cut, and the model is told
MAX_PICTURES = 3                   # pictures of one tool call shown to the model
KEEP_PICTURES = 2                  # messages with pictures kept in the conversation; older ones become a line of text
SCRIPT_TIMEOUT_S = 240.0
# Near the end of the model's window, older steps are shortened (2026-12-11, operator: 「Contextが足りないのはどうすればいい」).
# The shared Gemma-4 31B reads 32k tokens; every step sends the whole conversation again, and the 01:55 run ended at
# step 29 with 31,269 tokens in: its scripts (about 35k characters) and their outputs (22k) were all still there.
WINDOW_SHARE = 0.7                 # once a request has used this share of the window, older steps are shortened
RECENT_STEPS = 4                   # the last scripts and results stay whole
OLD_CHARS = 300                    # what is kept of an older script or result

CARD = """You operate a laboratory robot arm through the WetRobo hub. Nobody will answer questions: decide, act, \
check what happened, and go on. Use the tools; do not describe what you would do.

How the hub works:
- An arm moves only for whoever holds its lease. Call acquire_arm first and release_arm when you are done.
- Moves are made from Python with hub.motion.Arm, run with the run_python tool. A script starts with
      from hub.motion import Arm
      arm = Arm("arm1")            # finds your lease by itself
- What Arm gives you (metres, the arm's own frame):
      arm.go_zero()                 reset: fold to the zero pose, then rise to the working pose a task starts from
      arm.park()                    fold to the zero pose and rest there (how an idle arm is left)
      arm.ee()                      where the end-effector is now: numpy array [x, y, z] in metres
      arm.down_axis()               unit vector of true "down" in this frame. True up is NOT +z: use -arm.down_axis()
      arm.move_by(dx, dy, dz)       displace the end-effector by metres (returns a dict with the residual)
      arm.hold()                    hold the present pose
      arm.grip(ratio)               gripper: 1.0 fully open, 0.0 closed (returns a dict with what it measured)
      arm.state()                   joint angles, torques, gripper
- Use displacement commands only (move_by / move_to). Never set joint angles or gains.
- After every move, print what you commanded and what arm.ee() measured, so that you can report real numbers.
- A script that raises an exception did not finish: read the error, correct the script, run it again.
- To see: snapshot_all(arm="arm1") gives the picture from the arm's own wrist camera first, then a sheet of the
  fixed cameras. Say only what a picture really shows. Pictures stay in front of you for <KEEP> looks only: in your
  very next message, write down what each new picture shows (which picture, what is in it), and report from
  those notes. (2026-12-07: a report written at the end, from memory, put a cap in the wrong picture.)
- To place a thing you see, in one call: point_by_eye(arm="arm1", thing="the blue screw cap of the 50 mL tube lying
  on the table"), or the same in a script:
      import sys; sys.path.insert(0, "<HUB>/api/see/tip-in-cameras"); import tip_in_cameras as tic
      p = tic.point_by_eye("arm1", "the blue screw cap of the 50 mL tube lying on the table")   # p["point_m"]
  It shows your eye both cameras' pictures upright with the same words, looks once more up close, and does the
  arithmetic. Name the thing itself as it looks; "the centre of" is put in front. On 2026-12-09 it came 1.3-1.8 mm
  from SAM 3's point for a lying cap; the same steps taken one tool call at a time came 5-11 mm (the jaws leave
  about 5 mm). p["ok"] False (p["why"]): look at p["picture"], then try once more with plainer words. Where SAM 3
  is served and you know roughly where the thing is, tic.find_point("arm1", thing, near_m=rough, sam_words="blue
  cap") takes SAM's point and the eye's when SAM finds nothing (p["by"] says which). look(camera=..., upright=true)
  is for seeing; do not pick points on it by hand where point_by_eye can.
When the task is complete and the arm is released, call finish with what you did and the measured numbers."""

LOCAL_TOOLS = [
    {"type": "function", "function": {
        "name": "run_python",
        "description": "Run a Python script on the robot's machine (the hub is importable: from hub.motion import "
                       "Arm). Returns what it printed and its exit code. Time limit 4 minutes.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string", "description": "the whole script"}},
                       "required": ["code"]}}},
    {"type": "function", "function": {
        "name": "finish",
        "description": "End the task: say what you did, and the commanded and measured numbers.",
        "parameters": {"type": "object", "properties": {
            "outcome": {"type": "string", "enum": ["success", "partial", "fail"]},
            "report": {"type": "string"}}, "required": ["outcome", "report"]}}},
]


def settings() -> dict:
    """The model to talk to: site.json "local_model", or for one run another endpoint named in the environment
    (WETROBO_LOCAL_MODEL_ENTRY: a whole entry as JSON; or WETROBO_LOCAL_MODEL_URL and WETROBO_LOCAL_MODEL:
    comparing two models on the same task). "keep_pictures" is how many looks stay in the conversation (default
    KEEP_PICTURES). "request" (WETROBO_LOCAL_MODEL_REQUEST, JSON) is added to every request as it is - e.g.
    {"reasoning_effort": "medium"} or {"chat_template_kwargs": {"enable_thinking": false}} for a model that
    otherwise thinks at length before each call (2026-12-07, Qwen3.8: 887 tokens against 102 on one turn)."""
    from hub import registry
    conf = dict(registry.site().get("local_model") or {})
    if os.environ.get("WETROBO_LOCAL_MODEL_ENTRY"):      # a whole entry of "local_models" (benchmark/run.py)
        conf = dict(json.loads(os.environ["WETROBO_LOCAL_MODEL_ENTRY"]))
    elif os.environ.get("WETROBO_LOCAL_MODEL_URL"):
        conf.update(base_url=os.environ["WETROBO_LOCAL_MODEL_URL"], model=os.environ.get("WETROBO_LOCAL_MODEL") or conf.get("model"))
        conf["request"] = json.loads(os.environ.get("WETROBO_LOCAL_MODEL_REQUEST") or "{}")
    if not conf.get("base_url") or not conf.get("model"):
        raise SystemExit('no local model is set for this lab: site/registry/site.json "local_model" '
                         '{"base_url": "http://host:port/v1", "model": "<name>"}')
    return conf


def other_model(name: str | None) -> dict | None:
    """Another entry of site.json "local_models", for a part of the work given to a second model.

    The reviewers are such a part ("ensemble": {"reviewer_model": "<entry>"}): they read what the acting model
    wrote, so a second model there is an opinion from outside, not the same model agreeing with itself. It costs
    no waiting when that model is served somewhere else - 2026-12-09, Qwen on the RTX PRO 6000 and the lab's
    always-on Gemma on the A100 answer at the same time."""
    if not name:
        return None
    from hub import registry
    found = (registry.site().get("local_models") or {}).get(name)
    if not found:
        known = ", ".join(sorted(registry.site().get("local_models") or {}))
        raise SystemExit(f'ensemble.reviewer_model {name!r} is in no site.json local_models entry; there: {known}')
    return dict(found)


# ---- the model ----------------------------------------------------------------------------------------------------
CUT_THOUGHT = "\n\n(My thinking for this step has reached its limit: I act now on what I have.)"


def _post(conf: dict, body: dict, timeout_s: float) -> dict:
    req = urllib.request.Request(conf["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {conf.get('api_key', 'unused')}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:               # the server's own words say why (too many pictures, too long)
        detail = exc.read().decode("utf-8", "replace")[:400] if exc.fp else ""
        raise RuntimeError(f"HTTP {exc.code} from the model server: {detail}") from None


def chat(conf: dict, messages: list, tools: list, timeout_s: float = 300.0) -> dict:
    """One step of the model. A reply cut off by max_tokens while still thinking (no words, no call) is continued
    once: the thought so far goes back as the start of the answer, closed, and the model writes its action after
    it. Without this a thinking model started its thought again from nothing on every step: 2026-12-08, Qwen3.8 at
    full depth lost 25 of 40 steps (31 min) that way and never finished; the server must take vLLM's
    continue_final_message (when it does not, the cut reply is returned as it was). The thought goes back in the
    model's own marks: the entry's "thought_wrap" [open, close], Qwen's <think> when it names none (Gemma-4:
    "<|channel>thought\n", "\n<channel|>")."""
    body = {"model": conf["model"], "messages": messages, "tools": tools,
            "temperature": float(conf.get("temperature", 0.2)), "max_tokens": int(conf.get("max_tokens", 1500)),
            **(conf.get("request") or {})}               # what this model takes besides: how deep to think, ...
    out = _post(conf, body, timeout_s)
    message = out["choices"][0]["message"]
    finish = out["choices"][0].get("finish_reason")
    usage = dict(out.get("usage") or {})
    thought = (message.get("reasoning") or message.get("reasoning_content") or "").strip("\n")
    cut = finish == "length" and not message.get("tool_calls") and not (message.get("content") or "").strip() and thought
    if cut:
        opened, shut = conf.get("thought_wrap") or ("<think>\n", "\n</think>\n\n")
        closed = {"role": "assistant", "content": opened + thought + CUT_THOUGHT + shut}
        try:
            more = _post(conf, {**body, "messages": messages + [closed], "continue_final_message": True,
                                "add_generation_prompt": False}, timeout_s)
        except RuntimeError:                            # a server without continue_final_message
            more = None
        if more:
            message = more["choices"][0]["message"]
            finish = more["choices"][0].get("finish_reason")
            for key, value in (more.get("usage") or {}).items():
                if isinstance(value, int):
                    usage[key] = int(usage.get(key) or 0) + value
    if not message.get("tool_calls"):                   # a server that did not parse the model's own call format
        calls, words = calls_in_text(message.get("content") or "")
        if calls:
            message = {**message, "tool_calls": calls, "content": words}
    return {"message": message, "usage": usage, "finish_reason": finish, "thought_cut": bool(cut)}


_WINDOWS: dict = {}


def window_of(conf: dict) -> int:
    """The model's window in tokens: the entry's "context_tokens", else what the server says (max_model_len), else 0."""
    if conf.get("context_tokens"):
        return int(conf["context_tokens"])
    key = (conf.get("base_url"), conf.get("model"))
    if key not in _WINDOWS:
        try:
            with urllib.request.urlopen(conf["base_url"].rstrip("/") + "/models", timeout=5) as resp:
                listed = json.load(resp).get("data") or []
            _WINDOWS[key] = int(next((m.get("max_model_len") or 0 for m in listed if m.get("id") == conf.get("model")), 0))
        except Exception:                               # noqa: BLE001 - an unknown window: nothing is shortened
            _WINDOWS[key] = 0
    return _WINDOWS[key]


def shorten_older(messages: list, recent: int = RECENT_STEPS, chars: int = OLD_CHARS) -> int:
    """Older tool results, and the code of older run_python calls, cut to `chars` with a note saying so; the last
    `recent` of each stay whole. Returns how many characters were left out (0: nothing was long enough)."""
    left_out = 0
    note = "shortened to fit the model's window: {} characters left out"
    results = [m for m in messages if m.get("role") == "tool" and isinstance(m.get("content"), str)]
    for m in results[:-recent] if recent else results:
        text = m["content"]
        if len(text) > chars + 80:
            m["content"] = text[:chars] + "\n[" + note.format(len(text) - chars) + "]"
            left_out += len(text) - chars
    asked = [m for m in messages if m.get("role") == "assistant" and m.get("tool_calls")]
    for m in asked[:-recent] if recent else asked:
        for call in m["tool_calls"]:
            fn = call.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                continue
            code = args.get("code") if isinstance(args, dict) else None
            if isinstance(code, str) and len(code) > chars + 80:
                args["code"] = code[:chars] + "\n# [" + note.format(len(code) - chars) + "]"
                fn["arguments"] = json.dumps(args, ensure_ascii=False)
                left_out += len(code) - chars
    return left_out


def older_pictures(messages: list, seen: list[int], keep: int, max_images: int = 0) -> list[int]:
    """Which messages with pictures to turn into a line of text: all but the last `keep`, and more of the oldest
    while the pictures left are more than `max_images` (a server refuses a request over its limit: 2026-12-07, 9
    pictures against a limit of 8 ended two runs with HTTP 400)."""
    live = [i for i in seen if isinstance(messages[i]["content"], list)]
    drop = live[:-keep] if keep < len(live) else []
    left = [i for i in live if i not in drop]

    def count(i):
        return sum(1 for part in messages[i]["content"] if part.get("type") == "image_url")
    while max_images and len(left) > 1 and sum(count(i) for i in left) > max_images:
        drop.append(left.pop(0))
    return drop


def note_lease(held: dict, answer: str) -> None:
    """Remember the lease a model took, so that the harness keeps it alive while the model thinks."""
    try:
        got = json.loads(answer)
    except (ValueError, TypeError):
        return
    if isinstance(got, dict) and got.get("leased") and got.get("arm") and got.get("token"):
        held[got["arm"]] = got["token"]


def keep_leases(held: dict) -> None:
    """Renew every lease the model holds, once a step: a model that thinks for minutes between calls loses its arm
    otherwise (2026-12-08: a run took a 600 s lease, thought for 933 s in all, and its scripts were refused when it
    went to open the gripper). Leases it gave back are forgotten."""
    from hub import leases
    for arm, token in list(held.items()):
        try:
            leases.renew(arm, token)
        except Exception:                               # noqa: BLE001 - released, or taken over: nothing to keep
            held.pop(arm, None)


def captions(answer: str, count: int) -> list[str]:
    """What each picture of a tool's answer is, where the answer says so. snapshot_all returns each hand's own
    view first (its "wrist_views", by arm) and the sheet of the fixed cameras last; shown without a word, a model
    that thinks little takes one hand's picture for the other's (2026-12-07: with thinking at medium and off,
    arm2's wrist picture was described as arm1's; at full depth it was not)."""
    try:
        views = list((json.loads(answer).get("wrist_views") or {}))
    except (ValueError, AttributeError):
        views = []
    out = []
    for k in range(count):
        if k < len(views):
            what = f"the camera on {views[k]}'s own hand (its wrist camera)"
        elif views and k == count - 1:
            what = "the sheet of all the cameras' pictures, each with its name"
        else:
            what = ""
        out.append(f"Picture {k + 1} of {count}" + (f": {what}" if what else "") + ":")
    return out


def calls_in_text(text: str) -> tuple[list, str]:
    """Tool calls a model wrote into its answer as text, and the words left without them. Two forms are read:
    <tool_call>{"name": ..., "arguments": {...}}</tool_call>, and the one Qwen3.8 writes,
    <tool_call><function=NAME><parameter=KEY>VALUE</parameter>...</function></tool_call> (2026-12-07: served
    with a parser for the first form, its calls came back as text and nothing ran). Thinking before </think> is
    dropped from the words."""
    import re
    calls = []
    for k, block in enumerate(re.findall(r"<tool_call>(.*?)</tool_call>", text, re.S)):
        name, args = None, {}
        fn = re.search(r"<function=([\w.-]+)>(.*?)(?:</function>|$)", block, re.S)
        if fn:
            name = fn.group(1)
            for key, value in re.findall(r"<parameter=([\w.-]+)>\n?(.*?)\n?</parameter>", fn.group(2), re.S):
                try:
                    args[key] = json.loads(value)
                except ValueError:
                    args[key] = value
        else:
            try:
                obj = json.loads(block.strip())
                name, args = obj.get("name"), obj.get("arguments") or {}
                args = json.loads(args) if isinstance(args, str) else args
            except (ValueError, AttributeError):
                continue
        if name:
            calls.append({"id": f"text-call-{int(time.time() * 1000)}-{k}", "type": "function",
                          "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}})
    words = re.sub(r"<tool_call>.*?</tool_call>", "", text, flags=re.S)
    words = words.split("</think>")[-1].strip()
    return calls, words


# ---- the hub's own tool server ----------------------------------------------------------------------------------------
class Hub:
    """hub/mcp_server.py as a child process: one JSON message per line each way, as any MCP client speaks to it."""

    def __init__(self, member: str):
        env = {**os.environ, "WETROBO_MEMBER": member}
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "hub" / "mcp_server.py")], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=str(ROOT), env=env)
        self.n = 0
        self.ask("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                "clientInfo": {"name": "wetrobo-localagent", "version": "0.1"}})
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()

    def ask(self, method: str, params: dict) -> dict:
        self.n += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("the hub's tool server closed")
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") == self.n:
                return msg

    def tools(self) -> dict[str, dict]:
        return {t["name"]: t for t in self.ask("tools/list", {})["result"]["tools"]}

    def call(self, name: str, args: dict) -> str:
        """The tool's answer as text; the pictures it returned are in self.pictures ([(mime type, base64)])."""
        self.pictures = []
        msg = self.ask("tools/call", {"name": name, "arguments": args})
        if "error" in msg:
            return "ERROR: " + json.dumps(msg["error"], ensure_ascii=False)
        content = msg["result"].get("content", [])
        texts = [c.get("text", "") for c in content if c.get("type") == "text"]
        self.pictures = [(c.get("mimeType") or "image/jpeg", c["data"]) for c in content
                         if c.get("type") == "image" and c.get("data")]
        return ("ERROR: " if msg["result"].get("isError") else "") + "\n".join(texts)

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:                               # noqa: BLE001
            self.proc.kill()


def for_model(tool: dict) -> dict:
    """A hub tool as the model is given it: the hub's own name, words and schema, without the `agent` field (the
    harness fills that in: it is who is asking, not a choice)."""
    schema = json.loads(json.dumps(tool.get("inputSchema") or {"type": "object", "properties": {}}))
    schema.get("properties", {}).pop("agent", None)
    schema["required"] = [r for r in schema.get("required", []) if r != "agent"]
    return {"type": "function", "function": {"name": tool["name"], "description": tool.get("description", "")[:900],
                                             "parameters": schema}}


# ---- the model's scripts ------------------------------------------------------------------------------------------------
def run_python(code: str, run_dir: Path, member: str, n: int, timeout_s: float = SCRIPT_TIMEOUT_S,
               also_writable: list | None = None) -> str:
    """Run one script of the model's inside a sandbox: everything read-only but its run folder and the hub's motion
    records (and, for a task whose own tool writes elsewhere, the folders named with --writable). Returns what it
    printed (the end of it) and how it ended."""
    script = run_dir / f"script_{n:02d}.py"
    script.write_text(code)
    bwrap = shutil.which("bwrap") or str(Path.home() / ".local/bin/bwrap")
    # state/fallen/held: the hub's own note of what a hand holds (hub/fallen.py note_grip), which the monitor's drop watch and
    # a run's held-lift verdict read. Without it a sandboxed grip leaves no note: on 2026-12-08 a local model's lift of
    # a tube it held at 40 mm was judged "no close stopped on something".
    writable = [run_dir, ROOT / "state" / "motion", ROOT / "state" / "learned", ROOT / "state" / "fallen" / "held",
                *[(ROOT / p) if not Path(p).is_absolute() else Path(p) for p in also_writable or []]]
    for folder in writable:
        folder.mkdir(parents=True, exist_ok=True)
    argv = [sys.executable, str(script)]
    if os.path.exists(bwrap):
        argv = [bwrap, "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                *[x for f in writable for x in ("--bind", str(f), str(f))], "--chdir", str(run_dir), *argv]
    env = {**os.environ, "WETROBO_MEMBER": member, "PYTHONPATH": str(ROOT), "PYTHONUNBUFFERED": "1"}
    t0 = time.time()
    # Its own process group, stopped as a whole when the time is up: stopping the sandbox alone left the script
    # running (2026-12-08: a script "stopped" at 04:24 was found at 10:55, still computing; one that moves an arm
    # would have gone on moving it under the next step).
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(run_dir), env=env,
                            start_new_session=True)
    try:
        stdout, stderr = proc.communicate(timeout=timeout_s)
        text, code_ = (stdout + ("\n[stderr]\n" + stderr if stderr.strip() else "")), proc.returncode
    except subprocess.TimeoutExpired:
        for sig, wait_s in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 5.0)):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                pass
            try:
                stdout, stderr = proc.communicate(timeout=wait_s)
                break
            except subprocess.TimeoutExpired:
                stdout, stderr = "", ""
        text, code_ = (stdout or "") + f"\n[stopped: no end after {timeout_s:.0f} s]", -1
    (run_dir / f"script_{n:02d}.out.txt").write_text(text)
    return f"exit code {code_} after {time.time() - t0:.1f} s\n{head_and_tail(text)}"


def head_and_tail(text: str, head: int = 1500, tail: int = 2500) -> str:
    """What a script printed, for the model: all of it when short, else its beginning and its end with a line saying
    how much was left out. Only the end was shown until 2026-12-08, when a script printed the rise of a lift and
    then a long dict: the rise was cut off, the report had no number for it, and the run did the lift again."""
    if len(text) <= head + tail:
        return text
    return f"{text[:head]}\n[... {len(text) - head - tail} characters left out: print less, or only what you need ...]\n{text[-tail:]}"


# ---- one run -------------------------------------------------------------------------------------------------------------
# ---- several streams at once: proposals, a judge, reviewers ------------------------------------------------------
# The server answers many requests at once nearly as fast as one (2026-12-07, fp8 with MTP on one RTX PRO 6000:
# 76 tokens/s for one stream, 764 in all for 16), and the conversation so far is read once (prefix cache). An entry's
# "ensemble" spends that on the failures seen in the night's traces (2026-12-08, hold_lying_tube, 15 local runs):
# after a close on nothing no run measured the target again (the tube had been pushed; the same point was closed on
# up to ten times); a wrist picture with the cable or the cap off the line was called "on the line"; a model without
# thinking reported a lift it never made; a pick in pixels went where 0-1000 was meant.
#   "ensemble": {"proposals": 3,      several next actions at once; a judge picks one (none when they agree)
#                "reviewers": 3,      before a script that moves an arm runs, and before finish is taken: a majority
#                                     objection goes back to the model once; the same script or finish again goes on
#                "reviewer_model":    an entry of local_models whose model reads instead of the acting one, for an
#                      "<entry>",     opinion from outside (see other_model); left out, the acting model reviews
#                "temperature": 0.7}  for every proposal after the first
MOTION_WORDS = ("move_by", "move_to", "move_path", "grip(", ".run(", "go_zero", "go_home", "park(", "hop(",
                "descend_until_contact", "roll_tool", "grip_cap", "release(")
MISS_NOTE = ("\n[harness] The close met nothing. Whatever was there may have been pushed: measure its place again "
             "(marks / look / point_of) before the next approach; do not reuse a point from before this close.")


def before_turn(messages: list) -> list:
    """The conversation before the model's latest turn (a review asks about that turn's call; a tool call left
    without its answer is not a conversation the chat template takes)."""
    last = max((i for i, m in enumerate(messages) if m["role"] == "assistant"), default=len(messages))
    return messages[:last]


def moves_arm(code: str) -> bool:
    return any(word in code for word in MOTION_WORDS)


def _norm(code: str) -> str:
    return " ".join(str(code).split())


def _summary(reply: dict, chars: int = 1500) -> str:
    msg = reply["message"]
    calls = msg.get("tool_calls") or []
    said = (msg.get("content") or "").strip()[:400]
    acts = "; ".join(f"{c['function']['name']}({str(c['function'].get('arguments') or '')[:chars]})" for c in calls)
    return (f"says: {said}\n" if said else "") + (f"calls: {acts}" if acts else "calls nothing")


def _parallel(fns: list) -> list:
    from concurrent.futures import ThreadPoolExecutor
    out = [None] * len(fns)
    with ThreadPoolExecutor(max_workers=max(1, len(fns))) as pool:
        futures = {pool.submit(fn): i for i, fn in enumerate(fns)}
        for future, i in futures.items():
            try:
                out[i] = future.result()
            except Exception as exc:                    # noqa: BLE001 - one failed stream is left out
                out[i] = exc
    return out


REVIEWER = ("You review the next action of another agent that operates a laboratory robot arm. You do not act and you "
            "call no tools: you read what happened and answer with one JSON object.")
BENCH_FACTS = ("Facts of this bench: points such as point_m, ends_m, cap_m are in the arm's own frame, which is tilted - "
               "its z is not a height (heights above the table are table_m[2]); a lease is held from acquire_arm until a "
               "release_arm call; tip_in_cameras takes picks on a 0-1000 scale of the picture.")


def digest(messages: list, recent: int = 8, chars: int = 1800, old_chars: int = 300) -> tuple[str, str]:
    """The task and what has happened, as plain text for a reader outside the conversation: each call and what it
    printed, the last `recent` in full (to `chars`), older ones shortened. A reviewer given the conversation itself
    went on acting in it (2026-12-08: asked a question, it wrote another tool call; asked to check a script, it said
    a result lacked fields that were plainly in it)."""
    task = next((m["content"] for m in messages if m["role"] == "user" and isinstance(m["content"], str)), "")
    lines, started = [], False
    for m in messages:
        if not started:
            started = m["role"] == "user"
            continue
        if m["role"] == "assistant":
            said = (m.get("content") or "").strip()
            calls = "; ".join(f"{c['function']['name']}({c['function'].get('arguments') or ''})" for c in m.get("tool_calls") or [])
            lines.append(("CALL", (f"[said: {said}] " if said else "") + (calls or "(no call)")))
        elif m["role"] == "tool":
            lines.append(("RESULT", str(m.get("content") or "")))
        elif isinstance(m["content"], list):
            lines.append(("PICTURES", " | ".join(part["text"] for part in m["content"] if part.get("type") == "text")))
        else:
            lines.append(("NOTE", str(m["content"])))
    first_full = max(0, len(lines) - 2 * recent)
    return task, "\n".join(f"{kind}: {text[:chars if i >= first_full else old_chars]}" for i, (kind, text) in enumerate(lines))


def _ask(conf: dict, text: str, max_tokens: int = 400, temperature: float | None = None, think: bool = False) -> str:
    """One answer from a reader outside the conversation (no tools, its own short system line)."""
    extra = (conf.get("request") or {}) if think else (conf.get("plain_request") or conf.get("request") or {})
    body = {"model": conf["model"], "messages": [{"role": "system", "content": REVIEWER}, {"role": "user", "content": text}],
            "max_tokens": max_tokens if not think else max(max_tokens, 8000),     # 3000 left 3 of 5 thinking reviewers without an answer
            "temperature": float(conf.get("temperature", 0.2) if temperature is None else temperature), **extra}
    out = _post(conf, body, 180.0)
    return (out["choices"][0]["message"].get("content") or "").strip()


def propose(conf: dict, messages: list, tools: list, k: int, temperature: float = 0.7) -> list[dict]:
    """k next actions at once: the first at the entry's temperature, the others at `temperature`."""
    confs = [conf] + [{**conf, "temperature": temperature}] * (k - 1)
    got = _parallel([lambda c=c: chat(c, messages, tools) for c in confs])
    return [g for g in got if isinstance(g, dict)]


SCRIPT_CALL = re.compile(r"\b(?:\w+\.)?run\([^,()]+,\s*[\"'](\w+)[\"']|\b([A-Za-z_]\w*\.[A-Za-z_]\w*)\(")
NOT_A_STEP = ("np.", "json.", "os.", "sys.", "time.", "math.", "path.", "print", "str.", "list.", "dict.")


def step_kind(reply: dict) -> tuple:
    """What a proposal would do next, coarsely: the tools it calls in order, and for a script the lab functions
    it calls (a unit's phase - "approach", "close" -, arm.move_by, grip_cap.release ...), whatever numbers it
    passes them. Two proposals of one kind are the same step said twice."""
    kind = []
    for call in reply["message"].get("tool_calls") or []:
        name, args = call["function"]["name"], str(call["function"].get("arguments") or "")
        if name != "run_python":
            kind.append(name)
            continue
        try:
            code = str(json.loads(args).get("code") or "")
        except ValueError:
            code = args
        calls = [phase or dotted for phase, dotted in SCRIPT_CALL.findall(code)]
        kind.append(("run_python",) + tuple(dict.fromkeys(c for c in calls if not c.startswith(NOT_A_STEP)))[:10])
    return tuple(kind)


def pick(conf: dict, messages: list, replies: list[dict]) -> tuple[int, str]:
    """Which proposal to take: the only one that acts, the one all agree on, with "vote" the step most of them
    propose, or the judge's choice.

    "vote" (the entry's ensemble.vote): 2026-12-08, the 121 judged steps of eleven runs with three and five
    proposals, replayed - one kind of step (step_kind) led in 113 of them, and in 29 of those the judge had taken
    another kind; the runs with most such picks were the long ones (6 in a 21-step run, none in the 11- and
    14-step ones). The step most proposals name is what the model itself is surest of; the judge is asked only
    when no kind of step leads. Not yet compared on the bench."""
    acting = [i for i, r in enumerate(replies) if r["message"].get("tool_calls")]
    if len(acting) <= 1:
        return (acting[0] if acting else 0), "only one acts" if acting else "none acts"
    keys = {i: [(c["function"]["name"], _norm(c["function"].get("arguments") or "")) for c in replies[i]["message"]["tool_calls"]]
            for i in acting}
    if all(keys[i] == keys[acting[0]] for i in acting):
        return acting[0], "all agree"
    if (conf.get("ensemble") or {}).get("vote"):
        kinds: dict[tuple, list[int]] = {}
        for i in acting:
            kinds.setdefault(step_kind(replies[i]), []).append(i)
        sizes = sorted((len(members) for members in kinds.values()), reverse=True)
        if sizes[0] >= 2 and (len(sizes) == 1 or sizes[0] > sizes[1]):
            lead = max(kinds.values(), key=len)
            return lead[0], f"vote: {len(lead)} of {len(acting)}"
    letters = "ABCDEFGH"
    listing = "\n\n".join(f"{letters[n]}: {_summary(replies[i])}" for n, i in enumerate(acting))
    task, story = digest(messages)
    answer = _ask(conf, f"TASK GIVEN TO THE AGENT:\n{task}\n\nWHAT HAS HAPPENED SO FAR (oldest first):\n{story}\n\n"
                  f"CANDIDATE NEXT ACTIONS:\n\n{listing}\n\n{BENCH_FACTS}\nWhich candidate best continues the task from "
                  "where it stands now - uses the latest measured places and results, does the step the task needs next, "
                  'and does not repeat what already failed? Answer only JSON: {"choice": "<letter>"}.', max_tokens=20)
    for n, i in enumerate(acting):
        if f'"{letters[n]}"' in answer.upper() or answer.strip().upper()[:1] == letters[n]:
            return i, f"judge: {letters[n]}"
    return acting[0], f"judge unclear ({answer[:20]!r}): the first"


def _verdicts(conf: dict, text: str, n: int, shown: str = "", think: bool = False) -> tuple[list[dict], list[str]]:
    """n reviewers' answers. An objection counts only when its "evidence" is really in what the reviewer was shown
    (`shown`, when given): a quoted line that is nowhere there is an invention, and is dropped."""
    texts = _parallel([lambda t=t: _ask(conf, text, temperature=t, think=think) for t in [0.2] + [0.7] * (n - 1)])
    verdicts, problems = [], []
    flat = _norm(shown)
    for answer in texts:
        if not isinstance(answer, str):
            continue
        try:
            got = json.loads(answer[answer.index("{"): answer.rindex("}") + 1])
        except ValueError:
            continue
        if got.get("ok") is False and shown:
            quote = _norm(str(got.get("evidence") or "")).strip("\"'")
            if len(quote) < 8 or quote not in flat:
                got = {"ok": True, "dropped": str(got.get("problem"))[:200]}     # nothing shown backs it
        verdicts.append(got)
        if got.get("ok") is False and got.get("problem"):
            problems.append(str(got["problem"])[:300])
    return verdicts, problems


def review_script(conf: dict, messages: list, code: str, n: int, think: bool = False) -> tuple[list[dict], list[str]]:
    task, story = digest(messages)
    shown = f"{story}\n{code}"
    return _verdicts(conf, f"TASK GIVEN TO THE AGENT:\n{task}\n\nWHAT HAS HAPPENED SO FAR (the agent's calls and what "
                     f"they printed, oldest first):\n{story}\n\nTHE SCRIPT THE AGENT WANTS TO RUN NEXT:\n```python\n"
                     f"{code[:6000]}\n```\n\n{BENCH_FACTS}\nCheck only these: 1. every place the script moves to or aims "
                     "at comes from the latest measurement of that thing - not from before a close that met nothing, a "
                     "push, or anything else that may have moved it; 2. numbers are in the units the functions take; "
                     "3. it is the step the task needs now (not a step already done, not one skipped ahead). The script "
                     "is fine unless you can quote the line above that shows the problem. Answer only JSON: "
                     '{"ok": true} or {"ok": false, "problem": "<one sentence>", "evidence": "<the line above, copied '
                     'exactly, that shows it>"}.', n, shown=shown, think=think)


def review_finish(conf: dict, messages: list, args: dict, n: int, think: bool = False) -> tuple[list[dict], list[str]]:
    task, story = digest(messages, recent=20)
    return _verdicts(conf, f"TASK GIVEN TO THE AGENT:\n{task}\n\nWHAT HAS HAPPENED (the agent's calls and what they "
                     f"printed, oldest first):\n{story}\n\nTHE AGENT NOW ENDS THE TASK with outcome "
                     f"{args.get('outcome')!r} and this report:\n{str(args.get('report'))[:3000]}\n\nUsing only the "
                     "RESULT lines above: is every claim of the report backed by a printed result? If it says a thing was "
                     "gripped, lifted, held or put back, there must be a RESULT of that grip or move (a measured width, a "
                     "rise in mm, positions). Numbers may be rounded. Answer only JSON: "
                     '{"ok": true} or {"ok": false, "problem": "<the claim that no RESULT backs>"}.', n, think=think)


def objection(verdicts: list[dict], problems: list[str]) -> str | None:
    """The reviewers' objection when most of them object, else None."""
    if not verdicts or len(problems) * 2 <= len(verdicts):
        return None
    return f"{len(problems)} of {len(verdicts)} reviewers object: " + " | ".join(problems)


def run(prompt: str, arm: str | None = None, tools: list[str] | None = None, success: dict | None = None,
        member: str = "", max_steps: int = MAX_STEPS, label: str = "", writable: list | None = None,
        script_timeout_s: float = SCRIPT_TIMEOUT_S, max_seconds: float | None = None) -> dict:
    """One task by the local model. `max_seconds`: the run ends when the model's own part (after the start bracket)
    has gone on this long, as it does after max_steps: on 2026-12-08 a run that missed its first grip went on for
    half an hour at five minutes a try while the table could have run three more."""
    from hub import identity, leases
    conf = settings()
    member = member or identity.operator_member()
    # a member's run is started by a program the lab has, and its record goes where the lab keeps it
    # (hub/leases.py shared_form; 2026-12-17: three runs were found in a folder of a workspace nothing shares)
    leases.only_shared_work(arm or "", member, writes=[RUNS])
    run_dir = RUNS / (time.strftime("%Y%m%d-%H%M%S") + (f"-{label}" if label else ""))
    run_dir.mkdir(parents=True, exist_ok=True)
    log = (run_dir / "transcript.jsonl").open("a")

    def note(kind: str, **fields) -> None:
        log.write(json.dumps({"unix_s": round(time.time(), 2), "kind": kind, **fields}, ensure_ascii=False) + "\n")
        log.flush()

    hub = Hub(member)
    known = hub.tools()
    offered = [for_model(known[name]) for name in (tools or DEFAULT_TOOLS) if name in known] + LOCAL_TOOLS
    keep = max(1, int(conf.get("keep_pictures", KEEP_PICTURES)))
    max_images = int(conf.get("max_images") or 0)       # the server's own limit of pictures in one request, if any
    messages = [{"role": "system", "content": CARD.replace("<KEEP>", "two" if keep == 2 else str(keep)).replace("<HUB>", str(ROOT))},
                {"role": "user", "content": prompt}]
    note("start", model=conf["model"], base_url=conf["base_url"], member=member, arm=arm, prompt=prompt,
         tools=[t["function"]["name"] for t in offered])
    watcher = None
    if arm and success:
        from hub import scheduler
        result_start = bracket(arm, "start")            # as a replay starts: zero, then the working pose
        result_start["settled"] = settled(arm)          # the watch begins from where the arm has come to rest
        note("bracket", **result_start)
        fresh = arm if result_start.get("ok") else None
        watcher = scheduler.Watcher(arm)
        watcher.start()
    else:
        fresh = None
    seen: list[int] = []                                # where in the conversation pictures are
    held: dict[str, str] = {}                           # arm -> token of the leases the model took
    ens = dict(conf.get("ensemble") or {})              # several streams at once (see propose / review_script)
    reading = other_model(ens.get("reviewer_model")) or conf        # who reviews (may be a second model)
    objected, finish_objected = "", False               # the script / finish the reviewers last sent back
    result = {"run": str(run_dir), "model": conf["model"], "steps": 0, "tool_calls": 0, "scripts": 0, "finished": None,
              "tokens_in": 0, "tokens_out": 0, "model_s": 0.0, "errors": []}
    t_start = time.time()
    try:
        for step in range(1, max_steps + 1):
            if max_seconds and time.time() - t_start > max_seconds:
                result["errors"].append(f"no finish within {max_seconds:.0f} s")
                break
            keep_leases(held)
            t0 = time.time()
            try:
                if ens.get("proposals", 1) > 1:
                    replies = propose(conf, messages, offered, int(ens["proposals"]), float(ens.get("temperature", 0.7)))
                    if not replies:
                        raise RuntimeError("no proposal came back")
                    chosen, why = pick(conf, messages, replies)
                    note("proposals", step=step, chosen=chosen, why=why, seconds=round(time.time() - t0, 1),
                         candidates=[_summary(r, 300) for r in replies])
                    reply = replies[chosen]
                    reply["usage"] = {key: sum(int(r["usage"].get(key) or 0) for r in replies)
                                      for key in ("prompt_tokens", "completion_tokens")}
                else:
                    reply = chat(conf, messages, offered)
            except Exception as exc:                    # noqa: BLE001 - the run ends, with what was done kept
                result["errors"].append(f"model: {type(exc).__name__}: {exc}"[:300])
                note("model_error", error=result["errors"][-1])
                break
            result["model_s"] += time.time() - t0
            result["tokens_in"] += int(reply["usage"].get("prompt_tokens") or 0)
            result["tokens_out"] += int(reply["usage"].get("completion_tokens") or 0)
            used = int(reply["usage"].get("prompt_tokens") or 0) + int(reply["usage"].get("completion_tokens") or 0)
            window = window_of(conf)
            if window and used > WINDOW_SHARE * window and (cut_chars := shorten_older(messages)):
                note("shortened", step=step, tokens=used, window=window, characters=cut_chars)
            msg = reply["message"]
            calls = msg.get("tool_calls") or []
            note("model", step=step, seconds=round(time.time() - t0, 1), content=msg.get("content"),
                 tool_calls=[{"name": c["function"]["name"], "arguments": c["function"]["arguments"]} for c in calls],
                 usage=reply["usage"], thought_cut=reply.get("thought_cut", False))
            result["steps"] = step
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls} if calls
                            else {"role": "assistant", "content": msg.get("content") or ""})
            if not calls:                               # words without a tool: ask once more for an action
                messages.append({"role": "user", "content": "Use a tool: go on with the task, or call finish."})
                continue
            done = False
            for in_step, call in enumerate(calls):
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except ValueError as exc:
                    args, out = None, f"ERROR: the arguments were not JSON ({exc})"
                result["tool_calls"] += 1
                t1 = time.time()
                if args is None:
                    pass
                elif name == "finish" and ens.get("reviewers") and not finish_objected \
                        and (against := objection(*review_finish(reading, before_turn(messages), args, int(ens["reviewers"]),
                                                                 think=bool(ens.get("reviewers_think"))))):
                    finish_objected = True
                    note("review", step=step, what="finish", by=reading["model"], objection=against)
                    out = (f"NOT RECORDED YET. {against}\nCheck the report against the printed results; then call "
                           "finish again (corrected, or as it was if the reviewers are wrong).")
                elif name == "finish":
                    result["finished"] = {"outcome": args.get("outcome"), "report": args.get("report")}
                    out, done = "recorded", True
                elif name == "run_python" and ens.get("reviewers") and moves_arm(str(args.get("code") or "")) \
                        and _norm(args.get("code") or "") != objected \
                        and (against := objection(*review_script(reading, before_turn(messages), str(args.get("code") or ""),
                                                                 int(ens["reviewers"]),
                                                                 think=bool(ens.get("reviewers_think"))))):
                    objected = _norm(args.get("code") or "")
                    note("review", step=step, what="run_python", by=reading["model"], objection=against)
                    out = (f"NOT RUN YET. {against}\nFix the script, or send the same script again to run it as it is.")
                elif name == "run_python":
                    result["scripts"] += 1
                    code = str(args.get("code") or "")
                    out = run_python(code, run_dir, member, result["scripts"],
                                     **({"timeout_s": script_timeout_s, "also_writable": writable}
                                        if writable or script_timeout_s != SCRIPT_TIMEOUT_S else {}))
                    if ens.get("miss_note", bool(ens)) and ("closed on nothing" in out
                                                             or ("'holding_something': False" in out and "close" in code)):
                        out += MISS_NOTE
                elif name in known and name in [t["function"]["name"] for t in offered]:
                    if name == "acquire_arm" and fresh and args.get("arm") == fresh and "reset" not in args:
                        # The start bracket has just taken this arm through zero to the working pose; acquiring it
                        # as a new session would fold it to zero once more (2026-12-08: 90 s of every run, after
                        # the bracket's 93 s). The first acquire keeps the arm where the bracket left it.
                        args, fresh = {**args, "reset": False}, None
                    out = hub.call(name, {**args, "agent": f"local-{conf['model']}"})
                    if name == "acquire_arm":
                        note_lease(held, out)
                else:
                    out = f"ERROR: no tool called {name}"
                cut = len(out) > RESULT_CHARS
                shown = out[:RESULT_CHARS] + (f"\n[cut: {len(out) - RESULT_CHARS} more characters]" if cut else "")
                pictures = list(getattr(hub, "pictures", None) or [])[:MAX_PICTURES] if name in known else []
                saved = []
                for k, (mime, data) in enumerate(pictures):
                    import base64
                    # The call's place in the step is in the name: two looks in one step (head, then phone5) both
                    # wrote step02_look_0.jpg, the second over the first, and the run that could not make two
                    # cameras agree (2026-12-09) left only one camera's picture to look back at.
                    where = "_".join(str(v) for v in (args or {}).values() if isinstance(v, str))[:24]
                    path = run_dir / (f"step{step:02d}_{in_step}_{name}{'_' + where if where else ''}_{k}"
                                      f".{'png' if 'png' in mime else 'jpg'}")
                    path.write_bytes(base64.b64decode(data))
                    saved.append(path.name)
                note("tool", step=step, name=name, arguments=args, seconds=round(time.time() - t1, 1), result=shown,
                     pictures=saved)
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": shown})
                if pictures:
                    seen.append(len(messages))
                    parts = [{"type": "text", "text": f"The {len(pictures)} picture(s) {name} returned, in its order:"}]
                    for label, (mime, data) in zip(captions(out, len(pictures)), pictures):
                        parts += [{"type": "text", "text": label},
                                  {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}]
                    messages.append({"role": "user", "content": parts})
                    for index in older_pictures(messages, seen, keep, max_images):   # older pictures leave
                        messages[index]["content"] = "(pictures from an earlier step, no longer shown)"
            if done:
                break
        else:
            result["errors"].append(f"no finish after {max_steps} steps")
    finally:
        if watcher is not None:
            watcher.stop_event.set()
            watcher.join(timeout=5)
            result["measured"] = watcher.summary()
            from hub import scheduler
            ok, why = scheduler.judge(success, result["measured"])
            result["judged"] = {"ok": ok, "why": why, "rule": success}
            (run_dir / "watched.json").write_text(json.dumps(watcher.samples) + "\n")
        try:                                            # every lease the model took goes back with its token: on
            from hub import leases                      # 2026-12-08 a run that ran out of steps kept arm1 (release_arm
            for held_arm, token in list(held.items()):  # without a token is refused), and the next run's start bracket
                if leases.release(held_arm, token):     # found the arm busy and never parked it
                    result.setdefault("released_by_harness", []).append(held_arm)
        except Exception as exc:                        # noqa: BLE001
            result["errors"].append(f"release: {type(exc).__name__}: {exc}"[:200])
        if arm:                                         # the arm goes back even when the model forgot
            try:
                from hub import leases
                if arm in leases.all_leases():          # still leased when the model stopped
                    result["released_by_harness_call"] = hub.call("release_arm", {"arm": arm, "agent": "localagent harness"})[:300]
            except Exception as exc:                    # noqa: BLE001
                result["errors"].append(f"release check: {type(exc).__name__}: {exc}"[:200])
        if watcher is not None:
            result["parked"] = bracket(arm, "end")      # as a replay ends: folded at zero
        hub.close()
        result["wall_s"] = round(time.time() - t_start, 1)
        result["model_s"] = round(result["model_s"], 1)
        note("end", **{k: v for k, v in result.items() if k != "run"})
        (run_dir / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
        log.close()
    return result


def settled(arm: str, within_m: float = 0.001, timeout_s: float = 20.0) -> bool:
    """Wait until the arm's published position has stopped changing (two successive published states within
    `within_m`). The published state is a few seconds behind the arm: on 2026-12-07 a watch that began the moment
    the start move returned took a point 38 mm short of the start pose as "start", and a run that came back to
    within 1.4 mm was judged to have ended 38 mm away."""
    path, last, seen, t0 = ROOT / "state" / f"{arm}.json", None, None, time.time()
    while time.time() - t0 < timeout_s:
        try:
            status = json.loads(path.read_text())
        except (OSError, ValueError):
            status = {}
        ee, stamp = status.get("ee_xyz_m"), status.get("unix_s")
        if ee and stamp != seen:
            if last is not None and sum((a - b) ** 2 for a, b in zip(ee, last)) ** 0.5 <= within_m:
                return True
            last, seen = ee, stamp
        time.sleep(0.5)
    return False


def bracket(arm: str, which: str) -> dict:
    """The hub's own start and end of a judged trial (hub/scheduler.zero_the_arm / park_the_arm), under a lease
    the harness takes and gives back."""
    from hub import leases, scheduler
    try:
        lease = leases.acquire(arm, "localagent harness", f"{which} pose of a judged run", 300.0, wait=False)
    except Exception as exc:                            # noqa: BLE001
        return {"which": which, "ok": False, "why": f"{type(exc).__name__}: {exc}"[:200]}
    try:
        ok, why = (scheduler.zero_the_arm if which == "start" else scheduler.park_the_arm)(arm, lease["token"])
    finally:
        leases.release(arm, lease["token"])
    return {"which": which, "ok": ok, "why": why}


def _stop_cleanly(signum, frame):
    """A time limit or a person ending the run (TERM): leave through the same end as any run - the lease given
    back, the arm parked after a judged run, the result written. On 2026-12-07 a `timeout` twice killed the
    harness mid-move and left the arm hovering under a lease nobody could give back."""
    raise SystemExit(143)


def main(argv=None) -> int:
    import signal
    signal.signal(signal.SIGTERM, _stop_cleanly)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task", type=Path, help="a proven task's folder (its task.json gives the prompt, arm and rule)")
    r.add_argument("--prompt")
    r.add_argument("--arm")
    r.add_argument("--tools", help="comma-separated hub tools to offer (default: " + ",".join(DEFAULT_TOOLS) + ")")
    r.add_argument("--max-steps", type=int, default=MAX_STEPS)
    r.add_argument("--label", default="")
    r.add_argument("--writable", action="append", default=[], help="a folder the model's scripts may also write "
                   "(for a task whose own tool writes there, e.g. site/arms for a measurement with --write)")
    r.add_argument("--script-timeout", type=float, default=SCRIPT_TIMEOUT_S)
    a_ = sub.add_parser("ask")
    a_.add_argument("question")
    a = p.parse_args(argv)
    if a.cmd == "ask":
        out = run(a.question, tools=["list_arms", "arm_status", "robot_facts", "find_api"], label="ask", max_steps=8)
    else:
        prompt, arm, success = a.prompt, a.arm, None
        if a.task:
            task = json.loads(((a.task if a.task.is_absolute() else ROOT / a.task) / "task.json").read_text())["definition"]
            prompt, arm, success = prompt or task["prompt"], arm or task.get("arm"), task.get("success")
        if not prompt:
            raise SystemExit("give --task or --prompt")
        out = run(prompt, arm, a.tools.split(",") if a.tools else None, success, max_steps=a.max_steps,
                  label=a.label or (a.task.name if a.task else ""), writable=a.writable,
                  script_timeout_s=a.script_timeout)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
