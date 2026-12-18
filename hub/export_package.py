"""Pack a member's skills so another lab can start from them; unpack them there.

The unit that travels between labs: the skill folders (SKILL.md, code, tests, the
task's arm-independent config) and any extra code paths named on the command line.
Nothing site-bound goes in — no arms/, calibration, state/, run records, images or
logs — because the other lab measures its own arm and bench.

    python3 hub/export_package.py pack --member labowner --skill microscope-cycle \
        [--skill grasp-from-above] [--path experiments/microscope_cycle] --out pkg.tar.gz
    python3 hub/export_package.py check pkg.tar.gz          # manifest and checksums
    python3 hub/export_package.py install pkg.tar.gz --into api

A skill is looked up in workspaces/<member>/work/skills/ first, then the hub's api/.
pack lists, in the manifest, every `experiments/...` path or import the packed code
mentions that is not itself packed: what the other lab would be missing.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = {".py", ".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".sh", ".cfg"}
SKIP_DIRS = {"__pycache__", ".git", "runs", "state", "arms", "calibration", "receipts", "evidence", ".pytest_cache"}
MAX_BYTES = 1_000_000
SITE_WORDS = re.compile(r"calibration|receipt|report\.json|_event\.json|snapshot", re.I)


def _keep(path: Path, base: Path) -> bool:
    rel = path.relative_to(base)
    if any(part in SKIP_DIRS for part in rel.parts[:-1]):
        return False
    if path.suffix not in CODE or path.stat().st_size > MAX_BYTES:
        return False
    return not (path.suffix == ".json" and SITE_WORDS.search(path.name))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_skill(name: str, member: str) -> tuple[Path, Path]:
    """(folder, the root its archive paths are relative to)."""
    from hub import apitree
    work = ROOT / "workspaces" / member / "work"
    for base in (work, ROOT / "api"):
        folder = apitree.find_unit(name, base) or base / "skills" / name       # a workspace of the old layout
        if folder.is_dir():
            return folder, (folder.parents[1] if folder.parent.name != "skills" else base)
    raise FileNotFoundError(f"no skill {name!r} in {work} or {ROOT / 'api'}")


def collect(member: str, skills: list[str], paths: list[str]) -> dict[str, Path]:
    files: dict[str, Path] = {}
    work = ROOT / "workspaces" / member / "work"
    for name in skills:
        folder, base = find_skill(name, member)
        for f in sorted(folder.rglob("*")):
            if f.is_file() and _keep(f, folder):
                files[str(f.relative_to(base))] = f
    for p in paths:
        src = (work / p) if (work / p).exists() else (ROOT / p)
        if not src.exists():
            raise FileNotFoundError(p)
        base = work if src.is_relative_to(work) else ROOT
        for f in ([src] if src.is_file() else sorted(src.rglob("*"))):
            if f.is_file() and _keep(f, src if src.is_dir() else src.parent):
                files[str(f.relative_to(base))] = f
    return files


def missing_refs(files: dict[str, Path]) -> list[str]:
    """experiments/... paths and `experiments.x` imports the packed code uses but does not carry."""
    packed = set(files)
    seen = set()
    for rel, f in files.items():
        if f.suffix != ".py":
            continue
        text = f.read_text(errors="replace")
        for m in re.finditer(r"experiments/[\w./-]+\.py", text):
            seen.add(m.group(0))
        for m in re.finditer(r"^\s*(?:from|import)\s+(experiments(?:\.\w+)+)", text, re.M):
            seen.add(m.group(1).replace(".", "/") + ".py")
    return sorted(r for r in seen if r not in packed)


def _git(member: str) -> dict:
    work = ROOT / "workspaces" / member / "work"
    try:
        sha = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
        hub = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
        return {"workspace_commit": sha or None, "hub_commit": hub or None}
    except (OSError, subprocess.SubprocessError):
        return {}


def pack(member: str, skills: list[str], paths: list[str], out: Path) -> dict:
    files = collect(member, skills, paths)
    manifest = {"made": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "member": member, "skills": skills, "paths": paths,
                **_git(member), "files": {}, "missing": missing_refs(files),
                "excluded": "arms/, calibration, state/, run records, images, logs, files over 1 MB"}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for rel, f in sorted(files.items()):
            data = f.read_bytes()
            manifest["files"][rel] = {"sha256": _sha(data), "bytes": len(data)}
            tar.add(f, arcname=rel)
        raw = json.dumps(manifest, ensure_ascii=False, indent=1).encode()
        info = tarfile.TarInfo("MANIFEST.json")
        info.size, info.mtime = len(raw), int(time.time())
        tar.addfile(info, io.BytesIO(raw))
    return {"out": str(out), "files": len(files), "bytes": sum(v["bytes"] for v in manifest["files"].values()),
            "missing": manifest["missing"]}


def check(archive: Path) -> dict:
    with tarfile.open(archive) as tar:
        manifest = json.load(tar.extractfile("MANIFEST.json"))
        bad = []
        for rel, meta in manifest["files"].items():
            member = tar.getmember(rel)
            if not member.isfile() or _sha(tar.extractfile(member).read()) != meta["sha256"]:
                bad.append(rel)
        extra = [m.name for m in tar.getmembers() if m.isfile() and m.name != "MANIFEST.json"
                 and m.name not in manifest["files"]]
    return {"ok": not bad and not extra, "files": len(manifest["files"]), "bad": bad, "unlisted": extra,
            "skills": manifest["skills"], "missing": manifest["missing"]}


def install(archive: Path, into: Path) -> dict:
    """Unpack the skills (the part under skills/) into `into`; other paths beside it, under its parent."""
    verdict = check(archive)
    if not verdict["ok"]:
        raise ValueError(f"package does not match its manifest: {verdict}")
    written = []
    with tarfile.open(archive) as tar:
        for m in tar.getmembers():
            if not m.isfile() or m.name == "MANIFEST.json":
                continue
            rel = Path(m.name)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"unsafe path in package: {m.name}")
            from hub import apitree
            dest = into / apitree.common_path(str(rel), into)       # skills/<name>/... -> <area>/<name>/...
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tar.extractfile(m).read())
            written.append(str(dest))
    return {"installed": len(written), "into": str(into), "skills": verdict["skills"]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--member", required=True)
    p.add_argument("--skill", action="append", default=[])
    p.add_argument("--path", action="append", default=[])
    p.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("archive")
    i = sub.add_parser("install")
    i.add_argument("archive")
    i.add_argument("--into", default=str(ROOT / "api"))
    a = ap.parse_args()
    if a.cmd == "pack":
        out = pack(a.member, a.skill, a.path, Path(a.out))
    elif a.cmd == "check":
        out = check(Path(a.archive))
    else:
        out = install(Path(a.archive), Path(a.into))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
