"""Phase C: make the moved code and instructions point at the new places (run in the worktree).

    python rewrite.py <new repo> <old repo (the baseline copy)> [--check]

1. `Path(...).parents[k] / 'literal'` in Python: the old expression is evaluated against the old tree; if it named
   something that existed, the expression is rewritten to name the same thing at its new place.
2. Text (Python, Markdown, shell): shared/<kind>/U and methods/U -> api/<area>/U; <kind>/U -> <area>/U;
   Python dotted experiments.U -> <area>.U.
Method records' code/ snapshots and data files (json, jsonl, csv) are left as they were written.
"""
import json, re, sys
from pathlib import Path

NEW, OLD = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
CHECK = "--check" in sys.argv
L = json.load(open(Path(__file__).with_name("layout.json")))["layout"]
FIXED = [("registry/knowledge", "api/knowledge"), ("proven", "api/tasks/proven"), ("tasks", "api/tasks"),
         ("arms", "site/arms"), ("registry", "site/registry"), ("bin", "admin/bin"), ("printer", "admin/printer"),
         ("sam3", "admin/sam3"), ("examples", "admin/examples"), ("designs", "api/parts"),
         ("shared/skills", "api"), ("shared/experiments", "api"), ("shared", "api"), ("methods", "api")]
PREFIX = sorted(list(L.items()) + FIXED, key=lambda kv: -len(kv[0]))
BACK = sorted(((n, o) for o, n in L.items()), key=lambda kv: -len(kv[0]))


def to_new(rel: str) -> str:
    """An old repo-relative path at its new place."""
    for old, new in PREFIX:
        if rel == old or rel.startswith(old + "/"):
            return new + rel[len(old):]
    return rel


def to_old(rel: str) -> list[str]:
    """The old places a new api/<area>/<unit>/... path may have come from (merged folders have several)."""
    out = []
    for new, old in BACK:
        if rel == new or rel.startswith(new + "/"):
            out.append(old + rel[len(new):])
    return out


AREA = {}                                              # (kind, unit) -> area
for old, new in L.items():
    parts = old.split("/")
    kind, unit = (parts[1], parts[2]) if parts[0] == "shared" else (parts[0], parts[1])
    AREA[(kind, unit)] = new.split("/")[1]
END = r"(?![A-Za-z0-9_\-])"


def alt(kind):
    names = sorted((u for (k, u) in AREA if k == kind), key=len, reverse=True)
    return "(" + "|".join(map(re.escape, names)) + ")"


RULES = [
    (re.compile(r"shared/(skills|experiments)/" + alt("skills").replace(")", "|") + alt("experiments")[1:] + END),
     lambda m: f"api/{AREA.get((m.group(1), m.group(2))) or AREA.get(('skills', m.group(2))) or AREA[('experiments', m.group(2))]}/{m.group(2)}"),
    (re.compile(r"(?<![A-Za-z0-9_./\-])methods/" + alt("methods") + END), lambda m: f"api/{AREA[('methods', m.group(1))]}/{m.group(1)}"),
    # a workspace's own experiments/ and skills/ keep their names: only the shared tree's are renamed
    (re.compile(r"(?<!work/)(?<!wetrobo/)(?<![A-Za-z0-9_\-])skills/" + alt("skills") + END), lambda m: f"{AREA[('skills', m.group(1))]}/{m.group(1)}"),
    (re.compile(r"(?<!work/)(?<!wetrobo/)(?<![A-Za-z0-9_\-])experiments/" + alt("experiments") + END),
     lambda m: f"{AREA[('experiments', m.group(1))]}/{m.group(1)}"),
]
DOTTED = re.compile(r"(?<![A-Za-z0-9_.])experiments\." + "(" + "|".join(
    sorted((re.escape(u) for (k, u) in AREA if k == "experiments" and "-" not in u), key=len, reverse=True)) + r")(?![A-Za-z0-9_])")
PARENTS = re.compile(r"parents\[(\d+)\](\s*/\s*)(['\"])([^'\"\n]+)\3")
TEXT = {".py", ".md", ".sh", ".txt", ".toml", ".yaml", ".yml", ".cfg", ".ini"}


def rebase(new_file: Path, text: str, log: list) -> str:
    olds = [OLD / o for o in to_old(str(new_file.relative_to(NEW)))]
    olds = [o for o in olds if o.is_file()]
    if not olds:
        return text
    old_file = olds[0]

    def one(m):
        k, sep, quote, literal = int(m.group(1)), m.group(2), m.group(3), m.group(4)
        try:
            target = old_file.parents[k] / literal
        except IndexError:
            return m.group(0)
        if not target.exists() or OLD not in target.resolve().parents and target.resolve() != OLD:
            return m.group(0)
        new_target = NEW / to_new(str(target.resolve().relative_to(OLD)))
        if not new_target.exists():
            log.append(f"UNRESOLVED {new_file.relative_to(NEW)}: {m.group(0)} -> {new_target.relative_to(NEW)} is missing")
            return m.group(0)
        for k2 in range(len(new_file.parents)):
            base = new_file.parents[k2]
            if base == new_target or base in new_target.parents:
                rel = str(new_target.relative_to(base))
                if rel == ".":
                    return m.group(0)
                out = f"parents[{k2}]{sep}{quote}{rel}{quote}"
                if out != m.group(0):
                    log.append(f"rebased {new_file.relative_to(NEW)}: {m.group(0)} -> {out}")
                return out
        return m.group(0)
    return PARENTS.sub(one, text)


def main():
    changed, log, files = 0, [], 0
    roots = [NEW / "api", NEW / "hub" / "agent", NEW / "docs", NEW / "README.md"]
    for root in roots:
        for path in ([root] if root.is_file() else sorted(root.rglob("*"))):
            if not path.is_file() or path.suffix not in TEXT or ".git" in path.parts:
                continue
            rel = path.relative_to(NEW).parts
            if rel[0] == "api" and len(rel) > 3 and rel[3] == "code":
                continue                                # a method record's snapshot of code: as it was written
            try:
                text = path.read_text()
            except (UnicodeDecodeError, OSError):
                continue
            files += 1
            out = rebase(path, text, log) if path.suffix == ".py" else text
            for pattern, repl in RULES:
                out = pattern.sub(repl, out)
            if path.suffix == ".py":
                out = DOTTED.sub(lambda m: f"{AREA[('experiments', m.group(1))]}.{m.group(1)}", out)
            if out != text:
                changed += 1
                if not CHECK:
                    path.write_text(out)
    Path(__file__).with_name("rewrite.log").write_text("\n".join(log) + "\n")
    print(f"text files looked at {files}, changed {changed}; rebased {sum(l.startswith('rebased') for l in log)}, "
          f"unresolved {sum(l.startswith('UNRESOLVED') for l in log)}")
    for l in [l for l in log if l.startswith("UNRESOLVED")][:20]:
        print(" ", l)


if __name__ == "__main__":
    main()
