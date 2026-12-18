"""Everything a member builds is shared, and stays theirs (operator, firstbench, 2026-12-02).

Three things that go together: where a new file may go (the workspace, in one of the lab's areas — a new folder
inside an area is free), who is credited for a unit (the repository's history) and who is writing it up (a claim
everyone sees), and the look at code kept outside the workspaces."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import apitree, commontree, credits, dup_hook, strays, workspace


def git(cwd, *args, who="t"):
    return subprocess.run(["git", "-c", f"user.name={who}", "-c", f"user.email={who}@localhost", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout


def write(root, rel, text="x\n"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    ws = tmp_path / "home" / "hu" / "wetrobo"
    write(ws, "grasp/existing_pinch/pinch.py")
    write(ws, "robot/arm/driver.py")                                 # a kit's own folder, there already
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: ws)
    monkeypatch.setattr(dup_hook, "THROWAWAY", ("/tmp/throwaway/",))      # pytest's own folders are under /tmp
    return ws


# --- where a new file goes ---------------------------------------------------------------------------------------

def test_a_file_outside_the_workspace_is_sent_to_the_workspace(ws, tmp_path):
    out = dup_hook.placement(str(tmp_path / "home" / "hu" / "private_stuff" / "x.py"), "hu")
    assert out["decision"] == "deny" and out["why"] == "outside the workspace"
    assert "credited" in out["message"] and "grasp" in out["message"]


def test_a_new_top_level_folder_is_asked_to_be_an_area_and_nobody_needs_to_be_asked(ws):
    out = dup_hook.placement(str(ws / "mystuff" / "thing" / "a.py"), "hu")
    assert out["decision"] == "deny" and out["why"] == "new top-level folder"
    assert "new_area" in out["message"] and "no one needs to be asked" in out["message"]


def test_an_agent_opens_an_area_with_one_sentence(ws, tmp_path, monkeypatch):
    """Operator, 2026-12-02: a fixed list of areas with other/ for the rest was "a bad move"."""
    from hub import areas
    hub = tmp_path / "hub"
    write(hub, "api/AREAS.json", json.dumps({"grasp": "grasping, and the checks before closing", "carry": "carrying, placing and releasing",
                                             "other": "what fits none of the above yet"}))
    write(hub, "api/grasp/a/SKILL.md"); write(hub, ".gitignore", "state/\nscratch/\n")
    git(hub, "init", "-q"); git(hub, "add", "-A"); git(hub, "commit", "-qm", "hub")
    monkeypatch.setattr(areas, "REQUESTS", tmp_path / "state" / "area_requests")
    monkeypatch.setattr(apitree, "API", hub / "api")
    monkeypatch.setattr(apitree, "areas", lambda root=None, _real=apitree.areas: _real(root or hub / "api"))
    # a name that cannot work is said so, with the reason
    assert "one lower-case word" in areas.request("Liquid Handling", "pipetting and dispensing liquids", "hu", hub=hub)["note"]
    assert "already means something else" in areas.request("robot", "the robot's own things, whatever they are", "hu", hub=hub)["note"]
    assert "git ignores" in areas.request("scratch", "throwaway trials of anything at all", "hu", hub=hub)["note"]
    # something an existing area seems to cover: told once, created on the second call
    first = areas.request("holding", "grasping a vessel and the checks before closing on it", "hu", workspace=ws, hub=hub)
    assert first["created"] is False and first["similar"][0]["area"] == "grasp" and "confirm=true" in first["note"]
    assert not (ws / "holding").exists()
    # a new kind of work: created at once, no question
    out = areas.request("liquid", "pipetting, dispensing and mixing liquids", "hu", workspace=ws, hub=hub)
    assert out["created"] is True and out["in_common_tree"] is True
    assert json.loads((ws / "AREAS.json").read_text())["liquid"].startswith("pipetting") and (ws / "liquid").is_dir()
    assert dup_hook.placement(str(ws / "liquid" / "pipette_once" / "a.py"), "hu") is None       # the hook lets it in
    listed = json.loads((hub / "api/AREAS.json").read_text())
    assert list(listed)[-2:] == ["liquid", "other"] and (hub / "api/liquid/README.md").is_file()
    assert "New area liquid/" in git(hub, "log", "-1", "--format=%s%n%an") and "hu" in git(hub, "log", "-1", "--format=%an")
    assert [r["name"] for r in areas.opened_since(0)] == ["liquid"]
    second = areas.request("holding", "grasping a vessel and the checks before closing on it", "hu", True, ws, hub)
    assert second["created"] is True                                                             # the agent insisted


def test_an_area_the_member_opened_is_shared_from_and_survives_a_login(tmp_path):
    hub = tmp_path / "hub"
    write(hub, "api/AREAS.json", '{"grasp": "", "other": ""}'); write(hub, "api/grasp/a/SKILL.md")
    git(hub, "init", "-q"); git(hub, "add", "-A"); git(hub, "commit", "-qm", "hub")
    ws = tmp_path / "ws"; commontree.seed(ws, hub)
    (ws / "AREAS.json").write_text('{"grasp": "", "other": "", "liquid": "pipetting and dispensing"}')
    write(ws, "liquid/pipette-once/SKILL.md")
    git(ws, "init", "-q"); git(ws, "add", "-A"); git(ws, "commit", "-qm", "work")
    assert set(commontree.changed_units(ws, hub)["offer"]) == {"liquid/pipette-once"}
    commontree.update(ws, hub)                                       # the hub's list does not have it yet
    assert "liquid" in json.loads((ws / "AREAS.json").read_text())


def test_a_new_folder_inside_an_area_needs_no_permission(ws):
    assert dup_hook.placement(str(ws / "grasp" / "brand_new_pinch_zz" / "a.py"), "hu") is None
    assert dup_hook.new_unit(str(ws / "grasp" / "brand_new_pinch_zz" / "a.py"), "hu") == "grasp/brand_new_pinch_zz"
    assert dup_hook.new_unit(str(ws / "grasp" / "existing_pinch" / "b.py"), "hu") is None     # not new
    assert dup_hook.placement(str(ws / "other" / "odd_thing_zz" / "a.py"), "hu") is None        # other/ is an area


def test_existing_folders_temporary_files_and_the_hub_itself_are_left_alone(ws):
    assert dup_hook.placement(str(ws / "robot" / "arm" / "new.py"), "hu") is None             # the kit's folder exists
    assert dup_hook.placement("/tmp/throwaway/x.py", "hu") is None
    assert dup_hook.placement(str(dup_hook.ROOT / "hub" / "new_module_zz.py"), "hu") is None
    assert dup_hook.placement("notes.py", "hu", cwd=str(ws)) is None                           # a file at the top


def test_a_relative_path_is_read_from_the_agents_folder(ws, tmp_path):
    elsewhere = tmp_path / "home" / "hu" / "hidden"
    elsewhere.mkdir(parents=True)
    assert dup_hook.placement("x.py", "hu", cwd=str(elsewhere))["why"] == "outside the workspace"
    assert dup_hook.placement("grasp/new_zz/x.py", "hu", cwd=str(ws)) is None


def test_a_new_folder_beside_something_that_does_the_job_is_told_so(ws, monkeypatch):
    from hub import duplicates
    monkeypatch.setattr(duplicates, "look_alikes", lambda *a, **k: {"hits": [{"name": "grasp_from_above", "path": "api/grasp/grasp_from_above/top.py"}]})
    monkeypatch.setattr(duplicates, "message", lambda path, found: f"You wrote {path}; grasp_from_above already does this.")
    out = dup_hook.decide(str(ws / "grasp" / "my_top_grasp_zz" / "a.py"), "print('new')\n", "hu")
    assert out["decision"] == "deny" and out["new_unit"] == "grasp/my_top_grasp_zz"
    assert "would also start a new folder" in out["message"]
    built_on = dup_hook.decide(str(ws / "grasp" / "my_top_grasp_zz" / "a.py"), "import grasp_from_above\n", "hu")
    assert built_on["decision"] == "allow"                                                     # a composition goes through


def test_a_record_cannot_open_an_area_of_its_own(tmp_path):
    api = tmp_path / "api"
    write(api, "AREAS.json", '{"grasp": "", "other": ""}')
    assert apitree.unit_dir("new_thing", "grasp", api) == api / "grasp" / "new_thing"
    with pytest.raises(ValueError, match="not one of the lab's areas"):
        apitree.unit_dir("new_thing", "my_private_area", api)


def test_only_folders_in_the_labs_areas_are_units(tmp_path):
    hub = tmp_path / "hub"
    write(hub, "api/AREAS.json", '{"grasp": "", "other": ""}')
    write(hub, "api/grasp/a/SKILL.md")
    git(hub, "init", "-q"); git(hub, "add", "-A"); git(hub, "commit", "-qm", "hub")
    ws = tmp_path / "ws"
    commontree.seed(ws, hub)
    write(ws, "grasp/new-pinch/SKILL.md")
    write(ws, "robot/arm/SKILL.md")                                  # a kit's folder: the member's own business
    write(ws, "src/pkg/test_x.py", "def test_x(): pass\n")
    git(ws, "init", "-q"); git(ws, "add", "-A"); git(ws, "commit", "-qm", "work")
    found = commontree.changed_units(ws, hub)
    assert set(found["offer"]) == {"grasp/new-pinch"} and found["not_ready"] == []


# --- whose work it is --------------------------------------------------------------------------------------------

@pytest.fixture
def repo(tmp_path, monkeypatch):
    repo = tmp_path / "hub"
    write(repo, "api/grasp/pinch/pinch.py", "v1\n")
    git(repo, "init", "-q"); git(repo, "add", "-A")
    git(repo, "commit", "-qm", "first", "--date=2026-11-01T10:00:00", who="hu")
    write(repo, "api/grasp/pinch/pinch.py", "v2\n")
    git(repo, "commit", "-qam", "second", "--date=2026-11-05T10:00:00", who="member_x")
    write(repo, "api/grasp/pinch/pinch.py", "v3\n")
    git(repo, "commit", "-qam", "tidy", "--date=2026-11-06T10:00:00", who="hub")       # not a person
    write(repo, "api/grasp/pinch/pinch.py", "v4\n")
    git(repo, "commit", "-qam", "more", "--date=2026-11-07T10:00:00", who="labowner")
    monkeypatch.setattr(credits, "ROOT", repo)
    monkeypatch.setattr(credits, "CACHE", tmp_path / "state" / "credits.json")
    monkeypatch.setattr(credits, "CLAIMS", tmp_path / "state" / "claims.json")
    monkeypatch.setattr(credits, "SAME_PERSON", {"labowner": "labowner"})     # a lab's own: site.json "same_person"
    monkeypatch.setattr(apitree, "API", repo / "api")
    monkeypatch.setattr(apitree, "find_unit", lambda name, root=None: (repo / "api/grasp" / name) if (repo / "api/grasp" / name).is_dir() else None)
    return repo


def test_credit_is_read_from_the_history(repo):
    h = credits.history("grasp/pinch", {})
    assert h["first"] == {"by": "hu", "on": "2026-11-01"} and h["last_on"] == "2026-11-07"
    assert h["people"] == {"hu": 1, "member_x": 1, "labowner": 1}           # the hub's own commits are nobody's credit


def test_a_claim_is_shown_and_hides_nothing(repo):
    credits.CACHE.parent.mkdir(parents=True)
    credits.CACHE.write_text(json.dumps({"grasp/pinch": credits.history("grasp/pinch", {})}))
    out = credits.claim("grasp/pinch", "hu", "my thesis, chapter 3", until="2027-03-31")
    assert out["claimed"] and out["by"] == "hu" and "everyone still uses it" in out["note"]
    shown = credits.of("api/grasp/pinch/pinch.py")
    assert shown["first"]["by"] == "hu" and shown["claim"]["for"] == "my thesis, chapter 3"
    table = credits.markdown(json.loads(credits.CACHE.read_text()))
    assert "| `grasp/pinch` | hu | 2026-11-01 |" in table and "hu: my thesis, chapter 3 (until 2027-03-31)" in table
    assert credits.refresh_table() is True                           # the hub's loop writes the table members read
    assert "hu: my thesis, chapter 3" in (repo / "api/CREDITS.md").read_text() and credits.refresh_table() is False
    second = credits.claim("grasp/pinch", "member_x", "a talk")
    assert second["claimed"] is False and second["already"]["by"] == "hu" and "talk to them" in second["note"]
    assert credits.release_claim("grasp/pinch", "member_x")["released"] is False
    assert credits.release_claim("grasp/pinch", "hu")["released"] is True and credits.claims() == {}


def test_a_claim_is_on_something_the_lab_can_see(repo):
    with pytest.raises(KeyError, match="no unit"):
        credits.claim("grasp/kept_to_myself", "hu", "a paper")
    with pytest.raises(ValueError, match="what it is for"):
        credits.claim("grasp/pinch", "hu", "  ")


# --- code kept elsewhere -----------------------------------------------------------------------------------------

def test_code_outside_the_workspace_is_listed_and_the_member_is_told_where_it_goes(tmp_path, monkeypatch):
    home = tmp_path / "home" / "hu"
    work = home / "wetrobo"
    write(work, "grasp/pinch/pinch.py")                              # in the workspace: shared already
    write(home, "private/a.py"); write(home, "private/deep/b.ipynb")
    write(home, ".hidden/c.py")                                      # a hidden folder of one's own is still a folder
    write(home, "loose.sh")
    write(home, ".bashrc.py"); write(home, ".cache/pip/x.py"); write(home, "miniforge3/lib/y.py")   # tools, not code
    write(home, "notes.txt")
    found = strays.of("hu", home, work)
    assert [f["path"] for f in found["files"]] == [".hidden/c.py", "loose.sh", "private/a.py", "private/deep/b.ipynb"]
    assert found["folders"] == {".hidden": 1, ".": 1, "private": 2}
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: work)
    text = strays.note("hu", found)
    assert "4 code file(s)" in text and "not credited to you" in text and "claim_unit" in text
    assert strays.note("hu", {"files": [], "folders": {}}) == ""


def test_no_area_of_the_common_tree_is_ignored_by_git():
    """2026-12-02: `models/` in .gitignore (meant for the hub's own model weights) also matched api/models/, so a
    unit shared into that area was written to disk and never committed — and offered again at every release."""
    root = Path(__file__).resolve().parents[2]
    if not (root / ".git").exists():
        pytest.skip("not a checkout")
    for area in list(apitree.areas(root / "api")) + ["tasks", "knowledge"]:
        ignored = subprocess.run(["git", "check-ignore", "-q", f"api/{area}/some_unit/run.py"], cwd=root).returncode
        assert ignored == 1, f"api/{area}/ is ignored by git"
