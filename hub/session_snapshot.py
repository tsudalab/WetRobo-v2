"""Freeze everything an agent session started from, so the start can be rebuilt exactly.

For the transfer experiments: a measured session (hub/session_metrics.py) is only
reproducible if its starting point is kept — the hub's code, the member's workspace,
the hub's knowledge and records the agent reads, and Codex's own configuration.

    python3 hub/session_snapshot.py THREAD_ID [--member labowner] [--out ~/wetrobo_snapshots]

What it keeps (OUT/<date>_<thread>/, with SHA256SUMS and README.md):
  - git refs refs/snapshots/<thread>/hub and .../workspace: the tracked trees as they
    were at the session's start. A tracked file written after the start is taken from
    HEAD (it was clean then, or the README says otherwise).
  - hub-untracked.tar.gz / workspace-untracked.tar.gz: files git does not track (incl.
    ignored ones such as the generated AGENTS.md), as of the start; bulky run media and
    vendored code over SKIP_OVER_MB are listed with sizes instead of copied.
  - hub-state.tar.gz: state/ without recordings (clips, analysis, motion, frames,
    submissions, outbox, logs); the sqlite databases are copied with the sqlite backup API.
  - codex/: version, config.toml with secret-looking values redacted, AGENTS.md, rules,
    skills, the memories database; never auth.json or history.
  - rollout-start.jsonl: the session's rollout up to its first reply — the exact
    instructions, AGENTS.md and prompt the model saw.

Files changed after the start (the session's own work) are listed, not taken.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CODEX = Path.home() / ".codex"
STATE_SKIP = {"clips", "analysis", "motion", "frames", "submissions", "outbox", "offload", "calibration_runs",
              "trials", "replays", "secrets"}
SKIP_OVER_MB = 50
# run media and binaries: listed (count, bytes per folder), not copied — the code and records are what rebuilds a start
MEDIA = {".png", ".jpg", ".jpeg", ".npz", ".npy", ".mp4", ".pt", ".pth", ".so", ".pyc", ".h", ".bin", ".onnx", ".safetensors"}
ENV_DIRS = ("tuya-env/", "vision-env/", "admin/sam3/", "models/", ".venv/", "venv/")
SECRET = re.compile(r"(token|key|secret|password|auth)", re.I)


def git(repo: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True,
                          env={**os.environ, **(env or {})}).stdout.strip()


def tree_at_start(repo: Path, start_s: float, ref: str, overrides: dict[str, bytes] | None = None) -> dict:
    """Commit the tracked working tree as of the start (index untouched) and keep it under ref.

    The base is the last commit made before the start (the session may commit). A file that
    differs from it and was last written before the start goes in as it is now; one written
    after the start goes in from `overrides` (its rebuilt start content) or else as in the base."""
    overrides = overrides or {}
    head = git(repo, "rev-list", "-1", f"--before={int(start_s)}", "HEAD")
    changed = [f for f in git(repo, "diff", "--name-only", "-z", head).split("\0") if f]
    later = [f for f in changed if (repo / f).exists() and (repo / f).stat().st_mtime >= start_s]
    tmp_index = Path(git(repo, "rev-parse", "--absolute-git-dir")) / f"snapshot-index-{os.getpid()}"
    env = {"GIT_INDEX_FILE": str(tmp_index)}
    try:
        git(repo, "read-tree", head, env=env)
        overrides = {f: d for f, d in overrides.items() if f in later}
        for f, data in overrides.items():
            blob = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=data,
                                  capture_output=True, check=True).stdout.decode().strip()
            git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{f}", env=env)
        for f in changed:
            if f in later or f in overrides:
                continue                                 # written by the session: the base's version stands
            if (repo / f).exists():
                git(repo, "add", "--", f, env=env)
            else:
                git(repo, "rm", "--cached", "-q", "--", f, env=env)
        tree = git(repo, "write-tree", env=env)
    finally:
        tmp_index.unlink(missing_ok=True)
    commit = subprocess.run(["git", "-C", str(repo), "-c", "user.name=wetrobo-snapshot", "-c",
                             "user.email=snapshot@wetrobo", "commit-tree", tree, "-p", head, "-m",
                             f"snapshot of the working tree at session start ({ref})"],
                            capture_output=True, text=True, check=True).stdout.strip()
    git(repo, "update-ref", ref, commit)
    return {"head": head, "snapshot_commit": commit, "ref": ref, "dirty_at_start": len(changed) - len(later),
            "tracked_written_after_start": later, "rebuilt_from_session_patches": sorted(overrides)}


def session_patches(rollout: Path) -> list[tuple[str, str]]:
    """(absolute path, patch body) for every apply_patch the session made, in order."""
    import re
    out = []
    for line in rollout.open():
        if "apply_patch" not in line:
            continue
        p = json.loads(line).get("payload") or {}
        if p.get("type") not in ("custom_tool_call", "function_call"):
            continue
        s = p.get("input") or p.get("arguments") or ""
        lit = re.search(r'apply_patch\(\s*"((?:[^"\\]|\\.)*)"', s)    # a JS string literal in a code call
        try:
            text = json.loads('"' + lit.group(1) + '"') if lit else s
        except ValueError:
            continue
        m = re.search(r"\*\*\* Begin Patch\n(.*?)\*\*\* End Patch", text, re.S)
        if not m:
            continue
        body = m.group(1)
        for part in re.split(r"(?=^\*\*\* (?:Update|Add|Delete) File: )", body, flags=re.M):
            h = re.match(r"\*\*\* (Update|Add|Delete) File: (\S+)\n", part)
            if h:
                out.append((h.group(2), h.group(1), part[h.end():]))
    return out


def unpatch(text: str, patches: list[tuple[str, str]]) -> str:
    """Undo Update patches (newest first): each hunk's new lines back to its old lines."""
    import re
    for kind, body in reversed(patches):
        if kind != "Update":
            raise ValueError("file was added or deleted by the session")
        for hunk in reversed(re.split(r"^@@.*\n", body, flags=re.M)):
            lines = [l for l in hunk.split("\n") if l != "*** End of File"]
            if not any(l[:1] in "+-" and l for l in lines):
                continue
            new = "\n".join(l[1:] for l in lines if l[:1] in (" ", "+") and l)
            old = "\n".join(l[1:] for l in lines if l[:1] in (" ", "-") and l)
            if text.count(new) != 1:
                raise ValueError(f"hunk not found exactly once: {new[:80]!r}")
            text = text.replace(new, old)
    return text


def untracked(repo: Path, start_s: float, exclude: tuple[str, ...] = ()) -> tuple[list[Path], list[dict], list[str]]:
    out = git(repo, "ls-files", "-o", "-z")              # untracked incl. ignored
    keep, skipped, later = [], [], []
    listed: dict[str, list[int]] = {}
    for rel in out.split("\0"):
        if not rel or rel.startswith(exclude) or "__pycache__" in rel or ".pytest_cache" in rel:
            continue
        p = repo / rel
        if rel.startswith(ENV_DIRS) or p.suffix.lower() in MEDIA:
            if p.is_file():
                key = rel.split("/")[0] + "/" if rel.startswith(ENV_DIRS) else str(Path(rel).parent) + "/*" + p.suffix
                listed[key] = [listed.get(key, [0, 0])[0] + 1, listed.get(key, [0, 0])[1] + p.stat().st_size]
            continue
        if not p.is_file() or p.is_symlink():
            continue
        st = p.stat()
        if st.st_mtime >= start_s:
            later.append(rel)
        elif st.st_size > SKIP_OVER_MB * 1e6:
            skipped.append({"path": rel, "bytes": st.st_size})
        else:
            keep.append(p)
    # whole vendored trees over the limit are listed, not copied
    big = {}
    for p in keep:
        rel = p.relative_to(repo)
        top = "/".join(rel.parts[:3])
        big[top] = big.get(top, 0) + p.stat().st_size
    heavy = {t for t, n in big.items() if n > SKIP_OVER_MB * 1e6 and "vendor" in t}
    final = []
    for p in keep:
        top = "/".join(p.relative_to(repo).parts[:3])
        if top in heavy:
            continue
        final.append(p)
    skipped += [{"path": t + "/", "bytes": big[t], "why": "vendored code"} for t in sorted(heavy)]
    skipped += [{"path": k, "files": n, "bytes": b, "why": "media or environment"} for k, (n, b) in sorted(listed.items())]
    return final, skipped, later


def tar(paths: list[Path], base: Path, out: Path) -> int:
    with tarfile.open(out, "w:gz") as t:
        for p in paths:
            t.add(p, arcname=str(p.relative_to(base)))
    return len(paths)


def hub_state(out: Path, work: Path) -> dict:
    state = ROOT / "state"
    tmp = work / "state"
    n = 0
    for p in state.rglob("*"):
        rel = p.relative_to(state)
        if rel.parts[0] in STATE_SKIP or not p.is_file() or p.suffix == ".log" or p.name.endswith(("-shm", "-wal")):
            continue
        if p.stat().st_size > SKIP_OVER_MB * 1e6:
            continue
        dest = tmp / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in (".sqlite", ".db"):
            src = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            dst = sqlite3.connect(dest)
            src.backup(dst)
            src.close()
            dst.close()
        else:
            shutil.copy2(p, dest)
        n += 1
    with tarfile.open(out, "w:gz") as t:
        t.add(tmp, arcname="state")
    shutil.rmtree(tmp)
    return {"files": n, "left_out": sorted(STATE_SKIP) + ["*.log", "files over 50 MB"]}


def codex_config(dest: Path) -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    kept = []
    for name in ("version.json", "AGENTS.md", "models_cache.json"):
        if (CODEX / name).is_file():
            shutil.copy2(CODEX / name, dest / name)
            kept.append(name)
    if (CODEX / "config.toml").is_file():
        lines = []
        for line in (CODEX / "config.toml").read_text().splitlines():
            k = line.split("=", 1)[0]
            lines.append(f"{k}= \"<redacted>\"" if "=" in line and SECRET.search(k) else line)
        (dest / "config.toml").write_text("\n".join(lines) + "\n")
        kept.append("config.toml (secret-looking values redacted)")
    for d in ("skills", "rules"):
        if (CODEX / d).is_dir():
            shutil.copytree(CODEX / d, dest / d, symlinks=True)
            kept.append(d + "/")
    if (CODEX / "memories_1.sqlite").is_file():
        src = sqlite3.connect(f"file:{CODEX / 'memories_1.sqlite'}?mode=ro", uri=True)
        dst = sqlite3.connect(dest / "memories_1.sqlite")
        src.backup(dst)
        src.close()
        dst.close()
        kept.append("memories_1.sqlite")
    return {"kept": kept, "never": ["auth.json", "history.jsonl", "sessions/", "logs"]}


def rollout_start(rollout: Path, dest: Path) -> dict:
    meta = {}
    with rollout.open() as f, dest.open("w") as o:
        for line in f:
            o.write(line)
            d = json.loads(line)
            p = d.get("payload") or {}
            if d.get("type") == "session_meta":
                meta = {"thread": p.get("id"), "started": d["timestamp"], "cwd": p.get("cwd"),
                        "cli_version": p.get("cli_version")}
            if d.get("type") == "turn_context" and "model" not in meta:
                meta["model"] = p.get("model")
            if p.get("type") == "item_completed" and (p.get("item") or {}).get("type") == "AgentMessage":
                break
    return meta


def snapshot(thread: str, member: str, out_root: Path) -> Path:
    from hub import session_metrics
    rollout = session_metrics.find_rollout(thread)
    first = json.loads(rollout.open().readline())
    start_s = dt.datetime.fromisoformat(first["timestamp"].replace("Z", "+00:00")).timestamp()
    tid = first["payload"]["id"]
    out = out_root / f"{dt.datetime.fromtimestamp(start_s).strftime('%Y%m%d-%H%M%S')}_{tid}"
    out.mkdir(parents=True, exist_ok=False)
    work = ROOT / "workspaces" / member / "work"
    info = {"thread": tid, "member": member, "start_s": start_s,
            "start": dt.datetime.fromtimestamp(start_s).isoformat(), "made": dt.datetime.now().isoformat()}
    info["session"] = rollout_start(rollout, out / "rollout-start.jsonl")
    patches = session_patches(rollout)
    rebuilt = {}
    for repo in (ROOT, work):
        mine: dict[str, list] = {}
        for path, kind, body in patches:
            p = Path(path) if path.startswith("/") else work / path
            if p.is_relative_to(repo) and not (repo == ROOT and p.is_relative_to(work)):
                mine.setdefault(str(p.relative_to(repo)), []).append((kind, body))
        rebuilt[repo] = {}
        for rel, ps in mine.items():
            try:
                rebuilt[repo][rel] = unpatch((repo / rel).read_text(), ps).encode()
            except (ValueError, OSError) as exc:
                info.setdefault("not_rebuilt", {})[rel] = str(exc)[:160]
    info["hub_git"] = tree_at_start(ROOT, start_s, f"refs/snapshots/{tid}/hub", rebuilt[ROOT])
    info["workspace_git"] = tree_at_start(work, start_s, f"refs/snapshots/{tid}/workspace", rebuilt[work])
    files, skipped, later = untracked(ROOT, start_s, exclude=("state/", "workspaces/"))
    # a calibration record the watcher withdrew after the start goes back in as it was then
    restored = []
    for rel in later:
        if rel.startswith("site/registry/calibration/") and rel.endswith(".json"):
            rec = json.loads((ROOT / rel).read_text())
            if rec.get("withdrawn_s", 0) >= start_s:
                for k in ("withdrawn_s", "withdrawn_from"):
                    rec.pop(k, None)
                rec.update(accepted=True, reason=None)
                dest = out / "restored" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(rec, indent=1) + "\n")
                restored.append(rel)
    info["hub_untracked"] = {"files": tar(files, ROOT, out / "hub-untracked.tar.gz"), "listed_not_copied": skipped,
                             "written_after_start": later, "restored_to_start": restored}
    files, skipped, later = untracked(work, start_s)
    info["workspace_untracked"] = {"files": tar(files, work, out / "workspace-untracked.tar.gz"),
                                   "listed_not_copied": skipped, "written_after_start": later}
    info["hub_state"] = hub_state(out / "hub-state.tar.gz", out)
    info["codex"] = codex_config(out / "codex")
    try:
        (out / "python-env.txt").write_text(subprocess.run([sys.executable, "-m", "pip", "freeze"], capture_output=True,
                                                           text=True, timeout=120).stdout)
        info["python"] = {"executable": sys.executable, "version": sys.version.split()[0], "packages": "python-env.txt"}
    except (OSError, subprocess.SubprocessError):
        pass
    (out / "snapshot.json").write_text(json.dumps(info, ensure_ascii=False, indent=1))
    (out / "README.md").write_text(readme(info))
    sums = []
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS":
            sums.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out)}")
    (out / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    return out


def readme(i: dict) -> str:
    h, w = i["hub_git"], i["workspace_git"]
    return f"""# Session start snapshot — {i['thread']}

Started {i['start']} ({i['session'].get('model')}, Codex {i['session'].get('cli_version')}),
member {i['member']}, cwd {i['session'].get('cwd')}.

## Rebuild
1. Hub code: `git -C <hub> checkout {h['snapshot_commit']}` (ref `{h['ref']}`; HEAD then was {h['head']},
   {h['dirty_at_start']} tracked files uncommitted at the start are included), then
   `tar xzf hub-untracked.tar.gz -C <hub>`, `cp -r restored/* <hub>/` (records changed after the start,
   put back as they were) and `tar xzf hub-state.tar.gz -C <hub>`.
2. Workspace: `git -C <hub>/workspaces/{i['member']}/work checkout {w['snapshot_commit']}` (ref `{w['ref']}`),
   then `tar xzf workspace-untracked.tar.gz -C <that dir>`.
3. Codex: install the version in codex/version.json, use codex/config.toml (fill in redacted values),
   codex/AGENTS.md as ~/.codex/AGENTS.md, codex/rules, codex/skills, codex/memories_1.sqlite.
4. The prompt and every instruction the model saw at the start: rollout-start.jsonl.

Tracked files the session wrote after it started (taken from HEAD, i.e. as they were):
hub {h['tracked_written_after_start']}, workspace {w['tracked_written_after_start']}.
Files left out because of size are listed in snapshot.json (listed_not_copied).
Verify with `sha256sum -c SHA256SUMS`.
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("thread")
    from hub import identity
    ap.add_argument("--member", default=identity.operator_member())
    ap.add_argument("--out", default=str(Path.home() / "wetrobo_snapshots"))
    a = ap.parse_args()
    out = snapshot(a.thread, a.member, Path(a.out).expanduser())
    print(json.dumps(json.loads((out / "snapshot.json").read_text()) | {"dir": str(out)}, ensure_ascii=False,
                     indent=1)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
