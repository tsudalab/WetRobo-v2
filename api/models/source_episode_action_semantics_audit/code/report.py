#!/usr/bin/env python3
"""Show Molmo2-ER pointing/language results without scoring or commanding robots.

Last checked 2026-10-10 against infer_saved.py result.json/points.jpg schema.
Creates self-contained HTML and phone-readable comparison JPEGs. Optional publish
uses the existing hub's analysis folder; no hub code or service is modified.
Missing results remain explicitly not run, never counted as successful pointing.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import re
import textwrap
import uuid

from PIL import Image, ImageDraw, ImageFont, ImageOps


SHARED_PATH = Path(__file__).resolve().parent.parent / "molmoact_offline" / "report.py"
SPEC = importlib.util.spec_from_file_location("molmoact_report_shared", SHARED_PATH)
shared = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shared)
TASKS = ("fingertips", "flask", "gripper", "next_step")
LABELS = {"fingertips": "指間中心", "flask": "フラスコ", "gripper": "グリッパー全体", "next_step": "次の操作の提案", "cap": "フラスコのキャップ"}


def load_reasoning(manifest, results, selected, condition):
    data = json.loads(manifest.read_text())
    root = (manifest.parent / data.get("root_relative_to_manifest", ".")).resolve()
    collection = "history_conditions" if condition == "history_assisted" else "comparison_conditions"
    task_id = "history_reasoning" if condition == "history_assisted" else "image_comparison"
    base = {case["id"]: case for case in data["cases"]}
    source_cases = data[collection]
    if selected and set(selected) - {case["id"] for case in source_cases}:
        raise ValueError("Unknown case for selected condition")
    cases = []
    for case in source_cases:
        if selected and case["id"] not in selected:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case["id"]):
            raise ValueError("Unsafe case ID")
        entries = base[case["base_case"]]["input"]["images"] if condition == "history_assisted" else case["input"]["images"]
        folder = results / case["id"] / task_id
        result_path = folder / "result.json"
        result, error = None, None
        if result_path.is_file():
            try:
                result = json.loads(result_path.read_text())
                if result.get("case_id") != case["id"] or result.get("task_id") != task_id or result.get("input_condition") != condition:
                    raise ValueError("Result case, task or condition mismatch")
            except (ValueError, OSError) as exc:
                result, error = None, str(exc)
        images = []
        for index, entry in enumerate(entries):
            path = (root / entry["path"]).resolve()
            path.relative_to(root)
            rotation = entry.get("rotation_clockwise_deg", 90)
            if result:
                rotation = result["input_images"][index]["rotation_clockwise_deg"]
            images.append({**entry, "resolved_path": path, "rotation": rotation})
        generated_path = folder / "generated.txt"
        task = {"id": task_id, "result": result, "result_path": result_path,
                "error": error, "picture": None,
                "generated": generated_path.read_text() if result and generated_path.is_file() else "",
                "status": "結果不正" if error else "推論済み・未評価" if result else "未実行"}
        cases.append({"id": case["id"], "condition": condition, "images": images,
                      "source": entries[0], "source_path": images[0]["resolved_path"],
                      "rotation": images[0]["rotation"], "tasks": [task],
                      "planned_question": case["input"]["question"],
                      "planned_history": case["input"].get("history")})
    return cases


def reasoning_html(cases):
    esc = shared.esc
    cards = []
    for case in cases:
        task = case["tasks"][0]
        result = task["result"] or {}
        pictures = ''.join(f'<figure>{shared.data_image(image["resolved_path"], image["rotation"])}<figcaption>Image {index + 1} / clockwise {image["rotation"]}°</figcaption></figure>' for index, image in enumerate(case["images"]))
        metadata = {key: result[key] for key in ("model", "resolved_revision", "input_condition", "recorded_observations_supplied", "image_order", "input_images", "gpu", "input_token_count", "generated_token_count", "generation_limit_reached", "robot_actions_executed") if key in result}
        prompt = result.get("question", "未実行。予定の質問: " + case["planned_question"])
        history = result.get("recorded_observations_supplied", case["planned_history"])
        audit = task.get("audit")
        audit_html = f'<p>目視評価: <strong>{esc(audit.get("verdict"))}</strong> — {esc(audit.get("evidence"))}</p>' if audit else ''
        cards.append(f'''<article><h2>{esc(case['id'])}</h2><p>{esc(case['condition'])} / {esc(task['status'])}</p>
<div class="images">{pictures}</div><h3>実際の入力質問・履歴</h3><pre>{esc(prompt)}</pre>
{('<p>供給された履歴:</p><pre>' + esc(history) + '</pre>') if history else ''}
<h3>モデルの回答（実機未実行）</h3><pre>{esc(task['generated'] or '未生成')}</pre>{audit_html}
<p>生成 {shared.numeric(result, 'generation_seconds', unit=' 秒')} / ピーク allocated {shared.numeric(result, 'peak_cuda_allocated_bytes', 1024**3, ' GiB')}</p>
<details><summary>モデル・入力解像度・条件・GPU記録</summary><pre>{esc(json.dumps(metadata, ensure_ascii=False, indent=2))}</pre></details></article>''')
    return '''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Molmo2-ER 条件付き比較</title><style>body{font:16px/1.5 system-ui;margin:auto;max-width:1200px;padding:20px;background:#f5f5f2}article{background:white;padding:20px;margin:20px 0}.images{display:flex;gap:16px;flex-wrap:wrap}figure{margin:0;flex:1;min-width:280px}img{width:100%;max-height:600px;object-fit:contain}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}</style>
<h1>Molmo2-ER：履歴補助 / 時系列画像比較</h1><p>画像のみの評価とは別条件です。履歴補助では実測値を文章で与え、画像比較では Image 1 → Image 2 の順序を明示します。元画像にはシアンSAM注釈が含まれる場合があります。新しい実機動作や把持成功の判定は行いません。回答は推論提案であり、物理的に検証された操作ではありません。自動採点はありません。</p>''' + ''.join(cards) + '</html>'


def reasoning_phone(case, path):
    task = case["tasks"][0]
    result = task["result"] or {}
    prompt = result.get("question", "NOT RUN. Planned question: " + case["planned_question"])
    if not result and case["planned_history"]:
        prompt += " Recorded observations: " + case["planned_history"]
    prompt_lines = textwrap.wrap(prompt.replace("\n", " "), width=117)
    response_lines = textwrap.wrap((task["generated"] or "Not run").replace("\n", " "), width=117)
    response_lines = response_lines[:34] + (["[Continues in HTML]"] if len(response_lines) > 34 else [])
    audit = task.get("audit")
    audit_lines = textwrap.wrap(audit.get("verdict", "") + ": " + audit.get("evidence", ""), width=117) if audit else []
    text_top = 565
    height = text_top + 130 + 23 * (len(prompt_lines) + len(response_lines))
    if audit_lines:
        height += 55 + 23 * len(audit_lines)
    canvas = Image.new("RGB", (1100, height), "#f5f5f2")
    draw = ImageDraw.Draw(canvas)
    font, small = fonts(22), fonts(17)
    draw.text((20, 14), f"Molmo2-ER / {case['id']}", font=font, fill="black")
    draw.text((20, 48), case["condition"] + " - OFFLINE LANGUAGE RESPONSE / NOT EXECUTED", font=small, fill="#8d2730")
    draw.text((20, 78), "Ordered images: Image 1 earlier, Image 2 later." if len(case["images"]) > 1 else "Current image plus explicitly supplied recorded observations.", font=small, fill="black")
    draw.text((20, 108), "Cyan annotations may already exist in source images. No automatic score.", font=small, fill="black")
    for index, entry in enumerate(case["images"]):
        x = 20 + index * 540
        draw.text((x, 140), f"Image {index+1} / clockwise {entry['rotation']} deg", font=font, fill="black")
        image = shared.oriented_image(entry["resolved_path"], entry["rotation"])
        thumb = ImageOps.contain(image, (510, 340))
        canvas.paste(thumb, (x + (510 - thumb.width) // 2, 176))
    size = [entry.get("inference_size") for entry in result.get("input_images", [])]
    metrics = f"generation {shared.numeric(result, 'generation_seconds', unit='s')} | peak {shared.numeric(result, 'peak_cuda_allocated_bytes', 1024**3, ' GiB')} | input {size}"
    draw.text((20, 526), metrics.replace("未計測", "not measured"), font=small, fill="black")
    y = text_top
    draw.text((20, y), "Actual model prompt / recorded observations:", font=font, fill="black")
    y += 35
    for line in prompt_lines:
        draw.text((20, y), line, font=small, fill="black")
        y += 23
    y += 14
    draw.text((20, y), "Model response (unassessed unless a separate audit is supplied):", font=font, fill="black")
    y += 35
    for line in response_lines:
        draw.text((20, y), line, font=small, fill="black")
        y += 23
    if audit_lines:
        y += 16
        draw.text((20, y), "Manual evidence review (not a physical trial score):", font=font, fill="#8d2730")
        y += 35
        for line in audit_lines:
            draw.text((20, y), line, font=small, fill="#8d2730")
            y += 23
    canvas.save(path, quality=90)


def load(manifest, results, selected, tasks):
    data = json.loads(manifest.read_text())
    root = (manifest.parent / data.get("root_relative_to_manifest", ".")).resolve()
    ids = {case["id"] for case in data["cases"]}
    if selected and set(selected) - ids:
        raise ValueError(f"Unknown cases: {set(selected) - ids}")
    cases = []
    for case in data["cases"]:
        if selected and case["id"] not in selected:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case["id"]):
            raise ValueError("Case ID must be a plain name")
        source = case["input"]["images"][0]
        source_path = (root / source["path"]).resolve()
        source_path.relative_to(root)
        row = {"id": case["id"], "source": source, "source_path": source_path, "tasks": []}
        for task in tasks:
            folder = results / case["id"] / task
            result_path = folder / "result.json"
            result, error = None, None
            if result_path.is_file():
                try:
                    result = json.loads(result_path.read_text())
                    if result.get("case_id") != case["id"] or result.get("task_id") != task:
                        raise ValueError("Result case/task mismatch")
                except (ValueError, OSError) as exc:
                    error, result = str(exc), None
            generated = folder / "generated.txt"
            picture = folder / "points.jpg"
            row["tasks"].append({"id": task, "result": result, "error": error,
                                 "result_path": result_path,
                                 "picture": picture if result and picture.is_file() else None,
                                 "generated": generated.read_text() if result and generated.is_file() else "",
                                 "status": "結果不正" if error else "推論済み・未評価" if result else "未実行"})
        present = next((item["result"] for item in row["tasks"] if item["result"]), None)
        row["rotation"] = present.get("primary_rotation_clockwise_deg", 0) if present else source.get("rotation_clockwise_deg", 90)
        cases.append(row)
    return cases


def html_report(cases):
    esc = shared.esc
    sections = []
    for case in cases:
        panels = []
        for task in case["tasks"]:
            result = task["result"] or {}
            metadata = {key: result[key] for key in (
                "model", "resolved_revision", "question", "input_condition", "input_images", "pointing",
                "input_token_count", "generated_token_count", "generation_limit_reached", "gpu",
                "model_load_seconds", "preprocessing_seconds", "peak_cuda_reserved_bytes", "robot_actions_executed") if key in result}
            audit = task.get("audit")
            audit_html = f'<p><strong>目視評価: {esc(audit.get("verdict", "unassessable"))}</strong> — {esc(audit.get("evidence", ""))}</p>' if audit else ""
            panels.append(f'''<section><h3>{esc(LABELS[task['id']])}</h3><p>{esc(task['status'])}</p>
{shared.data_image(task['picture'])}
<p>生成 {shared.numeric(result, 'generation_seconds', unit=' 秒')} / ピーク allocated {shared.numeric(result, 'peak_cuda_allocated_bytes', 1024**3, ' GiB')}</p>
<pre>{esc(task['generated'] or '未生成')}</pre>{audit_html}
<details><summary>入力条件・解像度・座標・GPUの記録</summary><pre>{esc(json.dumps(metadata, ensure_ascii=False, indent=2))}</pre></details>
{('<p>'+esc(task['error'])+'</p>') if task['error'] else ''}</section>''')
        sections.append(f'''<article><h2>{esc(case['id'])}</h2>
<details><summary>元画像と注釈条件</summary>{shared.data_image(case['source_path'], case['rotation'])}
<p>{esc(case['source'].get('annotation', 'unknown'))} / 時計回り表示回転 {case['rotation']}°</p></details>
<div class="grid">{''.join(panels)}</div></article>''')
    return '''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Molmo2-ER 保存画像評価</title><style>body{font:16px/1.5 system-ui;background:#f5f5f2;color:#20252a;max-width:1300px;padding:16px;margin:auto}article{background:white;padding:18px;margin:20px 0}h1{font-size:24px}h2{font-size:20px}h3{font-size:17px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}section{border:1px solid #ddd;padding:12px}img{max-width:100%;max-height:650px;object-fit:contain}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}.missing{padding:45px;background:#eee}@media(max-width:700px){.grid{grid-template-columns:1fr}}</style>
<h1>Molmo2-ER：指示点と次の操作の提案</h1>
<p>保存画像への推論です。指示点は画像中の認識候補で、実機の動作・把持姿勢・接触判定ではありません。グリッパー全体の中心と指間中心を別々に表示します。次の操作は文章による提案で、実行していません。</p>
<p>target-*.jpgには既存のシアンSAM注釈があり、注釈補助ありの条件です。モデルの新しい点表示と区別してください。元画像は推論と同じ向きに表示し、入力解像度は各結果に記録しています。履歴・力・実測深度は初回入力に含みません。VRAMはPyTorchのピークallocated値です。自動採点は行いません。</p>''' + ''.join(sections) + '</html>'


def fonts(size):
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    return ImageFont.truetype(str(path), size) if path.is_file() else ImageFont.load_default()


def phone_case(case, path):
    audit_lines = []
    for task in case["tasks"]:
        if task.get("audit"):
            audit = task["audit"]
            audit_lines.extend(textwrap.wrap(f"{task['id']}: {audit.get('verdict', 'unassessable')} - {audit.get('evidence', '')}", width=114))
    panel_count = 1 + sum(item["id"] != "next_step" for item in case["tasks"])
    language_y = 148 + ((min(panel_count, 4) + 1) // 2) * 390 + 12
    height = language_y + (260 + 23 * len(audit_lines) if audit_lines else 190)
    canvas = Image.new("RGB", (1100, height), "#f5f5f2")
    draw = ImageDraw.Draw(canvas)
    font, small = fonts(22), fonts(17)
    draw.text((20, 14), f"Molmo2-ER / {case['id']}", font=font, fill="black")
    draw.text((20, 48), "OFFLINE IMAGE POINTING / LANGUAGE PROPOSAL - NO ROBOT MOTION", font=small, fill="#8d2730")
    draw.text((20, 78), "Fingertip midpoint and whole-gripper center are different targets. No automatic scoring.", font=small, fill="black")
    annotation = case["source"].get("annotation", "unknown")
    draw.text((20, 108), f"Input: {annotation}; display clockwise {case['rotation']} deg", font=small, fill="black")
    panels = [("source", None)] + [(item["id"], item) for item in case["tasks"] if item["id"] != "next_step"]
    for number, (label, item) in enumerate(panels[:4]):
        x, y = 20 + number % 2 * 540, 148 + number // 2 * 390
        title = "Original input" if item is None else label + (" / not run" if item["result"] is None else " / inferred")
        draw.text((x, y), title, font=font, fill="black")
        source = case["source_path"] if item is None else item["picture"]
        if source and source.is_file():
            image = shared.oriented_image(source, case["rotation"] if item is None else 0)
            thumb = ImageOps.contain(image, (510, 315))
            canvas.paste(thumb, (x + (510 - thumb.width) // 2, y + 33))
        else:
            draw.rectangle((x, y + 33, x + 510, y + 348), fill="#e5e5e5")
            draw.text((x + 20, y + 80), "No inference recorded", font=font, fill="black")
        if item and item["result"]:
            result = item["result"]
            size = result.get("input_images", [{}])[0].get("inference_size", [])
            text = f"{shared.numeric(result, 'generation_seconds', unit='s')} | {shared.numeric(result, 'peak_cuda_allocated_bytes', 1024**3, ' GiB')} | input {size}"
            draw.text((x, y + 350), text, font=small, fill="black")
    language = next((item for item in case["tasks"] if item["id"] == "next_step"), None)
    draw.text((20, language_y), "Next-step text (model proposal, not executed):", font=font, fill="black")
    text = language["generated"] if language and language["result"] else "Not run" if language else "Not requested in this run"
    lines = textwrap.wrap(text.replace("\n", " "), width=113)
    if len(lines) > 6:
        lines = lines[:5] + ["[Text continues in HTML report and result JSON]"]
    for index, line in enumerate(lines):
        draw.text((20, language_y + 38 + 23 * index), line, font=small, fill="black")
    if audit_lines:
        draw.text((20, language_y + 200), "Independent manual review (not automatic scoring):", font=font, fill="#8d2730")
        for index, line in enumerate(audit_lines):
            draw.text((20, language_y + 238 + 23 * index), line, font=small, fill="#8d2730")
    canvas.save(path, quality=90)


def publish(cases, overview, member, hub_root, base_url):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", member):
        raise ValueError("Member must be a plain name")
    analysis = hub_root / "state" / "analysis"
    folder = analysis / member
    if not (hub_root / "hub" / "monitor.py").is_file() or not folder.is_dir() or folder.resolve().parent != analysis.resolve():
        raise ValueError("Existing non-redirected member analysis folder required")
    prefix = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-molmo2er-" + uuid.uuid4().hex[:8]
    index = {"kind": "offline_image_pointing_and_language", "robot_actions_executed_by_report": False,
             "automatic_scoring": False, "html_published": False, "cases": []}
    for case in cases:
        name = f"{prefix}-{case['id']}.jpg"
        shared.atomic_write(folder / name, case["phone_path"].read_bytes())
        item = {"id": case["id"], "comparison_url": f"{base_url}/analysis/{member}/{name}",
                "annotation": case["source"].get("annotation"), "condition": case.get("condition", "image_only"), "tasks": []}
        for task in case["tasks"]:
            record = {"id": task["id"], "status": task["status"], "generated_text": task["generated"]}
            if task["result"]:
                name = f"{prefix}-{case['id']}-{task['id']}.json"
                shared.atomic_write(folder / name, task["result_path"].read_bytes())
                record["result_url"] = f"{base_url}/analysis/{member}/{name}"
            if task.get("audit"):
                record["manual_audit"] = task["audit"]
            item["tasks"].append(record)
        index["cases"].append(item)
    name = prefix + "-comparison.jpg"
    index["overview_url"] = f"{base_url}/analysis/{member}/{name}"
    index["analysis_page"] = f"{base_url}/analysis/{member}"
    index["index_url"] = f"{base_url}/analysis/{member}/{prefix}.json"
    shared.atomic_write(folder / (prefix + ".json"), (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode())
    shared.atomic_write(folder / name, overview.read_bytes())
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--condition", choices=("image_only", "history_assisted", "ordered_image_comparison"), default="image_only")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case-id", action="append")
    parser.add_argument("--tasks", nargs="+", choices=TASKS + ("cap",), default=list(TASKS))
    parser.add_argument("--audit", type=Path, help="Optional manual audit with entries [{case_id,task_id,verdict,evidence}]")
    parser.add_argument("--publish-member")
    parser.add_argument("--hub-root", type=Path)
    parser.add_argument("--base-url", default="http://100.64.0.1:8090")
    args = parser.parse_args()
    cases = (load(args.manifest.resolve(), args.results_dir.resolve(), args.case_id, args.tasks)
             if args.condition == "image_only" else
             load_reasoning(args.manifest.resolve(), args.results_dir.resolve(), args.case_id, args.condition))
    if args.audit:
        records = json.loads(args.audit.read_text())["entries"]
        audits = {(item["case_id"], item["task_id"]): item for item in records}
        for case in cases:
            for task in case["tasks"]:
                audit = audits.get((case["id"], task["id"]))
                if audit and task["result"]:
                    task["audit"] = audit
                    task["status"] = "推論済み・目視評価あり"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shared.atomic_write(args.output, (html_report(cases) if args.condition == "image_only" else reasoning_html(cases)).encode())
    for case in cases:
        case["phone_path"] = args.output.with_name(args.output.stem + "-" + case["id"] + ".jpg")
        (phone_case if args.condition == "image_only" else reasoning_phone)(case, case["phone_path"])
    overview = args.output.with_suffix(".jpg")
    heights = []
    for case in cases:
        with Image.open(case["phone_path"]) as image:
            heights.append(image.height)
    combined = Image.new("RGB", (1100, sum(heights)), "white")
    offset = 0
    for case in cases:
        with Image.open(case["phone_path"]) as image:
            combined.paste(image, (0, offset))
            offset += image.height
    combined.save(overview, quality=90)
    output = {"html": str(args.output.resolve()), "overview": str(overview.resolve()),
              "cases": len(cases), "condition": args.condition, "expected_tasks": sum(len(case["tasks"]) for case in cases),
              "inferred_tasks": sum(item["result"] is not None for case in cases for item in case["tasks"]),
              "automatic_scoring": False}
    if args.publish_member:
        output["publication"] = publish(cases, overview, args.publish_member,
                                        args.hub_root or shared.discover_hub(), args.base_url.rstrip("/"))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
