"""Say so when an agent writes something the lab already has.

An agent that needs a measurement, a check or a motion tends to write it rather than
look for it: on 2026-10-24 the cap-face/fingertip alignment skill existed (shared
since 10-17) and a new one was begun. The rule "search before writing" depends on
remembering to search; this does the search for them.

Every time a session's scan finds a new Python file in a member's workspace
(experiments/, skills/) or a one-off program run inline (``python3 - <<EOF``,
``python -c``), its docstring, function names and arguments become a find_api query
(hub/apis.py). An existing skill, hub tool, hub module, method or another member's
script that scores at least NEAR of the new file's own score is a likely duplicate,
and the agent is told — as the automatic nudge in its session (Codex, through
hub/codex_say.py) or a directive (anyone else) — which ones to use or extend instead.
Each file is mentioned once; the nudges are logged in state/duplicates_nudges.jsonl.

    python3 hub/duplicates.py --check PATH.py     # what the nudge would say for a file
    python3 hub/duplicates.py                     # scan once, as the watcher does
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SEEN = ROOT / "state" / "duplicates_seen.json"
NUDGES = ROOT / "state" / "duplicates_nudges.jsonl"
NEAR = 0.45                     # a hit this close to the file's own score is a likely duplicate
MIN_LINES = 8                   # an inline program shorter than this is a one-liner, not a tool
PAUSE_S = 600.0                 # at most one nudge per member in this time
HEREDOC_RE = re.compile(r"python[\w.]*\s+-\s*<<-?\s*'?\"?(\w+)'?\"?\n(.*?)\n\1\b", re.S)
INLINE_RE = re.compile(r"python[\w.]*\s+-c\s+(?:'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\")", re.S)


def _state() -> dict:
    try:
        return json.loads(SEEN.read_text())
    except (OSError, ValueError):
        return {"files": {}, "inline": {}, "last_nudge": {}}


def _save(state: dict) -> None:
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n")


def query_for(source: str, name: str = "") -> str:
    """The words that describe what a program does: its docstring, its functions, its
    arguments, its name — not its body."""
    import ast
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return ""
    parts = [name.replace("_", " ")]
    doc = ast.get_docstring(tree) or ""
    parts.append(" ".join(doc.split()[:80]))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            parts.append(node.name)
            fdoc = ast.get_docstring(node) or ""
            parts.append(" ".join(fdoc.split()[:20]))
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_argument":
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith("--"):
                    parts.append(a.value.strip("-"))
    return " ".join(p for p in parts if p)[:1500]


def look_alikes(path: Path | None, source: str, member: str, name: str = "") -> dict:
    """Existing things that do what this program does, by find_api, scored against the
    program itself."""
    from hub import apis
    query = query_for(source, name or (path.stem if path else ""))
    if not query:
        return {"query": "", "hits": [], "own": 0.0}
    entries = apis.build()
    # The program itself is scored with the rest: a hit is a look-alike when it comes near the program's own
    # score. A file that is only about to be written (the hook asks before the write) is scored from its source —
    # until 2026-12-02 it was not, the best hit stood in for it, and so every new script "already existed":
    # one that counts colonies on a plate was stopped for hub/session_metrics.py.
    target = path if path is not None else Path(f"{name or 'new_program'}.py")
    own = next((e for e in entries if e.get("path") == str(target)), None) if path is not None else None
    if own is None:
        own = apis._python_entry(target, "script", member, source=source)
        if own is not None:
            entries = entries + [own]
    hits = apis.search(query, limit=40, entries=entries)["results"]
    own_score = next((h["score"] for h in hits if own is not None and h["path"] == own["path"]), None)
    hits = [h for h in hits if own is None or h["path"] != own["path"]]
    if own_score is None:
        own_score = hits[0]["score"] if hits else 0.0
    from hub import workspace
    work = Path(workspace.workspace_dir(member))
    member_dir = str(work) + "/"                        # their own iterations, wherever in the workspace
    # a script inside a unit's own directory (<area>/<unit>/..., or skills/<unit>/... in a workspace of the
    # old layout) is that unit's, not a duplicate of it
    home = None
    if path is not None:
        try:
            rel = path.resolve().relative_to(work.resolve()).parts
        except ValueError:
            rel = ()
        home = str(work.joinpath(*rel[:2])) if len(rel) > 2 else str(path.parent)
    out = []
    for h in hits:
        if path is not None and h["path"] == str(path):
            continue
        if h["kind"] in ("promotion", "area guide"):   # a guide points at units; it is not one
            continue
        if h["kind"] == "script" and h["path"].startswith(member_dir):
            continue                                    # their own iterations are not duplicates
        if home and (h["path"].startswith(home) or (h["kind"] == "skill" and Path(h["path"]).parent.name == Path(home).name)):
            continue
        if own_score and h["score"] / own_score < NEAR:
            continue
        out.append(h)
        if len(out) >= 4:
            break
    return {"query": query, "hits": out, "own": own_score}


def message(what: str, found: dict) -> str:
    lines = [f"You wrote {what}, but something for the same purpose already exists (found by find_api):"]
    for h in found["hits"]:
        lines.append(f"- [{h['kind']}] {h['name']} — {h['summary'][:140]}\n  Usage: {h['run']}")
    lines.append("Use it, or fix and extend it for whatever is missing. Do not rewrite it. If yours is really "
                 "different, say in its docstring what you looked at to decide that.")
    return "\n".join(lines)


def _tell(member: str, agent: str, log: str | None, text: str) -> dict:
    """The automatic nudge, in the session for Codex; a directive for anyone else."""
    from hub import directives
    said = None
    if agent == "codex" and log:
        try:
            from hub import codex_say
            thread = codex_say.thread_for_session(log)
            said = codex_say.say(thread, text, why="duplicates.nudge") if thread else {"not_loaded": log}
        except Exception as exc:                        # noqa: BLE001
            said = {"error": str(exc)[:200]}
    if said is None or "error" in said or "not_loaded" in said:
        d = directives.post("hub (already exists)", text, member=member)
        return {"directive": d["id"], "said": said}
    return {"said": said}


def new_files(member: str, since_s: float) -> list[Path]:
    """Python files created in the member's workspace since the last look."""
    from hub import apis, workspace
    base = Path(workspace.workspace_dir(member))
    out = []
    for root in apis._tree_roots(base):                 # the lab's areas, and experiments/ skills/ of the old layout
        for p in root.rglob("*.py"):
            if "__pycache__" in p.parts or p.name.startswith("test_"):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_ctime > since_s and st.st_size > 200:
                out.append(p)
    return sorted(out, key=lambda p: p.stat().st_ctime)


def inline_programs(line: str) -> list[str]:
    """Programs run inline by a session-log line (Codex exec, Claude Bash)."""
    if not re.search(r"python[\w.]*\s+(-\s*<<|-c\s)", line.replace("\\n", "\n")):
        return []
    try:
        rec = json.loads(line)
    except ValueError:
        return []
    cmds = []
    payload = rec.get("payload") or {}
    if payload.get("type") in ("custom_tool_call", "function_call"):           # Codex
        src = payload.get("input") or payload.get("arguments") or ""
        if isinstance(src, dict):
            src = json.dumps(src)
        for raw in re.findall(r'cmd"?\s*:\s*"((?:[^"\\]|\\.)*)"', src):
            try:
                cmds.append(json.loads('"' + raw + '"'))
            except ValueError:
                cmds.append(raw.replace("\\n", "\n").replace('\\"', '"'))
        cmds += re.findall(r"cmd\s*:\s*`([^`]*)`", src)
        if isinstance(payload.get("arguments"), str) and '"command"' in payload["arguments"]:
            try:
                command = json.loads(payload["arguments"]).get("command")
                if isinstance(command, list):
                    cmds.append(" ".join(command))
                elif isinstance(command, str):
                    cmds.append(command)
            except ValueError:
                pass
    msg = rec.get("message") or {}
    if rec.get("type") == "assistant" and isinstance(msg.get("content"), list):    # Claude Code
        for c in msg["content"]:
            if c.get("type") == "tool_use" and c.get("name") == "Bash":
                cmds.append(str((c.get("input") or {}).get("command", "")))
    out = []
    for cmd in cmds:
        for m in HEREDOC_RE.finditer(cmd):
            out.append(m.group(2))
        for m in INLINE_RE.finditer(cmd):
            out.append((m.group(1) or m.group(2) or "").replace("\\n", "\n"))
    return [p for p in out if p.count("\n") + 1 >= MIN_LINES]


def remember(entry: dict, line: str) -> None:
    """Called by agent_sessions for each new session-log line: keep inline programs."""
    for program in inline_programs(line):
        inline = entry.setdefault("inline", [])
        inline.append([round(time.time()), program[:4000]])
        del inline[:-20]


def _hook_judged(member: str) -> set[str]:
    """Files hub/dup_hook.py judged when they were being written (its log)."""
    log = ROOT / "state" / "dup_hook.jsonl"
    out = set()
    if log.is_file():
        for line in log.read_text(errors="replace").splitlines()[-2000:]:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("member") == member:
                out.add(e.get("path", ""))
    return out


def scan() -> list[dict]:
    """One pass over the active sessions: new files and inline programs, told once."""
    import os
    import pwd
    from hub import agent_sessions
    state = _state()
    now = time.time()
    operator = pwd.getpwuid(os.getuid()).pw_name
    try:
        cache = json.loads(agent_sessions.CACHE.read_text())
    except (OSError, ValueError):
        return []
    actions = []
    for log, entry in cache.items():
        if not entry.get("active"):
            continue
        home_user = log.split("/")[2] if log.startswith("/home/") else operator
        member = agent_sessions._member_from_cwd(entry.get("cwd", ""), home_user)
        if member == operator:
            continue
        agent = "claude" if "/.claude/" in log else "codex"
        if now - state["last_nudge"].get(member, 0) < PAUSE_S:
            continue
        since = state.setdefault("since", {}).get(member, now)    # only files made from now on
        candidates: list[tuple[str, Path | None, str]] = []
        hooked = _hook_judged(member)
        for p in new_files(member, since):
            if str(p) in state["files"]:
                continue
            if str(p.relative_to(ROOT / "workspaces" / member / "work")) in hooked:
                state["files"][str(p)] = round(now)     # hub/dup_hook.py already said it, at writing
                continue
            state["files"][str(p)] = round(now)
            try:
                candidates.append((str(p.relative_to(ROOT / "workspaces" / member / "work")), p, p.read_text(errors="replace")))
            except OSError:
                continue
        for when, program in entry.get("inline", []):
            key = f"{member}:{hash(program)}"
            if key in state["inline"]:
                continue
            state["inline"][key] = round(now)
            candidates.append(("an inline program (python3 - <<EOF)", None, program))
        state["since"][member] = now
        for what, path, source in candidates:
            found = look_alikes(path, source, member, name=path.stem if path else "")
            if not found["hits"]:
                continue
            text = message(what, found)
            told = _tell(member, agent, log, text)
            rec = {"unix_s": round(now), "member": member, "what": what, "hits": [h["name"] for h in found["hits"]],
                   **told}
            with NUDGES.open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            state["last_nudge"][member] = now
            actions.append(rec)
            break                                       # one at a time; the rest at the next pass
    _save(state)
    return actions


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", type=Path, help="what the nudge would say for this file (nothing is sent)")
    from hub import identity
    p.add_argument("--member", default=identity.operator_member())
    a = p.parse_args()
    if a.check:
        found = look_alikes(a.check.resolve(), a.check.read_text(errors="replace"), a.member)
        print(json.dumps({"query": found["query"][:300], "own": found["own"],
                          "hits": [{k: h[k] for k in ("kind", "name", "score", "run")} for h in found["hits"]]},
                         indent=2, ensure_ascii=False))
        if found["hits"]:
            print(message(str(a.check), found))
        return 0
    print(json.dumps(scan(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
