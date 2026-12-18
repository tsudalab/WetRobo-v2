"""An inline program is the hook's business only when it moves an arm; a program of some length that does is to be a
script in the workspace (operator, 2026-12-02). Claude Code gets the hook in a member's workspace too."""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hub import dup_hook, hooks, workspace  # noqa: E402

READ = """import numpy as np
from hub import motion, vision
arm = motion.Arm("arm4")
print(np.degrees(arm.q()).round(1), arm.gripper(), arm.torque())
frame = vision.snapshot("side")
stage = arm.plan_path([arm.ee()], tool_axes=[arm.tool_axis()])
for k in range(20):
    print(k, arm.ee())
print(frame.rgb.shape)
print(stage)
"""
SHORT = """from hub import motion
arm = motion.Arm("arm3")
arm.grip(1.0)
arm.to_zero(duration_s=6.0)
"""
LONG = """import json, time
import numpy as np
from hub import motion
arm = motion.Arm("arm4")
# pull the cap away along the tube's axis in small steps
cap, axis = np.array([0.2, -0.2, 1.0]), np.array([0.4, -0.6, 0.7])
q6 = arm.q()[5]
for back in (0.004, 0.008, 0.014):
    stage = arm.plan_path([cap - back * axis], tool_axes=[axis])["stages"][0]
    q = np.asarray(stage["q"], float)
    q[5] = q6
    arm.move_joints_to(q, duration_s=2.0)
    time.sleep(0.6)
    print(back, arm.gripper())
"""


def bash(source):
    return {"command": f"cd /somewhere; python3 - <<'EOF' 2>&1 | tail\n{source}EOF\n"}


def test_every_way_of_typing_python_into_the_shell_is_seen():
    for command in ("python3 - <<'EOF'\nx = 1\nEOF", "/opt/env/bin/python <<PY\nx = 1\nPY", "timeout 9 python3 -u - <<EOF\nx = 1\nEOF",
                    'python3 -c "x = 1"'):
        assert dup_hook.inline_programs(command) == ["x = 1"], command
    assert dup_hook.inline_programs("python3 scripts/turn.py --arm arm1") == []


def test_reading_is_not_this_hooks_business_however_long():
    assert dup_hook.motion_calls(READ) == []
    assert dup_hook.decide(dup_hook.INLINE, READ, "nobody") is None


def test_a_short_move_goes_through():
    verdict = dup_hook.decide(dup_hook.INLINE, SHORT, "nobody")
    assert verdict["decision"] == "allow" and verdict["moves"] == ["grip", "to_zero"]


def test_a_program_that_moves_an_arm_is_to_be_a_script():
    verdict = dup_hook.decide(dup_hook.INLINE, LONG, "nobody")
    assert verdict["decision"] == "deny" and verdict["moves"] == ["move_joints_to"]
    assert "write it as a script" in verdict["message"] and "find_api" in verdict["message"] and "is not stopped" in verdict["message"]



def test_the_servers_and_the_makers_calls_count_as_moving():
    assert dup_hook.motion_calls("rpc.set_right_joint_target(q, gripper_target=None)") == ["set_right_joint_target"]
    assert dup_hook.motion_calls("p.GripperCtrl(gripper_angle=0, gripper_effort=4000)") == ["GripperCtrl"]
    assert dup_hook.motion_calls("x = rpc.get_right_joint_positions(); y = arm.gripper()") == []


def test_every_public_method_of_the_arm_is_on_one_side():
    tree = ast.parse((ROOT / "hub" / "motion.py").read_text())
    arm = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Arm")
    public = {n.name for n in arm.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}
    assert not set(dup_hook.ARM_MOVES) & set(dup_hook.ARM_READS)
    unclassified = public - set(dup_hook.ARM_MOVES) - set(dup_hook.ARM_READS)
    assert not unclassified, f"say in hub/dup_hook.py whether these move the arm or only read: {sorted(unclassified)}"


def test_the_hook_reads_only_an_inline_program_from_a_bash_call():
    found = dup_hook.new_code("Bash", bash(LONG))
    assert [path for path, _ in found] == [dup_hook.INLINE] and "move_joints_to" in found[0][1]


def test_claude_code_gets_the_hook_beside_what_the_member_has(tmp_path):
    local = tmp_path / ".claude" / "settings.local.json"
    local.parent.mkdir()
    local.write_text(json.dumps({"permissions": {"allow": ["Bash(ls:*)"]},
                                 "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "mine"}]}]}}))
    workspace.write_claude_hooks(tmp_path, "ada")
    workspace.write_claude_hooks(tmp_path, "ada")                    # at every login: still one entry
    settings = json.loads(local.read_text())
    assert settings["permissions"] == {"allow": ["Bash(ls:*)"]}
    ours = [h for h in settings["hooks"]["PreToolUse"] if hooks.MARK in json.dumps(h)]
    assert len(ours) == 1 and ours[0]["matcher"] == "Write|Bash" and ours[0]["hooks"][0]["command"].endswith("dup_hook.py ada")
    assert len(settings["hooks"]["PreToolUse"]) == 2


def test_the_operators_own_workspace_is_left_without_it():
    source = (ROOT / "hub" / "workspace.py").read_text()
    assert "if own_account(member):" in source and "write_claude_hooks(path, member)" in source
