"""A member's agent reads its own records in the archive (operator, firstbench, 2026-12-01). The archive machine is a
folder on this one: a stand-in for ssh runs the service's scripts locally."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import archive, disk, workspace


@pytest.fixture
def bench(tmp_path, monkeypatch):
    remote = tmp_path / "cluster" / "wetrobo-archive" / "firstbench"
    for rel, data in (("offload/workspaces/hu/experiments/run1/side.jpg", b"jpeg" * 100),
                      ("offload/workspaces/hu/experiments/run1/depth.npy", b"npy" * 1000),
                      ("workspace-hu/experiments/run1/run.py", b"print(1)\n"),
                      ("workspace-hu/experiments/run1/side.jpg", b"stale mirror copy"),
                      ("workspace-hu/experiments/run1/notes/result.json", b'{"ok": true}'),
                      ("workspace-hu/skills/grip/SKILL.md", b"# grip\n"),
                      ("workspace-member_x/experiments/secret/plan.md", b"member_x's\n"),
                      ("offload/hub-state/calibration_runs/r1/side.jpg", b"calib"),
                      ("paper/draft.md", b"not for members\n")):
        (remote / rel).parent.mkdir(parents=True, exist_ok=True)
        (remote / rel).write_bytes(data)
    hub = tmp_path / "hub"
    monkeypatch.setattr(archive, "ROOT", hub)
    monkeypatch.setattr(archive, "REQUESTS", hub / "state" / "archive_requests")
    monkeypatch.setattr(archive, "FETCHED", hub / "state" / "archive_fetched")
    hub.mkdir()
    monkeypatch.setattr(workspace, "own_account", lambda member: Path(f"/home/{member}"))
    monkeypatch.setattr(disk, "free_gb", lambda path=None: 50.0)
    calls = []

    def local(host, script, timeout=600.0, stdout=subprocess.PIPE):
        calls.append(script)
        return subprocess.run(["bash", "-s"], input=script.encode(), stdout=stdout, stderr=subprocess.PIPE, timeout=60)
    source = f"cluster:{remote}"
    stop = threading.Event()

    def service():                                   # what `archive.py --watch` does, against the stand-in
        while not stop.is_set():
            if archive.REQUESTS.is_dir():
                for path in sorted(p for p in archive.REQUESTS.glob("*.json") if not p.name.endswith(".done.json")):
                    archive.answer(path, source, local)
            time.sleep(0.05)
    thread = threading.Thread(target=service, daemon=True)
    thread.start()
    yield {"remote": remote, "calls": calls, "work": tmp_path / "home" / "hu" / "wetrobo", "source": source, "ssh": local}
    stop.set()
    thread.join(timeout=2)


def names(answer):
    return {e["path"]: e for e in answer["entries"]}


def test_listing_shows_the_moved_files_and_the_mirror_as_one_folder(bench):
    out = archive.list_archived("hu", "experiments/run1", wait_s=10)
    got = names(out)
    assert set(got) == {"experiments/run1/side.jpg", "experiments/run1/depth.npy", "experiments/run1/run.py",
                        "experiments/run1/notes"}
    assert got["experiments/run1/side.jpg"]["copy"] == "exact" and got["experiments/run1/side.jpg"]["bytes"] == 400
    assert got["experiments/run1/run.py"]["copy"].startswith("mirror") and got["experiments/run1/notes"]["kind"] == "dir"
    deep = names(archive.list_archived("hu", "", recursive=True, wait_s=10))
    assert "skills/grip/SKILL.md" in deep and "experiments/run1/notes/result.json" in deep
    assert not any("member_x" in path or "paper" in path for path in deep)


def test_a_file_comes_back_byte_for_byte_into_the_workspace(bench):
    out = archive.fetch("hu", ["experiments/run1/side.jpg"], bench["work"], wait_s=10)
    assert out["restored"] == ["experiments/run1/side.jpg"] and out["copies"]["experiments/run1/side.jpg"] == "exact"
    back = bench["work"] / "experiments" / "run1" / "side.jpg"
    assert back.read_bytes() == b"jpeg" * 100 and time.time() - back.stat().st_mtime < 60   # new here again: it stays
    assert not any(archive.FETCHED.iterdir())                                               # the staging folder is gone


def test_a_folder_comes_back_whole_from_both_places(bench):
    out = archive.fetch("hu", ["experiments/run1", "experiments/never_existed"], bench["work"], wait_s=10)
    run1 = bench["work"] / "experiments" / "run1"
    assert (run1 / "run.py").read_bytes() == b"print(1)\n" and (run1 / "notes" / "result.json").is_file()
    assert (run1 / "side.jpg").read_bytes() == b"jpeg" * 100 and (run1 / "depth.npy").stat().st_size == 3000
    assert out["restored_files"] == 4 and out["not_in_the_archive"] == ["experiments/never_existed"]


def test_nothing_there_is_said_plainly(bench):
    out = archive.fetch("hu", ["experiments/gone.jpg"], bench["work"], wait_s=10)
    assert "none of these paths" in out["error"] and not bench["work"].exists()


def test_the_benchs_own_records_can_be_read_too(bench):
    assert "calibration_runs/r1/side.jpg" in names(archive.list_archived("hu", "", whose="bench", recursive=True, wait_s=10))
    out = archive.fetch("hu", ["calibration_runs/r1/side.jpg"], bench["work"], whose="bench", wait_s=10)
    assert (bench["work"] / "archive" / "bench" / "calibration_runs" / "r1" / "side.jpg").read_bytes() == b"calib"
    assert out["restored"] == ["archive/bench/calibration_runs/r1/side.jpg"]


def test_a_request_is_answered_for_the_account_that_wrote_it_not_the_name_it_carries(bench, monkeypatch):
    """A member's account asking for member_x's files gets its own: the owner of the request file decides."""
    import pwd
    me = pwd.getpwuid(os.getuid()).pw_name
    monkeypatch.setattr(archive, "ROOT", Path("/"))                      # now this account is not the operator's
    archive.REQUESTS.mkdir(parents=True, exist_ok=True)
    request = archive.REQUESTS / "r1.json"
    request.write_text(json.dumps({"op": "list", "member": "member_x", "whose": "member_x", "path": "", "recursive": True}))
    out = archive.answer(request, bench["source"], bench["ssh"])
    assert out["member"] == me and out["whose"] == me and out["entries"] == []        # nothing of member_x's


def test_no_way_out_of_the_workspace(bench):
    with pytest.raises(ValueError):
        archive.list_archived("hu", "../workspace-member_x", wait_s=1)
    with pytest.raises(ValueError):
        archive.fetch("hu", ["experiments/../../paper/draft.md"], bench["work"], wait_s=1)
    assert archive._clean("/experiments//run1/./a.jpg") == "experiments/run1/a.jpg"


def test_a_transfer_that_cannot_fit_does_not_start(bench, monkeypatch):
    monkeypatch.setattr(disk, "free_gb", lambda path=None: disk.STAGE_MIN_GB + 0.000001)
    out = archive.fetch("hu", ["experiments/run1"], bench["work"], wait_s=10)
    assert "does not fit" in out["error"] and not bench["work"].exists()
    assert not any("tar -cf" in script for script in bench["calls"])


def test_an_unanswered_request_can_be_collected_later(bench, monkeypatch):
    answer, slow = archive.answer, threading.Event()
    monkeypatch.setattr(archive, "answer", lambda *a, **k: slow.wait(5) and answer(*a, **k))   # a slow archive machine
    out = archive.fetch("hu", ["experiments/run1/side.jpg"], bench["work"], wait_s=0.3)
    assert out["pending"] and out["id"] in out["note"] and not bench["work"].exists()
    slow.set()
    later = archive.fetch("hu", [], bench["work"], wait_s=10, request_id=out["id"])
    assert later["restored"] == ["experiments/run1/side.jpg"]
