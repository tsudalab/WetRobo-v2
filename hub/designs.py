"""Printed tools the bench could use: proposed from failures, handed to a printer.

A task fails for want of a part more often than for want of a better plan: fingers
that cannot hold a 30 mm transparent flask, a cradle that would keep it upright, a
camera bracket, a cap tool. The review proposes such parts when a failure's cause is
a tool or fixture limitation, in the same frame as the rest of what the lab knows
(kind `design`), and each proposal is also a *request* that another machine — one
with Blender and a Bambu Lab printer, run by its own Claude session — can pick up,
model, slice and print.

    api/parts/<slug>/design.json   the proposal: problem, part, dimensions, how it
                                 mounts, how to test it, evidence, status
    api/parts/<slug>/DESIGN.md     the same, for reading
    api/parts/<slug>/parts/        what comes back: STL/3MF/STEP, print settings, photos
    state/design_requests/       one JSON per proposal still to be made (the outbox the
                                 printer side polls); removed when parts arrive

Status: proposed → modelled → printed → tested (with the measured result) or dropped.
Nothing prints on its own unless site/registry/site.json says "auto_print": true; until
then a proposal waits for a person to set it to "approved".

Dimensions come from what the hub has measured — the object catalogue, the gripper's
geometry in site/arms/<arm>.json, the calibration — never guessed, and the record names
where each number came from. A fit check in MuJoCo (the kit's scene with the part's
mesh on the gripper) is a step the printer side can run before printing; what it
cannot tell — grip on glass, flex, friction — the first real trial does.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGNS = ROOT / "api" / "parts"
REQUESTS = ROOT / "state" / "design_requests"
STATUSES = ("proposed", "approved", "modelled", "printed", "tested", "dropped")


def _slug(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "_" for c in name.strip()).strip("_")
    while "__" in out:
        out = out.replace("__", "_")
    if not out:
        raise ValueError("a design needs a name")
    return out


def _auto_print() -> bool:
    try:
        return bool(json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("auto_print"))
    except (OSError, ValueError):
        return False


TARGETS = ("tool", "consumable")


def propose(name: str, author: str, problem: str, part: str, dims_mm: dict | None = None,
            mount: str = "", test: str = "", evidence: str = "", sources: dict | None = None,
            tags: list | None = None, target: str = "tool") -> dict:
    """Record a part worth printing, with where every dimension came from.

    `target`: "tool" mounts on the gripper or the bench; "consumable" is the shape of
    the consumable itself (a flask, a dish, a tube). Parts that attach to a consumable
    are refused: fitting pieces to every flask is not practical — the consumable's own
    form is what gets proposed, keeping what makes it usable (material, cap, sterility).
    """
    if target not in TARGETS:
        raise ValueError(f"target must be one of {TARGETS}")
    text = f"{part} {mount}".lower()
    if target == "tool" and any(w in text for w in ("onto the flask", "on the flask", "to the flask", "onto the dish",
                                                     "on the dish", "to the dish", "around the flask", "clip on the")):
        raise ValueError("a tool must not attach to a consumable; propose the consumable's own shape "
                         "instead (target='consumable')")
    folder = DESIGNS / _slug(name)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "design.json"
    old = json.loads(path.read_text()) if path.is_file() else {"created_s": time.time(), "history": []}
    rec = {**old, "name": name.strip(), "slug": _slug(name), "problem": problem.strip(), "part": part.strip(),
           "dims_mm": dims_mm or old.get("dims_mm") or {}, "mount": mount or old.get("mount", ""),
           "test": test or old.get("test", ""), "evidence": evidence or old.get("evidence", ""),
           "sources": sources or old.get("sources") or {}, "tags": sorted(set((old.get("tags") or []) + (tags or []))),
           "target": target,
           "author": old.get("author", author), "updated_s": time.time(),
           "status": old.get("status") or ("approved" if _auto_print() else "proposed")}
    rec["history"].append({"when": time.strftime("%Y-%m-%d %H:%M"), "by": author, "status": rec["status"]})
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    (folder / "DESIGN.md").write_text(render(rec))
    _sync_request(rec)
    return {"recorded": str(folder), "status": rec["status"],
            "note": "waits for a person to approve" if rec["status"] == "proposed" else "queued for the printer side"}


def set_status(name: str, status: str, who: str, note: str = "", result: dict | None = None) -> dict:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    path = DESIGNS / _slug(name) / "design.json"
    rec = json.loads(path.read_text())
    rec["status"] = status
    rec["history"].append({"when": time.strftime("%Y-%m-%d %H:%M"), "by": who, "status": status, "note": note[:300]})
    if result:
        rec["result"] = result
    rec["updated_s"] = time.time()
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    (path.parent / "DESIGN.md").write_text(render(rec))
    _sync_request(rec)
    return {"name": rec["name"], "status": status}


def receive_parts(name: str, source: Path, who: str, note: str = "") -> dict:
    """Files from the printer side (STL/3MF/STEP, settings, photos) into parts/."""
    folder = DESIGNS / _slug(name) / "parts"
    folder.mkdir(parents=True, exist_ok=True)
    copied = 0
    for p in Path(source).rglob("*"):
        if p.is_file() and p.stat().st_size < 50_000_000:
            (folder / p.relative_to(source)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, folder / p.relative_to(source))
            copied += 1
    set_status(name, "modelled", who, note or f"{copied} files received")
    return {"files": copied, "to": str(folder)}


def _sync_request(rec: dict) -> None:
    REQUESTS.mkdir(parents=True, exist_ok=True)
    req = REQUESTS / f"{rec['slug']}.json"
    if rec["status"] in ("approved",):
        req.write_text(json.dumps({k: rec.get(k) for k in ("name", "slug", "target", "problem", "part", "dims_mm",
                                                           "mount", "test", "sources", "tags")} |
                                  {"requested_s": time.time(), "deliver_to": str(DESIGNS / rec["slug"] / "parts")},
                                  indent=1, ensure_ascii=False) + "\n")
    elif req.is_file():
        req.unlink()


def listing() -> list[dict]:
    out = []
    for path in DESIGNS.glob("*/design.json"):
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        out.append({k: rec.get(k) for k in ("name", "slug", "status", "part", "problem", "updated_s", "tags")})
    return sorted(out, key=lambda r: -(r.get("updated_s") or 0))


def read(name: str) -> dict:
    path = DESIGNS / _slug(name) / "design.json"
    if not path.is_file():
        raise KeyError(f"no design called {name}")
    rec = json.loads(path.read_text())
    parts = DESIGNS / _slug(name) / "parts"
    rec["part_files"] = sorted(str(p.relative_to(parts)) for p in parts.rglob("*") if p.is_file()) if parts.is_dir() else []
    return rec


def render(rec: dict) -> str:
    lines = [f"# {rec['name']}", "", f"**Status: {rec['status']}** · target: {rec.get('target', 'tool')}", "",
             "## Problem", "", rec["problem"], "",
             "## Part", "", rec["part"], ""]
    if rec.get("dims_mm"):
        lines += ["## Dimensions (mm)", ""] + [f"- {k}: {v}" for k, v in rec["dims_mm"].items()] + [""]
    if rec.get("sources"):
        lines += ["Where the numbers come from:", ""] + [f"- {k}: {v}" for k, v in rec["sources"].items()] + [""]
    for key, title in (("mount", "How it mounts"), ("test", "How to test it"), ("evidence", "Evidence")):
        if rec.get(key):
            lines += [f"## {title}", "", rec[key], ""]
    if rec.get("result"):
        lines += ["## Result", "", json.dumps(rec["result"], ensure_ascii=False), ""]
    lines += ["## History", ""] + [f"- {h['when']} {h['by']}: {h['status']}" + (f" — {h['note']}" if h.get("note") else "")
                                    for h in rec.get("history", [])]
    return "\n".join(lines) + "\n"


def main() -> int:
    import argparse
    import os
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="every design with its status")
    parser.add_argument("--requests", action="store_true", help="approved designs waiting for the printer side (JSON)")
    parser.add_argument("--set-status", nargs=2, metavar=("SLUG", "STATUS"))
    parser.add_argument("--note", default="")
    parser.add_argument("--deliver", nargs=2, metavar=("SLUG", "DIR"), help="copy a directory of part files into the design")
    parser.add_argument("--who", default=None)
    args = parser.parse_args()
    who = args.who or os.environ.get("WETROBO_MEMBER") or "printer"
    if args.list:
        print(json.dumps(listing(), indent=1, ensure_ascii=False))
    elif args.requests:
        REQUESTS.mkdir(parents=True, exist_ok=True)
        print(json.dumps([json.loads(p.read_text()) for p in sorted(REQUESTS.glob("*.json"))],
                         indent=1, ensure_ascii=False))
    elif args.set_status:
        print(json.dumps(set_status(args.set_status[0], args.set_status[1], who, args.note)))
    elif args.deliver:
        print(json.dumps(receive_parts(args.deliver[0], Path(args.deliver[1]), who, args.note)))
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
