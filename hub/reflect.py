"""When an agent finishes a task, it looks back and changes the lab's code before it stops.

The operator (2026-12-02): after each session, the agent should reflect and edit the APIs it used: "this was not
needed, it even got in the way, so remove it", "I should have done this from the start", so that the lab does not
live through the same failure again. Everyone's agents, Codex and Claude Code.

This is the Stop hook. When the agent is about to end its turn, and since the last time it was asked it has
finished a piece of bench work (it called report_outcome, release_arm or release_table) after at least MIN_CALLS
tool calls, the hook answers "not yet" with what to do; the second Stop of that turn always goes through, so it
asks once. In an interactive session Stop comes after every answer, which is why it waits for those markers rather
than asking every time.

What a look back changes is marked and settled by use (operator, 2026-12-02), and since 2026-12-07 a change to
a unit's *code* waits in the workspace it was made in until that unit's own step has worked on the bench:

- after the look back, the commits the agent made are recorded per unit as a change "untried" (changes.json);
- the next agent that runs one of those units is told, once (hub/notice.py), and so is find_api;
- each unit's own result is recorded, apart from the task's outcome (unit_result, or `units` in report_outcome:
  worked | failed; unit_results.jsonl). A task is an hour of many steps and ends in one word: on 2026-12-06 and
  12-07 the holding arm lifted the tube into the turner's reach (hold_point) in runs that then failed at the cap
  grasp, and the change to that unit was counted as "failed after" with the rest;
- a change is settled by its unit's own result where one was given (worked confirms it, failed counts against
  it), by a drill of the unit that passed every trial, or by a task that succeeded. A task that failed without
  a word about the unit leaves the change "used, run failed": tried, not judged;
- until a change to code is confirmed, its unit is not offered to the lab's common tree at release
  (held_units; hub/promote.offer_changed). The member's own next run uses it - that is the try. Changes to words
  only (SKILL.md, "Hindsight") are shared as before. Operator, 2026-12-07, after five days in which 29 code
  changes were shared untried and none was followed by a success: "do it" (hold code until it has worked);
- any change can be undone with one command, and `report` counts what became of them, per change and per unit.

    python3 hub/reflect.py hook [member]       (the hook: the hook's JSON on stdin)
    python3 hub/reflect.py check TRANSCRIPT    (would it ask, for this session record?)
    python3 hub/reflect.py report              (changes made by looking back, and what became of them; per unit:
                                                how often its own step worked, how often it was used)
    python3 hub/reflect.py result UNIT worked|failed [--note ...] [--by NAME]     (a person saying what they saw)
    python3 hub/reflect.py recheck             (statuses computed again from the recorded uses and results)
    python3 hub/reflect.py revert CHANGE_ID    (undo one, in the workspace it was made in)
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "reflect"
LOG = STATE / "log.jsonl"

CHANGES = STATE / "changes.json"   # {id: change}: what each look back changed, and what became of it
DRILLS = ROOT / "state" / "drills"             # api/tasks/drill: one line per trial


def _results_file() -> Path:
    """One line each time a unit's own step worked or failed on the bench."""
    return STATE / "unit_results.jsonl"


OPEN = ("untried", "used, run failed", "failed after")      # a change no bench result has confirmed yet
DRILL_PASS = 3                     # a drill run after a change confirms it when all of at least this many trials passed
MIN_CALLS = 10                     # a turn that only answered a question is not a task to look back on
DONE = re.compile(r"(?<![A-Za-z0-9])(report_outcome|release_arm|release_table)\b")   # also mcp__wetrobo__release_arm

PROMPT = """WetRobo: before you finish, look back at this task and change the lab's code so that the next agent \
does not live through it again (the operator's rule for every agent, 2026-12-02). Read your own session from the \
start, then:
1. What was not needed, or got in the way (a step that only cost turns, a check that stopped work that was fine, \
an option nobody should have to set): remove it from the unit you used, or make it the non-default.
2. What you should have done from the start (the approach that finally worked, the measurement you ended up \
needing, the order of the steps): make it the API's default or its first step.
3. Each failure: its cause and what to do instead, written where the next agent will read it: the unit's \
SKILL.md, a section "Hindsight" (date, what happened, what to do instead). report_outcome alone is not enough.
4. What a unit needed of the arm and did not find (a value in its profile, a table built for another arm, a \
recorded fact): add it to the unit's needs.json (hub/readiness.py says how), so the next agent is told when it \
takes the arm, not at the step that needs it.
Edit the units you used in your workspace and run their tests. Words (SKILL.md) are shared when you release the \
arm. A change to a unit's code stays in this workspace until that unit's own step has worked on the bench once \
after it (the next task that uses it says so with unit_result; a passing drill counts too): keep each code change \
small and to one cause, and prefer removing to adding. Leave the edits in place: the hub commits them when you \
stop (a sandbox cannot write .git; do not use submit_work for this, it claims a task works). Do not add limits or \
refusal checks. Do not call unit_result while looking back: nothing has been tried yet. If nothing applies, say \
so in one line and finish.
This look back is not a task: do not call report_outcome or make_task_video for it, and post nothing (the task's \
outcome is already reported; a second report would count, and be filmed, as another task)."""

# report_outcome called while looking back (Codex code mode: tools.mcp__wetrobo__report_outcome({...task:"..."})).
REPORTED = re.compile(r"report_outcome\W.{0,600}?\btask[\"']?\s*[:=]\s*[\"']([^\"']+)", re.S)
LOOK_BACK_OUTCOMES = STATE / "look_back_outcomes.jsonl"
OPEN_LOOK_BACK_S = 2 * 3600.0      # a look back not finished after this long is taken as over (the agent died)


def tool_calls(transcript: Path, start_line: int = 0) -> tuple[int, list[str], int]:
    """(number of tool calls, their texts, lines read) in a Codex or Claude Code session record from start_line."""
    texts, n, lines = [], 0, 0
    try:
        handle = open(transcript, errors="replace")
    except OSError:
        return 0, [], 0
    with handle:
        for lines, raw in enumerate(handle, 1):
            if lines <= start_line:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            p = d.get("payload") or {}
            if p.get("type") in ("function_call", "custom_tool_call"):              # Codex
                n += 1
                texts.append(f"{p.get('name', '')} {p.get('arguments') or p.get('input') or ''}"[:20000])
                continue
            message = d.get("message") if isinstance(d.get("message"), dict) else {}
            for block in message.get("content") or [] if isinstance(message.get("content"), list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use":   # Claude Code
                    n += 1
                    texts.append(f"{block.get('name', '')} {json.dumps(block.get('input'))}"[:20000])
    return n, texts, lines


# ---- what a look back changed --------------------------------------------------------------------------------
def _areas() -> list[str]:
    try:
        return list(json.loads((ROOT / "api" / "AREAS.json").read_text()))
    except (OSError, ValueError):
        return []


def unit_of(path: str, areas: list[str] | None = None) -> str | None:
    parts = Path(path).parts
    areas = areas if areas is not None else _areas()
    return f"{parts[0]}/{parts[1]}" if len(parts) >= 3 and parts[0] in areas else None


def changes() -> dict:
    try:
        return json.loads(CHANGES.read_text())
    except (OSError, ValueError):
        return {}


def _save_changes(all_: dict) -> None:
    CHANGES.parent.mkdir(parents=True, exist_ok=True)
    tmp = CHANGES.with_suffix(".tmp")
    tmp.write_text(json.dumps(all_, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(CHANGES)


def _git(cwd, *args) -> str:
    import subprocess
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=60)
    return r.stdout if r.returncode == 0 else ""


def last_words(transcript: Path) -> str:
    """The first line of the agent's last message in a Codex or Claude Code session record."""
    last = ""
    try:
        with open(transcript, errors="replace") as handle:
            for raw in handle:
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                p = d.get("payload") or {}
                if p.get("type") == "message" and p.get("role") == "assistant":
                    last = " ".join(c.get("text", "") for c in p.get("content") or [] if isinstance(c, dict)) or last
                m = d.get("message") if isinstance(d.get("message"), dict) else {}
                if m.get("role") == "assistant" and isinstance(m.get("content"), list):
                    last = " ".join(c.get("text", "") for c in m["content"] if isinstance(c, dict)
                                    and c.get("type") == "text") or last
    except OSError:
        return ""
    return next((line.strip() for line in last.splitlines() if line.strip()), "")


def commit_look_back(cwd: str, since_s: float, session: str = "", summary: str = "") -> str | None:
    """Commit what the look back edited in units and left uncommitted; returns the commit, or None.

    A Codex sandbox cannot write a workspace's .git (2026-12-03: the microtube look back edited
    carry/right-bottle-from-reviewed-cap and said "Commit was blocked because .git is read-only"; the two
    before it got their commits in through submit_work, which also claims a task works). The Stop hook runs
    outside the sandbox, so the hub commits here: only files inside units, changed since the look back began."""
    top = _git(cwd, "rev-parse", "--show-toplevel").strip()
    if not top:
        return None
    areas = _areas()
    files = []
    for line in _git(top, "status", "--porcelain", "--untracked-files=all").splitlines():
        path = line[3:].split(" -> ")[-1].strip().strip('"')
        full = Path(top) / path
        try:
            fresh = full.stat().st_mtime >= since_s
        except OSError:
            fresh = line[:2].strip() == "D"
        if path and unit_of(path, areas) and fresh:
            files.append(path)
    if not files:
        return None
    import subprocess
    subprocess.run(["git", "-C", top, "add", "-A", "--", *files], capture_output=True, timeout=60)
    message = (f"Look back: {summary.strip()[:180] or 'changes after the task'}\n\n"
               f"Committed by the hub after the look back of session {session} (its sandbox cannot write .git).")
    who = [] if _git(top, "config", "user.name").strip() else ["-c", "user.name=wetrobo-hub", "-c", "user.email=hub@wetrobo"]
    r = subprocess.run(["git", "-C", top, *who, "commit", "-q", "-m", message], capture_output=True, text=True, timeout=60)
    return _git(top, "rev-parse", "HEAD").strip() if r.returncode == 0 else None


def record_changes(cwd: str, since_s: float, session: str = "", member: str = "") -> list[str]:
    """The commits made in the workspace at cwd since since_s, as one change per unit they touched."""
    top = _git(cwd, "rev-parse", "--show-toplevel").strip()
    if not top:
        return []
    areas = _areas()
    by_unit: dict[str, dict] = {}
    for line in _git(top, "log", f"--since=@{int(since_s)}", "--format=%H %ct %s").splitlines():
        sha, _, rest = line.partition(" ")
        when, _, subject = rest.partition(" ")
        for f in _git(top, "show", "--name-only", "--format=", sha).split():
            unit = unit_of(f, areas)
            if not unit:
                continue
            c = by_unit.setdefault(unit, {"commits": [], "files": set(), "subject": subject, "unix_s": float(when)})
            if sha not in c["commits"]:
                c["commits"].append(sha)
            c["files"].add(f)
    all_ = changes()
    made = []
    for unit, c in by_unit.items():
        cid = f"{time.strftime('%Y%m%d')}-{unit.replace('/', '-')}-{c['commits'][0][:7]}"
        if cid in all_:
            continue
        code = sorted(f for f in c["files"] if not f.endswith(".md"))
        all_[cid] = {"id": cid, "unit": unit, "workspace": top, "member": member, "session": session,
                     "commits": c["commits"], "files": sorted(c["files"]), "code_changed": bool(code),
                     "summary": c["subject"][:200], "made_s": c["unix_s"],
                     "made": time.strftime("%Y-%m-%d %H:%M", time.localtime(c["unix_s"])),
                     "status": "untried" if code else "words only", "uses": []}
        made.append(cid)
    if made:
        _save_changes(all_)
    return made


def open_changes(unit: str | None = None) -> list[dict]:
    """Code changes from looking back that no bench result has confirmed yet."""
    return [c for c in changes().values() if c.get("status") in OPEN
            and (unit is None or c["unit"] == unit)]


# ---- each unit's own result ------------------------------------------------------------------------------------
def unit_results(unit: str | None = None, since_s: float = 0.0) -> list[dict]:
    rows = []
    try:
        lines = _results_file().read_text().splitlines()
    except OSError:
        return rows
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if (unit is None or r.get("unit") == unit) and float(r.get("unix_s") or 0) >= since_s:
            rows.append(r)
    return rows


def drill_passes(unit: str, since_s: float) -> list[dict]:
    """Drill runs of this unit after since_s in which every one of at least DRILL_PASS trials passed
    (api/tasks/drill: state/drills/<name>.jsonl, one line per trial)."""
    runs: dict[tuple, list] = {}
    for path in DRILLS.glob("*.jsonl"):
        try:
            lines = path.read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if str(r.get("unit") or "").rstrip("/").endswith(unit) and float(r.get("unix_s") or 0) > since_s:
                runs.setdefault((r.get("drill"), r.get("run")), []).append(bool(r.get("ok")))
    return [{"drill": d, "run": run, "ok": sum(oks), "trials": len(oks)} for (d, run), oks in runs.items()
            if len(oks) >= DRILL_PASS and all(oks)]


def _status(c: dict) -> str:
    """What became of a change, from what was recorded after it: its unit's own results first, then a passing
    drill, then the outcomes of the tasks that used it."""
    if c.get("status") == "reverted":
        return "reverted"
    if not c.get("code_changed", True):
        return "words only"
    made = float(c.get("made_s") or 0)
    own = [r.get("result") for r in unit_results(c["unit"], made + 1)]
    if own:
        return "confirmed" if own[-1] == "worked" else "failed after"       # the latest word on the unit decides
    if drill_passes(c["unit"], made):
        return "confirmed"
    outcomes = {u.get("outcome") for u in c.get("uses") or []}
    if "success" in outcomes:
        return "confirmed"
    return "used, run failed" if outcomes & {"fail", "gave_up", "partial"} else "untried"


def note_unit_result(unit: str, result: str, member: str = "", note: str = "", task: str = "", arm: str = "",
                     source: str = "agent") -> dict:
    """A unit's own step worked or failed on the bench, whatever became of the task: recorded, and the open
    changes of that unit are settled by it."""
    unit = (unit or "").strip().strip("/")
    if unit.count("/") != 1 or unit.split("/")[0] not in _areas():
        raise ValueError(f"name the unit as <area>/<unit> (areas: {', '.join(_areas())}); got {unit!r}")
    if result not in ("worked", "failed"):
        raise ValueError("result is worked or failed: did this unit's own step do its part on the bench?")
    rec = {"unix_s": round(time.time(), 1), "unit": unit, "result": result, "member": member, "task": task,
           "arm": arm, "note": (note or "").strip()[:600], "source": source}
    _results_file().parent.mkdir(parents=True, exist_ok=True)
    with _results_file().open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    all_, settled = changes(), []
    for c in all_.values():
        if c["unit"] == unit and c.get("status") in OPEN:
            new = _status(c)
            if new != c.get("status"):
                c["status"] = new
                settled.append({"id": c["id"], "status": new, "summary": c.get("summary", "")[:100]})
    if settled:
        _save_changes(all_)
    out = {"recorded": True, "unit": unit, "result": result}
    if settled:
        out["look_back_changes_settled"] = settled
        if result == "worked":
            out["note"] = (f"{unit} is no longer held: it is offered to the lab's common tree when you next release "
                           "an arm")
    return out


def held_units(workspace: str | Path) -> dict[str, list[str]]:
    """Units of this workspace with a code change from a look back that nothing on the bench has confirmed yet:
    {unit: [change ids]}. They are not offered to the common tree at release (hub/promote.offer_changed)."""
    top = str(Path(workspace).resolve())
    held: dict[str, list[str]] = {}
    all_, moved = changes(), False
    for c in all_.values():
        if c.get("status") not in OPEN or not c.get("code_changed", True):
            continue
        new = _status(c)                                 # a drill may have passed since
        if new != c.get("status"):
            c["status"], moved = new, True
            if new not in OPEN:
                continue
        if str(Path(c.get("workspace") or "").resolve()) == top:
            held.setdefault(c["unit"], []).append(c["id"])
    if moved:
        _save_changes(all_)
    return held


def used_units(texts: list[str]) -> set[str]:
    """The units whose code ran in these tool calls: a script inside one was executed, or a script or wrapper loaded
    it. A path that was only read, searched or written does not count (2026-12-04: the lid-closing run wrote its run
    records under cap/supported-cap-loop and was counted as a failed use of a change it never ran)."""
    areas = _areas()
    if not areas:
        return set()
    unit = r"(?<![\w-])(" + "|".join(map(re.escape, areas)) + r")/([A-Za-z0-9][\w.-]*)/"
    ran = [re.compile(r"(?:python3?|node)\s+(?:-[\w-]+\s+)*[^\s\"'`]*?" + unit),          # a script run from the unit
           re.compile(r"script[\"']?\s*[:=]\s*[\"'`][^\"'`]*?" + unit),                   # a wrapper told to run it
           re.compile(r"(?:require|import)\s*\(?\s*[\"'`][^\"'`]*?" + unit),             # JS loading a unit's file
           re.compile(r"sys\.path\.(?:insert|append)\([^)]*?" + unit)]                       # Python importing from it
    return {f"{a}/{u}" for t in texts for rx in ran for a, u in rx.findall(t)}


def recheck_uses(find_record=None) -> list[str]:
    """Run the rule of used_units again over every recorded use, from the session records: a use whose session
    did not run the unit is dropped and the change's status recomputed. Returns the ids that changed."""
    find_record = find_record or _session_record
    all_, changed = changes(), []
    for c in all_.values():
        uses = c.get("uses") or []
        if c.get("status") in ("reverted",) or not uses:
            continue
        kept = []
        for u in uses:
            record = find_record(u.get("session", ""))
            if record is None:
                kept.append(u)                       # nothing to check against: keep it
                continue
            _, texts, _ = tool_calls(record, 0)
            if c["unit"] in used_units(texts):
                kept.append(u)
        if len(kept) != len(uses):
            c["uses"] = kept
    for c in all_.values():                              # every status again, by the rule of _status
        new = _status(c)
        if new != c.get("status"):
            c["status"] = new
            changed.append(c["id"])
    if changed:
        _save_changes(all_)
    return changed


def _session_record(session: str) -> Path | None:
    import glob as _glob
    if not session:
        return None
    hits = _glob.glob(str(Path.home() / ".codex" / "sessions" / "*" / "*" / "*" / f"rollout-*{session}.jsonl"))
    hits += _glob.glob(f"/home/*/.codex/sessions/*/*/*/rollout-*{session}.jsonl")
    hits += _glob.glob(str(Path.home() / ".claude" / "projects" / "*" / f"{session}.jsonl"))
    return Path(hits[0]) if hits else None


OUTCOME = re.compile(r"report_outcome.{0,4000}?outcome[\"']?\s*[:=]\s*[\"'](success|partial|fail|gave_up)", re.S)


def outcome_of(texts: list[str]) -> str | None:
    found = [m.group(1) for t in texts for m in OUTCOME.finditer(t)]
    return found[-1] if found else None


def settle(units: set[str], outcome: str | None, session: str = "") -> list[dict]:
    """A finished task that used units with open changes: the use is recorded and each change's status follows
    from its unit's own result where one was given, else from the task's outcome (_status)."""
    if not units or not outcome:
        return []
    all_, touched = changes(), []
    for c in all_.values():
        if c["unit"] not in units or c.get("status") not in OPEN:
            continue
        if c.get("session") and c["session"] == session and not c.get("uses"):
            continue                                    # the run that made the change does not try it
        c.setdefault("uses", []).append({"unix_s": time.time(), "session": session, "outcome": outcome})
        c["status"] = _status(c)
        touched.append(dict(c))
    if touched:
        _save_changes(all_)
    return touched


def revert(change_id: str, by: str = "operator") -> dict:
    """Undo one change in the workspace it was made in: its unit's files as they were before its first commit,
    committed. Shared like any change when that member next releases an arm."""
    all_ = changes()
    c = all_.get(change_id)
    if c is None:
        raise KeyError(f"no change {change_id}")
    import subprocess
    ws, first = c["workspace"], c["commits"][0]
    for f in c["files"]:
        existed = subprocess.run(["git", "-C", ws, "cat-file", "-e", f"{first}^:{f}"],
                                 capture_output=True).returncode == 0
        if existed:
            _git(ws, "checkout", f"{first}^", "--", f)
        else:
            _git(ws, "rm", "-q", "--ignore-unmatch", "--", f)                 # the change added it
    _git(ws, "commit", "-q", "-m", f"Undo the look-back change {change_id} ({c['unit']}): {c['summary'][:80]}\n\n"
                                   f"Reverted by {by} with hub/reflect.py revert.")
    c.update(status="reverted", reverted_by=by, reverted_s=time.time())
    _save_changes(all_)
    return {"reverted": change_id, "unit": c["unit"], "workspace": ws}


def report() -> dict:
    all_ = list(changes().values())
    count: dict[str, int] = {}
    for c in all_:
        count[c["status"]] = count.get(c["status"], 0) + 1
    units: dict[str, dict] = {}
    for r in unit_results():
        row = units.setdefault(r["unit"], {"unit": r["unit"], "worked": 0, "failed": 0, "last": ""})
        row[r["result"]] = row.get(r["result"], 0) + 1
        row["last"] = f"{r['result']} {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['unix_s']))}"
    for c in all_:
        row = units.setdefault(c["unit"], {"unit": c["unit"], "worked": 0, "failed": 0, "last": ""})
        row["open_changes"] = row.get("open_changes", 0) + (c.get("status") in OPEN)
        row["used_in_runs"] = max(row.get("used_in_runs", 0), len({u.get("session") for u in c.get("uses") or []}))
    return {"changes": len(all_), "by_status": count,
            "by_unit": sorted(units.values(), key=lambda r: r["unit"]),
            "open": [{k: c.get(k) for k in ("id", "unit", "made", "member", "status", "summary")}
                     for c in all_ if c.get("status") in OPEN],
            "drills": drills()}


def drills() -> list[dict]:
    """What the bench has counted (api/tasks/drill): each drilled step's success rate per unit version, oldest
    first. A change to a unit shows as a new version; its rate beside the one before is the evidence a look
    back's change otherwise lacks (2026-12-05: no change had yet been followed by a success)."""
    try:
        if str(ROOT) not in sys.path:                    # run as a script, the hub is not on the path yet
            sys.path.insert(0, str(ROOT))
        from hub import apitree
        rows = apitree.unit_module("tasks/drill", "drill").tally()
    except Exception:                                    # noqa: BLE001 - the report stands without it
        return []
    return [{k: r.get(k) for k in ("drill", "unit", "unit_version", "ok", "trials", "rate", "interval_95", "arms")}
            for r in rows]


def _mark(session: str) -> Path:
    return STATE / "sessions" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session)[:80] or 'none'}.json"


def _read_mark(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def in_look_back(session: str) -> dict | None:
    """The look back this session is in (asked and not finished), or None."""
    m = _read_mark(_mark(session))
    if m.get("unix_s") and not m.get("done_s") and time.time() - float(m["unix_s"]) < OPEN_LOOK_BACK_S:
        return m
    return None


def note_outcomes(session: str, texts: list[str], member: str = "") -> list[str]:
    """Outcomes reported while looking back report on the look back, not on a task: noted here, they are left out
    of task videos and of what a task's outcome was (2026-12-03: both look backs of the night reported their code
    review as a success, and the hub filmed and posted two videos of the failed tube work)."""
    m = _read_mark(_mark(session))
    tasks = sorted({t for x in texts for t in REPORTED.findall(x)})
    if not tasks or not m.get("unix_s"):
        return []
    LOOK_BACK_OUTCOMES.parent.mkdir(parents=True, exist_ok=True)
    with LOOK_BACK_OUTCOMES.open("a") as f:
        f.write(json.dumps({"unix_s": round(time.time(), 1), "session": session,
                            "member": member or m.get("member", ""), "asked_s": m["unix_s"], "tasks": tasks}) + "\n")
    return tasks


def look_back_outcome(member: str, task: str, t: float) -> bool:
    """Whether the outcome `member` reported for `task` at time t was reported while looking back."""
    try:
        lines = LOOK_BACK_OUTCOMES.read_text().splitlines()
    except OSError:
        return False
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if task in r.get("tasks", []) and (not member or not r.get("member") or r["member"] == member) \
                and float(r["asked_s"]) - 5 <= t <= float(r["unix_s"]) + 5:
            return True
    return False


def open_look_backs(member: str = "") -> list[dict]:
    """Look backs asked and not finished yet (of this member, when one is given): their outcomes are not known yet."""
    out = []
    for path in (STATE / "sessions").glob("*.json"):
        m = _read_mark(path)
        if m.get("unix_s") and not m.get("done_s") and time.time() - float(m["unix_s"]) < OPEN_LOOK_BACK_S \
                and (not member or m.get("member") in (None, "", member)):
            out.append(m)
    return out


def should_ask(transcript: Path, session: str) -> dict:
    """Whether this Stop should be turned into a look back: work finished since the last one."""
    try:
        since = json.loads(_mark(session).read_text()).get("line", 0)
    except (OSError, ValueError):
        since = 0
    n, texts, lines = tool_calls(transcript, since)
    finished = sorted({m for t in texts for m in DONE.findall(t)})
    return {"ask": bool(finished) and n >= MIN_CALLS, "calls": n, "finished": finished, "lines": lines,
            "since_line": since}


def hook(payload: dict, member: str = "") -> dict | None:
    if payload.get("hook_event_name") != "Stop":
        return None
    session = str(payload.get("session_id") or "")
    if payload.get("stop_hook_active"):
        # the look back is done: what it committed is recorded, to be settled by the next use
        mark = _read_mark(_mark(session))
        asked = mark.get("unix_s")
        if asked and payload.get("cwd"):
            commit_look_back(str(payload["cwd"]), float(asked) - 5, session,
                             str(payload.get("last_assistant_message") or "")
                             or last_words(Path(str(payload.get("transcript_path") or ""))))
            record_changes(str(payload["cwd"]), float(asked) - 5, session, member)
        if asked:
            _, texts, _ = tool_calls(Path(str(payload.get("transcript_path") or "")), int(mark.get("line", 0)))
            note_outcomes(session, texts, member)
            mark["done_s"] = time.time()
            _mark(session).write_text(json.dumps(mark))
        return None
    transcript = Path(str(payload.get("transcript_path") or ""))
    verdict = should_ask(transcript, session)
    if not verdict["ask"]:
        return None
    _, texts, _ = tool_calls(transcript, verdict["since_line"])
    settled = settle(used_units(texts), outcome_of(texts), session)
    mark = _mark(session)
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"line": verdict["lines"], "unix_s": time.time(), "member": member}))
    try:
        with LOG.open("a") as f:
            f.write(json.dumps({"unix_s": round(time.time(), 1), "session": session, "calls": verdict["calls"],
                                "finished": verdict["finished"], "cwd": payload.get("cwd")}) + "\n")
    except OSError:
        pass
    reason = PROMPT
    against = [c for c in settled if c["status"] in ("failed after", "used, run failed")]
    if against:
        reason += ("\n\nThis task used units changed by an earlier look back that nothing on the bench had confirmed "
                   "yet, and it did not succeed: "
                   + "; ".join(f"{c['unit']} ({c['made']}: {c['summary'][:90]}; "
                               + ("its own step failed" if c["status"] == "failed after" else
                                  "nobody said whether its own step worked")
                               + f"; undo with `python3 hub/reflect.py revert {c['id']}`)" for c in against)
                   + ". Consider whether that change is part of why.")
    return {"decision": "block", "reason": reason}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "hook":
        try:
            out = hook(json.loads(sys.stdin.read() or "{}"), argv[1] if len(argv) > 1 else "")
            if out:
                print(json.dumps(out))
        except Exception:                                # noqa: BLE001 - never keep an agent from stopping by a bug
            pass
        return 0
    if argv and argv[0] == "recheck":
        print(json.dumps({"changed": recheck_uses()}, indent=1))
        return 0
    if argv and argv[0] == "report":
        print(json.dumps(report(), indent=1, ensure_ascii=False))
        return 0
    if len(argv) >= 3 and argv[0] == "result":
        import argparse
        p = argparse.ArgumentParser(prog="reflect.py result")
        p.add_argument("unit"); p.add_argument("result", choices=["worked", "failed"])
        p.add_argument("--note", default=""); p.add_argument("--by", default="operator"); p.add_argument("--arm", default="")
        a = p.parse_args(argv[1:])
        print(json.dumps(note_unit_result(a.unit, a.result, a.by, a.note, arm=a.arm, source="person"), indent=1,
                         ensure_ascii=False))
        return 0
    if len(argv) >= 2 and argv[0] == "revert":
        print(json.dumps(revert(argv[1], argv[2] if len(argv) > 2 else "operator"), indent=1))
        return 0
    if len(argv) == 2 and argv[0] == "check":
        print(json.dumps(should_ask(Path(argv[1]), "check-only"), indent=1))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
