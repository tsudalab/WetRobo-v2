"""Task videos are made by Claude on the operator's account, whoever's agent did the task.

Operator, 2026-12-03: 「動画を作るのはclaudeがやる」, 「誰のcodexセッションであれ私のアカウントのclaudeが作る」, and the
last page shows what the run taught and what was changed because of it. When a task ends with success, partial or
fail (and its look back is over), the video watcher (hub/videos.py) calls start(t): Claude Code headless, in the hub,
reads the facts of the run (`python3 hub/videomaker.py facts <t>`: the outcome, the lease window and arms, the marked
events, the agent's own messages and tool calls in order, its look back and what that look back committed), reads the
session record and run folders as it needs, writes the title, chapters, result and last page for people, and queues
the job (`python3 hub/videomaker.py make <t>`). It may only read and run those commands. If its run ends without
queuing a video, the watcher queues the plain one, so a video still appears. One run at a time; a run survives a
restart of the watcher (its output goes to a file, its pid is recorded).

Operator, 2026-12-06: a run is cut into the part that worked, as a video of the task it achieved (a run that set out
to open a cap and got the tube out of its rack before failing at the cap gives "Taking a tube out of its rack", a
success), and the part that failed, as a failure video. `make` therefore takes several videos for one run, each with
its own window, title and outcome, and the run's summary in Japanese: the videos go to the success and the fail
channel, the summary alone to the lab channel (hub/videos.py).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MAKERS = ROOT / "state" / "videos" / "makers"
RUN_TIMEOUT_S = 2400.0
CLAUDE = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
# It writes one file, the videos' JSON, and queues from it. Until 2026-12-07 it was told to queue with a heredoc
# (`make <t> <<'EOF' {json} EOF`): Claude Code refuses a heredoc holding JSON under a Bash(...) rule, so the run of
# the left-table cap retry wrote both videos and could queue neither, and the plain video went out instead.
ALLOWED_TOOLS = ["Read", "Glob", "Grep", "Bash(python3 hub/videomaker.py facts:*)",
                 "Bash(python3 hub/videomaker.py still:*)", "Bash(python3 hub/videomaker.py make:*)",
                 "Bash(git log:*)", "Bash(git show:*)",
                 "Write(state/videos/makers/**)", "Edit(state/videos/makers/**)"]
LOOK_BACK_START = "WetRobo: before you finish, look back"

PROMPT = """Make the videos of a robot run for the lab's Slack, from what really happened. You are Claude on the \
operator's account; the run was done by {member}'s coding agent.

1. Run `python3 hub/videomaker.py facts {t}`: the task, its outcome, the lease window and the arms, the events marked \
during the run, the agent's own messages and tool calls in order (local times), its look back and what the look back \
changed, and where the session record and the run folders are.
2. Read what you need from the session record and the run folders to understand what happened, in order.
3. Cut the run into parts (operator, 2026-12-06). A part that worked is a video of the task it achieved, named as \
that task; the part that failed is a failure video. A run that set out to open a tube's cap, got the tube out of \
its rack and then failed at the cap gives two videos: "Taking a tube out of its rack" (success) and "Opening the \
cap" (fail). A run that worked to its end is one video (success, or partial when the goal was met in part); a run \
in which nothing was achieved is one video (fail). Cut only where the run really reached something a person would \
call done (an object out, in, open, closed, carried to where it was wanted), whatever outcome the agent reported \
for the whole run. A failure inside a part that worked in the end stays in that part.
4. Write one JSON object {{"videos": [...], "summary_ja": "..."}}. Each video, in time order:
   - "title": what this part did, in plain words, like "Taking a tube out of its rack" (no ids);
   - "title_ja": the same title in Japanese, for the video's line in Slack;
   - "outcome": "success", "partial" or "fail";
   - "from", "to": "HH:MM:SS" (local), where this part begins and ends; the next part begins where this one ends. \
The first may leave out "from" and the last "to": the run's own ends are used;
   - "summary": one sentence of this part;
   - "chapters": 3 to 10, in time order, each {{"start": "HH:MM:SS" (local time it begins), "title": a few words, \
"status": one or two sentences of what happened in it, failures included, "next": the next chapter's title}};
   - "result": one or two sentences: what was achieved and what went wrong (a list of two short paragraphs \
when there is more to say: the result page shows three lines of each);
   - "look_back": the last page, 2 to 6 items {{"point": what this part taught (from the look back and the \
failures), "change": what was changed because of it (the look back's changes, in plain words) or "nothing changed \
yet"}}. Something still being worked on is "in progress", not done.
   - "cover": the cover is the decisive moment, zoomed (operator, 2026-12-03): the moment that shows the point of \
the task (the object up in the fingers, the cap coming off, the tube going into the hole). Run `python3 \
hub/videomaker.py still {t} HH:MM:SS <camera>` for the cameras that saw it (lease arms' table: head and phone5 on the \
right, front and side on the left); it saves the picture as the video shows it with a grid of tenths and prints \
its path. Look at it and give {{"at": "HH:MM:SS", "camera": "<the best one>", "box": [x0, y0, x1, y1]}}: fractions \
of that picture, a box around the hand and the object, about a fifth to a third of the picture wide.
   Plain English for people who were not there: no file paths, session ids or code names unless they help; nothing \
about any paper; no person's name.
   "summary_ja": the run's summary for the lab channel, which gets these words and no video: Japanese, 5 to 10 short \
plain lines (a first line in *bold* saying what the run was, then what worked, what failed and why, what was \
changed because of it, what is still open). No person's name, no address or link, nothing about any paper. Do not \
say where the videos are: the hub adds that line.
5. Queue them: write the JSON with the Write tool to `state/videos/makers/{t}.spec.json`, then run \
`python3 hub/videomaker.py make {t} --from state/videos/makers/{t}.spec.json` (no heredoc, no pipe: they are \
refused). If it reports an error, nothing was queued: fix the file and run it again.
Write no other file, do not move any arm, post nothing. End with one line: QUEUED: <the ids it printed>."""


NOTES = ROOT / "site" / "video_notes.md"      # this lab's own words on what it wants videos of (not hub code)
NOT_WANTED = """

The lab's own notes on videos (they decide which parts become videos):
{notes}
A part the notes say is not wanted gets no video: leave it out of "videos", and do not cut a larger part so that \
such a piece stands alone. When nothing of the run is wanted, write {{"videos": [], "no_video": "<one sentence: why>"}} \
and run the same `make` command: nothing is drawn or posted, and no plain video follows. End with: QUEUED: none."""


def prompt(member: str, t: float) -> str:
    """The maker's instructions, with the site's notes on what is wanted when it has any."""
    try:
        notes = NOTES.read_text().strip()
    except OSError:
        notes = ""
    return PROMPT.format(member=member, t=t) + (NOT_WANTED.format(notes=notes) if notes else "")


# ---- what happened --------------------------------------------------------------------------------------------------
def outcome_at(t: float) -> dict:
    from hub import videos
    near = [d for d in videos._lines(ROOT / "state" / "outcomes.jsonl") if abs(float(d.get("unix_s", 0)) - t) < 2.0]
    if not near:
        raise KeyError(f"no outcome reported at {t}")
    return min(near, key=lambda d: abs(float(d["unix_s"]) - t))


def _local(t: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t))


ASKED_ARM = re.compile(r'acquire_arm\(\{[^)]{0,300}?\barm\W{1,6}(\w+)')     # tools.mcp__wetrobo__acquire_arm({arm:"arm4",


def codex_session(member: str, start: float, end: float, arms: list | None = None) -> Path | None:
    """The Codex session record (anyone's that this account can read) with the most records in [start, end], one
    working in the member's workspace first. With `arms`, a session that asked for other arms and none of these
    is another run's (one member's two sessions on the two tables at once, 2026-12-08) and is not taken."""
    from hub import registry, videos
    files = glob.glob(os.path.expanduser("~/.codex/sessions/*/*/*/rollout-*.jsonl"))
    files += glob.glob("/home/*/.codex/sessions/*/*/*/rollout-*.jsonl")
    names = [a["name"] for a in registry.arms()] if arms else []
    best, score = None, 0
    for f in set(files):
        try:
            if os.path.getmtime(f) < start - 600:
                continue
            asked = set()
            with open(f, errors="replace") as handle:
                head = handle.readline()
                n = 0
                for raw in handle:
                    ts = videos._iso(json.loads(raw).get("timestamp", "")) if '"timestamp"' in raw else None
                    n += 1 if ts and start <= ts <= end else 0
                    if names and "acquire_arm(" in raw and "tool_call_output" not in raw:
                        asked |= set(ASKED_ARM.findall(raw)) & set(names)       # the calls it made, not their results
        except (OSError, ValueError):
            continue
        if arms and asked and not asked & set(arms):
            continue
        n *= 2 if f"workspaces/{member}" in head else 1
        if n > score:
            best, score = Path(f), n
    return best


def look_back_of(session: Path) -> list[str]:
    """The agent's messages after the hub asked it to look back."""
    out, on = [], False
    try:
        handle = open(session, errors="replace")
    except OSError:
        return out
    with handle:
        for raw in handle:
            try:
                p = json.loads(raw).get("payload") or {}
            except ValueError:
                continue
            if p.get("type") != "message":
                continue
            text = " ".join(c.get("text", "") for c in p.get("content") or [] if isinstance(c, dict)).strip()
            if p.get("role") == "user" and LOOK_BACK_START in text:
                on = True
            elif on and p.get("role") == "assistant" and text:
                out.append(text[:1500])
    return out


def facts(t: float) -> dict:
    from hub import leases, reflect, videos
    d = outcome_at(t)
    member = str(d.get("member") or "")
    start, arms = videos.lease_window(member, t, d.get("arms"))
    purposes = [r[0] for r in leases.connect().execute(
        "SELECT detail FROM events WHERE holder = ? AND kind = 'acquire' AND unix_s BETWEEN ? AND ?",
        (member, start - 5, t)).fetchall() if r[0]]
    session = codex_session(member, start, t, arms)
    sid = session.stem.split("-", 6)[-1] if session else ""
    timeline = videos.read_session(session, start, t + 60, []) if session else {}
    events = sorted(videos.outcome_events(start, t + 60, member, arms) + videos.clip_events(start, t + 60, member, arms),
                    key=lambda e: e["t"])           # this run's: the other table's run of the same member has its own
    changes = [{"unit": c["unit"], "summary": c["summary"], "made": c["made"], "status": c["status"]}
               for c in reflect.changes().values() if sid and sid in str(c.get("session", ""))]
    ws = ROOT / "workspaces" / member / "work"
    runs = sorted({str(Path(p).parent.parent.relative_to(ws)) for p in glob.glob(str(ws / "*" / "*" / "*" / "*" / "report.json"))
                   if start - 60 <= os.path.getmtime(p) <= t + 600})[:12] if ws.is_dir() else []
    return {
        "outcome_t": t, "day": time.strftime("%Y-%m-%d", time.localtime(t)), "member": member,
        "task": d.get("task"), "outcome": d.get("outcome"), "summary": d.get("summary"), "hindsight": d.get("hindsight"),
        "lease": {"from": _local(start), "from_unix": start, "to": _local(t), "arms": arms, "purposes": purposes},
        "marked_events": [{"at": _local(e["t"]), "kind": e["kind"], "text": e["text"]} for e in events],
        "agent_messages": [{"at": _local(m["t"]), "text": m["text"]} for m in timeline.get("messages", [])],
        "tool_calls": [{"at": _local(c["t"]), "text": str(c.get("text", ""))[:160]} for c in timeline.get("tools", [])][:200],
        "look_back": {"messages": look_back_of(session) if session else [], "changes": changes},
        "session_record": str(session) if session else None, "workspace": str(ws), "run_folders": runs,
    }


def still(t: float, at, camera: str) -> str:
    """The picture of `camera` at `at` as the video shows it (turned the way people see it), with a grid of tenths,
    saved as a PNG; returns its path. For choosing the cover's zoom box."""
    import cv2
    from hub import taskvideo, videos
    when = _when(at, t)
    srcs = videos.sources([camera], when - 120, when + 120)
    job = taskvideo.normalize({"start": when - 120, "end": when + 120, "cameras": [camera], "sources": srcs})
    cam = taskvideo.make_cameras(job)[camera]
    got = cam.at(when)
    if got is None:
        raise ValueError(f"no picture from {camera} at {at}")
    img = got[1].copy()
    h, w = img.shape[:2]
    for k in range(1, 10):
        x, y = int(w * k / 10), int(h * k / 10)
        cv2.line(img, (x, 0), (x, h), (0, 255, 255), 1)
        cv2.line(img, (0, y), (w, y), (0, 255, 255), 1)
        cv2.putText(img, f"{k / 10:.1f}", (x + 3, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        cv2.putText(img, f"{k / 10:.1f}", (3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
    out = MAKERS / "stills" / f"{int(t)}-{camera}-{str(at).replace(':', '')}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img)
    return str(out)


# ---- the job --------------------------------------------------------------------------------------------------------
def _when(value, day_of: float) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    hh, mm, ss = (int(x) for x in str(value).strip().split(":"))
    base = datetime.datetime.fromtimestamp(day_of).replace(hour=hh, minute=mm, second=ss, microsecond=0)
    # The clock time nearest the run's end, on whichever day that is: a run that ends just after midnight had its
    # 23:58 moments put a day later (2026-12-12 00:07, the cover of a part cut out of a run that crossed midnight).
    return min((base + datetime.timedelta(days=d) for d in (-1, 0, 1)),
               key=lambda c: abs(c.timestamp() - day_of)).timestamp()


OUTCOME_WORDS = {"success": "worked", "partial": "worked in part", "fail": "did not work"}


def part_job(t: float, f: dict, part: dict) -> dict:
    """The job of one video: the whole run, or the part of it from part["from"] to part["to"], with its own title
    and outcome."""
    from hub import videos
    outcome = str(part.get("outcome") or f["outcome"] or "")
    if outcome not in videos.VIDEO_OUTCOMES:
        raise ValueError(f"\"outcome\" of {part.get('title')!r} is {outcome!r}: it is one of {list(videos.VIDEO_OUTCOMES)}")
    # the run's own ends get the usual margin; where the maker cut, the next part begins
    start = _when(part["from"], t) if part.get("from") else f["lease"]["from_unix"] - videos.PAD_S
    end = _when(part["to"], t) if part.get("to") else t + videos.PAD_S
    chapters = [{**c, "start": _when(c["start"], t)} for c in part.get("chapters") or []]
    session = f["session_record"]
    result = part.get("result") or []
    job = videos.build_job(f["member"], str(f["task"] or part.get("title") or ""), end,
                           title=str(part.get("title") or ""), summary=[str(part["summary"])] if part.get("summary") else None,
                           chapters=chapters or None,
                           result=[str(r) for r in (result if isinstance(result, list) else [result])] or None,
                           start=start, arms=f["lease"]["arms"] or None, pad_s=0.0,
                           session=Path(session) if session else None, look_back=part.get("look_back") or None)
    cover = part.get("cover") or {}
    if cover.get("at"):
        job["cover_t"] = _when(cover["at"], t)
    if cover.get("camera") in job["cameras"]:
        job["cover_cameras"] = [cover["camera"]] + [c for c in job["cameras"] if c != cover["camera"]]
    if cover.get("box"):
        job["cover_zoom"] = [float(v) for v in cover["box"]]
    if not cover.get("at") and not part.get("to"):
        job["cover_t"] = min(job["cover_t"], t)         # no later than the report: the margin after it may be unfilmed
    job.update(made_by="claude", for_outcome=t, outcome=outcome, subtitle=f"{job['subtitle']} · {OUTCOME_WORDS[outcome]}")
    if part.get("title_ja"):
        job["title_ja"] = str(part["title_ja"])
    return job


def make(t: float, spec: dict) -> dict:
    """Queue the run's videos: spec["videos"], one per part of the run (a spec that is itself one video, as before
    2026-12-06, is the whole run with the outcome it reported), and keep spec["summary_ja"] for the lab channel.
    Every job is built before any is queued: an error queues nothing."""
    from hub import videos
    if spec.get("no_video") and not spec.get("videos"):       # the lab wants no video of this run (site/video_notes.md)
        MAKERS.mkdir(parents=True, exist_ok=True)
        (MAKERS / f"{t}.skip").write_text(str(spec["no_video"])[:500])
        return {"queued": [], "no_video": str(spec["no_video"])[:500], "note": "nothing is drawn or posted"}
    f = facts(t)
    parts = spec.get("videos") or [spec]
    jobs = [part_job(t, f, part) for part in parts]
    if not all(job["cameras"] for job in jobs):
        return {"queued": False, "note": "no recording covers " + ", ".join(
            repr(job["title"]) for job in jobs if not job["cameras"])}
    for k, job in enumerate(jobs):
        job["part"] = [k + 1, len(jobs)]
        if spec.get("hold_post"):
            job["hold_post"] = True
    queued = [videos.request(job) for job in jobs]
    out = {"queued": [q["queued"] for q in queued], "jobs": [q["job"] for q in queued],
           "note": "each is drawn when the arms the task used are free, then posted to the Slack channel of its outcome"}
    if str(spec.get("summary_ja") or "").strip():
        out["summary"] = str(videos.run_summary(t, f["member"], str(spec["summary_ja"]), out["queued"]))
        out["note"] += "; the summary goes to the lab channel once they are posted"
    return out


# ---- one run of Claude Code -----------------------------------------------------------------------------------------
def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def running() -> dict | None:
    for path in sorted(MAKERS.glob("*.json")) if MAKERS.is_dir() else []:
        rec = json.loads(path.read_text())
        if rec.get("status") == "running":
            return rec
    return None


def start(t: float, member: str, spawn=None) -> dict:
    MAKERS.mkdir(parents=True, exist_ok=True)
    rec = {"t": t, "member": member, "started_s": time.time(), "status": "running",
           "output": str(MAKERS / f"{t}.out.json"), "prompt": prompt(member, t)}
    if spawn is None:
        out = open(rec["output"], "w")
        # `python3` in the maker's shell is not the hub's interpreter (no OpenCV: `still` failed on 2026-12-07);
        # the commands it runs find the hub's one here and start again under it (_hub_python)
        env = {**os.environ, "WETROBO_PYTHON": sys.executable}
        p = subprocess.Popen([CLAUDE, "-p", rec["prompt"], "--output-format", "json", "--permission-mode", "acceptEdits",
                              "--allowedTools", *ALLOWED_TOOLS], cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=env)
        rec["pid"] = p.pid
    else:
        rec["pid"] = spawn(rec)
    (MAKERS / f"{t}.json").write_text(json.dumps(rec, indent=1))
    return rec


def finish_runs(queued_for: set) -> list[dict]:
    """Runs that ended: marked done; returned are those that queued nothing (the watcher makes the plain video)."""
    plain = []
    for path in sorted(MAKERS.glob("*.json")) if MAKERS.is_dir() else []:
        if path.name.endswith((".out.json", ".spec.json")):
            continue                                    # the maker's own files, not a run's record
        try:
            rec = json.loads(path.read_text())
        except ValueError:
            continue                                    # being written: the next pass reads it (2026-12-10: 141
            #                                             passes of the watcher ended here and drew nothing)
        if rec.get("status") != "running":
            continue
        if _alive(int(rec["pid"])) and time.time() - rec["started_s"] < RUN_TIMEOUT_S:
            continue
        if _alive(int(rec["pid"])):
            try:
                os.killpg(int(rec["pid"]), 15)
            except OSError:
                pass
            rec["timed_out"] = True
        skip = MAKERS / f"{rec['t']}.skip"
        rec["status"] = "done" if rec["t"] in queued_for else "no video wanted" if skip.is_file() else "no video queued"
        if skip.is_file():
            rec["no_video"] = skip.read_text()
        rec["done_s"] = time.time()
        path.write_text(json.dumps(rec, indent=1))
        if rec["status"] == "no video queued":
            plain.append(rec)
    return plain


def _hub_python(argv) -> None:
    """Start again under the hub's interpreter when this one cannot read pictures (no OpenCV): the one the watcher
    named (WETROBO_PYTHON), else the hub environment's under the home folder."""
    try:
        import cv2  # noqa: F401
        return
    except ImportError:
        pass
    found = sorted(Path.home().glob("miniforge3/envs/robot-test/bin/python3"))
    python = os.environ.get("WETROBO_PYTHON") or (str(found[0]) if found else "")
    if python and os.path.exists(python) and os.path.realpath(python) != os.path.realpath(sys.executable) \
            and not os.environ.get("WETROBO_PYTHON_TRIED"):
        os.environ["WETROBO_PYTHON_TRIED"] = "1"
        os.execv(python, [python, str(Path(__file__).resolve()), *(sys.argv[1:] if argv is None else argv)])


def main(argv=None) -> int:
    _hub_python(argv)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["facts", "still", "make"])
    p.add_argument("t", type=float, help="the outcome's unix time")
    p.add_argument("at", nargs="?", help="still: HH:MM:SS")
    p.add_argument("camera", nargs="?", help="still: the camera")
    p.add_argument("--json", help="the video as JSON (else read from --from, else stdin)")
    p.add_argument("--from", dest="from_file", type=Path, help="make: a file holding the videos' JSON")
    a = p.parse_args(argv)
    if a.what == "facts":
        print(json.dumps(facts(a.t), indent=1, ensure_ascii=False, default=str))
        return 0
    if a.what == "still":
        print(still(a.t, a.at, a.camera))
        return 0
    spec = json.loads(a.json if a.json else a.from_file.read_text() if a.from_file else sys.stdin.read())
    print(json.dumps(make(a.t, spec), indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
