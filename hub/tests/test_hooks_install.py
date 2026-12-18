"""Anyone with a copy of the repository installs the hooks with one command (operator, 2026-12-02)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import dup_hook, hooks


def test_install_writes_both_agents_settings_and_keeps_what_was_there(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps(
        {"model": "x", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]}}))
    out = hooks.install(tmp_path, "ada")
    codex = json.loads((tmp_path / ".codex" / "hooks.json").read_text())
    commands = [h["command"] for h in codex["hooks"]["PreToolUse"][0]["hooks"]]
    assert commands[0].endswith("hub/dup_hook.py ada") and commands[1].endswith("hub/chain_hook.py ada")
    claude = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    assert claude["model"] == "x" and [h["hooks"][0]["command"] for h in claude["hooks"]["PreToolUse"]][0] == "mine"
    assert claude["hooks"]["PreToolUse"][1]["matcher"] == "Write|Bash" and out["as"] == "ada"
    hooks.install(tmp_path, "ada")                                       # twice: not doubled
    assert len(json.loads((tmp_path / ".claude" / "settings.json").read_text())["hooks"]["PreToolUse"]) == 2
    assert hooks.remove(tmp_path) == {"codex": "removed", "claude_code": "removed"}
    assert json.loads((tmp_path / ".claude" / "settings.json").read_text())["hooks"]["PreToolUse"] == [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]


def test_a_new_file_from_either_agent_is_seen(tmp_path):
    patch = "*** Begin Patch\n*** Add File: grasp/new/x.py\n+print(1)\n+print(2)\n*** End Patch\n"
    assert dup_hook.new_code("apply_patch", {"command": patch}) == [("grasp/new/x.py", "print(1)\nprint(2)")]
    target = tmp_path / "y.py"
    assert dup_hook.new_code("Write", {"file_path": str(target), "content": "print(3)\n"}) == [(str(target), "print(3)\n")]
    target.write_text("old")                                             # overwriting an existing file is an edit
    assert dup_hook.new_code("Write", {"file_path": str(target), "content": "print(3)\n"}) == []
    assert dup_hook.new_code("Write", {"file_path": str(tmp_path / "notes.md"), "content": "x"}) == []
