"""A member's agent reads its own records in the lab's archive, without asking a person.

Operator, firstbench, 2026-12-01: "make a tool for an agent to ask 'bring this file back' ... let them read
freely, as you can". Pictures, arrays and video leave this machine for the archive a few hours after they are
written (hub/offload.py), and a file deleted here still exists in the archive's mirror of the workspace
(hub/shipper.py). The operator's agent can simply look there; a member's agent cannot, because the archive
machine is reached with the operator's key, which a member's account does not hold (hub/join.py removes it on
purpose). So the member's side asks and the operator's side fetches:

    member's agent (MCP tools archive_list / archive_fetch, as the member)
        writes   state/archive_requests/<id>.json
        waits for state/archive_requests/<id>.done.json
    operator's service (`python3 hub/archive.py --watch`, the supervisor's "archive")
        answers each request with one or two connections to the archive machine,
        and for a fetch leaves the files in state/archive_fetched/<id>/, readable by that member only;
    the member's side copies them into the workspace at their own paths and removes the staging folder.

Whose records: a request is answered for the account that wrote the request file (its owner on disk), never for
the name it carries — a member reads their own workspace, heavy files and sessions, and the bench's own records
(calibration runs and the like). Requests written by the operator's account (the operator's agents, and members
who work under the hub's workspaces/) are answered for the member they name.

Where a member's file is looked for, the byte-for-byte copy first:

    offload/workspaces/<member>/<path>      what hub/offload.py moved (pictures, arrays, video)
    workspace-<member>/<path>               the shipper's mirror of the workspace (text has secrets redacted)
    (members under the hub's workspaces/: workspaces/<member>/work/<path>)

    python3 hub/archive.py --watch                     # the service
    python3 hub/archive.py list experiments/run1       # as the operator: what the archive has under a path
    python3 hub/archive.py fetch experiments/run1/side.jpg
"""
from __future__ import annotations

import argparse
import json
import os
import pwd
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

REQUESTS = ROOT / "state" / "archive_requests"
FETCHED = ROOT / "state" / "archive_fetched"
from hub import registry  # noqa: E402

# the shipper's and the offload's destination: site/registry/site.json "archive" (None: this lab has none)
SOURCE = registry.site_value("archive", "destination")
NO_ARCHIVE = 'no archive is set for this lab: site/registry/site.json "archive" (docs/DEPLOY.md, "What belongs to a lab")'
LIST_LIMIT = 5000
ANSWER_KEPT_S = 3600.0          # answered requests and unclaimed staging folders are swept after this
BENCH = "bench"                 # whose="bench": the hub's own picture records (offload/hub-state/...)


# The member's side -----------------------------------------------------------------------------------------------

def _clean(path: str) -> str:
    """A path inside the workspace, as the archive stores it: relative, no way out."""
    path = (path or "").strip().lstrip("/")
    parts = [p for p in Path(path).parts if p not in ("", ".")]
    if ".." in parts:
        raise ValueError(f"a path inside your workspace, without '..': {path!r}")
    return "/".join(parts)


def ask(request: dict, wait_s: float = 240.0, poll_s: float = 0.5) -> dict:
    """Write a request and wait for the operator's service to answer it."""
    REQUESTS.mkdir(parents=True, exist_ok=True)
    rid = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
    record = {"id": rid, "requested_s": time.time(), **request}
    tmp = REQUESTS / f".{rid}.tmp"
    tmp.write_text(json.dumps(record))
    os.replace(tmp, REQUESTS / f"{rid}.json")
    return wait(rid, wait_s, poll_s)


def wait(rid: str, wait_s: float = 240.0, poll_s: float = 0.5) -> dict:
    answer = REQUESTS / f"{rid}.done.json"
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if answer.is_file():
            try:
                return json.loads(answer.read_text())
            except ValueError:                      # being written
                pass
        time.sleep(poll_s)
    return {"id": rid, "pending": True,
            "note": f"not answered in {wait_s:.0f} s: the archive machine may be slow or the transfer large. "
                    f"Ask again for the result with archive_fetch(request_id='{rid}')."}


def list_archived(member: str, path: str = "", whose: str = "", recursive: bool = False, wait_s: float = 120.0) -> dict:
    """What the archive holds under a path of the member's workspace (or of the bench's records)."""
    return ask({"op": "list", "member": member, "whose": whose or member, "path": _clean(path),
                "recursive": bool(recursive)}, wait_s)


def fetch(member: str, paths: list[str], workspace: Path, whose: str = "", wait_s: float = 240.0,
          request_id: str = "") -> dict:
    """Bring files or whole folders back from the archive into the workspace, at their own paths (the bench's
    records go under archive/bench/). What comes back is new here again: it stays as long as any fresh file."""
    answer = wait(request_id, wait_s) if request_id else ask(
        {"op": "fetch", "member": member, "whose": whose or member, "paths": [_clean(p) for p in paths]}, wait_s)
    if answer.get("pending") or not answer.get("staged"):
        return answer
    staged = Path(answer.pop("staged"))
    target = Path(workspace) / "archive" / BENCH if answer.get("whose") == BENCH else Path(workspace)
    placed = []
    for source in sorted(p for p in staged.rglob("*") if p.is_file()):
        rel = source.relative_to(staged)
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)        # the member's own file, written now
        placed.append(str(destination.relative_to(workspace)))
    shutil.rmtree(staged, ignore_errors=True)
    answer["restored"] = placed[:200]
    answer["restored_files"] = len(placed)
    answer["into"] = str(target)
    return answer


# The operator's side ---------------------------------------------------------------------------------------------

def _requester(path: Path, record: dict) -> str:
    """Whose request this is: the account that owns the file. The operator's own account may name a member."""
    owner = path.stat().st_uid
    if owner == ROOT.stat().st_uid:
        return str(record.get("member") or "")
    return pwd.getpwuid(owner).pw_name


def roots(member: str, whose: str) -> list[str]:
    """Where under the archive this member's (or the bench's) files are, the byte-for-byte copy first."""
    if whose == BENCH:
        return ["offload/hub-state"]
    from hub import workspace
    mirror = f"workspace-{member}" if workspace.own_account(member) else f"workspaces/{member}/work"
    return [f"offload/workspaces/{member}", mirror]


def _remote(path: str) -> str:
    return "~/" + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)


def _ssh(host: str, script: str, timeout: float = 600.0, stdout=subprocess.PIPE):
    """One connection: the script is read by bash on the archive machine (paths are quoted into it)."""
    from hub.shipper import ssh_env
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", host, "bash -s"],
                          input=script.encode(), stdout=stdout, stderr=subprocess.PIPE, timeout=timeout, env=ssh_env())


def _failed(done) -> dict:
    return {"error": f"the archive machine did not answer (ssh {done.returncode}): "
                     f"{done.stderr.decode(errors='replace').strip()[-200:]}"}


def answer_list(record: dict, member: str, source: str = SOURCE, ssh=_ssh) -> dict:
    host, _, base = source.partition(":")
    path, depth = _clean(record.get("path", "")), ("" if record.get("recursive") else "-maxdepth 1")
    script = [f"cd {_remote(base)} || exit 3"]
    for root in roots(member, record["whose"]):
        at = shlex.quote(f"{root}/{path}".rstrip("/"))
        script.append(f"[ -e {at} ] && find {at} -mindepth 1 {depth} \\( -type f -o -type d \\) "
                      f"-printf '{root}\\t%y\\t%s\\t%T@\\t%P\\n' 2>/dev/null | head -n {LIST_LIMIT + 1}")
    done = ssh(host, "\n".join(script) + "\ntrue\n", 300.0)
    if done.returncode != 0:
        return _failed(done)
    seen, entries = set(), []
    for line in done.stdout.decode(errors="replace").splitlines():
        root, kind, size, mtime, rel = (line.split("\t") + [""] * 5)[:5]
        name = f"{path}/{rel}".strip("/")
        if not rel or name in seen:
            continue                                  # the byte-for-byte copy came first
        seen.add(name)
        entries.append({"path": name, "kind": "dir" if kind == "d" else "file",
                        "bytes": int(size) if kind == "f" and size.isdigit() else None,
                        "written": time.strftime("%Y-%m-%d %H:%M", time.localtime(float(mtime))) if mtime else None,
                        "copy": "exact" if root.startswith("offload/") else "mirror (secrets in text redacted)"})
    entries.sort(key=lambda e: e["path"])
    return {"path": path, "entries": entries[:LIST_LIMIT], "truncated": len(entries) > LIST_LIMIT,
            "note": "archive_fetch(paths=[...]) brings files or whole folders back into your workspace"}


def answer_fetch(record: dict, member: str, rid: str, source: str = SOURCE, ssh=_ssh) -> dict:
    from hub import disk
    host, _, base = source.partition(":")
    paths = [p for p in (_clean(p) for p in record.get("paths", [])) if p]
    if not paths:
        return {"error": "name the paths to bring back (files or folders inside your workspace)"}
    places = roots(member, record["whose"])
    # what is there, and how much: a folder is taken from every place that has it (the mirror's text and
    # the moved pictures together), a file's byte-for-byte copy wins
    script = [f"cd {_remote(base)} || exit 3", "total=0"]
    for i, path in enumerate(paths):
        for j, root in enumerate(places):
            at = shlex.quote(f"{root}/{path}")
            script.append(f"if [ -e {at} ]; then n=$(du -sb {at} | cut -f1); total=$((total + n)); echo \"HAS {i} {j}\"; fi")
    script.append('echo "TOTAL $total"')
    sized = ssh(host, "\n".join(script) + "\n", 300.0)
    if sized.returncode != 0:
        return _failed(sized)
    has, total = {}, 0                                 # place index -> the paths it has
    for line in sized.stdout.decode(errors="replace").split("\n"):
        parts = line.split()
        if parts[:1] == ["HAS"]:
            has.setdefault(int(parts[2]), []).append(paths[int(parts[1])])
        elif parts[:1] == ["TOTAL"]:
            total = int(parts[1])
    found = {p for wanted in has.values() for p in wanted}
    missing = [p for p in paths if p not in found]
    if not found:
        return {"error": "none of these paths is in the archive", "not_in_the_archive": missing,
                "note": "archive_list shows what is there; a file written in the last hours may not have been archived yet "
                        "and is then still in your workspace"}
    free = disk.free_gb()
    # A transfer that cannot fit must not start: a full disk stops the arms' servers and everything else.
    if total / 1e9 > free - disk.STAGE_MIN_GB:
        return {"error": f"{total / 1e9:.1f} GB does not fit: this machine has {free:.1f} GB free and the hub keeps "
                         f"{disk.STAGE_MIN_GB:.0f} GB. Fetch a smaller part (archive_list shows sizes).",
                "bytes": total}
    staged = FETCHED / rid
    staged.mkdir(parents=True, exist_ok=True)
    for j in sorted(has, reverse=True):                # the mirror first, the byte-for-byte copy over it
        tar = subprocess.Popen(["tar", "-C", str(staged), "-xf", "-"], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        sent = ssh(host, f"cd {_remote(base)}/{shlex.quote(places[j])} && tar -cf - -- "
                         + " ".join(shlex.quote(p) for p in has[j]) + "\n", 3600.0, stdout=tar.stdin)
        _, tar_err = tar.communicate(timeout=600)
        if sent.returncode != 0 or tar.returncode != 0:
            shutil.rmtree(staged, ignore_errors=True)
            return {"error": f"the transfer failed (ssh {sent.returncode}, tar {tar.returncode}): "
                             f"{(sent.stderr + tar_err).decode(errors='replace').strip()[-200:]}"}
    _hand_over(staged, member)
    files = sum(1 for p in staged.rglob("*") if p.is_file())
    exact = set(has.get(0, [])) if places[0].startswith("offload/") else set()
    return {"staged": str(staged), "files": files, "bytes_at_most": total, "not_in_the_archive": missing,
            "copies": {p: ("exact" if p in exact else "mirror (secrets in text redacted)") for p in sorted(found)}}


def _hand_over(staged: Path, member: str) -> None:
    """The staging folder is for the member who asked and nobody else (state/ is open to every member)."""
    try:
        if not member or pwd.getpwnam(member).pw_uid == os.getuid():
            return
    except KeyError:
        return                                        # a member under the hub's workspaces/: the operator's account
    subprocess.run(["setfacl", "-R", "-b", str(staged)], capture_output=True)
    subprocess.run(["chmod", "-R", "u=rwX,go=", str(staged)], capture_output=True)
    subprocess.run(["setfacl", "-R", "-m", f"u:{member}:rwX", str(staged)], capture_output=True)


def answer(path: Path, source: str = SOURCE, ssh=_ssh) -> dict:
    """Answer one request file; the answer is written beside it."""
    rid = path.stem
    try:
        record = json.loads(path.read_text())
        member = _requester(path, record)
        record["whose"] = BENCH if record.get("whose") == BENCH else member      # one's own, or the bench's
        if not member or not member.replace("_", "").replace("-", "").isalnum():
            out = {"error": "could not tell whose request this is"}
        elif not source:
            out = {"error": NO_ARCHIVE}
        elif record.get("op") == "list":
            out = answer_list(record, member, source, ssh)
        elif record.get("op") == "fetch":
            out = answer_fetch(record, member, rid, source, ssh)
        else:
            out = {"error": f"unknown request {record.get('op')!r}"}
        out = {"id": rid, "member": member, "whose": record["whose"], "op": record.get("op"), **out}
    except Exception as exc:                            # noqa: BLE001 - every request gets an answer
        out = {"id": rid, "error": f"{type(exc).__name__}: {exc}"[:300]}
    out["answered_s"] = round(time.time(), 1)
    tmp = path.with_name(f".{rid}.done.tmp")
    tmp.write_text(json.dumps(out))
    _hand_over(tmp, out.get("member") or "")
    os.replace(tmp, path.with_name(f"{rid}.done.json"))
    path.unlink(missing_ok=True)
    return out


def sweep(now: float | None = None) -> None:
    """Old answers and staging folders nobody collected."""
    now = now or time.time()
    for folder, pattern in ((REQUESTS, "*.done.json"), (FETCHED, "*")):
        if not folder.is_dir():
            continue
        for path in folder.glob(pattern):
            try:
                if now - path.stat().st_mtime > ANSWER_KEPT_S:
                    shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
            except OSError:
                pass


def watch(poll_s: float = 1.0) -> None:
    REQUESTS.mkdir(parents=True, exist_ok=True)
    FETCHED.mkdir(parents=True, exist_ok=True)
    last_sweep = 0.0
    while True:
        for path in sorted(p for p in REQUESTS.glob("*.json") if not p.name.endswith(".done.json")):
            out = answer(path)
            print(json.dumps({k: out.get(k) for k in ("id", "member", "whose", "op", "files", "bytes_at_most", "error")
                              if out.get(k) is not None}), flush=True)
        if time.time() - last_sweep > 600:
            sweep()
            last_sweep = time.time()
        time.sleep(poll_s)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--watch", action="store_true")
    p.add_argument("action", nargs="?", choices=["list", "fetch"])
    p.add_argument("paths", nargs="*")
    p.add_argument("--member", default="")
    p.add_argument("--whose", default="")
    p.add_argument("--recursive", action="store_true")
    a = p.parse_args()
    if a.watch:
        watch()
        return 0
    from hub import identity, workspace
    member = a.member or identity.current_member() or identity.operator_member()
    if a.action == "list":
        print(json.dumps(list_archived(member, a.paths[0] if a.paths else "", a.whose, a.recursive), indent=1))
    elif a.action == "fetch":
        print(json.dumps(fetch(member, a.paths, Path(workspace.workspace_dir(member)), a.whose), indent=1))
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
