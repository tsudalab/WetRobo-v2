"""Tell an agent, at the moment it needs one, that the lab already has an API for what it is doing.

An API nobody thinks of is as good as none. The lab's tools are listed in the agents' instructions and found by
find_api, but both wait for the agent to look: on 2026-12-02 a Codex session pushed a tube at a rack's small holes
for half an hour, and the next day's agent would not have known that `rack_holes` now answers which holes fit.
So the hub speaks first, at three moments:

- the task arrives (Codex/Claude Code hook UserPromptSubmit, every prompt of a session): the rows of the areas'
  "Start here" tables that the prompt is about, with how to call them;
- the agent takes an arm and says what for (acquire_arm / acquire_table `purpose`): a task that changed on the
  way, or a step the prompt never named, is said there in the agent's own words;
- something went wrong (mark_event's note, report_outcome's summary and hindsight): the rows the note is about,
  e.g. a tube that fell after the gripper opened -> the check before letting go.

The agent's code and commands are not read for this: a program says "cap", "grasp", "review", "move" whatever it
does, and on 2026-12-02's sessions every long program matched some row (24-27 hints a session, nearly all beside
the point). Writing a script that duplicates an API is hub/dup_hook.py's business.

The candidates are the "Start here" rows of api/<area>/README.md only: people curated them as "for this, use
that", so a hint points at the lab's chosen way, never at a stray script. A row matches when the text shares at
least MIN_WORDS of its distinctive words, weighted by how rare each word is across the rows (a word in every
row, "arm" or "gripper", counts for little). Each row is said once per session. A hint never blocks anything.

    python3 hub/notice.py match "put the 50 mL tube into a free hole of the blue rack"
    python3 hub/notice.py hook [member]          (the hook: reads the hook's JSON on stdin)
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))      # run as a hook (python3 hub/notice.py hook): hub.reflect must import
API = ROOT / "api"
STATE = ROOT / "state" / "notice"
LOG = STATE / "log.jsonl"

MIN_WORDS = 2                      # distinct shared words a row needs before it is offered at all
PROMPT_SCORE = 1.5                 # a task's prompt: rows at least this strong (about one and a half words
                                   # found in no other row), the best PROMPT_ROWS of them
PROMPT_ROWS = 4
SAID_SCORE = 1.5                   # a lease's purpose or an event's note; said once per row and session
ACTION_ROWS = 2
TEXT_LIMIT = 30000

STOP = set("""a an the and or but if then than so to of in on at by for from with without into onto over under
up down off out as is are was were be been being it its this that these those there here what which who whom
whose when where why how all any each every some no not only own same other another such more most less very can
could should would will may might must do does did done doing have has had having get gets got you your we our
they them their he she his her i me my one two first next new before after again once also just still use used
using uses call calls read see look make makes made give gives way part parts thing things""".split())
# words of every bench task: they say nothing about which row is meant
GENERIC = set("""arm arms gripper grippers robot hub api apis unit units skill skills script scripts run runs
running python py json md file files output config phase step steps code test tests view views table bench
point points position object objects item items lab member agent
agents task tasks result results report reports check checks measure measured right left take show keep want
done""".split())

_ROWS_CACHE = STATE / "rows.json"
# words that name the same thing on this bench; a text and a row each get the group's name beside their own word
SAME = {"container": "bottle flask tube vial container", "cap": "cap lid", "open": "open unscrew loosen uncap",
        "close": "close tighten screw recap", "release": "release let", "fall": "fall fell fallen tip tipped topple",
        "rack": "rack holder stand"}
_GROUP = {w: g for g, ws in SAME.items() for w in ws.split()}


def _stem(word: str) -> str:
    for suffix, keep in (("ations", 5), ("ation", 5), ("ions", 5), ("ion", 5), ("ated", 5), ("ates", 5),
                         ("ate", 5), ("ings", 4), ("ing", 4), ("ed", 4), ("es", 4), ("s", 3)):
        if word.endswith(suffix) and len(word) - len(suffix) >= keep:
            word = word[: -len(suffix)]
            break
    return word


def words(text: str) -> list[str]:
    """Content words of any text, code included: snake_case and camelCase split, stemmed."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    out = []
    for w in re.findall(r"[A-Za-z]+", text.replace("_", " ")):
        w = w.lower()
        if len(w) < 3 or w in STOP:
            continue
        out.append(_stem(w))
        if w in _GROUP and _GROUP[w] != _stem(w):
            out.append("=" + _GROUP[w])
    return out


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rows() -> list[dict]:
    """Every "Start here" row of every area: what you want to do, what to use, how."""
    readmes = sorted(API.glob("*/README.md"))
    stamp = {str(p): p.stat().st_mtime for p in readmes}
    stamp["rules"] = Path(__file__).stat().st_mtime          # the word rules changed: read the rows again
    try:
        cached = json.loads(_ROWS_CACHE.read_text())
        if cached.get("stamp") == stamp:
            return cached["rows"]
    except (OSError, ValueError):
        pass
    out = []
    for readme in readmes:
        area = readme.parent.name
        in_table = False
        for line in readme.read_text(errors="replace").splitlines():
            if line.startswith("## "):
                in_table = line.strip().lower() == "## start here"
                continue
            if not in_table or not line.startswith("|") or set(line) <= set("|-: "):
                continue
            cells = _cells(line)
            if len(cells) < 3 or cells[0].lower() == "you want to":
                continue
            want, use, how = cells[0], cells[1], cells[2]
            name = re.sub(r"\[`?([^`\]]+)`?\]\([^)]*\)", r"\1", use).replace("`", "").strip()
            link = re.search(r"\]\(([^)]+)\)", use)
            unit = str(Path(area, link.group(1)).as_posix()) if link else name
            unit = re.sub(r"^[^/]+/\.\./", "", unit)          # carry/../see/rack-holes -> see/rack-holes
            out.append({"key": f"{area}:{want[:60]}", "area": area, "want": want, "use": name, "unit": unit,
                        "how": how, "words": sorted(set(w for w in words(want + " " + name) if w not in GENERIC))})
    STATE.mkdir(parents=True, exist_ok=True)
    _ROWS_CACHE.write_text(json.dumps({"stamp": stamp, "rows": out}))
    return out


def _idf(all_rows: list[dict]) -> dict[str, float]:
    """How rare each word is among the units (a unit offered on two areas' pages, as rack-holes is on carry's and
    see's, counts once: its words are not made common by being offered twice)."""
    by_unit: dict[str, set] = {}
    for r in all_rows:
        by_unit.setdefault(r.get("unit") or r["use"], set()).update(r["words"])
    df: dict[str, int] = {}
    for ws in by_unit.values():
        for w in ws:
            df[w] = df.get(w, 0) + 1
    n = max(1, len(by_unit))
    top = math.log(1 + n)                                # a word of one row only weighs 1, whatever the row count
    return {w: math.log(1 + n / c) / top for w, c in df.items()}


def match(text: str, limit: int = 4, min_score: float = PROMPT_SCORE) -> list[dict]:
    """The Start-here rows this text is about, strongest first."""
    all_rows = rows()
    idf = _idf(all_rows)
    have = set(words(text[:TEXT_LIMIT]))
    scored = []
    for r in all_rows:
        shared = [w for w in r["words"] if w in have]
        # a group's name counts only where the text and the row name the thing differently (tube / bottle)
        shared = [w for w in shared if not (w.startswith("=") and any(
            _stem(m) in shared for m in SAME[w[1:]].split()))]
        if len(shared) < MIN_WORDS:
            continue
        score = sum(idf[w] for w in shared)
        if score >= min_score:
            scored.append({**{k: r.get(k) for k in ("key", "area", "want", "use", "unit", "how")},
                           "score": round(score, 2), "shared": shared})
    scored.sort(key=lambda r: -r["score"])
    best: dict[str, dict] = {}
    for r in scored:                                     # one row per unit: the strongest
        best.setdefault(r.get("unit") or r["use"], r)
    return list(best.values())[:limit]


def _short(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"\[`?([^`\]]+)`?\]\([^)]*\)", r"\1", text)).strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _open_changes(unit: str) -> list[dict]:
    try:
        from hub import reflect
        return reflect.open_changes(unit)
    except Exception:                                    # noqa: BLE001 - a hint, never an error
        return []


def _change_note(c: dict) -> str:
    return (f"changed on {c['made']} after a failure ({c['summary'][:100]}); nothing on the bench has confirmed it since"
            + (" (its own step failed in a later run)" if c.get("status") == "failed after" else
               " (a run that used it failed; nobody said whether its own step worked)"
               if c.get("status") == "used, run failed" else "")
            + f"; when you have seen its step work or fail, say so: unit_result('{c['unit']}', 'worked'|'failed')"
            + f"; undo: python3 hub/reflect.py revert {c['id']}")


def line(r: dict) -> str:
    unit = r.get("unit") or r["use"]
    if "/" not in unit and re.fullmatch(r"[\w.-]+", unit):
        unit = f"{r['area']}/{unit}"
    extra = r["use"].replace(unit, "").replace(unit.rsplit("/", 1)[-1], "").strip(" ()")
    where = f"`{unit}`" + (f" ({extra})" if extra and extra != r["use"] else (f" ({r['use']})" if extra else ""))
    return f"- {_short(r['want'], 140)} → {where}: {_short(r['how'], 220)}{_unit_flag(unit)}"


def _unit_flag(unit: str) -> str:
    """One short note for a unit with look-back changes nothing on the bench has confirmed yet (the list of
    tasks must stay inside what every agent reads: one note per unit, not one per change)."""
    pending = _open_changes(unit)
    if not pending:
        return ""
    failed = sum(c.get("status") == "failed after" for c in pending)
    return (f" [NOTE: {len(pending)} look-back change{'s' if len(pending) > 1 else ''} since {min(c['made'] for c in pending)[:10]}"
            f" not yet confirmed on the bench" + (f" ({failed} whose own step failed)" if failed else "")
            + "; when you see its step work or fail: unit_result; details: look_back_changes]")


def for_unit_use(text: str, session: str = "") -> str | None:
    """An agent just ran a unit that a look back changed and no successful run has used yet: say so, once."""
    try:
        from hub import reflect
        pending = reflect.open_changes()
    except Exception:                                    # noqa: BLE001
        return None
    seen = _seen(session) if session else set()
    hits = [c for c in pending if f"{c['unit']}/" in text and f"change:{c['id']}" not in seen]
    if not hits:
        return None
    if session:
        _remember(session, [f"change:{c['id']}" for c in hits])
    _log({"moment": "unit used", "session": session, "changes": [c["id"] for c in hits]})
    return ("WetRobo: you are using " + "; ".join(f"`{c['unit']}`, {_change_note(c)}" for c in hits)
            + ". Watch whether it behaves; your task's outcome settles the change.")


# ---- once per session ----------------------------------------------------------------------------------------
def _seen_path(session: str) -> Path:
    return STATE / "sessions" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session)[:80] or 'none'}.json"


def _seen(session: str) -> set[str]:
    try:
        return set(json.loads(_seen_path(session).read_text()))
    except (OSError, ValueError):
        return set()


def _remember(session: str, keys: list[str]) -> None:
    path = _seen_path(session)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(_seen(session) | set(keys))))


def _log(record: dict) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps({"unix_s": round(time.time(), 1), **record}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def for_prompt(prompt: str, session: str = "") -> str | None:
    """What to tell an agent as its task arrives."""
    found = [r for r in match(prompt, PROMPT_ROWS, PROMPT_SCORE)]
    if not found:
        return None
    if session:
        _remember(session, [r["key"] for r in found])
    _log({"moment": "prompt", "session": session, "rows": [r["key"] for r in found]})
    return ("WetRobo: for this task the lab already has (from the areas' \"Start here\"; use or extend these "
            "before writing your own):\n" + "\n".join(line(r) for r in found))


def _names_it(text: str, r: dict) -> bool:
    """The text already names what the row offers (a unit, a module, a tool): the agent knows it."""
    low = text.lower()
    names = set()
    for token in re.findall(r"[\w./-]+", r["use"].lower()):
        if any(c in token for c in "._-/"):
            names |= {token, token.rsplit("/", 1)[-1], token.replace("-", "_")}
    return any(n and len(n) > 4 and n in low for n in names)


def for_action(text: str, session: str = "", moment: str = "action") -> str | None:
    """What to tell an agent about what it just wrote or ran, once per row and session."""
    if not text.strip():
        return None
    seen = _seen(session) if session else set()
    found = [r for r in match(text, 6, SAID_SCORE) if r["key"] not in seen and not _names_it(text, r)]
    found = found[:ACTION_ROWS]
    if not found:
        return None
    if session:
        _remember(session, [r["key"] for r in found])
    _log({"moment": moment, "session": session, "rows": [r["key"] for r in found], "shared": [r["shared"] for r in found]})
    return ("WetRobo: what you are doing looks like a job the lab already has an API for (said once; ignore it if "
            "it does not fit):\n" + "\n".join(line(r) for r in found))


# ---- the hub's own tools: what the agent says it is doing, and what went wrong --------------------------------
SAID_BY = {"acquire_arm": ("purpose",), "acquire_table": ("purpose",), "mark_event": ("kind", "note"),
           "report_outcome": ("summary", "hindsight")}


def attach(payload, tool: str, args: dict, session: str):
    """Put on a hub tool's result the Start-here rows its free text is about (lab_has_for_this), once per row and
    session: a lease taken for "the second tube into the blue rack" is told of rack_holes, an event "fell after
    the gripper opened" of the check before letting go."""
    fields = SAID_BY.get(tool)
    if not fields or not isinstance(payload, dict):
        return payload
    if tool == "report_outcome" and str(args.get("outcome") or "") == "success":
        return payload
    parts = []
    for f in fields:
        value = args.get(f)
        parts.append(" ".join(map(str, value)) if isinstance(value, list) else str(value or ""))
    said = for_action(" ".join(parts), session, moment=tool)
    if said:
        head, *lines = said.splitlines()
        payload["lab_has_for_this"] = [l[2:] if l.startswith("- ") else l for l in lines]
        payload["lab_has_for_this_note"] = head.replace("WetRobo: ", "")
    return payload


# ---- the hook ------------------------------------------------------------------------------------------------
READING = re.compile(r"^\s*(cat|sed|head|tail|less|grep|rg|ugrep|ls|find|wc|nl|stat|file|diff|git\s+(log|show|diff|"
                     r"status|blame)|python3?\s+\S*hub/apis\.py)\b")


def action_text(tool_name: str, tool_input) -> str:
    """The words of what the agent did: a command, a patch, a tool call's arguments. Reading a file is not doing:
    looking at an entry page is not a sign the agent needs it."""
    if isinstance(tool_input, dict):
        command = tool_input.get("command") or tool_input.get("cmd")
        if isinstance(command, list):
            command = " ".join(map(str, command))
        if isinstance(command, str):
            if READING.match(command) and "*** Begin Patch" not in command:
                return ""
            return command
        parts = []
        for value in tool_input.values():
            if isinstance(value, str):
                parts.append(value)
            elif isinstance(value, (list, dict)):
                parts.append(json.dumps(value, ensure_ascii=False))
        return " ".join(parts)
    return str(tool_input or "")


def hook(payload: dict) -> dict | None:
    event = payload.get("hook_event_name") or ""
    session = str(payload.get("session_id") or "")
    if event == "UserPromptSubmit":
        said = for_prompt(str(payload.get("prompt") or ""), session)
    elif event == "PostToolUse":
        tool, given = str(payload.get("tool_name") or ""), payload.get("tool_input")
        raw = f"{tool} {json.dumps(given, ensure_ascii=False)} {action_text(tool, given)}"
        if "report_outcome" in raw:
            try:                                          # an outcome reported while looking back is not a task's
                from hub import reflect
                if reflect.in_look_back(session):
                    reflect.note_outcomes(session, [raw])
            except Exception:                            # noqa: BLE001 - never in the agent's way
                pass
        said = for_unit_use(action_text(tool, given), session)
    else:
        return None
    if not said:
        return None
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": said}}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "hook":
        try:
            out = hook(json.loads(sys.stdin.read() or "{}"))
            if out:
                print(json.dumps(out))
        except Exception:                                # noqa: BLE001 - a hint must never break the agent's turn
            pass
        return 0
    if argv and argv[0] == "match":
        for r in match(" ".join(argv[1:]), 6, 0.0):
            print(f"{r['score']:6.2f}  {r['area']}/{r['use']}  {r['shared']}  — {_short(r['want'], 90)}")
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
