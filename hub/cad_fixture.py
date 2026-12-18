"""A fixture's CAD (STEP) → what the bench needs: its size, a mesh for display and a coarse
mesh for collision, kept under api/parts/fixtures/<name>/.

The checked-in geometry is a nominal prior (CLAUDE.md: SAM-calibrated digital twin) —
where the fixture stands comes from the cameras at run time; this gives its shape.
Needs the `cad` conda environment (cadquery / OCP): run it with that interpreter.

    ~/miniforge3/envs/cad/bin/python hub/cad_fixture.py import --name vk-x1100-head --step "VK-X head.stp" \
        [--scale 0.001] [--fine-tol 0.5] [--coarse-tol 3.0]
    python3 hub/cad_fixture.py hull --name vk-x1100-head      # convex envelope for collision (scipy only)
    python3 hub/cad_fixture.py show --name vk-x1100-head

Writes api/parts/fixtures/<name>/{<name>.stl, <name>.coarse.stl, fixture.json} — the json
holds the bounding box in metres, the mesh sizes, the source file and its STEP header.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "api" / "parts" / "fixtures"


def step_header(path: Path) -> dict:
    head = path.read_bytes()[:2000].decode("utf-8", errors="replace")
    out = {}
    for key in ("FILE_DESCRIPTION", "FILE_NAME", "FILE_SCHEMA"):
        i = head.find(key)
        if i >= 0:
            out[key] = " ".join(head[i:i + 200].split())[:160]
    return out


def import_step(name: str, step: Path, scale: float, fine_tol: float, coarse_tol: float) -> dict:
    import cadquery as cq
    t0 = time.time()
    shape = cq.importers.importStep(str(step))
    solids = shape.solids().vals()
    bb = shape.val().BoundingBox()
    size_units = [bb.xlen, bb.ylen, bb.zlen]
    out_dir = FIXTURES / name
    out_dir.mkdir(parents=True, exist_ok=True)
    # the mesh in metres, origin kept as the CAD's (the bench measures where it stands)
    scaled = shape.val().scale(scale) if scale != 1.0 else shape.val()
    fine, coarse = out_dir / f"{name}.stl", out_dir / f"{name}.coarse.stl"
    cq.exporters.export(cq.Workplane().add(scaled), str(fine), tolerance=fine_tol * scale, angularTolerance=0.2)
    cq.exporters.export(cq.Workplane().add(scaled), str(coarse), tolerance=coarse_tol * scale, angularTolerance=0.5)
    info = {
        "name": name, "source": step.name, "source_sha256": hashlib.sha256(step.read_bytes()).hexdigest(),
        "step_header": step_header(step), "imported": time.strftime("%Y-%m-%d %H:%M"),
        "solids": len(solids), "cad_units_to_m": scale,
        "bbox_m": {"min": [bb.xmin * scale, bb.ymin * scale, bb.zmin * scale],
                   "max": [bb.xmax * scale, bb.ymax * scale, bb.zmax * scale],
                   "size": [v * scale for v in size_units]},
        "meshes": {"fine": {"file": fine.name, "bytes": fine.stat().st_size, "tolerance_m": fine_tol * scale},
                   "coarse": {"file": coarse.name, "bytes": coarse.stat().st_size, "tolerance_m": coarse_tol * scale}},
        "import_s": round(time.time() - t0, 1),
        "note": "nominal geometry; the fixture's pose on the bench comes from the cameras, never from this file",
    }
    (out_dir / "fixture.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
    return info


def read_binary_stl(path: Path):
    """Vertices of a binary STL as an (N, 3) array (no library beyond numpy)."""
    import numpy as np
    data = path.read_bytes()
    n = int.from_bytes(data[80:84], "little")
    rec = np.frombuffer(data[84:84 + n * 50], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    return rec["v"].reshape(-1, 3)


def write_binary_stl(path: Path, tri):
    import numpy as np
    tri = np.asarray(tri, np.float32)                     # (M, 3, 3)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tri), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"], rec["v"] = n, tri
    path.write_bytes(b"\0" * 80 + len(tri).to_bytes(4, "little") + rec.tobytes())


def hull(name: str, sample: int = 200000) -> dict:
    """A convex envelope of the fixture for collision checks: small enough for git and for
    a scene file, conservative where the shape is concave (the objective's overhang)."""
    import numpy as np
    from scipy.spatial import ConvexHull
    out_dir = FIXTURES / name
    info = json.loads((out_dir / "fixture.json").read_text())
    v = read_binary_stl(out_dir / info["meshes"]["coarse"]["file"])
    if len(v) > sample:
        v = v[np.random.default_rng(0).choice(len(v), sample, replace=False)]
    h = ConvexHull(v)
    tri = v[h.simplices]
    path = out_dir / f"{name}.hull.stl"
    write_binary_stl(path, tri)
    info["meshes"]["hull"] = {"file": path.name, "bytes": path.stat().st_size, "faces": int(len(h.simplices)),
                              "volume_m3": round(float(h.volume), 5), "note": "convex envelope, for collision"}
    (out_dir / "fixture.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
    return info["meshes"]["hull"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import")
    i.add_argument("--name", required=True)
    i.add_argument("--step", required=True, type=Path)
    i.add_argument("--scale", type=float, default=0.001, help="CAD units to metres (STEP is usually mm)")
    i.add_argument("--fine-tol", type=float, default=0.5, help="tessellation tolerance, CAD units")
    i.add_argument("--coarse-tol", type=float, default=3.0)
    s = sub.add_parser("show")
    s.add_argument("--name", required=True)
    h = sub.add_parser("hull")
    h.add_argument("--name", required=True)
    a = ap.parse_args()
    if a.cmd == "import":
        print(json.dumps(import_step(a.name, a.step, a.scale, a.fine_tol, a.coarse_tol), indent=1, ensure_ascii=False))
    elif a.cmd == "hull":
        print(json.dumps(hull(a.name), indent=1))
    else:
        print((FIXTURES / a.name / "fixture.json").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
