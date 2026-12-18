"""What the lab has tried: models, planners, perception tools — with the result.

A task that works goes into api/tasks/proven/. A *method* is what people reach for on the way:
a model (MolmoAct, Molmo2-ER), a planner, a scene tool. Those get tried, found
useful or not, superseded by a newer version, and forgotten in a session transcript
— so the next person tries them again from scratch. Each one is recorded once here,
under api/<area>/<name>/ (hub/apitree.py), beside the unit's own code:

    method.json   name, what it is, status, who tried it when, measured results,
                  verdict, what to use instead, upstream links, update notes
    METHOD.md     the same, for reading
    code/         the runnable experiment, copied from the workspace it was built in

Status is one of: tried (ran, result recorded), in_use (part of how tasks are done
here), superseded (a newer version or better method exists: see `use_instead`),
rejected (does not fit this bench or task), interrupted (not finished — says why).

The weekly refresh asks an agent to look at each method's upstream for a newer
release or successor, and appends what it finds under `updates`; nothing here is
changed by that except the notes.

    hub tools: methods, record_method, import_method
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METHODS = ROOT / "api"            # a record is api/<area>/<name>/ (hub/apitree.py), beside the unit's code
STATUSES = ("tried", "in_use", "superseded", "rejected", "interrupted")
SKIP_DIRS = {".git", "__pycache__", "vendor", "vendor_molmoact2", "node_modules", ".venv"}
# A method's record holds what is needed to run it again: code, configs, notes, small
# results. Frames, videos, depth dumps and weights stay in the workspace they came
# from (and in the archive); three imports of one experiment once copied 10 GB of
# JPEGs into methods/.
SKIP_SUFFIXES = {".tar.gz", ".tgz", ".zip", ".pt", ".safetensors", ".bin", ".ckpt", ".jpg", ".jpeg",
                 ".png", ".gif", ".webp", ".mp4", ".mov", ".avi", ".webm", ".mkv", ".npz", ".npy",
                 ".h5", ".hdf5", ".parquet", ".pkl", ".pickle"}
MAX_FILE_BYTES = 2_000_000


def _slug(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "_" for c in name.strip()).strip("_")
    while "__" in out:
        out = out.replace("__", "_")
    if not out:
        raise ValueError("a method needs a name")
    return out



def _folder(name: str, area: str | None = None) -> Path:
    """The record's folder: the unit of that name if there is one (a record sits with the skill or the scripts
    it is about), else a new unit in the given area or the one its name suggests."""
    from hub import apitree
    return apitree.unit_dir(_slug(name), area, METHODS)


STOPWORDS = {"api", "the", "a", "an", "of", "with", "and", "public", "guarded", "method", "workflow",
             "planning", "auditor", "audit", "seek", "search", "descent"}


def _tokens(name: str) -> set:
    words = re.findall(r"[a-z0-9]+", name.lower().replace("_", " ").replace("-", " "))
    words = [w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words]
    return {w for w in words if w not in STOPWORDS}


def find_similar(name: str) -> str | None:
    """The slug of a record this name most likely refers to, or None.

    Agents and the review name the same thing differently ("Guarded tool roll API",
    "Tool-roll planning", "guarded_tool_roll"); one record per method is the point.
    """
    want = _tokens(name)
    if not want:
        return None
    best, score = None, 0.0
    for path in METHODS.glob("*/*/method.json"):
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        have = _tokens(rec.get("name", path.parent.name))
        if not have:
            continue
        overlap = len(want & have) / len(want | have)
        if path.parent.name == _slug(name):
            return path.parent.name
        if overlap > score:
            best, score = path.parent.name, overlap
    return best if score >= 0.5 else None


def listing() -> list[dict]:
    """Every recorded method, newest first, with the fields that decide whether to reach for it."""
    out = []
    for path in METHODS.glob("*/*/method.json"):
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        out.append({**{k: record.get(k) for k in ("name", "what", "status", "verdict", "use_instead",
                                                    "tried_by", "tried_on", "has_code", "updated_s")},
                    "path": str(path.parent.relative_to(ROOT))})          # api/<area>/<unit>: where it is
    return sorted(out, key=lambda r: -(r.get("updated_s") or 0))


def listing_full() -> list[dict]:
    """Every record with every field, plus its slug, for the knowledge index."""
    out = []
    for path in METHODS.glob("*/*/method.json"):
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        rec["_slug"] = path.parent.name
        out.append(rec)
    return sorted(out, key=lambda r: -(r.get("updated_s") or 0))


def read(name: str) -> dict:
    path = _folder(name) / "method.json"
    if not path.is_file():
        raise KeyError(f"no method called {name}; `methods` lists them")
    record = json.loads(path.read_text())
    code = _folder(name) / "code"
    record["code_files"] = sorted(str(p.relative_to(code)) for p in code.rglob("*") if p.is_file())[:60] \
        if code.is_dir() else []
    if (code / "SHARED.json").is_file():
        record["code_shared_files"] = f"{len(json.loads((code / 'SHARED.json').read_text()))} more, held by " \
                                      f"other records (code/SHARED.json says where)"
    record["path"] = str(_folder(name))
    return record


def record(name: str, what: str, status: str, author: str, results: str = "", verdict: str = "",
           use_instead: str = "", upstream: list[str] | None = None, setup: str = "",
           tried_on: str = "", tags: list[str] | None = None, entry: str = "", area: str = "") -> dict:
    """Create or update a method's record. Fields given replace; others are kept. A new record goes beside
    the unit of the same name if there is one, else into `area` (api/AREAS.json) or the one its name suggests."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    folder = _folder(name, area or None)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "method.json"
    old = json.loads(path.read_text()) if path.is_file() else {"created_s": time.time(), "updates": []}
    # A record is one method's identity plus its unfolding history. The first author's
    # name and description stay; a later caller's `what` becomes a note, and earlier
    # results and verdicts are kept under `history` when new ones replace them.
    new = {**old, "status": status, "updated_s": time.time(), "updated_by": author}
    if not old.get("name"):
        new["name"] = name.strip()
    if not old.get("what"):
        new["what"] = what.strip()
    elif what.strip() and what.strip() != old["what"]:
        new.setdefault("updates", []).append({"when": time.strftime("%Y-%m-%d"), "by": author,
                                              "note": "what (as this caller put it): " + what.strip()[:400]})
    for key, value in (("results", results), ("verdict", verdict), ("use_instead", use_instead),
                       ("setup", setup), ("tried_on", tried_on)):
        if value and value.strip() != old.get(key, ""):
            if old.get(key) and key in ("results", "verdict", "setup"):
                new.setdefault("history", []).append({"when": time.strftime("%Y-%m-%d"), "by": old.get("updated_by"),
                                                      "field": key, "text": old[key][:1500]})
            new[key] = value.strip()
    if upstream:
        new["upstream"] = list(dict.fromkeys((old.get("upstream") or []) + list(upstream)))
    if tags:
        new["tags"] = sorted(set((old.get("tags") or []) + list(tags)))
    if entry:
        new["entry"] = entry.strip()                   # how to run it, relative to code/
    new.setdefault("tried_by", author)
    new.setdefault("tried_on", time.strftime("%Y-%m-%d"))
    new["has_code"] = (folder / "code").is_dir()
    path.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n")
    (folder / "METHOD.md").write_text(render(new))
    return {"recorded": str(folder), "status": status}


def add_update(name: str, note: str, author: str = "review") -> None:
    """Append what a refresh found (a newer release, a successor); the record itself is kept."""
    path = _folder(name) / "method.json"
    rec = json.loads(path.read_text())
    rec.setdefault("updates", []).append({"when": time.strftime("%Y-%m-%d"), "by": author, "note": note.strip()})
    rec["last_checked"] = time.strftime("%Y-%m-%d")
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    (path.parent / "METHOD.md").write_text(render(rec))


def _stored_hashes(exclude: str) -> dict[str, str]:
    """md5 -> "<record>/code/<rel>" over every other record's code, so a method built
    on an experiment already on record stores only what is new to it."""
    import hashlib
    out = {}
    for folder in sorted(p.parent for p in METHODS.glob("*/*/method.json")):
        if folder.name == exclude or not (folder / "code").is_dir():
            continue
        for path in (folder / "code").rglob("*"):
            if path.is_file() and not path.is_symlink():
                digest = hashlib.md5(path.read_bytes()).hexdigest()
                out.setdefault(digest, f"{folder.name}/code/{path.relative_to(folder / 'code')}")
    return out


def import_code(name: str, source: Path) -> dict:
    """Copy an experiment directory into methods/<name>/code, without the heavy parts.

    Vendored repositories, archives, model weights, images and files over 2 MB stay
    where they are; the record names the source so they can be found. A file
    identical to one another record already holds is not copied again: the record's
    code/SHARED.json points at it, so a third method built on the flask-cycles tree
    adds its own seven files, not another 1,500.
    """
    import hashlib
    source = Path(source)
    if not source.is_dir():
        raise FileNotFoundError(f"{source} is not a directory")
    slug = _slug(name)
    target = _folder(slug) / "code"
    if target.exists():
        shutil.rmtree(target)
    stored = _stored_hashes(slug)
    copied, skipped, shared = 0, [], {}
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix in SKIP_SUFFIXES or "".join(path.suffixes[-2:]) in SKIP_SUFFIXES \
                or path.stat().st_size > MAX_FILE_BYTES:
            skipped.append(str(rel))
            continue
        elsewhere = stored.get(hashlib.md5(path.read_bytes()).hexdigest())
        if elsewhere:
            shared[str(rel)] = elsewhere
            continue
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target / rel)
        copied += 1
    target.mkdir(parents=True, exist_ok=True)
    if shared:
        (target / "SHARED.json").write_text(json.dumps(shared, indent=0, sort_keys=True) + "\n")
    path = _folder(slug) / "method.json"
    if path.is_file():
        rec = json.loads(path.read_text())
        rec["has_code"] = True
        rec["code_from"] = str(source)
        rec["code_skipped"] = skipped[:20]
        rec["code_shared"] = _shared_summary(shared)
        path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
        (path.parent / "METHOD.md").write_text(render(rec))
    return {"copied": copied, "shared_with_other_records": len(shared), "skipped": skipped[:20], "to": str(target)}


def _shared_summary(shared: dict[str, str]) -> dict:
    """Which records hold the files this one shares, and how many each."""
    counts: dict[str, int] = {}
    for where in shared.values():
        counts[where.split("/code/")[0]] = counts.get(where.split("/code/")[0], 0) + 1
    return counts


def dedupe(name: str) -> dict:
    """Apply the sharing rule to a record imported before it existed: files identical
    to another record's are removed and listed in code/SHARED.json instead."""
    import hashlib
    slug = _slug(name)
    code = _folder(slug) / "code"
    if not code.is_dir():
        return {"removed": 0}
    stored = _stored_hashes(slug)
    shared = json.loads((code / "SHARED.json").read_text()) if (code / "SHARED.json").is_file() else {}
    removed = 0
    for path in sorted(code.rglob("*")):
        if not path.is_file() or path.name == "SHARED.json":
            continue
        elsewhere = stored.get(hashlib.md5(path.read_bytes()).hexdigest())
        if elsewhere:
            shared[str(path.relative_to(code))] = elsewhere
            path.unlink()
            removed += 1
    for folder in sorted((d for d in code.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts)):
        if not any(folder.iterdir()):
            folder.rmdir()
    if shared:
        (code / "SHARED.json").write_text(json.dumps(shared, indent=0, sort_keys=True) + "\n")
    path = _folder(slug) / "method.json"
    if path.is_file():
        rec = json.loads(path.read_text())
        rec["code_shared"] = _shared_summary(shared)
        path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
        (path.parent / "METHOD.md").write_text(render(rec))
    return {"removed": removed, "shared": len(shared)}


def render(rec: dict) -> str:
    lines = [f"# {rec['name']}", "", f"**Status: {rec['status']}**"
             + (f" — use instead: {rec['use_instead']}" if rec.get("use_instead") else ""), "",
             rec.get("what", ""), ""]
    for key, title in (("reuse", "How to reuse it"), ("setup", "Setup"), ("results", "Measured results"),
                       ("verdict", "Verdict")):
        if rec.get(key):
            lines += [f"## {title}", "", rec[key], ""]
    if rec.get("history"):
        lines += ["## Earlier results and verdicts", ""] + [
            f"- {h['when']} ({h.get('by') or '?'}, {h['field']}): {h['text'][:500]}" for h in rec["history"]] + [""]
    lines += [f"Tried by {rec.get('tried_by')} on {rec.get('tried_on')}; last updated by "
              f"{rec.get('updated_by')} {time.strftime('%Y-%m-%d', time.localtime(rec.get('updated_s', 0)))}."]
    if rec.get("code_from"):
        lines += [f"Code in `code/` (from `{rec['code_from']}`"
                  + (f"; left behind: {', '.join(rec['code_skipped'])}" if rec.get("code_skipped") else "") + ")."]
    if rec.get("code_shared"):
        lines += ["Files identical to another record's are not copied; `code/SHARED.json` maps each to "
                  "where it is: " + ", ".join(f"{n} in `methods/{r}/code/`" for r, n in rec["code_shared"].items()) + "."]
    if rec.get("upstream"):
        lines += ["", "## Upstream", ""] + [f"- {u}" for u in rec["upstream"]]
    if rec.get("updates"):
        lines += ["", "## Update notes (from the weekly refresh)", ""] + \
                 [f"- {u['when']} ({u['by']}): {u['note']}" for u in rec["updates"]]
    return "\n".join(lines) + "\n"


def markdown() -> str:
    """The section of the agent's instructions: what was tried, and what to use now."""
    rows = listing()
    if not rows:
        return ""
    lines = ["## Methods the lab has tried (index)", "",
             "One line each; the full record — setup, measured results, verdict, update notes, "
             "code files — is `methods` (name=...) when you need it. Record what you try with "
             "`record_method`.", ""]
    for r in rows:
        line = f"- **{r['name']}** — {r['status']}"
        if r.get("use_instead"):
            line += f" → use {r['use_instead'][:60]}"
        text = (r.get("verdict") or r.get("what") or "").split(". ")[0]
        lines.append(f"{line}: {text[:140]}")
    return "\n".join(lines) + "\n"


def refresh_due(days: float = 7.0) -> list[dict]:
    """Methods whose upstream has not been looked at for a week."""
    out = []
    for path in METHODS.glob("*/*/method.json"):
        rec = json.loads(path.read_text())
        if not rec.get("upstream"):
            continue
        last = rec.get("last_checked")
        try:
            age = (time.time() - time.mktime(time.strptime(last, "%Y-%m-%d"))) / 86400 if last else 1e9
        except ValueError:
            age = 1e9
        if age >= days:
            out.append(rec)
    return out
