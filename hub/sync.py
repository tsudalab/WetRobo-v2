"""Keep several WetRobo sites one lab: what is shared travels, what is local stays.

One site is home (firstbench): its hub repository is the upstream. Every other
site initiates all traffic over ssh (Tailscale), so only home needs to accept logins:

  * hub code     — `git pull --ff-only` from home's hub repository
  * knowledge    — general-scope entries (policies, rules, findings) exchanged as
                   JSONL keyed by a uid that is unique across sites (<site>:<n>);
                   an entry is changed only by the site it came from
  * method records (api/<area>/<name>/: METHOD.md, method.json, code/) — copied both ways, newer file wins

Local, never synchronised: site/arms/*, site/registry/devices.json, site/registry/calibration/,
state/ (leases, notes, frames, objects' positions).

    python3 hub/sync.py --once          one round (member site), or home's import pass
    python3 hub/sync.py --interval-s 900   loop for the supervisor
"""
from __future__ import annotations

import json
import sys
import os
import subprocess
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYNC = ROOT / "state" / "sync"
CODE_PATHS = ["hub", "api", "admin", "docs", "vendor", "site/registry/relevance.json", "site/registry/capabilities"]
# In api/ a file this bench changed itself is kept (COMMON); its knowledge and task definitions are its own
# (knowledge travels as JSONL by uid, method records as a tar stream: see below).
COMMON = "api"
COMMON_OWN = ("api/knowledge/", "api/tasks/")
FIELDS = ("uid", "origin_site", "kind", "scope", "tags", "title", "one_line", "body", "evidence", "author",
          "created_s", "updated_s", "status", "implemented_in", "protected", "protected_by", "task")


def site() -> dict:
    return json.loads((ROOT / "site" / "registry" / "site.json").read_text())


def site_name() -> str:
    """This site's name (site.json "name"), which marks where each piece of knowledge was learned. A hub without
    one is not set up: admin/site/new_site.sh writes it."""
    name = site().get("name")
    if not name:
        raise RuntimeError('this hub has no name: site/registry/site.json "name" (admin/site/new_site.sh sets it)')
    return name


def is_home() -> bool:
    return site().get("role", "home") == "home"


# ---- knowledge rows ---------------------------------------------------------------
def _ensure_columns(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(lessons)")}
    for col, ddl in (("uid", "TEXT"), ("origin_site", "TEXT"), ("updated_s", "REAL")):
        if col not in cols:
            conn.execute(f"ALTER TABLE lessons ADD COLUMN {col} {ddl}")
    name = site_name()
    conn.execute("UPDATE lessons SET uid = ? || ':' || id, origin_site = ? WHERE uid IS NULL", (name, name))
    conn.execute("UPDATE lessons SET updated_s = created_s WHERE updated_s IS NULL")
    # Any local change (retired, confirmed into, reclassified) moves updated_s, so it
    # travels; an import that sets updated_s itself is left as it came.
    conn.execute("""CREATE TRIGGER IF NOT EXISTS lessons_touch AFTER UPDATE ON lessons
                    WHEN NEW.updated_s IS OLD.updated_s
                    BEGIN UPDATE lessons SET updated_s = strftime('%s','now') WHERE id = NEW.id; END""")
    conn.commit()


def export_knowledge() -> Path:
    """This site's general entries (its own and those it holds from others), as JSONL."""
    from hub import lessons
    conn = lessons.connect()
    try:
        lessons._ensure(conn)
        _ensure_columns(conn)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(lessons)")]
        rows = conn.execute("SELECT * FROM lessons WHERE COALESCE(scope,'') IN ('general','')").fetchall()
    finally:
        conn.close()
    SYNC.mkdir(parents=True, exist_ok=True)
    out = SYNC / f"{site_name()}.knowledge.jsonl"
    with out.open("w") as fh:
        for row in rows:
            rec = dict(zip(cols, row))
            fh.write(json.dumps({k: rec.get(k) for k in FIELDS}, ensure_ascii=False) + "\n")
    return out


def import_knowledge(path: Path) -> dict:
    """Upsert another site's entries by uid; an entry is updated only from its origin."""
    from hub import lessons
    here = site_name()
    added = updated = 0
    conn = lessons.connect()
    try:
        lessons._ensure(conn)
        _ensure_columns(conn)
        for line in path.read_text().splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not rec.get("uid") or rec.get("origin_site") == here:
                continue                                # our own entries are ours to change
            have = conn.execute("SELECT id, updated_s FROM lessons WHERE uid=?", (rec["uid"],)).fetchone()
            values = {k: rec.get(k) for k in FIELDS if k != "uid"}
            if have is None:
                keys = ["uid", *values]
                conn.execute(f"INSERT INTO lessons({','.join(keys)}) VALUES({','.join('?' * len(keys))})",
                             [rec["uid"], *values.values()])
                added += 1
            elif (rec.get("updated_s") or 0) > (have[1] or 0):
                conn.execute(f"UPDATE lessons SET {','.join(k + '=?' for k in values)} WHERE uid=?",
                             [*values.values(), rec["uid"]])
                updated += 1
        conn.commit()
    finally:
        conn.close()
    return {"added": added, "updated": updated}


# ---- transport (member site initiates) ---------------------------------------------
def _ssh(host: str, command: str, data: bytes | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    from hub.shipper import ssh_env
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", host, command],
                          input=data, capture_output=True, timeout=timeout, env=ssh_env())


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    from hub.shipper import ssh_env
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=900, env=ssh_env())


def code_from_branch(root: Path, remote: str = "origin", branch: str = "hub") -> dict:
    """A bench set up from GitHub takes home's code from the hub branch, path by path, as a
    bench with a direct channel does: its own registry, arms, calibration and state are never
    touched, so its local changes cannot block an update (partnerlab, 2026-11-07: a staged copy
    of the bench's own files made every `git pull` refuse, and fixes went on as patches).

    The code directories follow home. In api/ (the common tree) a file this bench changed itself since the
    last update (its own promotion) is kept; everything else, and every new file, follows home.
    """
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=900)

    r = git("fetch", "-q", remote, branch)
    if r.returncode != 0:
        return {"code": "fetch failed", "error": r.stderr.strip()[-300:]}
    new = git("rev-parse", "FETCH_HEAD").stdout.strip()
    mark = root / "state" / "sync" / "code_commit.json"
    try:
        base = json.loads(mark.read_text())["commit"]
    except (OSError, ValueError, KeyError):
        base = git("rev-parse", "HEAD").stdout.strip()
    paths = [p for p in CODE_PATHS if p != COMMON and git("cat-file", "-e", f"{new}:{p}").returncode == 0]
    out = {"code": "updated", "commit": new[:12]}
    if paths:
        r = git("checkout", new, "--", *paths)
        if r.returncode != 0:
            return {"code": "checkout failed", "error": r.stderr.strip()[-300:]}
    take, kept = [], []
    for f in git("ls-tree", "-r", "--name-only", new, "--", COMMON).stdout.split("\n"):
        if not f or f.startswith(COMMON_OWN):
            continue
        local = root / f
        if not local.exists():
            take.append(f)
            continue
        mine = git("hash-object", str(local)).stdout.strip()
        was = git("rev-parse", "-q", "--verify", f"{base}:{f}").stdout.strip()
        theirs = git("rev-parse", f"{new}:{f}").stdout.strip()
        if mine == theirs:
            continue
        (take if was and mine == was else kept).append(f)
    for i in range(0, len(take), 200):
        r = git("checkout", new, "--", *take[i:i + 200])
        if r.returncode != 0:
            return {**out, "shared": "checkout failed", "error": r.stderr.strip()[-300:]}
    out.update(shared_updated=len(take), shared_kept_local=kept[:50])
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"commit": new, "unix_s": time.time()}))
    return out


def code_held(s: dict) -> str | None:
    """Why this bench keeps its current code, if its site.json says so ("hold_code_updates": "<why>").

    partnerlab, 2026-11-10 (operator): "hold updates from the WetRobo hub on partnerlab until I say so" — a bench in
    the middle of experiments keeps the code it has until the operator lifts the hold."""
    held = s.get("hold_code_updates")
    return str(held) if held else None


def round_member() -> dict:
    s = site()
    held = code_held(s)
    if not s.get("home_host"):
        if held:
            return {"site": s.get("name"), "mode": "github", "code": "held", "reason": held}
        # A bench set up from GitHub: code and skills arrive from the hub branch.
        return {"site": s.get("name"), "mode": "github",
                **code_from_branch(ROOT, s.get("hub_remote", "origin"), s.get("hub_branch", "hub"))}
    host, home_hub = s["home_host"], s["home_hub_path"]
    name = s["name"]
    out = {"site": name}
    # 1. hub code: the code directories only — this site's registry, arms and state
    #    stay its own (they are not merged, so a change at home never conflicts here)
    r = _git(["fetch", "-q", "home"], ROOT) if not held else subprocess.CompletedProcess([], 1)
    if held:
        out["code"] = {"held": held}
    if r.returncode == 0:
        r = _git(["checkout", f"home/{s.get('home_hub_branch', 'master')}", "--",
                  *[p for p in CODE_PATHS if p != COMMON]], ROOT)        # api/: this bench's own files stay
    out["hub_code"] = "updated" if r.returncode == 0 else r.stderr.strip()[-200:]
    # 3. knowledge both ways
    mine = export_knowledge()
    r = _ssh(host, f"mkdir -p {home_hub}/state/sync/inbox && cat > {home_hub}/state/sync/inbox/{name}.knowledge.jsonl",
             mine.read_bytes())
    out["knowledge_to_home"] = "ok" if r.returncode == 0 else r.stderr.decode()[-200:]
    r = _ssh(host, f"cat {home_hub}/state/sync/{s['home_name']}.knowledge.jsonl")
    if r.returncode == 0:
        SYNC.mkdir(parents=True, exist_ok=True)
        got = SYNC / "home.knowledge.jsonl"
        got.write_bytes(r.stdout)
        out["knowledge_from_home"] = import_knowledge(got)
    # 4. methods both ways (tar streams, newer file wins on extraction)
    r = _ssh(host, f"cd {home_hub} && (python3 hub/sync.py --export-methods 2>/dev/null || tar -cz methods)")
    if r.returncode == 0:
        tmp = SYNC / "home-methods.tgz"
        tmp.write_bytes(r.stdout)
        out["methods_from_home"] = merge_methods(tmp)
    r = _ssh(host, f"mkdir -p {home_hub}/state/sync/inbox && cat > {home_hub}/state/sync/inbox/{name}.methods.tgz",
             methods_tar())
    out["methods_to_home"] = "ok" if r.returncode == 0 else r.stderr.decode()[-200:]
    return out


def methods_tar() -> bytes:
    """This bench's method records as they travel: methods/<name>/{METHOD.md, method.json, code/...}, whatever
    the layout here (a record sits in api/<area>/<name>/ beside the unit's own code, which does not travel)."""
    import io
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for record in sorted((ROOT / "api").glob("*/*/method.json")):
            unit = record.parent
            for path in [unit / "method.json", unit / "METHOD.md", *sorted((unit / "code").rglob("*"))]:
                if path.is_file():
                    tf.add(path, arcname=f"methods/{unit.name}/{path.relative_to(unit)}")
    return buf.getvalue()


def merge_methods(archive: Path) -> str:
    """Take in another bench's method records: each goes to the unit of its name here (a new one to the area
    its name suggests); a file is replaced only by a newer one."""
    from hub import apitree
    merged = 0
    with tarfile.open(archive) as tf:
        for m in tf.getmembers():
            parts = Path(m.name).parts
            if not m.isfile() or len(parts) < 3 or parts[0] != "methods" or ".." in parts:
                continue
            dest = apitree.unit_dir(parts[1], root=ROOT / "api") / Path(*parts[2:])
            if dest.exists() and dest.stat().st_mtime >= m.mtime:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tf.extractfile(m).read())
            os.utime(dest, (m.mtime, m.mtime))
            merged += 1
    return f"ok ({merged} files)"


def round_home() -> dict:
    """Home: export its knowledge, import what members left in the inbox."""
    out = {"exported": str(export_knowledge())}
    inbox = SYNC / "inbox"
    for f in sorted(inbox.glob("*.knowledge.jsonl")) if inbox.is_dir() else []:
        out[f.name] = import_knowledge(f)
    for f in sorted(inbox.glob("*.methods.tgz")) if inbox.is_dir() else []:
        out[f.name] = merge_methods(f)
    return out


SNAPSHOT = ROOT / "api" / "knowledge" / "general.jsonl"


def write_snapshot() -> dict:
    """Home: the general knowledge as a file in the hub's tree, so it travels with the
    code (git, GitHub) to a site that has no other channel yet."""
    out = export_knowledge()
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_bytes(out.read_bytes())
    return {"snapshot": str(SNAPSHOT), "entries": len(SNAPSHOT.read_text().splitlines())}


def import_snapshot() -> dict:
    """Member: take in the knowledge that came with the hub's code."""
    if not SNAPSHOT.is_file():
        return {"imported": False, "reason": "no api/knowledge/general.jsonl in this checkout"}
    return import_knowledge(SNAPSHOT)


def once() -> dict:
    return round_home() if is_home() else round_member()


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--once", action="store_true")
    p.add_argument("--interval-s", type=float, default=0)
    p.add_argument("--write-snapshot", action="store_true", help="home: knowledge -> api/knowledge/general.jsonl")
    p.add_argument("--import-snapshot", action="store_true", help="member: api/knowledge/general.jsonl -> knowledge")
    p.add_argument("--export-methods", action="store_true",
                   help="this bench's method records as a tar.gz on stdout (what another bench's round reads)")
    a = p.parse_args()
    if a.export_methods:
        sys.stdout.buffer.write(methods_tar())
        return 0
    if a.write_snapshot:
        print(json.dumps(write_snapshot(), indent=2))
        return 0
    if a.import_snapshot:
        print(json.dumps(import_snapshot(), indent=2))
        return 0
    if a.interval_s:
        while True:
            try:
                print(json.dumps({"unix_s": round(time.time()), **once()}, ensure_ascii=False), flush=True)
            except Exception as exc:                    # noqa: BLE001 - next round
                print(json.dumps({"unix_s": round(time.time()), "error": str(exc)[:300]}), flush=True)
            time.sleep(a.interval_s)
    print(json.dumps(once(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
