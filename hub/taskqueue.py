"""Tasks waiting to be proven, and every trial that was ever run against one.

A task enters as a *candidate* the moment a session claims it worked — because the
person said so, or because the half-daily review nominated it from the records. A
claim is not evidence. It becomes *certified* only after the scheduler has replayed
it from the zero pose, with no human in the loop, and counted the successes itself.

Trials are recorded in three modes. A `clean` trial ran from the task prompt alone;
an `assisted` trial had a person in it. Only clean trials count toward certification,
which is the whole point of keeping them apart. An `infrastructure` trial is one
the agent never got to attempt — its sandbox would not start, its account was out
of credit — and it counts toward nothing at all.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from hub.leases import connect

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "api" / "tasks"

STATUSES = ("candidate", "running", "certified", "rejected", "paused")


def _ensure(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS tasks(
        name TEXT PRIMARY KEY, status TEXT, source_session TEXT, claimed_by TEXT,
        claim TEXT, created_s REAL, updated_s REAL, required_clean INTEGER,
        max_trials INTEGER, verdict TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS trials(
        id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT, arm TEXT, mode TEXT,
        started_s REAL, ended_s REAL, success INTEGER, zeroed INTEGER,
        failure_phase TEXT, evidence TEXT, notes TEXT)""")


def definition(name: str) -> dict:
    """The task's verbatim prompt and the end state the hub checks for itself."""
    path = TASKS / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"no definition for task {name}; write {path} with a 'prompt' the agent "
            f"receives verbatim and a 'success' block the hub can verify without asking")
    return json.loads(path.read_text())


def add_candidate(name: str, claimed_by: str, claim: str = "", source_session: str = "",
                  required_clean: int = 3, max_trials: int = 5) -> dict:
    definition(name)                       # refuse a claim with nothing to replay
    conn = connect()
    try:
        _ensure(conn)
        now = time.time()
        conn.execute("""INSERT INTO tasks(name,status,source_session,claimed_by,claim,
                        created_s,updated_s,required_clean,max_trials,verdict)
                        VALUES(?,'candidate',?,?,?,?,?,?,?,NULL)
                        ON CONFLICT(name) DO UPDATE SET
                          status='candidate',
                          source_session=excluded.source_session,
                          claimed_by=excluded.claimed_by, claim=excluded.claim,
                          updated_s=excluded.updated_s,
                          required_clean=excluded.required_clean,
                          max_trials=excluded.max_trials, verdict=NULL""",
                     (name, source_session, claimed_by, claim, now, now,
                      required_clean, max_trials))
        return {"task": name, "status": "candidate", "required_clean": required_clean,
                "max_trials": max_trials}
    finally:
        conn.close()


def record_trial(task: str, arm: str, mode: str, started_s: float, success: bool,
                 zeroed: bool, failure_phase: str = "", evidence: str = "",
                 notes: str = "") -> int:
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute("""INSERT INTO trials(task,arm,mode,started_s,ended_s,success,
                              zeroed,failure_phase,evidence,notes)
                              VALUES(?,?,?,?,?,?,?,?,?,?)""",
                           (task, arm, mode, started_s, time.time(), int(success),
                            int(zeroed), failure_phase, evidence, notes))
        conn.execute("UPDATE tasks SET updated_s=? WHERE name=?", (time.time(), task))
        return int(cur.lastrowid)
    finally:
        conn.close()


def trials(task: str, mode: str | None = None) -> list[dict]:
    conn = connect()
    try:
        _ensure(conn)
        sql = ("SELECT id,task,arm,mode,started_s,ended_s,success,zeroed,failure_phase,"
               "evidence,notes FROM trials WHERE task=?")
        params: list = [task]
        if mode:
            sql += " AND mode=?"
            params.append(mode)
        rows = conn.execute(sql + " ORDER BY id", params).fetchall()
        keys = ("id", "task", "arm", "mode", "started_s", "ended_s", "success", "zeroed",
                "failure_phase", "evidence", "notes")
        return [dict(zip(keys, row)) for row in rows]
    finally:
        conn.close()


def set_status(task: str, status: str, verdict: str = "") -> None:
    if status not in STATUSES:
        raise ValueError(f"unknown status {status}; have {STATUSES}")
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("UPDATE tasks SET status=?, verdict=?, updated_s=? WHERE name=?",
                     (status, verdict, time.time(), task))
    finally:
        conn.close()


def board() -> list[dict]:
    """Every task with its clean-run tally — what the monitor and the agents read."""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("""SELECT name,status,claimed_by,claim,source_session,
                               created_s,updated_s,required_clean,max_trials,verdict
                               FROM tasks ORDER BY updated_s DESC""").fetchall()
        keys = ("name", "status", "claimed_by", "claim", "source_session", "created_s",
                "updated_s", "required_clean", "max_trials", "verdict")
    finally:
        conn.close()

    out = []
    for row in rows:
        task = dict(zip(keys, row))
        clean = trials(task["name"], "clean")
        task["clean_runs"] = len(clean)
        task["clean_successes"] = sum(t["success"] for t in clean)
        # Time from a fresh start to the task done, for each clean success. Once a
        # task works, this is what the lab optimises: how fast it can be reproduced,
        # ideally somewhere new.
        durations = sorted(round(t["ended_s"] - t["started_s"], 1) for t in clean
                           if t["success"] and t["ended_s"] and t["started_s"])
        task["reproduce_s_best"] = durations[0] if durations else None
        task["reproduce_s_median"] = durations[len(durations) // 2] if durations else None
        task["assisted_runs"] = len(trials(task["name"], "assisted"))
        task["last_failure_phase"] = next(
            (t["failure_phase"] for t in reversed(clean) if not t["success"]), "")
        out.append(task)
    return out


def hub_changed_s() -> float:
    """When the hub's code last changed (its HEAD commit): a hub fix counts as a reason to try again."""
    import subprocess
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%ct"], capture_output=True, text=True, timeout=5)
        return float(out.stdout.strip() or 0)
    except Exception:                                   # noqa: BLE001
        return 0.0


def held_reason(task: dict) -> str:
    """Why a candidate is not replayed now: its last clean trial failed and nothing has
    changed since — not its definition, not the hub. Replaying the same thing again
    would measure the same thing again (three timeouts of deterministic_flask_transfer,
    2026-10-15/16). Edit api/tasks/<name>.json (or fix the hub) and it runs."""
    clean = trials(task["name"], "clean")
    if not clean or clean[-1]["success"]:
        return ""
    failed_at = float(clean[-1]["ended_s"] or clean[-1]["started_s"] or 0)
    spec = TASKS / f"{task['name']}.json"
    def_changed = spec.is_file() and spec.stat().st_mtime > failed_at
    if def_changed or hub_changed_s() > failed_at:
        return ""
    when = time.strftime("%m-%d %H:%M", time.localtime(failed_at))
    return (f"last clean trial failed at {when} ({clean[-1].get('failure_phase') or 'end state'}) and neither "
            f"api/tasks/{task['name']}.json nor the hub has changed since; edit the task or fix what the notes name")


def next_candidate() -> dict | None:
    """The task the scheduler should replay next, or None if nothing is waiting."""
    for task in board():
        if task["status"] == "candidate" and task["clean_runs"] < task["max_trials"] and not held_reason(task):
            return task
    return None


def held() -> list[dict]:
    return [{"task": t["name"], "held": held_reason(t)} for t in board()
            if t["status"] == "candidate" and t["clean_runs"] < t["max_trials"] and held_reason(t)]
