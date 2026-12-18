"""What went wrong on this bench, kept where the next person will see it.

Certified tasks carry what worked. This carries what did not, at two levels of
trust that are never mixed:

* incidents — recorded by the hub itself when it refuses a motion, when a guard
  trips, when a replay fails. Facts, with who and when. Counted, so a pitfall that
  three members have hit reads differently from one person's bad afternoon.
* lessons — short "when this happens, do that" notes written by the half-daily
  review from those incidents and the replay feedback. An agent wrote them, so they
  are labelled observations, with the incidents that prompted them.
* insights — what worked better than expected, which never trips an error and so
  is never recorded by accident: an approach direction that grips more reliably, a
  speed that settles faster. Shared by a member's agent the moment it notices, or
  found by the review in session transcripts. Others confirm the ones that worked
  for them too, and the most-confirmed come first.

Both reach every agent through AGENTS.override.md and the library tool, and nobody
has to remember to read a board.
"""
from __future__ import annotations

import json
import re
import time

from pathlib import Path

from hub.leases import connect

ROOT = Path(__file__).resolve().parent.parent


def _ensure(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS incidents(
        id INTEGER PRIMARY KEY AUTOINCREMENT, unix_s REAL, who TEXT, arm TEXT,
        kind TEXT, detail TEXT, task TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS lessons(
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_s REAL, author TEXT,
        title TEXT, body TEXT, evidence TEXT, retired_s REAL)""")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(lessons)")}
    if "kind" not in columns:
        conn.execute("ALTER TABLE lessons ADD COLUMN kind TEXT DEFAULT 'lesson'")
    if "task" not in columns:
        conn.execute("ALTER TABLE lessons ADD COLUMN task TEXT DEFAULT ''")
    if "scope" not in columns:
        # "general": holds on any WetRobo robot and travels between sites. Otherwise the
        # name of the site it was learned on: true here, not necessarily anywhere else.
        conn.execute("ALTER TABLE lessons ADD COLUMN scope TEXT DEFAULT ''")
    for column, ddl in (("tags", "TEXT DEFAULT '[]'"), ("one_line", "TEXT DEFAULT ''"),
                        ("status", "TEXT DEFAULT 'active'"), ("implemented_in", "TEXT DEFAULT ''"),
                        ("protected", "INTEGER DEFAULT 0"), ("protected_by", "TEXT DEFAULT ''")):
        if column not in columns:
            conn.execute(f"ALTER TABLE lessons ADD COLUMN {column} {ddl}")
    conn.execute("""CREATE TABLE IF NOT EXISTS confirmations(
        lesson_id INTEGER, who TEXT, unix_s REAL, note TEXT,
        PRIMARY KEY (lesson_id, who))""")


def kind_of(detail: str) -> str:
    """The stable part of a message, so the same pitfall groups across runs."""
    text = re.sub(r"[-+]?\d+(\.\d+)?", "#", detail.strip().splitlines()[0] if detail else "")
    return text[:90]


def record(who: str, kind: str, detail: str, arm: str = "", task: str = "") -> None:
    """Never let bookkeeping break the thing it is recording."""
    try:
        conn = connect()
        try:
            _ensure(conn)
            conn.execute("INSERT INTO incidents(unix_s,who,arm,kind,detail,task) "
                         "VALUES(?,?,?,?,?,?)",
                         (time.time(), who or "operator", arm, kind, detail[:600], task))
        finally:
            conn.close()
    except Exception:                                   # noqa: BLE001
        pass


def recent_incidents(who: str, hours: float = 6.0, limit: int = 8) -> list[dict]:
    """What the hub recorded against this person lately, newest first."""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("SELECT unix_s, kind, detail, arm FROM incidents WHERE who=? AND unix_s>=? "
                            "ORDER BY id DESC LIMIT ?", (who, time.time() - hours * 3600, limit)).fetchall()
    finally:
        conn.close()
    return [{"minutes_ago": round((time.time() - r[0]) / 60), "kind": r[1], "detail": r[2][:200],
             "arm": r[3]} for r in rows]


def pitfalls(days: float = 30.0, limit: int = 8) -> list[dict]:
    """The incidents that keep happening, most widespread first."""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("SELECT who, kind, detail, unix_s FROM incidents WHERE unix_s>=?",
                            (time.time() - days * 86400,)).fetchall()
    finally:
        conn.close()
    groups: dict[str, dict] = {}
    for who, kind, detail, unix_s in rows:
        key = f"{kind}|{kind_of(detail)}"
        g = groups.setdefault(key, {"kind": kind, "pattern": kind_of(detail),
                                    "example": detail[:240], "count": 0, "people": set(),
                                    "last_s": 0.0})
        g["count"] += 1
        g["people"].add(who)
        g["last_s"] = max(g["last_s"], unix_s)
    # Five refusals at 19 mm against a 20 mm margin are one pattern, not five facts:
    # the shortfall range says whether the margin or the model is the problem.
    for who, kind, detail, unix_s in rows:
        found = re.search(r"came (\d+) mm from an obstacle.*?margin (\d+) mm", detail)
        if found:
            g = groups.get(f"{kind}|{kind_of(detail)}")
            if g is not None:
                g.setdefault("shortfalls_mm", []).append(int(found.group(2)) - int(found.group(1)))
    for g in groups.values():
        if g.get("shortfalls_mm"):
            lo, hi = min(g["shortfalls_mm"]), max(g["shortfalls_mm"])
            g["summary"] = (f"path refused {g['count']} times, short of the margin by "
                            f"{lo}–{hi} mm: that close, suspect the gripper model or the margin, "
                            f"not the scene")
    ranked = sorted(groups.values(), key=lambda g: (len(g["people"]), g["count"]), reverse=True)
    for g in ranked:
        g["people"] = sorted(g["people"])
    return ranked[:limit]


def add_lesson(author: str, title: str, body: str, evidence: list | None = None) -> int:
    conn = connect()
    try:
        _ensure(conn)
        from hub import knowledge
        cur = conn.execute("INSERT INTO lessons(created_s,author,title,body,evidence,retired_s,"
                           "kind,scope,tags,one_line,status) VALUES(?,?,?,?,?,NULL,'rule','',?,?,'active')",
                           (time.time(), author, title.strip()[:120], body.strip()[:800],
                            json.dumps(evidence or []), json.dumps(["pitfall"]),
                            knowledge.first_sentence(body)))
        return int(cur.lastrowid)
    finally:
        conn.close()


def site_name() -> str:
    try:
        return json.loads((ROOT / "site" / "registry" / "site.json").read_text())["name"]
    except (OSError, ValueError, KeyError):
        import socket
        return socket.gethostname()


def normal_scope(scope: str) -> str:
    scope = (scope or "").strip().lower()
    if scope in ("general", "any", "any robot", "any_robot"):
        return "general"
    if scope in ("this_robot", "this robot", "site", "local"):
        return site_name()
    return scope


def share(author: str, title: str, body: str, task: str = "",
          evidence: list | str | None = None, scope: str = "", kind: str = "rule",
          tags: list | str | None = None, one_line: str = "") -> dict:
    """One entry of knowledge, from whoever noticed it.

    `kind`: policy (the person's decision, quoted), rule (when this, do that), fact (a
    measurement). `scope` is "general" when it holds on any WetRobo robot, "this_robot"
    when it depends on this bench. `one_line` (≤140 chars) is what the index shows;
    left empty, the first sentence of the body is used.
    """
    from hub import knowledge
    kind = kind if kind in ("policy", "rule", "fact", "pitfall") else "rule"
    conn = connect()
    try:
        _ensure(conn)
        for existing_id, existing_title in conn.execute(
                "SELECT id,title FROM lessons WHERE retired_s IS NULL"):
            if existing_title.strip().lower() == title.strip().lower() or \
                    similar_titles(existing_title, title):
                # Already known: count it as a confirmation instead of a duplicate.
                conn.execute("INSERT OR REPLACE INTO confirmations VALUES(?,?,?,?)",
                             (existing_id, author, time.time(), body[:300]))
                return {"id": existing_id, "already_known": True, "confirmed_by_you": True}
        cur = conn.execute("INSERT INTO lessons(created_s,author,title,body,evidence,"
                           "retired_s,kind,task,scope,tags,one_line,status) "
                           "VALUES(?,?,?,?,?,NULL,?,?,?,?,?,'active')",
                           (time.time(), author, title.strip()[:120], body.strip()[:800],
                            json.dumps(evidence) if not isinstance(evidence, str)
                            else evidence, kind, task, normal_scope(scope),
                            json.dumps(knowledge.normal_tags(tags)),
                            (one_line or knowledge.first_sentence(body)).strip()[:140]))
        new_id = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    try:
        from hub import links
        linked = links.link_new(new_id)
    except Exception:                                   # noqa: BLE001 - linking is extra
        linked = []
    return {"id": new_id, "shared": True, **({"linked": linked} if linked else {})}


def active(include_retired: bool = False) -> list[dict]:
    """Every row with every field, for the knowledge index."""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT l.id,l.created_s,l.author,l.title,l.body,l.evidence,l.task,l.scope,l.kind,"
            "l.tags,l.one_line,l.status,l.implemented_in,l.retired_s,"
            "(SELECT COUNT(*) FROM confirmations c WHERE c.lesson_id=l.id) AS n,l.protected FROM lessons l "
            + ("" if include_retired else "WHERE l.retired_s IS NULL AND COALESCE(l.status,'active')='active' ")
            + "ORDER BY l.id").fetchall()
    finally:
        conn.close()
    keys = ("id", "created_s", "author", "title", "body", "evidence", "task", "scope", "kind",
            "tags", "one_line", "status", "implemented_in", "retired_s", "confirmations", "protected")
    return [dict(zip(keys, r)) for r in rows]


def protect(lesson_id: int, by: str = "operator") -> None:
    """The person who runs the bench decided this: no review merges, rewrites or
    retires it; a later session that contradicts it is recorded as a pitfall."""
    set_fields(lesson_id, protected=1, protected_by=by)


def protected_ids() -> set[int]:
    conn = connect()
    try:
        return {r[0] for r in conn.execute("SELECT id FROM lessons WHERE protected=1")}
    finally:
        conn.close()


def set_fields(lesson_id: int, **fields) -> None:
    """Classification after the fact: kind, tags, one_line, scope."""
    from hub import knowledge
    allowed = {"kind", "tags", "one_line", "scope", "task", "protected", "protected_by"}
    conn = connect()
    try:
        _ensure(conn)
        for key, value in fields.items():
            if key not in allowed or value in (None, ""):
                continue
            if key == "tags":
                value = json.dumps(knowledge.normal_tags(value))
            if key == "scope":
                value = normal_scope(value)
            if key == "one_line":
                value = str(value)[:140]
            conn.execute(f"UPDATE lessons SET {key}=? WHERE id=?", (value, lesson_id))
    finally:
        conn.close()


def retire_implemented(lesson_id: int, where: str, who: str) -> None:
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("UPDATE lessons SET retired_s=?, status='retired', implemented_in=? WHERE id=?",
                     (time.time(), f"{where} (marked by {who})"[:200], lesson_id))
    finally:
        conn.close()


STOPWORDS = {"the", "a", "an", "of", "to", "for", "and", "or", "in", "on", "with", "before", "after",
             "when", "check", "verify", "investigate", "inspect", "separately", "missing", "absent",
             "from", "by", "as", "is", "not", "do", "use", "at", "into"}


def _words(title: str) -> set:
    words = re.findall(r"[a-z0-9]+", title.lower())
    words = [w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words]
    return {w for w in words if w not in STOPWORDS}


def similar_titles(a: str, b: str) -> bool:
    """'Check clearance assumptions' and 'Check near-margin refusals' are one lesson;
    the half-daily review kept writing the same three lessons from the same incidents
    under slightly different titles."""
    x, y = _words(a), _words(b)
    if not x or not y:
        return False
    return len(x & y) / len(x | y) >= 0.5


def confirm(lesson_id: int, who: str, note: str = "") -> dict:
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("INSERT OR REPLACE INTO confirmations VALUES(?,?,?,?)",
                     (lesson_id, who, time.time(), note[:300]))
        n = conn.execute("SELECT COUNT(*) FROM confirmations WHERE lesson_id=?",
                         (lesson_id,)).fetchone()[0]
        return {"id": lesson_id, "confirmations": n}
    finally:
        conn.close()


def lessons(limit: int = 12, kind: str = "lesson") -> list[dict]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT l.id,l.created_s,l.author,l.title,l.body,l.evidence,l.task,l.scope,"
            "(SELECT COUNT(*) FROM confirmations c WHERE c.lesson_id=l.id) AS n "
            "FROM lessons l WHERE l.retired_s IS NULL AND COALESCE(l.kind,'lesson')=? "
            "ORDER BY n DESC, l.id DESC LIMIT ?", (kind, limit)).fetchall()
    finally:
        conn.close()
    keys = ("id", "created_s", "author", "title", "body", "evidence", "task", "scope",
            "confirmations")
    return [dict(zip(keys, r)) for r in rows]


def insights(limit: int = 12, task: str = "") -> list[dict]:
    found = lessons(limit=200, kind="insight")
    if task:
        found = [i for i in found if i["task"] in ("", task)]
    return found[:limit]


def set_scope(lesson_id: int, scope: str) -> None:
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("UPDATE lessons SET scope=? WHERE id=?", (normal_scope(scope), lesson_id))
    finally:
        conn.close()


def read(lesson_id: int) -> dict:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT id,created_s,author,title,body,evidence,task,scope,kind,"
                           "tags,one_line,status,implemented_in,retired_s,"
                           "(SELECT COUNT(*) FROM confirmations c WHERE c.lesson_id=l.id) FROM lessons l "
                           "WHERE id=?", (lesson_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise KeyError(f"no tip or lesson with id {lesson_id}")
    keys = ("id", "created_s", "author", "title", "body", "evidence", "task", "scope", "kind",
            "tags", "one_line", "status", "implemented_in", "retired_s", "confirmations", "protected")
    return dict(zip(keys, row))


def retire_lesson(lesson_id: int, status: str = "retired", note: str = "", force: bool = False) -> None:
    if not force and lesson_id in protected_ids():
        raise PermissionError(f"#{lesson_id} is protected (the operator's decision); it is not retired by a review")
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("UPDATE lessons SET retired_s=?, status=?, implemented_in=? WHERE id=?",
                     (time.time(), status, note[:200], lesson_id))
    finally:
        conn.close()


def markdown(days: float = 30.0) -> str:
    """The section every agent reads at the start of a session."""
    lines = ["## What has gone wrong on this bench", ""]
    found = pitfalls(days)
    if found:
        lines += [f"Recorded by the hub over the last {days:.0f} days — facts, most "
                  "widespread first:", ""]
        for g in found:
            who = f"{len(g['people'])} people" if len(g["people"]) > 1 else g["people"][0]
            lines.append(f"- **{g['kind']}** ×{g['count']} ({who}): {g['example']}")
    else:
        lines.append("Nothing recorded yet.")
    site = site_name()
    tips = insights(limit=40)
    taught = lessons()

    def line(item: dict) -> str:
        # An index line: the title and the first sentence. The full text is one call
        # away (`insight` with the id), so the instructions stay short as tips accumulate.
        where = f" [{item['task']}]" if item.get("task") else ""
        first = (item["body"] or "").split(". ")[0][:150]
        return f"- **{item['title']}**{where} — {first} (id {item['id']}, confirmed {item['confirmations']})"

    groups = [("general", "## Tips that hold on any WetRobo robot (index)",
               "One line each; `insight` with the id gives the full text and evidence. Prefer these."),
              (site, f"## Tips specific to this robot ({site})",
               "True on this bench — its cameras, frames, room. Check before relying on them "
               "elsewhere, and do not build a skill that needs them."),
              ("", "## Tips not yet sorted",
               "Shared without saying whether they depend on this bench. When you share, say "
               "scope=general or scope=this_robot.")]
    any_tip = False
    for scope, heading, note in groups:
        mine = [i for i in tips if (i.get("scope") or "") == scope][:12]
        mine += [l for l in taught if (l.get("scope") or "") == scope][:6] if scope != "" else []
        if not mine:
            continue
        any_tip = True
        lines += ["", heading, "", note, ""] + [line(i) for i in mine]
    other_sites = sorted({i.get("scope") for i in tips if i.get("scope") not in ("general", site, "", None)})
    if other_sites:
        lines += ["", f"(Tips from other sites — {', '.join(other_sites)} — are kept but not shown.)"]
    if not any_tip:
        lines += ["", "## Tips", "", "None yet; the review adds them as sessions accumulate."]
    unsorted_lessons = [l for l in taught if not l.get("scope")]
    if unsorted_lessons:
        lines += ["", "Lessons drawn from those by the half-daily review — an agent's "
                  "reading of the incidents, not certified:", ""]
        lines += [f"- **{l['title']}** — {l['body']}" for l in unsorted_lessons]
    return "\n".join(lines) + "\n"


# ---- reaching sessions that are already running ---------------------------------
# Instructions are read once, at the start of a session, and people work in one
# session for hours. What the review (or the operator) adds in the meantime rides on
# the next hub result each running session gets, once, with the id it reached.
SEEN_DIR = ROOT / "state" / "lessons_seen"


def _seen_path(who: str) -> "Path":
    return SEEN_DIR / f"{(who or 'operator').replace('/', '_')}.json"


def unseen(who: str, limit: int = 5) -> list[dict]:
    """New tips and lessons this person's session has not been shown yet."""
    try:
        last = int(json.loads(_seen_path(who).read_text()).get("last_id", 0))
    except (OSError, ValueError):
        last = _newest_id()                      # a session that just started read them in its instructions
        mark_seen(who, last)
    conn = connect()
    try:
        _ensure(conn)
        site = site_name()
        rows = conn.execute(
            "SELECT id, author, title, COALESCE(NULLIF(one_line,''), body), scope, kind FROM lessons "
            "WHERE id>? AND retired_s IS NULL AND (scope IN ('general','') OR scope=?) ORDER BY id LIMIT ?",
            (last, site, limit)).fetchall()
    finally:
        conn.close()
    return [{"id": r[0], "from": r[1], "title": r[2], "one_line": r[3][:140], "scope": r[4] or "unsorted",
             "kind": r[5] or "rule"} for r in rows]


def _newest_id() -> int:
    conn = connect()
    try:
        _ensure(conn)
        return int(conn.execute("SELECT COALESCE(MAX(id),0) FROM lessons").fetchone()[0])
    finally:
        conn.close()


def mark_seen(who: str, last_id: int) -> None:
    try:
        SEEN_DIR.mkdir(parents=True, exist_ok=True)
        _seen_path(who).write_text(json.dumps({"last_id": int(last_id), "unix_s": time.time()}))
    except OSError:
        pass


def attach_news(result: dict, who: str) -> dict:
    """Hang what was learned since this session last looked on a tool result, once."""
    if not isinstance(result, dict):
        return result
    news = unseen(who)
    if not news:
        return result
    result = dict(result)
    result["new_since_you_started"] = news
    result["new_since_you_started_note"] = (
        "learned on this bench since your session began (by the review, or recorded by the "
        "operator); shown once — take it into account before your next action")
    mark_seen(who, max(n["id"] for n in news))
    return result
