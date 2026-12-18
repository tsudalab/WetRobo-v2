"""Arm leases: who may command which arm, decided by SQLite, not by judgement.

One row per arm. Acquiring is an atomic conditional update, so two agents racing
for the same arm cannot both win. A lease expires on its own if the holder stops
renewing, which is what keeps a crashed session from parking an arm forever.
Anyone may call `stop`; that is deliberate.
"""
from __future__ import annotations

import json
import os
import hashlib
import secrets
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "state" / "hub.sqlite"


def required() -> bool:
    """Whether arms on this bench are leased at all. A bench with one robot may say
    "leases": false in site/registry/site.json (partnerlab, operator 2026-11-07: "only one robot is used here,
    so drop arm acquire on this bench"): the arm then moves without a lease and acquire_arm,
    renew_arm and release_arm answer at once."""
    import json
    try:
        return json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("leases", True) is not False
    except (OSError, ValueError):
        return True
DEFAULT_TTL_S = 900.0
# Fairness, once there is more than one person per arm:
MAX_HOLD_S = 2 * 3600.0     # past this, a lease is not renewed while someone waits
OFFER_S = 300.0             # a freed arm is kept for the first in line this long
STALE_WAIT_S = 1800.0       # someone in line not heard from in this long has left


class ArmBusy(RuntimeError):
    """The arm is someone else's for now; the caller may have been put in line."""

    def __init__(self, message: str, info: dict):
        super().__init__(message)
        self.info = info


def connect() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=10, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS leases(
        arm TEXT PRIMARY KEY, token TEXT, holder TEXT, purpose TEXT,
        acquired_s REAL, renewed_s REAL, ttl_s REAL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS waitlist(
        arm TEXT, holder TEXT, purpose TEXT, joined_s REAL, seen_s REAL, offered_s REAL,
        PRIMARY KEY (arm, holder))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, unix_s REAL, arm TEXT,
        kind TEXT, holder TEXT, detail TEXT)""")
    return conn


STOPS = ROOT / "state" / "stops"


def log(conn, arm, kind, holder="", detail=""):
    now = time.time()
    cur = conn.execute("INSERT INTO events(unix_s,arm,kind,holder,detail) VALUES(?,?,?,?,?)",
                       (now, arm, kind, holder, detail))
    if kind == "stop":                              # also where a reader without write access can see it
        try:
            STOPS.mkdir(parents=True, exist_ok=True)
            tmp = STOPS / f".{arm}.{os.getpid()}.tmp"
            tmp.write_text(json.dumps({"id": cur.lastrowid, "unix_s": now, "holder": holder, "detail": detail}))
            tmp.replace(STOPS / f"{arm}.json")
        except OSError:
            pass


def last_stop_id(arm: str) -> int:
    """The id of the arm's latest stop: what a running motion compares with to notice a stop made meanwhile.

    From the database when it can be opened; otherwise from state/stops/<arm>.json, which log() writes on every
    stop. A process in a sandbox that cannot write anywhere near the database cannot open it even read-only (its
    write-ahead log needs a shared-memory file): on 2026-12-02 an agent's timed close failed for that reason. As a
    last resort the database is read as an immutable file, which sees no stop newer than its last checkpoint."""
    import sqlite3
    query = "SELECT COALESCE(MAX(rowid),0) FROM events WHERE arm=? AND kind='stop'"
    try:
        with sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=0.1) as conn:
            return int(conn.execute(query, (arm,)).fetchone()[0])
    except sqlite3.Error:
        pass
    try:
        return int(json.loads((STOPS / f"{arm}.json").read_text())["id"])
    except (OSError, ValueError, KeyError):
        pass
    try:
        with sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True, timeout=0.1) as conn:
            return int(conn.execute(query, (arm,)).fetchone()[0])
    except sqlite3.Error:
        return 0


def active(conn, arm: str) -> dict | None:
    row = conn.execute("SELECT arm,token,holder,purpose,acquired_s,renewed_s,ttl_s "
                       "FROM leases WHERE arm=?", (arm,)).fetchone()
    if not row:
        return None
    keys = ("arm", "token", "holder", "purpose", "acquired_s", "renewed_s", "ttl_s")
    lease = dict(zip(keys, row))
    if time.time() - lease["renewed_s"] > lease["ttl_s"]:
        return None
    return lease


def _line(conn, arm: str) -> list[dict]:
    """Who is waiting for this arm, first first; people who have gone are dropped."""
    now = time.time()
    for holder, in conn.execute("SELECT holder FROM waitlist WHERE arm=? AND seen_s<?",
                                (arm, now - STALE_WAIT_S)).fetchall():
        conn.execute("DELETE FROM waitlist WHERE arm=? AND holder=?", (arm, holder))
        log(conn, arm, "left the line", holder, "not heard from")
    rows = conn.execute("SELECT holder,purpose,joined_s,seen_s,offered_s FROM waitlist "
                        "WHERE arm=? ORDER BY joined_s", (arm,)).fetchall()
    return [dict(zip(("holder", "purpose", "joined_s", "seen_s", "offered_s"), r)) for r in rows]


def _kept_for(conn, arm: str, holder: str) -> dict | None:
    """If a free arm is being kept for someone first in line, who — else None.

    The first in line gets OFFER_S to take a freed arm; the clock starts the first
    time anyone looks at the free arm. If they do not come, the next person is offered.
    """
    now = time.time()
    while True:
        line = _line(conn, arm)
        if not line or line[0]["holder"] == holder:
            return None
        head = line[0]
        if head["offered_s"] is None:
            conn.execute("UPDATE waitlist SET offered_s=? WHERE arm=? AND holder=?",
                         (now, arm, head["holder"]))
            log(conn, arm, "offered", head["holder"], f"{OFFER_S:.0f} s to take it")
            head["offered_s"] = now
        if now - head["offered_s"] < OFFER_S:
            return head
        conn.execute("DELETE FROM waitlist WHERE arm=? AND holder=?", (arm, head["holder"]))
        log(conn, arm, "passed over", head["holder"], "did not take the arm in time")


def _join(conn, arm: str, holder: str, purpose: str) -> int:
    now = time.time()
    conn.execute("INSERT INTO waitlist(arm,holder,purpose,joined_s,seen_s,offered_s) "
                 "VALUES(?,?,?,?,?,NULL) ON CONFLICT(arm,holder) DO UPDATE SET seen_s=excluded.seen_s, "
                 "purpose=excluded.purpose", (arm, holder, purpose, now, now))
    line = _line(conn, arm)
    return next(i for i, w in enumerate(line) if w["holder"] == holder) + 1


def _digest(token: str) -> str:
    """What the database keeps instead of the token.

    Members write to this database, so they can read it. A stored token would let
    anyone present someone else's lease; a stored digest proves nothing to a reader.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def _kept_file() -> Path:
    return DB.parent / "tables_kept.json"


def kept_tables() -> dict:
    """Tables a person keeps for a while: {table: {"for": [holders], "by", "since", "why"}}."""
    try:
        return json.loads(_kept_file().read_text())
    except (OSError, ValueError):
        return {}


def keep_table(table: str, holders: list[str], by: str = "", why: str = "") -> dict:
    """Keep a whole table for these holders until free_table (operator, 2026-12-18: "for a while the right
    table is mine alone; the others use only the left table"). Nobody else is lent its arms meanwhile; a lease
    someone else already holds there runs to its end."""
    from hub import registry
    if table not in registry.tables():
        raise ValueError(f"no table {table!r}; this bench has {sorted(registry.tables())}")
    kept = kept_tables()
    kept[table] = {"for": sorted(set(holders)), "by": by, "why": why, "since": time.strftime("%Y-%m-%d %H:%M")}
    tmp = _kept_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(_kept_file())
    return kept[table]


def free_table(table: str) -> bool:
    kept = kept_tables()
    if kept.pop(table, None) is None:
        return False
    tmp = _kept_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(_kept_file())
    return True


def table_kept_from(arm: str, holder: str) -> dict | None:
    """The keeping that stands between this holder and the arm — {"table", "for", "open": other arms} — or None."""
    kept = kept_tables()
    if not kept:
        return None
    try:
        from hub import registry
        tables = registry.tables()
    except Exception:
        return None
    for table, row in kept.items():
        if arm in tables.get(table, []) and holder not in row.get("for", []):
            return {"table": table, "for": row.get("for", []), "since": row.get("since"),
                    "open": {t: arms for t, arms in tables.items() if t not in kept}}
    return None


def _blocked(conn, arm: str, holder: str, now_s: float) -> tuple[str, dict, bool] | None:
    """Why this holder cannot have the arm now — (message, info, may join the line) — or None.
    Inside the caller's transaction."""
    kept = table_kept_from(arm, holder)
    if kept:
        elsewhere = "; ".join(f"the {t} table ({', '.join(arms)}) is open" for t, arms in kept["open"].items())
        return (f"{arm} stands on the {kept['table']} table, which is kept for {', '.join(kept['for'])} for now"
                + (f"; {elsewhere}" if elsewhere else ""),
                {"arm": arm, "table": kept["table"], "table_kept_for": kept["for"], "open_tables": kept["open"]},
                False)
    current = active(conn, arm)
    if current and current["holder"] != holder:
        held_for = now_s - current["acquired_s"]
        info = {"arm": arm, "held_by": current["holder"],
                "purpose": current["purpose"] or "no purpose given",
                "held_for_s": round(held_for),
                "max_hold_reached_in_s": max(0, round(MAX_HOLD_S - held_for))}
        return (f"{arm} is held by {current['holder']} ({info['purpose']}, "
                f"{held_for:.0f}s so far)", info, True)
    if current is None:
        kept = _kept_for(conn, arm, holder)
        if kept:
            info = {"arm": arm, "kept_for": kept["holder"],
                    "until_s": round(kept["offered_s"] + OFFER_S - now_s)}
            return (f"{arm} is free but kept for {kept['holder']}, first in line, "
                    f"for {info['until_s']} more seconds", info, True)
    elif now_s - current["acquired_s"] > MAX_HOLD_S and _line(conn, arm):
        return (f"you have held {arm} for {(now_s - current['acquired_s']) / 3600:.1f} h "
                f"and someone is waiting; release it", {"arm": arm, "max_hold": True}, False)
    return None


def _grant(conn, arm: str, holder: str, purpose: str, ttl_s: float) -> dict:
    """Write the lease (the caller found nothing in the way, in this transaction)."""
    current = active(conn, arm)
    conn.execute("DELETE FROM waitlist WHERE arm=? AND holder=?", (arm, holder))
    now = time.time()
    # Re-acquiring your own lease issues a fresh token: the old one cannot be
    # handed back, because only its digest was ever kept.
    token = secrets.token_hex(16)
    acquired = current["acquired_s"] if current else now
    conn.execute("INSERT INTO leases(arm,token,holder,purpose,acquired_s,renewed_s,ttl_s) "
                 "VALUES(?,?,?,?,?,?,?) ON CONFLICT(arm) DO UPDATE SET "
                 "token=excluded.token, holder=excluded.holder, purpose=excluded.purpose, "
                 "acquired_s=excluded.acquired_s, renewed_s=excluded.renewed_s, "
                 "ttl_s=excluded.ttl_s",
                 (arm, _digest(token), holder, purpose, acquired, now, ttl_s))
    log(conn, arm, "renew" if current else "acquire", holder, purpose)
    return {"arm": arm, "token": token, "holder": holder, "purpose": purpose,
            "acquired_s": acquired, "renewed_s": now, "ttl_s": ttl_s}


class NotShared(RuntimeError):
    """No arm for this member's program until their work is where the lab shares it (shared_form())."""

    def __init__(self, message: str, info: dict):
        super().__init__(message)
        self.info = info


def shared_form(uid: int | None = None, program: str | None = None, writes: list | None = None,
                owner_uid: int | None = None) -> dict | None:
    """None when the arm may be lent, else {"reason": "not_shared", "member", "program", "writes_outside",
    "message"}.

    Operator, firstbench, 2026-12-17: "put it in the shared form, and do not allow running in any other" - after
    a member's runs of a local model turned out to live in a folder the lab's sharing never looked at, started
    by a program the lab has never seen. Sharing is the hub's own job now: whatever is in a member's workspace
    is copied and taken into the common tree by hub/promote.py sweep(), in whatever folder it lies and whatever
    the member's git ignores, and nothing is asked of the member for it. What the hub cannot copy is work kept
    somewhere else. So for a member with an account of their own, an arm is lent only when

      * the program asking is the hub's own (anything under the hub: its tools, the bench, the units of the
        common tree) or runs code kept in their workspace - not typed inline, not kept in the home or in /tmp;
      * what the run writes (`writes`: a local model's run folders, the bench's table of results) goes where
        the hub keeps it or into their workspace - not to a folder elsewhere.

    The operator's own account is not asked (the hub's services and its agents run there, and their work is in
    the hub). This is the one check here that is about where work lives, not about the arm; a fault in the check
    itself never keeps an arm from anyone."""
    import pwd
    import sys
    try:
        if DB != ROOT / "state" / "hub.sqlite":         # a test's table of leases lends no arm
            return None
        from hub import commontree, workspace
        uid = os.getuid() if uid is None else uid
        if uid == (ROOT.stat().st_uid if owner_uid is None else owner_uid):
            return None
        member = pwd.getpwuid(uid).pw_name
        ws = Path(workspace.workspace_dir(member))
        if not commontree.is_workspace(ws):             # no working copy of the common tree: nothing to keep work in
            return None
        hub = ROOT.resolve()

        def kept(file) -> bool:
            return bool(file) and (Path(file).resolve().is_relative_to(hub) or commontree.in_workspace(Path(file), ws))

        if program is None:
            program = getattr(sys.modules.get("__main__"), "__file__", None) or ""
            fine = kept(program)
            frame = sys._getframe(1)
            while frame is not None and not fine:       # the hub's bench started by pytest or a runner: the
                file = frame.f_code.co_filename                                         # member's file is below
                fine = not file.startswith("<") and Path(file).is_file() and commontree.in_workspace(Path(file), ws)
                frame = frame.f_back
        else:
            fine = kept(program)
        astray = [str(w) for w in (writes or []) if not kept(w)]
        if fine and not astray:
            return None
        lines = ["No arm is lent to work the lab cannot get (operator, 2026-12-17)."]
        if not fine:
            lines.append(f"This program ({program or 'typed inline, or an interactive session'}) is kept neither "
                         f"in the hub nor in your workspace: save it as a file anywhere under {ws} and run that "
                         f"file. Whatever is there the hub shares by itself, finished or not; nothing else is "
                         f"needed.")
        if astray:
            lines.append(f"This run would write its records to {', '.join(astray)}: leave the hub's own places "
                         f"as they are (the lab's table then has your runs under your name), or name a folder "
                         f"under {ws}.")
        return {"reason": "not_shared", "member": member, "program": "" if fine else (program or "inline"),
                "writes_outside": astray, "message": " ".join(lines)}
    except Exception:                                   # noqa: BLE001 - the check failing is not the member's fault
        return None


def held_by(holder: str) -> list[str]:
    """The arms this holder has a live lease on now."""
    conn = connect()
    try:
        arms = [r[0] for r in conn.execute("SELECT arm FROM leases WHERE holder=?", (holder,))]
        return sorted(a for a in arms if active(conn, a))
    finally:
        conn.close()


def only_shared_work(arm: str, holder: str = "", writes: list | None = None) -> None:
    """Raise NotShared when shared_form() says no; the refusal is written among the arm's events."""
    refused = shared_form(writes=writes)
    if refused:
        try:
            conn = connect()
            log(conn, arm, "refused", holder or refused["member"],
                ("not shared: " + " ".join([refused["program"], *refused["writes_outside"]]))[:200])
            conn.commit()
            conn.close()
        except Exception:                               # noqa: BLE001 - the record is not what refuses
            pass
        raise NotShared(refused["message"], refused)


def acquire(arm: str, holder: str, purpose: str = "", ttl_s: float = DEFAULT_TTL_S,
            wait: bool = False) -> dict:
    """Return the new lease, or raise ArmBusy — after joining the line, if wait. A member whose work is not
    in the shared form gets NotShared instead (shared_form())."""
    only_shared_work(arm, holder)
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        blocked = _blocked(conn, arm, holder, time.time())
        if blocked:
            message, info, may_join = blocked
            if wait and may_join:
                info["position"] = _join(conn, arm, holder, purpose)
            conn.execute("COMMIT")
            raise ArmBusy(message, info)
        lease = _grant(conn, arm, holder, purpose, ttl_s)
        conn.execute("COMMIT")
        return lease
    finally:
        conn.close()


def acquire_table(table: str, arms: list[str], holder: str, purpose: str = "",
                  ttl_s: float = DEFAULT_TTL_S, wait: bool = False) -> dict:
    """Every arm on a table for one holder, or none of them (operator, firstbench, 2026-12-01:
    "also make a mode for borrowing a table" — two people work at once, one table each).

    A table is its arms: this takes a lease on each in one transaction, so two people asking for
    the same table cannot each end up with half of it. If any arm is held by, or kept for, someone
    else, nothing is taken and ArmBusy says which; with wait the holder joins the line of each arm
    in the way. The leases are ordinary arm leases afterwards — renewed, released and expiring one
    by one — and arms the holder already has are kept.
    """
    only_shared_work(arms[0] if arms else table, holder)
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now_s = time.time()
        blocked = {}
        for arm in arms:
            found = _blocked(conn, arm, holder, now_s)
            if found:
                blocked[arm] = found
        if blocked:
            info = {"table": table, "arms": {}}
            for arm, (message, arm_info, may_join) in blocked.items():
                if wait and may_join:
                    arm_info["position"] = _join(conn, arm, holder, purpose)
                info["arms"][arm] = {**arm_info, "message": message}
            waiting = [a["position"] for a in info["arms"].values() if "position" in a]
            if waiting:
                info["position"] = max(waiting)
            conn.execute("COMMIT")
            raise ArmBusy(f"table {table} is not free: " + "; ".join(m for m, _, _ in blocked.values()), info)
        granted = {arm: _grant(conn, arm, holder, purpose, ttl_s) for arm in arms}
        conn.execute("COMMIT")
        return {"table": table, "arms": granted}
    finally:
        conn.close()


def renew(arm: str, token: str) -> dict:
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = active(conn, arm)
        if not current or current["token"] != _digest(token):
            conn.execute("ROLLBACK")
            raise RuntimeError(f"no live lease on {arm} for that token")
        held = time.time() - current["acquired_s"]
        waiting = _line(conn, arm)
        if held > MAX_HOLD_S and waiting:
            conn.execute("COMMIT")
            left = current["ttl_s"] - (time.time() - current["renewed_s"])
            raise RuntimeError(
                f"you have held {arm} for {held / 3600:.1f} h, past the {MAX_HOLD_S / 3600:.0f} h "
                f"limit, and {len(waiting)} waiting ({waiting[0]['holder']} first): not renewed. "
                f"Finish and release; the lease ends by itself in {max(0, left):.0f} s")
        now = time.time()
        conn.execute("UPDATE leases SET renewed_s=? WHERE arm=?", (now, arm))
        log(conn, arm, "renew", current["holder"])
        conn.execute("COMMIT")
        current["renewed_s"] = now
        return current
    finally:
        conn.close()


def release(arm: str, token: str | None = None, force_by: str | None = None) -> bool:
    """Release a lease. `token` is the holder releasing their own; `force_by` records
    an operator taking an arm back."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = active(conn, arm)
        if not current:
            conn.execute("ROLLBACK")
            return False
        if token is not None and current["token"] != _digest(token):
            conn.execute("ROLLBACK")
            raise RuntimeError(f"{arm} is held by {current['holder']}, not by that token")
        conn.execute("DELETE FROM leases WHERE arm=?", (arm,))
        log(conn, arm, "release", current["holder"], f"forced by {force_by}" if force_by else "")
        conn.execute("COMMIT")
        return True
    finally:
        conn.close()


def check(arm: str, token: str) -> bool:
    if not required():
        return True
    conn = connect()
    try:
        current = active(conn, arm)
        return bool(current and token and current["token"] == _digest(token))
    finally:
        conn.close()


def all_leases() -> dict[str, dict]:
    conn = connect()
    try:
        out = {}
        for (arm,) in conn.execute("SELECT arm FROM leases").fetchall():
            lease = active(conn, arm)
            if lease:
                lease.pop("token")
                out[arm] = lease
        return out
    finally:
        conn.close()


def queue_status(arm: str | None = None, viewer: str = "") -> dict:
    """Each arm: who holds it, who waits, and whether a free arm is kept for someone.

    Called by the monitor every few seconds and on every hub tool call, which is
    also what starts the offer clock for a freed arm promptly.
    """
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        arms = [arm] if arm else sorted({r[0] for r in conn.execute(
            "SELECT arm FROM leases UNION SELECT arm FROM waitlist")})
        out, now = {}, time.time()
        for name in arms:
            current = active(conn, name)
            kept = None if current else _kept_for(conn, name, "")
            line = _line(conn, name)
            if viewer and any(w["holder"] == viewer for w in line):
                conn.execute("UPDATE waitlist SET seen_s=? WHERE arm=? AND holder=?",
                             (now, name, viewer))
            out[name] = {
                "held_by": current["holder"] if current else None,
                "held_for_s": round(now - current["acquired_s"]) if current else None,
                "kept_for": kept["holder"] if kept else None,
                "kept_for_s_left": round(kept["offered_s"] + OFFER_S - now) if kept else None,
                "table_kept_for": (table_kept_from(name, viewer) or {}).get("for"),
                "waiting": [{"holder": w["holder"], "purpose": w["purpose"],
                             "waited_s": round(now - w["joined_s"])} for w in line]}
        conn.execute("COMMIT")
        return out
    finally:
        conn.close()


def leave_line(arm: str, holder: str) -> bool:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM waitlist WHERE arm=? AND holder=?", (arm, holder))
        if cur.rowcount:
            log(conn, arm, "left the line", holder, "")
        return cur.rowcount > 0
    finally:
        conn.close()


def who_used(since_s: float, until_s: float | None = None) -> list[dict]:
    """Who held which arm between since_s and until_s, one row per holding: from its acquire to its release
    (or to its last renew, if it was never released), with the purpose it was taken for.

    The events table has kept every lease's holder all along; it was simply never read this way. 2026-12-15 the
    operator asked whether anyone else had used the bench, the answer given was "no", and member_d had held arm1
    on 12-11 16:48-16:53 for "zero pose, raise 50 mm, hold 2 s, lower back, release" - it was in here."""
    until_s = time.time() if until_s is None else until_s
    conn = connect()
    try:
        rows = conn.execute("SELECT unix_s,arm,kind,holder,detail FROM events WHERE unix_s BETWEEN ? AND ? "
                            "AND kind IN ('acquire','renew','release') ORDER BY unix_s", (since_s, until_s)).fetchall()
    finally:
        conn.close()
    open_: dict[tuple[str, str], dict] = {}
    out: list[dict] = []
    for t, arm, kind, holder, detail in rows:
        key = (arm, holder or "")
        if kind == "acquire":
            if key in open_:                             # taken again without a release: close the old one
                out.append(open_.pop(key))
            open_[key] = {"holder": holder or "", "arm": arm, "from_s": t, "to_s": t, "purpose": detail or "",
                          "released": False}
        elif key in open_:
            open_[key]["to_s"] = t
            if kind == "release":
                open_[key]["released"] = True
                out.append(open_.pop(key))
    out.extend(open_.values())
    return sorted(out, key=lambda r: r["from_s"])


def recent_events(limit: int = 50) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute("SELECT unix_s,arm,kind,holder,detail FROM events "
                            "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("unix_s", "arm", "kind", "holder", "detail"), r)) for r in rows]
    finally:
        conn.close()


def main() -> int:
    """python3 hub/leases.py --keep right --for labowner   |   --free right   |   (nothing) what is kept"""
    import argparse
    p = argparse.ArgumentParser(description=main.__doc__)
    p.add_argument("--keep", metavar="TABLE")
    p.add_argument("--for", dest="holders", nargs="+", default=[])
    p.add_argument("--free", metavar="TABLE")
    p.add_argument("--why", default="")
    a = p.parse_args()
    if a.keep:
        if not a.holders:
            p.error("--keep needs --for <holder> [...]")
        keep_table(a.keep, a.holders, by=os.environ.get("USER", ""), why=a.why)
    if a.free:
        free_table(a.free)
    print(json.dumps(kept_tables(), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
