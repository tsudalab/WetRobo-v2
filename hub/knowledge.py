"""Everything the lab knows, in one frame — and handed over where it is needed.

Knowledge lives in several stores (the lessons table, the method records in api/, state/objects/, the
calibration records) and used to reach agents as four separate lists pasted into
their instructions. Here every piece is one *entry* with the same fields, whatever
store it comes from:

    id        lessons keep their integer id; methods are m:<slug>, objects o:<name>,
              calibrations c:<camera>
    kind      policy   what the person at the bench decided — shown first, always
              rule     when this happens, do that (a failure's cause, a correction)
              fact     a measured property of this bench or an object
              object   something on the bench, with its facts and how to find it
              method   a model, planner or tool tried, with the result
              pitfall  an incident pattern the hub recorded, counted
              calibration
    scope     general (holds anywhere) or the site it is true on
    tags      phase, system and object words from TAGS, plus task names
    one_line  ≤140 characters; the index is made of these and nothing else
    body, evidence, author, created_s, status (active | retired), implemented_in

Three ways it reaches an agent, each sized for its moment:

  * the index — one line per active entry in the instructions, policies first;
  * know / recall — search by words, tags, kind or object; the full record by id;
  * on tool results — when a tool's outcome matches an entry's tags (a refused
    path, a found object, a lease taken), the matching entries ride on that result,
    once per session. That is what makes "nothing missing when it matters" true
    without putting everything in front of everyone all the time.

An entry that the hub's code has come to enforce is retired (mark_implemented, or
"implements #id" in a commit); it leaves the index but recall still returns it.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEN_DIR = ROOT / "state" / "knowledge_seen"
INDEX_FULL_UP_TO = 300          # entries shown one per line before groups collapse

TAGS = {
    "phase": ["perceive", "plan", "approach", "grasp", "lift", "place", "retreat"],
    "system": ["camera", "calibration", "gripper", "ik", "path_check", "lease", "vision",
               "depth", "transparent", "torque", "gpu", "workspace", "review"],
}
KINDS = ("policy", "rule", "fact", "object", "tool", "method", "design", "pitfall", "calibration")
_LESSON_KIND = {"insight": "rule", "lesson": "rule", "": "rule", None: "rule"}


def site() -> str:
    from hub import lessons
    return lessons.site_name()


def first_sentence(text: str, limit: int = 140) -> str:
    text = " ".join((text or "").split())
    cut = re.split(r"(?<=[.。!?])\s", text, maxsplit=1)[0]
    return cut[:limit].rstrip()


def normal_tags(tags) -> list[str]:
    if isinstance(tags, str):
        tags = re.split(r"[,\s]+", tags)
    out = []
    for tag in tags or []:
        tag = str(tag).strip().lower().replace("-", "_")
        if tag and tag not in out:
            out.append(tag)
    return out


# ---- the stores, read through one shape --------------------------------------------
def _from_lesson(row: dict) -> dict:
    kind = row.get("kind") or "lesson"
    kind = kind if kind in KINDS else _LESSON_KIND.get(kind, "rule")
    tags = normal_tags(json.loads(row["tags"]) if row.get("tags") else [])
    if row.get("task") and row["task"] not in tags:
        tags.append(row["task"])
    return {"id": row["id"], "kind": kind, "scope": row.get("scope") or "",
            "tags": tags, "title": row["title"], "one_line": row.get("one_line") or first_sentence(row["body"]),
            "body": row["body"], "evidence": row.get("evidence"), "author": row["author"],
            "created_s": row.get("created_s"), "status": row.get("status") or ("retired" if row.get("retired_s") else "active"),
            "implemented_in": row.get("implemented_in"), "task": row.get("task") or "",
            "confirmations": row.get("confirmations", 0), "protected": bool(row.get("protected"))}


def _from_method(rec: dict) -> dict:
    status = rec.get("status", "tried")
    one = f"{status}"
    if rec.get("use_instead"):
        one += f" → use {rec['use_instead'][:50]}"
    one += ": " + first_sentence(rec.get("verdict") or rec.get("what") or "", 110)
    kind = "tool" if "tool" in (rec.get("tags") or []) else "method"
    if kind == "tool":
        entry = rec.get("entry") or ""
        one = (f"{first_sentence(rec.get('what') or '', 100)}" + (f" — run: {entry}" if entry else ""))[:140]
    return {"id": f"m:{rec['_slug']}", "kind": kind, "scope": "general",
            "tags": normal_tags(rec.get("tags") or []) + ["method"], "title": rec["name"],
            "one_line": one[:140], "body": "\n".join(filter(None, [rec.get("what"), rec.get("setup"),
                                                                  rec.get("results"), rec.get("verdict")])),
            "evidence": rec.get("upstream"), "author": rec.get("tried_by"),
            "created_s": rec.get("created_s"), "status": "active", "implemented_in": None,
            "task": "", "method": rec}


def _from_object(rec: dict) -> dict:
    facts = rec.get("facts") or {}
    bits = []
    if facts.get("product"):
        bits.append(facts["product"])
    if facts.get("dims_mm"):
        bits.append("dims " + ",".join(f"{k} {v}" for k, v in facts["dims_mm"].items()) + " mm")
    if facts.get("transparent"):
        bits.append("transparent")
    if facts.get("cap_colour"):
        bits.append(f"{facts['cap_colour']} cap")
    if facts.get("grasp_notes"):
        bits.append(first_sentence(facts["grasp_notes"], 60))
    cams = ", ".join(rec.get("examples", {}).keys())
    one = "; ".join(bits) if bits else (rec.get("notes") or rec.get("text_prompt") or "")
    one = (one + (f" (labelled on {cams})" if cams else "")).strip()
    return {"id": f"o:{rec['name']}", "kind": "object", "scope": site(),
            "tags": ["object", rec["name"]] + (["transparent"] if facts.get("transparent") else []),
            "title": rec["name"], "one_line": one[:140], "body": json.dumps(facts, ensure_ascii=False),
            "evidence": (facts.get("source") or {}).get("quote"), "author": (facts.get("source") or {}).get("author"),
            "created_s": rec.get("created_s"), "status": "active", "implemented_in": None,
            "task": "", "object": rec}


def _from_calibration(name: str, status: dict) -> dict:
    state = status.get("state", "unknown")
    one = f"{state}" + (f" ({status.get('reason')})" if status.get("reason") else "") + \
          (f"; max error {status['validation_max_m'] * 1000:.0f} mm at a pose outside the fit"
           if status.get("validation_max_m") else "")
    return {"id": f"c:{name}", "kind": "calibration", "scope": site(), "tags": ["calibration", "camera", name],
            "title": f"camera {name}", "one_line": one[:140], "body": json.dumps(status),
            "evidence": None, "author": "hub", "created_s": None, "status": "active",
            "implemented_in": None, "task": ""}


def _from_pitfall(group: dict) -> dict:
    who = f"{len(group['people'])} people" if len(group["people"]) > 1 else (group["people"] or ["?"])[0]
    one = f"×{group['count']} ({who}): {group.get('summary') or group['example']}"
    return {"id": f"p:{abs(hash(group['pattern'])) % 10**8}", "kind": "pitfall", "scope": site(),
            "tags": ["pitfall", group["kind"].replace(" ", "_")], "title": group["kind"],
            "one_line": one[:140], "body": group["example"], "evidence": None, "author": "hub",
            "created_s": group.get("last_s"), "status": "active", "implemented_in": None, "task": ""}


def entries(include_retired: bool = False, days_of_pitfalls: float = 30.0) -> list[dict]:
    """Every entry from every store, in one shape."""
    from hub import lessons, methods, objects
    out = [_from_lesson(r) for r in lessons.active(include_retired=include_retired)]
    for rec in methods.listing_full():
        out.append(_from_method(rec))
    for rec in objects.records():
        out.append(_from_object(rec))
    try:
        from hub import designs
        for rec in designs.listing():
            out.append({"id": f"d:{rec['slug']}", "kind": "design", "scope": site(),
                        "tags": ["design"] + list(rec.get("tags") or []), "title": rec["name"],
                        "one_line": f"{rec['status']}: {first_sentence(rec.get('part') or '', 110)}"[:140],
                        "body": rec.get("problem", ""), "evidence": None, "author": None,
                        "created_s": rec.get("updated_s"), "status": "active", "implemented_in": None, "task": ""})
    except Exception:                                   # noqa: BLE001
        pass
    try:
        from hub import calibrate
        for name, status in calibrate.status(live=False).items():
            out.append(_from_calibration(name, status))
    except Exception:                                   # noqa: BLE001 - no cameras configured
        pass
    for group in lessons.pitfalls(days=days_of_pitfalls, limit=6):
        out.append(_from_pitfall(group))
    return out


# ---- the index: one line each, policies first --------------------------------------
ORDER = ["policy", "rule", "fact", "object", "tool", "method", "design", "calibration", "pitfall"]
HEADINGS = {"policy": "Policies — what the people here decided; these come first",
            "rule": "Rules — when this happens, do that (guidance, not law)",
            "fact": "Facts about this bench",
            "object": "Objects on the bench",
            "tool": "Tools members built — usable now; the record and its code are in the unit's folder (api/<area>/<name>/)",
            "method": "Methods tried (models, planners, approaches)",
            "design": "Parts proposed for printing (status in the line)",
            "calibration": "Cameras",
            "pitfall": "What keeps going wrong (recorded by the hub, last 30 days)"}


def line(entry: dict) -> str:
    # Index lines are what every session pays for at start: title, the point, two tags.
    tags = [t for t in entry["tags"] if t not in (entry.get("task"), "policy")][:2]
    scope = "" if entry["scope"] in ("general", "") else f" [{entry['scope']}]"
    point = entry["one_line"]
    if len(point) > 110:
        point = point[:107].rstrip() + "…"
    flag = "PROTECTED " if entry.get("protected") else ""
    return f"- [{entry['id']}] {flag}{entry['title'][:70]}{scope} — {point}" + \
           (f"  ({', '.join(tags)})" if tags else "")


# A session confined to one tree (hub/apis.py WETROBO_API_SCOPE) must not learn, through the
# knowledge tools or the instructions' index, about code it cannot see: entries that name a
# script, a skill or a hidden item (WETROBO_API_HIDE, a JSON list of names) are left out.
_CODE_WORDS = re.compile(r"\.py\b|skills?/|experiments/|SKILL\.md|methods/", re.I)


def _hidden_names() -> list[str]:
    import json as _json
    import os
    raw = os.environ.get("WETROBO_API_HIDE")               # a JSON list of names, in the environment only
    if not os.environ.get("WETROBO_API_SCOPE") or not raw:
        return []
    try:
        return [str(n) for n in _json.loads(raw)]
    except ValueError:
        return []


def confined() -> bool:
    import os
    return bool(os.environ.get("WETROBO_API_SCOPE"))


def leaks_code(text: str) -> bool:
    """Under a scope: does this text name code the confined session must not see?"""
    if not confined():
        return False
    text = str(text)
    if _CODE_WORDS.search(text):
        return True
    return any(n and (n in text or Path(n).stem.replace("-", "_") in text.replace("-", "_")) for n in _hidden_names())


def _index_all(for_site: str | None = None) -> str:
    """The section of every agent's instructions. Other sites' local entries are left out."""
    here = for_site or site()
    rows = [e for e in entries() if e["status"] == "active" and e["scope"] in ("general", "", here)]
    lines = ["## What the lab knows", "",
             "One line per entry: `[id] title — the point (tags)`. `recall id` gives the full "
             "record (evidence, measurements, code files); `know` searches by words, tags, kind "
             "or object. Entries also arrive on a tool result when they apply to it. Policies are "
             "the people's decisions; rules are what worked and what failed here. All of it is "
             "guidance: when a new task makes an entry the wrong thing to do, do what the task "
             "needs and say which entry you set aside and why.", ""]
    total = len(rows)
    for kind in ORDER:
        group = [e for e in rows if e["kind"] == kind]
        if not group:
            continue
        lines += [f"### {HEADINGS[kind]}", ""]
        if kind == "rule":
            group.sort(key=lambda e: (-(e.get("confirmations") or 0), -(e.get("created_s") or 0)))
        if total > INDEX_FULL_UP_TO and kind in ("rule", "fact", "pitfall"):
            by_tag: dict[str, int] = {}
            for e in group:
                for t in e["tags"][:2] or ["untagged"]:
                    by_tag[t] = by_tag.get(t, 0) + 1
            lines.append(f"{len(group)} entries; `know(kind='{kind}', tags=[...])` — by tag: " +
                         ", ".join(f"{t} {n}" for t, n in sorted(by_tag.items(), key=lambda x: -x[1])))
        else:
            lines += [line(e) for e in group]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---- search and recall -------------------------------------------------------------
def _search_all(query: str = "", tags=None, kind: str = "", object_name: str = "", task: str = "",
           limit: int = 20, include_retired: bool = False) -> list[dict]:
    want = set(normal_tags(tags))
    words = [w.lower() for w in re.findall(r"\w+", query or "")]
    out = []
    for e in entries(include_retired=include_retired):
        if kind and e["kind"] != kind:
            continue
        if object_name and object_name.lower() not in e["tags"] and e["id"] != f"o:{object_name}":
            continue
        if task and task not in e["tags"] and e.get("task") != task:
            continue
        if want and not want.issubset(set(e["tags"])):
            continue
        if words:
            hay = f"{e['title']} {e['one_line']} {e['body']} {' '.join(e['tags'])}".lower()
            if not all(w in hay for w in words):
                continue
        out.append(e)
    out.sort(key=lambda e: (ORDER.index(e["kind"]) if e["kind"] in ORDER else 9,
                            -(e.get("confirmations") or 0)))
    return [{k: e[k] for k in ("id", "kind", "scope", "tags", "title", "one_line", "status")}
            for e in out[:limit]]


def _recall_all(entry_id) -> dict:
    """The full record. Retired entries come back too, with where they were implemented."""
    from hub import lessons, methods, objects
    sid = str(entry_id)
    if sid.startswith("m:"):
        rec = methods.read(sid[2:])
        return {**_from_method({**rec, "_slug": sid[2:]}), "method": rec}
    if sid.startswith("o:"):
        rec = objects.record(sid[2:])
        return _from_object(rec)
    if sid.startswith("d:"):
        from hub import designs
        rec = designs.read(sid[2:])
        return {"id": sid, "kind": "design", "title": rec["name"], "one_line": f"{rec['status']}: {rec['part'][:110]}",
                "body": rec["problem"], "tags": ["design"] + list(rec.get("tags") or []), "status": "active",
                "scope": site(), "design": rec}
    if sid.startswith("c:"):
        from hub import calibrate
        return _from_calibration(sid[2:], calibrate.status().get(sid[2:], {}))
    if sid.startswith("p:"):
        for e in entries():
            if e["id"] == sid:
                return e
        raise KeyError(f"no pitfall {sid} (they are recomputed from incidents)")
    entry = _from_lesson(lessons.read(int(sid)))
    try:
        from hub import links
        entry["links"] = links.of(sid)
    except Exception:                                   # noqa: BLE001 - links are extra, never a failure
        pass
    try:
        # the session log it came from, round that moment (the full view: /lesson/<id> on the monitor)
        from hub import sources
        entry["from_logs"] = [{**src, "excerpt": [f'{e["at"][5:16]} {e["who"]}: {" ".join(e["text"].split())[:240]}'
                                                  for e in sources.excerpt(src["log"], src["offset"], 3, 5, 240)["events"]]}
                              for src in sources.sources_of(sid)[:2]]
    except Exception:                                   # noqa: BLE001
        pass
    return entry


def mark_implemented(entry_id, where: str, who: str) -> dict:
    """Code now enforces this entry: it leaves the index, recall still answers."""
    from hub import lessons
    lessons.retire_implemented(int(entry_id), where, who)
    return {"id": int(entry_id), "status": "retired", "implemented_in": where}


# ---- on tool results: what applies to what just happened ---------------------------
def _seen_path(who: str) -> Path:
    return SEEN_DIR / f"{(who or 'operator').replace('/', '_')}.json"


def _seen(who: str) -> set:
    try:
        return {str(i) for i in json.loads(_seen_path(who).read_text())}
    except (OSError, ValueError):
        return set()


def _remember(who: str, ids) -> None:
    try:
        SEEN_DIR.mkdir(parents=True, exist_ok=True)
        _seen_path(who).write_text(json.dumps(sorted(_seen(who) | {str(i) for i in ids})))
    except OSError:
        pass


def forget_seen(who: str) -> None:
    """A new session reads the index; what it saw there need not ride on results again."""
    try:
        SEEN_DIR.mkdir(parents=True, exist_ok=True)
        _seen_path(who).write_text(json.dumps([str(e["id"]) for e in entries()]))
    except OSError:
        pass


RELEVANCE = ROOT / "site" / "registry" / "relevance.json"


def relevance_rules() -> dict:
    try:
        return json.loads(RELEVANCE.read_text())
    except (OSError, ValueError):
        return {}


API_SEEN = ROOT / "state" / "api_seen"


def remember_api(who: str, api_markdown: str) -> None:
    import hashlib
    try:
        API_SEEN.mkdir(parents=True, exist_ok=True)
        (API_SEEN / f"{who or 'operator'}.json").write_text(json.dumps(
            {"sha": hashlib.sha256(api_markdown.encode()).hexdigest()}))
    except OSError:
        pass


def api_change_for(who: str) -> str | None:
    """The arm's API section if it changed since this session's instructions were written."""
    import hashlib
    from hub import workspace
    try:
        api = workspace.arm_api_markdown()
    except Exception:                                   # noqa: BLE001
        return None
    sha = hashlib.sha256(api.encode()).hexdigest()
    path = API_SEEN / f"{who or 'operator'}.json"
    try:
        seen = json.loads(path.read_text()).get("sha")
    except (OSError, ValueError):
        seen = None
    if seen == sha:
        return None
    remember_api(who, api)
    return api if seen is not None else None             # first sight = this session's own login


def tags_for(tool: str, args: dict, result) -> list[str]:
    """Which tags a tool call touches; empty means nothing rides on this result.

    The table is site/registry/relevance.json — data, so a new tool or a new situation
    is one line there, not code. An entry can also name the tool itself with the
    tag tool:<name> and it will match that tool regardless of the table.
    """
    rule = relevance_rules().get(tool, {})
    tags = list(rule.get("always", []))
    blob = json.dumps(result, default=str)[:600].lower() if isinstance(result, dict) else ""
    ok = result.get("ok") if isinstance(result, dict) else None
    if ok is False or "refused" in blob or "motionrefused" in blob:
        tags += rule.get("when_refused", []) + ["approach"] if "when_refused" in rule else rule.get("when_refused", [])
    if isinstance(result, dict) and result.get("see_through"):
        tags += rule.get("when_see_through", [])
    for key in rule.get("from_args", []):
        if args.get(key):
            tags.append(str(args[key]))
    tags.append(f"tool:{tool}")
    return normal_tags(tags)


def relevant(tool: str, args: dict, result, who: str, limit: int = 4) -> list[dict]:
    tags = set(tags_for(tool, args, result))
    if not tags:
        return []
    seen = _seen(who)
    here = site()
    hits = []
    for e in entries():
        if e["status"] != "active" or str(e["id"]) in seen or e["scope"] not in ("general", "", here):
            continue
        entry_tags = set(e["tags"])
        direct = f"tool:{tool}" in entry_tags              # the entry names this tool itself
        overlap = (tags - {f"tool:{tool}"}) & entry_tags
        if "policy" in tags and e["kind"] == "policy":
            overlap.add("policy")
        if direct or overlap:
            hits.append((len(overlap) + (2 if direct else 0), e))
    hits.sort(key=lambda h: (-h[0], ORDER.index(h[1]["kind"]) if h[1]["kind"] in ORDER else 9))
    return [h[1] for h in hits[:limit]]


def _see_also(entry_id) -> dict:
    """The entries and code an attached entry links to, as ids: recall them if needed."""
    try:
        from hub import links
        linked = links.of(entry_id)
    except Exception:                                   # noqa: BLE001
        return {}
    out = {}
    entries = [x["id"] for x in linked if x["id"].isdigit() and x["rel"] in ("same", "related", "refines",
                                                                             "refined_by", "contradicts")]
    code = [x["id"] for x in linked if x["rel"] == "applied_in"]
    if entries:
        out["see_also"] = entries[:4]
    if code:
        out["applied_in"] = code[:3]
    return out


def attach(result, who: str, tool: str, args: dict):
    """Hang the entries that apply to this call on its result, once per session each."""
    if not isinstance(result, dict):
        return result
    changed = api_change_for(who)
    if changed:
        result = dict(result)
        result["arm_api_changed"] = changed
        result["arm_api_changed_note"] = "the hub's motion API changed since your instructions were written; this is the current list (shown once)"
    try:
        hits = relevant(tool, args, result, who)
    except Exception:                                   # noqa: BLE001 - never break a tool
        return result
    if not hits:
        return result
    result = dict(result)
    result["applies_here"] = [{"id": e["id"], "kind": e["kind"], "title": e["title"],
                               "one_line": e["one_line"], **_see_also(e["id"])} for e in hits]
    result["applies_here_note"] = "lab knowledge that matches this call (shown once; recall id for the full record)"
    _remember(who, [e["id"] for e in hits])
    return result


def index(for_site: str | None = None) -> str:
    text = _index_all(for_site)
    if not confined():
        return text
    return "\n".join(l for l in text.split("\n") if not leaks_code(l) and "[m:" not in l)


def search(query: str = "", tags=None, kind: str = "", object_name: str = "", task: str = "",
           limit: int = 20, include_retired: bool = False) -> list[dict]:
    hits = _search_all(query, tags, kind, object_name, task, limit, include_retired)
    if not confined():
        return hits
    return [h for h in hits if not leaks_code(json.dumps(h, ensure_ascii=False))
            and h.get("kind") != "method" and not str(h.get("id", "")).startswith("m:")]


def recall(entry_id) -> dict:
    entry = _recall_all(entry_id)
    if confined() and (leaks_code(json.dumps(entry, ensure_ascii=False, default=str)) or entry.get("kind") == "method"
                       or str(entry_id).startswith("m:")):
        return {"id": entry_id, "hidden": "this record names code outside this session's tree"}
    return entry
