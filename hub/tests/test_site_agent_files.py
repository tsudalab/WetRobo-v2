"""What a new bench's agents are told: hooks that act outside a hub workspace, and the
skills marked that need calls this bench's arm does not have."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import workspace  # noqa: E402


def test_hooks_carry_the_member_so_they_act_in_the_kit(tmp_path):
    hooks = workspace.write_codex_hooks(tmp_path, "operator")
    spec = json.loads(hooks.read_text())
    cmds = [h["command"] for h in spec["hooks"]["PreToolUse"][0]["hooks"]]
    assert all(c.endswith(" operator") for c in cmds) and any("dup_hook.py" in c for c in cmds)
    plain = json.loads(workspace.write_codex_hooks(tmp_path).read_text())
    assert all(not h["command"].endswith(" operator") for h in plain["hooks"]["PreToolUse"][0]["hooks"])


def test_skill_gaps_named_only_on_an_so101_bench(tmp_path, monkeypatch):
    from hub import registry
    skill = tmp_path / "skills" / "grasp-from-above"
    (skill / "scripts").mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\ndescription: grasp from above\n---\n")
    (skill / "scripts" / "run.py").write_text("arm.descend_until_contact(0.03)\narm.plan_path([p])\narm.point_tool(axis)\n")
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "driver": "piper"}])
    assert workspace.skill_gaps(skill) == []
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "driver": "so101"}])
    assert workspace.skill_gaps(skill) == ["plan_path", "point_tool"]      # descend_until_contact now exists
    text = workspace.skills_markdown(tmp_path)
    assert "grasp-from-above" in text and "plan_path, point_tool" in text and "does not have" in text
