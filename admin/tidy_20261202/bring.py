"""Bring modules the common tree imports but never received from the operator's workspace (old layout) into the
unit they belong to, with their references rewritten for the new layout; repeat until nothing is missing."""
import ast, json, re, sys, collections, importlib.util
from pathlib import Path
NEW = Path(".").resolve(); API = NEW / "api"
W = Path("/home/user/src/google/wetrobo-hub/workspaces/labowner/work")
sys.path.insert(0, str(NEW / "admin" / "layout_20261201"))
L = json.load(open(NEW / "admin/layout_20261201/layout.json"))["layout"]
AREA = {}
for old, new in L.items():
    p = old.split("/")
    AREA[(p[1], p[2]) if p[0] == "shared" else (p[0], p[1])] = new.split("/", 1)[1]        # "<area>/<unit>"
END = r"(?![A-Za-z0-9_\-])"
def alt(kind): return "(" + "|".join(sorted((re.escape(u) for (k, u) in AREA if k == kind), key=len, reverse=True)) + ")"
RULES = [(re.compile(r"(?<!work/)(?<![A-Za-z0-9_\-])" + kind + "/" + alt(kind) + END), kind) for kind in ("skills", "experiments")]
DOTTED = re.compile(r"(?<![A-Za-z0-9_.])experiments\.(" + "|".join(sorted((re.escape(u) for (k, u) in AREA if k == "experiments" and "-" not in u), key=len, reverse=True)) + r")(?![A-Za-z0-9_])")
PARENTS = re.compile(r"parents\[(\d+)\](\s*/\s*)(['\"])([^'\"\n]+)\3")

def new_place(old_abs: Path) -> Path | None:
    try: rel = old_abs.relative_to(W).parts
    except ValueError: return None
    if len(rel) >= 2 and rel[0] in ("skills", "experiments") and (rel[0], rel[1]) in AREA:
        return API / AREA[(rel[0], rel[1])] / Path(*rel[2:]) if len(rel) > 2 else API / AREA[(rel[0], rel[1])]
    return None

def rewrite(text: str, old_file: Path, new_file: Path, log: list) -> str:
    def one(m):
        k, sep, q, lit = int(m.group(1)), m.group(2), m.group(3), m.group(4)
        try: target = old_file.parents[k] / lit
        except IndexError: return m.group(0)
        nt = new_place(target) if target.exists() else None
        if nt is None: return m.group(0)
        for k2 in range(len(new_file.parents)):
            base = new_file.parents[k2]
            if base == nt or base in nt.parents:
                rel = str(nt.relative_to(base))
                out = m.group(0) if rel == "." else f"parents[{k2}]{sep}{q}{rel}{q}"
                if out != m.group(0): log.append(f"  rebased {m.group(0)} -> {out}")
                return out
        return m.group(0)
    out = PARENTS.sub(one, text)
    for pattern, kind in RULES:
        out = pattern.sub(lambda m, kind=kind: AREA[(kind, m.group(1))], out)
    return DOTTED.sub(lambda m: AREA[("experiments", m.group(1))].replace("/", "."), out)

def working(u):
    for p in u.rglob("*.py"):
        rel = p.relative_to(u).parts
        if "__pycache__" not in rel and not (rel[0] == "code" and len(rel) > 1) and not any(x in rel for x in ("baseline", "proposed", "installation", "review_install")):
            yield p

KNOWN_ABSENT = {"rollout", "src"}
def missing():
    units = [d for a in sorted(API.iterdir()) if a.is_dir() and a.name not in ("tasks", "knowledge") for d in sorted(a.iterdir()) if d.is_dir()]
    have = {p.stem for u in units for p in working(u)}
    need = collections.defaultdict(set)
    for u in units:
        for p in working(u):
            text = p.read_text(errors="ignore")
            try: tree = ast.parse(text)
            except SyntaxError: continue
            for node in ast.walk(tree):
                mods = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else \
                       [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else []
                for m in mods:
                    if m in have or m in sys.stdlib_module_names or m in KNOWN_ABSENT or (API / m).is_dir() or m == "hub":
                        continue
                    try:
                        if importlib.util.find_spec(m) is not None: continue
                    except (ImportError, ValueError): pass
                    need[m].add(p)
            for lit in re.findall(r"['\"]((?:[a-z_]+/)[A-Za-z0-9_\-]+/[A-Za-z0-9_\-/]+\.py)['\"]", text):
                if (API / lit.split("/")[0]).is_dir() and not (API / lit).is_file():
                    need["@" + lit].add(p)
    return need

brought = []
for round_ in range(6):
    need = missing()
    todo = []
    for m, users in sorted(need.items()):
        if m.startswith("@"):                                   # a script named by its path
            unit = "/".join(m[1:].split("/")[:2]); name = Path(m).name
            back = {v: k for k, v in AREA.items()}
            kind_unit = back.get(unit)
            src = W / kind_unit[0] / kind_unit[1] / name if kind_unit else None
            if src and src.is_file(): todo.append((src, API / m[1:]))
            continue
        cands = [p for p in W.glob(f"experiments/*/{m}.py")] + [p for p in W.glob(f"skills/*/scripts/{m}.py")]
        cands = [c for c in cands if new_place(c) is not None]
        if not cands: continue
        # the copy in the unit that its users already put on their import path, else the first
        text_users = " ".join(u.read_text(errors="ignore") for u in users)
        cands.sort(key=lambda c: (-text_users.count(c.parent.name), str(c)))
        todo.append((cands[0], new_place(cands[0])))
    todo = [(s, d) for s, d in todo if not d.exists()]
    if not todo: break
    for src, dst in todo:
        log = []
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(rewrite(src.read_text(), src, dst, log))
        brought.append((str(src.relative_to(W)), str(dst.relative_to(NEW))))
        print("brought", src.relative_to(W), "->", dst.relative_to(NEW)); [print(l) for l in log]
        test = src.with_name("test_" + src.name)
        if test.is_file() and not dst.with_name(test.name).exists():
            dst.with_name(test.name).write_text(rewrite(test.read_text(), test, dst.with_name(test.name), log))
            brought.append((str(test.relative_to(W)), str(dst.with_name(test.name).relative_to(NEW))))
            print("   with its test", test.name)
left = missing()
print("still missing:", {m: len(u) for m, u in left.items()})
json.dump(brought, open("/home/user/src/google/wetrobo-hub/state/tidy-20261202/brought.json", "w"), indent=1)
