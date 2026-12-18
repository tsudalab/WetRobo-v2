"""Phase C2: the few places that build a path from a base folder and a list of unit names.

    X / 'experiments'   (the old kind folder as its own segment)  ->  X          (X is the api root, or a workspace)
    'molmo_er_grasp', 'flask_cycles/translate.py' ... in those files  ->  'see/molmo_er_grasp', 'carry/flask_cycles/...'
    base = Path(__file__).resolve().parents[1]  + a loop over unit names  ->  parents[2] and area-qualified names
"""
import json, re, sys
from pathlib import Path
NEW = Path(sys.argv[1]).resolve()
L = json.load(open(Path(__file__).with_name("layout.json")))["layout"]
AREA = {}
for old, new in L.items():
    p = old.split("/")
    AREA[(p[1], p[2]) if p[0] == "shared" else (p[0], p[1])] = new.split("/")[1]
SEGMENT = re.compile(r"\s*/\s*(['\"])(experiments|skills)\1")
BASE1 = re.compile(r"^(\s*(?:base|EXPERIMENTS)\s*=\s*Path\(__file__\)\.resolve\(\)\.parents)\[1\]\s*$", re.M)
LOOP_FILES = {"api/cap/cap_rotation/fit_move_capture.py", "api/cap/cap_rotation/fixture_entry.py"}


def qualify(text: str, kind: str) -> str:
    names = sorted((u for (k, u) in AREA if k == kind), key=len, reverse=True)
    pattern = re.compile(r"(['\"])(" + "|".join(map(re.escape, names)) + r")((?:/[^'\"\n]*)?)\1")
    return pattern.sub(lambda m: f"{m.group(1)}{AREA[(kind, m.group(2))]}/{m.group(2)}{m.group(3)}{m.group(1)}", text)


changed = []
for path in sorted((NEW / "api").rglob("*.py")):
    rel = path.relative_to(NEW)
    if len(rel.parts) > 3 and rel.parts[3] == "code":
        continue
    text = path.read_text(errors="ignore")
    kinds = {m.group(2) for m in SEGMENT.finditer(text)}
    out = text
    if kinds:
        out = SEGMENT.sub("", out)
        for kind in sorted(kinds):
            out = qualify(out, kind)
    if str(rel) in LOOP_FILES:
        out = BASE1.sub(r"\1[2]", out)
        out = qualify(out, "experiments")
    if out != text:
        path.write_text(out)
        changed.append(str(rel))
print(len(changed), "files:", changed)
