#!/usr/bin/env python3
"""Render archived MolmoAct proposals beside their inputs; never score or execute.

Last checked 2026-10-10 against infer_saved.py and hub.monitor.analysis_page.
HTML is self-contained. The monitor only serves JPG/GIF/MP4/JSON, so publication
adds a labeled comparison JPEG and JSON index, without changing the hub service.
Missing result.json means not run; a missing/invalid trace is not a passing plan.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import html
import io
import json
from pathlib import Path
import re
import uuid

from PIL import Image, ImageDraw, ImageFont, ImageOps


def esc(value):
    return html.escape(str(value), quote=True)


def oriented_image(path, clockwise=0):
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        if clockwise:
            if clockwise not in (90, 180, 270):
                raise ValueError("Display rotation must be 0/90/180/270 degrees")
            image = image.rotate(-clockwise, expand=True)
        return image


def data_image(path, clockwise=0):
    if path is None or not path.is_file():
        return '<p class="missing">画像なし / 未実行</p>'
    if clockwise:
        buffer = io.BytesIO()
        oriented_image(path, clockwise).save(buffer, format="JPEG", quality=95)
        payload = buffer.getvalue()
    else:
        payload = path.read_bytes()
    encoded = base64.b64encode(payload).decode("ascii")
    return f'<img src="data:image/jpeg;base64,{encoded}" alt="保存済み実験画像">'


def atomic_write(path, content):
    temporary = path.with_name(path.name + ".tmp." + uuid.uuid4().hex)
    temporary.write_bytes(content)
    temporary.replace(path)


def discover_hub():
    for parent in Path(__file__).resolve().parents:
        if (parent / "hub" / "monitor.py").is_file():
            return parent
    raise RuntimeError("Hub checkout not found; supply --hub-root for publication")


def load_records(manifest, results):
    data = json.loads(manifest.read_text())
    root = (manifest.parent / data.get("root_relative_to_manifest", ".")).resolve()
    records = []
    for case in data["cases"]:
        case_id = case["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id):
            raise ValueError(f"Unsafe case id {case_id!r}")
        directory = results / case_id
        result_path = directory / "result.json"
        result, error = None, None
        if result_path.is_file():
            try:
                result = json.loads(result_path.read_text())
                if not isinstance(result, dict) or result.get("case_id") != case_id:
                    raise ValueError("case_id mismatch or non-object result")
            except (ValueError, OSError) as exc:
                error = str(exc)
                result = None
        images = []
        for image_index, entry in enumerate(case["input"]["images"]):
            entry = {"path": entry} if isinstance(entry, str) else entry
            path = (root / entry["path"]).resolve()
            path.relative_to(root)
            rotation = 0
            if result:
                input_meta = result.get("input_images", [])
                fallback = result.get("primary_rotation_clockwise_deg", 0) if image_index == 0 else 0
                rotation = input_meta[image_index].get("rotation_clockwise_deg", fallback) if image_index < len(input_meta) else fallback
            images.append({**entry, "resolved_path": path, "display_rotation_clockwise_deg": rotation})
        trace_path = directory / "trace.jpg"
        generated_path = directory / "generated.txt"
        status = ("結果ファイル不正" if error else "未実行") if result is None else "推論済み・未評価"
        if result is not None and result.get("robot_actions_executed") is not False:
            status += "・実機実行状態未確認"
        records.append({"case": case, "images": images, "result": result,
                        "error": error, "status": status,
                        "result_path": result_path,
                        "trace_path": trace_path if trace_path.is_file() and result else None,
                        "generated": generated_path.read_text() if generated_path.is_file() and result else ""})
    return records


def numeric(result, key, divisor=1, unit=""):
    value = (result or {}).get(key)
    return f"{value / divisor:.2f}{unit}" if isinstance(value, (float, int)) else "未計測"


def make_html(records, manifest, results):
    cards = []
    for rec in records:
        case, result = rec["case"], rec["result"] or {}
        inputs = "".join(f'<figure>{data_image(entry["resolved_path"], entry["display_rotation_clockwise_deg"])}<figcaption>{esc(entry.get("camera", ""))} · {esc(entry.get("annotation", ""))} · 表示回転（時計回り）{entry["display_rotation_clockwise_deg"]}°</figcaption></figure>' for entry in rec["images"])
        actual_instruction = result.get("instruction", case["input"]["instruction"])
        condition = result.get("instruction_condition", "未実行")
        details = {key: result[key] for key in (
            "model", "resolved_revision", "gpu", "input_images", "trace_coordinate_system",
            "trace_status", "generated_token_count", "generation_limit_reached", "stop_after_trace",
            "model_load_seconds", "robot_actions_executed", "limitations",
            "primary_rotation_clockwise_deg", "trace_frame_size") if key in result}
        audit = rec.get("audit")
        audit_html = ""
        if audit:
            audit_html = '<h3>独立した目視評価（自動採点ではありません）</h3><ul>' + ''.join(
                f'<li><strong>{esc(item["id"])}: {esc(item["verdict"])}</strong> — {esc(item["evidence"])}</li>'
                for item in audit["criteria"]) + '</ul>'
        cards.append(f'''<article><h2>{esc(case['id'])} — {esc(case.get('title', ''))}</h2>
<p class="status">{esc(rec['status'])}</p>
<p>生成時間: {numeric(result, 'generation_seconds', unit=' 秒')} / ピーク CUDA allocated: {numeric(result, 'peak_cuda_allocated_bytes', 1024**3, ' GiB')}</p>
<div class="pair"><section><h3>元画像（モデルへの入力元）</h3>{inputs}</section>
<section><h3>モデルの2次元経路提案</h3>{data_image(rec['trace_path'])}<p>実際の移動・物理シミュレーションではありません。</p></section></div>
<p>入力条件: {esc(condition)}。履歴テキストと評価用の将来結果は入力しません。</p>
<details><summary>実際のタスク入力</summary><pre>{esc(actual_instruction)}</pre></details>
<details><summary>生成テキスト（評価未実施）</summary><pre>{esc(rec['generated'] or '未生成')}</pre></details>
<details><summary>記録情報</summary><pre>{esc(json.dumps(details, ensure_ascii=False, indent=2))}</pre></details>
{audit_html}
{('<p>' + esc(rec['error']) + '</p>') if rec['error'] else ''}</article>''')
    return f'''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MolmoAct 保存画像比較</title><style>body{{font:16px/1.5 system-ui;max-width:1200px;margin:auto;padding:20px;background:#f5f5f2;color:#20252a}}article{{background:white;padding:20px;margin:20px 0;border-radius:8px}}h1{{font-size:25px}}h2{{font-size:20px}}h3{{font-size:16px}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}figure{{margin:0 0 12px}}img{{max-width:100%;max-height:650px;object-fit:contain}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}}.status{{font-weight:bold}}.missing{{padding:40px;background:#eee}}figcaption{{font-size:13px;color:#555}}@media(max-width:650px){{.pair{{grid-template-columns:1fr}}}}</style>
<h1>MolmoAct: 保存画像と推論経路の比較</h1>
<p>推論提案の記録です。実機操作・把持成功の判定・モデル性能の自動採点は行いません。経路は画像上の2次元座標で、接触・到達可能性・3次元衝突を検証していません。</p>
<p>シアンの対象枠は入力画像に既存のSAM注釈です。元画像は経路と同じ向きに表示のみ回転し、実際の推論解像度と回転は各ケースの記録情報に示します。秒数は生成処理のみ、VRAMは PyTorch のピーク allocated 値です。</p>
<p>Manifest: {esc(manifest)}<br>Results: {esc(results)}</p>{''.join(cards)}</html>'''


def make_overview(records, destination):
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font = ImageFont.truetype(font_path, 20) if Path(font_path).exists() else ImageFont.load_default()
    small = ImageFont.truetype(font_path, 16) if Path(font_path).exists() else font
    row_height = 535
    canvas = Image.new("RGB", (1000, 150 + row_height * len(records)), "#f5f5f2")
    draw = ImageDraw.Draw(canvas)
    draw.text((20, 15), "MolmoAct / archived input vs proposed 2D trace", font=font, fill="black")
    draw.text((20, 50), "OFFLINE ONLY - NOT EXECUTED - NO AUTOMATIC SCORING - NOT PHYSICS", font=small, fill="#8d2730")
    draw.text((20, 80), "Original input (left) / model proposal (right). Cyan target marks exist in inputs.", font=small, fill="black")
    for index, rec in enumerate(records):
        top = 140 + row_height * index
        result = rec["result"]
        status = "not run" if result is None else (result.get("trace_status") or "inferred / unassessed")
        label = f"{rec['case']['id']} | {status}"
        draw.text((20, top), label, font=font, fill="black")
        metric = f"generation {numeric(result, 'generation_seconds', unit=' s')} / peak allocated {numeric(result, 'peak_cuda_allocated_bytes', 1024**3, ' GiB')}" if result else "Missing result.json: no inference recorded"
        draw.text((20, top + 30), metric, font=small, fill="black")
        for x, path, rotation in ((20, rec["images"][0]["resolved_path"], rec["images"][0]["display_rotation_clockwise_deg"]), (510, rec["trace_path"], 0)):
            if path and path.is_file():
                thumb = ImageOps.contain(oriented_image(path, rotation), (470, 395))
                canvas.paste(thumb, (x + (470 - thumb.width) // 2, top + 65))
            else:
                draw.rectangle((x, top + 65, x + 470, top + 460), fill="#e8e8e8")
                draw.text((x + 20, top + 100), "No proposal available", font=font, fill="black")
        audit = rec.get("audit")
        if audit:
            verdicts = {item["id"]: item["verdict"] for item in audit["criteria"]}
            label = (f"Manual review: start alignment {verdicts.get('coarse_trace_start_alignment', 'unassessable')}; "
                     f"endpoint on visible flask {verdicts.get('last_point_on_visible_flask_region', 'unassessable')}")
            draw.text((20, top + 475), label, font=small, fill="#8d2730")
    canvas.save(destination, quality=90)


def publish(records, overview, member, hub_root, base_url):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", member):
        raise ValueError("Member must be a plain name")
    analysis = hub_root / "state" / "analysis"
    folder = analysis / member
    if not (hub_root / "hub" / "monitor.py").is_file() or not folder.is_dir():
        raise ValueError("Existing hub monitor and member analysis folder required")
    if folder.resolve().parent != analysis.resolve():
        raise ValueError("Member folder must not redirect outside analysis")
    prefix = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-molmoact-" + uuid.uuid4().hex[:8]
    index = {"kind": "offline_model_proposals", "robot_actions_executed_by_report": False,
             "automatic_scoring": False, "html_published": False, "cases": []}
    for rec in records:
        item = {"id": rec["case"]["id"], "status": rec["status"]}
        if rec.get("audit"):
            item["manual_visual_audit"] = rec["audit"]
        for label, source in (("trace", rec["trace_path"]), ("result", rec["result_path"] if rec["result"] else None)):
            if source:
                name = f"{prefix}-{rec['case']['id']}-{label}{source.suffix}"
                atomic_write(folder / name, source.read_bytes())
                item[label + "_url"] = f"{base_url}/analysis/{member}/{name}"
        index["cases"].append(item)
    overview_name = prefix + "-comparison.jpg"
    index["overview_url"] = f"{base_url}/analysis/{member}/{overview_name}"
    index["analysis_page"] = f"{base_url}/analysis/{member}"
    atomic_write(folder / (prefix + ".json"), (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode())
    atomic_write(folder / overview_name, overview.read_bytes())
    index["index_url"] = f"{base_url}/analysis/{member}/{prefix}.json"
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--case-id", action="append", help="Select cases; repeatable")
    parser.add_argument("--output", type=Path, required=True, help="Self-contained HTML path")
    parser.add_argument("--audit", type=Path, help="Optional independent manual audit JSON; never computed here")
    parser.add_argument("--publish-member")
    parser.add_argument("--hub-root", type=Path)
    parser.add_argument("--base-url", default="http://100.64.0.1:8090")
    args = parser.parse_args()
    records = load_records(args.manifest.resolve(), args.results_dir.resolve())
    if args.case_id:
        missing = set(args.case_id) - {rec["case"]["id"] for rec in records}
        if missing:
            raise ValueError(f"Unknown case ids: {sorted(missing)}")
        records = [rec for rec in records if rec["case"]["id"] in args.case_id]
    if args.audit:
        audit_data = json.loads(args.audit.read_text())
        audits = {(item["id"], item.get("primary_rotation_clockwise_deg", 0)): item
                  for item in audit_data["cases"] + audit_data.get("variants", [])}
        for rec in records:
            rotation = (rec["result"] or {}).get("primary_rotation_clockwise_deg", 0)
            audit = audits.get((rec["case"]["id"], rotation))
            if audit and rec["result"]:
                trace = rec["result"].get("valid_traces", [[]])[0]
                if not trace:
                    raise ValueError(f"Audit expects trace for {rec['case']['id']}")
                width, height = rec["result"].get("trace_frame_size", rec["result"]["input_images"][0]["original_size"])
                for point, field in ((trace[0], "start_pixel_xy"), (trace[-1], "end_pixel_xy")):
                    if any(abs(a - b) > 0.01 for a, b in zip((point[0] * width / 256, point[1] * height / 256), audit[field])):
                        raise ValueError(f"Audit does not match trace for {rec['case']['id']}")
                rec["audit"] = audit
                rec["status"] = rec["status"].replace("未評価", "目視評価あり")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(args.output, make_html(records, args.manifest, args.results_dir).encode())
    overview = args.output.with_suffix(".jpg")
    make_overview(records, overview)
    output = {"html": str(args.output.resolve()), "overview": str(overview.resolve()),
              "cases": len(records), "inferred": sum(rec["result"] is not None for rec in records), "automatic_scoring": False}
    if args.publish_member:
        output["publication"] = publish(records, overview, args.publish_member,
                                        args.hub_root or discover_hub(), args.base_url.rstrip("/"))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
