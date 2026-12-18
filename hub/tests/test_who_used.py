"""Who used the arms, read off the lease events the hub has always kept.

2026-12-15: the operator asked whether anyone else had used the bench, the answer given was "no", and member_d
had held arm1 on 12-11 16:48-16:53 - it was in the events table all along, which nothing read this way.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import leases  # noqa: E402


def _event(conn, t, arm, kind, holder, detail=""):
    conn.execute("INSERT INTO events(unix_s,arm,kind,holder,detail) VALUES(?,?,?,?,?)", (t, arm, kind, holder, detail))


def test_each_holding_runs_from_its_acquire_to_its_release(tmp_path, monkeypatch):
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    conn = leases.connect()
    _event(conn, 1000.0, "arm1", "acquire", "member_d", "zero pose, raise 50 mm, hold 2 s")
    _event(conn, 1030.0, "arm1", "renew", "member_d")
    _event(conn, 1200.0, "arm1", "release", "member_d")
    _event(conn, 1300.0, "arm3", "acquire", "labowner", "carry the tube")
    _event(conn, 1400.0, "arm3", "renew", "labowner")                    # never released: ends at its last renew
    conn.close()
    rows = leases.who_used(0.0, 2000.0)
    assert [(r["holder"], r["arm"], r["from_s"], r["to_s"], r["released"]) for r in rows] == [
        ("member_d", "arm1", 1000.0, 1200.0, True),
        ("labowner", "arm3", 1300.0, 1400.0, False)]
    assert rows[0]["purpose"] == "zero pose, raise 50 mm, hold 2 s"


def test_taken_again_without_a_release_closes_the_first_holding(tmp_path, monkeypatch):
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    conn = leases.connect()
    _event(conn, 1000.0, "arm1", "acquire", "member_d", "first try")
    _event(conn, 1100.0, "arm1", "acquire", "member_d", "second try")    # the 12-11 pattern
    _event(conn, 1250.0, "arm1", "release", "member_d")
    conn.close()
    rows = leases.who_used(0.0, 2000.0)
    assert [(r["purpose"], r["released"]) for r in rows] == [("first try", False), ("second try", True)]
