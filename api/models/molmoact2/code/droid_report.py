#!/usr/bin/env python3
"""Render measured MolmoAct2-DROID fixture latency and tensor checks.

Last verified 2026-10-10 against droid_smoke/result.json. This reads recorded
numbers, makes no GPU or robot call, and publishes only with --publish-member. One official Franka
fixture measures inference availability, not Piper transfer or task success.
"""
import argparse
import base64
from datetime import datetime, timezone
import html
import json
import math
from pathlib import Path
import statistics
import re
import uuid

from PIL import Image, ImageDraw, ImageFont


def font(size):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)


def finite(values):
    return all(finite(item) for item in values) if isinstance(values, list) else isinstance(values, (float, int)) and math.isfinite(values)


def shape(values):
    if not isinstance(values, list):
        return []
    children = [shape(value) for value in values]
    if children and any(child != children[0] for child in children):
        raise ValueError("Ragged action tensor")
    return [len(values)] + (children[0] if children else [])


def publish(summary, image_path, member, hub_root, base_url):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", member):
        raise ValueError("Member must be a plain name")
    if hub_root is None:
        hub_root = next((path for path in Path(__file__).resolve().parents if (path / "hub" / "monitor.py").is_file()), None)
    if hub_root is None or not (hub_root / "hub" / "monitor.py").is_file():
        raise ValueError("Existing hub monitor checkout required")
    analysis = hub_root / "state" / "analysis"
    folder = analysis / member
    if not folder.is_dir() or folder.resolve().parent != analysis.resolve():
        raise ValueError("Existing non-redirected member analysis folder required")
    prefix = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-molmoact2-droid-" + uuid.uuid4().hex[:8]
    urls = {"image_url": f"{base_url}/analysis/{member}/{prefix}.jpg",
            "summary_url": f"{base_url}/analysis/{member}/{prefix}.json",
            "analysis_page": f"{base_url}/analysis/{member}"}
    for suffix, payload in ((".json", (json.dumps({**summary, "publication": urls, "html_published": False}, indent=2) + "\n").encode()),
                            (".jpg", image_path.read_bytes())):
        destination = folder / (prefix + suffix)
        temporary = destination.with_name(destination.name + ".tmp." + uuid.uuid4().hex)
        temporary.write_bytes(payload)
        temporary.replace(destination)
    return urls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, default=Path(__file__).with_name("droid_smoke") / "result.json")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("droid_smoke") / "report.jpg")
    parser.add_argument("--publish-member")
    parser.add_argument("--hub-root", type=Path)
    parser.add_argument("--base-url", default="http://100.64.0.1:8090")
    args = parser.parse_args()
    data = json.loads(args.result.read_text())
    groups = {key: data[key] for key in ("warmups", "measurements")}
    if data.get("status") != "completed" or not groups["measurements"]:
        raise ValueError("Completed measurements required; no invented latency values")
    checks = []
    for group, rows in groups.items():
        for index, row in enumerate(rows):
            checks.append({"group": group, "index": index + 1, "seconds": row["seconds"],
                           "shape": shape(row["actions"]), "finite": finite(row["actions"]),
                           "recorded_shape_matches": shape(row["actions"]) == row["shape"]})
    durations = [row["seconds"] for row in groups["measurements"]]
    median = statistics.median(durations)
    summary = {
        "model": data["repo_id"], "revision": data["expected_revision"], "input_source": data["input_source"],
        "action_semantics": data["action_semantics"], "checks": checks,
        "measured_median_seconds": median, "measured_min_seconds": min(durations), "measured_max_seconds": max(durations),
        "model_load_seconds_excluded": data["load_seconds"], "peak_allocated_gib": data["peak_allocated_gib"],
        "peak_reserved_gib": data["peak_reserved_gib"], "gpu": data["gpu"],
        "hardware_actions": data["hardware_actions"], "piper_performance_evaluated": data["piper_performance_evaluated"],
        "task_success_evaluated": data["task_success_evaluated"],
        "limits": data["limits"], "source": data["source"],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.with_suffix(".json").write_text(json.dumps(summary, indent=2) + "\n")
    canvas = Image.new("RGB", (1100, 1160), "#f5f5f2")
    draw = ImageDraw.Draw(canvas)
    title, heading, body = font(30), font(23), font(19)
    draw.text((30, 20), "MolmoAct2-DROID / official Franka fixture", font=title, fill="#172635")
    draw.text((30, 66), "INFERENCE ONLY - NO ROBOT MOTION - PIPER NOT EVALUATED", font=body, fill="#922d32")
    draw.text((30, 111), f"Measured median: {median * 1000:.1f} ms per 15-step action chunk", font=heading, fill="#172635")
    draw.text((30, 150), f"{len(durations)} measured calls: {min(durations)*1000:.1f}-{max(durations)*1000:.1f} ms | {data['gpu']}", font=body, fill="black")
    draw.text((30, 184), f"Model loading excluded: {data['load_seconds']:.2f} s; warmups shown separately below.", font=body, fill="black")
    for group_index, (group, rows) in enumerate(groups.items()):
        top = 245 + group_index * 255
        color = "#b9852c" if group == "warmups" else "#277f94"
        draw.text((30, top), ("Warmup calls" if group == "warmups" else "Measured calls") + " (independent linear scale)", font=heading, fill="black")
        maximum = max(row["seconds"] for row in rows)
        axis_max = math.ceil(maximum * (1 if maximum > 1 else 100)) / (1 if maximum > 1 else 100)
        for index, row in enumerate(rows):
            y = top + 45 + index * 47
            draw.text((30, y), f"#{index+1}", font=body, fill="black")
            x = 115
            width = max(2, round(row["seconds"] / axis_max * 730))
            draw.rectangle((x, y, x + width, y + 25), fill=color)
            draw.text((875, y), f"{row['seconds']:.6f} s", font=body, fill="black")
        draw.text((115, top + 197), f"0                                         full width = {axis_max:g} seconds", font=body, fill="#555555")
    all_finite = all(row["finite"] for row in checks)
    all_shapes = sorted({str(row["shape"]) for row in checks})
    y = 785
    lines = [
        f"Output shape: {', '.join(all_shapes)} = batch 1 x 15 steps x 8 action values",
        f"Finite values: {all_finite}; checked from every recorded action tensor ({len(checks)} calls).",
        f"Peak allocated VRAM: {data['peak_allocated_gib']:.2f} GiB; reserved: {data['peak_reserved_gib']:.2f} GiB",
        "Input: official DROID episode 1, frame 0; same recorded scene for every call.",
        "Franka absolute joint pose + gripper; these are not Piper Cartesian commands.",
        "Full synchronized predict_action call; initial model loading is excluded.",
        "15 actions per chunk is NOT a fresh-camera observation or feedback frequency.",
        "Finite outputs and latency do not establish correct actions or task success.",
        "BF16; 10 flow steps; CUDA graph requested; no simulator or hardware rollout.",
    ]
    for line in lines:
        draw.text((30, y), line, font=body, fill="#172635")
        y += 34
    canvas.save(args.output, quality=93)
    encoded = base64.b64encode(args.output.read_bytes()).decode()
    rows = ''.join(f'<tr><td>{html.escape(row["group"])}</td><td>{row["index"]}</td><td>{row["seconds"]:.6f}</td><td>{row["shape"]}</td><td>{row["finite"]}</td></tr>' for row in checks)
    html_text = f'''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MolmoAct2-DROID inference</title>
<style>body{{font:16px/1.5 system-ui;max-width:1100px;margin:auto;padding:20px}}img{{width:100%}}table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:7px}}pre{{white-space:pre-wrap}}</style>
<h1>MolmoAct2-DROID：公式Frankaサンプルの推論計測</h1><p>1つの保存サンプルでの実行確認です。Piperの操作や把持性能を評価していません。実機・シミュレーションでの動作はありません。</p>
<p>計測中央値は{median:.6f}秒／15ステップ分の出力です。モデル読込{data['load_seconds']:.2f}秒とウォームアップを除外しています。15ステップを時間で割った値を新規画像の観測頻度として解釈しません。</p>
<img src="data:image/jpeg;base64,{encoded}" alt="Latency and output tensor summary"><table><tr><th>段階</th><th>番号</th><th>秒</th><th>出力形状</th><th>全数値有限</th></tr>{rows}</table>
<p><a href="{html.escape(data['source'], quote=True)}">公式サンプルの出典</a></p><details><summary>記録</summary><pre>{html.escape(json.dumps(summary, indent=2))}</pre></details></html>'''
    args.output.with_suffix(".html").write_text(html_text)
    output = {"image": str(args.output.resolve()), "html": str(args.output.with_suffix('.html').resolve()), "median_seconds": median,
              "all_finite": all_finite, "shapes": all_shapes, "published": False}
    if args.publish_member:
        output["publication"] = publish(summary, args.output, args.publish_member, args.hub_root, args.base_url.rstrip("/"))
        output["published"] = True
    print(json.dumps(output))


if __name__ == "__main__":
    main()
