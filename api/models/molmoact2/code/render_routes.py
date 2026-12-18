#!/usr/bin/env python3
"""Strictly parse explicit Molmo2-ER waypoint answers and visualize proposals.

Last source review: 2026-10-10, Molmo2-ER infer_saved.py result provenance schema.
These are prompt-requested 2D waypoints, not native MolmoAct2 policy actions.
No robot/model inference, waypoint insertion, collision correction or physics.
Only an entire JSON object or one exact JSON markdown fence is accepted.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import textwrap
import uuid

from PIL import Image, ImageDraw, ImageFont, ImageOps


HELPERS = Path(__file__).resolve().parent.parent / "molmoact_offline" / "report.py"
SPEC = importlib.util.spec_from_file_location("molmo_route_report_helpers", HELPERS)
shared = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shared)


def parse_answer(text, generation_limit_reached=False):
    if generation_limit_reached:
        raise ValueError("generation_limit_reached: partial answers are not routes")
    content = text.strip()
    if content.startswith("```"):
        match = re.fullmatch(r"```(?:json)?\n([\s\S]*?)\n```", content)
        if not match:
            raise ValueError("Only one exact JSON markdown fence is allowed")
        content = match.group(1)
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result
    data = json.loads(content, object_pairs_hook=unique_keys)
    if not isinstance(data, dict) or set(data) != {"status", "waypoints", "reason"}:
        raise ValueError("Expected exactly status, waypoints, reason")
    if data["status"] not in ("proposed", "insufficient_visibility"):
        raise ValueError("Unrecognized route status")
    if not isinstance(data["reason"], str) or not data["reason"].strip():
        raise ValueError("reason must be a nonempty string")
    points = data["waypoints"]
    if not isinstance(points, list):
        raise ValueError("waypoints must be a list")
    if data["status"] == "insufficient_visibility":
        if points:
            raise ValueError("insufficient_visibility must not include a route")
        return data
    if len(points) < 2:
        raise ValueError("A proposed route requires at least two waypoints")
    for index, point in enumerate(points):
        if not isinstance(point, dict) or set(point) != {"step", "x", "y", "phase"}:
            raise ValueError("Each waypoint must contain exactly step, x, y, phase")
        if type(point["step"]) is not int or point["step"] != index:
            raise ValueError("Waypoint steps must be contiguous integers starting at zero")
        if not isinstance(point["phase"], str) or not point["phase"].strip():
            raise ValueError("Waypoint phase must be a nonempty string")
        for axis in ("x", "y"):
            value = point[axis]
            if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1000:
                raise ValueError(f"Waypoint {axis} must be finite and in [0,1000]")
    return data


def font(size):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)


def arrow(draw, start, end, width):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    draw.line((start, end), fill="black", width=width + 4)
    draw.line((start, end), fill="#ff25ce", width=width)
    if length < 1:
        return
    ux, uy = dx / length, dy / length
    size = min(19, length * 0.35)
    base = (end[0] - ux * size, end[1] - uy * size)
    polygon = [end, (base[0] - uy * size * .5, base[1] + ux * size * .5),
               (base[0] + uy * size * .5, base[1] - ux * size * .5)]
    draw.polygon(polygon, fill="#ff25ce", outline="black")


def render_case(source_image, record, destination):
    width, height = source_image.size
    size = max(16, round(width / 48))
    f = font(size)
    reason = record.get("answer", {}).get("reason") or record.get("error", "No inference recorded")
    lines = textwrap.wrap(reason, max(48, int(width / (size * .57))))
    footer = 95 + (size + 7) * len(lines)
    top = 110
    canvas = Image.new("RGB", (width, top + height + footer), "#151921")
    draw = ImageDraw.Draw(canvas)
    assumed = record.get("inference_provenance", {}).get("route_experiment_condition") == "coordinates_assumed"
    if assumed:
        japanese = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", size)
        draw.text((12, 8), "Molmo2-ER：始点・目標を正しいと仮定した2D作図", font=japanese, fill="#ffc96b")
    else:
        draw.text((12, 8), "Molmo2-ER EXPLICIT WAYPOINT PROMPT", font=f, fill="white")
    draw.text((12, 36), "UNVERIFIED / NOT EXECUTED / NOT PHYSICS", font=f, fill="#ffc96b")
    draw.text((12, 64), f"{record['case_id']} | {record['render_status']}", font=f, fill="white")
    canvas.paste(source_image, (0, top))
    answer = record.get("answer")
    if answer and answer["status"] == "proposed":
        coordinates = [(point["x"] / 1000 * width, top + point["y"] / 1000 * height) for point in answer["waypoints"]]
        stroke = max(5, round(width / 150))
        for start, end in zip(coordinates, coordinates[1:]):
            arrow(draw, start, end, stroke)
        for index, (x, y) in enumerate(coordinates):
            radius = max(9, round(width / 90))
            draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill="#00ffe1", outline="black", width=3)
            draw.text((x+radius+4, y-radius), str(index), font=font(size+4), fill="white", stroke_width=3, stroke_fill="black")
    else:
        draw.rectangle((10, top+15, width-10, top+65), fill="#151921")
        label = "経路なし：モデルが通過点を返していません" if record["render_status"] == "insufficient_visibility" else "経路は描画していません：出力を確認できません"
        japanese = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", size)
        draw.text((20, top+26), label, font=japanese, fill="#ffc96b")
    draw.text((12, top+height+12), "Image coordinates: 0..1000; arrows join returned points only.", font=f, fill="white")
    draw.text((12, top+height+42), "Model reason / parser message (not a physical finding):", font=f, fill="#ffc96b")
    for index, line in enumerate(lines):
        draw.text((12, top+height+73+(size+7)*index), line, font=f, fill="white")
    canvas.save(destination, quality=93)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--case-id", action="append")
    parser.add_argument("--publish-member")
    parser.add_argument("--hub-root", type=Path)
    parser.add_argument("--base-url", default="http://100.64.0.1:8090")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    root = (args.manifest.parent / manifest.get("root_relative_to_manifest", ".")).resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    cases = manifest["cases"]
    if args.case_id:
        if set(args.case_id) - {case["id"] for case in cases}:
            raise ValueError("Unknown requested case ID")
        cases = [case for case in cases if case["id"] in args.case_id]
    records = []
    for case in cases:
        case_id = case["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id):
            raise ValueError("Unsafe case ID")
        entry = case["input"]["images"][0]
        source_path = (root / entry["path"]).resolve()
        source_path.relative_to(root)
        source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
        folder = args.results_dir / case_id / "route_json"
        result_path, text_path = folder / "result.json", folder / "generated.txt"
        rotation = entry.get("rotation_clockwise_deg", 90)
        record = {"case_id": case_id, "render_status": "not_run", "robot_actions_executed_by_renderer": False,
                  "source_image": entry["path"], "source_sha256": source_sha,
                  "source_annotation": entry.get("annotation", "unknown"),
                  "native_molmoact2_policy": False, "coordinate_system": "0..1000 normalized x/y in rotated input image"}
        try:
            if result_path.is_file():
                result = json.loads(result_path.read_text())
                if result.get("case_id") != case_id or result.get("task_id") != "route_json":
                    raise ValueError("Unexpected case/task: only explicit route_json output is accepted")
                metadata = result["input_images"][0]
                if metadata["sha256"] != source_sha:
                    raise ValueError("Current source JPEG does not match inference input hash")
                rotation = metadata.get("rotation_clockwise_deg", result.get("primary_rotation_clockwise_deg", 0))
                if rotation not in (0, 90, 180, 270):
                    raise ValueError("Unsupported rotation")
                record["inference_provenance"] = result
                record["result_sha256"] = hashlib.sha256(result_path.read_bytes()).hexdigest()
                if not text_path.is_file():
                    raise ValueError("generated.txt is missing")
                text = text_path.read_text()
                record["actual_generated_text"] = text
                record["generated_sha256"] = hashlib.sha256(text.encode()).hexdigest()
                record["answer"] = parse_answer(text, result.get("generation_limit_reached") is not False)
                record["render_status"] = record["answer"]["status"]
            image = shared.oriented_image(source_path, rotation)
            if record.get("inference_provenance"):
                if list(image.size) != record["inference_provenance"]["input_images"][0]["oriented_size"]:
                    raise ValueError("Oriented image size mismatch")
        except (ValueError, KeyError, OSError, TypeError, IndexError) as exc:
            record.pop("answer", None)
            record["render_status"] = "rejected_invalid_output"
            record["error"] = str(exc)
            rotation = entry.get("rotation_clockwise_deg", 90)
            image = shared.oriented_image(source_path, rotation)
        record["display_rotation_clockwise_deg"] = rotation
        record["frame_size"] = list(image.size)
        output = args.output_dir / (case_id + ".jpg")
        render_case(image, record, output)
        record["visualization"] = str(output)
        records.append(record)
    overview = Image.new("RGB", (1050, 650 * len(records)), "#f5f5f2")
    draw = ImageDraw.Draw(overview)
    for index, record in enumerate(records):
        top = index * 650
        draw.text((20, top+8), record["case_id"] + " / " + record["render_status"], font=font(22), fill="black")
        source = shared.oriented_image(root / record["source_image"], record["display_rotation_clockwise_deg"])
        proposal = Image.open(record["visualization"]).convert("RGB")
        for x, picture in ((15, source), (535, proposal)):
            thumb = ImageOps.contain(picture, (500, 590))
            overview.paste(thumb, (x + (500-thumb.width)//2, top+45))
    overview_path = args.output_dir / "overview.jpg"
    overview.save(overview_path, quality=92)
    summary = {"kind": "explicit_molmo2_er_waypoint_proposals", "automatic_scoring": False,
               "warning": "Prompted 2D points are not native MolmoAct2 actions, verified paths, robot motion or physics simulation.",
               "cases": records, "overview": str(overview_path)}
    cards = []
    for record in records:
        provenance = record.get("inference_provenance", {})
        cards.append(f'<article><h2>{shared.esc(record["case_id"])} / {shared.esc(record["render_status"])}</h2>'
                     + shared.data_image(Path(record["visualization"]))
                     + '<h3>Actual prompt</h3><pre>' + shared.esc(provenance.get("question", "Not run"))
                     + '</pre><h3>Actual model answer</h3><pre>' + shared.esc(record.get("actual_generated_text", "Not run"))
                     + '</pre><details><summary>Input, parsing and inference provenance</summary><pre>'
                     + shared.esc(json.dumps(record, ensure_ascii=False, indent=2)) + '</pre></details></article>')
    page = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Explicit Molmo2-ER routes</title><style>body{font:16px system-ui;max-width:1100px;margin:auto;padding:20px}img{max-width:100%}pre{white-space:pre-wrap;overflow-wrap:anywhere}article{margin:30px 0}</style><h1>Explicit 2D waypoint prompt: model proposals only</h1><p>Not native MolmoAct2 policy output, robot motion or physics. An empty waypoint list produces no drawn path. Model explanations are reported verbatim, not independently established scene facts.</p>' + ''.join(cards)
    html_path = args.output_dir / "report.html"
    html_path.write_text(page)
    summary["html"] = str(html_path)
    if args.publish_member:
        member = args.publish_member
        if not re.fullmatch(r"[A-Za-z0-9_-]+", member):
            raise ValueError("Unsafe member name")
        hub = args.hub_root or shared.discover_hub()
        analysis = hub / "state" / "analysis"
        folder = analysis / member
        if not folder.is_dir() or folder.resolve().parent != analysis.resolve():
            raise ValueError("Existing non-redirected member analysis folder required")
        prefix = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-molmo2er-routes-" + uuid.uuid4().hex[:8]
        url = args.base_url.rstrip("/") + "/analysis/" + member + "/"
        for record in records:
            name = prefix + "-" + record["case_id"] + ".jpg"
            shared.atomic_write(folder / name, Path(record["visualization"]).read_bytes())
            record["published_url"] = url + name
        summary["overview_url"] = url + prefix + "-overview.jpg"
        summary["index_url"] = url + prefix + ".json"
        shared.atomic_write(folder / (prefix + ".json"), (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode())
        shared.atomic_write(folder / (prefix + "-overview.jpg"), overview_path.read_bytes())
    (args.output_dir / "render_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"cases": [{"id": rec["case_id"], "status": rec["render_status"]} for rec in records],
                      "overview": str(overview_path), "overview_url": summary.get("overview_url"), "index_url": summary.get("index_url")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
