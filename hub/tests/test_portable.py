"""Taking the hub to another lab: the code names no lab, and a new lab inherits nothing of the one it was copied from.

Operator, 2026-12-07: "so that nothing at all goes wrong when this is taken to another lab, put everything that
is this lab's own in one place". That place is site/ (what the lab is: site/registry/site.json, devices.json,
calibration/, site/arms/) and state/ (what the bench produced; never in git). These tests read the lab they run
in from site/ and name none themselves, so they hold at every lab.
"""
import ast
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hub import newsite  # noqa: E402

GENERIC = {"wetrobo", "archive", "offload", "login", "system", "logs", "private", "cold", "home", "http", "https",
           "localhost", "robot", "bench", "admin", "google", "master", "claude", "codex", "fable", "sonnet", "opus"}


def _words(value) -> set[str]:
    """The distinctive words in a setting's value: names of hosts, people, folders."""
    found = set()
    if isinstance(value, dict):
        for v in value.values():
            found |= _words(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            found |= _words(v)
    elif isinstance(value, str):
        found |= {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]{4,}", value)} - GENERIC
        found |= set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", value))
    return found


def lab_marks(root: Path = ROOT) -> set[str]:
    """What names this lab and no other: its own and its home's name, its hosts, channels and people, its arms'
    adapters, its cameras' identities. Read from site/; notes (free text) are not searched."""
    site = json.loads((root / "site/registry/site.json").read_text())
    marks = set()
    for key in ("name", "home_name", "relay", "digest_remote", "operator_member", "same_person", "slack_channel",
                "slack_video_channels", "monitor_url", "home_host", "home_hub_path"):
        marks |= _words(site.get(key))
    for key in ("archive", "archive_for_members"):
        marks |= _words({k: v for k, v in (site.get(key) or {}).items() if not k.startswith("_")})
    marks |= _words([(site.get("gpu") or {}).get(k) for k in ("jump_host", "default_node", "key_name")])
    marks |= {str(label).lower() for label in site.get("robot_part_labels") or []}
    marks |= {str(k).lower() for k in (site.get("same_person") or {})}
    for path in (root / "site/arms").glob("arm*.json"):
        arm = json.loads(path.read_text())
        marks |= {arm[k] for k in ("can_serial",) if arm.get(k)}
    devices = json.loads((root / "site/registry/devices.json").read_text())
    marks |= {str(c["serial"]) for c in devices.get("cameras", {}).values() if c.get("serial")}
    marks |= {u for u in devices.get("cameras", {}) if re.fullmatch(r"[0-9A-Fa-f-]{20,}", u)}
    return {m for m in marks if len(m) >= 5}


def _code_strings(path: Path):
    """(line, text) of the string literals a program acts on: not docstrings, not help texts."""
    tree = ast.parse(path.read_text())
    words_for_people = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            words_for_people.add(id(body[0].value))
        if isinstance(node, ast.keyword) and node.arg in ("help", "description", "epilog"):
            words_for_people |= {id(n) for n in ast.walk(node.value)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in words_for_people:
            yield node.lineno, node.value


def test_the_code_names_no_lab():
    marks = lab_marks()
    files = [*sorted((ROOT / "hub").glob("*.py")), *sorted((ROOT / "admin/site").glob("*.py")),
             ROOT / "admin/archive_system_logs.py"]
    found = []
    for path in files:
        for line, text in _code_strings(path):
            low = text.lower()
            hit = sorted(m for m in marks if re.search(rf"(?<![a-z0-9]){re.escape(m.lower())}(?![a-z0-9])", low))
            if hit:
                found.append(f"{path.relative_to(ROOT)}:{line}: {hit} in {text[:80]!r}")
    assert not found, "this lab's own names belong in site/registry/site.json, not in the code:\n" + "\n".join(found)


def test_a_new_lab_inherits_nothing_of_the_lab_it_was_copied_from(tmp_path):
    shutil.copytree(ROOT / "site", tmp_path / "site")
    for target in set(newsite.COMPAT_LINKS.values()) - {"site/registry", "site/arms"}:
        (tmp_path / target).mkdir(parents=True, exist_ok=True)
    source = json.loads((ROOT / "site/registry/site.json").read_text())
    marks = lab_marks()
    done = newsite.write(tmp_path, "otherlab-x", "piper", "/somewhere/kit")
    assert done["written"] and sorted(done["links_made"]) == sorted(newsite.COMPAT_LINKS)
    assert (tmp_path / "registry").resolve() == (tmp_path / "site/registry").resolve()

    site = json.loads((tmp_path / "site/registry/site.json").read_text())
    assert site["name"] == "otherlab-x" and site["role"] == "member" and site.get("home_name") == source.get("name")
    for key in ("archive", "gpu", "relay", "digest_remote", "archive_for_members", "slack_channel",
                "slack_video_channels", "record_sessions", "operator_member", "same_person", "robot_part_labels",
                "local_model"):
        assert key not in site, key
    devices = json.loads((tmp_path / "site/registry/devices.json").read_text())
    assert devices["cameras"] == {} and devices["can_adapters"] == {} and "table_cameras" not in devices
    assert not [p for p in (tmp_path / "site/registry/calibration").rglob("*") if p.is_file()]
    assert not (tmp_path / "site/registry/light.json").exists()
    assert sorted(p.name for p in (tmp_path / "site/arms").glob("arm*.json")) == ["arm1.json"]
    arm = json.loads((tmp_path / "site/arms/arm1.json").read_text())
    for key in ("table", "can_serial", "where", "reach_rad", "torque_model"):
        assert key not in arm, key
    assert "tool_roll_joint_rad" not in arm["limits"] and "mount_rotation_deg" not in arm["tool"]
    assert "table_up_m" not in arm["frame"] and arm["cameras"] == []
    assert arm["limits"]["torque_Nm"] and arm["home_q_rad"] and arm["tool"]["jaw_point_link6_m"]   # a Piper still
    assert arm["label"] == "Piper (otherlab-x)" and arm["checkout"] == "/somewhere/kit" and "_comment" not in arm
    assert "otherlab-x" in (tmp_path / "site/README.md").read_text()         # its own README, not the first lab's

    home = (source.get("name") or "").lower()
    for path in (tmp_path / "site/registry/site.json", tmp_path / "site/registry/devices.json",
                 tmp_path / "site/arms/arm1.json", tmp_path / "site/README.md",
                 tmp_path / "site/arms/piper.example.json", tmp_path / "site/arms/so101.example.json"):
        text = path.read_text().lower()
        left = sorted(m for m in marks if m.lower() in text and m.lower() != home)
        assert not left, f"{path.name} still names the lab it was copied from: {left}"
    assert json.dumps({k: v for k, v in site.items() if k != "home_name"}).lower().count(home) == 0 or not home

    again = newsite.write(tmp_path, "otherlab-x", "piper", "/somewhere/kit")
    assert again["written"] is False                               # a bench's own files are never reset


def test_a_bench_that_has_run_keeps_its_files(tmp_path):
    shutil.copytree(ROOT / "site", tmp_path / "site")
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "supervisor.json").write_text("{}")
    before = (tmp_path / "site/registry/devices.json").read_text()
    with pytest.raises(SystemExit):
        newsite.write(tmp_path, "otherlab-x", "piper", "/somewhere/kit")
    assert (tmp_path / "site/registry/devices.json").read_text() == before


def test_a_lab_without_an_archive_sends_and_deletes_nothing(tmp_path, monkeypatch):
    from hub import offload
    (tmp_path / "big.npy").write_bytes(b"x" * 10)
    out = offload.offload(tmp_path, "somewhere", destination=None)
    assert out["sent"] == 0 and out["deleted"] == 0 and "no archive" in out["skipped"]
    assert (tmp_path / "big.npy").is_file()
