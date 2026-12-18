"""A paper lives in its author's ~/papers/, never in api/ (operator, 2026-12-02): options for writing, a hard line
around the shared tree."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hub import areas, commontree, dup_hook, paper, strays, workspace  # noqa: E402


def test_paper_material_is_recognised_by_folder_and_kind():
    for p in ("paper/fig1.py", "grasp/x/manuscript/intro.md", "thesis/ch2.md", "x/main.tex", "refs.bib", "talk.pptx",
              "draft_v2.md", "paper_notes.md", "x/overleaf/figure.py"):
        assert paper.is_paper_material(p), p
    for p in ("scripts/grasp.py", "SKILL.md", "docs/usage.md", "tests/test_x.py", "figures_for_sop.png", "datasheet.pdf",
              "METHOD.md", "drafting_tool.py"):
        assert not paper.is_paper_material(p), p


def test_paper_material_never_travels_into_the_common_tree():
    files = {"SKILL.md": "a", "scripts/run.py": "b", "paper/make_fig.py": "c", "paper/draft.md": "d",
             "main.tex": "e", "refs.bib": "f", "manuscript_notes.md": "g"}
    kept = commontree.working(files, ROOT)
    assert set(kept) == {"SKILL.md", "scripts/run.py"}


def test_no_area_can_be_named_for_a_paper():
    for name in ("paper", "papers", "manuscript", "thesis", "drafts", "writing"):
        reason = areas.why_not(name, ROOT)
        assert reason and "~/papers" in reason, name


def test_the_hook_leaves_papers_alone_and_sends_paper_material_there(tmp_path, monkeypatch):
    home, work = tmp_path / "home", tmp_path / "home" / "wetrobo"
    (work / "grasp").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(workspace, "workspace_dir", lambda member: work)
    assert dup_hook.placement(str(home / "papers" / "p1" / "figures" / "fig1.py"), "ada", str(work)) is None
    sent = dup_hook.placement(str(work / "grasp" / "paper" / "fig1.py"), "ada", str(work))
    assert sent["decision"] == "deny" and "~/papers" in sent["message"]
    elsewhere = dup_hook.placement("/home/nobody-here/scratch/x.py", "ada", str(work))   # not under /tmp
    assert elsewhere["decision"] == "deny" and elsewhere["why"] == "outside the workspace"


def test_papers_are_not_stray_code(tmp_path):
    home = tmp_path / "home"
    (home / "papers" / "p1").mkdir(parents=True)
    (home / "papers" / "p1" / "fig.py").write_text("x = 1\n")
    (home / "loose").mkdir()
    (home / "loose" / "a.py").write_text("x = 1\n")
    found = strays.of("ada", home=home, work=home / "wetrobo")
    assert [f["path"] for f in found["files"]] == ["loose/a.py"]


def test_start_makes_the_folder_and_units_records_versions_and_people(tmp_path):
    out = paper.start("p1", home=tmp_path, member="ada")
    folder = Path(out["folder"])
    assert folder == tmp_path / "papers" / "p1" and (folder / "figures").is_dir() and (folder / "data" / "SOURCES.md").is_file()
    note = (folder / "AGENTS.md").read_text()
    assert "api/" in note and "paper.py units" in note and (folder / "CLAUDE.md").read_text() == note
    (folder / "AGENTS.md").write_text("mine\n")
    paper.start("p1", home=tmp_path, member="ada")                      # again: nothing of theirs is overwritten
    assert (folder / "AGENTS.md").read_text() == "mine\n"
    rec = paper.units(["cap/supported-cap-loop", "no/such_unit"], folder)
    assert rec["units"]["no/such_unit"]["error"]
    got = json.loads((folder / "units.json").read_text())["cap/supported-cap-loop"]
    assert len(got["commit"]) == 40 and got["date"] and "supported-cap-loop" in rec["credit_sentence"]


def test_agents_are_told_to_set_up_a_paper_themselves_and_have_the_tools():
    from hub import mcp_server
    names = {t[0] for t in mcp_server.TOOLS}
    assert {"start_paper", "paper_units"} <= names
    working = (ROOT / "hub" / "agent" / "WORKING.md").read_text()
    assert "without waiting to be asked" in working and "start_paper" in working and "never need to know the command" in working


def test_start_paper_tool_makes_the_folder_in_the_members_home(tmp_path, monkeypatch):
    from hub import mcp_server
    monkeypatch.setattr(workspace, "own_account", lambda member: tmp_path)
    out = mcp_server.tool_start_paper({"name": "p2", "agent": "ada"})
    assert out["folder"] == str(tmp_path / "papers" / "p2") and "tell_the_person" in out
    refused = mcp_server.tool_paper_units({"folder": str(tmp_path / "elsewhere"), "units": ["cap/supported-cap-loop"], "agent": "ada"})
    assert refused["recorded"] is False
