"""Where each lesson came from in the actual session logs, and the log around that moment.

A lesson says "the operator said 'allow a tolerance of up to 5 degrees ...'" or "bottle toppled during
alignment" — but not where, so nobody could go back and read what happened around it.
This finds the moment in the Codex / Claude Code session logs and keeps it as a link
(hub/links.py, rel "from", dst "log:<path>#<byte offset>"):

  * needles: the lesson's quoted words (「…」, "…"), its title (an agent's
    share_insight call carries it verbatim) and the head of its evidence;
  * where: every session log on this machine (operator's and members'), only lines
    stamped from 3 days before the lesson to 15 minutes after; the person's own words
    are preferred over a tool result that repeats them;
  * `excerpt` renders the conversation round an offset — what the person said, what
    the agent said and ran, and what came back — redacted like the archive
    (hub/shipper.redact). The monitor shows it at /lesson/<id>, `recall` carries a
    short one.

    python3 hub/sources.py --backfill            # every lesson without a source yet
    python3 hub/sources.py --of 266              # where lesson 266 came from
    python3 hub/sources.py --watch               # new lessons, hourly (supervisor)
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

BEFORE_S, AFTER_S = 3 * 86400.0, 900.0
MIN_NEEDLE = 8
QUOTE_RE = re.compile(r"「([^」]{%d,200})」|\"([^\"]{%d,200})\"" % (MIN_NEEDLE, MIN_NEEDLE))
TS_RE = re.compile(r'"timestamp"\s*:\s*"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)')


def _epoch(stamp: str) -> float:
    return time.mktime(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone


def needles(lesson: dict) -> list[str]:
    text = f"{lesson.get('body', '')} {lesson.get('evidence', '')}"
    out = [a or b for a, b in QUOTE_RE.findall(text)]
    title = (lesson.get("title") or "").strip()
    if len(title) >= 16:
        out.append(title)
    ev = re.sub(r"^(operator|user|the operator)\s*[:：]\s*", "", str(lesson.get("evidence") or ""), flags=re.I)
    ev = re.split(r"[」\"]", ev.strip(" 「\"'"))[0]          # up to where a quote closes
    if len(ev) >= 24 and not ev.startswith(("http", "commit", "experiments/")):
        out.append(ev[:40])
    seen, uniq = set(), []
    for n in out:
        n = n.strip()
        if len(n) >= MIN_NEEDLE and n not in seen and '"' not in n and "\\" not in n:
            seen.add(n)
            uniq.append(n)
    return uniq[:6]


def _files(lo: float, hi: float) -> list[Path]:
    """Session logs that were being written between lo and hi (people's sessions only)."""
    from hub import agent_sessions
    out = []
    for _member, _agent, root in agent_sessions._roots():
        try:
            for p in root.rglob("*.jsonl"):
                if "/subagents/" in str(p) or p.stat().st_mtime < lo:
                    continue
                hit = re.search(r"rollout-(\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d)", p.name)
                if hit and time.mktime(time.strptime(hit.group(1), "%Y-%m-%dT%H-%M-%S")) > hi:
                    continue
                out.append(p)
        except OSError:
            continue
    return out


def _is_hub_run(path: Path) -> bool:
    """The review's and scheduler's own runs: their prompts quote lessons back."""
    try:
        with path.open(errors="replace") as f:
            head = f.read(4000)
    except OSError:
        return True
    return '"originator":"codex_exec"' in head.replace(" ", "") or "/wetrobo-hub\"" in head[:1500]


# Lines that carry the hub's own knowledge back to an agent — its instructions, the
# lessons riding on tool results, recall/know output. A lesson found there is quoting
# itself, not where it came from.
ECHOES = ("<INSTRUCTIONS>", "AGENTS.md instructions", "applies_here", "new_since_you_started",
          "mcp__wetrobo__recall", "mcp__wetrobo__know", "\\\"one_line\\\"", '\\"one_line\\"', "AGENTS.override")


def _speaker(line: str) -> int:
    """How much a matching line counts: the person's words > the agent's call > the rest."""
    if '"role":"user"' in line or '"type":"user"' in line:
        return 3
    if "share_insight" in line or "report_outcome" in line or '"type":"assistant"' in line:
        return 2
    return 1


def locate(lessons: list[dict]) -> dict[int, dict]:
    """For each lesson, the best matching moment: {id: {path, offset, at, needle, score}}."""
    want = []
    for les in lessons:
        ns = needles(les)
        if ns:
            want.append((les["id"], les["created_s"] - BEFORE_S, les["created_s"] + AFTER_S, ns))
    if not want:
        return {}
    lo, hi = min(w[1] for w in want), max(w[2] for w in want)
    best: dict[int, dict] = {}
    for path in _files(lo, hi):
        if _is_hub_run(path):
            continue
        offset = 0
        try:
            handle = path.open("rb")
        except OSError:
            continue
        with handle:
            for raw in handle:
                start = offset
                offset += len(raw)
                hit = TS_RE.search(raw[:200].decode("utf-8", "replace"))
                if not hit:
                    continue
                t = _epoch(hit.group(1))
                if t < lo or t > hi:
                    continue
                line = None
                for lid, wlo, whi, ns in want:
                    if not (wlo <= t <= whi):
                        continue
                    if line is None:
                        line = raw.decode("utf-8", "replace")
                        if any(e in line for e in ECHOES):
                            break
                    for n in ns:
                        if n in line:
                            score = _speaker(line) * 10 + min(len(n), 60) / 10
                            cur = best.get(lid)
                            # the strongest match; among equals the earliest (where it was first said)
                            if cur is None or score > cur["score"] or (score == cur["score"] and t < cur["at"]):
                                best[lid] = {"path": str(path), "offset": start, "at": t, "needle": n,
                                             "score": score}
                            break
    return best


def link_all(found: dict[int, dict]) -> int:
    from hub import links
    n = 0
    for lid, m in found.items():
        dst = f"log:{m['path']}#{m['offset']}"
        note = f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(m['at']))} 「{m['needle'][:60]}」"
        n += bool(links.add(lid, dst, "from", by="hub/sources.py", note=note))
    return n


def unlinked(since_s: float = 0.0) -> list[dict]:
    from hub import lessons, links
    have = {str(l["src"]) for l in links.all_links() if l["rel"] == "from" and str(l["dst"]).startswith("log:")}
    out = []
    for les in lessons.all_lessons() if hasattr(lessons, "all_lessons") else _all_lessons():
        if str(les["id"]) not in have and les["created_s"] >= since_s:
            out.append(les)
    return out


def _all_lessons() -> list[dict]:
    from hub.leases import connect
    conn = connect()
    try:
        rows = conn.execute("SELECT id, created_s, title, body, evidence FROM lessons").fetchall()
    finally:
        conn.close()
    return [{"id": r[0], "created_s": r[1], "title": r[2], "body": r[3], "evidence": r[4]} for r in rows]


def backfill(since_s: float = 0.0) -> dict:
    todo = unlinked(since_s)
    found = locate(todo)
    return {"lessons_without_source": len(todo), "found": len(found), "linked": link_all(found)}


# --- reading the log back ---------------------------------------------------------------

def _allowed(path: Path) -> bool:
    from hub import agent_sessions
    try:
        real = path.resolve()
        return real.suffix == ".jsonl" and any(str(real).startswith(str(r.resolve()) + "/")
                                               for _m, _a, r in agent_sessions._roots() if r.exists())
    except OSError:
        return False


def _events(line: str) -> list[dict]:
    """One log line as zero or more readable events: who, what, when."""
    try:
        r = json.loads(line)
    except ValueError:
        return []
    stamp = (r.get("timestamp") or "")[:19]
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(_epoch(stamp))) if stamp else ""
    out = []
    p = r.get("payload") or {}
    if p.get("type") == "message" and p.get("role") in ("user", "assistant"):
        for c in p.get("content", []):
            text = c.get("text", "") if isinstance(c, dict) else ""
            if text.strip() and not text.lstrip().startswith(("<", "# AGENTS.md")):
                out.append({"who": "person" if p["role"] == "user" else "agent", "text": text})
    elif p.get("type") in ("custom_tool_call", "function_call"):
        src = p.get("input") or p.get("arguments") or ""
        src = src if isinstance(src, str) else json.dumps(src, ensure_ascii=False)
        # what was run, not the JavaScript round it: commands and hub tools
        cmds = re.findall(r'cmd"?\s*:\s*"((?:[^"\\]|\\.)*)"', src)
        tools = re.findall(r"mcp__wetrobo__(\w+)\(([^)]{0,160})", src)
        text = "\n".join([f"$ {c.encode().decode('unicode_escape', 'ignore') if False else c}" for c in cmds]
                         + [f"hub.{t}({a})" for t, a in tools]) or src
        out.append({"who": "call", "text": text})
    elif p.get("type") in ("custom_tool_call_output", "function_call_output"):
        o = p.get("output")
        o = o if isinstance(o, str) else json.dumps(o, ensure_ascii=False)
        inner = re.findall(r'\\"output\\":\\"((?:[^"\\]|\\.){0,600})', o)
        out.append({"who": "result", "text": " / ".join(i.replace("\\\\n", " ") for i in inner) or o})
    msg = r.get("message") or {}
    if r.get("type") in ("user", "assistant") and isinstance(msg, dict):
        content = msg.get("content")
        if isinstance(content, str):
            if not content.lstrip().startswith("<"):
                out.append({"who": "person" if r["type"] == "user" else "agent", "text": content})
        elif isinstance(content, list):
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "text" and not c.get("text", "").lstrip().startswith("<"):
                    out.append({"who": "person" if r["type"] == "user" else "agent", "text": c["text"]})
                elif c.get("type") == "tool_use":
                    out.append({"who": "call", "text": f"{c.get('name')} {json.dumps(c.get('input'), ensure_ascii=False)}"})
                elif c.get("type") == "tool_result":
                    body = c.get("content")
                    if isinstance(body, list):
                        body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
                    out.append({"who": "result", "text": str(body)})
    for e in out:
        e["at"] = ts
    return out


def excerpt(path: str, offset: int, before: int = 10, after: int = 14, width: int = 1200) -> dict:
    """The conversation round one byte offset of a session log, redacted."""
    from hub.shipper import redact
    p = Path(path)
    if not _allowed(p):
        raise PermissionError("not a session log this hub keeps")
    span = 3 << 20
    with p.open("rb") as f:
        start = max(0, offset - span)
        f.seek(start)
        blob = f.read(offset - start + span)
    lines = blob.split(b"\n")
    if start:
        lines = lines[1:]                                # the first piece is a partial line
        cut = blob.find(b"\n") + 1
    else:
        cut = 0
    pos, idx = start + cut, 0
    for i, raw in enumerate(lines):
        if pos >= offset:
            idx = i
            break
        pos += len(raw) + 1
    pre, post = [], []
    for raw in reversed(lines[:idx]):
        pre[:0] = _events(raw.decode("utf-8", "replace"))
        if len(pre) >= before:
            break
    for raw in lines[idx:]:
        post += _events(raw.decode("utf-8", "replace"))
        if len(post) >= after:
            break
    events = pre[-before:] + post[:after]
    mark = len(pre[-before:])
    for i, e in enumerate(events):
        e["text"] = redact(e["text"][:width] + ("…" if len(e["text"]) > width else ""))[0]
        e["here"] = i == mark
    return {"log": path, "offset": offset, "events": events}


def sources_of(lesson_id) -> list[dict]:
    from hub import links
    out = []
    for link in links.of(lesson_id):
        if link["rel"] == "from" and str(link["id"]).startswith("log:"):
            path, _, off = link["id"][4:].rpartition("#")
            out.append({"log": path, "offset": int(off or 0), "note": link.get("note", ""),
                        "view": f"/lesson/{lesson_id}"})
    return out


def page(lesson_id: int) -> str:
    """/lesson/<id> on the monitor: the lesson, and the log round each place it came from."""
    import html
    from hub import knowledge
    e = knowledge.recall(lesson_id)
    esc = html.escape
    parts = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
             f'<title>Lesson #{lesson_id}</title><style>:root{{--ink:#1d211c;--mute:#5d665a;--bg:#f6f7f5;'
             '--card:#fff;--line:#d9ddd5;--here:#fff3c4;--person:#eaf1fb;--agent:#f1f6ee}'
             '@media (prefers-color-scheme:dark){:root{--ink:#e6e9e3;--mute:#a3ab9f;--bg:#161915;--card:#1f231e;'
             '--line:#353b33;--here:#4a4220;--person:#1f2b3a;--agent:#22301f}}'
             'body{font:15px/1.55 system-ui,sans-serif;max-width:60rem;margin:1rem auto;padding:0 16px;'
             'background:var(--bg);color:var(--ink)}a{color:inherit}.m{color:var(--mute);font-size:13px}'
             '.ev{border-left:3px solid var(--line);padding:.35rem .7rem;margin:.3rem 0;background:var(--card);'
             'white-space:pre-wrap;overflow-wrap:anywhere;font-size:13.5px}.person{background:var(--person)}'
             '.agent{background:var(--agent)}.here{outline:2px solid #c9a227;background:var(--here)}'
             'code{font-size:12.5px}</style><p class="m"><a href="/">← monitor</a></p>',
             f'<h1 style="font-size:1.3rem;text-wrap:balance">#{lesson_id} {esc(e.get("title", ""))}</h1>',
             f'<p class="m">{esc(e.get("kind", ""))} · {esc(e.get("scope", ""))} · {esc(e.get("author", "") or "")}</p>',
             f'<p>{esc(e.get("body", ""))}</p>', f'<p class="m">evidence: {esc(str(e.get("evidence", "")))}</p>']
    srcs = sources_of(lesson_id)
    if not srcs:
        parts.append('<p class="m">No session log found for this lesson (it may come from outside the '
                     'sessions, e.g. a paper or another site).</p>')
    for s_ in srcs:
        parts.append(f'<h2 style="font-size:1.05rem">Where it came from — {esc(s_["note"])}</h2>'
                     f'<p class="m"><code>{esc(s_["log"])}</code></p>')
        try:
            for ev in excerpt(s_["log"], s_["offset"])["events"]:
                cls = f'ev {ev["who"]}' + (" here" if ev["here"] else "")
                parts.append(f'<div class="{cls}"><span class="m">{esc(ev["at"][5:16])} {ev["who"]}</span>\n'
                             f'{esc(ev["text"])}</div>')
        except (OSError, PermissionError) as exc:
            parts.append(f'<p class="m">log not readable here ({esc(str(exc))}); the archive on the lab '
                         'server keeps a copy.</p>')
    return "".join(parts)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backfill", action="store_true")
    p.add_argument("--of", metavar="LESSON_ID")
    p.add_argument("--watch", action="store_true")
    p.add_argument("--interval-s", type=float, default=3600.0)
    a = p.parse_args()
    if a.backfill:
        print(json.dumps(backfill(), indent=1))
    elif a.of:
        for s in sources_of(a.of):
            print(s["note"], s["log"])
            for e in excerpt(s["log"], s["offset"], 4, 6, 300)["events"]:
                print(("→ " if e["here"] else "  ") + f"{e['at'][5:16]} {e['who']:6s} {' '.join(e['text'].split())[:300]}")
    elif a.watch:
        while True:
            try:
                r = backfill(since_s=time.time() - 3 * 86400)
                if r["linked"]:
                    print(json.dumps({"unix_s": round(time.time()), **r}), flush=True)
            except Exception as exc:                    # noqa: BLE001
                print(json.dumps({"unix_s": time.time(), "error": str(exc)[:200]}), flush=True)
            time.sleep(a.interval_s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
