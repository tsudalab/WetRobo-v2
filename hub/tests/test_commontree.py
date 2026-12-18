"""The common tree (api/) and everyone's working copy of it (operator, firstbench, 2026-12-01): a workspace starts
as a copy, the common tree's news come in at login, a member's finished units go out at release, and nothing
is overwritten when both sides changed."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import commontree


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
    write(hub, "api/AREAS.json", '{"grasp": "", "cap": "", "move": ""}')
    write(hub, "api/grasp/grasp-from-above/SKILL.md", "---\nname: grasp-from-above\n---\nv1\n")
    write(hub, "api/grasp/grasp-from-above/scripts/top.py", "print('top v1')\n")
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v1')\n")
    write(hub, "api/cap/cap_rotation/test_turn.py", "def test_turn(): pass\n")
    write(hub, "api/cap/cap_rotation/method.json", "{}")                       # a record beside the code ...
    write(hub, "api/cap/cap_rotation/code/turn_as_recorded.py", "old\n")       # ... whose snapshot stays in the hub
    write(hub, "api/move/guarded_tool_roll/method.json", "{}")                 # only a record
    write(hub, "api/move/guarded_tool_roll/METHOD.md", "# r\n")
    write(hub, "api/tasks/zero_and_lift.json", "{}")
    write(hub, "hub/x.py", "")
    git(hub, "init", "-q"); git(hub, "add", "-A"); git(hub, "commit", "-qm", "hub")
    return hub


@pytest.fixture
def ws(tmp_path, hub):
    ws = tmp_path / "home" / "hu" / "wetrobo"
    commontree.seed(ws, hub)
    git(ws, "init", "-q"); git(ws, "add", "-A"); git(ws, "commit", "-qm", "seed")
    return ws


def commit(repo, message="change"):
    git(repo, "add", "-A"); git(repo, "commit", "-qm", message)


def test_a_new_workspace_is_a_copy_of_the_common_tree_without_records_snapshots(ws):
    assert (ws / "grasp/grasp-from-above/SKILL.md").read_text().endswith("v1\n")
    assert (ws / "cap/cap_rotation/turn.py").is_file() and (ws / "cap/cap_rotation/method.json").is_file()
    assert not (ws / "cap/cap_rotation/code").exists()               # the record's snapshot is read in the hub
    assert not (ws / "move/guarded_tool_roll").exists()              # a unit that is only a record
    assert (ws / "tasks/zero_and_lift.json").is_file() and (ws / "AREAS.json").is_file()
    assert not (ws / "api").exists() and not (ws / "hub").exists()   # the workspace's root is the api tree


def test_what_changed_in_the_common_tree_comes_in_at_login(hub, ws):
    write(hub, "api/grasp/grasp-from-above/scripts/top.py", "print('top v2')\n")
    write(hub, "api/move/point-tool-down/SKILL.md", "new skill\n")
    commit(hub)
    report = commontree.update(ws, hub)
    assert report == {"new": ["move/point-tool-down"], "updated": ["grasp/grasp-from-above"]}
    assert "v2" in (ws / "grasp/grasp-from-above/scripts/top.py").read_text()
    assert (ws / "move/point-tool-down/SKILL.md").is_file()
    assert git(ws, "status", "--porcelain").strip() == ""            # committed in the member's repository
    assert commontree.update(ws, hub) == {}                          # nothing more to bring


def test_a_members_own_change_is_never_overwritten(hub, ws):
    write(ws, "cap/cap_rotation/turn.py", "print('turn, hu is working on it')\n")
    commit(ws)
    write(hub, "api/grasp/grasp-from-above/SKILL.md", "v2\n")
    commit(hub)
    assert commontree.update(ws, hub) == {"updated": ["grasp/grasp-from-above"], "kept_yours": ["cap/cap_rotation"]}
    assert "hu is working" in (ws / "cap/cap_rotation/turn.py").read_text()
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v2, by someone else')\n")       # now both moved
    commit(hub)
    assert commontree.update(ws, hub) == {"differs_from_common": ["cap/cap_rotation"]}
    assert "hu is working" in (ws / "cap/cap_rotation/turn.py").read_text()


def test_a_unit_being_edited_right_now_is_left_alone(hub, ws):
    write(ws, "grasp/grasp-from-above/scripts/top.py", "half written")                      # not committed
    write(hub, "api/grasp/grasp-from-above/scripts/top.py", "print('top v2')\n")
    commit(hub)
    assert commontree.update(ws, hub) == {"kept_yours": ["grasp/grasp-from-above"]}
    assert (ws / "grasp/grasp-from-above/scripts/top.py").read_text() == "half written"


def test_release_offers_what_is_finished_and_names_what_is_not(hub, ws):
    write(ws, "cap/cap_rotation/turn.py", "print('turn, improved')\n")                       # has tests: goes
    write(ws, "grasp/new-pinch/SKILL.md", "how to pinch\n")                                  # new, with a SKILL.md: goes
    write(ws, "grasp/scratch_check/look.py", "print(1)\n")                                   # no SKILL.md, no test: stays
    commit(ws)
    out = commontree.changed_units(ws, hub)
    assert set(out["offer"]) == {"cap/cap_rotation", "grasp/new-pinch"} and out["offer"]["grasp/new-pinch"] == ""
    assert out["not_ready"] == ["grasp/scratch_check"] and out["conflicts"] == []
    assert commontree.still_base("cap/cap_rotation", out["offer"]["cap/cap_rotation"], hub)
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn, changed by someone else meanwhile')\n")
    commit(hub)
    assert not commontree.still_base("cap/cap_rotation", out["offer"]["cap/cap_rotation"], hub)
    assert commontree.changed_units(ws, hub)["conflicts"] == ["cap/cap_rotation"]


def test_a_workspace_of_the_old_layout_moves_over_what_it_never_changed(tmp_path, hub):
    ws = tmp_path / "home" / "member_x" / "wetrobo"
    write(ws, "skills/grasp-from-above/SKILL.md", "---\nname: grasp-from-above\n---\nv1\n")   # as seeded before
    write(ws, "skills/grasp-from-above/scripts/top.py", "print('top v1')\n")
    write(ws, "experiments/cap_rotation/turn.py", "print('turn v1')\n")
    git(ws, "init", "-q"); commit(ws, "Start from the hub's shared skills")
    write(ws, "experiments/cap_rotation/turn.py", "print('turn, member_x changed it')\n")
    write(ws, "experiments/my_new_thing/a.py", "print(1)\n")
    commit(ws)
    report = commontree.update(ws, hub)
    assert report["moved_from_old_layout"] == ["skills/grasp-from-above"]
    assert not (ws / "skills").exists() and (ws / "grasp/grasp-from-above/SKILL.md").is_file()
    assert "member_x changed it" in (ws / "experiments/cap_rotation/turn.py").read_text()        # theirs stays in place
    assert (ws / "experiments/my_new_thing/a.py").is_file() and (ws / "cap/cap_rotation/turn.py").is_file()


# The whole loop through promotion: hu releases, the hub takes it in, member_x gets it at the next login ----------------

def test_a_release_reaches_the_common_tree_and_the_next_persons_workspace(tmp_path, hub, ws, monkeypatch):
    from hub import promote, workspace
    member_x = tmp_path / "home" / "member_x" / "wetrobo"
    commontree.seed(member_x, hub)
    git(member_x, "init", "-q"); commit(member_x, "seed")
    homes = {"hu": ws, "member_x": member_x}
    monkeypatch.setattr(promote, "ROOT", hub)
    monkeypatch.setattr(promote, "SHARED", hub / "api")
    monkeypatch.setattr(promote, "REQUESTS", tmp_path / "requests")
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: homes[member])
    monkeypatch.setattr(commontree, "ROOT", hub)
    from hub import notes
    monkeypatch.setattr(notes, "post", lambda *a, **k: None)

    write(ws, "cap/cap_rotation/turn.py", "print('turn, improved by hu')\n")
    write(ws, "grasp/new-pinch/SKILL.md", "how to pinch\n")
    write(ws, "grasp/scratch_check/look.py", "print(1)\n")
    commit(ws, "hu: work")
    out = promote.offer_changed("hu")
    assert out["offered"] == ["cap/cap_rotation", "grasp/new-pinch"] and out["taken_in"] is True
    assert out["kept_in_your_workspace"] == 1
    assert "improved by hu" in (hub / "api/cap/cap_rotation/turn.py").read_text()
    assert (hub / "api/grasp/new-pinch/SKILL.md").is_file() and not (hub / "api/grasp/scratch_check").exists()
    assert "Promote from hu" in git(hub, "log", "-1", "--format=%s")
    assert (hub / "api/cap/cap_rotation/code/turn_as_recorded.py").is_file()       # the record's snapshot is untouched

    assert commontree.update(member_x, hub) == {"new": ["grasp/new-pinch"], "updated": ["cap/cap_rotation"]}
    assert "improved by hu" in (member_x / "cap/cap_rotation/turn.py").read_text()
    assert promote.offer_changed("hu") == {"offered": [], "differs_from_common": [], "kept_in_your_workspace": 1}


def test_an_offer_does_not_overwrite_what_someone_else_shared_meanwhile(tmp_path, hub, ws, monkeypatch):
    from hub import promote, workspace, notes
    monkeypatch.setattr(promote, "ROOT", hub)
    monkeypatch.setattr(promote, "SHARED", hub / "api")
    monkeypatch.setattr(promote, "REQUESTS", tmp_path / "requests")
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: ws)
    monkeypatch.setattr(commontree, "ROOT", hub)
    monkeypatch.setattr(notes, "post", lambda *a, **k: None)
    write(ws, "cap/cap_rotation/turn.py", "print('hu')\n")
    commit(ws)
    found = commontree.changed_units(ws, hub)
    rid = None
    monkeypatch.setattr(promote, "approve", lambda *a, **k: (_ for _ in ()).throw(PermissionError("member cannot write")))
    out = promote.request("hu", sorted(found["offer"]), "at release", base=found["offer"])     # recorded, pending
    assert out["taken_in"] is False
    monkeypatch.undo(); monkeypatch.setattr(promote, "ROOT", hub); monkeypatch.setattr(promote, "SHARED", hub / "api")
    monkeypatch.setattr(promote, "REQUESTS", tmp_path / "requests"); monkeypatch.setattr(commontree, "ROOT", hub)
    monkeypatch.setattr(notes, "post", lambda *a, **k: None)
    write(hub, "api/cap/cap_rotation/turn.py", "print('someone else, first')\n")
    commit(hub)
    result = promote.approve(out["id"], "hub (automatic)")
    assert result["left_out_changed_meanwhile"] == ["cap/cap_rotation"]
    assert "someone else, first" in (hub / "api/cap/cap_rotation/turn.py").read_text()


# --- working material: code travels, run records stay where they were written (2026-12-02) ----------------------

def test_working_material_is_code_and_what_the_code_names(hub):
    write(hub, "api/cap/cap_rotation/run11/report.json", "{}")                 # a run: results, no code
    write(hub, "api/cap/cap_rotation/run11/arm.log", "...")
    write(hub, "api/cap/cap_rotation/fixtures/points.json", "{}")              # no code inside, but a test reads it
    write(hub, "api/cap/cap_rotation/test_turn.py", "import json\nP = 'fixtures/points.json'\ndef test_turn(): pass\n")
    write(hub, "api/cap/cap_rotation/roll_api/roll.py", "x = 1\n")             # a package of the unit
    write(hub, "api/cap/cap_rotation/roll_api/table.json", "{}")
    write(hub, "api/cap/cap_rotation/plan_1532.json", "{}"); write(hub, "api/cap/cap_rotation/last.stdout", "...")
    write(hub, "api/cap/cap_rotation/limits.json", "{}")                       # a table the script loads
    write(hub, "api/cap/cap_rotation/turn.py", "import json\nL = json.load(open('limits.json'))\n")
    write(hub, "api/cap/cap_rotation/trial07/report.json", "{}")               # a run with a note in it: still a run
    write(hub, "api/cap/cap_rotation/trial07/NOTE.md", "it slipped\n")
    write(hub, "api/cap/cap_rotation/references/background.md", "why\n")       # a skill's own folder
    write(hub, "api/cap/cap_rotation/theory/derivation.md", "math\n")          # words the unit's note points into
    write(hub, "api/cap/cap_rotation/README.md", "See theory/derivation.md; trial07/ slipped.\n")
    write(hub, "api/cap/cap_rotation/run16/contact/report.json", "{}")         # a run that another unit's test reads
    write(hub, "api/grasp/grasp-from-above/scripts/test_top.py",
          "from pathlib import Path\nR = Path(__file__).parents[3]/'cap/cap_rotation/run16'/'contact/report.json'\n")
    commit(hub)
    got = set(commontree.common_units(hub)["cap/cap_rotation"])
    assert got == {"turn.py", "test_turn.py", "method.json", "limits.json", "fixtures/points.json",
                   "roll_api/roll.py", "roll_api/table.json", "references/background.md",
                   "theory/derivation.md", "README.md", "run16/contact/report.json"}


def test_a_workspace_gets_the_code_and_not_the_common_trees_run_records(tmp_path, hub):
    write(hub, "api/cap/cap_rotation/run11/report.json", "{}")
    write(hub, "api/grasp/tray_fixture/head/model.stl", "solid")               # a unit with no code is its files
    commit(hub)
    ws = tmp_path / "home" / "member_n" / "wetrobo"
    commontree.seed(ws, hub)
    assert (ws / "cap/cap_rotation/turn.py").is_file() and not (ws / "cap/cap_rotation/run11").exists()
    assert (hub / "api/cap/cap_rotation/run11/report.json").is_file()         # still read in the hub
    assert (ws / "grasp/tray_fixture/head/model.stl").is_file()


def test_a_members_run_records_are_neither_a_change_nor_shared(ws, hub, tmp_path, monkeypatch):
    from hub import notes, promote, workspace
    write(ws, "cap/cap_rotation/run_hu_01/report.json", '{"ok": true}')        # only results: nothing to share
    commit(ws)
    assert commontree.changed_units(ws, hub) == {"offer": {}, "conflicts": [], "not_ready": []}
    write(ws, "cap/cap_rotation/turn.py", "print('turn, hu made it faster')\n")
    write(ws, "cap/cap_rotation/run_hu_01/arm.log", "...")
    commit(ws)
    found = commontree.changed_units(ws, hub)
    assert set(found["offer"]) == {"cap/cap_rotation"}
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: ws)
    monkeypatch.setattr(promote, "ROOT", hub); monkeypatch.setattr(promote, "SHARED", hub / "api")
    monkeypatch.setattr(promote, "REQUESTS", tmp_path / "requests"); monkeypatch.setattr(commontree, "ROOT", hub)
    monkeypatch.setattr(notes, "post", lambda *a, **k: None)
    out = promote.request("hu", sorted(found["offer"]), "at release", base=found["offer"])
    assert out["taken_in"] is True
    assert "hu made it faster" in (hub / "api/cap/cap_rotation/turn.py").read_text()
    assert not (hub / "api/cap/cap_rotation/run_hu_01").exists()               # the run stayed with hu
    assert commontree.changed_units(ws, hub)["offer"] == {}                    # level again


def test_an_update_replaces_the_common_files_and_leaves_the_members_own(ws, hub):
    write(ws, "cap/cap_rotation/run_hu_01/report.json", '{"ok": true}')        # committed results
    commit(ws)
    write(ws, ".gitignore", "*.npy\n"); commit(ws)
    write(ws, "cap/cap_rotation/run_hu_01/depth.npy", "heavy")                 # ignored by git: invisible to it
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v2')\n")
    (hub / "api/cap/cap_rotation/test_turn.py").unlink()                        # the common tree dropped a file
    write(hub, "api/cap/cap_rotation/check.py", "print('new')\n")
    commit(hub)
    report = commontree.update(ws, hub)
    assert report["updated"] == ["cap/cap_rotation"]
    assert (ws / "cap/cap_rotation/turn.py").read_text() == "print('turn v2')\n"
    assert (ws / "cap/cap_rotation/check.py").is_file() and not (ws / "cap/cap_rotation/test_turn.py").exists()
    assert (ws / "cap/cap_rotation/run_hu_01/report.json").is_file()           # theirs: still there
    assert (ws / "cap/cap_rotation/run_hu_01/depth.npy").read_text() == "heavy"


def test_running_the_code_is_not_working_on_it(ws, hub):
    """2026-12-02, on a copy of a member's workspace: after its tests had run once, 42 units were "being worked
    on" — each had a __pycache__ — and no update reached them."""
    write(ws, "cap/cap_rotation/__pycache__/turn.cpython-310.pyc", "bytes")
    write(ws, "grasp/grasp-from-above/scripts/__pycache__/top.cpython-310.pyc", "bytes")
    write(ws, "cap/cap_rotation/.pytest_cache/v/cache/lastfailed", "{}")
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v2')\n")
    commit(hub)
    report = commontree.update(ws, hub)
    assert report == {"updated": ["cap/cap_rotation"]}
    assert "__pycache__/" in (ws / ".gitignore").read_text()
    assert git(ws, "status", "--porcelain") == ""                              # and git reports nothing to commit
    git(ws, "add", "-A", "-f"); git(ws, "commit", "-qm", "an agent committed everything, cache and all")
    assert commontree.changed_units(ws, hub) == {"offer": {}, "conflicts": [], "not_ready": []}


def test_a_member_who_is_only_behind_has_nothing_to_offer_and_no_conflict(hub, ws):
    """2026-12-15: a member who had never committed a line of their own - every commit in their workspace was
    the hub's "From the common tree" - was reported with seven conflicts, because the common tree had moved on
    since their last login and "untouched here, moved there" fell through to the conflicts. That is BEHIND,
    and update() brings it level at the next login; a release has nothing of theirs to send."""
    write(hub, "api/cap/cap_rotation/turn.py", "print('turn v2, by someone else')\n")       # only common moved
    commit(hub)
    assert commontree.changed_units(ws, hub) == {"offer": {}, "conflicts": [], "not_ready": []}
    assert commontree.update(ws, hub) == {"updated": ["cap/cap_rotation"]}                 # and update levels it
