"""Which coding-agent sessions ran on this bench, by whom, with which model.

Every Codex and Claude Code session writes its own log (Codex: ~/.codex/sessions/**,
Claude Code: ~/.claude/projects/**). The model a session used is in those logs and
nowhere else, so this reads them — the operator's and every member's (members.py
keeps them readable) — and keeps one record per session:

    state/agent_sessions.json    the current picture (the monitor reads it)
    state/agent_sessions.jsonl   the log: a line when a session starts, when its model
                                 changes, and when it goes quiet

    python3 hub/agent_sessions.py              # print the last day's sessions
    python3 hub/agent_sessions.py --watch      # keep both files current (the supervisor runs this)

Files are read incrementally (offset per file), so a long session costs only its new lines.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STATE = ROOT / "state"
CURRENT = STATE / "agent_sessions.json"
LOG = STATE / "agent_sessions.jsonl"
CACHE = STATE / "agent_sessions_cache.json"
ACTIVE_WITHIN_S = 600.0            # a session that wrote within 10 min is "active"
WINDOW_S = 36 * 3600.0
MODEL_RE = re.compile(r'"model"\s*:\s*"([A-Za-z0-9._:-]{3,60})"')


def _roots() -> list[tuple[str, str, Path]]:
    """(member, agent, directory). The operator is whoever runs the hub."""
    import pwd
    operator = pwd.getpwuid(os.getuid()).pw_name
    home = Path.home()
    roots = [(operator, "codex", home / ".codex" / "sessions"),
             (operator, "claude", home / ".claude" / "projects")]
    try:
        from hub import members
        for m in members.members():
            roots += [(m, "codex", Path(f"/home/{m}/.codex/sessions")),
                      (m, "claude", Path(f"/home/{m}/.claude/projects"))]
    except Exception:                                   # noqa: BLE001
        pass
    return roots


def _member_from_cwd(cwd: str, default: str) -> str:
    """The hub's workspaces are per person: .../workspaces/<member>/work."""
    hit = re.search(r"/workspaces/([^/]+)/", cwd or "")
    return hit.group(1) if hit else default


def _read_new(path: Path, entry: dict) -> None:
    """Advance one session file from its last offset; update model / cwd / times."""
    size = path.stat().st_size
    off = int(entry.get("offset", 0))
    if size < off:
        off = 0
    if size == off:
        return
    with path.open("rb") as f:
        f.seek(off)
        chunk = f.read(min(size - off, 64 << 20))
    end = chunk.rfind(b"\n")
    if end < 0:
        return
    text = chunk[:end + 1].decode("utf-8", "replace")
    entry["offset"] = off + end + 1
    from hub import chains, duplicates
    for line in text.splitlines():
        chains.remember(entry, line)                    # steps chained by hand (hub/chains.py)
        duplicates.remember(entry, line)                # programs run inline (hub/duplicates.py)
        if not entry.get("cwd") and '"cwd"' in line:
            hit = re.search(r'"cwd"\s*:\s*"([^"]+)"', line)
            if hit:
                entry["cwd"] = hit.group(1)
        if not entry.get("started") and '"timestamp"' in line:
            hit = re.search(r'"timestamp"\s*:\s*"([^"]+)"', line)
            if hit:
                entry["started"] = hit.group(1)
        if '"model"' in line:
            for m in MODEL_RE.findall(line):
                if m in ("<synthetic>",) or m.startswith(("text-embedding",)):
                    continue
                if m != entry.get("model"):
                    entry.setdefault("models", [])
                    if m not in entry["models"]:
                        entry["models"].append(m)
                    entry["model"] = m


def scan() -> list[dict]:
    """Bring every recent session file up to date; return the current records."""
    try:
        cache = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        cache = {}
    now = time.time()
    records, log_lines = [], []
    for member, agent, root in _roots():
        try:
            if not root.is_dir():
                continue
            files = [p for p in root.rglob("*.jsonl") if now - p.stat().st_mtime < WINDOW_S]
        except PermissionError:
            continue
        for path in files:
            if agent == "claude" and "/subagents/" in str(path):
                continue                                # a subagent belongs to its parent session
            key = str(path)
            entry = cache.get(key, {})
            before = (entry.get("model"), entry.get("active"))
            try:
                _read_new(path, entry)
                mtime = path.stat().st_mtime
            except OSError:
                continue
            entry["last_s"] = mtime
            entry["active"] = now - mtime < ACTIVE_WITHIN_S
            entry.setdefault("first_seen_s", now)
            cache[key] = entry
            rec = {"member": _member_from_cwd(entry.get("cwd", ""), member), "agent": agent,
                   "model": entry.get("model"), "models": entry.get("models", []),
                   "cwd": entry.get("cwd"), "started": entry.get("started"),
                   "last_s": round(mtime), "active": entry["active"], "session": path.stem[-36:],
                   # the hub's own review/digest runs start in the hub directory itself
                   "by_hub": (entry.get("cwd") or "").rstrip("/") == str(ROOT)}
            records.append(rec)
            if before == (None, None):
                log_lines.append({**rec, "event": "seen" if not entry["active"] else "started"})
            elif before[0] != entry.get("model") and entry.get("model"):
                log_lines.append({**rec, "event": "model", "previous_model": before[0]})
            elif before[1] and not entry["active"]:
                log_lines.append({**rec, "event": "quiet"})
            elif before[1] is False and entry["active"]:
                log_lines.append({**rec, "event": "resumed"})
    cache = {k: v for k, v in cache.items() if now - v.get("last_s", now) < WINDOW_S * 2}
    STATE.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache))
    tmp.replace(CACHE)
    records.sort(key=lambda r: r["last_s"], reverse=True)
    tmp = CURRENT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"unix_s": round(now), "sessions": records}, ensure_ascii=False, indent=1))
    tmp.replace(CURRENT)
    if log_lines:
        with LOG.open("a") as f:
            for line in log_lines:
                f.write(json.dumps({"unix_s": round(now), **line}, ensure_ascii=False) + "\n")
    return records


def current() -> list[dict]:
    try:
        return json.loads(CURRENT.read_text()).get("sessions", [])
    except (OSError, ValueError):
        return []


def started_since(unix_s: float) -> list[dict]:
    """Sessions that started or resumed after unix_s, from the log."""
    out = []
    try:
        for line in LOG.read_text().splitlines():
            e = json.loads(line)
            if e.get("unix_s", 0) > unix_s and e.get("event") in ("started", "resumed") and not e.get("by_hub"):
                out.append(e)
    except (OSError, ValueError):
        pass
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--watch", action="store_true")
    p.add_argument("--interval-s", type=float, default=30.0)
    a = p.parse_args()
    if not a.watch:
        for r in scan():
            print(f"{time.strftime('%m-%d %H:%M', time.localtime(r['last_s']))}  {'ACTIVE' if r['active'] else '      '}  "
                  f"{r['member']:10s} {r['agent']:6s} {r['model'] or '?':22s} {r['cwd'] or ''}")
        return 0
    indexed_s = 0.0
    while True:
        try:
            scan()
            from hub import chains
            for action in chains.escalate():            # nudges not acted on become directives
                print(json.dumps({"unix_s": round(time.time()), "chains": action}), flush=True)
            from hub import duplicates
            for action in duplicates.scan():            # "this already exists" (hub/duplicates.py)
                print(json.dumps({"unix_s": round(time.time()), "duplicates": action}, ensure_ascii=False), flush=True)
            if time.time() - indexed_s > 600:           # keep find_api's index warm (hub/apis.py)
                from hub import apis
                apis.build()
                indexed_s = time.time()
        except Exception as exc:                        # noqa: BLE001
            print(json.dumps({"unix_s": time.time(), "error": str(exc)[:200]}), flush=True)
        time.sleep(a.interval_s)


if __name__ == "__main__":
    raise SystemExit(main())
