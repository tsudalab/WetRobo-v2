"""Heavy files leave for the archive on their own, for everyone (operator, firstbench, 2026-12-01), and a copy
here is deleted only when the archive's checksum matches. The "archive" is a folder on this machine: a
stand-in `ssh` runs the remote command locally."""
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import offload

OLD = time.time() - 30 * 3600


@pytest.fixture
def archive(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "ssh_calls"
    fake = bin_dir / "ssh"
    fake.write_text('#!/bin/sh\nwhile [ "$1" = "-o" ]; do shift 2; done\nshift\n'
                    f'echo x >> {calls}\nexec sh -c "$1"\n')
    fake.chmod(0o755)
    monkeypatch.setattr(offload, "_env", lambda: {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"})
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setattr(offload, "MANIFESTS", tmp_path / "manifests")
    remote = tmp_path / "remote"
    remote.mkdir()
    return {"destination": f"cluster:{remote}", "remote": remote, "calls": calls}


def picture(path: Path, data: bytes = b"jpeg" * 100, when: float = OLD) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (when, when))
    return path


def ssh_calls(archive) -> int:
    return len(archive["calls"].read_text().split()) if archive["calls"].exists() else 0


def test_sent_checked_then_deleted_and_code_stays(tmp_path, archive):
    base = tmp_path / "work"
    shot = picture(base / "experiments" / "run1" / "side.jpg")
    video = picture(base / "experiments" / "run1" / "cycle.mp4", b"mp4" * 5000)
    code = picture(base / "experiments" / "run1" / "run.py", b"print(1)\n")
    fresh = picture(base / "experiments" / "run2" / "now.jpg", when=time.time())
    done = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    assert done["sent"] == 2 and done["deleted"] == 2 and not done["errors"]
    assert not shot.exists() and not video.exists() and code.exists() and fresh.exists()
    there = archive["remote"] / "workspaces" / "hu" / "experiments" / "run1"
    assert (there / "side.jpg").read_bytes() == b"jpeg" * 100 and (there / "cycle.mp4").stat().st_size == 15000
    lines = [json.loads(l) for l in (archive["remote"].parent / "manifests" / "workspaces_hu.jsonl").read_text().splitlines()]
    assert sorted(l["path"] for l in lines) == ["experiments/run1/cycle.mp4", "experiments/run1/side.jpg"]


def test_a_video_nobody_has_seen_is_not_filed_away(tmp_path, archive):
    """2026-12-14: four success videos were sent to cluster and deleted here six hours after they were made,
    before anyone had been shown them, and the operator's posting command answered "the video file is not on
    the bench (archived?)" four times. hub/videos.py archives a video itself once it IS posted, so nothing
    that has gone out waits here."""
    base = tmp_path / "videos"
    for name, posted in (("20261214-002835-labowner-a", False), ("20261214-010000-labowner-b", True)):
        (base / name).mkdir(parents=True, exist_ok=True)
        (base / name / "manifest.json").write_text(json.dumps({"id": name, "slack": {"posted": posted}}))
        picture(base / name / "video.mp4", b"mp4" * 3000)
    done = offload.offload(base, "hub-state/videos", destination=archive["destination"], older_than_h=6,
                           stays=offload.unposted_video)
    assert done["sent"] == 1 and done["deleted"] == 1 and not done["errors"]
    assert (base / "20261214-002835-labowner-a" / "video.mp4").exists()
    assert not (base / "20261214-010000-labowner-b" / "video.mp4").exists()


def test_sound_is_dropped_not_archived(tmp_path):
    """The bench microphone writes about 0.8 GB of FLAC a day, and the fair test of 2026-12-12 found a grip
    on an object and a grip on nothing sound the same. So the sound is worth a few hours - the minutes round
    something worth explaining - and worth keeping nowhere (operator, 2026-12-15). It is deleted here and
    sent to no archive; the frame index beside it, and anything recent, stays."""
    base = tmp_path / "recordings"
    old_sound = picture(base / "20261213" / "bench.flac", b"fLaC" * 4000)
    old_wav = picture(base / "20261213" / "bench.wav", b"RIFF" * 4000)
    index = picture(base / "20261213" / "frames.jsonl", b'{"n": 1}\n')
    fresh = picture(base / "20261214" / "now.flac", b"fLaC" * 10, when=time.time())
    assert "*.flac" not in __import__("hub.workspace", fromlist=["HEAVY"]).HEAVY
    seen = offload.drop_old(base, ("*.flac", "*.wav"), 12.0, dry_run=True)
    assert seen["would_drop"] == 2
    done = offload.drop_old(base, ("*.flac", "*.wav"), 12.0)
    assert done["dropped"] == 2 and not done["errors"]
    assert not old_sound.exists() and not old_wav.exists()
    assert index.exists() and fresh.exists()


def test_a_copy_that_does_not_match_is_kept(tmp_path, archive, monkeypatch):
    base = tmp_path / "work"
    shot = picture(base / "a.jpg")
    monkeypatch.setattr(offload, "_md5", lambda path: "not-what-the-archive-has")
    done = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    assert done["deleted"] == 0 and done["kept"] == ["a.jpg"] and shot.exists()


def test_a_file_that_may_not_be_deleted_is_archived_once_and_goes_when_the_directory_opens(tmp_path, archive):
    base = tmp_path / "work"
    shot = picture(base / "run" / "a.jpg")
    (base / "run").chmod(0o555)                              # a member's directory the operator may not write
    try:
        first = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
        assert first["sent"] == 1 and first["deleted"] == 0 and first["archived_but_not_deletable_here"] == 1
        assert shot.exists() and (archive["remote"] / "workspaces" / "hu" / "run" / "a.jpg").is_file()
        calls = ssh_calls(archive)
        second = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
        assert second["sent"] == 0 and second["archived_but_not_deletable_here"] == 1 and ssh_calls(archive) == calls
    finally:
        (base / "run").chmod(0o755)                          # their next login: share_own opens it
    third = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    assert third["sent"] == 0 and third["deleted"] == 1 and third["archived_but_not_deletable_here"] == 0
    assert not shot.exists() and ssh_calls(archive) == calls


def test_a_file_changed_after_it_was_archived_is_sent_again(tmp_path, archive):
    base = tmp_path / "work"
    shot = picture(base / "run" / "a.jpg")
    (base / "run").chmod(0o555)
    try:
        offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    finally:
        (base / "run").chmod(0o755)
    picture(shot, b"another picture", when=OLD + 60)
    done = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    assert done["sent"] == 1 and done["deleted"] == 1
    assert (archive["remote"] / "workspaces" / "hu" / "run" / "a.jpg").read_bytes() == b"another picture"


def test_a_file_still_private_to_its_owner_waits_and_does_not_stop_the_rest(tmp_path, archive):
    base = tmp_path / "work"
    private = picture(base / "private.npy")
    private.chmod(0)
    readable = picture(base / "ok.npy")
    try:
        done = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    finally:
        private.chmod(stat.S_IRUSR | stat.S_IWUSR)
    assert done["unreadable"] == 1 and done["deleted"] == 1 and not readable.exists() and private.exists()


def test_every_member_and_the_hubs_records_in_one_pass(tmp_path, archive, monkeypatch):
    from hub import disk, members, workspace
    homes = {"hu": tmp_path / "home" / "hu" / "wetrobo", "labowner": tmp_path / "hub" / "workspaces" / "labowner" / "work"}
    monkeypatch.setattr(offload, "ROOT", tmp_path / "hub")
    monkeypatch.setattr(workspace, "WORKSPACES", tmp_path / "hub" / "workspaces")
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: homes[member])
    monkeypatch.setattr(members, "members", lambda: ["hu"])
    monkeypatch.setattr(disk, "free_gb", lambda path=None: 50.0)
    a = picture(homes["hu"] / "x" / "a.jpg")
    b = picture(homes["labowner"] / "y" / "b.mp4")
    recent = picture(homes["hu"] / "x" / "two_hours.jpg", when=time.time() - 2 * 3600)
    old_run = picture(tmp_path / "hub" / "state" / "calibration_runs" / "r1" / "c.jpg", when=time.time() - 9 * 86400)
    new_run = picture(tmp_path / "hub" / "state" / "calibration_runs" / "r2" / "d.jpg", when=time.time() - 30 * 3600)
    plan = offload.offload_all(dry_run=True, destination=archive["destination"])
    assert {k: v["files"] for k, v in plan["targets"].items()} == \
        {"workspaces/hu": 1, "workspaces/labowner": 1, "hub-state/calibration_runs": 1}
    assert a.exists() and not (tmp_path / "manifests" / "status.json").exists()        # a dry run changes nothing
    out = offload.offload_all(destination=archive["destination"])
    assert out["errors"] == 0 and out["members_files_kept_h"] == offload.AUTO_RECENT_H
    assert not a.exists() and not b.exists() and not old_run.exists() and recent.exists() and new_run.exists()
    assert json.loads((tmp_path / "manifests" / "status.json").read_text())["targets"]["workspaces/hu"]["deleted"] == 1
    monkeypatch.setattr(disk, "free_gb", lambda path=None: 3.0)                         # under the warning line
    low = offload.offload_all(destination=archive["destination"])
    assert low["members_files_kept_h"] == offload.LOW_DISK_RECENT_H and not recent.exists()


def test_a_members_login_opens_their_workspace_directories_to_the_operators_group(tmp_path, monkeypatch):
    """Deleting an archived file needs write on its directory: hub/members.share_own grants it (directories only,
    never .git), and new directories inherit it."""
    import subprocess as sp
    from hub import members
    (tmp_path / "wetrobo" / "experiments").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    ran = []
    monkeypatch.setattr(members.subprocess, "run",
                        lambda argv, **k: ran.append(argv) or sp.CompletedProcess(argv, 0, "", ""))
    done = members.share_own("hu")
    find = [argv for argv in ran if argv[0] == "find"]
    assert len(find) == 1 and find[0][1] == str(tmp_path / "wetrobo")
    assert find[0][2:6] == ["-name", ".git", "-prune", "-o"] and "-type" in find[0] and "d" in find[0]
    assert f"g:{members.OPS_GROUP}:rwx,m::rwx,d:g:{members.OPS_GROUP}:rwx,d:m::rwx" in find[0]
    assert any("directories writable" in key and ok for key, ok in done.items())


def test_what_git_tracks_in_a_workspace_stays(tmp_path, archive):
    """A demo's media or a task's reference archive is the member's code: it is not sent and not deleted."""
    import subprocess as sp
    base = tmp_path / "work"
    kept = picture(base / "demo" / "bottle_cap" / "frame.jpg")
    run_output = picture(base / "experiments" / "run1" / "side.jpg")
    for step in (["init", "-q"], ["add", "demo"], ["-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "demo"]):
        sp.run(["git", *step], cwd=base, check=True, capture_output=True)
    assert offload.tracked(base) == {"demo/bottle_cap/frame.jpg"}
    done = offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    assert done["sent"] == 1 and done["deleted"] == 1 and kept.exists() and not run_output.exists()
    assert not (archive["remote"] / "workspaces" / "hu" / "demo").exists()
    assert sp.run(["git", "status", "--porcelain"], cwd=base, capture_output=True, text=True).stdout.strip() == ""


def test_what_is_sent_is_readable_by_everyone_on_the_archive_machine(tmp_path, archive):
    """Members read their own records in the operator's archive: a file that was group-only here is readable there."""
    base = tmp_path / "work"
    shot = picture(base / "run" / "a.jpg")
    shot.chmod(0o640)
    offload.offload(base, "workspaces/hu", destination=archive["destination"], older_than_h=6)
    there = archive["remote"] / "workspaces" / "hu" / "run" / "a.jpg"
    assert there.stat().st_mode & 0o004 and (there.parent.stat().st_mode & 0o005) == 0o005


def test_the_login_says_where_a_members_records_are(tmp_path, monkeypatch):
    (tmp_path / "site" / "registry").mkdir(parents=True)
    (tmp_path / "site" / "registry" / "site.json").write_text(json.dumps(
        {"name": "firstbench", "archive_for_members": {"name": "cluster", "path": "/home/op/wetrobo-archive/firstbench"}}))
    monkeypatch.setattr(offload, "ROOT", tmp_path)
    note = offload.archive_note("hu")
    for part in ("cluster", "/home/op/wetrobo-archive/firstbench/workspace-hu/",
                 "/home/op/wetrobo-archive/firstbench/offload/workspaces/hu/", "/home/op/wetrobo-archive/firstbench/codex-sessions-hu/"):
        assert part in note
    (tmp_path / "site" / "registry" / "site.json").write_text(json.dumps({"name": "partnerlab"}))
    assert offload.archive_note("hu") == ""


def test_a_deliberate_one_off_by_pattern_and_size(tmp_path, archive):
    """The owner's own choice: an experiment's big viewer pages and result dumps, tracked or not; small ones stay."""
    import subprocess as sp
    base = tmp_path / "work"
    page = picture(base / "experiments" / "model01" / "index.html", b"<html>" + b"x" * 2_000_000)
    dump = picture(base / "experiments" / "model01" / "points.json", b"[" + b"1," * 600_000 + b"1]")
    settings = picture(base / "experiments" / "model01" / "settings.json", b'{"speed": 1}')
    shot = picture(base / "experiments" / "model01" / "side.jpg")
    for step in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "all"]):
        sp.run(["git", *step], cwd=base, check=True, capture_output=True)
    kw = dict(destination=archive["destination"], older_than_h=6, patterns=["*.html", "*.json"], min_bytes=1_000_000)
    assert offload.offload(base, "workspaces/x-html-json", **kw)["sent"] == 0             # all tracked: nothing goes
    done = offload.offload(base, "workspaces/x-html-json", include_tracked=True, **kw)
    assert done["deleted"] == 2 and not page.exists() and not dump.exists() and settings.exists() and shot.exists()
    there = archive["remote"] / "workspaces" / "x-html-json" / "experiments" / "model01"
    assert (there / "index.html").stat().st_size == 2_000_006 and not (there / "settings.json").exists()


def test_the_hubs_motion_records_and_set_aside_history_go_too(tmp_path, archive, monkeypatch):
    """Operator, 2026-12-06: "why are you keeping those? send whatever may be sent". state/motion (one text file per
    move, no extension) and a workspace's old .git set aside by detach() were never moved."""
    from hub import disk, members, workspace
    hub_root = tmp_path / "hub"
    work = hub_root / "workspaces" / "labowner" / "work"
    monkeypatch.setattr(offload, "ROOT", hub_root)
    monkeypatch.setattr(workspace, "WORKSPACES", hub_root / "workspaces")
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: work)
    monkeypatch.setattr(members, "members", lambda: [])
    motion = hub_root / "state" / "motion"
    week_old = picture(motion / "arm1-1790935956.926", b'{"q": [0]}\n' * 50, when=time.time() - 8 * 86400)
    two_days = picture(motion / "arm2-1796300000.000", b'{"q": [1]}\n' * 50, when=time.time() - 2 * 86400)
    today = picture(motion / "arm3-1796560000.000", b'{"q": [2]}\n' * 50, when=time.time() - 2 * 3600)
    pack = picture(work.parent / "work.git-from-kit-20261024-1226" / "objects" / "pack" / "pack-1.pack",
                   b"PACK\0\1" * 100, when=time.time() - 40 * 86400)
    code = picture(work / "run.py", b"print(1)\n")
    monkeypatch.setattr(disk, "free_gb", lambda path=None: 50.0)
    out = offload.offload_all(destination=archive["destination"])
    assert out["errors"] == 0
    assert not week_old.exists() and two_days.exists() and today.exists()           # a week here while there is room
    assert (archive["remote"] / "hub-state" / "motion" / week_old.name).read_bytes() == b'{"q": [0]}\n' * 50
    assert not pack.exists() and code.exists()
    assert (archive["remote"] / "workspace-history" / "labowner" / "work.git-from-kit-20261024-1226" / "objects"
            / "pack" / "pack-1.pack").read_bytes() == b"PACK\0\1" * 100
    monkeypatch.setattr(disk, "free_gb", lambda path=None: 3.0)                     # the disk is low: a day here
    offload.offload_all(destination=archive["destination"])
    assert not two_days.exists() and today.exists()


def test_a_large_binary_file_is_sent_byte_for_byte_and_sent_again_if_it_was_decoded(tmp_path, monkeypatch):
    """Until 2026-12-06 the shipper streamed every file too large to stage as text, so the archive's copies of a
    workspace's git packs had every invalid byte replaced."""
    from hub import shipper
    pack = tmp_path / "pack-1.pack"
    pack.write_bytes(b"PACK\x00\xff\xfe" * 1000)
    session = tmp_path / "rollout.jsonl"
    session.write_text("password = hunter2hunter2hunter2\n")
    assert shipper.is_binary(pack) and not shipper.is_binary(session)
    stamp = [pack.stat().st_size, int(pack.stat().st_mtime)]
    assert shipper.large_stamp(pack, stamp) == stamp + ["raw"]                        # an old stamp no longer matches
    assert shipper.large_stamp(session, [1, 2]) == [1, 2]
    remote = tmp_path / "remote"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "ssh").write_text('#!/bin/sh\nwhile [ "$1" = "-o" ]; do shift 2; done\nshift\nexec sh -c "$1"\n')
    (bin_dir / "ssh").chmod(0o755)
    monkeypatch.setattr(shipper, "ssh_env", lambda: {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"})
    assert shipper.ship_large("w/pack-1.pack", pack, f"cluster:{remote}")["ok"]
    assert (remote / "w" / "pack-1.pack").read_bytes() == pack.read_bytes()
    assert shipper.ship_large("s/rollout.jsonl", session, f"cluster:{remote}")["ok"]
    assert "hunter2" not in (remote / "s" / "rollout.jsonl").read_text()


def test_the_copies_already_sent_are_cleared_every_fifteen_minutes():
    source = (Path(__file__).resolve().parents[1] / "supervisor.py").read_text()
    assert '"hub/prune.py"), "--interval-s", "900"]' in source


def test_an_arm_servers_log_is_cut_into_dated_files_and_the_server_writes_on(tmp_path, archive, monkeypatch):
    """The arm server logs grew 35 MB a day each and past 200 MB were never sent again (2026-12-06)."""
    from hub import disk, members, workspace
    hub_root = tmp_path / "hub"
    monkeypatch.setattr(offload, "ROOT", hub_root)
    monkeypatch.setattr(offload, "ROTATE_BYTES", 1000)
    monkeypatch.setattr(workspace, "WORKSPACES", hub_root / "workspaces")
    monkeypatch.setattr(members, "members", lambda: [])
    monkeypatch.setattr(disk, "free_gb", lambda path=None: 50.0)
    (hub_root / "state").mkdir(parents=True)
    big, small = hub_root / "state" / "coned_arm1_server.log", hub_root / "state" / "coned_arm2_server.log"
    big.write_text("too slow\n" * 200)
    small.write_text("ok\n")
    server = big.open("a")                                    # as hub/coned.py hands it to the server
    assert offload.offload_all(dry_run=True, destination=archive["destination"])["rotated_logs"]
    assert big.stat().st_size == 1800                         # a dry run moves nothing
    out = offload.offload_all(destination=archive["destination"])
    [rotated] = out["rotated_logs"]
    assert (hub_root / rotated).read_text() == "too slow\n" * 200
    assert big.stat().st_size == 0 and small.read_text() == "ok\n"
    server.write("after\n")
    server.flush()
    assert big.read_text() == "after\n"                       # the server goes on at the start of the file
    assert (hub_root / rotated).exists()                      # sent to the archive after its days here, not at once
    assert "hub-state/arm_server_logs" in out["targets"]
