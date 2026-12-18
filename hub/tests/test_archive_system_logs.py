"""The system's logs go to the archive by the operator's hand (sudo): closed journal files and what logrotate set
aside, only to a folder only the operator can read, and deleted here only when the md5 matches (2026-12-06)."""
import importlib.util
import os
import stat
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "admin" / "archive_system_logs.py"
spec = importlib.util.spec_from_file_location("archive_system_logs", SCRIPT)
asl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(asl)

OLD = time.time() - 3 * 86400


def put(path: Path, data: bytes = b"log line\n" * 100, when: float = OLD) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (when, when))
    return path


@pytest.fixture
def remote(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "ssh").write_text('#!/bin/sh\nwhile [ "$1" = "-o" ]; do shift 2; done\nshift\nexec sh -c "$1"\n')
    (bin_dir / "ssh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setattr(asl, "MANIFEST", tmp_path / "manifest.jsonl")
    (tmp_path / "remote").mkdir()
    return tmp_path / "remote"


def test_closed_and_set_aside_logs_go_and_what_is_written_stays(tmp_path, remote):
    logs = tmp_path / "log"
    closed = put(logs / "journal" / "m1" / "system@abc-01-02.journal", b"LPKSHHRH\0" * 500)
    dirty = put(logs / "journal" / "m1" / "user-1001@x.journal~", b"LPKS\0" * 50)
    open_journal = put(logs / "journal" / "m1" / "system.journal", when=time.time())
    syslog1 = put(logs / "syslog.1")
    auth = put(logs / "auth.log.2.gz", b"\x1f\x8b gz")
    apt = put(logs / "apt" / "history.log.1.gz", b"\x1f\x8b apt")
    syslog = put(logs / "syslog", when=time.time())
    just_rotated = put(logs / "kern.log.1", when=time.time())              # its writer may not have let go yet
    plan = asl.archive(logs, f"cluster:{remote}/system-logs", dry_run=True)
    assert plan["files"] == 5 and closed.exists()                          # a dry run moves nothing
    out = asl.archive(logs, f"cluster:{remote}/system-logs", rotate=False)
    assert out["errors"] == [] and out["deleted"] == 5 and out["kept"] == []
    for gone in (closed, dirty, syslog1, auth, apt):
        assert not gone.exists()
    for stays in (open_journal, syslog, just_rotated):
        assert stays.exists()
    [run] = list((remote / "system-logs").iterdir())                       # one dated folder per run
    copy = run / "journal" / "m1" / "system@abc-01-02.journal"
    assert copy.read_bytes() == b"LPKSHHRH\0" * 500
    assert stat.S_IMODE(copy.stat().st_mode) & 0o077 == 0                   # only the operator reads it there
    assert stat.S_IMODE(run.stat().st_mode) & 0o077 == 0
    assert len(asl.MANIFEST.read_text().splitlines()) == 5


def test_a_copy_that_does_not_match_is_kept(tmp_path, remote, monkeypatch):
    logs = tmp_path / "log"
    syslog1 = put(logs / "syslog.1")
    monkeypatch.setattr(asl, "_md5", lambda path: "0" * 32)
    out = asl.archive(logs, f"cluster:{remote}/system-logs", rotate=False)
    assert out["kept"] == ["syslog.1"] and syslog1.exists()


def test_without_sudo_it_says_so_and_touches_nothing(capsys):
    if os.geteuid() == 0:
        pytest.skip("running as root")
    assert asl.main([]) == 2
    assert "sudo" in capsys.readouterr().err
