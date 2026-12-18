"""Videos of what a run achieved and of what failed in it, kept in one place and posted to Slack by outcome.

Operator, firstbench, 2026-12-02: the chaptered video made by hand for one partnerlab run (E3g, 2026-11-11) should be
made whenever a task succeeds — whoever ran it — kept where everyone finds it, and posted to Slack when it is
ready. This module gathers what a video needs and keeps the queue; hub/taskvideo.py draws it.

Operator, 2026-12-06: a run is cut into the part that worked, named as the task it achieved, and the part that
failed. A video job therefore covers a part of a run (its own window, title and outcome) and one run may give
several; a video of what worked (success, partial) is posted to the success channel, a video of what failed to the
fail channel (site.json: slack_video_channels), and the lab channel gets only the run's text summary, once the
run's videos are posted (post_run_summaries).

    python3 hub/videos.py --watch                    # the supervisor runs it
    python3 hub/videos.py --list
    python3 hub/videos.py --job job.json             # queue a job written by hand (hub/taskvideo.py's format)
    python3 hub/videos.py --post <id>                # post a drawn video that is not in Slack yet (held for a look
                                                     # with the job's "hold_post", or refused by Slack)

Where they go: state/videos/<id>/ (video.mp4, cover.png, manifest.json) and one line per video in
state/videos/index.jsonl. hub/offload.py moves the heavy files to the archive after a week (hub-state/videos/<id>/);
the index and the manifests stay here.

How a video comes about:
  * AUTO_AFTER_S after a run reported success, partial or fail (and its look back is over), Claude on the
    operator's account makes its videos (hub/videomaker.py, since 2026-12-03; until then the agent that did the
    task asked with the hub tool `make_task_video`): it reads the run's records, cuts the run into what worked and
    what failed, writes each part's title, chapters, result and last page, and the run's summary for the lab channel;
  * if that run queues nothing, a plain video is made from what the hub alone knows (the recordings, the outcomes,
    the arm's moves), with one chapter per reported outcome.
The pictures come from the recordings (hub/recorder.py: the cameras that see the leased arms, while leased), the
event clips (hub/clips.py) and any other recording folder under state/recordings. Rendering waits until the arms
the task used are free (at most WAIT_FOR_ARMS_S), because drawing a video takes processor time that the camera
brokers need while an arm moves (firstbench, 2026-12-02: an overloaded machine delayed pictures by 36 s).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
STATE = ROOT / "state"
VIDEOS = STATE / "videos"
JOBS = VIDEOS / "jobs"
RUNS = VIDEOS / "runs"             # one file per run whose text summary goes to the lab channel
INDEX = VIDEOS / "index.jsonl"
SEEN = VIDEOS / "outcomes_seen.json"
AUTO_AFTER_S = 600.0
WAIT_FOR_ARMS_S = 1800.0
SESSION_GAP_S = 1800.0            # leases further apart than this belong to different sittings
PAD_S = 20.0


def _lines(path: Path) -> list[dict]:
    out = []
    try:
        with path.open() as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def _times(frames_path: Path) -> list[float]:
    """Frame times from a .frames.json (a list, or {"unix_s": [...]}) or a .frames.jsonl (one {"unix_s"} a line)."""
    if frames_path.suffix == ".jsonl":
        return [float(d["unix_s"]) for d in _lines(frames_path) if "unix_s" in d]
    try:
        data = json.loads(frames_path.read_text())
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("unix_s") or []
    return [float(t) for t in data]


# ---- what the hub knows by itself ---------------------------------------------------------------------------------
def other_run(arms_of_it, arms: list | None) -> bool:
    """Is a record that names its arms (an outcome's session, a marked event) of another run than the one that
    used `arms`? One member's two sessions ran the two tables at once on 2026-12-08: the right table's video
    carried the left table's "the rack shifted" cross. A record that names no arm is taken as this run's."""
    named = [arms_of_it] if isinstance(arms_of_it, str) else list(arms_of_it or [])
    return bool(arms) and bool(named) and not set(named) & set(arms)


def outcome_events(start: float, end: float, member: str | None = None, arms: list | None = None) -> list[dict]:
    """Reported outcomes in [start, end], whole texts (a stamp never cuts them). An outcome reported while an agent
    looked back on its task (hub/reflect.py) is about the look back, not a task: left out. With `arms`, an outcome
    of a session that leased other arms is left out too."""
    from hub import reflect
    out = []
    for d in _lines(STATE / "outcomes.jsonl"):
        t = float(d.get("unix_s", 0))
        if start <= t <= end and (member is None or d.get("member") == member) and not other_run(d.get("arms"), arms):
            if reflect.look_back_outcome(str(d.get("member") or ""), str(d.get("task") or ""), t):
                continue
            kind = "success" if d.get("outcome") == "success" else (d.get("outcome") or "fail")
            out.append({"t": t, "kind": kind, "text": str(d.get("summary") or d.get("task") or "")})
    return out


# Operator, 2026-12-02: "only successes" (partial: the goal was met in part). Operator, 2026-12-06: the part of a
# run that failed gets its video too, in its own channel.
VIDEO_OUTCOMES = ("success", "partial", "fail")
OUTCOME_GRACE_S = 900.0                    # an agent often asks for the video just before it reports the outcome
KIND_JA = {"success": "成功動画", "partial": "一部成功の動画", "fail": "失敗動画"}     # the Slack line is Japanese


def job_outcome(job: dict) -> str | None:
    """The outcome a video is posted by: the job's own (a part of a run has its own, whatever the run reported),
    else the member's last reported outcome for the task the video is of (reported up to OUTCOME_GRACE_S after the
    video was asked for), or None when there is none."""
    if job.get("outcome"):
        return str(job["outcome"])
    found = outcome_events(float(job["start"]), float(job["end"]) + OUTCOME_GRACE_S, job.get("member"), job.get("arms"))
    return max(found, key=lambda e: e["t"])["kind"] if found else None


def video_channel(site: dict, outcome: str | None) -> str | None:
    """The Slack channel a video of this outcome is posted to: what worked (success, partial) and what failed have
    their own channels (site.json: slack_video_channels); none goes to the lab channel."""
    return (site.get("slack_video_channels") or {}).get("fail" if outcome == "fail" else "success") or None


def clip_events(start: float, end: float, member: str | None = None, arms: list | None = None) -> list[dict]:
    """What an agent or a person marked while it happened (mark_event, stop_arm: hub/clips.py labels). With `arms`,
    an event marked on another arm is left out."""
    out = []
    for label in glob.glob(str(STATE / "clips" / "*" / "label.json")):
        try:
            d = json.loads(Path(label).read_text())
        except (OSError, ValueError):
            continue
        t = float(d.get("event_unix_s") or 0)
        if not (start <= t <= end) or d.get("source") == "outcome":
            continue
        if member is not None and d.get("by") not in (member, None, ""):
            continue
        if other_run(d.get("arm"), arms):
            continue
        kind = str(d.get("kind") or "event")
        out.append({"t": t, "kind": "success" if kind == "success" else kind,
                    "text": str(d.get("summary") or d.get("note") or kind)})
    return out


def previous_outcome(member: str, before: float, table: str = "") -> float:
    """When `member` last reported a task's outcome before `before` (an outcome reported while looking back is not
    a task's); -inf if never. With `table`, only an outcome of a run on that table counts (the table of the arm the
    member held last before it): on 2026-12-08 the two tables ran at once for one member, and the right table's
    outcome cut the left table's run short."""
    from hub import reflect
    last = float("-inf")
    for d in _lines(STATE / "outcomes.jsonl"):
        t = float(d.get("unix_s", 0))
        if d.get("member") == member and last < t < before - 1.0 \
                and not reflect.look_back_outcome(member, str(d.get("task") or ""), t) \
                and (not table or _outcome_table(d, member, t) in ("", table)):
            last = t
    return last


def _outcome_table(d: dict, member: str, t: float) -> str:
    """The table an outcome's run was on: of the arms its session leased when the record names them (since
    2026-12-08), else of the arm the member's last lease event before it was on."""
    from hub import registry
    if d.get("arms"):
        return next((a.get("table") or "" for a in registry.arms() if a["name"] in d["arms"]), "")
    return _table_at(member, t)


def _table_at(member: str, t: float) -> str:
    """The table of the arm whose lease event by `member` came last at or before `t` ("" if none)."""
    from hub import leases, registry
    rows = leases.connect().execute("SELECT unix_s, arm FROM events WHERE holder = ? AND unix_s <= ? "
                                    "ORDER BY unix_s DESC LIMIT 1", (member, t)).fetchall()
    return next((a.get("table") or "" for a in registry.arms() if rows and a["name"] == rows[0][1]), "")


def lease_window(member: str, before: float, of_arms: list | None = None) -> tuple[float, list[str]]:
    """When the member's sitting that ends at `before` began, and the arms it held: their lease events, walked back
    until a gap of SESSION_GAP_S, on the table of the arm used last only. Two sessions of one member on the two
    tables at once are two sittings: on 2026-12-02/03 labowner's right-table run (arm1) and left-table run (arm4)
    went into one video, both tables side by side. A task that used both tables names its arms (make_task_video).
    A gap while a lease was held is not between sittings: on 2026-12-06 a two-hour run renewed every 30-38 minutes
    and its sitting was taken to begin 34 s before its end (a 24-second video).
    A task's reported outcome ends its run: the member's previous outcome is where this sitting begins at the
    earliest, however soon the next leases follow (operator, 2026-12-06: a new Codex session after every success,
    back to back; each gets its own video).
    `of_arms`: the arms the run is known to have used (an outcome names its session's since 2026-12-08): its table
    is theirs, whichever table the member touched last (the two tables ran at once that day).
    Another holder taking the arm ends the run before too: on 2026-12-08 local models' bench runs (which report no
    outcome) and Codex sessions took turns on arm1 under one member, and a Codex run's sitting went back nine
    hours through all of them; each bench run begins with the harness holding the arm."""
    from hub import leases, registry
    every = leases.connect().execute("SELECT unix_s, arm, kind, holder FROM events WHERE unix_s <= ? "
                                     "ORDER BY unix_s DESC LIMIT 6000", (before,)).fetchall()
    rows = [r[:3] for r in every if len(r) < 4 or r[3] == member]
    taken: dict[str, list[float]] = {}                  # arm -> when someone else took it
    for r in every:
        if len(r) > 3 and r[3] != member and r[2] == "acquire":
            taken.setdefault(r[1], []).append(r[0])
    table_of = {a["name"]: a.get("table") or "" for a in registry.arms()}
    table = table_of.get((of_arms or [rows[0][1]])[0], "") if rows else ""
    previous = previous_outcome(member, before, table)
    start, arms, last, held, last_on = before, set(), before, set(), {}
    for t, arm, kind in rows:
        if table and table_of.get(arm, "") not in ("", table):
            continue                                    # the other table: another sitting
        if t < previous:
            break                                       # the run before, which ended with its outcome
        if last - t > SESSION_GAP_S and not held:
            break
        if arm in last_on and any(t < other < last_on[arm] for other in taken.get(arm, ())):
            break                                       # someone else had this arm in between: the run before
        start, last = t, t
        last_on[arm] = t
        arms.add(arm)
        if kind == "acquire":                           # walking back: before this the arm was not held
            held.discard(arm)
        elif kind in ("renew", "release"):              # ... and before these it was
            held.add(arm)
    return start, sorted(arms)


def moving_intervals(arms: list[str], start: float, end: float) -> list[list[float]]:
    """Each move the hub's motion API made (state/motion/<arm>-<time>): from its first record to its last."""
    out = []
    for arm in arms:
        for path in glob.glob(str(STATE / "motion" / f"{arm}-*")):
            m = re.search(r"-(\d{9,}\.?\d*)", os.path.basename(path))
            if not m or float(m.group(1)) > end or os.path.getmtime(path) < start:
                continue
            ts = []
            try:
                with open(path) as f:
                    first = f.readline()
                    ts.append(float(json.loads(first).get("unix_s", m.group(1))))
                    f.seek(max(0, os.path.getsize(path) - 4096))
                    tail = f.read().strip().splitlines()
                    ts.append(float(json.loads(tail[-1]).get("unix_s", ts[0])))
            except (OSError, ValueError, IndexError):
                continue
            if ts[-1] >= start:
                out.append([round(min(ts), 3), round(max(ts), 3)])
    out.sort()
    merged: list[list[float]] = []
    for a, b in out:
        if merged and a <= merged[-1][1] + 2.0:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


MAX_PANELS = 4


def cameras_for(arms: list[str]) -> list[str]:
    """The cameras that saw the arms' table, calibrated ones first: a table's default set whole (devices.json
    "table_cameras", chosen by the operator), else at most MAX_PANELS fixed ones; and after them every wrist camera
    among them, always. A camera marked "in_videos": false is left out. 2026-12-07: the first left-table video kept front, orbbec, side and module and cut arm4's
    wrist (module2), the view that showed the tube in its hand."""
    from hub import recorder, registry, vision
    cams = recorder.cameras_for([{"arm": a} for a in arms])
    calibrated = {c for c in cams for a in arms if a in vision.calibrated_arms(c)}
    wrists = {c["name"] for c in registry.devices()["cameras"].values() if c.get("wrist_of")}
    left_out = {c["name"] for c in registry.devices()["cameras"].values() if c.get("in_videos") is False}
    cams = [c for c in cams if c not in left_out]   # devices.json "in_videos": false (orbbec, operator 2026-12-07)
    tables = recorder._tables()
    chosen = any(registry.table_cameras(tables[a]) for a in arms if tables.get(a))
    fixed = sorted((c for c in cams if c not in wrists), key=lambda c: (c not in calibrated, c))
    return (fixed if chosen else fixed[:MAX_PANELS]) + sorted(c for c in cams if c in wrists)


def panels(cameras: list[str]) -> list[str]:
    """The MAX_PANELS of these cameras a video shows, in the order of its panels: the hands' own views (wrist
    cameras, at most two) are kept and come last - the lower two panels of the grid - and the fixed cameras fill the
    panels before them. Operator, 2026-12-08: 「そっちのテーブルも下２つはwrist cameraの映像にして」: the right
    table has four fixed cameras, and the cut to four panels had dropped both wrists (head, phone5, realsense,
    laptop), where the left table showed front, side and its two wrists."""
    from hub import registry
    for wanted in (registry.devices().get("video_panels") or {}).values():   # a table's own panels, in its order
        shown = [c for c in wanted if c in cameras]         # (devices.json "video_panels"; operator 2026-12-16: the
        if len(shown) >= 3:                                 # left table shows five, the fifth the stereo depth)
            return shown
    wrists = {c["name"] for c in registry.devices()["cameras"].values() if c.get("wrist_of")}
    hands = [c for c in cameras if c in wrists][:2]
    return [c for c in cameras if c not in wrists][:MAX_PANELS - len(hands)] + hands


def sources(cameras: list[str], start: float, end: float) -> dict[str, list[dict]]:
    """Every recorded stretch of these cameras that overlaps [start, end]: the recorder's segments, other recording
    folders, the event clips."""
    found: dict[str, list[dict]] = {c: [] for c in cameras}
    candidates = []
    for cam in cameras:
        for mp4 in glob.glob(str(STATE / "recordings" / "*" / f"*-{cam}.mp4")):
            for ext in (".frames.jsonl", ".frames.json"):
                if os.path.exists(mp4[:-4] + ext):
                    candidates.append((cam, mp4, mp4[:-4] + ext))
        for mp4 in glob.glob(str(STATE / "clips" / "*" / f"{cam}.mp4")):
            frames = mp4[:-4] + ".frames.json"
            if os.path.exists(frames):
                candidates.append((cam, mp4, frames))
    for cam, mp4, frames in candidates:
        ts = _times(Path(frames))
        if ts and ts[-1] >= start and ts[0] <= end and os.path.getsize(mp4) > 1000:
            found[cam].append({"mp4": mp4, "frames": frames, "from": ts[0], "to": ts[-1]})
    for cam in found:
        found[cam].sort(key=lambda s: s["from"])
    return {c: s for c, s in found.items() if s}


# ---- what the agent's own session says -----------------------------------------------------------------------------
def _iso(ts: str) -> float | None:
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


CODEX_OWN = {"write_stdin": "(waiting for a running command)", "wait": "(waiting for a running command)",
             "apply_patch": "(editing files)", "view_image": "(looking at an image)"}
IMAGE = re.compile(r"(/[^\s\"'`]+\.(?:png|jpg|jpeg))", re.I)
SCRIPT = re.compile(r"(?:python3?|\bpy)\s+(?:-\S+\s+)*(\S+?\.py)\b")
TOOL = re.compile(r"(?:mcp__wetrobo__|tools\.mcp__wetrobo__|wetrobo/)(\w+)")


def _apis(text: str) -> list[str]:
    names = [Path(s).stem for s in SCRIPT.findall(text)] + TOOL.findall(text)
    names += re.findall(r"\b(?:arm|robot|self\.arm)\.(move_to|move_path|plan_path|grip|move_joints_to|move_joint_by|"
                        r"to_zero|go_home|roll_tool_by|point_down|descend_until_contact)\(", text)
    return list(dict.fromkeys(n for n in names if n and re.fullmatch(r"[\w-]+", n)))


STORE = re.compile(r"""store\(\s*["'](\w+)["']\s*,\s*""")
KEEPS_SESSION = re.compile(r"""store\(\s*["']\w+["']\s*,\s*\w+\.session_id""")
LOAD = re.compile(r"""load\(\s*["'](\w+)["']\s*\)""")


class Helpers:
    """What Codex's code mode hides from a call's text. It stores small functions once
    (store("move", `async(...) => ...`)) and from then on writes only await eval(load("move"))(...); the unit it
    is driving is a program it started earlier and feeds through write_stdin. Read literally, such a call names
    no API at all: the video of two bottle-cap cycles (2026-12-17) showed "APIs in use: none" for 180 of its 225
    tool calls while cap/supported-cap-loop's cap_cycle.py (then named tray_cycle.py) was doing every one of the moves (operator: "it said
    none the whole time - is that true?"). This follows the stored helpers and the running program."""

    def __init__(self):
        self.stored: dict[str, str] = {}
        self.running: list[str] = []          # the program a write_stdin goes to

    def learn(self, text: str) -> None:
        marks = list(STORE.finditer(text))
        for i, m in enumerate(marks):
            rest = text[m.end():]
            if rest.startswith("`"):                      # a function kept as text: to its closing quote, whatever
                close = rest.find("`)", 1)                # it stores inside itself
            else:
                close = min(rest.find(")"), len(rest) if i + 1 == len(marks) else marks[i + 1].start() - m.end())
            self.stored[m.group(1)] = rest[: close if close > 0 else len(rest)]
        reached = text + "\n" + self.behind(text)
        scripts = [s for s in (Path(s).stem for s in SCRIPT.findall(reached)) if re.fullmatch(r"[\w-]+", s)
                   and not s.startswith("test_")]        # not a shell pattern ("python -m pytest x/test*.py")
        if scripts and KEEPS_SESSION.search(reached):    # started and kept to be written to, not run to its end
            self.running = scripts[-1:]

    def behind(self, text: str, depth: int = 5) -> str:
        """The text of every stored helper this call reaches."""
        seen, todo, out = set(), LOAD.findall(text), []
        for _ in range(depth):
            nxt = []
            for name in todo:
                if name not in seen and name in self.stored:
                    seen.add(name)
                    out.append(self.stored[name])
                    nxt += LOAD.findall(self.stored[name])
            todo = nxt
        return "\n".join(out)

    def apis(self, text: str) -> list[str]:
        named = _apis(text)
        behind = self.behind(text)
        for name, body in self.stored.items():            # a helper that calls the hub tool it is given by name
            if "mcp__wetrobo__'" in body or 'mcp__wetrobo__"' in body:
                named += re.findall(r"""load\(\s*["']%s["']\s*\)\s*\)\s*\(\s*["'](\w+)["']""" % re.escape(name), text)
        named += [a for a in _apis(behind) if a not in named]
        if "write_stdin" in behind + text and self.running:
            named += [a for a in self.running if a not in named]
        return list(dict.fromkeys(named))


PRIVATE_ADDRESS = re.compile(r"(?:https?://)?(?:100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+|[\w.-]+\.ts\.net)(?::\d+)?\S*", re.I)


def _private(text: str) -> str:
    """A video may be shown anywhere: the bench's private network addresses (an agent links its monitor page) go."""
    return PRIVATE_ADDRESS.sub("(the bench's monitor page)", text)


def read_session(path: Path, start: float, end: float, cameras: list[str]) -> dict:
    """Messages, tool calls (with the APIs they used) and images looked at, from a Codex rollout or a Claude Code
    session file, within [start, end]."""
    messages, tools, images = [], [], []

    def camera_of(p: str) -> str | None:
        name = os.path.basename(p).lower()
        return next((c for c in cameras if c in name), None)
    helpers = Helpers()
    for d in _lines(path):
        t = _iso(str(d.get("timestamp", "")))
        p = d.get("payload") if isinstance(d.get("payload"), dict) else None
        if p is not None and p.get("type") in ("function_call", "custom_tool_call"):
            helpers.learn(str(p.get("arguments") or p.get("input") or ""))    # helpers stored before this task too
        if t is None or not (start <= t <= end):
            continue
        if p is not None:                                   # Codex
            if p.get("type") == "message" and p.get("role") == "assistant":
                text = " ".join(c.get("text", "") for c in p.get("content", []) if isinstance(c, dict)).strip()
                if text:
                    messages.append({"t": t, "text": text[:600]})
            elif p.get("type") in ("function_call", "custom_tool_call"):
                text = str(p.get("arguments") or p.get("input") or "")
                text = re.sub(r"^//\s*@exec:[^\n]*\n?", "", text)          # Codex's code-mode header line
                if p.get("name") in CODEX_OWN:
                    tools.append({"t": t, "text": CODEX_OWN[p["name"]],
                                  "apis": helpers.running if p["name"] in ("write_stdin", "wait") else []})
                    continue
                cmds = re.findall(r'cmd"?\s*:\s*"((?:[^"\\]|\\.)*)"', text)
                hub_tools = list(dict.fromkeys(re.findall(r"mcp__wetrobo__(\w+)", text)))
                own = [CODEX_OWN[t] for t in dict.fromkeys(re.findall(r"tools\.(\w+)\(", text)) if t in CODEX_OWN]
                if cmds:
                    shown = " ; ".join(c.replace("\\n", " ")[:200] for c in cmds)[:300]
                elif hub_tools:                         # Codex's code mode: name the tools, not the JavaScript
                    shown = "hub tool " + ", ".join(hub_tools)
                elif own:
                    shown = own[0]
                else:
                    shown = "(running code)" if "await" in text or "tools." in text else re.sub(r"\s+", " ", text)[:200]
                tools.append({"t": t, "text": shown, "apis": helpers.apis(text)})
                if "view_image" in text:
                    for img in IMAGE.findall(text):
                        images.append({"t": t, "camera": camera_of(img), "path": img, "label": os.path.basename(img)})
        elif d.get("type") == "assistant":                  # Claude Code
            for c in (d.get("message") or {}).get("content", []):
                if c.get("type") == "text" and c.get("text", "").strip():
                    messages.append({"t": t, "text": c["text"].strip()[:600]})
                elif c.get("type") == "tool_use":
                    inp = c.get("input") or {}
                    text = str(inp.get("command") or inp.get("file_path") or json.dumps(inp))[:300]
                    tools.append({"t": t, "text": f"{c.get('name')}: {text}", "apis": _apis(text) or [str(c.get("name"))]})
                    fp = str(inp.get("file_path") or "")
                    if c.get("name") == "Read" and IMAGE.match(fp):
                        images.append({"t": t, "camera": camera_of(fp), "path": fp, "label": os.path.basename(fp)})
    images = [i for i in images if os.path.isfile(i["path"])]
    for m in messages:
        m["text"] = _private(m["text"])
    for c in tools:
        c["text"] = _private(c["text"])
    return {"messages": messages, "tools": tools, "images": images}


def find_session(start: float, end: float, cwd_hint: str = "") -> Path | None:
    """This account's Codex or Claude Code session file with the most records in [start, end] (one working in
    cwd_hint first, if given)."""
    files = glob.glob(os.path.expanduser("~/.codex/sessions/*/*/*/rollout-*.jsonl"))
    files += glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl"))
    best, score = None, 0
    for f in files:
        try:
            if os.path.getmtime(f) < start:
                continue
            head = open(f, errors="replace").read(4000)
        except OSError:
            continue
        n = sum(1 for d in _lines(Path(f)) if (t := _iso(str(d.get("timestamp", "")))) and start <= t <= end)
        n *= 2 if cwd_hint and cwd_hint in head else 1
        if n > score:
            best, score = Path(f), n
    return best


# ---- a job ---------------------------------------------------------------------------------------------------------
def _heading(text: str, limit: int = 100) -> str:
    """A chapter's title from an event's text: its first sentence, cut at a word if still long (the whole text
    is the chapter's status, shown in full)."""
    first = re.split(r"(?<=[.;:])\s", text.strip(), maxsplit=1)[0].rstrip(".;:")
    if len(first) <= limit:
        return first
    return first[:limit].rsplit(" ", 1)[0] + " …"


def default_chapters(start: float, end: float, events: list[dict]) -> list[dict]:
    """One chapter per reported outcome, ending at it."""
    chapters, t0 = [], start
    for i, e in enumerate(events):
        nxt = events[i + 1]["text"] if i + 1 < len(events) else ""
        chapters.append({"start": t0, "title": _heading(e["text"]) or e["kind"], "status": e["text"], "next": nxt})
        t0 = e["t"]
    return chapters or [{"start": start, "title": "The task", "status": "", "next": ""}]


def build_job(member: str, task: str, end: float, *, title: str = "", summary: list | None = None,
              chapters: list | None = None, result: list | None = None, start: float | None = None,
              cameras: list | None = None, session: Path | None = None, read_own_session: bool = False,
              speed: float = 5.0, arms: list | None = None, look_back: list | None = None,
              pad_s: float = PAD_S) -> dict:
    """Everything hub/taskvideo.py needs for the task `member` finished at `end`.

    `arms`: the arms this task used. Without it, every arm the member leased in the sitting, which also takes in
    another session of the same member's: two Codex runs of labowner's at once put the left table's arms into the
    right table's video (2026-12-02).
    `pad_s`: what is shown before `start` and after `end`; 0 for a part of a run, whose ends are where the next
    part begins."""
    lease_start, leased = lease_window(member, end, arms)
    arms = sorted(arms) if arms else leased
    start = float(start if start is not None else lease_start) - pad_s
    end = float(end) + pad_s
    named = bool(cameras)
    cameras = cameras or (cameras_for(arms) if arms else [])
    srcs = sources(cameras, start, end)
    cameras = [c for c in cameras if c in srcs]
    cameras = cameras[:MAX_PANELS] if named else panels(cameras)
    events = sorted(outcome_events(start, end, member, arms) + clip_events(start, end, member, arms),
                    key=lambda e: e["t"])
    from hub import registry
    shown_as = {c["name"]: c["video_name"] for c in registry.devices()["cameras"].values()   # a picture that is not
                if c.get("video_name") and c["name"] in cameras}                              # a camera says what it is
    job = {"title": title or task[:80], "member": member, "task": task, "arms": arms,
           "subtitle": f"{_site_name()} · {', '.join(arms) or 'no arm'} · {time.strftime('%Y-%m-%d', time.localtime(end))}",
           "summary": summary or [task], "start": start, "end": end, "cameras": cameras,
           "sources": {c: srcs[c] for c in cameras}, "events": events,
           "chapters": chapters or default_chapters(start, end, events), "moving": moving_intervals(arms, start, end),
           "result": result or [e["text"] for e in events if e["kind"] == "success"][-1:],
           "messages": [], "tools": [], "images": [], "speed": speed, "only_moving": True, "fps": 8,
           "cover_t": next((e["t"] for e in reversed(events) if e["kind"] == "success"), end - max(pad_s, 1.0))}
    if shown_as:
        job["camera_names"] = shown_as
    if session is None and read_own_session:
        session = find_session(start, end)
    if session is not None:
        job.update(read_session(Path(session), start, end, cameras))
        job["session_file"] = str(session)
        job["agent"] = agent_of(session)
        job["subtitle"] += f" · {job['agent']}"
    job["look_back"] = look_back if look_back is not None else default_look_back(member, start, end, session)
    return job


def agent_of(session) -> str:
    """Who did the run, with the model that did it: "Codex (gpt-6-astra)", "Claude (claude-opus-5-5)". The model is
    the one the session's own record names most often. Operator, 2026-12-08: the model's name belongs in the video
    and in its post, now that several models do the same tasks."""
    import re
    from collections import Counter
    who = "Codex" if "/.codex/" in str(session) else "Claude"
    try:
        with open(session, errors="replace") as f:
            names = Counter(re.findall(r'"model"\s*:\s*"([^"<]+)"', f.read(4_000_000)))
    except OSError:
        names = Counter()
    return f"{who} ({names.most_common(1)[0][0]})" if names else who


def default_look_back(member: str, start: float, end: float, session=None) -> list[dict]:
    """The last page when nobody wrote one (operator, 2026-12-03: the last page is what the run taught and what was
    changed because of it): the reported hindsight, and what the session's look back changed."""
    from hub import reflect
    hindsight = [str(d.get("hindsight") or "") for d in _lines(STATE / "outcomes.jsonl")
                 if d.get("member") == member and start <= float(d.get("unix_s", 0)) <= end + OUTCOME_GRACE_S
                 and d.get("outcome") and not reflect.look_back_outcome(member, str(d.get("task") or ""),
                                                                         float(d.get("unix_s", 0)))]
    sid = Path(str(session)).stem.split("-", 6)[-1] if session else ""
    changes = [f"{c['unit']}: {c['summary']}" for c in reflect.changes().values()
               if sid and sid in str(c.get("session", ""))]
    if not (hindsight and hindsight[-1]) and not changes:
        return []
    return [{"point": hindsight[-1] if hindsight else "", "change": "; ".join(changes) or "nothing changed yet"}]


def _site_name() -> str:
    try:
        return json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("name") or "bench"
    except (OSError, ValueError):
        return "bench"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "task"


def request(job: dict) -> dict:
    """Queue a job; the watcher renders it when the arms are free and announces it."""
    JOBS.mkdir(parents=True, exist_ok=True)
    vid = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(job['end']))}-{_slug(job.get('member', ''))}-{_slug(job['title'])}"
    job = {**job, "id": vid, "queued_s": time.time(), "status": "queued"}
    path = JOBS / f"{vid}.json"
    path.write_text(json.dumps(job, indent=1, ensure_ascii=False, default=str) + "\n")
    return {"queued": vid, "job": str(path), "will_be_at": str(VIDEOS / vid / "video.mp4"),
            "note": "drawn when the arms the task used are free, then posted to the Slack channel of its outcome"}


RECORDING_WAIT_S = 2700.0          # a recording still being written is waited for this long, then drawn without


def readable(mp4) -> bool:
    """Whether a recording can be read yet: the recorder closes an mp4 only when it starts the next one (about every
    30 minutes); until then it has no index and no frame comes out of it (2026-12-10: videos drawn right after a run
    showed "no picture" in every panel for its last minutes)."""
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0) > 0
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def unfinished_recordings(job: dict) -> list[str]:
    return [str(s["mp4"]) for srcs in (job.get("sources") or {}).values() for s in srcs
            if s.get("mp4") and not readable(s["mp4"])]


def _arms_busy(arms: list[str]) -> bool:
    from hub import leases
    held = leases.all_leases()
    return any(a in held for a in arms)


# ---- where the recording has a hole ---------------------------------------------------------------------------
GAP_S = 20.0                       # a camera without a frame for this long has a hole worth filling
STILL_LOOKBACK_S = 90.0            # a still taken this long before a hole may open it
STILLS_FPS = 2.0


def _merged(intervals: list) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1] + 1.0:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def holes(srcs: list[dict], start: float, end: float, min_s: float = GAP_S) -> list[list[float]]:
    """The stretches of [start, end] that no recording of a camera covers, each at least min_s long."""
    out, t = [], start
    for a, b in _merged([[s["from"], s["to"]] for s in srcs]):
        if a - t >= min_s:
            out.append([t, min(a, end)])
        t = max(t, b)
    if end - t >= min_s:
        out.append([t, end])
    return [h for h in out if h[1] > h[0]]


def snapshots(member: str, camera: str, t0: float, t1: float) -> list[tuple[float, str]]:
    """The agent's own still pictures of this camera (snapshot_all keeps them on its analysis page)."""
    out = []
    for path in glob.glob(str(STATE / "analysis" / member / f"snapshot-*-{camera}.png")):
        m = re.search(r"snapshot-(\d{18,})-", os.path.basename(path))
        if m and t0 <= int(m.group(1)) / 1e9 <= t1:
            out.append((int(m.group(1)) / 1e9, path))
    return sorted(out)


def stills_source(camera: str, member: str, hole: list[float], out_dir: Path, rotate_cw: int = 0) -> dict | None:
    """A stand-in recording for a hole, made of the agent's stills, each held until the next and marked on the
    picture as a still, so a hole in the recording never silently drops a part of the task from its video."""
    import subprocess
    import cv2
    from hub import taskvideo
    shots = snapshots(member, camera, hole[0] - STILL_LOOKBACK_S, hole[1])
    if not shots:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"{camera}-{int(hole[0])}"
    w, h = 640, 480
    proc = subprocess.Popen([taskvideo.ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                             "-s", f"{w}x{h}", "-r", str(STILLS_FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                             "-crf", "26", "-pix_fmt", "yuv420p", str(stem) + ".mp4"], stdin=subprocess.PIPE)
    times, cache, i = [], {}, 0
    t = max(hole[0], shots[0][0])
    while t <= hole[1]:
        while i + 1 < len(shots) and shots[i + 1][0] <= t:
            i += 1
        when, path = shots[i]
        if path not in cache:
            cache.clear()
            img = cv2.resize(cv2.imread(path), (w, h), interpolation=cv2.INTER_AREA)
            seen = taskvideo.rotate(img, rotate_cw)               # the label is written the way people see it
            label = "STILL PICTURE - NO RECORDING HERE"          # no clock time in a video (operator, 2026-12-02)
            cv2.rectangle(seen, (0, 0), (seen.shape[1], 34), (20, 20, 20), -1)
            cv2.putText(seen, label, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (60, 200, 255), 2, cv2.LINE_AA)
            cache[path] = taskvideo.rotate(seen, (360 - rotate_cw) % 360)
        proc.stdin.write(cache[path].tobytes())
        times.append(round(t, 3))
        t += 1 / STILLS_FPS
    proc.stdin.close()
    proc.wait()
    Path(str(stem) + ".frames.json").write_text(json.dumps(times))
    return {"mp4": str(stem) + ".mp4", "frames": str(stem) + ".frames.json", "from": times[0], "to": times[-1],
            "stills": len(shots)}


def complete_sources(job: dict) -> dict:
    """The job's sources gathered again now (a recording still open when the job was asked for has closed since)
    with every hole longer than GAP_S filled from the agent's stills; and what the video could not show."""
    from hub import taskvideo
    cams = job.get("cameras") or []
    found = sources(cams, job["start"], job["end"]) or job.get("sources") or {}
    rot = (taskvideo.normalize({**job, "sources": found or job.get("sources")}).get("rotate_cw") or {})
    report = {}
    for cam in cams:
        srcs = list(found.get(cam) or [])
        filled, missing = [], []
        for hole in holes([s for s in srcs if not s.get("stills")], job["start"], job["end"]):
            made = stills_source(cam, job.get("member") or "", hole, VIDEOS / "stills" / job["id"], rot.get(cam, 0))
            (filled if made else missing).append([round(hole[0], 1), round(hole[1], 1)])
            if made:
                srcs.append(made)
        found[cam] = sorted(srcs, key=lambda s: s["from"])
        report[cam] = {"filled_with_stills": filled, "nothing_at_all": missing}
    job["sources"] = found
    return report


def render(job_path: Path, announce: bool = True) -> dict:
    from hub import taskvideo
    job = json.loads(job_path.read_text())
    out_dir = VIDEOS / job["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    # 2026-12-02: the recorder paused 18:25-19:23 (disk below its floor) and the right table's video lost the cap
    # coming off; a hole is now filled with the agent's stills and said in the manifest and the announcement
    holes_report = complete_sources(job)
    made = taskvideo.render(job, out_dir)
    manifest = {"id": job["id"], "title": job["title"], "member": job.get("member"), "task": job.get("task"),
                "arms": job.get("arms"), "cameras": job.get("cameras"), "start": job["start"], "end": job["end"],
                "video": str(out_dir / "video.mp4"), "cover": str(out_dir / "cover.png"),
                "duration_s": made.get("duration_s"), "speed": job.get("speed"), "made": time.strftime("%Y-%m-%d %H:%M"),
                "chapters": [c.get("title") for c in job.get("chapters", [])], "archive": f"hub-state/videos/{job['id']}/",
                "holes": holes_report, **({"note": job["announce_note"]} if job.get("announce_note") else {}),
                "outcome": job_outcome(job),
                **{k: job[k] for k in ("title_ja", "for_outcome", "agent") if job.get(k) is not None}}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    kept = [r for r in _lines(INDEX) if r.get("id") != manifest["id"]]       # drawn again: one line per video
    INDEX.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept + [manifest]))
    job.update(status="done", done_s=time.time())
    job_path.write_text(json.dumps(job, indent=1, ensure_ascii=False, default=str) + "\n")
    if announce and job.get("hold_post"):               # someone looks at it first: python3 hub/videos.py --post <id>
        manifest["slack"] = {"posted": False, "held_for_a_look": True}
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    elif announce:
        manifest["slack"] = post(manifest)
        if manifest["slack"].get("video_attached") and manifest["slack"].get("posted"):
            manifest["archived"] = archive_made(manifest, job)
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    return manifest


def announcement(m: dict) -> str:
    """The video's one line in Slack, in Japanese: whether it shows what worked or what failed, its title (the
    Japanese one when the maker wrote it), the bench, the day (operator, 2026-12-02: one line is all), and the
    agent with its model when the video knows it (operator, 2026-12-08). It names no member. Where it is archived,
    its holes and any note stay in its manifest."""
    kind = KIND_JA.get(str(m.get("outcome")), KIND_JA["success"])
    day = time.strftime("%Y-%m-%d", time.localtime(m["end"]))
    agent = f"、{m['agent']}" if m.get("agent") and m["agent"] != "Agent" else ""
    return f"*{kind}：{m.get('title_ja') or m['title']}*（{_site_name()}、{day}{agent}）"


WAITING = {"posted": False, "waiting_for_bot_token": True,
           "note": "held until the hub has a Slack bot token with files:write (python3 hub/slackpost.py set-token "
                   "--from-file <file>) and site.json names the channel for this outcome (slack_video_channels); "
                   "then posted with the video"}


def _can_attach(site: dict, outcome: str | None = None) -> bool:
    return bool(site.get("slack_bot_token") and video_channel(site, outcome))


UNFILMED_KEEP_S = 12 * 3600.0


def runs_not_filmed(now: float | None = None) -> list[tuple[float, float]]:
    """When runs happened that may still get a video, so that their recordings stay on the bench: an arm held now,
    a reported outcome the watcher has not filmed yet, and a local model's bench run (state/analysis/localagent)
    with no video job, for UNFILMED_KEEP_S after it. On 2026-12-08 the right table's Codex video took the
    recordings of a local run that had ended ten minutes before it: that run's video was drawn from stills."""
    from hub import leases
    now = now or time.time()
    out = [(float(lease.get("acquired_s") or now), now) for lease in leases.all_leases().values()]
    try:
        seen = json.loads(SEEN.read_text())
    except (OSError, ValueError):
        seen = {}
    for d in _lines(STATE / "outcomes.jsonl"):
        t = float(d.get("unix_s", 0))
        if d.get("outcome") in VIDEO_OUTCOMES and now - t < UNFILMED_KEEP_S and str(t) not in seen:
            out.append((lease_window(d.get("member") or "", t, d.get("arms"))[0], t))
    filmed = set()
    for path in JOBS.glob("*.json") if JOBS.is_dir() else []:
        try:
            filmed.add(str(json.loads(path.read_text()).get("session_file") or ""))
        except ValueError:
            continue
    for transcript in (STATE / "analysis" / "localagent").glob("*/transcript.jsonl"):
        if now - transcript.stat().st_mtime > UNFILMED_KEEP_S or str(transcript) in filmed:
            continue
        rows = _lines(transcript)
        if rows:
            out.append((float(rows[0].get("unix_s") or 0), float(rows[-1].get("unix_s") or now)))
    return out


def archive_made(m: dict, job: dict) -> dict:
    """Once a video is in Slack with its file: send it, its stills and the raw recordings it was made from to the
    lab's archive and delete them here (hub/offload.py deletes a file only after the archive's checksum matches);
    the manifest and the frame indexes stay. A recording that another queued or held video still needs stays too.
    Operator, 2026-12-02: "a finished video goes to the archive with its raw recordings, and is deleted here"."""
    from hub import offload
    out: dict = {}
    out["video"] = offload.offload(VIDEOS / m["id"], f"hub-state/videos/{m['id']}", older_than_h=0,
                                   patterns=["*.mp4", "*.png"])
    stills = VIDEOS / "stills" / m["id"]
    if stills.is_dir():
        out["stills"] = offload.offload(stills, f"hub-state/videos/stills/{m['id']}", older_than_h=0,
                                        patterns=["*.mp4"])
    pending = []
    for path in JOBS.glob("*.json") if JOBS.is_dir() else []:
        try:
            other = json.loads(path.read_text())
        except ValueError:
            continue
        if other.get("id") != m["id"] and other.get("status") not in ("done", "failed", "skipped"):
            pending.append((float(other.get("start") or 0), float(other.get("end") or 0)))
    pending += runs_not_filmed()
    by_day: dict[Path, list[str]] = {}
    kept = []
    recordings = (STATE / "recordings").resolve()
    for srcs in (job.get("sources") or {}).values():
        for src in srcs:
            mp4 = Path(src["mp4"]).resolve()
            if recordings not in mp4.parents or src.get("stills"):
                continue                                    # event clips and stills are not raw recordings
            if any(src["from"] <= b and src["to"] >= a for a, b in pending):
                kept.append(mp4.name)
                continue
            if not readable(mp4):
                # still being written: sent now it is cut short, and deleted here the recorder goes on into nothing
                # (2026-12-10: a 15:51 recording was archived at 15:58 and its last minutes were lost); the regular
                # offload takes it once it is finished
                kept.append(mp4.name)
                continue
            by_day.setdefault(mp4.parent, []).append(mp4.name)
    for day, names in by_day.items():
        out[f"recordings/{day.name}"] = offload.offload(day, f"hub-state/recordings/{day.name}", older_than_h=0,
                                                       patterns=sorted(set(names)))
    out["recordings_kept_for_other_videos"] = sorted(set(kept))
    for r in out.values():
        if isinstance(r, dict):
            r.pop("manifest", None)
            r["kept"] = len(r["kept"]) if isinstance(r.get("kept"), list) else r.get("kept", 0)
    return out


def post(m: dict) -> dict:
    """The video itself, with the announcement as its comment, in the channel of its outcome (video_channel), when
    the hub has a bot token (an incoming webhook carries text only). Without a token or a channel the post waits
    (post_waiting sends it once they are set): operator, 2026-12-02, an announcement without the video is useless.
    Never the lab channel: it gets the run's text summary (post_run_summaries)."""
    from hub import slackpost
    try:
        site = slackpost._site()
        if not _can_attach(site, m.get("outcome")):
            return dict(WAITING)
        if not Path(m["video"]).is_file():
            return {"posted": False, "error": "the video file is not on the bench (archived?)"}
        channel = video_channel(site, m.get("outcome"))
        out = {**slackpost.post_images(announcement(m), [m["video"]], channel=channel), "video_attached": True}
        if out.get("posted") and channel:
            if not out.get("ts"):                       # Slack shares an upload a moment after saying ok
                out["ts"] = slackpost.ts_of_file(channel, (out.get("file_ids") or [None])[0])
            if out.get("ts"):
                try:                                    # the raw single view goes under it; a failure here
                    out["raw_view"] = post_raw_view(m, channel, out["ts"])   # must not unpost the video
                except Exception as exc:                # noqa: BLE001
                    out["raw_view"] = {"posted": False, "error": str(exc)[:160]}
            else:                                       # said, not skipped in silence (operator, 2026-12-16)
                out["raw_view"] = {"posted": False, "error": "Slack never said where the video's post is"}
        return out
    except Exception as exc:                            # noqa: BLE001 - the video is made either way
        return {"posted": False, "error": str(exc)[:160]}


def post_raw_view(m: dict, channel: str, thread_ts: str, camera: str | None = None) -> dict:
    """Under the posted video, the same run from the ONE viewpoint it is best seen from, unretouched.

    Operator, 2026-12-15: after the video goes to Slack, put a raw video of a single viewpoint in its
    comment - no lettering. The made video explains the run; this is for looking at the thing itself. Which
    viewpoint is a guess (taskvideo.best_view: where the most moved), so it is named in the comment and
    written into the manifest, and `camera` overrides it.

    When the cover has a yellow box (the job's cover_zoom: the maker's own choice of where the run is seen),
    that is the view: the cover camera, cut to the box. Slack, 2026-12-17, under the two-arm bottle-opening
    video: 「Headカメラだけの映像もください 表紙で黄色く囲ってあるところだけでOK」 - the guess had picked
    another camera, and the whole frame, while the maker had already marked head and the region on the cover."""
    from hub import slackpost, taskvideo
    try:
        job = taskvideo.normalize(taskvideo.load_job(JOBS / f"{m['id']}.json"))   # 2026-12-16: the bare job
    except (OSError, ValueError) as exc:                                         # has no rotate_cw: KeyError, every time
        return {"posted": False, "error": f"no job to cut from: {exc}"[:160]}
    camera, box = raw_view_choice(job, camera)
    if not camera:
        return {"posted": False, "error": "no camera recorded this window"}
    out = VIDEOS / m["id"] / (f"raw-{camera}-cover-box.mp4" if box else f"raw-{camera}.mp4")
    made = taskvideo.raw_view(job, camera, out, box=box)
    if not made.get("made") and box:                    # the box's camera recorded nothing: fall back to the guess
        camera, box = raw_view_choice({**job, "cover_zoom": None}, None)
        if camera:
            out = VIDEOS / m["id"] / f"raw-{camera}.mp4"
            made = taskvideo.raw_view(job, camera, out)
    if not made.get("made"):
        return {"posted": False, "error": made.get("why", "the raw view was not made")}
    speed = made.get("speed") or 1.0
    where = "・表紙の黄色い枠の中だけ" if box else ""
    text = f"{camera} だけの素の映像（文字なし{where}・{made['seconds']:g} 秒・{speed:g} 倍速）"
    got = slackpost.post_images(text, [str(out)], channel=channel, thread_ts=thread_ts)
    return {**got, "camera": camera, "box": box, "seconds": made["seconds"], "path": str(out)}


def raw_view_choice(job: dict, camera: str | None = None) -> tuple[str | None, list | None]:
    """(camera, box) of the plain clip under a video, for a normalized job.

    A camera named by the caller wins (cut to the cover's box only if it is the cover's camera). Otherwise a
    cover with a yellow box (cover_zoom) gives its own camera and that box; otherwise taskvideo.best_view guesses,
    never a hand's own camera or a computed picture while a fixed camera recorded the window."""
    from hub import taskvideo
    zoom = job.get("cover_zoom")
    cover_cam = (job.get("cover_cameras") or [None])[0]
    if camera:
        return camera, (list(zoom) if zoom and camera == cover_cam else None)
    if zoom and cover_cam:
        return cover_cam, list(zoom)
    from hub import registry
    wrists = {c["name"] for c in registry.devices()["cameras"].values()          # and never a computed picture:
              if c.get("wrist_of") or c.get("kind") == "derived"}                 # the first five-panel video's clip
    return taskvideo.best_view(job, wrists=wrists), None                          # was the depth map (2026-12-16)


def _post_and_archive(path: Path, m: dict, archive: bool = True) -> dict:
    m["slack"] = post(m)
    if archive and m["slack"].get("video_attached") and m["slack"].get("posted"):
        try:
            job = json.loads((JOBS / f"{m['id']}.json").read_text())
        except (OSError, ValueError):
            job = {}
        m["archived"] = archive_made(m, job)
    path.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
    return {"id": m["id"], "slack": m["slack"]}


def post_waiting() -> list[dict]:
    """Post every video held for want of a bot token or of its channel, now that there are both."""
    from hub import slackpost
    site = slackpost._site()
    done = []
    for path in sorted(VIDEOS.glob("*/manifest.json")) if VIDEOS.is_dir() else []:
        try:
            m = json.loads(path.read_text())
        except ValueError:
            continue
        if not (m.get("slack") or {}).get("waiting_for_bot_token") or not _can_attach(site, m.get("outcome")):
            continue
        done.append(_post_and_archive(path, m))
    return done


def post_made(vid: str, archive: bool = True) -> dict:
    """Post a video that is drawn and not in Slack yet: one held for a look (the job's "hold_post") or one Slack
    refused (the bot was not in the channel, say). One already posted is left alone."""
    path = VIDEOS / vid / "manifest.json"
    m = json.loads(path.read_text())
    if (m.get("slack") or {}).get("posted"):
        return {"id": vid, "already_posted": True, "slack": m["slack"]}
    return _post_and_archive(path, m, archive)


# ---- the run's text summary, in the lab channel -------------------------------------------------------------------
SUMMARY_RETRY_S = 600.0


def post_run_summary(t: str, asked_by: str) -> dict:
    """Post one run's kept summary to the lab channel because the operator asked for it (asked_by: who and their
    words). Where the lab channel takes posts only on request, this is the way a summary gets there:
    python3 hub/videos.py --summary <run t> --asked-by "operator, <date>: <words>"."""
    from hub import slackpost
    path = RUNS / f"{t}.json"
    run = json.loads(path.read_text())
    if (run.get("slack") or {}).get("posted") and not run.get("withdrawn"):
        return {"run": run.get("t"), "already_posted": True}
    run["slack"] = slackpost.post_text(summary_text(run, slackpost._site()), asked_by=asked_by)
    run["tried_s"] = time.time()
    if run["slack"].get("posted"):
        run.pop("withdrawn", None)
    path.write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n")
    return {"run": run.get("t"), "slack": run["slack"]}


def run_summary(t: float, member: str, text: str, video_ids: list[str]) -> Path:
    """Keep a run's text summary (written by the videos' maker, in Japanese) until the run's videos are posted."""
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{t}.json"
    path.write_text(json.dumps({"t": t, "member": member, "text": text.strip(), "videos": video_ids,
                                "queued_s": time.time()}, indent=1, ensure_ascii=False) + "\n")
    return path


def _manifest(vid: str) -> dict:
    try:
        return json.loads((VIDEOS / vid / "manifest.json").read_text())
    except (OSError, ValueError):
        return {}


def summary_text(run: dict, site: dict) -> str:
    """The summary as it is posted: the maker's lines, then where the run's videos are (the channels as Slack
    links, so no site's channel names are written into any prompt)."""
    kinds = {"fail" if _manifest(v).get("outcome") == "fail" else "success" for v in run.get("videos") or []}
    where = {k: f"<#{video_channel(site, k)}>" for k in sorted(kinds) if video_channel(site, k)}
    if len(where) == 2:
        line = f"動画：うまくいった部分は {where['success']}、失敗した部分は {where['fail']} にあります。"
    elif where:
        line = f"動画は {next(iter(where.values()))} にあります。"
    else:
        return run["text"]
    return f"{run['text']}\n{line}"


def post_run_summaries(now: float | None = None) -> list[dict]:
    """Operator, 2026-12-06: only the summary goes to the lab channel. Once every video of a run is in Slack, the
    run's text summary is posted there, once. A post that did not go through is tried again SUMMARY_RETRY_S later.
    A plain video (the maker queued nothing) has no summary written for it: the lab channel gets nothing then."""
    from hub import slackpost
    now = now or time.time()
    done = []
    if slackpost.lab_channel_waits(slackpost._site()):  # operator, 2026-12-06: only when asked (post_run_summary)
        return done
    for path in sorted(RUNS.glob("*.json")) if RUNS.is_dir() else []:
        try:
            run = json.loads(path.read_text())
        except ValueError:
            continue
        if not run.get("text") or (run.get("slack") or {}).get("posted") or run.get("withdrawn") \
                or now - float(run.get("tried_s") or 0) < SUMMARY_RETRY_S:
            continue
        videos_of_run = run.get("videos") or []
        if not videos_of_run or not all((_manifest(v).get("slack") or {}).get("posted") for v in videos_of_run):
            continue
        try:
            run["slack"] = slackpost.post_text(summary_text(run, slackpost._site()))
        except Exception as exc:                        # noqa: BLE001 - tried again on a later pass
            run["slack"] = {"posted": False, "error": str(exc)[:160]}
        run["tried_s"] = now
        path.write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n")
        done.append({"run": run.get("t"), "slack": run["slack"]})
    return done


def auto_requests(now: float | None = None, maker=None) -> list[dict]:
    """A task that ended with success, partial or fail, AUTO_AFTER_S ago and with its look back over: Claude on the
    operator's account makes its videos (hub/videomaker.py; operator, 2026-12-03: 「誰のcodexセッションであれ私の
    アカウントのclaudeが作る」), one run at a time. If that run queues nothing, a plain video is queued instead.
    Failures are filmed from the day this began (2026-12-06, kept as "fail_since" beside the seen outcomes): the
    failures reported before it get no video now."""
    from hub import reflect, videomaker
    maker = maker or videomaker
    now = now or time.time()
    try:
        seen = json.loads(SEEN.read_text())
    except (OSError, ValueError):
        seen = {"since": now}
    seen.setdefault("fail_since", now)
    queued = [json.loads(p.read_text()) for p in JOBS.glob("*.json")] if JOBS.is_dir() else []
    out = []
    for rec in maker.finish_runs({q.get("for_outcome") for q in queued if q.get("for_outcome") is not None}):
        job = build_job(rec["member"], str(rec.get("task") or ""), rec["t"],
                        summary=[str(rec.get("summary") or "")[:300]] if rec.get("summary") else None)
        if rec.get("outcome"):
            job["outcome"] = rec["outcome"]
        if job["cameras"]:
            out.append(request(job))                     # Claude's run queued nothing: the plain video
    for d in _lines(STATE / "outcomes.jsonl"):
        t = float(d.get("unix_s", 0))
        if d.get("outcome") not in VIDEO_OUTCOMES or t < seen["since"] or str(t) in seen or now - t < AUTO_AFTER_S:
            continue
        if d.get("outcome") == "fail" and t < seen["fail_since"]:
            continue
        member = d.get("member") or ""
        if any(float(m["unix_s"]) - 5 <= t for m in reflect.open_look_backs(member)):
            continue                                    # reported while a look back is open: decide once it is over
        if reflect.look_back_outcome(member, str(d.get("task") or ""), t):
            seen[str(t)] = True
            continue                                    # about a look back, not a task (2026-12-03)
        _, arms = lease_window(member, t, d.get("arms"))
        if not arms:
            seen[str(t)] = True
            continue                                    # no arm was used: nothing to film
        if any(q.get("member") == member and q["start"] - PAD_S <= t <= q["end"] + AUTO_AFTER_S
               and set(q.get("arms") or arms) & set(arms) for q in queued):
            seen[str(t)] = True
            continue                                    # a video of these arms covering it is already queued (the
            #                                             other table's run at the same time is not: 2026-12-08)
        if maker.running():
            break                                       # one at a time; this outcome waits for the next pass
        rec = maker.start(t, member)
        rec.update(task=d.get("task"), summary=d.get("summary"), outcome=d.get("outcome"))
        (maker.MAKERS / f"{t}.json").write_text(json.dumps(rec, indent=1))
        seen[str(t)] = "claude"
        out.append({"claude_making": t, "member": member})
        break
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(seen))
    return out


def watch(interval_s: float = 30.0) -> None:
    while True:
        try:
            auto_requests()
            for sent in post_waiting():
                print(json.dumps({"posted_held_video": sent}, default=str), flush=True)
            for sent in post_run_summaries():
                print(json.dumps({"posted_run_summary": sent}, default=str), flush=True)
            for path in sorted(JOBS.glob("*.json")) if JOBS.is_dir() else []:
                job = json.loads(path.read_text())
                if job.get("status") != "queued":
                    continue
                if _arms_busy(job.get("arms") or []) and time.time() - job["queued_s"] < WAIT_FOR_ARMS_S:
                    continue
                if time.time() - job["queued_s"] < RECORDING_WAIT_S and unfinished_recordings(job):
                    continue                            # the run's last minutes are still being written
                outcome = job_outcome(job)
                if outcome not in VIDEO_OUTCOMES:
                    if time.time() - job["queued_s"] < OUTCOME_GRACE_S and outcome is None:
                        continue                        # the outcome may still be reported
                    job.update(status="skipped", outcome=outcome, skipped_note=(
                        "a video is posted by its outcome (success, partial or fail; operator, 2026-12-06); "
                        f"this task's outcome: {outcome or 'none reported'}"))
                    path.write_text(json.dumps(job, indent=1, ensure_ascii=False, default=str) + "\n")
                    print(json.dumps({"skipped": job["id"], "outcome": outcome}), flush=True)
                    continue
                print(json.dumps({"rendering": job["id"]}), flush=True)
                try:
                    print(json.dumps({"made": render(path)}, ensure_ascii=False, default=str), flush=True)
                except Exception as exc:                # noqa: BLE001 - one bad job does not stop the queue
                    job.update(status="failed", error=f"{type(exc).__name__}: {exc}"[:300])
                    path.write_text(json.dumps(job, indent=1, ensure_ascii=False, default=str) + "\n")
                break                                   # one at a time
        except Exception as exc:                        # noqa: BLE001
            print(json.dumps({"error": str(exc)[:200]}), flush=True)
        time.sleep(interval_s)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--job", type=Path, help="queue this job file")
    ap.add_argument("--post", metavar="ID", help="post this drawn video (held for a look, or refused by Slack before)")
    ap.add_argument("--summary", metavar="T", help="post this run's kept summary to the lab channel (state/videos/runs/<T>.json)")
    ap.add_argument("--asked-by", default="", help="with --summary: who asked for the post and their words")
    a = ap.parse_args()
    if a.watch:
        watch()
    elif a.summary:
        print(json.dumps(post_run_summary(a.summary, a.asked_by), indent=1, ensure_ascii=False, default=str))
    elif a.post:
        print(json.dumps(post_made(a.post), indent=1, ensure_ascii=False, default=str))
    elif a.job:
        print(json.dumps(request(json.loads(a.job.read_text())), indent=1))
    else:
        for m in _lines(INDEX):
            print(f"{m['made']}  {m['id']}  {m.get('duration_s')} s  {m['video']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
