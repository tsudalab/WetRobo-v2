"""What a member builds is shared whatever the member does.

Operator, firstbench, 2026-12-17: "make it ironclad: what he builds is shared", and, when it turned out that the
member had tried and not managed ("I could not figure out your proposed ~/wetrobo/<area>/<unit>/"): "he wanted to
share and could not - see to it that it is shared for him". That day member_d's runs of a local model were found
in ~/wetrobo/local_qwen_runs/ - a folder in no area, listed in .git/info/exclude - and he had been told that a
release would share his work. A release shares what is committed, in a unit, with a SKILL.md or tests; none of
the three held, and nothing said so. Now the hub does all three on its own side - nothing in his workspace is
moved - and an arm is refused only to work kept where the hub cannot reach it.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import commontree, leases  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def hub(tmp_path):
    hub = tmp_path / "hub"
    write(hub, "api/AREAS.json", '{"grasp": "", "cap": "", "models": "", "other": ""}')
    write(hub, "api/grasp/grasp-from-above/SKILL.md", "---\nname: grasp-from-above\n---\nv1\n")
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v1')\n")
    write(hub, "api/cap/cap_rotation/test_turn.py", "def test_turn(): pass\n")
    write(hub, "hub/x.py", "")
    git(hub, "init", "-q"); git(hub, "add", "-A"); git(hub, "commit", "-qm", "hub")
    return hub


@pytest.fixture
def ws(tmp_path, hub):
    ws = tmp_path / "home" / "hu" / "wetrobo"
    commontree.seed(ws, hub)
    git(ws, "init", "-q"); git(ws, "add", "-A"); git(ws, "commit", "-qm", "seed")
    return ws


@pytest.fixture
def lab(tmp_path, hub, ws, monkeypatch):
    """The hub's side of sharing, pointed at the fixture hub; hu's workspace is ws."""
    from hub import notes, promote, workspace
    monkeypatch.setattr(promote, "ROOT", hub)
    monkeypatch.setattr(promote, "SHARED", hub / "api")
    monkeypatch.setattr(promote, "REQUESTS", tmp_path / "requests")
    monkeypatch.setattr(promote, "MIRRORS", tmp_path / "mirrors")
    monkeypatch.setattr(promote, "SWEEP_REPORT", tmp_path / "sharing" / "sweep.json")
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: {"hu": ws}[member])
    monkeypatch.setattr(commontree, "ROOT", hub)
    monkeypatch.setattr(notes, "post", lambda *a, **k: None)
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    return promote


# Folders no unit can come out of ---------------------------------------------------------------------------------

def test_a_folder_in_no_area_is_named_and_the_ones_the_workspace_began_with_are_not(tmp_path, hub):
    ws = tmp_path / "kit"
    write(ws, "robot/arm.py", "x = 1\n")                               # the kit's own, there from the first commit
    write(ws, "AREAS.json", '{"pipette": "a member opened this area"}')
    write(ws, ".common.json", '{"units": {}}')                         # a workspace the hub made from the kit
    git(ws, "init", "-q"); git(ws, "add", "-A"); git(ws, "commit", "-qm", "kit")
    write(ws, "grasp/pinch/pinch.py", "x = 1\n")                       # an area of the lab
    write(ws, "pipette/tip/tip.py", "x = 1\n")                         # an area this member opened
    write(ws, "tasks/zero_and_lift.json", "{}")                        # the hub's own
    write(ws, "local_qwen_runs/results.jsonl", "{}\n")
    (ws / "scratch").mkdir()                                           # empty: nothing is lost in it
    (ws / "__pycache__").mkdir(); write(ws, "__pycache__/x.pyc", "")
    assert commontree.outside_areas(ws, hub) == ["local_qwen_runs"]
    note = commontree.outside_note(ws, hub)
    assert "local_qwen_runs/ -> other/local-qwen-runs" in note and "nothing for you to do" in note
    write(hub, "state/sharing/placements.json", '{"%s": {"local_qwen_runs": "models/local-qwen-runs"}}' % ws)
    assert "local_qwen_runs/ -> models/local-qwen-runs" in commontree.outside_note(ws, hub)     # a person's choice
    write(ws, "wrapper.py", "x = 1\n")                                 # a program in no folder of its own
    write(ws, "grasp/try_it.py", "x = 1\n")                            # ... or loose in an area: in no unit
    write(ws, "grasp/README.md", "the area's page\n")                  # the area's own page is not a program
    assert commontree.outside_areas(ws, hub) == ["local_qwen_runs", "grasp/try_it.py", "wrapper.py"]
    note = commontree.outside_note(ws, hub)
    assert "grasp/try_it.py -> grasp/try-it" in note and "wrapper.py -> other/wrapper" in note


def test_a_folder_that_is_not_a_repository_is_not_judged(tmp_path, hub):
    write(tmp_path / "plain", "anything/x.py", "")
    assert commontree.outside_areas(tmp_path / "plain", hub) == []


def test_a_clone_of_the_robot_kit_called_wetrobo_is_nobodys_workspace(lab, hub, tmp_path, monkeypatch):
    """2026-12-18 00:00, firstbench: member_n's ~/wetrobo was a clone of the kit. The first sweep filed its folders
    as twelve units and committed 140 files of the kit into api/."""
    import pwd
    from collections import namedtuple
    from hub import workspace
    kit = tmp_path / "home" / "member_n" / "wetrobo"
    write(kit, "robot/arm.py", "x = 1\n")
    git(kit, "init", "-q"); git(kit, "add", "-A"); git(kit, "commit", "-qm", "the kit's first commit")
    write(kit, "rollout/policy.py", "x = 1\n"); write(kit, "replay_demo.py", "x = 1\n")
    git(kit, "add", "-A"); git(kit, "commit", "-qm", "the kit, later")
    old = time.time() - 3600
    for path in kit.rglob("*.py"):
        os.utime(path, (old, old))
    assert not commontree.is_workspace(kit) and commontree.outside_areas(kit, hub) == []
    User = namedtuple("User", "pw_name pw_dir")
    monkeypatch.setattr(pwd, "getpwall", lambda: [User("member_n", str(kit.parent))])
    monkeypatch.setattr(workspace, "own_account", lambda member: True)
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: kit)
    head = git(hub, "rev-parse", "HEAD")
    assert lab.sweep()["members"] == {}                                 # not found as a member's workspace
    assert "skipped" in lab.sweep(members=["member_n"])["members"]["member_n"]      # and not swept when named
    assert git(hub, "rev-parse", "HEAD") == head and not (lab.MIRRORS / "member_n").exists()
    assert not (hub / "api/other").exists()
    monkeypatch.setattr(leases, "DB", leases.ROOT / "state" / "hub.sqlite")
    assert leases.shared_form(program="", uid=os.getuid(), owner_uid=-1) is None    # nor asked where its work is kept


# The hub takes the work itself ------------------------------------------------------------------------------------

def test_the_sweep_shares_work_that_was_never_committed_released_or_given_a_skill(lab, hub, ws, tmp_path):
    write(ws, "models/local-qwen-bench/run_bench.py", "print('his runner')\n")      # no SKILL.md, no tests
    write(ws, "models/local-qwen-bench/run01/result.json", "{}")                    # a run's record: stays his
    write(ws, "grasp/new-pinch/SKILL.md", "how to pinch\n")                         # finished, but never committed
    (ws / ".git/info/exclude").write_text("models/\n")                              # even when his git ignores it
    head, status = git(ws, "rev-parse", "HEAD"), git(ws, "status", "--porcelain", "--ignored")
    old = time.time() - 3600
    for path in ws.rglob("*"):
        if path.is_file() and ".git" not in path.parts:
            os.utime(path, (old, old))

    report = lab.sweep(members=["hu"])["members"]["hu"]
    assert report["offered"] == ["grasp/new-pinch", "models/local-qwen-bench"] and report["taken_in"] is True
    assert report["unfinished"] == ["models/local-qwen-bench"] and report["outside_the_areas"] == []
    assert list(report["hidden_from_git"].values()) == [["models/"]]                # said; it hid nothing from the hub
    assert (hub / "api/models/local-qwen-bench/run_bench.py").read_text() == "print('his runner')\n"
    assert (hub / "api/grasp/new-pinch/SKILL.md").is_file()
    assert not (hub / "api/models/local-qwen-bench/run01").exists()                 # the run stays where it was written
    message = git(hub, "log", "-1", "--format=%B")
    assert "Promote from hu" in message and "unfinished" in message and "models/local-qwen-bench" in message
    # nothing of his was touched: the hub only read
    assert git(ws, "rev-parse", "HEAD") == head and git(ws, "status", "--porcelain", "--ignored") == status
    # the hub's own copy holds every file as it stood, the run's record too
    assert (tmp_path / "mirrors/hu/models/local-qwen-bench/run01/result.json").is_file()
    # and once level, there is nothing more to take
    again = lab.sweep(members=["hu"])["members"]["hu"]
    assert "offered" not in again and again["differs_from_common"] == []
    # his next login brings the common tree's news in and leaves what he wrote as he wrote it
    commontree.update(ws, hub)
    assert (ws / "models/local-qwen-bench/run_bench.py").read_text() == "print('his runner')\n"
    assert (ws / "models/local-qwen-bench/run01/result.json").is_file()


def test_taking_a_unit_in_commits_that_unit_and_nothing_else_waiting_in_its_area(lab, hub, ws):
    """2026-12-18: "Promote from member_d: models/local-qwen-runs" also held eight files of four other units."""
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v2, not committed yet')\n")      # someone's pending change
    write(hub, "api/cap/another-unit/METHOD.md", "a record the hub wrote, not committed yet\n")
    write(ws, "cap/new-turn/turn.py", "print('his')\n")
    assert lab.sweep(members=["hu"], now_s=time.time() + 7200)["members"]["hu"]["offered"] == ["cap/new-turn"]
    assert git(hub, "show", "--name-only", "--format=%an", "HEAD").split() == ["hu", "api/cap/new-turn/turn.py"]
    status = git(hub, "status", "--porcelain", "--untracked-files=all")
    assert " M api/cap/cap_rotation/turn.py" in status and "?? api/cap/another-unit/METHOD.md" in status


def test_what_looks_like_a_key_never_leaves_the_home(lab, hub, ws, tmp_path):
    write(ws, "models/local-qwen-bench/run_bench.py", "print('his runner')\n")
    write(ws, "models/local-qwen-bench/scripts/call.py", "KEY = 'sk-ant-" + "a" * 40 + "'\n")
    write(ws, "models/local-qwen-bench/scripts/secrets.json", '{"password": "x"}')
    write(ws, "models/local-qwen-bench/scripts/.env", "X=1\n")
    write(ws, "models/local-qwen-bench/scripts/lease_token.py", "def token(lease): return lease['token']\n")
    write(ws, "models/local-qwen-bench/scripts/.keep", "")                 # hidden, and nobody's sign-in
    report = lab.sweep(members=["hu"], now_s=time.time() + 7200)["members"]["hu"]
    assert report["kept_back"] == {"models/local-qwen-bench/scripts/.env": "a hidden sign-in place",
                                   "models/local-qwen-bench/scripts/call.py": "holds what reads as a key",
                                   "models/local-qwen-bench/scripts/secrets.json": "named like a sign-in"}
    assert report["offered"] == ["models/local-qwen-bench"]
    shared = sorted(p.relative_to(hub / "api/models/local-qwen-bench").as_posix()
                    for p in (hub / "api/models/local-qwen-bench").rglob("*") if p.is_file())
    assert shared == ["run_bench.py", "scripts/.keep", "scripts/lease_token.py"]
    assert not (tmp_path / "mirrors/hu/models/local-qwen-bench/scripts/call.py").exists()


def test_nothing_is_taken_while_the_member_holds_an_arm_but_the_copy_is_made(lab, hub, ws, tmp_path, monkeypatch):
    monkeypatch.setattr(leases, "shared_form", lambda **k: None)
    write(ws, "cap/new-turn/turn.py", "print('being tried on the bench')\n")
    lease = leases.acquire("arm3", "hu", "trying the turn")
    later = time.time() + 600                                           # quiet for long enough, lease still live
    for path in (ws / "cap/new-turn").rglob("*"):
        os.utime(path, (later - 3600, later - 3600))
    report = lab.sweep(members=["hu"], now_s=later)["members"]["hu"]
    assert report["waits_for_the_arm_to_come_back"] == {"arms": ["arm3"], "units": ["cap/new-turn"]}
    assert "offered" not in report and not (hub / "api/cap/new-turn").exists()
    assert (tmp_path / "mirrors/hu/cap/new-turn/turn.py").is_file()
    leases.release("arm3", lease["token"])
    report = lab.sweep(members=["hu"], now_s=later)["members"]["hu"]
    assert report["offered"] == ["cap/new-turn"]


def test_a_unit_still_being_written_waits_until_it_is_quiet(lab, hub, ws):
    write(ws, "cap/new-turn/turn.py", "print('half a thought')\n")
    report = lab.sweep(members=["hu"])["members"]["hu"]
    assert report["still_being_written"] == ["cap/new-turn"] and "offered" not in report
    assert not (hub / "api/cap/new-turn").exists()
    report = lab.sweep(members=["hu"], now_s=time.time() + lab.SETTLE_S + 60)["members"]["hu"]
    assert report["offered"] == ["cap/new-turn"] and (hub / "api/cap/new-turn/turn.py").is_file()


def test_the_sweep_finds_the_members_itself_and_a_home_it_may_not_read_does_not_stop_it(lab, hub, ws, monkeypatch):
    """2026-12-17, the first sweep on firstbench: Permission denied: '/root/wetrobo/.git', and nobody was swept."""
    import pwd
    from collections import namedtuple
    from hub import workspace
    User = namedtuple("User", "pw_name pw_dir")
    monkeypatch.setattr(pwd, "getpwall", lambda: [User("root", "/root"), User("hu", str(ws.parent)),
                                                  User("games", "/usr/games")])
    monkeypatch.setattr(workspace, "own_account", lambda member: True)
    write(ws, "cap/new-turn/turn.py", "print('his')\n")
    assert list(lab.sweep(now_s=time.time() + 7200)["members"]) == ["hu"]
    assert (hub / "api/cap/new-turn/turn.py").is_file()


def test_the_sweep_never_writes_over_a_unit_the_common_tree_changed_meanwhile(lab, hub, ws):
    write(ws, "cap/cap_rotation/turn.py", "print('turn, by hu')\n")
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn, by someone else')\n")
    git(hub, "add", "-A"); git(hub, "commit", "-qm", "someone else")
    report = lab.sweep(members=["hu"], now_s=time.time() + 7200)["members"]["hu"]
    assert report["differs_from_common"] == ["cap/cap_rotation"] and "offered" not in report
    assert "someone else" in (hub / "api/cap/cap_rotation/turn.py").read_text()
    assert "by hu" in (lab.MIRRORS / "hu/cap/cap_rotation/turn.py").read_text()     # but the hub has his version saved


def test_the_sweep_says_what_it_cannot_share_and_one_members_trouble_is_not_the_others(lab, ws, monkeypatch):
    from hub import notes
    board = []
    monkeypatch.setattr(notes, "post", lambda author, body, **k: board.append(body))
    write(ws, "local_qwen_runs/results.jsonl", "{}\n")
    report = lab.sweep(members=["hu", "nobody"])["members"]
    assert report["hu"]["outside_the_areas"] == ["local_qwen_runs"]
    assert "error" in report["nobody"]
    assert "local_qwen_runs" in lab.SWEEP_REPORT.read_text()
    lab.sweep(members=["nobody"])                                       # a look at someone else forgets nothing
    lab.sweep(members=["hu", "nobody"])
    assert [r["id"] for r in lab._all()] == [r["id"] for r in lab._all() if r.get("member")]   # the report is no request
    assert len(board) == 1 and board[0].startswith("hu: ")              # said once, with where it is filed
    assert "local_qwen_runs/ -> other/local-qwen-runs" in board[0]


# Work that lies in no unit is filed as one, by the hub ----------------------------------------------------------------

def _his_runs(ws):
    """member_d's workspace as it was found: runs in a folder of his own, hidden from his git."""
    write(ws, "local_qwen_runs/results.jsonl", '{"task": "zero_and_lift", "judged_ok": false}\n')
    write(ws, "local_qwen_runs/runs/20261217-bench-zero/script_01.py", "print('what the model wrote')\n")
    write(ws, "local_qwen_runs/runs/20261217-bench-zero/transcript.jsonl", "{}\n")
    write(ws, "local_qwen_runs/videos/index.jsonl", "{}\n")
    write(ws, "wrapper.py", "print('his way of starting the bench')\n")
    exclude = ws / ".git/info/exclude"
    exclude.write_text("# put there by the WetRobo hub\nAGENTS.md\n/proven/\n__pycache__/\nlocal_qwen_runs/\n*.npy\n")
    old = time.time() - 3600
    for path in ws.rglob("*"):
        if path.is_file() and ".git" not in path.parts:
            os.utime(path, (old, old))
    return old


def test_a_folder_of_ones_own_hidden_from_git_is_filed_as_a_unit_and_shared(lab, hub, ws, tmp_path):
    old = _his_runs(ws)
    write(hub, "state/sharing/placements.json", '{"%s": {"local_qwen_runs": "models/local-qwen-runs"}}' % ws)
    head, status = git(ws, "rev-parse", "HEAD"), git(ws, "status", "--porcelain", "--ignored")

    report = lab.sweep(members=["hu"])["members"]["hu"]
    assert report["filed"] == {"local_qwen_runs": "models/local-qwen-runs", "wrapper.py": "other/wrapper"}
    assert report["offered"] == ["models/local-qwen-runs", "other/wrapper"] and report["taken_in"] is True
    assert list(report["hidden_from_git"].values()) == [["local_qwen_runs/"]]
    unit = hub / "api/models/local-qwen-runs"
    assert (unit / "runs/20261217-bench-zero/script_01.py").read_text() == "print('what the model wrote')\n"
    assert (unit / "runs/20261217-bench-zero/transcript.jsonl").is_file() and (unit / "results.jsonl").is_file()
    page = (unit / "README.md").read_text()
    assert "local_qwen_runs/" in page and "`results.jsonl`" in page and "not described it yet" in page
    assert (hub / "api/other/wrapper/wrapper.py").read_text() == "print('his way of starting the bench')\n"
    assert "Promote from hu" in git(hub, "log", "-1", "--format=%B")                 # under his name: it stays his
    assert git(ws, "rev-parse", "HEAD") == head and git(ws, "status", "--porcelain", "--ignored") == status
    assert "offered" not in lab.sweep(members=["hu"])["members"]["hu"]               # level: nothing more to take

    # his next run lands in the same folder, and goes the same way: the hub knows what it took last time
    write(ws, "local_qwen_runs/runs/20261218-bench-lift/script_01.py", "print('the next run')\n")
    os.utime(ws / "local_qwen_runs/runs/20261218-bench-lift/script_01.py", (old, old))
    report = lab.sweep(members=["hu"])["members"]["hu"]
    assert report["offered"] == ["models/local-qwen-runs"] and report["differs_from_common"] == []
    assert (unit / "runs/20261218-bench-lift/script_01.py").is_file()

    # his next login leaves his folder as he keeps it: the filed unit is not copied back beside it, the line
    # that hides his runs from his own git stays (it hides no code of the lab's), and the next run is taken too
    assert commontree.unhide(ws, hub) == []
    commontree.update(ws, hub)
    assert not (ws / "models/local-qwen-runs").exists() and not (ws / "other/wrapper").exists()
    assert (ws / "local_qwen_runs/runs/20261218-bench-lift/script_01.py").read_text() == "print('the next run')\n"
    assert "local_qwen_runs/" in (ws / ".git/info/exclude").read_text()
    report = lab.sweep(members=["hu"])["members"]["hu"]
    assert "offered" not in report and report["differs_from_common"] == []
    write(ws, "local_qwen_runs/runs/20261219-bench-cap/script_01.py", "print('after the login')\n")
    os.utime(ws / "local_qwen_runs/runs/20261219-bench-cap/script_01.py", (old, old))
    assert lab.sweep(members=["hu"])["members"]["hu"]["offered"] == ["models/local-qwen-runs"]
    assert (unit / "runs/20261219-bench-cap/script_01.py").is_file()
    # and when he moves it into the area himself, it is the same unit
    (ws / "models").mkdir(exist_ok=True)
    (ws / "local_qwen_runs").rename(ws / "models/local-qwen-runs")
    report = lab.sweep(members=["hu"])["members"]["hu"]
    assert "offered" not in report and report["differs_from_common"] == [] and list(report["filed"]) == ["wrapper.py"]
    assert (lab.MIRRORS / "hu/models/local-qwen-runs/README.md").is_file()     # the hub's page stays until he writes one


def test_a_unit_the_common_tree_cannot_be_made_level_with_is_not_asked_for_every_ten_minutes(lab, hub, ws):
    """He deletes an old run to save space; the lab keeps what was shared. Nothing loops, and his next run goes in."""
    old = _his_runs(ws)
    assert lab.sweep(members=["hu"])["members"]["hu"]["taken_in"] is True
    unit = hub / "api/other/local-qwen-runs"
    shutil.rmtree(ws / "local_qwen_runs/runs/20261217-bench-zero")
    write(ws, "local_qwen_runs/runs/20261218-bench-lift/script_01.py", "print('the next run')\n")
    os.utime(ws / "local_qwen_runs/runs/20261218-bench-lift/script_01.py", (old, old))
    assert lab.sweep(members=["hu"])["members"]["hu"]["offered"] == ["other/local-qwen-runs"]
    assert (unit / "runs/20261217-bench-zero/script_01.py").is_file() and (unit / "runs/20261218-bench-lift/script_01.py").is_file()
    requests = len(lab._all())
    for _ in range(3):
        report = lab.sweep(members=["hu"])["members"]["hu"]
        assert "offered" not in report and report["differs_from_common"] == []
    assert len(lab._all()) == requests
    write(ws, "local_qwen_runs/runs/20261219-bench-cap/script_01.py", "print('and the one after')\n")
    os.utime(ws / "local_qwen_runs/runs/20261219-bench-cap/script_01.py", (old, old))
    assert lab.sweep(members=["hu"])["members"]["hu"]["offered"] == ["other/local-qwen-runs"]
    assert (unit / "runs/20261219-bench-cap/script_01.py").is_file()


def test_a_line_that_hides_the_labs_code_from_git_is_taken_out_and_one_on_a_folder_of_runs_is_said(hub, ws):
    write(ws, "grasp/pinch/run.py", "x = 1\n")
    write(ws, "my_runs/r.json", "{}")
    (ws / ".git/info/exclude").write_text("AGENTS.md\n/proven/\n/.codex/hooks.json\n__pycache__/\n*.npy\n"
                                          "grasp/pinch/\n/my_runs\n# models/\n")
    (ws / ".gitignore").write_text("__pycache__/\n*.pyc\ncap/\n")
    assert sorted(l for ls in commontree.hidden_from_git(ws, hub).values() for l in ls) == ["/my_runs", "cap/", "grasp/pinch/"]
    assert sorted(commontree.unhide(ws, hub)) == ["cap/", "grasp/pinch/"]
    assert (ws / ".git/info/exclude").read_text() == ("AGENTS.md\n/proven/\n/.codex/hooks.json\n__pycache__/\n*.npy\n"
                                                      "/my_runs\n# models/\n")
    assert (ws / ".gitignore").read_text() == "__pycache__/\n*.pyc\n"
    assert list(commontree.hidden_from_git(ws, hub).values()) == [["/my_runs"]] and commontree.unhide(ws, hub) == []


def test_the_copy_follows_no_link_out_of_the_workspace(lab, hub, ws, tmp_path):
    write(tmp_path, "home/hu/private/diary.py", "not the lab's\n")
    write(ws, "grasp/pinch/run.py", "x = 1\n")
    (ws / "grasp/pinch/elsewhere").symlink_to(tmp_path / "home/hu/private", target_is_directory=True)
    (ws / "grasp/pinch/one.py").symlink_to(tmp_path / "home/hu/private/diary.py")
    lab.sweep(members=["hu"], now_s=time.time() + 7200)
    copied = sorted(p.name for p in (lab.MIRRORS / "hu/grasp/pinch").rglob("*"))
    assert copied == ["run.py"] and not list((hub / "api/grasp/pinch").rglob("diary.py"))


# No arm for work kept where the hub cannot reach it ----------------------------------------------------------------

def _as_member(monkeypatch, ws):
    from hub import workspace
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: ws)
    return dict(uid=os.getuid(), owner_uid=-1)


def test_a_tests_own_table_of_leases_is_not_asked(ws, monkeypatch, tmp_path):
    who = _as_member(monkeypatch, ws)
    assert leases.shared_form(program="", **who)["reason"] == "not_shared"
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    assert leases.shared_form(program="", **who) is None


def test_an_arm_is_lent_to_a_program_kept_anywhere_in_the_workspace_or_to_the_hubs_own(ws, monkeypatch):
    who = _as_member(monkeypatch, ws)
    write(ws, "grasp/pinch/run.py", "x = 1\n")
    write(ws, "wrapper.py", "x = 1\n")                                  # in no unit: the hub files it, so it is shared
    write(ws, "local_qwen_runs/results.jsonl", "{}\n")                  # and so is a folder in no area
    assert leases.shared_form(program=str(ws / "grasp/pinch/run.py"), **who) is None
    assert leases.shared_form(program=str(ws / "wrapper.py"), **who) is None
    assert leases.shared_form(program=str(leases.ROOT / "hub" / "mcp_server.py"), **who) is None
    assert leases.shared_form(program=str(leases.ROOT / "benchmark" / "run.py"),
                              writes=[leases.ROOT / "state/benchmark/results.jsonl"], **who) is None


def test_no_arm_for_a_program_typed_inline_or_kept_outside_the_workspace(ws, monkeypatch, tmp_path):
    who = _as_member(monkeypatch, ws)
    write(ws, ".cache/x.py", "x = 1\n")                                 # a hidden folder is not where work is kept
    for program, said in (("", "inline"), (str(tmp_path / "x.py"), "x.py"), (str(ws / ".cache/x.py"), ".cache/x.py")):
        refused = leases.shared_form(program=program, **who)
        assert refused["reason"] == "not_shared" and said in refused["message"]
        assert f"anywhere under {ws}" in refused["message"]


def test_the_hubs_bench_started_from_a_file_of_the_workspace_is_lent_the_arm(ws, monkeypatch):
    """`pytest models/x/test_live.py`, or a runner of his own that calls the hub: the program on top is not his
    file, the code that asked is."""
    import importlib.util
    who = _as_member(monkeypatch, ws)
    write(ws, "models/bench/start.py", "def ask(leases, **who):\n    return leases.shared_form(**who)\n")
    spec = importlib.util.spec_from_file_location("start_in_ws", ws / "models/bench/start.py")
    start = importlib.util.module_from_spec(spec); spec.loader.exec_module(start)
    assert start.ask(leases, **who) is None
    assert leases.shared_form(**who)["reason"] == "not_shared"          # asked from here: pytest, and no file of his
    inline = {}
    exec(compile("def ask(leases, **who):\n    return leases.shared_form(**who)\n", "<string>", "exec"), inline)
    cwd = os.getcwd()
    try:
        os.chdir(ws)                                                    # typed inline while standing in the workspace
        assert inline["ask"](leases, **who)["reason"] == "not_shared"
    finally:
        os.chdir(cwd)


def test_no_run_whose_records_were_pointed_outside_the_hub_and_the_workspace(ws, monkeypatch, tmp_path):
    who = _as_member(monkeypatch, ws)
    program = str(leases.ROOT / "benchmark" / "run.py")
    refused = leases.shared_form(program=program, writes=[tmp_path / "my_runs"], **who)
    assert refused["writes_outside"] == [str(tmp_path / "my_runs")] and "my_runs" in refused["message"]
    assert refused["program"] == ""
    assert leases.shared_form(program=program, writes=[ws / "local_qwen_runs/runs"], **who) is None


def test_the_operators_account_is_not_asked_and_a_fault_in_the_check_lends_the_arm(ws, monkeypatch):
    assert leases.shared_form(program="") is None                       # the hub's owner runs this test
    from hub import workspace
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: 1 / 0)
    assert leases.shared_form(program="", uid=os.getuid(), owner_uid=-1) is None


def test_a_refused_acquire_takes_nothing_and_is_written_down(tmp_path, monkeypatch):
    monkeypatch.setattr(leases, "DB", tmp_path / "hub.sqlite")
    monkeypatch.setattr(leases, "shared_form", lambda **k: {
        "reason": "not_shared", "member": "member_d", "program": "/tmp/wrapper.py", "writes_outside": [],
        "message": "No arm is lent to work the lab cannot get ..."})
    with pytest.raises(leases.NotShared) as refused:
        leases.acquire("arm3", "member_d", "bench run")
    assert refused.value.info["program"] == "/tmp/wrapper.py"
    with pytest.raises(leases.NotShared):
        leases.acquire_table("left", ["arm3", "arm4"], "member_d")
    conn = leases.connect()
    assert leases.active(conn, "arm3") is None
    events = [tuple(r) for r in conn.execute("SELECT arm, kind, holder, detail FROM events")]
    conn.close()
    assert ("arm3", "refused", "member_d", "not shared: /tmp/wrapper.py") in events
    assert leases.who_used(0.0, time.time() + 10) == []                 # a refusal is not a holding
