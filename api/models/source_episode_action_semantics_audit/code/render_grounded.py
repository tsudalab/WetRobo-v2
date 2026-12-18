#!/usr/bin/env python3
"""Compare explicit 2D routes with and without supplied coarse image anchors.

Last schema review 2026-10-10: grounding_cases.json and infer_saved route_json.
Strict parsing is reused from render_routes. All conditions share the manifest's
comparison_source background; actual inference PNG/hash/prompt remain separate.
Anchors are coarse manual image regions, not precise jaw ground truth or 3D poses.
No interpolation, waypoint addition, path correction, robot call or auto scoring.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import textwrap
import uuid

from PIL import Image, ImageDraw, ImageOps

import render_routes as routes


CONDITIONS = ("image_only", "coordinates", "coordinates_marked")


def anchored_point(value, image_size):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Anchor pixel_xy must have two values")
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= size for v, size in zip(value, image_size)):
        raise ValueError("Anchor outside image")
    return tuple(value)


def parse_case(case, root, results):
    case_id = case["id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id) or case["condition"] not in CONDITIONS:
        raise ValueError("Invalid case ID or condition")
    source = case["comparison_source"]
    source_path = (root / source["path"]).resolve()
    source_path.relative_to(root)
    image = routes.shared.oriented_image(source_path, source.get("rotation_clockwise_deg", 0))
    actual_entry = case["input"]["images"][0]
    actual_path = (root / actual_entry["path"]).resolve()
    actual_path.relative_to(root)
    anchors = {key: anchored_point(case["anchors"][key]["pixel_xy"], image.size) for key in ("start", "target")}
    record = {"case_id": case_id, "base_case": case["base_case"], "condition": case["condition"],
              "render_status": "not_run", "source": str(source_path), "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
              "actual_input_image": str(actual_path), "actual_input_sha256": hashlib.sha256(actual_path.read_bytes()).hexdigest(),
              "source_size": list(image.size), "anchors": case["anchors"],
              "anchors_supplied_to_model": case["condition"] != "image_only",
              "anchor_status": "coarse manually inspected 2D regions; not exact jaw ground truth",
              "robot_actions_executed": False, "native_molmoact2_policy": False}
    folder = results / case_id / "route_json"
    result_path, text_path = folder / "result.json", folder / "generated.txt"
    try:
        if result_path.is_file():
            result = json.loads(result_path.read_text())
            record["inference_provenance"] = result
            record["result_sha256"] = hashlib.sha256(result_path.read_bytes()).hexdigest()
            if result.get("case_id") != case_id or result.get("task_id") != "route_json":
                raise ValueError("Unexpected result case/task")
            if result.get("route_experiment_condition", case["condition"]) != case["condition"]:
                raise ValueError("Experiment condition mismatch")
            meta = result["input_images"][0]
            if meta["sha256"] != record["actual_input_sha256"]:
                raise ValueError("Actual inference PNG hash mismatch")
            if meta.get("rotation_clockwise_deg", 0) != actual_entry.get("rotation_clockwise_deg", 0):
                raise ValueError("Input rotation mismatch")
            if meta["oriented_size"] != list(image.size):
                raise ValueError("Input/comparison coordinate frame dimensions differ")
            text = text_path.read_text()
            record["actual_generated_text"] = text
            record["generated_sha256"] = hashlib.sha256(text.encode()).hexdigest()
            record["answer"] = routes.parse_answer(text, result.get("generation_limit_reached") is not False)
            record["render_status"] = record["answer"]["status"]
            if record["answer"]["status"] == "proposed":
                points = [(p["x"] / 1000 * image.width, p["y"] / 1000 * image.height) for p in record["answer"]["waypoints"]]
                record["descriptive_pixel_distances_not_success_scores"] = {
                    "first_returned_point_to_reference_start": math.dist(points[0], anchors["start"]),
                    "closest_returned_waypoint_to_reference_target": min(math.dist(point, anchors["target"]) for point in points),
                    "limit": "Reference anchors are supplied in two conditions; matching them is not independent perception or a valid 3D route."}
    except (ValueError, KeyError, OSError, TypeError, IndexError) as exc:
        record.pop("answer", None)
        record["render_status"], record["error"] = "rejected_invalid_output", str(exc)
    return image, anchors, record


def render(image, anchors, record, output):
    width, height = image.size
    reason = record.get("answer", {}).get("reason") or record.get("error", "No inference recorded")
    lines = textwrap.wrap(reason, 86)
    top = 145
    canvas = Image.new("RGB", (width, top + height + 100 + 25 * len(lines)), "#151921")
    draw = ImageDraw.Draw(canvas)
    font = routes.font(20)
    draw.text((12, 8), f"Molmo2-ER EXPLICIT WAYPOINT PROMPT / {record['condition']}", font=font, fill="white")
    draw.text((12, 36), "UNVERIFIED / NOT EXECUTED / NOT PHYSICS", font=font, fill="#ffc96b")
    draw.text((12, 64), record["base_case"] + " / " + record["render_status"], font=font, fill="white")
    anchor_label = "S/T diamonds: supplied input anchors (coarse 2D)" if record["anchors_supplied_to_model"] else "S/T diamonds: viewer references ONLY; NOT supplied to model"
    draw.text((12, 93), anchor_label, font=font, fill="#ffbd47" if record["anchors_supplied_to_model"] else "#c9c9c9")
    draw.text((12, 119), "Numbered circles + pink arrows: model-returned waypoints", font=font, fill="#ff75da")
    canvas.paste(image, (0, top))
    answer = record.get("answer")
    if answer and answer["status"] == "proposed":
        points = [(p["x"] / 1000 * width, top + p["y"] / 1000 * height) for p in answer["waypoints"]]
        for start, end in zip(points, points[1:]):
            routes.arrow(draw, start, end, 7)
        for index, (x, y) in enumerate(points):
            draw.ellipse((x-11, y-11, x+11, y+11), fill="white", outline="#fb20b6", width=4)
            draw.text((x+16, y-11), str(index), font=routes.font(25), fill="white", stroke_width=3, stroke_fill="black")
    else:
        label = "NO ROUTE RETURNED" if record["render_status"] == "insufficient_visibility" else "NO ROUTE DRAWN"
        draw.rectangle((10, top+10, width-10, top+55), fill="#151921")
        draw.text((20, top+19), label, font=font, fill="#ffc96b")
    for key, label in (("start", "S"), ("target", "T")):
        x, y = anchors[key]
        y += top
        color = "#ffbd47" if record["anchors_supplied_to_model"] else "#c9c9c9"
        draw.polygon([(x, y-17), (x+17, y), (x, y+17), (x-17, y)], outline=color, width=4)
        draw.text((x-32, y-35), label, font=routes.font(24), fill=color, stroke_width=2, stroke_fill="black")
    draw.text((12, top+height+12), "Comparison background is identical across the three conditions.", font=font, fill="white")
    draw.text((12, top+height+42), "Model reason / parser message (not a physical finding):", font=font, fill="#ffc96b")
    for index, line in enumerate(lines):
        draw.text((12, top+height+72+25*index), line, font=font, fill="white")
    canvas.save(output, quality=94)


def data_uri(path):
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return f'data:{mime};base64,' + base64.b64encode(path.read_bytes()).decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("grounding_cases.json"))
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--publish-member")
    parser.add_argument("--hub-root", type=Path)
    parser.add_argument("--base-url", default="http://100.64.0.1:8090")
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text())
    root = (args.manifest.parent / data.get("root_relative_to_manifest", ".")).resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for case in data["cases"]:
        image, anchors, record = parse_case(case, root, args.results_dir)
        path = args.output_dir / (case["id"] + ".jpg")
        render(image, anchors, record, path)
        record["visualization"] = str(path)
        records.append(record)
    bases = list(dict.fromkeys(rec["base_case"] for rec in records))
    for base in bases:
        rows = [rec for rec in records if rec["base_case"] == base]
        if len({rec["source_sha256"] for rec in rows}) != 1:
            raise ValueError(f"Comparison backgrounds differ for {base}")
        if len({json.dumps(rec["anchors"], sort_keys=True) for rec in rows}) != 1:
            raise ValueError(f"Comparison reference anchors differ for {base}")
    overview = Image.new("RGB", (1500, len(bases)*850), "#f5f5f2")
    draw = ImageDraw.Draw(overview)
    for row, base in enumerate(bases):
        draw.text((15, row*850+10), base + " / same background, different supplied information", font=routes.font(25), fill="black")
        for col, condition in enumerate(CONDITIONS):
            record = next((rec for rec in records if rec["base_case"] == base and rec["condition"] == condition), None)
            if record:
                with Image.open(record["visualization"]) as picture:
                    thumb = ImageOps.contain(picture, (490, 790))
                    overview.paste(thumb, (col*500+(490-thumb.width)//2, row*850+50))
    overview_path = args.output_dir / "overview.jpg"
    overview.save(overview_path, quality=94)
    summary = {"kind": "molmo2_er_grounded_route_comparison", "robot_actions_executed": False,
               "automatic_scoring": False, "native_molmoact2_policy": False,
               "interpretation": "Supplied anchors test conditional route proposal, not independent perception. Matching 2D anchors does not verify 3D clearance or task success.",
               "cases": records, "overview": str(overview_path)}
    cards = []
    for record in records:
        esc = routes.shared.esc
        cards.append(f'<article><h2>{esc(record["case_id"])}</h2><img src="{data_uri(Path(record["visualization"]))}"><details><summary>Actual input image (may contain supplied markers)</summary><img src="{data_uri(Path(record["actual_input_image"]))}"></details><h3>Actual prompt</h3><pre>{esc(record.get("inference_provenance", {}).get("question", "Not run"))}</pre><h3>Actual model answer</h3><pre>{esc(record.get("actual_generated_text", "Not run"))}</pre><details><summary>Provenance and descriptive distances</summary><pre>{esc(json.dumps(record, indent=2))}</pre></details></article>')
    page = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Grounded route comparison</title><style>body{font:16px system-ui;max-width:1200px;margin:auto;padding:20px}img{max-width:100%}pre{white-space:pre-wrap;overflow-wrap:anywhere}article{margin:30px 0}</style><h1>Molmo2-ER: image-only vs supplied coordinates vs coordinates and markers</h1><p>Coarse manually inspected 2D anchors are not precise jaw ground truth. Baseline S/T references are shown for the viewer but were not given to the model. Only model-returned waypoints are joined. This is not native MolmoAct2 output, executed motion or physics.</p>' + ''.join(cards)
    (args.output_dir / "report.html").write_text(page)
    if args.publish_member:
        member = args.publish_member
        if not re.fullmatch(r"[A-Za-z0-9_-]+", member):
            raise ValueError("Unsafe member name")
        hub = args.hub_root or routes.shared.discover_hub()
        analysis = hub / "state" / "analysis"
        folder = analysis / member
        if not folder.is_dir() or folder.resolve().parent != analysis.resolve():
            raise ValueError("Existing non-redirected member analysis folder required")
        prefix = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-molmo2er-grounded-" + uuid.uuid4().hex[:8]
        url = args.base_url.rstrip("/") + "/analysis/" + member + "/"
        for record in records:
            name = prefix + "-" + record["case_id"] + ".jpg"
            routes.shared.atomic_write(folder/name, Path(record["visualization"]).read_bytes())
            record["published_url"] = url+name
        summary["overview_url"], summary["index_url"] = url+prefix+"-overview.jpg", url+prefix+".json"
        routes.shared.atomic_write(folder/(prefix+".json"), (json.dumps(summary, indent=2)+"\n").encode())
        routes.shared.atomic_write(folder/(prefix+"-overview.jpg"), overview_path.read_bytes())
    (args.output_dir/"render_summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps({"cases": [{"id": rec["case_id"], "status": rec["render_status"]} for rec in records],
                      "overview": str(overview_path), "overview_url": summary.get("overview_url"), "index_url": summary.get("index_url")}))


if __name__ == "__main__":
    main()
