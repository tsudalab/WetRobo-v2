"""Bring what works from a member's workspace into the hub's api/ — requested by
an agent and taken in at once.

An agent asks for specific paths of its workspace's current commit; the hub records
the request with the commit, the files and the result of their tests, and takes it in
immediately (operator, 2026-10-28; from 10-24 to 10-28 requests were only recorded).
approve() copies those paths from that commit into the hub's api/ and commits them
there, where every new workspace and every agent's instructions pick them up. The kit
plays no part.

    request(member, paths, summary, evidence)   agent side; taken in at once
    approve(request_id, by) / reject(...)       also by hand (rejecting after the fact)
    approve_pending(by)                          everything still pending, oldest first
    pending() / listing()
"""
from __future__ import annotations

import io
import json
import subprocess
import tarfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUESTS = ROOT / "state" / "promotions"
SHARED = ROOT / "api"             # the common tree: api/<area>/<unit>/ (hub/apitree.py)


def _git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    # A member with an account of their own owns their repository; git refuses to read a
    # repository another user owns ("dubious ownership") unless told it is meant to.
    return subprocess.run(["git", "-c", f"safe.directory={cwd}", *args], cwd=str(cwd), capture_output=True,
                          text=True, check=check, timeout=300)


def _tests_for(workspace: Path, paths: list[str]) -> dict:
    """Run the tests that live under the promoted paths, if any (pytest, quiet)."""
    tests = [p for p in paths if (workspace / p).exists()
             and any((workspace / p).rglob("test_*.py") if (workspace / p).is_dir() else [workspace / p]
                     if Path(p).name.startswith("test_") else [])]
    if not tests:
        return {"ran": False, "note": "no tests under the promoted paths"}
    out = subprocess.run(["python3", "-m", "pytest", "-q", *tests], cwd=str(workspace),
                         capture_output=True, text=True, timeout=600)
    return {"ran": True, "ok": out.returncode == 0, "tail": (out.stdout + out.stderr).strip()[-600:]}


def request(member: str, paths: list[str], summary: str, evidence: str = "", base: dict | None = None,
            start_here: dict | None = None, ws: Path | None = None, run_tests: bool = True) -> dict:
    """Record a request for these paths of the member's current commit to go into the common tree. `base`
    (unit -> the common unit's id the member built on) comes with an automatic offer: approve() then leaves
    out a unit the common tree changed meanwhile. `start_here` ({"want": the job in plain words, "how": the
    call}) becomes the unit's row in its area's "Start here", where agents are told of it (hub/notice.py)."""
    from hub import workspace
    ws = Path(ws) if ws is not None else Path(workspace.workspace_dir(member))     # ws: the hub's own copy (sweep)
    if not ws.is_dir():
        raise FileNotFoundError(f"{member} has no workspace")
    if not paths:
        raise ValueError("name the paths to promote (a skill directory, a module, its tests)")
    dirty = _git(["status", "--porcelain", "--", *paths], ws).stdout.strip()
    if dirty:
        raise RuntimeError(f"commit these first; uncommitted: {dirty[:300]}")
    commit = _git(["rev-parse", "HEAD"], ws).stdout.strip()
    files = _git(["ls-tree", "-r", "--name-only", commit, "--", *paths], ws).stdout.strip().splitlines()
    if not files:
        return {"requested": False, "note": "none of these paths are in your current commit"}
    REQUESTS.mkdir(parents=True, exist_ok=True)
    rid = f"{time.strftime('%Y%m%d')}-{member}-{uuid.uuid4().hex[:6]}"
    record = {"id": rid, "member": member, "workspace": str(ws), "commit": commit, "paths": paths,
              "files": files[:400], "summary": summary.strip(), "evidence": evidence.strip(),
              "tests": _tests_for(ws, paths) if run_tests else {"ran": False, "note": "taken by the hub's sweep"},
              "status": "pending", **({"base": base} if base else {}),
              **({"start_here": {k: str(start_here.get(k) or "") for k in ("want", "how")}}
                 if start_here and start_here.get("want") else {}),
              "requested": time.strftime("%Y-%m-%d %H:%M"), "requested_s": time.time()}
    (REQUESTS / f"{rid}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    # Taken in at once (operator, 2026-10-28: "take a request in as soon as it arrives").
    try:
        taken = approve(rid, "hub (automatic)", "taken in at request")
    except Exception as exc:                            # noqa: BLE001 - the request stands, pending
        return {"requested": True, "id": rid, "files": len(files), "tests": record["tests"],
                "taken_in": False, "note": f"recorded but could not be taken in: {str(exc)[:200]}"}
    return {"requested": True, "id": rid, "files": len(files), "tests": record["tests"], "taken_in": True,
            "hub_commit": taken.get("hub_commit"), "note": "taken into the hub's api/"}


def offer_changed(member: str) -> dict:
    """What release_arm does for sharing (hub/commontree.py): every unit of the member's workspace that is
    finished enough (a SKILL.md or tests) and differs from the common tree is requested, to be taken in at once.
    A unit the common tree changed meanwhile is not sent — neither side is overwritten — and is named."""
    from hub import commontree, workspace
    ws = Path(workspace.workspace_dir(member))
    if not (ws / ".git").exists() or not (ROOT / "api").is_dir():
        return {"offered": []}
    found = commontree.changed_units(ws, ROOT)
    # A unit whose code a look back changed waits here until its own step has worked on the bench once after
    # the change (hub/reflect.py; operator 2026-12-07). Its words wait with it: a unit travels whole.
    held = {}
    try:
        from hub import reflect
        held = {u: ids for u, ids in reflect.held_units(ws).items() if u in found["offer"]}
    except Exception:                                   # noqa: BLE001 - sharing goes on as before
        held = {}
    for unit in held:
        found["offer"].pop(unit, None)
    out = {"offered": sorted(found["offer"]), "differs_from_common": found["conflicts"],
           "kept_in_your_workspace": len(found["not_ready"])}
    if held:
        out["held_until_it_has_worked"] = {
            "units": {u: ids for u, ids in sorted(held.items())},
            "note": "a look back changed this unit's code and nothing on the bench has confirmed it yet, so it "
                    "stays in your workspace (your own next run uses it). It is shared once its own step has "
                    "worked on the bench: say so with unit_result(unit, 'worked') in the task that uses it, or run "
                    "a drill of it that passes (api/tasks/drill). Undo a change: python3 hub/reflect.py revert <id>."}
    if found["offer"]:
        result = request(member, sorted(found["offer"]), "shared at release (finished units of the workspace)",
                         base=found["offer"])
        out.update(request=result.get("id"), taken_in=result.get("taken_in"), note=result.get("note"))
    return out


SWEEP_S = 600.0                                         # how often the hub looks at every member's workspace
SETTLE_S = 1200.0                                       # a unit is taken once nothing in it changed for this long
MIRRORS = ROOT / "state" / "workspace_mirrors"
SWEEP_REPORT = ROOT / "state" / "sharing" / "sweep.json"     # not among the requests: every .json there is one


def sweep(members: list[str] | None = None, settle_s: float = SETTLE_S, now_s: float | None = None) -> dict:
    """Share what every member with an account of their own has built, without waiting for them to do anything
    (operator, firstbench, 2026-12-17: "make it ironclad: what he builds is shared").

    For each: the hub copies the workspace's areas as the files stand (hub/commontree.py snapshot - committed
    or not, whatever the member's git ignores) into a repository of its own, and every unit in that copy that
    differs from the common tree and has not changed for settle_s goes into the common tree: the finished ones
    as at a release, and the ones with no SKILL.md or tests too, said to be unfinished in the commit. Never
    over a unit the common tree changed meanwhile: those are reported (`differs_from_common`) for a person to
    fold together. Work that lies in no unit - a folder at the top of the workspace, a loose program - is
    filed as a unit by the copy (`filed`: where; state/sharing/placements.json chooses another place) and
    shared like the rest; in the workspace it stays where it is. Lines of the member's ignore lists that hide
    work from git are reported (`hidden_from_git`); they keep nothing from this copy.

    The copy is made every time. Taking into the common tree waits while the member holds an arm (the work is
    in the middle of a try, as before a release), and for a unit a look back changed until its step has
    worked (hub/reflect.py, as at a release). What looks like a sign-in or a key is never copied (`kept_back`).

    Only a working copy of the common tree is looked at (hub/commontree.py is_workspace): another repository
    that happens to be called ~/wetrobo - a clone of the robot kit - is nobody's workspace.

    Runs in the hub's own process (watch()), only reads the members' homes. The last report is
    state/sharing/sweep.json."""
    import pwd
    from hub import commontree, workspace
    now_s = time.time() if now_s is None else now_s
    if members is None:
        members = []
        for user in pwd.getpwall():
            try:
                if workspace.own_account(user.pw_name) and commontree.is_workspace(Path(user.pw_dir) / "wetrobo"):
                    members.append(user.pw_name)
            except OSError:                             # a home the hub may not look into (root's) is no
                continue                                # member's workspace, and no reason to stop the sweep
        members.sort()
        all_members = list(members)
    else:
        all_members = None
    report = {"when": time.strftime("%Y-%m-%d %H:%M"), "unix_s": now_s, "members": {}}
    try:                                                # the last report: what was already said, and the rows of
        before = json.loads(SWEEP_REPORT.read_text()).get("members", {})     # members not looked at this time
    except (OSError, ValueError):
        before = {}
    for member in members:
        row: dict = {}
        try:
            ws = Path(workspace.workspace_dir(member))
            if not commontree.is_workspace(ws):
                report["members"][member] = {"skipped": "no working copy of the common tree (no .common.json)"}
                continue
            mirror = MIRRORS / member
            # What this sweep took from the member earlier is what their unit is built on, until their own
            # workspace learns it at a login - as long as the common tree still has exactly that ("units").
            # And what it sent last is not sent again as long as nothing in it changed ("sent"): a unit the
            # common tree cannot be made level with (the member deleted a file it keeps) is no reason to ask
            # every ten minutes.
            taken_file = MIRRORS / f"{member}.taken.json"
            try:
                taken = json.loads(taken_file.read_text())
            except (OSError, ValueError):
                taken = {}
            taken = {"units": dict(taken.get("units") or {}), "sent": dict(taken.get("sent") or {})}
            common = commontree.common_units(ROOT)
            known = {u: i for u, i in taken["units"].items() if u in common and commontree._unit_id(common[u]) == i}
            snap = commontree.snapshot(ws, mirror, ROOT, known=known)
            copy, _ = commontree._workspace_units(mirror, ROOT)
            now_id = {u: commontree._unit_id(f) for u, f in copy.items()}
            found = commontree.changed_units(mirror, ROOT)
            unfinished = commontree.unfinished_units(mirror, ROOT)
            wanted = {**found["offer"], **unfinished}
            still = sorted(u for u in wanted if now_s - snap["newest"].get(u, 0.0) < settle_s)
            try:
                from hub import reflect
                held = sorted(u for u in reflect.held_units(ws) if u in wanted)
            except Exception:                           # noqa: BLE001 - sharing goes on as before
                held = []
            try:
                from hub import leases
                at_the_bench = leases.held_by(member)
            except Exception:                           # noqa: BLE001
                at_the_bench = []
            send = {} if at_the_bench else {u: b for u, b in wanted.items() if u not in still and u not in held
                                            and taken["sent"].get(u) != now_id.get(u)}
            row = {"commit": snap["commit"][:12], "copied": snap["copied"],
                   "outside_the_areas": commontree.outside_areas(ws, ROOT),
                   "differs_from_common": sorted(set(found["conflicts"])
                                                 | (set(found["not_ready"]) - set(unfinished))),
                   "still_being_written": still, "unfinished": sorted(u for u in send if u in unfinished),
                   **({"waits_for_the_arm_to_come_back": {"arms": at_the_bench, "units": sorted(wanted)}}
                      if at_the_bench and wanted else {}),
                   **({"held_until_it_has_worked": held} if held else {}),
                   **({"filed": snap["filed"]} if snap["filed"] else {}),
                   **({"hidden_from_git": hidden} if (hidden := commontree.hidden_from_git(ws, ROOT)) else {}),
                   **({"kept_back": dict(list(snap["kept_back"].items())[:20])} if snap["kept_back"] else {}),
                   **({"too_big": snap["too_big"][:20]} if snap["too_big"] else {}),
                   **({"unreadable": snap["unreadable"][:20]} if snap["unreadable"] else {})}
            if send:
                note = "shared by the hub's sweep as the files stood"
                if row["unfinished"]:
                    note += f"; unfinished, no SKILL.md or tests yet: {', '.join(row['unfinished'])}"
                result = request(member, sorted(send), note, base=send, ws=mirror, run_tests=False)
                row.update(offered=sorted(send), request=result.get("id"), taken_in=result.get("taken_in"),
                           note=result.get("note"))
                if result.get("requested"):
                    taken["sent"].update({u: now_id[u] for u in send if u in now_id})
                if result.get("taken_in"):              # the common unit now holds all of theirs: it is their base
                    common = commontree.common_units(ROOT)
                    taken["units"].update({u: commontree._unit_id(common[u]) for u in send if u in common and all(
                        common[u].get(path) == blob for path, blob in copy.get(u, {}).items())})
                taken_file.write_text(json.dumps(taken, indent=0, sort_keys=True) + "\n")
        except Exception as exc:                        # noqa: BLE001 - one member's trouble is not the others'
            row["error"] = f"{type(exc).__name__}: {exc}"[:300]
            row.setdefault("outside_the_areas", (before.get(member) or {}).get("outside_the_areas") or [])
        report["members"][member] = row
    for member, row in report["members"].items():       # said once, on the board every agent reads first, when
                                                        # something new can no longer be shared
        new = sorted(set(row.get("outside_the_areas") or []) - set((before.get(member) or {}).get("outside_the_areas") or []))
        if new:
            try:
                from hub import commontree, notes, workspace
                notes.post("hub", f"{member}: work in the workspace that was in no unit of the lab's areas is now "
                                  f"shared by the hub.\n"
                                  + commontree.outside_note(Path(workspace.workspace_dir(member)), ROOT), tag="sharing")
            except Exception:                           # noqa: BLE001 - the report below still says it
                pass
    try:
        SWEEP_REPORT.parent.mkdir(parents=True, exist_ok=True)
        whole = sorted(report["members"]) == all_members        # a sweep of everyone: the report is as it found them
        kept = {**report, "members": {**({} if whole else {m: r for m, r in before.items() if m not in report["members"]}),
                                      **report["members"]}}
        SWEEP_REPORT.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return report


MAX_INTAKE_TRIES = 5


def approve_pending(by: str = "hub (automatic)", note: str = "pending request taken in by the hub") -> list[dict]:
    """Take in every request still pending, oldest first, so a later request of the same
    paths ends up on top. A request that keeps failing is tried MAX_INTAKE_TRIES times and
    then left pending with its error, for a person to look at."""
    out = []
    for rec in _all():
        if rec.get("status") != "pending" or int(rec.get("intake_tries") or 0) >= MAX_INTAKE_TRIES:
            continue
        try:
            out.append(approve(rec["id"], by, note))
        except Exception as exc:                        # noqa: BLE001
            out.append({"id": rec["id"], "error": str(exc)[:200]})
            try:
                path, live = _load(rec["id"])
                live["intake_tries"] = int(live.get("intake_tries") or 0) + 1
                live["intake_error"] = str(exc)[:300]
                path.write_text(json.dumps(live, indent=1, ensure_ascii=False) + "\n")
            except OSError:
                pass
    return out


def watch(interval_s: float = 30.0) -> None:
    """The operator's side of automatic intake. A member with an account of their own
    cannot write the hub's api/, so their request is recorded but not taken in at
    request; this loop, in the hub's own process, takes it in within interval_s."""
    swept_s, said = 0.0, {}
    while True:
        for r in approve_pending(note="taken in by the hub for a member who cannot write shared/"):
            print(json.dumps(r, ensure_ascii=False)[:300], flush=True)
        if time.time() - swept_s >= SWEEP_S:            # and what no member asked to share (sweep())
            swept_s = time.time()
            try:
                for member, row in sweep()["members"].items():
                    what = {k: row.get(k) for k in ("offered", "outside_the_areas", "differs_from_common",
                                                     "hidden_from_git", "kept_back", "error") if row.get(k)}
                    if what and (row.get("offered") or said.get(member) != what):     # the same trouble, once
                        print(json.dumps({"sweep": member, **row}, ensure_ascii=False)[:400], flush=True)
                    said[member] = what
            except Exception as exc:                    # noqa: BLE001 - never a reason to stop taking work in
                print(json.dumps({"sweep_error": str(exc)[:200]}), flush=True)
        try:                                            # and what members' processes may not do themselves
            from hub import slackpost
            for r in slackpost.flush_queue():
                print(json.dumps({"slack": r}, ensure_ascii=False)[:300], flush=True)
        except Exception as exc:                        # noqa: BLE001 - never a reason to stop taking work in
            print(json.dumps({"slack_queue_error": str(exc)[:200]}), flush=True)
        try:                                            # an area a member opened (hub/areas.py)
            from hub import areas
            for name in areas.take_in_pending():
                print(json.dumps({"area": name, "added": True}), flush=True)
        except Exception as exc:                        # noqa: BLE001
            print(json.dumps({"area_error": str(exc)[:200]}), flush=True)
        try:                                            # a member's claim shows in api/CREDITS.md
            from hub import credits
            if credits.refresh_table():
                print(json.dumps({"credits": "api/CREDITS.md rewritten"}), flush=True)
        except Exception as exc:                        # noqa: BLE001
            print(json.dumps({"credits_error": str(exc)[:200]}), flush=True)
        time.sleep(interval_s)


def _load(rid: str) -> tuple[Path, dict]:
    path = REQUESTS / f"{rid}.json"
    if not path.is_file():
        raise FileNotFoundError(f"no promotion request {rid}")
    return path, json.loads(path.read_text())


def _under(path: str, root: str) -> bool:
    path, root = path.rstrip("/"), root.rstrip("/")
    return path == root or path.startswith(root + "/")


def _all() -> list[dict]:
    if not REQUESTS.is_dir():
        return []
    recs = [json.loads(f.read_text()) for f in REQUESTS.glob("*.json")]
    return sorted(recs, key=lambda r: float(r.get("requested_s") or 0))


def common_path(path: str) -> str:
    """A workspace path at its place in the common tree (hub/apitree.common_path)."""
    from hub import apitree
    return apitree.common_path(path, SHARED)


def approve(rid: str, by: str, note: str = "") -> dict:
    """Copy the requested paths from the requested commit into the hub's api/ and commit."""
    from hub import notes
    path, rec = _load(rid)
    if rec["status"] != "pending":
        raise RuntimeError(f"{rid} is {rec['status']}")
    ws = Path(rec.get("workspace") or "")
    left_out = []
    if rec.get("base"):                                  # an automatic offer: never over a newer common unit
        from hub import commontree
        left_out = [u for u in rec["paths"] if not commontree.still_base(u, rec["base"].get(u, ""), ROOT)]
        rec["paths"] = [u for u in rec["paths"] if u not in left_out]
        rec["left_out_changed_meanwhile"] = left_out
        if not rec["paths"]:
            rec.update(status="approved", approved_by=by, approved=time.strftime("%Y-%m-%d %H:%M"),
                       approval_note="nothing taken: the common tree changed meanwhile")
            path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
            return {"approved": rid, "files": [], "left_out_changed_meanwhile": left_out}
    archive = subprocess.run(["git", "-c", f"safe.directory={ws}", "archive", rec["commit"], "--", *rec["paths"]], cwd=str(ws),
                             capture_output=True, timeout=300)
    if archive.returncode != 0:
        raise RuntimeError(f"could not read {rec['commit'][:12]} in {ws}: {archive.stderr.decode()[-200:]}")
    SHARED.mkdir(exist_ok=True)
    placed = set()
    keep = None
    if rec.get("base"):                                  # an automatic offer: the unit's working material, not the
        from hub import commontree                       # run records beside it (hub/commontree.py working())
        listing = commontree._listing(ws, rec["commit"])
        material = commontree.working_units(listing, ws)
        keep = {f"{u}/{p}" for u in rec["paths"] if u in material for p in material[u]}
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tf:
        for member in tf.getmembers():
            if keep is not None and "/".join(member.name.split("/")[:2]) in listing and \
                    (not member.isfile() or member.name not in keep):
                continue                                # (a kept file's folders are made as it is written)
            member.name = common_path(member.name)      # where it belongs in the common tree
            # What was placed is what the files say. The archive also lists the folders above them ("models/"), and
            # counting those made every promotion's commit take along whatever else was waiting in the same area:
            # 2026-12-18, the hub's first sweep committed eight method records of four other units under the name
            # of the member whose unit it was taking in.
            if member.isfile():
                placed.add(member.name.split("/")[0] if "/" not in member.name else "/".join(member.name.split("/")[:2]))
            tf.extract(member, SHARED, filter="data")
    if rec.get("start_here") and placed:
        units = sorted(u for u in placed if "/" in u)
        if units and add_start_here(units[0], rec["start_here"]["want"], rec["start_here"]["how"]):
            placed.add(f"{units[0].split('/')[0]}/README.md")
    _git(["add", "--", *sorted(str(Path("api") / p) for p in placed)], ROOT, check=False)
    staged = _git(["diff", "--cached", "--name-only", "--", "api"], ROOT).stdout.strip()
    if staged:
        from hub import registry
        _git(["-c", f"user.name={rec['member']}", "-c",
              f"user.email={rec['member']}@{registry.site().get('name') or 'hub'}", "commit", "-q",
              "-m", f"Promote from {rec['member']}: {', '.join(rec['paths'])}\n\n{rec['summary']}\n\n"
                    f"Requested {rec['requested']} as {rid} from {rec['commit'][:12]}; approved by {by}.",
              "--", *sorted(str(Path("api") / p) for p in placed)], ROOT)   # only what this request placed: the
        rec["hub_commit"] = _git(["rev-parse", "HEAD"], ROOT).stdout.strip()   # commit's author is the credit
        try:
            from hub import credits
            if credits.ROOT == ROOT:                    # (a test's hub in a temporary folder has no table to keep)
                credits.build(sorted(u for u in placed if "/" in u))
        except Exception:                               # noqa: BLE001 - the table is rebuilt by hand too
            pass
    rec.update(status="approved", approved_by=by, approved=time.strftime("%Y-%m-%d %H:%M"), approval_note=note)
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    notes.post(rec["member"], f"[promotion] {rid} taken into the hub's api/ by {by}: {', '.join(rec['paths'])}")
    return {"approved": rid, "hub_commit": rec.get("hub_commit"), "files": staged.splitlines()[:40]}


def add_start_here(unit: str, want: str, how: str) -> bool:
    """Add the unit's row to its area's "Start here" table (api/<area>/README.md), unless a row already offers
    it. Rows there are what agents are told of when a task is about them (hub/notice.py)."""
    area, name = unit.split("/")[0], unit.split("/")[1]
    readme = SHARED / area / "README.md"
    if not readme.is_file():
        return False

    def cell(text: str) -> str:
        return " ".join(str(text).replace("|", "/").split())

    lines = readme.read_text().split("\n")
    try:
        start = next(i for i, l in enumerate(lines) if l.strip().lower() == "## start here")
    except StopIteration:
        return False
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    table = [i for i in range(start + 1, end) if lines[i].startswith("|")]
    if not table or any(f"`{name}`" in lines[i].split("|")[2] for i in table if lines[i].count("|") >= 3):
        return False
    lines.insert(table[-1] + 1, f"| {cell(want)} | [`{name}`]({name}) | {cell(how)} |")
    readme.write_text("\n".join(lines))
    return True


def reject(rid: str, by: str, note: str = "") -> dict:
    from hub import notes
    path, rec = _load(rid)
    rec.update(status="rejected", rejected_by=by, rejection_note=note, rejected=time.strftime("%Y-%m-%d %H:%M"))
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    notes.post(by, f"[promotion] {rid} rejected by {by}: {note}")
    return {"rejected": rid}


def listing(status: str | None = None) -> list[dict]:
    if not REQUESTS.is_dir():
        return []
    out = []
    for f in sorted(REQUESTS.glob("*.json"), reverse=True):
        rec = json.loads(f.read_text())
        if status and rec.get("status") != status:
            continue
        out.append({k: rec.get(k) for k in ("id", "member", "paths", "summary", "status", "requested", "tests",
                                            "approved_by", "hub_commit", "kit_commit", "held_reason")})
    return out


def pending() -> list[dict]:
    return listing("pending")


def main() -> int:
    import argparse
    from hub import identity
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--list", action="store_true")
    p.add_argument("--approve")
    p.add_argument("--reject")
    p.add_argument("--note", default="")
    p.add_argument("--watch", action="store_true", help="take in pending requests every --interval-s (supervisor)")
    p.add_argument("--interval-s", type=float, default=30.0)
    p.add_argument("--sweep", action="store_true", help="share what every member's workspace holds now (sweep())")
    p.add_argument("--member", action="append", help="with --sweep: only this member (repeatable)")
    p.add_argument("--settle-s", type=float, default=SETTLE_S)
    a = p.parse_args()
    who = identity.current_member() or "operator"
    if a.watch:
        watch(a.interval_s)
    elif a.sweep:
        print(json.dumps(sweep(a.member, a.settle_s), indent=2, ensure_ascii=False))
    elif a.approve:
        print(json.dumps(approve(a.approve, who, a.note), indent=2, ensure_ascii=False))
    elif a.reject:
        print(json.dumps(reject(a.reject, who, a.note), indent=2, ensure_ascii=False))
    else:
        print(json.dumps(listing(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
