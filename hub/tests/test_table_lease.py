"""Borrowing a table: every arm on it for one holder, or none (operator, firstbench, 2026-12-01)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import leases

RIGHT, LEFT = ["arm1", "arm2"], ["arm3", "arm4"]


@pytest.fixture(autouse=True)
def own_database(tmp_path, monkeypatch):
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    monkeypatch.setattr(leases, "required", lambda: True)


def holders():
    return {arm: lease["holder"] for arm, lease in leases.all_leases().items()}


def test_a_table_is_all_of_its_arms():
    got = leases.acquire_table("right", RIGHT, "hu", "microscope")
    assert set(got["arms"]) == set(RIGHT) and holders() == {"arm1": "hu", "arm2": "hu"}
    for arm in RIGHT:
        assert leases.check(arm, got["arms"][arm]["token"])


def test_two_people_work_at_once_one_table_each():
    leases.acquire_table("right", RIGHT, "hu")
    leases.acquire_table("left", LEFT, "member_x")
    assert holders() == {"arm1": "hu", "arm2": "hu", "arm3": "member_x", "arm4": "member_x"}


def test_a_table_with_one_arm_taken_gives_nothing():
    leases.acquire("arm2", "member_x", "pipette")
    with pytest.raises(leases.ArmBusy) as busy:
        leases.acquire_table("right", RIGHT, "hu")
    assert holders() == {"arm2": "member_x"}                         # arm1 was free and stays free
    assert set(busy.value.info["arms"]) == {"arm2"} and busy.value.info["arms"]["arm2"]["held_by"] == "member_x"
    assert "position" not in busy.value.info                   # wait was not asked for


def test_waiting_for_a_table_joins_the_line_of_the_arms_in_the_way():
    theirs = leases.acquire("arm2", "member_x")
    with pytest.raises(leases.ArmBusy) as busy:
        leases.acquire_table("right", RIGHT, "hu", wait=True)
    assert busy.value.info["position"] == 1 and busy.value.info["arms"]["arm2"]["position"] == 1
    assert leases.queue_status("arm1").get("arm1", {}).get("waiting", []) == []     # only the busy arm's line
    leases.release("arm2", theirs["token"])
    got = leases.acquire_table("right", RIGHT, "hu", wait=True)                    # first in line: it is kept for hu
    assert set(got["arms"]) == set(RIGHT) and holders() == {"arm1": "hu", "arm2": "hu"}


def test_an_arm_on_a_borrowed_table_is_busy_for_everyone_else():
    leases.acquire_table("left", LEFT, "hu")
    with pytest.raises(leases.ArmBusy):
        leases.acquire("arm4", "member_x")


def test_the_holder_keeps_an_arm_they_already_had_and_can_ask_again():
    first = leases.acquire("arm1", "hu")
    got = leases.acquire_table("right", RIGHT, "hu")
    assert got["arms"]["arm1"]["acquired_s"] == first["acquired_s"]            # the same hold, a fresh token
    again = leases.acquire_table("right", RIGHT, "hu")
    assert holders() == {"arm1": "hu", "arm2": "hu"} and leases.check("arm2", again["arms"]["arm2"]["token"])


def test_table_arms_are_ordinary_leases_afterwards():
    got = leases.acquire_table("right", RIGHT, "hu")
    leases.renew("arm1", got["arms"]["arm1"]["token"])
    assert leases.release("arm2", got["arms"]["arm2"]["token"])
    assert holders() == {"arm1": "hu"}
    leases.acquire("arm2", "member_x")                                # the freed arm can go to someone else


def test_single_arm_acquire_is_unchanged():
    lease = leases.acquire("arm1", "hu", "one arm")
    with pytest.raises(leases.ArmBusy) as busy:
        leases.acquire("arm1", "member_x", wait=True)
    assert busy.value.info["held_by"] == "hu" and busy.value.info["position"] == 1
    assert leases.release("arm1", lease["token"])
    with pytest.raises(leases.ArmBusy) as kept:                  # kept for member_x, first in line
        leases.acquire("arm1", "member_d")
    assert kept.value.info["kept_for"] == "member_x"
    assert leases.acquire("arm1", "member_x")["holder"] == "member_x"


# The agent's tools (no arm moves here: the handover and the reset are stand-ins) ---------------------------------

@pytest.fixture
def two_tables(monkeypatch):
    from hub import registry
    monkeypatch.setattr(registry, "tables", lambda: {"right": RIGHT, "left": LEFT})


def test_a_kept_table_is_lent_only_to_the_one_it_is_kept_for(two_tables):
    """Operator, 2026-12-18: "for a while the right table is mine alone; the others use only the left table"."""
    leases.keep_table("right", ["labowner"], by="labowner")
    with pytest.raises(leases.ArmBusy) as busy:
        leases.acquire("arm1", "member_d", "bench", wait=True)
    assert "kept for labowner" in str(busy.value) and "the left table (arm3, arm4) is open" in str(busy.value)
    assert busy.value.info["open_tables"] == {"left": LEFT} and not leases.queue_status("arm1")["arm1"]["waiting"]
    with pytest.raises(leases.ArmBusy):
        leases.acquire_table("right", RIGHT, "hu")
    assert holders() == {}
    leases.acquire_table("right", RIGHT, "labowner")
    leases.acquire_table("left", LEFT, "member_d")
    assert holders() == {"arm1": "labowner", "arm2": "labowner", "arm3": "member_d", "arm4": "member_d"}
    assert leases.queue_status("arm1", viewer="hu")["arm1"]["table_kept_for"] == ["labowner"]
    assert leases.queue_status("arm3", viewer="hu")["arm3"]["table_kept_for"] is None


def test_a_lease_already_held_on_a_kept_table_runs_to_its_end_and_freeing_opens_it(two_tables):
    got = leases.acquire("arm2", "hu", "pipette")
    leases.keep_table("right", ["labowner"])
    assert leases.renew("arm2", got["token"]) and leases.check("arm2", got["token"])
    assert leases.release("arm2", got["token"])
    with pytest.raises(leases.ArmBusy):
        leases.acquire("arm2", "hu", "again")
    assert leases.free_table("right") and not leases.free_table("right") and leases.kept_tables() == {}
    assert leases.acquire("arm2", "hu", "again")["holder"] == "hu"


def test_only_a_table_of_this_bench_can_be_kept(two_tables):
    with pytest.raises(ValueError):
        leases.keep_table("middle", ["labowner"])


@pytest.fixture
def tools(tmp_path, monkeypatch):
    from hub import mcp_server, registry
    profiles = [{"name": a, "table": "right" if a in RIGHT else "left"} for a in RIGHT + LEFT]
    monkeypatch.setattr(registry, "arms", lambda: profiles)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)                     # tokens are saved under the home
    monkeypatch.setattr(mcp_server, "BOUND_MEMBER", "")
    monkeypatch.setattr(mcp_server, "_arm_handover", lambda arm, profile, me: {"reset_needed": True})
    resets = []
    monkeypatch.setattr(mcp_server, "_reset_arm", lambda arm, token: resets.append(arm) or {"done": True})
    monkeypatch.setattr(mcp_server, "_RESET_THIS_SESSION", set())
    monkeypatch.delenv("WETROBO_LEASE_TOKEN", raising=False)
    mcp_server.resets = resets
    return mcp_server


def test_the_tool_borrows_resets_renews_and_returns_a_table(tools):
    got = tools.tool_acquire_table({"table": "right", "agent": "hu", "purpose": "microscope"})
    assert got["leased"] and set(got["arms"]) == set(RIGHT) and tools.resets == RIGHT
    assert holders() == {"arm1": "hu", "arm2": "hu"}
    renewed = tools.tool_renew_table({"table": "right", "agent": "hu"})     # tokens saved by acquire_table
    assert renewed["renewed"] and all(a["renewed"] for a in renewed["arms"].values())
    back = tools.tool_release_table({"table": "right", "agent": "hu"})
    assert back["released"] and holders() == {}


def test_the_tool_takes_nothing_when_an_arm_is_in_the_way(tools):
    leases.acquire("arm3", "member_x")
    got = tools.tool_acquire_table({"table": "left", "agent": "hu"})
    assert got["leased"] is False and got["arms"]["arm3"]["held_by"] == "member_x" and got["position"] == 1
    assert holders() == {"arm3": "member_x"} and tools.resets == []


def test_the_tool_names_the_tables_it_knows(tools):
    with pytest.raises(KeyError, match="left"):
        tools.tool_acquire_table({"table": "middle", "agent": "hu"})
    assert tools.registry.tables() == {"right": RIGHT, "left": LEFT}


def test_a_borrowed_table_s_arms_are_the_session_s_so_its_outcome_names_them(monkeypatch):
    """2026-12-10: two Codex runs borrowed the right table with acquire_table and reported no arms. The video
    maker then took the left table's bench lease of the same minutes and drew the run from the wrong table."""
    from hub import identity, mcp_server, registry
    monkeypatch.setattr(mcp_server, "_ARMS_THIS_SESSION", set())
    monkeypatch.setattr(mcp_server, "_table_arms", lambda table: list(RIGHT))
    monkeypatch.setattr(registry, "arms", lambda: [{"name": a} for a in RIGHT + LEFT])
    monkeypatch.setattr(identity, "save_token", lambda *a, **k: None)
    monkeypatch.setattr(mcp_server, "_arm_handover", lambda arm, profile, me: {})
    monkeypatch.setattr(mcp_server, "_not_ready", lambda arm, holder: {})
    monkeypatch.setattr(mcp_server, "_fallen_on", lambda table: {})
    got = mcp_server.tool_acquire_table({"table": "right", "agent": "codex", "wait": False})
    assert got["leased"] and set(got["arms"]) == set(RIGHT)
    assert mcp_server._ARMS_THIS_SESSION == set(RIGHT)
