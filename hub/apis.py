"""Find the API that already does the job, before writing another one.

Every agent is told to look for an existing API before it writes one. This makes
that look one call: an index of everything callable in the lab, searched by words,
and by "which ones already call these steps".

What is indexed (read with `ast`, never imported or run):

  hub tool       each MCP tool of hub/mcp_server.py: name and description
  hub module     each hub/*.py: module docstring and its public functions
  skill          each skill (api/<area>/<unit>/SKILL.md): name, description, scripts
  script         each .py under api/ and in every member's workspace (their own account's
                 too): docstring, --arguments, public
                 functions, which other scripts/modules it calls, whether it has a test
  promotion      each requested promotion: summary, paths, status
  method         each recorded method (hub/methods.py): what, status, use_instead

Search is plain and deterministic: words from the query (identifiers split at _ and
camelCase, a small table of synonyms such as turn/rotate/twist, Japanese by
character pairs) scored TF-IDF over name > arguments/functions > description, plus
`calls=[...]`: entries that already call every one of those steps. The index is
cached in state/api_index.json and refreshed per file by modification time, so a
search costs well under a second once built.

    python3 hub/apis.py turn cap capture             # by words
    python3 hub/apis.py --calls turn_supported_cap capture_views
    python3 hub/apis.py --rebuild
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CACHE = ROOT / "state" / "api_index.json"
# copies kept as evidence or third-party code, not APIs to call: A/B installs
# (baseline/proposed), exported bundles, a method's or skill's packaged code, vendored repos
FROZEN = re.compile(r"/(export[^/]*|baseline|proposed|vendor[^/]*|original_[^/]*|[^/]*_sources|"
                    r"installation\d*|dependencies|[^/]*_method)/|/skills/[^/]+/code/|"
                    r"/(?:grasp|carry|cap|microscope|move|contact|see|calibrate|models|system|parts|other)/[^/]+/code/")
SKIP_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", "site-packages", "artifacts"}
MAX_FILE_BYTES = 400_000

# words that name the same action; both directions are searched
SYNONYMS = [
    {"turn", "rotate", "rotation", "twist", "roll", "spin", "unscrew"},
    {"capture", "snapshot", "view", "views", "photo", "image", "camera"},
    {"move", "reach", "go", "translate", "translation", "carry"},
    {"grasp", "grip", "grab", "pick", "hold"},
    {"release", "open", "place", "put"},
    {"lift", "raise", "up", "vertical", "lower", "descend", "down"},
    {"review", "check", "verify", "inspect"},
    {"plan", "planner", "planning"},
    {"cap", "lid"},
    {"bottle", "flask"},
    {"measure", "measurement", "locate", "find", "detect"},
    {"contact", "touch"},
    {"calibrate", "calibration"},
    {"recover", "regrasp", "recovery"},
    # Japanese words were here until 2026-12-02. Queries are written in English now (the tool says so): on 70 test
    # questions an English query found the right entry first 64% of the time, the same question in Japanese with
    # these synonyms 47% (firstbench, 2026-12-02; docs/FIND_API.md).
    {"parallel", "align", "aligned", "alignment", "direction", "orientation"},
    {"finger", "fingers", "fingertip", "jaw", "jaws"},
    {"face", "surface", "plane"},
    {"line", "edge"},
    {"angle", "degrees", "tilt"},
    {"position", "pose", "posture"},
    {"height", "level"},
    {"distance", "offset", "gap"},
    {"microscope"},
    {"stage", "support", "fixture"},
    {"table", "bench", "tabletop"},
    {"incubator"},
    {"transfer", "transport", "carry", "move"},
    {"drop", "fall", "slip"},
    {"light", "brightness", "dark"},
    {"close", "closing", "shut"},
    {"depth", "deep"},
    {"torque", "load", "force", "effort"},
    {"wait", "settle", "settled", "stationary"},
    {"fail", "failure", "failed", "error"},
    {"overlay", "draw", "annotate", "annotation"},
    {"segment", "segmentation", "mask", "sam"},
    {"home", "zero"},
    {"path", "trajectory", "route"},
    {"speed", "velocity", "duration", "seconds"},
]
_SYN = {}
for group in SYNONYMS:
    for word in group:
        _SYN.setdefault(word, set()).update(group)

FIELD_WEIGHT = {"name": 3.0, "args": 2.0, "functions": 2.0, "plain": 2.0, "path": 1.5, "text": 1.0}
# what is meant to be reused comes before what someone ran once: a skill or a hub tool
# above a method, above a promotion request, above one experiment's script
# (2026-10-24: 2233 of 2537 entries are experiment scripts, and they buried the skills)
KIND_WEIGHT = {"skill": 1.6, "hub tool": 1.6, "area guide": 1.6, "hub module": 1.3, "method": 1.0, "promotion": 0.8,
               "script": 0.7}
LENGTH_WORDS = 150              # entries longer than this (in indexed words) are damped by log(length / this)


def how_to_run(e: dict) -> str:
    """One line a caller can act on: the command, the tool call, or the file to read."""
    kind, path = e["kind"], e.get("path", "")
    if kind == "hub tool":
        return f"MCP wetrobo.{e['name']}({', '.join(a['name'] for a in e.get('args', []) if a['name'] != 'agent')})"
    if kind == "hub module":
        return f"python3 hub/{e['name']}.py --help   (or: from hub import {e['name']})"
    if kind == "skill":
        scripts = e.get("scripts") or []
        where = str(Path(path).parent)
        return f"read {path}" + ("; scripts: " + ", ".join(f"python3 {where}/{s}" for s in scripts[:3]) if scripts else "")
    if kind == "script":
        args = " ".join(a["name"] + " …" for a in e.get("args", [])[:4])
        return f"python3 {path} {args}".rstrip()
    if kind == "method":
        return f"methods(name='{e['name']}')  — record and code in {e.get('path')}"
    if kind == "promotion":
        return f"promotions: {e['name']} — paths {path}"
    if kind == "area guide":
        return f"read {path} — its \"Start here\" table says which unit to call for what"
    return path


def words(text: str) -> list[str]:
    """Identifiers split at _ - / and camelCase, lower-cased; Japanese runs as character pairs."""
    out = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9]*|[0-9]+|[^\x00-\x7f]+", text or ""):
        if token.isascii():
            for part in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+", token):
                part = part.lower()
                if len(part) > 1 and not part.isdigit():
                    out.append(part)
        else:
            run = re.sub(r"[\s\u3001\u3002\u30fb\u300c\u300d\uff08\uff09()]+", "", token)   # CJK punctuation
            out += [run[i:i + 2] for i in range(max(1, len(run) - 1))] if len(run) > 1 else [run]
            out.append(run)
    return out


def _site_kit() -> Path:
    """The lab's shared code: the hub's api/ tree (api/<area>/<unit>/; hub/apitree.py)."""
    return ROOT / "api"


def _first_line(doc: str | None) -> str:
    return (doc or "").strip().split("\n\n")[0].replace("\n", " ")[:300]


def _python_entry(path: Path, kind: str, member: str | None, source: str | None = None) -> dict | None:
    """The index entry of a Python file; with `source`, of a file that is about to be written there."""
    written = source is None
    try:
        if written:
            if path.stat().st_size > MAX_FILE_BYTES:
                return None
            source = path.read_text(errors="replace")
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError):
        return None
    doc = ast.get_docstring(tree) or ""
    functions, args, calls = [], [], set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.col_offset == 0 \
                and not node.name.startswith("_") and node.name != "main":
            params = [a.arg for a in node.args.args]
            functions.append({"name": node.name, "params": params,
                              "doc": _first_line(ast.get_docstring(node))})
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_argument":
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith("--"):
                    help_ = next((k.value.value for k in node.keywords if k.arg == "help"
                                  and isinstance(k.value, ast.Constant)), "")
                    args.append({"name": a.value, "help": str(help_)[:120]})
        elif isinstance(node, ast.Import):
            calls.update(n.name.split(".")[-1] for n in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                calls.add(node.module.split(".")[-1])
            if node.module in ("hub", None):
                calls.update(n.name for n in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            calls.update(Path(m).stem for m in re.findall(r"[\w./-]+\.py\b", node.value))
    calls.discard(path.stem)
    test = path.with_name(f"test_{path.name}")
    import hashlib
    return {"kind": kind, "name": path.stem, "path": str(path), "member": member,
            "md5": hashlib.md5(source.encode()).hexdigest(), "frozen": bool(FROZEN.search(str(path))),
            "summary": _first_line(doc), "doc": doc[:1500], "args": args, "functions": functions[:40],
            "calls": sorted(calls), "has_test": test.is_file(), "mtime": path.stat().st_mtime if written else time.time()}


def _scope() -> Path | None:
    import os
    scope = os.environ.get(SCOPE_ENV)
    return Path(scope) if scope else None


def _workspaces() -> list[tuple[Path, str]]:
    """Every member's workspace and whose it is: those under the hub's workspaces/ and, for members with
    accounts of their own, their ~/wetrobo (readable by everyone in the lab: hub/members.share_own)."""
    out = [(ws, ws.parts[-2]) for ws in sorted((ROOT / "workspaces").glob("*/work"))]
    try:
        from hub import members
        for member in members.members():
            home = Path(f"/home/{member}/wetrobo")
            if home.is_dir():
                out.append((home, member))
    except Exception:                                   # noqa: BLE001 - no member accounts on this machine
        pass
    return out


def _tree_roots(tree: Path) -> list[Path]:
    """The folders of a tree that hold units: its areas (today's layout) and, in a workspace of the old
    layout, experiments/ and skills/."""
    from hub import apitree
    names = list(apitree.areas(_site_kit())) + ["experiments", "skills"]     # the lab's areas, not any folder there
    return [tree / name for name in dict.fromkeys(names) if (tree / name).is_dir()]


def _same_as_common(path: Path, tree: Path) -> bool:
    """A workspace's untouched copy of a common file: the common one is already in the index. In a workspace
    of the old layout (skills/, experiments/) the copy is compared with what the file was before the re-layout,
    since the common tree's copy had its references rewritten."""
    from hub import apitree
    try:
        rel = path.relative_to(tree)
        data = path.read_bytes()
        if rel.parts[0] in ("skills", "experiments"):
            return apitree.old_blob(str(rel)) == apitree.blob_id(data)
        common = _site_kit() / rel
        return common.is_file() and common.read_bytes() == data
    except (OSError, ValueError, IndexError):
        return False


def _scripts() -> list[tuple[Path, str, str | None]]:
    roots = []
    if _scope():                                        # a confined session: its tree only
        roots = [(base, None, None) for base in _tree_roots(_scope())]
    else:
        roots = [(base, None, None) for base in _tree_roots(_site_kit())]
        # every member's own work too, finished or not: what one person wrote is found by everyone
        for ws, member in _workspaces():
            roots += [(base, member, ws) for base in _tree_roots(ws)]
    out = []
    stale = {}                                          # workspace -> its untouched units of the old layout
    for base, member, tree in roots:
        if tree is not None and tree not in stale:
            try:
                from hub import commontree
                stale[tree] = {tree / rel for rel in commontree.untouched_old_units(tree, hub=ROOT)}
            except Exception:                           # noqa: BLE001 - a workspace git cannot read: list it all
                stale[tree] = set()
        stack = [base]
        while stack:
            d = stack.pop()
            try:
                children = list(d.iterdir())
            except OSError:
                continue
            for c in children:
                if c.is_dir():
                    if c.name == "code" and (d / "method.json").is_file():
                        continue                        # a record's snapshot of the code, not the code in use
                    if tree is not None and c in stale.get(tree, ()):
                        continue                        # the common tree's copy stands for it
                    if c.name not in SKIP_DIRS and not c.name.startswith("."):
                        stack.append(c)
                elif c.suffix == ".py" and not c.name.startswith("test_"):
                    if tree is not None and _same_as_common(c, tree):
                        continue
                    out.append((c, "script", member))
    return out


def _hub_tools() -> list[dict]:
    """MCP tools from the TOOLS table, by reading the source (no import of the server)."""
    path = ROOT / "hub" / "mcp_server.py"
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError):
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "TOOLS" for t in node.targets) \
                and isinstance(node.value, ast.List):
            for item in node.value.elts:
                if isinstance(item, ast.Tuple) and len(item.elts) >= 2:
                    try:
                        name, desc = ast.literal_eval(item.elts[0]), ast.literal_eval(item.elts[1])
                    except (ValueError, TypeError, SyntaxError):
                        continue
                    # The schema's property names only: most schemas refer to shared
                    # pieces (ARM, AGENT), so evaluating the whole dict dropped 49 of
                    # the 77 tools from the index (found 2026-10-24).
                    props = _schema_properties(item.elts[2]) if len(item.elts) > 2 else []
                    out.append({"kind": "hub tool", "name": name, "path": "MCP tool (hub/mcp_server.py)",
                                "summary": desc[:300], "doc": desc,
                                "args": [{"name": k, "help": ""} for k in props], "functions": [],
                                "calls": [], "has_test": False, "member": None})
    return out


def _schema_properties(schema: ast.AST) -> list[str]:
    """The argument names of a tool's JSON schema, read from the AST without evaluating it."""
    if not isinstance(schema, ast.Dict):
        return []
    for key, value in zip(schema.keys, schema.values):
        if isinstance(key, ast.Constant) and key.value == "properties" and isinstance(value, ast.Dict):
            return [k.value for k in value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    return []


def hub_tools() -> list[dict]:
    """Every MCP tool of the hub: name, argument names, description (for the agents' instructions)."""
    return _hub_tools()


def _skills() -> list[dict]:
    """The shared skills, and each member's copy of a skill where it differs (the member's
    is the version being worked on; identical copies collapse in search)."""
    out = []
    def in_tree(tree):
        return sorted(md for base in _tree_roots(tree) for md in base.glob("*/SKILL.md"))
    if _scope():
        found = [(md, None) for md in in_tree(_scope())]
    else:
        found = [(md, None) for md in in_tree(_site_kit())]
        from hub import commontree
        for ws, member in _workspaces():
            try:
                gone = {ws / rel for rel in commontree.untouched_old_units(ws, hub=ROOT)}
            except Exception:                           # noqa: BLE001
                gone = set()
            found += [(md, member) for md in in_tree(ws) if md.parent not in gone]
    for md, member in found:
        try:
            text = md.read_text(errors="replace")
        except OSError:
            continue
        meta = dict(re.findall(r"^(name|description):\s*(.+)$", text.split("---")[1] if text.startswith("---") else "",
                               re.M))
        refs = sorted({Path(m).stem for m in re.findall(r"[\w./-]+\.py\b", text)})
        scripts = sorted(str(p.relative_to(md.parent)) for p in (md.parent / "scripts").glob("*.py")
                         if not p.name.startswith("test_"))
        import hashlib
        out.append({"kind": "skill", "name": meta.get("name", md.parent.name), "path": str(md),
                     "summary": meta.get("description", "")[:300], "doc": text[:1500], "args": [],
                     "functions": [], "calls": refs, "has_test": (md.parent / "tests").is_dir(), "member": member,
                     "scripts": scripts, "md5": hashlib.md5(text.encode()).hexdigest(),
                     "mtime": md.stat().st_mtime})
    return out


GUIDE_LINK = re.compile(r"\[`([^`]+)`\]\(([^)]*)\)")


def _area_guides() -> tuple[list[dict], dict]:
    """The entry page of each area (api/<area>/README.md): one index entry per page, and the plain words its
    tables give each unit.

    The units' own descriptions are written in the vocabulary of the sessions that made them ("supported
    locked-cap rotation", "evidence-gated"); nobody asks in those words. On 2026-12-02 an agent told to open a
    tube's cap never found the cap loop that existed. The page says, in the words a person would use, what to
    call for what ("## Start here": you want to | use | how) and what each unit is ("## All units": unit | in
    plain words | state). Those words are indexed here for the unit, so its own files need not change."""
    guides, plain = [], {}
    tree = _scope() or _site_kit()
    for readme in sorted(root / "README.md" for root in _tree_roots(tree) if (root / "README.md").is_file()):
        try:
            text = readme.read_text(errors="replace")
        except OSError:
            continue
        if "## Start here" not in text:
            continue
        area, tasks, section = readme.parent.name, [], ""
        for line in text.splitlines():
            if line.startswith("## "):
                section = line[3:].strip().lower()
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not line.lstrip().startswith("|") or len(cells) < 3 or set(cells[0]) <= set("-: "):
                continue
            if section == "start here":
                link = GUIDE_LINK.search(cells[1])
                if link:
                    tasks.append(cells[0])
                    plain.setdefault((area, link.group(1)), []).append(cells[0])
            elif section == "all units":
                link = GUIDE_LINK.search(cells[0])
                if link:
                    plain.setdefault((area, link.group(1)), []).append(cells[1])
        title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), area)
        guides.append({"kind": "area guide", "name": area, "path": str(readme),
                       "summary": (title + ". Start here for: " + "; ".join(tasks))[:300],
                       "doc": title + " " + " ".join(tasks) + " " + text[:600], "args": [], "functions": [], "calls": [],
                       "has_test": False, "member": None, "mtime": readme.stat().st_mtime})
    return guides, {key: " ".join(v) for key, v in plain.items()}


def _unit_of(e: dict) -> tuple[str, str]:
    """(area, unit) of an entry that is a unit: a skill by its SKILL.md, a method by its folder."""
    path = Path(str(e.get("path") or ""))
    if path.name == "SKILL.md":
        path = path.parent
    return path.parent.name, path.name


def _promotions() -> list[dict]:
    out = []
    for p in sorted((ROOT / "state" / "promotions").glob("*.json")):
        try:
            r = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        paths = r.get("paths") or []
        out.append({"kind": "promotion", "name": r.get("id", p.stem), "path": ", ".join(paths)[:300],
                    "summary": f"[{r.get('status')}] {str(r.get('summary', ''))[:260]}",
                    "doc": str(r.get("summary", ""))[:1500], "args": [], "functions": [],
                    "calls": sorted({Path(x).stem for x in paths}), "has_test": bool(r.get("tests")),
                    "member": r.get("member")})
    return out


def _methods() -> list[dict]:
    try:
        from hub import methods
        rows = methods.listing()
    except Exception:                                   # noqa: BLE001
        return []
    return [{"kind": "method", "name": r.get("name") or "", "path": r.get("path") or f"api/{r.get('name')}",
             "summary": f"[{r.get('status')}] {str(r.get('what') or '')[:240]}"
                        + (f" → use {r['use_instead']}" if r.get("use_instead") else ""),
             "doc": str(r.get("what") or "") + " " + str(r.get("verdict") or ""), "args": [], "functions": [],
             "calls": [], "has_test": False, "member": r.get("tried_by")} for r in rows]


def _is_operator_process() -> bool:
    """This process runs as the account that owns the hub (its own services, the operator)."""
    import os
    try:
        return os.getuid() == ROOT.stat().st_uid
    except OSError:
        return True


def _readable(e: dict) -> bool:
    """An entry the caller can open: a member is never pointed at a file they cannot read
    (another member's workspace); hub tools and records without a file always pass."""
    import os
    path = str(e.get("path") or "")
    if not path.startswith("/") or _is_operator_process():
        return True
    target = Path(path)
    return os.access(target if target.exists() else target.parent, os.R_OK)


def build(rebuild: bool = False) -> list[dict]:
    """The index, re-reading only the Python files changed since the cache."""
    global CACHE
    if _scope():                                        # its own cache, beside the confined tree
        CACHE = _scope() / ".api_index.json"
    elif not rebuild and not _is_operator_process():
        # A member with an account of their own (their hooks, their find_api) reads the index
        # the operator's hub keeps current; rebuilt from their account it would miss what they
        # cannot read and overwrite everyone's index with that smaller view.
        try:
            return json.loads(CACHE.read_text())["entries"]
        except (OSError, ValueError, KeyError):
            pass
    try:
        cached = {} if rebuild else {e["path"]: e for e in json.loads(CACHE.read_text())["entries"]
                                     if e["kind"] in ("script", "hub module")}
    except (OSError, ValueError, KeyError):
        cached = {}
    entries = []
    files = [(p, "hub module", None) for p in sorted((ROOT / "hub").glob("*.py"))] + _scripts()
    for path, kind, member in files:
        old = cached.get(str(path))
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        entry = old if old and old.get("mtime") == mtime else _python_entry(path, kind, member)
        if entry:
            entries.append(entry)
    entries += _hub_tools() + _skills() + _promotions() + _methods()
    guides, plain = _area_guides()
    entries += guides
    for e in entries:                                   # the entry pages' plain words, for the units they name
        if e["kind"] in ("skill", "method"):
            said = plain.get(_unit_of(e))
            if said:
                e["plain"] = said
            else:
                e.pop("plain", None)
    try:
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"built_s": time.time(), "entries": entries}, ensure_ascii=False))
        tmp.replace(CACHE)
    except OSError:
        pass
    return entries


def _fields(e: dict) -> dict[str, list[str]]:
    return {"name": words(e["name"]),
            "args": words(" ".join(a["name"] + " " + a.get("help", "") for a in e.get("args", []))),
            "functions": words(" ".join(f["name"] for f in e.get("functions", []))),
            "path": words(str(Path(e["path"]).parent.name) if e["kind"] == "script" else ""),
            "plain": words(e.get("plain", "")),
            "text": words(e.get("summary", "") + " " + e.get("doc", "")[:800])}


def _expand(query_words: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for w in query_words:
        out[w] = max(out.get(w, 0), 1.0)
        # a phrase written without spaces carries the synonym words inside it
        related = set(_SYN.get(w, ()))
        if not w.isascii():
            for key, group in _SYN.items():
                if not key.isascii() and key in w:
                    related |= group
        for s in related:
            for sw in words(s):
                out.setdefault(sw, 0.5)
    return out


def _stem_match(step: str, entry_calls: list[str]) -> bool:
    stem = Path(step).stem
    return stem in entry_calls


SCOPE_ENV = "WETROBO_API_SCOPE"      # a session confined to one tree: only its own skills and scripts are found


def _in_scope(e: dict) -> bool:
    """With WETROBO_API_SCOPE set (an experiment's tree), entries that live in files are only
    found inside that tree; the hub's own tools and modules are always found."""
    import os
    scope = os.environ.get(SCOPE_ENV)
    if not scope or e.get("kind") in ("hub tool", "hub module"):
        return True
    path = str(e.get("path") or "")
    return path.startswith(scope.rstrip("/") + "/")


def search(query: str = "", calls: list[str] | None = None, limit: int = 12, kinds: list[str] | None = None,
           entries: list[dict] | None = None, include_frozen: bool = False) -> dict:
    """Ranked entries for the query; with calls, only those already calling all of those steps."""
    entries = entries if entries is not None else build()
    pool = [e for e in entries if (not kinds or e["kind"] in kinds) and (include_frozen or not e.get("frozen"))
            and _in_scope(e) and _readable(e)]
    copies: dict[str, int] = {}
    for e in entries:
        if e.get("md5"):
            copies[e["md5"]] = copies.get(e["md5"], 0) + 1
    if calls:
        pool = [e for e in pool if all(_stem_match(c, e.get("calls", [])) for c in calls)]
    q = _expand(words(query)) if query else {}
    scored = []
    if q:
        fields = [(e, _fields(e)) for e in pool]
        df: dict[str, int] = {}
        for _, f in fields:
            for w in set(w for ws in f.values() for w in ws):
                if w in q:
                    df[w] = df.get(w, 0) + 1
        n = max(1, len(fields))
        for e, f in fields:
            score = 0.0
            for w, qw in q.items():
                if w not in df:
                    continue
                idf = math.log(1 + n / df[w])
                for name, ws in f.items():
                    tf = ws.count(w)
                    if tf:
                        score += qw * FIELD_WEIGHT[name] * idf * (1 + math.log(tf))
            if score > 0:
                # a long entry (a hub module with eighty functions) matches a little of
                # everything; damp by length so a short, exact entry can outrank it
                length = sum(len(ws) for ws in f.values())
                damp = 1 + math.log(length / LENGTH_WORDS) if length > LENGTH_WORDS else 1.0
                scored.append((score * KIND_WEIGHT.get(e["kind"], 1.0) / damp, e))
    else:
        scored = [(0.0, e) for e in pool]
    # newer and tested first among equals; a promoted/kit entry before a workspace copy
    scored.sort(key=lambda t: (-round(t[0], 3), not t[1].get("has_test"), -(t[1].get("mtime") or 0)))
    # the same script copied into many run directories is one result
    seen, out = set(), []
    for score, e in scored:
        # a skill is one result even where a member's copy differs from the shared one
        # (the best-scoring copy is shown; its path says whose)
        key = (e["kind"], e["name"]) if e["kind"] == "skill" else \
            e.get("md5") or (e["kind"], e["name"], e.get("summary", "")[:80])
        if key in seen:
            continue
        seen.add(key)
        out.append({"score": round(score, 2), "kind": e["kind"], "name": e["name"], "path": e["path"],
                    "member": e.get("member"), "summary": e.get("summary", ""),
                    "args": [a["name"] for a in e.get("args", [])][:15],
                    "functions": [f"{f['name']}({', '.join(f['params'])})" for f in e.get("functions", [])][:8],
                    "calls": [c for c in e.get("calls", []) if len(c) > 2][:15],
                    "has_test": e.get("has_test", False), "run": how_to_run(e),
                    **({"identical_copies": copies[e["md5"]] - 1} if copies.get(e.get("md5"), 0) > 1 else {})})
        if len(out) >= limit:
            break
    return {"query": query, "calls": calls or [], "results": out, "indexed": len(entries),
            "note": "use or extend one of these before writing a new API; 'calls' = what each already uses"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("query", nargs="*")
    p.add_argument("--calls", nargs="+", help="steps an entry must already call (script names or stems)")
    p.add_argument("--kind", action="append", help="hub tool | hub module | skill | script | promotion | method")
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--rebuild", action="store_true")
    p.add_argument("--frozen", action="store_true", help="also show evidence copies and vendored code")
    a = p.parse_args()
    started = time.time()
    entries = build(rebuild=a.rebuild)
    result = search(" ".join(a.query), a.calls, a.limit, a.kind, entries, a.frozen)
    result["seconds"] = round(time.time() - started, 2)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
