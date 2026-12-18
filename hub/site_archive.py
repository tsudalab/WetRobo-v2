"""Pack this bench's hub — code, skills and everything the lab has accumulated — so
another PC can start from exactly this state, with no network or GitHub access.

What a new site gets from `gh repo clone ... -b hub` + `admin/site/new_site.sh` is the
code and the knowledge snapshot. This archive carries the rest as well: the working tree's
uncommitted and untracked files (api/, site/registry/ ...), the
knowledge database and promotions, the API index, the sealed-experiment launcher and its
results, and the paper tables — and the git history as a bundle so the clone needs no
remote. Nothing site-secret goes in (state/secrets, auth), and no run media (clips,
snapshots, frames, replays, archive queues).

    python3 hub/site_archive.py --out ~/wetrobo_transfer          # writes <out>/wetrobo-site-<date>.tar.gz + .sha256
    python3 hub/site_archive.py --check <archive>                  # lists and verifies

On the other PC: untar, then `git clone wetrobo-hub.bundle ~/src/google/wetrobo-hub -b hub`,
copy `tree/` over the clone, run `admin/site/new_site.sh <site> --robot piper|so101`,
and measure the bench (arms/, calibration) anew — INSTALL.md inside says it step by step.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()

# the working tree beyond git: these directories and files are copied whole
TREE_DIRS = ["hub", "api", "site", "admin", "docs", "vendor", "web"]
TREE_FILES = ["README.md", "ROBOT.md", "AGENTS.md", ".gitignore", "pyproject.toml", "requirements.txt"]
# what the lab accumulated in state/ (knowledge, not media)
STATE_KEEP = ["hub.sqlite", "api_index.json", "promotions", "knowledge", "digest", "agent_sessions.json",
              "duplicates_seen.json", "chains_escalations.json", "calibration_watch.json"]
STATE_SKIP_SUFFIXES = (".sqlite-wal", ".sqlite-shm")
# the sealed API-count experiment: its code and every run's small records (no trees, no Codex homes)
EXPERIMENT = HOME / "wetrobo_nudge_exp"
EXPERIMENT_SKIP = {"runs", "runs_contaminated", "quarantine", "meta", "__pycache__", "manifests"}
RUN_RECORDS = ("result.json", "experiment.json", "last_message.txt", "barrier.json", "sealed_at.json", "nudges.jsonl")
PAPER = HOME / "wetrobo_paper" / "api_hooks"
EXCLUDE_NAMES = {"__pycache__", ".pytest_cache", "secrets"}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def add_tree(tar: tarfile.TarFile, src: Path, arcname: str, skip: set[str] = EXCLUDE_NAMES) -> int:
    n = 0
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for f in filenames:
            p = Path(dirpath) / f
            if p.is_symlink() or p.suffix in (".pyc",):
                continue
            try:
                tar.add(p, arcname=f"{arcname}/{p.relative_to(src)}", recursive=False)
                n += 1
            except OSError:
                pass
    return n


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    work = out_dir / f"wetrobo-site-{stamp}.work"
    work.mkdir()
    manifest: dict = {"built": time.strftime("%Y-%m-%d %H:%M"), "host": os.uname().nodename, "hub": str(ROOT),
                      "head": git("rev-parse", "HEAD").strip(), "branch": git("branch", "--show-current").strip(),
                      "tracked_changes": git("status", "--short").strip().splitlines()}
    # 1. the git history, every branch, as a bundle a clone can start from
    bundle = work / "wetrobo-hub.bundle"
    subprocess.run(["git", "bundle", "create", str(bundle), "--all"], cwd=ROOT, check=True, capture_output=True)
    # 2. the environment, as firstbench has it now
    (work / "requirements-robot-test.frozen.txt").write_text(
        subprocess.run([sys.executable, "-m", "pip", "freeze"], capture_output=True, text=True).stdout)
    (work / "codex-version.txt").write_text(subprocess.run(["codex", "--version"], capture_output=True, text=True).stdout)
    archive = out_dir / f"wetrobo-site-{stamp}.tar.gz"
    counts: dict[str, int] = {}
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(bundle, arcname="wetrobo-hub.bundle")
        tar.add(work / "requirements-robot-test.frozen.txt", arcname="requirements-robot-test.frozen.txt")
        tar.add(work / "codex-version.txt", arcname="codex-version.txt")
        for d in TREE_DIRS:
            if (ROOT / d).is_dir():
                counts[f"tree/{d}"] = add_tree(tar, ROOT / d, f"tree/{d}")
        for f in TREE_FILES:
            if (ROOT / f).is_file():
                tar.add(ROOT / f, arcname=f"tree/{f}")
        for name in STATE_KEEP:
            p = ROOT / "state" / name
            if p.is_dir():
                counts[f"state/{name}"] = add_tree(tar, p, f"state/{name}")
            elif p.is_file() and not p.name.endswith(STATE_SKIP_SUFFIXES):
                tar.add(p, arcname=f"state/{name}")
        if EXPERIMENT.is_dir():
            counts["experiment"] = add_tree(tar, EXPERIMENT, "experiment", EXCLUDE_NAMES | EXPERIMENT_SKIP)
            n = 0
            for run in sorted((EXPERIMENT / "runs").glob("*")):
                for rec in RUN_RECORDS:
                    if (run / rec).is_file():
                        tar.add(run / rec, arcname=f"experiment/runs/{run.name}/{rec}")
                        n += 1
            counts["experiment/runs records"] = n
        if PAPER.is_dir():
            counts["paper/api_hooks"] = add_tree(tar, PAPER, "paper/api_hooks")
        manifest["counts"] = counts
        (work / "MANIFEST.json").write_text(json.dumps(manifest, indent=1))
        tar.add(work / "MANIFEST.json", arcname="MANIFEST.json")
        (work / "INSTALL.md").write_text(INSTALL)
        tar.add(work / "INSTALL.md", arcname="INSTALL.md")
    for p in work.iterdir():
        p.unlink()
    work.rmdir()
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(f"{digest}  {archive.name}\n")
    print(json.dumps({"archive": str(archive), "bytes": archive.stat().st_size, "sha256": digest, "counts": counts}, indent=1))
    return archive


def check(archive: Path) -> int:
    want = archive.with_name(archive.name + ".sha256").read_text().split()[0]
    got = hashlib.sha256(archive.read_bytes()).hexdigest()
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        manifest = json.loads(tar.extractfile("MANIFEST.json").read())
    print(json.dumps({"sha256_ok": want == got, "members": len(names), "head": manifest["head"],
                      "built": manifest["built"], "counts": manifest["counts"]}, indent=1))
    return 0 if want == got else 1


INSTALL = """# Restoring this bench's hub on another PC

1. Unpack next to nowhere special:  `mkdir -p ~/wetrobo_site && tar -xzf wetrobo-site-*.tar.gz -C ~/wetrobo_site`
2. The code with its history, no network needed:
   `git clone ~/wetrobo_site/wetrobo-hub.bundle ~/src/google/wetrobo-hub -b hub`
   (or `-b master`; both point at the same commit, see MANIFEST.json `head`).
3. Everything the lab accumulated beyond git, on top of the clone:
   `cp -a ~/wetrobo_site/tree/. ~/src/google/wetrobo-hub/`
   `mkdir -p ~/src/google/wetrobo-hub/state && cp -a ~/wetrobo_site/state/. ~/src/google/wetrobo-hub/state/`
   This brings api/ (skills, scripts, method records, parts), site/registry/ (including the old
   bench's calibrations — they are its own, the new bench measures its own), api/parts/, the
   knowledge database (state/hub.sqlite), promotions and the API index.
4. The bench itself: `bash ~/src/google/wetrobo-hub/admin/site/new_site.sh <site> --robot piper|so101`
   then docs/DEPLOY.md "A new bench": detect hardware, bring the arm up with a person
   watching, calibrate the cameras. `site/arms/arm1.json` must hold the new arm's measured values.
   Python: `requirements-robot-test.frozen.txt` is the old bench's exact pip set (new_site.sh
   installs the lab's pinned list; use the frozen one if something differs).
5. The sealed experiment launcher: `cp -a ~/wetrobo_site/experiment ~/wetrobo_nudge_exp`
   (its METHOD.md says how to run; `runs/*/` hold only each run's records, not the trees).
   Paper tables and figures: `~/wetrobo_site/paper/api_hooks`.
6. Not included, on purpose: state/secrets (light, Slack), Codex auth, run media (clips,
   snapshots, frames), the archive queues, member workspaces.
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HOME / "wetrobo_transfer")
    ap.add_argument("--check", type=Path)
    a = ap.parse_args()
    if a.check:
        return check(a.check)
    build(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
