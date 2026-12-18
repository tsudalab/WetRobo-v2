"""How the lab's knowledge connects: one entry to another, to code, to objects, to commits.

An entry alone says "when this, do that". What makes it usable is what it touches:
the rule it repeats or narrows, the code that now applies it, the object it is about,
the commit or run it came from. Until 2026-10-21 only 2 of 219 active entries named
another, and none named the code that applies it. Each link is one row:

    src, dst   entry ids as knowledge uses them — "241", "m:<method>", "o:<object>" —
               or outside things: "code:hub/motion.py:Arm.test_lift", "tool:check_path",
               "skill:<shared skill>", "commit:<hash>"
    rel        one of RELATIONS
    by         who made it: a person, an agent, "similarity", "identifiers", "commits"

Links made by reading text (similarity, identifiers) are suggestions with their score
in the note; a person or an agent can add, confirm or remove any link (link_knowledge).

    python3 hub/links.py --auto          # add every link the text supports
    python3 hub/links.py --of 241        # what 241 connects to
    python3 hub/links.py --stats
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub.leases import connect  # noqa: E402

RELATIONS = {
    "same": "says the same thing — two sources agree (a merge candidate)",
    "related": "about the same situation",
    "refines": "narrows, extends or corrects the other",
    "contradicts": "disagrees with the other; a person decides",
    "applied_in": "the code, tool or skill that applies it (the entry stays active)",
    "about": "the object or method it concerns",
    "from": "where it came from: a commit, a run, a benchmark",
}
SAME_ABOVE = 0.45          # text similarity: near-identical wording (#140/#162 read 0.63)
RELATED_ABOVE = 0.17       # same situation, different point (#239/#252 read 0.14-0.19)
RELATED_PER_ENTRY = 3
SHARED = ROOT / "api"


def _ensure(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS links(
        src TEXT, dst TEXT, rel TEXT, by TEXT, created_s REAL, note TEXT,
        PRIMARY KEY(src, dst, rel))""")


def add(src, dst, rel: str, by: str, note: str = "") -> bool:
    """One link; symmetric relations are stored once, smaller id first. True if new."""
    if rel not in RELATIONS:
        raise ValueError(f"relation must be one of {sorted(RELATIONS)}")
    src, dst = str(src), str(dst)
    if src == dst:
        return False
    if rel in ("same", "related", "contradicts") and _key(dst) < _key(src):
        src, dst = dst, src
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute("INSERT OR IGNORE INTO links VALUES(?,?,?,?,?,?)",
                           (src, dst, rel, by, time.time(), note[:300]))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def remove(src, dst, rel: str) -> None:
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("DELETE FROM links WHERE (src=? AND dst=? OR src=? AND dst=?) AND rel=?",
                     (str(src), str(dst), str(dst), str(src), rel))
        conn.commit()
    finally:
        conn.close()


def _key(entry_id: str):
    return (0, int(entry_id)) if entry_id.isdigit() else (1, entry_id)


def all_links() -> list[dict]:
    conn = connect()
    try:
        _ensure(conn)
        return [dict(zip(("src", "dst", "rel", "by", "created_s", "note"), row))
                for row in conn.execute("SELECT src,dst,rel,by,created_s,note FROM links")]
    finally:
        conn.close()


def of(entry_id) -> list[dict]:
    """Everything one entry connects to, from its side, with the other end's one line."""
    from hub import lessons
    me = str(entry_id)
    out = []
    for link in all_links():
        if me not in (link["src"], link["dst"]):
            continue
        other = link["dst"] if link["src"] == me else link["src"]
        rel = link["rel"]
        if rel in ("applied_in", "about", "from", "refines") and link["dst"] == me:
            rel = {"applied_in": "applies", "about": "concerned_by", "from": "source_of",
                   "refines": "refined_by"}[rel]
        item = {"id": other, "rel": rel, "by": link["by"]}
        if other.isdigit():
            try:
                row = lessons.read(int(other))
                item.update(one_line=row.get("one_line") or row.get("title"), status=row.get("status"))
            except Exception:                           # noqa: BLE001 - a deleted entry
                pass
        out.append(item)
    order = list(RELATIONS) + ["applies", "concerned_by", "source_of", "refined_by"]
    out.sort(key=lambda x: order.index(x["rel"]) if x["rel"] in order else 99)
    return out


# ---- reading the text ----------------------------------------------------------------
STOP = set("the a an and or of to in on for with is are be it its this that when not do does at by from "
           "as before after than then into one any no only can must should was were their there have has "
           "each if use used using also more less but so all".split())


def _tokens(entry: dict) -> list[str]:
    words = re.findall(r"[a-z][a-z0-9_\-]+", f"{entry['title']} {entry['one_line']} {entry['body']}".lower())
    return [w for w in words if w not in STOP and len(w) > 2] + [f"tag:{t}" for t in entry["tags"]]


def similar_pairs(entries: list[dict]) -> list[tuple[float, str, str]]:
    """TF-IDF cosine between every pair of entries (title, one line, body, tags)."""
    import numpy as np
    docs = [Counter(_tokens(e)) for e in entries]
    df = Counter(t for d in docs for t in d)
    n = len(docs)
    vocab = {t: i for i, t in enumerate(df)}
    x = np.zeros((n, len(vocab)))
    for i, d in enumerate(docs):
        for t, c in d.items():
            x[i, vocab[t]] = (1 + math.log(c)) * math.log(n / df[t])
    x /= np.linalg.norm(x, axis=1, keepdims=True) + 1e-9
    s = x @ x.T
    return [(float(s[i, j]), str(entries[i]["id"]), str(entries[j]["id"]))
            for i in range(n) for j in range(i + 1, n)]


def _code_names() -> dict[str, list[str]]:
    """Public functions and methods of the hub: name -> ["code:hub/x.py:Class.name", ...]."""
    names: dict[str, list[str]] = {}
    for path in sorted((ROOT / "hub").glob("*.py")):
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        rel = path.relative_to(ROOT)
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for m in node.body:
                    if isinstance(m, ast.FunctionDef) and not m.name.startswith("_"):
                        names.setdefault(m.name, []).append(f"code:{rel}:{node.name}.{m.name}")
            elif isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                names.setdefault(node.name, []).append(f"code:{rel}:{node.name}")
    return names


GENERIC_NAMES = {"status", "read", "main", "run", "check", "record", "share", "active", "search", "index",
                 "line", "post", "start", "stop", "close", "open", "grip", "home", "hold", "move", "look",
                 "tags", "lease", "plan", "fit", "watch", "refine", "confirm", "sync", "list", "add", "of"}


def _identifier_links(entry: dict, names: dict, tools: set, skills: set) -> set[str]:
    text = f"{entry['title']} {entry['body']}"
    found = set()
    idents = (set(re.findall(r"`([A-Za-z_][\w\.]*)(?:\(|`)", text)) | set(re.findall(r"\b([a-z]+_[a-z_]+)\b", text))
              | set(re.findall(r"\bArm\.(\w+)", text)))
    for ident in idents:
        name = ident.split(".")[-1]
        if name in GENERIC_NAMES:
            continue
        if name in tools:
            found.add(f"tool:{name}")
        if name in names and len(names[name]) <= 2:
            found.update(names[name])
        if name.replace("_", "-") in skills:
            found.add(f"skill:{name.replace('_', '-')}")
    for skill in re.findall(r"/([\w\-]+)", text):         # <area>/<skill> today, skills/<skill> in older text
        if skill in skills:
            found.add(f"skill:{skill}")
    return found


def _robot_parts() -> set[str]:
    """Labels that name the robot, not what it handles: the common ones, and this lab's own
    (site/registry/site.json "robot_part_labels")."""
    from hub import registry
    return {"gripper", "gripper_finger", "robot_wrist_cable", *(registry.site().get("robot_part_labels") or [])}


ROBOT_PARTS = _robot_parts()


def _mentions(entry: dict, name: str) -> bool:
    text = f"{entry['title']} {entry['body']} {' '.join(entry['tags'])}".lower()
    words = name.replace("_", " ").lower()
    pattern = r"(?<![\w-])(" + re.escape(name.lower()) + (r"|" + re.escape(words) if " " in words else "") + r")(?![\w-])"
    return re.search(pattern, text) is not None


def auto(dry: bool = False) -> dict:
    """Add every link the text supports. Idempotent: existing links are left as they are."""
    from hub import knowledge, methods, objects
    entries = [e for e in knowledge.entries(include_retired=True) if str(e["id"]).isdigit()]
    active = [e for e in entries if e["status"] == "active"]
    made = Counter()

    def put(src, dst, rel, by, note=""):
        if dry or add(src, dst, rel, by, note):
            made[rel] += 1

    # entry to entry: the same thing said twice, or the same situation
    pairs = sorted(similar_pairs(active), reverse=True)
    per = Counter()
    for score, a, b in pairs:
        if score >= SAME_ABOVE:
            put(a, b, "same", "similarity", f"text similarity {score:.2f}")
        elif score >= RELATED_ABOVE and per[a] < RELATED_PER_ENTRY and per[b] < RELATED_PER_ENTRY:
            put(a, b, "related", "similarity", f"text similarity {score:.2f}")
            per[a] += 1
            per[b] += 1
    # merged entries: their target is written in implemented_in ("merged into #5")
    for e in entries:
        for target in re.findall(r"merged into #(\d+)", e.get("implemented_in") or ""):
            put(e["id"], target, "same", "merge record", "merged")
        for commit in re.findall(r"commit ([0-9a-f]{7,})", e.get("implemented_in") or ""):
            put(e["id"], f"commit:{commit}", "applied_in", "retire record")
    # entry to code, tool, skill: names the text uses that exist
    names = _code_names()
    tools = set(re.findall(r'^    \("([a-z_]+)",', (ROOT / "hub" / "mcp_server.py").read_text(), re.M))
    from hub import apitree
    skills = {md.parent.name for md in apitree.skills(SHARED)}
    for e in entries:
        for dst in _identifier_links(e, names, tools, skills):
            put(e["id"], dst, "applied_in", "identifiers")
    # entry to object and method
    object_names = [r["name"] for r in objects.records() if r.get("name") and r["name"] not in ROBOT_PARTS]
    method_names = []
    for rec in methods.listing_full():
        slug = rec.get("_slug") or rec.get("slug") or rec.get("name")
        if slug:
            method_names.append(slug)
    for e in active:
        for name in object_names:
            if _mentions(e, name):
                put(e["id"], f"o:{name}", "about", "mentions")
        for slug in method_names:
            if _mentions(e, slug):
                put(e["id"], f"m:{slug}", "about", "mentions")
    # commits that say what they apply
    log = subprocess.run(["git", "log", "--all", "--format=%h%x00%B%x01"], cwd=str(ROOT),
                         capture_output=True, text=True).stdout
    for chunk in log.split("\x01"):
        if "\x00" not in chunk:
            continue
        commit, body = chunk.strip().split("\x00", 1)
        for verb, entry_id in re.findall(r"\b(applies|implements|from) #(\d+)", body):
            put(entry_id, f"commit:{commit}", "applied_in" if verb != "from" else "from", "commits")
    return dict(made)


def link_new(entry_id: int) -> list[dict]:
    """A new entry: link it to the entries it repeats or sits beside, right away."""
    from hub import knowledge
    entries = [e for e in knowledge.entries() if str(e["id"]).isdigit() and e["status"] == "active"]
    me = str(entry_id)
    made = []
    for score, a, b in sorted(similar_pairs(entries), reverse=True):
        if me not in (a, b) or score < RELATED_ABOVE or len(made) >= RELATED_PER_ENTRY:
            continue
        other = b if a == me else a
        rel = "same" if score >= SAME_ABOVE else "related"
        if add(me, other, rel, "similarity", f"text similarity {score:.2f}"):
            made.append({"id": other, "rel": rel, "score": round(score, 2)})
    return made


def stats() -> dict:
    from hub import knowledge
    active = {str(e["id"]) for e in knowledge.entries() if str(e["id"]).isdigit() and e["status"] == "active"}
    links = all_links()
    touched = {x for link in links for x in (link["src"], link["dst"])}
    to_code = {link["src"] for link in links if link["rel"] == "applied_in"}
    return {"links": len(links), "by_relation": dict(Counter(link["rel"] for link in links)),
            "by_maker": dict(Counter(link["by"] for link in links)),
            "active_entries": len(active), "active_with_a_link": len(active & touched),
            "active_linked_to_code": len(active & to_code)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--auto", action="store_true")
    parser.add_argument("--dry", action="store_true")
    parser.add_argument("--of")
    parser.add_argument("--stats", action="store_true")
    args = parser.parse_args()
    if args.auto:
        print(json.dumps({"added": auto(dry=args.dry)}))
    if args.of:
        print(json.dumps(of(args.of), indent=1, ensure_ascii=False))
    if args.stats or not (args.auto or args.of):
        print(json.dumps(stats(), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
