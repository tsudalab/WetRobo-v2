"""Members with accounts of their own share like everyone else (2026-11-07): their first
login sets up the folder add_member.sh made empty, their promotion requests are taken in by
the operator's hub, git reads their repositories, and their hooks read the operator's index."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hub import apis, promote, workspace  # noqa: E402


def _stub_workspace(monkeypatch, tmp_path, folder):
    shared = tmp_path / "shared" / "skills" / "grip"
    shared.mkdir(parents=True)
    (shared / "SKILL.md").write_text("# grip\n")
    monkeypatch.setattr(workspace, "SHARED", tmp_path / "shared")
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: folder)
    monkeypatch.setattr(workspace, "install_proven", lambda path: [])
    monkeypatch.setattr(workspace, "write_agent_files", lambda path, member, carried=None: path / "AGENTS.md")
    monkeypatch.setattr(workspace.notes, "post", lambda *a, **k: None)


def test_first_login_sets_up_the_empty_folder_add_member_made(monkeypatch, tmp_path):
    folder = tmp_path / "home" / "m" / "wetrobo"
    folder.mkdir(parents=True)                       # what add_member.sh leaves before the first login
    _stub_workspace(monkeypatch, tmp_path, folder)
    out = workspace.open_workspace("m")
    assert out["created"] is True
    assert (folder / ".git").exists()
    assert (folder / "skills" / "grip" / "SKILL.md").is_file()
    assert workspace.open_workspace("m")["created"] is False


def test_a_folder_with_files_but_no_repository_keeps_its_files(monkeypatch, tmp_path):
    folder = tmp_path / "home" / "m" / "wetrobo"
    (folder / "skills" / "grip").mkdir(parents=True)
    (folder / "skills" / "grip" / "SKILL.md").write_text("mine\n")
    _stub_workspace(monkeypatch, tmp_path, folder)
    assert workspace.open_workspace("m")["created"] is True
    assert (folder / ".git").exists()
    assert (folder / "skills" / "grip" / "SKILL.md").read_text() == "mine\n"


def test_pending_requests_are_retried_a_few_times_then_left(monkeypatch, tmp_path):
    monkeypatch.setattr(promote, "REQUESTS", tmp_path)
    (tmp_path / "r1.json").write_text(json.dumps({"id": "r1", "status": "pending", "requested_s": 1}))
    calls = []

    def fail(rid, by, note=""):
        calls.append(rid)
        raise PermissionError("shared/ is not writable")

    monkeypatch.setattr(promote, "approve", fail)
    for _ in range(promote.MAX_INTAKE_TRIES + 2):
        promote.approve_pending()
    rec = json.loads((tmp_path / "r1.json").read_text())
    assert len(calls) == promote.MAX_INTAKE_TRIES
    assert rec["intake_tries"] == promote.MAX_INTAKE_TRIES and "not writable" in rec["intake_error"]


def test_git_is_told_the_member_repository_is_meant(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    out = promote._git(["rev-parse", "--is-inside-work-tree"], tmp_path)
    assert out.stdout.strip() == "true"
    assert "safe.directory" in " ".join(out.args)


def test_a_member_reads_the_operator_index_without_rebuilding_it(monkeypatch, tmp_path):
    cache = tmp_path / "api_index.json"
    entries = [{"kind": "skill", "name": "grip", "path": "/nowhere/SKILL.md"}]
    cache.write_text(json.dumps({"built_s": 1, "entries": entries}))
    before = cache.read_text()
    monkeypatch.setattr(apis, "CACHE", cache)
    monkeypatch.setattr(apis, "_scope", lambda: None)
    monkeypatch.setattr(apis, "_is_operator_process", lambda: False)
    monkeypatch.setattr(apis, "_scripts", lambda: (_ for _ in ()).throw(AssertionError("rebuilt")))
    assert apis.build() == entries
    assert cache.read_text() == before


def test_a_member_is_not_pointed_at_a_file_they_cannot_read(monkeypatch, tmp_path):
    secret = tmp_path / "other" / "tool.py"
    secret.parent.mkdir()
    secret.write_text("x = 1\n")
    secret.chmod(0)
    monkeypatch.setattr(apis, "_is_operator_process", lambda: False)
    try:
        if os.getuid() != 0:
            assert apis._readable({"path": str(secret)}) is False
        assert apis._readable({"path": "MCP tool (hub)"}) is True
    finally:
        secret.chmod(0o644)
