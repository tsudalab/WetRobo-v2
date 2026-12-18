"""Instructions from the lab to whoever is working, delivered whether they ask or not.

The notes board works when an agent remembers to read it. An instruction that
matters — stop using the left mount, the flask is in a new position, do not run
anything over the weekend — cannot depend on that. So a directive is attached to
every tool result the hub returns until the agent acknowledges it by name. An agent
that calls anything at all sees it; one that acknowledges it stops seeing it; and
the hub keeps the record of who acknowledged what and when.

    python3 hub/directives.py post --body "the flask moved 5 cm left; re-measure"
    python3 hub/directives.py post --member member_k --body "use arm1 only this week"
    python3 hub/directives.py list
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub.leases import connect  # noqa: E402


def _ensure(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS directives(
        id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT, scope TEXT, target TEXT,
        body TEXT, created_s REAL, retired_s REAL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS directive_acks(
        directive_id INTEGER, who TEXT, acked_s REAL,
        PRIMARY KEY (directive_id, who))""")


def post(author: str, body: str, member: str = "", arm: str = "") -> dict:
    """A directive for everyone, for one member, or for whoever uses one arm."""
    scope, target = "all", ""
    if member:
        scope, target = "member", member
    elif arm:
        scope, target = "arm", arm
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute("""INSERT INTO directives(author,scope,target,body,created_s,
                              retired_s) VALUES(?,?,?,?,?,NULL)""",
                           (author, scope, target, body.strip(), time.time()))
        return {"id": int(cur.lastrowid), "scope": scope, "target": target,
                "body": body.strip(),
                "note": "every hub tool now carries this until it is acknowledged"}
    finally:
        conn.close()


def retire(directive_id: int) -> bool:
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute("UPDATE directives SET retired_s=? WHERE id=? AND retired_s IS NULL",
                           (time.time(), directive_id))
        return cur.rowcount > 0
    finally:
        conn.close()


def acknowledge(directive_id: int, who: str) -> dict:
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("INSERT OR REPLACE INTO directive_acks(directive_id,who,acked_s) "
                     "VALUES(?,?,?)", (directive_id, who, time.time()))
        return {"acknowledged": directive_id, "by": who}
    finally:
        conn.close()


def live(who: str = "", arm: str = "") -> list[dict]:
    """Directives this caller has not acknowledged yet ("labowner-codex" also gets labowner's)."""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("""SELECT d.id,d.author,d.scope,d.target,d.body,d.created_s
                               FROM directives d
                               WHERE d.retired_s IS NULL
                                 AND (d.scope='all'
                                      OR (d.scope='member' AND d.target IN (?, ?))
                                      OR (d.scope='arm' AND d.target=?))
                                 AND NOT EXISTS (SELECT 1 FROM directive_acks a
                                                 WHERE a.directive_id=d.id AND a.who IN (?, ?))
                               ORDER BY d.id""", (who, who.split("-")[0], arm, who, who.split("-")[0])).fetchall()
        keys = ("id", "author", "scope", "target", "body", "created_s")
        return [dict(zip(keys, row)) for row in rows]
    finally:
        conn.close()


def all_directives(include_retired: bool = False) -> list[dict]:
    conn = connect()
    try:
        _ensure(conn)
        sql = ("SELECT id,author,scope,target,body,created_s,retired_s FROM directives"
               + ("" if include_retired else " WHERE retired_s IS NULL") + " ORDER BY id DESC")
        rows = conn.execute(sql).fetchall()
        keys = ("id", "author", "scope", "target", "body", "created_s", "retired_s")
        out = []
        for row in rows:
            record = dict(zip(keys, row))
            acks = conn.execute("SELECT who,acked_s FROM directive_acks WHERE directive_id=?",
                                (record["id"],)).fetchall()
            record["acknowledged_by"] = [{"who": w, "at_s": s} for w, s in acks]
            out.append(record)
        return out
    finally:
        conn.close()


def attach(result: dict, who: str, arm: str = "") -> dict:
    """Hang unacknowledged directives on a tool result, where they cannot be missed."""
    pending = live(who, arm)
    if pending and isinstance(result, dict):
        result = dict(result)
        result["lab_directives"] = [
            {"id": d["id"], "from": d["author"], "says": d["body"]} for d in pending]
        result["lab_directives_note"] = (
            "these stay on every result until you acknowledge them with "
            "acknowledge_directive; read them before your next action")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)

    one = sub.add_parser("post")
    one.add_argument("--body", required=True)
    one.add_argument("--author", default="lab")
    one.add_argument("--member", default="")
    one.add_argument("--arm", default="")

    sub.add_parser("list").add_argument("--all", action="store_true")

    two = sub.add_parser("retire")
    two.add_argument("--id", type=int, required=True)

    args = parser.parse_args()
    if args.action == "post":
        result = post(args.author, args.body, args.member, args.arm)
    elif args.action == "retire":
        result = {"retired": retire(args.id)}
    else:
        result = all_directives(getattr(args, "all", False))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
