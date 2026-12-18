"""The lab notes board: short, real-time messages between the labs' agents.

Anything durable belongs in git. This is for the things that are true right now
and would otherwise be lost — "the overhead camera is index 1 today", "arm2's
flask is 3 cm left of where the demo has it". Agents read the board when they
start and post what the next one would want to know.
"""
from __future__ import annotations

import time

from hub.leases import connect


def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, unix_s REAL, author TEXT,
        arm TEXT, tag TEXT, body TEXT)""")


def post(author: str, body: str, arm: str = "", tag: str = "") -> dict:
    conn = connect()
    try:
        _ensure(conn)
        now = time.time()
        cur = conn.execute("INSERT INTO notes(unix_s,author,arm,tag,body) VALUES(?,?,?,?,?)",
                           (now, author, arm, tag, body))
        return {"id": cur.lastrowid, "unix_s": now, "author": author,
                "arm": arm, "tag": tag, "body": body}
    finally:
        conn.close()


def read(limit: int = 30, arm: str = "", since_s: float | None = None) -> list[dict]:
    conn = connect()
    try:
        _ensure(conn)
        sql = "SELECT id,unix_s,author,arm,tag,body FROM notes WHERE 1=1"
        params: list = []
        if arm:
            sql += " AND (arm=? OR arm='')"
            params.append(arm)
        if since_s is not None:
            sql += " AND unix_s>=?"
            params.append(since_s)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        keys = ("id", "unix_s", "author", "arm", "tag", "body")
        return [dict(zip(keys, r)) for r in rows]
    finally:
        conn.close()
