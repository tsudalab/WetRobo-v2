"""A GitHub-set-up bench takes home's code path by path and keeps its own files (2026-11-07)."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import sync  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def test_code_follows_home_and_the_bench_keeps_its_own(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    git(home, "init", "-q", "-b", "hub")
    for rel, text in {"hub/a.py": "v1\n", "api/grasp/x/SKILL.md": "x1\n", "api/grasp/y/SKILL.md": "y1\n",
                      "site/arms/arm1.json": "{\"name\": \"piper\"}\n", "site/registry/devices.json": "{}\n"}.items():
        write(home, rel, text)
    git(home, "add", "-A")
    git(home, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "one")
    bench = tmp_path / "bench"
    subprocess.run(["git", "clone", "-q", "-b", "hub", str(home), str(bench)], check=True)
    # the bench: its own arm and devices (even staged, as on partnerlab), its own promotion of y
    write(bench, "site/arms/arm1.json", "{\"name\": \"so101\"}\n")
    write(bench, "site/registry/devices.json", "{\"cameras\": {\"front\": 1}}\n")
    git(bench, "add", "site/arms/arm1.json", "site/registry/devices.json")
    write(bench, "api/grasp/y/SKILL.md", "y-bench\n")
    # home moves on
    for rel, text in {"hub/a.py": "v2\n", "api/grasp/x/SKILL.md": "x2\n", "api/grasp/y/SKILL.md": "y2\n",
                      "api/grasp/z/SKILL.md": "z1\n", "site/arms/arm1.json": "{\"name\": \"piper2\"}\n"}.items():
        write(home, rel, text)
    git(home, "add", "-A")
    git(home, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "two")

    out = sync.code_from_branch(bench, "origin", "hub")
    assert out["code"] == "updated", out
    assert (bench / "hub/a.py").read_text() == "v2\n"
    assert (bench / "api/grasp/x/SKILL.md").read_text() == "x2\n"          # untouched here: follows home
    assert (bench / "api/grasp/z/SKILL.md").read_text() == "z1\n"          # new at home: arrives
    assert (bench / "api/grasp/y/SKILL.md").read_text() == "y-bench\n"     # the bench's own: kept
    assert out["shared_kept_local"] == ["api/grasp/y/SKILL.md"]
    assert json.loads((bench / "site/arms/arm1.json").read_text())["name"] == "so101"
    assert "front" in (bench / "site/registry/devices.json").read_text()
    assert json.loads((bench / "state/sync/code_commit.json").read_text())["commit"]


def test_method_records_travel_as_methods_name_whatever_the_layout(tmp_path, monkeypatch):
    """Another bench may still keep methods/<name>/: on the wire a record is methods/<name>/..., and here it goes to
    the unit of that name (beside its code), a new one to the area its name suggests."""
    here = tmp_path / "firstbench"
    write(here, "api/AREAS.json", '{"cap": "", "grasp": "", "other": ""}')
    write(here, "api/cap/cap_rotation/method.json", '{"name": "cap_rotation"}')
    write(here, "api/cap/cap_rotation/METHOD.md", "# cap\n")
    write(here, "api/cap/cap_rotation/code/turn.py", "print(1)\n")
    write(here, "api/cap/cap_rotation/turn.py", "print('the working code does not travel as a record')\n")
    monkeypatch.setattr(sync, "ROOT", here)
    data = sync.methods_tar()
    import io, tarfile
    names = sorted(m.name for m in tarfile.open(fileobj=io.BytesIO(data)).getmembers())
    assert names == ["methods/cap_rotation/METHOD.md", "methods/cap_rotation/code/turn.py", "methods/cap_rotation/method.json"]

    there = tmp_path / "partnerlab"
    write(there, "api/AREAS.json", '{"cap": "", "grasp": "", "other": ""}')
    write(there, "api/cap/cap_rotation/turn.py", "print('their own')\n")
    monkeypatch.setattr(sync, "ROOT", there)
    from hub import apitree
    monkeypatch.setattr(apitree, "API", there / "api")
    archive = tmp_path / "in.tgz"
    archive.write_bytes(data)
    assert sync.merge_methods(archive) == "ok (3 files)"
    assert (there / "api/cap/cap_rotation/method.json").is_file() and (there / "api/cap/cap_rotation/code/turn.py").is_file()
    assert (there / "api/cap/cap_rotation/turn.py").read_text() == "print('their own')\n"
    assert not (there / "methods").exists()
    assert sync.merge_methods(archive) == "ok (0 files)"            # nothing newer: nothing rewritten
