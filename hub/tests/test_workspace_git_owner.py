"""The hub's git must work in a repository another account owns.

release_arm saves a member's uncommitted work before sharing it. workspace.git ran plain `git`, which refuses a
repository it does not own ("detected dubious ownership"); called with check=False, `git status` came back empty
and the save silently never happened for members with an account of their own (found 2026-12-15).
"""
import inspect
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import workspace  # noqa: E402


def test_git_works_in_a_repository_another_account_owns(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    assert "safe.directory" in inspect.getsource(workspace.git)
    assert workspace.git(["status", "--porcelain"], ws, check=False).returncode == 0
