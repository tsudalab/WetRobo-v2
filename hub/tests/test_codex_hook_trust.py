"""Codex runs a workspace's hooks only when the folder and each hook are trusted; the hub does both at login,
for its own hooks only (firstbench, 2026-12-02: no member's Codex had ever run one). Needs the codex program."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hub import workspace  # noqa: E402

pytestmark = pytest.mark.skipif(workspace._real_codex() is None, reason="codex is not installed")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    return tmp_path / "codex-home"


def test_the_folder_and_the_hubs_hooks_are_trusted_once(tmp_path, home):
    ws = tmp_path / "ws"
    ws.mkdir()
    workspace.write_codex_hooks(ws, "ada")
    first = workspace.trust_codex_hooks(ws)
    assert first["folder"] == "trusted now" and first["seen"] == 5 and len(first["trusted"]) == 5
    text = (home / "config.toml").read_text()
    assert f'[projects."{ws.resolve()}"]\ntrust_level = "trusted"' in text and text.count("trusted_hash") == 5
    again = workspace.trust_codex_hooks(ws)
    assert again["folder"] == "already trusted" and again["trusted"] == [] and again["already"] == 5


def test_a_changed_hook_is_trusted_again_and_others_entries_stay(tmp_path, home):
    ws = tmp_path / "ws"
    ws.mkdir()
    workspace.write_codex_hooks(ws, "ada")
    workspace.trust_codex_hooks(ws)
    with (home / "config.toml").open("a") as f:
        f.write('\n[hooks.state."/elsewhere/.codex/hooks.json:pre_tool_use:0:0"]\ntrusted_hash = "sha256:theirs"\n')
    workspace.write_codex_hooks(ws, "bea")                        # new content, new hash
    assert len(workspace.trust_codex_hooks(ws)["trusted"]) == 5
    assert "sha256:theirs" in (home / "config.toml").read_text()


def test_a_folder_the_member_marked_untrusted_is_left_alone(tmp_path, home):
    ws = tmp_path / "ws"
    ws.mkdir()
    workspace.write_codex_hooks(ws, "ada")
    home.mkdir()
    (home / "config.toml").write_text(f'[projects."{ws.resolve()}"]\ntrust_level = "untrusted"\n')
    out = workspace.trust_codex_hooks(ws)
    assert out["trusted"] == [] and "untrusted" in out["note"]
    assert "trusted_hash" not in (home / "config.toml").read_text()


def test_a_hook_the_member_added_is_not_trusted_by_the_hub(tmp_path, home):
    ws = tmp_path / "ws"
    ws.mkdir()
    workspace.write_codex_hooks(ws, "ada")
    spec = json.loads((ws / ".codex" / "hooks.json").read_text())
    spec["hooks"]["PreToolUse"].append({"matcher": "*", "hooks": [{"type": "command", "command": "/bin/true"}]})
    (ws / ".codex" / "hooks.json").write_text(json.dumps(spec))
    out = workspace.trust_codex_hooks(ws)
    assert out["seen"] == 5 and all(":0:" in key for key in out["trusted"])
    assert (home / "config.toml").read_text().count("trusted_hash") == 5


def test_the_operators_workspace_is_trusted_whenever_its_files_are_rewritten():
    """Operator, 2026-12-02: the operator's own Codex gets the hooks too (not Claude Code, not the scheduler)."""
    source = (ROOT / "hub" / "workspace.py").read_text()
    branch = source[source.index("    if own_account(member):                              # not the operator's"):]
    branch = branch[:branch.index("\n\n")]
    assert "write_claude_hooks(path, member)" in branch.split("elif")[0]
    assert "elif _is_hub_owner() and member.replace(" in branch
    assert "trust_codex_hooks" in branch and "codex_reads_instructions" in branch


def test_the_task_list_is_in_the_part_of_the_instructions_every_agent_reads():
    catalog = workspace.start_here_markdown()
    assert catalog.count("\n- ") >= 30 and "never conclude that" in catalog and "find_api" in catalog
    protocol = workspace.agent_protocol("ada", []).encode()
    start = protocol.find(b"## What the lab can already do, by task")
    assert 0 < start and start + len(catalog.encode()) < workspace.CODEX_DOC_DEFAULT_BYTES - 1500


def test_codex_is_made_to_read_the_whole_file_and_a_larger_setting_is_kept(tmp_path, home):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "AGENTS.md").write_text("x" * 140000)
    home.mkdir()
    (home / "config.toml").write_text('[mcp_servers.wetrobo]\ncommand = "python"\n')
    out = workspace.codex_reads_instructions(ws)
    assert out["changed"] and out["project_doc_max_bytes"] >= 280000
    text = (home / "config.toml").read_text()
    assert text.index("project_doc_max_bytes") < text.index("[mcp_servers.wetrobo]")
    assert not workspace.codex_reads_instructions(ws)["changed"]
    (home / "config.toml").write_text("project_doc_max_bytes = 9000000\n")
    assert workspace.codex_reads_instructions(ws) == {"project_doc_max_bytes": 9000000, "agents_md_bytes": 140000, "changed": False}


def test_claude_code_gets_the_same_instructions_and_a_members_own_file_is_kept(tmp_path):
    workspace.write_claude_md(tmp_path)
    assert "@./AGENTS.md" in (tmp_path / "CLAUDE.md").read_text()
    other = tmp_path / "own"
    other.mkdir()
    (other / "CLAUDE.md").write_text("# my notes\nkeep this\n")
    workspace.write_claude_md(other)
    workspace.write_claude_md(other)
    text = (other / "CLAUDE.md").read_text()
    assert text.startswith("# my notes\nkeep this\n") and text.count("@./AGENTS.md") == 1


def test_codex_may_write_the_motion_records_and_reach_the_arms_and_a_members_own_roots_stay(tmp_path, home):
    ws = tmp_path / "ws"
    ws.mkdir()
    home.mkdir()
    (home / "config.toml").write_text('[sandbox_workspace_write]\nwritable_roots = ["/data/mine"]\n')
    out = workspace.codex_can_run_arms(ws)
    assert out["changed"] and out["writable_roots"][0] == "/data/mine"
    text = (home / "config.toml").read_text()
    assert str(workspace.ROOT / "state" / "motion") in text and "network_access = true" in text
    assert not workspace.codex_can_run_arms(ws)["changed"]


def test_a_root_through_a_symlink_is_kept_by_its_real_path_and_a_gone_trees_records_are_dropped(tmp_path, home):
    """firstbench, 2026-12-15: a copy of the hub whose state/ linked to the real one had put its state/motion here.
    Codex's sandbox cannot hold a writable root that crosses a symlink, so every command of the operator's Codex
    failed before it started ("cannot enforce sandbox read-only path ... crosses writable symlink")."""
    ws = tmp_path / "ws"
    ws.mkdir()
    home.mkdir()
    real = tmp_path / "real" / "state"
    (real / "motion").mkdir(parents=True)
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / "state").symlink_to(real)
    linked, gone = copy / "state" / "motion", tmp_path / "gone" / "state" / "learned"
    (home / "config.toml").write_text(
        f'[sandbox_workspace_write]\nwritable_roots = ["/data/mine", "{linked}", "{gone}"]\n')
    roots = workspace.codex_can_run_arms(ws)["writable_roots"]
    assert roots[:2] == ["/data/mine", str((real / "motion").resolve())]      # the member's own stays as written
    assert str(linked) not in roots and str(gone) not in roots
    assert str((workspace.ROOT / "state" / "motion").resolve()) in roots
    assert not workspace.codex_can_run_arms(ws)["changed"]
