"""Named objects: label something once, find it by name from then on.

A label is what an object looks like and what it measures, never where it was:
positions change, and knowledge that only works where it was recorded is not what
this lab keeps. Each label holds

* appearance — the object's SAM embedding under its mask, one per camera and per
  example, so it can be found again anywhere in a new frame (hub/segmentd.find);
* a depth signature — height above the table, footprint, and whether depth sees
  through it — used to check that what was found is plausibly the same object;
* a text prompt, for SAM 3 when a GPU server is connected;
* a picture of the example, for people.

    labels live in site/registry/objects/<name>.json (readable by every member)
"""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OBJECTS = ROOT / "state" / "objects"          # members may add labels: state is writable


def _request(header: dict, *parts: bytes, timeout_ms: int = 30000) -> list[bytes]:
    from hub.segment import ask
    reply = ask(header, *parts, timeout_ms=timeout_ms)
    if not json.loads(reply[0]).get("ok"):
        raise RuntimeError(json.loads(reply[0]).get("error"))
    return reply


def _png(mask: np.ndarray) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(mask.astype(np.uint8) * 255).save(buf, "PNG")
    return buf.getvalue()


def label(name: str, camera: str, mask: np.ndarray, frame, author: str,
          text_prompt: str = "", notes: str = "", plane: dict | None = None) -> dict:
    """Add one example of an object (for this camera) to its label."""
    from hub import vision
    from hub.segment import _jpeg
    if not name.replace("_", "").replace("-", "").isalnum():
        raise ValueError("object names are plain words: flask, petri_dish, cap")
    reply = _request({"op": "describe"}, _jpeg(frame.rgb), _png(mask))
    feature = json.loads(reply[0])["feature"]
    measured = vision.measure_mask(frame, mask, plane)
    path = OBJECTS / f"{name}.json"
    OBJECTS.mkdir(parents=True, exist_ok=True)
    record = json.loads(path.read_text()) if path.is_file() else {
        "name": name, "text_prompt": text_prompt or name.replace("_", " "), "examples": {},
        "created_s": time.time()}
    if text_prompt:
        record["text_prompt"] = text_prompt
    if notes:
        record["notes"] = notes
    record["examples"].setdefault(camera, []).append({
        "feature": feature, "author": author, "unix_s": time.time(),
        "see_through": bool(measured.get("see_through")),
        "height_above_table_m": measured.get("height_above_table_m"),
        "extent_m": measured.get("extent_m")})
    record["examples"][camera] = record["examples"][camera][-6:]   # newest few per camera
    record["updated_s"] = time.time()
    path.write_text(json.dumps(record, indent=1) + "\n")
    ys, xs = np.nonzero(mask)
    pad = 12
    crop = frame.rgb[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    from PIL import Image
    Image.fromarray(crop).save(OBJECTS / f"{name}.{camera}.jpg", quality=88)
    return {"name": name, "camera": camera,
            "examples_for_camera": len(record["examples"][camera]),
            "depth_signature": {k: measured.get(k) for k in
                                ("see_through", "height_above_table_m", "extent_m")}}


FACT_FIELDS = ("product", "maker", "dims_mm", "mass_g", "transparent", "cap_colour", "fragile",
               "grasp_notes", "notes", "consumable",
               "rack")     # a rack's colour, deck height and hole sizes: api/see/rack-holes finds its free holes


def records() -> list[dict]:
    out = []
    for path in sorted(OBJECTS.glob("*.json")) if OBJECTS.is_dir() else []:
        try:
            out.append(json.loads(path.read_text()))
        except (OSError, ValueError):
            continue
    return out


def record(name: str) -> dict:
    path = OBJECTS / f"{name}.json"
    if not path.is_file():
        raise KeyError(f"no object called {name}; see the catalogue")
    return json.loads(path.read_text())


def describe(name: str, author: str, quote: str = "", **facts) -> dict:
    """What is known about an object beyond how it looks: product, size, material, how
    to grasp it. Fields given replace; others are kept; the source is remembered.
    A label (examples) need not exist yet: a described object is found later by name."""
    if not name.replace("_", "").replace("-", "").isalnum():
        raise ValueError("object names are plain words: flask, petri_dish, cap")
    OBJECTS.mkdir(parents=True, exist_ok=True)
    path = OBJECTS / f"{name}.json"
    rec = json.loads(path.read_text()) if path.is_file() else {
        "name": name, "text_prompt": name.replace("_", " "), "examples": {}, "created_s": time.time()}
    current = rec.get("facts") or {}
    for key, value in facts.items():
        if key in FACT_FIELDS and value not in (None, ""):
            current[key] = value
    current["source"] = {"author": author, "when": time.strftime("%Y-%m-%d"), "quote": quote[:300]}
    rec["facts"] = current
    rec["updated_s"] = time.time()
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    return {"name": name, "facts": current}


def catalogue() -> list[dict]:
    out = []
    for record_ in records():
        out.append({"name": record_["name"], "text_prompt": record_.get("text_prompt"),
                    "cameras": {cam: len(ex) for cam, ex in record_["examples"].items()},
                    "see_through": any(e.get("see_through") for exs in record_["examples"].values()
                                       for e in exs),
                    "notes": record_.get("notes", ""),
                    "facts": {k: v for k, v in (record_.get("facts") or {}).items() if k != "source"}})
    return out


def find(name: str, frame, plane: dict | None = None, candidates: int = 3,
         min_match: float = 0.88) -> dict:
    """Find a labelled object in this frame by appearance, and check it by depth."""
    from PIL import Image
    from hub import vision
    from hub.segment import _jpeg
    path = OBJECTS / f"{name}.json"
    if not path.is_file():
        raise KeyError(f"no label called {name}; see the catalogue, or label it first")
    record = json.loads(path.read_text())
    examples = record["examples"].get(frame.camera) or \
        [e for exs in record["examples"].values() for e in exs]
    same_camera = frame.camera in record["examples"]
    reply = _request({"op": "find", "exemplars": [e["feature"] for e in examples],
                      "candidates": candidates}, _jpeg(frame.rgb))
    header = json.loads(reply[0])
    masks = [np.asarray(Image.open(io.BytesIO(p))) > 127 for p in reply[1:]]
    expected_height = np.median([e["height_above_table_m"] for e in examples
                                 if e.get("height_above_table_m") is not None] or [np.nan])
    found = []
    for result, mask in zip(header["results"], masks):
        measured = vision.measure_mask(frame, mask, plane)
        ys, xs = np.nonzero(mask)
        checks = {}
        if plane is not None and not np.isnan(expected_height) and not record_is_clear(examples):
            got = measured.get("height_above_table_m")
            if got is not None:
                checks["height_matches"] = bool(abs(got - expected_height)
                                                < max(0.02, 0.4 * expected_height))
        found.append({"match": round(result["match"], 3), "sam_score": round(result["sam_score"], 3),
                      "box_rgb_xyxy": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                      "measurement": measured, "checks": checks,
                      "accepted": bool(result["match"] >= min_match and all(checks.values())),
                      "_mask": mask})
    found.sort(key=lambda f: -f["match"])
    # Several seed points often land on the same object; keep one answer per object.
    distinct = []
    for item in found:
        if all((item["_mask"] & kept["_mask"]).sum() / max(1, (item["_mask"] | kept["_mask"]).sum())
               < 0.5 for kept in distinct):
            distinct.append(item)
    found = distinct
    return {"name": name, "camera": frame.camera, "found": found,
            "facts": {k: v for k, v in (record.get("facts") or {}).items() if k != "source"},
            "learned_on_this_camera": same_camera, "encode_ms": header["encode_ms"],
            "note": None if same_camera else
            "no example from this camera yet: matched with another camera's examples, "
            "so trust the match less and label it here once"}


def record_is_clear(examples: list[dict]) -> bool:
    return any(e.get("see_through") for e in examples)
