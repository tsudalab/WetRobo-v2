"""No editor servers on the bench machine (operator, firstbench, 2026-12-01): VS Code's Remote-SSH and its
relatives are stopped, removed, and answered with the operator's message."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import join


@pytest.fixture(autouse=True)
def no_lab_notes(monkeypatch):
    posted = []
    monkeypatch.setattr(join.notes, "post", lambda *a, **k: posted.append(a))
    return posted


def test_the_message_is_the_operators_wording():
    assert join.NO_EDITOR_SERVER == ("Please login & use your coding agent directly from your terminal and not "
                                     "from vscode etc. The idea is to do everything through agents")
    assert join.NO_EDITOR_SERVER in join.first_run_guide("hu", Path("/x"))


def test_a_server_left_in_the_home_is_removed_and_the_member_is_told(tmp_path, no_lab_notes):
    (tmp_path / ".vscode-server" / "bin" / "abc").mkdir(parents=True)
    (tmp_path / ".vscode-server" / "bin" / "abc" / "node").write_bytes(b"x" * 1000)
    (tmp_path / ".cursor-server").mkdir()
    (tmp_path / "wetrobo").mkdir()
    said = []
    removed = join.refuse_editor_servers("hu", tmp_path, said.append)
    assert sorted(removed) == [".cursor-server", ".vscode-server"]
    assert not (tmp_path / ".vscode-server").exists() and (tmp_path / "wetrobo").is_dir()
    assert join.NO_EDITOR_SERVER in said[0] and ".vscode-server" in said[0]
    assert "hu" in no_lab_notes[0][1]


def test_a_home_without_one_is_left_alone_and_nothing_is_said(tmp_path, no_lab_notes):
    (tmp_path / ".codex").mkdir()
    said = []
    assert join.refuse_editor_servers("hu", tmp_path, said.append) == []
    assert said == [] and no_lab_notes == [] and (tmp_path / ".codex").is_dir()


def test_an_installer_sent_without_a_terminal_is_ended(tmp_path):
    child = subprocess.Popen(["sh", "-c", f"sleep 0.3; mkdir -p {tmp_path}/.vscode-server/bin; sleep 30"],
                             start_new_session=True)
    join.watch_editor_servers("hu", child, end_child=True, poll_s=0.05, home=tmp_path)
    started = time.monotonic()
    child.wait(timeout=10)
    assert time.monotonic() - started < 5 and getattr(child, "editor_server_refused", False)
    assert not (tmp_path / ".vscode-server").exists()


def test_a_persons_own_shell_is_not_ended(tmp_path):
    child = subprocess.Popen(["sleep", "1.0"])
    (tmp_path / ".vscode-server").mkdir()
    join.watch_editor_servers("hu", child, end_child=False, poll_s=0.05, home=tmp_path)
    assert child.wait(timeout=10) == 0                       # ran to its own end
    assert not (tmp_path / ".vscode-server").exists() and not getattr(child, "editor_server_refused", False)


# The forced command itself, with the workspace and the lab's bookkeeping stood in ---------------------------------

@pytest.fixture
def arrival(tmp_path, monkeypatch):
    from hub import agentenv, members, workspace
    home, work = tmp_path / "home", tmp_path / "home" / "wetrobo"
    work.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(workspace, "open_workspace", lambda member: {"workspace": str(work)})
    for name in ("write_agent_files", "ensure_codex_config", "ensure_global_instructions"):
        monkeypatch.setattr(workspace, name, lambda *a, **k: None)
    monkeypatch.setattr(members, "share_own", lambda member=None: {})
    from hub import commontree
    monkeypatch.setattr(commontree, "update", lambda path, *a, **k: {})       # the common tree is tested on its own
    monkeypatch.setattr(agentenv, "agent_env", lambda: {"PATH": "/usr/bin:/bin"})
    monkeypatch.setattr(join.sys.stdin, "isatty", lambda: False, raising=False)
    return home


def test_an_ordinary_command_over_ssh_runs_and_returns_its_code(arrival, capfd):
    assert join.enter("hu", "sh -c 'echo from-the-command; exit 7'") == 7
    out, err = capfd.readouterr()
    assert out == "from-the-command\n"                       # nothing of ours on a command's stdout
    assert join.NO_EDITOR_SERVER not in err


def test_an_editor_installing_itself_is_ended_and_told(arrival, capfd):
    started = time.monotonic()
    code = join.enter("hu", f"sh -c 'mkdir -p {arrival}/.vscode-server/bin; sleep 30'")
    assert code == 1 and time.monotonic() - started < 10
    assert not (arrival / ".vscode-server").exists()
    out, err = capfd.readouterr()
    assert out == "" and join.NO_EDITOR_SERVER in err


def test_a_server_from_an_earlier_connection_goes_on_arrival(arrival, capfd):
    (arrival / ".vscode-server" / "data").mkdir(parents=True)
    assert join.enter("hu", "true") == 0
    assert not (arrival / ".vscode-server").exists()
    assert join.NO_EDITOR_SERVER in capfd.readouterr().err


def test_an_agent_on_a_members_own_computer_is_turned_away(arrival, capfd):
    # operator 2026-12-04: no agent on a member's own computer connected to the hub
    code = join.enter("hu", "/home/user/miniforge3/envs/robot-test/bin/python3 /x/hub/mcp_server.py")
    assert code == 2
    out = capfd.readouterr()
    assert out.out == "" and "start `codex` in your workspace" in out.err


def test_the_invitation_has_no_setup_for_an_agent_on_their_own_computer():
    given = join.invite("member_k", "ssh-ed25519 AAAA member_k@laptop", host="firstbench")
    assert "member_mcp_config" not in given and "mcp_server" not in json.dumps(given)
    assert any("codex" in line for line in given["how_they_work"])


def test_an_antigravity_ide_server_is_refused_like_vs_codes(tmp_path, no_lab_notes):
    """Operator, 2026-12-12: 「やっぱりantigravityも禁止しよう。」 (after one night of leaving it): its server goes at
    login like VS Code's."""
    (tmp_path / ".antigravity-ide-server" / "bin").mkdir(parents=True)
    said = []
    assert join.refuse_editor_servers("hu", tmp_path, said.append) == [".antigravity-ide-server"]
    assert not (tmp_path / ".antigravity-ide-server").exists() and join.NO_EDITOR_SERVER in said[0]
