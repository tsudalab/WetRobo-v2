"""A motion started in a sandbox notices a stop: the stop is also written where a read-only process can read it
(firstbench, 2026-12-02: an agent's timed close failed because the database could not be opened read-only)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hub import leases  # noqa: E402


def test_a_stop_is_written_beside_the_database_and_read_back(tmp_path, monkeypatch):
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    monkeypatch.setattr(leases, "STOPS", tmp_path / "stops")
    conn = leases.connect()
    leases.log(conn, "arm9", "acquire", "ada")
    assert leases.last_stop_id("arm9") == 0
    leases.log(conn, "arm9", "stop", "via arm proxy", "test")
    first = leases.last_stop_id("arm9")
    assert first > 0 and json.loads((tmp_path / "stops" / "arm9.json").read_text())["id"] == first
    monkeypatch.setattr(leases, "DB", tmp_path / "missing.sqlite")    # as in a sandbox: the database cannot be opened
    assert leases.last_stop_id("arm9") == first


@pytest.mark.skipif(not shutil.which("bwrap") and not Path.home().joinpath(".local/bin/bwrap").exists(),
                    reason="bwrap is not installed")
def test_in_a_read_only_sandbox_the_latest_stop_is_seen():
    bwrap = shutil.which("bwrap") or str(Path.home() / ".local/bin/bwrap")
    code = ("import sys; sys.path.insert(0, %r); from hub import leases; print(leases.last_stop_id('arm1'))" % str(ROOT))
    out = subprocess.run([bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                          sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    assert int(out.stdout.strip().splitlines()[-1]) == leases.last_stop_id("arm1")
