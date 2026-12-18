"""Read-only Piper knowledge retrieval. No hub import, hardware or model call."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
AUDIT = Path.home() / ".local/state/so101-control/knowhow.jsonl"
ALIASES = {
    "フラスコ": "flask grasp", "チューブ": "tube grasp",
    "掴": "grasp contact", "持": "grasp lift", "把持": "grasp contact",
    "空振り": "empty recovery contact", "ずれ": "displaced recovery calibration",
    "片指": "per_finger contact recovery", "カメラ": "camera calibration",
    "補正": "calibration empirical", "回転": "roll alignment",
    "向き": "alignment orientation", "速": "latency api",
    "時間": "latency api", "置く": "place release", "置いて": "place release", "閉": "contact closure",
    "横置き": "flask level orientation",
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def terms(query):
    expanded = str(query).lower()
    for word, aliases in ALIASES.items():
        if word in query:
            expanded += " " + aliases
    return set(re.findall(r"[a-z0-9]+", expanded))


def _index(workspace):
    """Index metadata, not a claim that an LLM read all underlying sources."""
    entries, errors = [], []
    for path in sorted((workspace / "wetrobo-hub/methods").glob("*/method.json")):
        try:
            item = json.loads(path.read_text())
            entries.append({
                "id": "method:" + path.parent.name, "title": item.get("name", path.parent.name),
                "tags": item.get("tags", []), "status": item.get("status", "unknown"),
                "summary": item.get("what", ""), "verdict": item.get("verdict", ""),
                "source": str(path), "detail": str(path.parent / "METHOD.md"),
            })
        except (OSError, ValueError) as exc:
            errors.append({"source": str(path), "error": str(exc)})
    for path in sorted((workspace / "wetrobo-jev/skills").glob("*/SKILL.md")):
        try:
            text = path.read_text()
            name = re.search(r"^name:\s*(.+)$", text, re.M)
            description = re.search(r"^description:\s*(.+)$", text, re.M)
            entries.append({
                "id": "skill:" + path.parent.name,
                "title": name[1] if name else path.parent.name,
                "tags": [], "status": "source instructions; not SO101 validation",
                "summary": description[1] if description else "",
                "verdict": "", "source": str(path), "detail": str(path),
            })
        except OSError as exc:
            errors.append({"source": str(path), "error": str(exc)})
    return entries, errors


def retrieve(query, *, limit=4, workspace=WORKSPACE, audit_path=AUDIT):
    """Return bounded adapted lessons and source matches; never run their code."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("A task or failure description is required")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 8:
        raise ValueError("limit must be 1..8")
    workspace = Path(workspace)
    words = terms(query)
    cards = json.loads((ROOT / "piper_knowhow.json").read_text())["lessons"]
    ranked = []
    for card in cards:
        overlap = words & terms(" ".join(card["tags"]))
        if overlap:
            priority = 2 if card["id"] == "per_finger" and "grasp" in words else 0
            ranked.append((len(overlap) + priority, card))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    selected = []
    for _, card in ranked[:limit]:
        item = dict(card)
        sources = []
        for source in card["sources"]:
            path = workspace / source["path"]
            current = digest(path) if path.is_file() else None
            sources.append({**source, "path": str(path),
                            "unchanged": current == source["sha256"]})
        item["sources"] = sources
        item["adaptation_current"] = all(s["unchanged"] for s in sources)
        if not item["adaptation_current"]:
            item["action"] = "Source changed or missing; inspect it before applying this summary."
        selected.append(item)
    entries, errors = _index(workspace)

    def score(item):
        identity = terms(item["title"] + " " + " ".join(item["tags"]))
        body = terms(item["summary"] + " " + item["verdict"])
        return 3 * len(words & identity) + len(words & body)

    hits = sorted((e for e in entries if score(e)), key=lambda e: (-score(e), e["id"]))
    matches = [{**e, "summary": e["summary"][:350], "verdict": e["verdict"][:250]}
               for e in hits[:min(limit, 3)]]
    result = {
        "query": query, "lessons": selected, "source_matches": matches,
        "catalog": {"methods": sum(e["id"].startswith("method:") for e in entries),
                    "skills": sum(e["id"].startswith("skill:") for e in entries),
                    "errors": errors,
                    "live_lesson_database": (
                        "present but not indexed by this adapter"
                        if (workspace / "wetrobo-hub/state/hub.sqlite").exists()
                        else "not present in this local checkout")},
        "scope": "Piper procedures adapted to SO101; metadata retrieval is not full-source reading or robot validation.",
    }
    if audit_path is not None:
        try:
            path = Path(audit_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as stream:
                stream.write(json.dumps({
                    "unix_s": time.time(), "event": "retrieved", "query": query,
                    "lesson_ids": [c["id"] for c in selected],
                    "source_ids": [c["id"] for c in matches],
                    "catalog": result["catalog"],
                }, ensure_ascii=False) + "\n")
        except OSError as exc:
            result["audit_error"] = str(exc)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--limit", type=int, default=4)
    args = parser.parse_args()
    print(json.dumps(retrieve(args.query, limit=args.limit), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
