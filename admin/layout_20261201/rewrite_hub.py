"""Phase B: the hub's own code, tests, admin scripts and docs name the new places (mechanical part).
shared/ and methods/ need logic changes and are edited by hand afterwards."""
import re, sys
from pathlib import Path
NEW = Path(sys.argv[1]).resolve()
Q = r"([\"'])"
JOIN_ANY = {"registry": ['site', 'registry'], "arms": ['site', 'arms'], "proven": ['api', 'tasks', 'proven'],
            "designs": ['api', 'parts']}
JOIN_ROOT = {"tasks": ['api', 'tasks'], "bin": ['admin', 'bin'], "printer": ['admin', 'printer'],
             "sam3": ['admin', 'sam3'], "examples": ['admin', 'examples']}
ROOTISH = r"(?:ROOT|HUB|HUB_ROOT|hub_root|hub|root|repo|REPO)"
B = r"(?<![\w/.\-])"
STRINGS = [
    (re.compile(B + r"examples/arms"), "admin/examples/arms"),
    (re.compile(B + r"registry/knowledge"), "api/knowledge"),
    (re.compile(B + r"registry/"), "site/registry/"),
    (re.compile(B + r"arms/(?=[\w<*{.$])"), "site/arms/"),
    (re.compile(B + r"proven/"), "api/tasks/proven/"),
    (re.compile(B + r"tasks/(?=[\w<*{.$])"), "api/tasks/"),
    (re.compile(B + r"designs/"), "api/parts/"),
    (re.compile(B + r"bin/(bwrap|codex)\b"), r"admin/bin/\1"),
    (re.compile(B + r"printer/"), "admin/printer/"),
    (re.compile(B + r"sam3/"), "admin/sam3/"),
    (re.compile(B + r"examples/"), "admin/examples/"),
]


def joins(text: str) -> str:
    def repl(parts):
        return lambda m: m.group(1) + " / ".join(f'{m.group(2)}{p}{m.group(2)}' for p in parts)
    # x / "registry" / "knowledge" first
    text = re.sub(r"(/\s*)" + Q + r"registry\2\s*/\s*" + Q + r"knowledge\3",
                  lambda m: f'{m.group(1)}{m.group(2)}api{m.group(2)} / {m.group(2)}knowledge{m.group(2)}', text)
    for name, parts in JOIN_ANY.items():
        text = re.sub(r"(/\s*)" + Q + name + r"\2", repl(parts), text)
    for name, parts in JOIN_ROOT.items():
        text = re.sub(r"(\b" + ROOTISH + r"\s*/\s*)" + Q + name + r"\2", repl(parts), text)
    return text


changed = []
targets = [p for p in (NEW / "hub").rglob("*") if p.is_file() and p.suffix in (".py", ".md", ".sh", ".json", ".txt")]
targets += [p for p in (NEW / "admin").rglob("*") if p.is_file() and p.suffix in (".py", ".md", ".sh", ".rules", ".sbatch", "")]
targets += [p for p in (NEW / "docs").rglob("*.md")] + [NEW / "README.md", NEW / ".gitignore"]
for path in targets:
    if "__pycache__" in path.parts or "cone-e-description" in path.parts or "urdf" in path.parts:
        continue
    try:
        text = path.read_text()
    except (UnicodeDecodeError, OSError):
        continue
    out = joins(text) if path.suffix == ".py" else text
    for pattern, repl in STRINGS:
        out = pattern.sub(repl, out)
    if out != text:
        path.write_text(out)
        changed.append(str(path.relative_to(NEW)))
print(len(changed), "files changed")
