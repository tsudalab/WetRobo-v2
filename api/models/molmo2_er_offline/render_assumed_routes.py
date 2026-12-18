#!/usr/bin/env python3
"""Show model-returned assumed-anchor sketches at full frame and enlarged ROI.

Reviewed 2026-10-10. Reuses strict route JSON parsing. Supplied A/B are hypothetical
drawing assumptions, not precise jaw ground truth. Pixel residuals measure prompt
coordinate agreement only; they never establish physical accuracy or safe motion.
No new or corrected waypoints, robot command, physics or additional inference.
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

from PIL import Image, ImageDraw, ImageFont, ImageOps

import render_routes as common


def font(size):
    return ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", size)


def transform(point, box, scale):
    return ((point[0]-box[0])*scale, (point[1]-box[1])*scale)


def annotate(image, points, anchors, box, scale, numbered=True):
    patch = image.crop(box).resize((round((box[2]-box[0])*scale), round((box[3]-box[1])*scale)), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(patch)
    transformed = [transform(point, box, scale) for point in points]
    for start, end in zip(transformed, transformed[1:]):
        common.arrow(draw, start, end, max(3, round(scale*1.3)))
    for index, (x, y) in enumerate(transformed):
        radius = 5 if scale > 1 else 4
        draw.ellipse((x-radius,y-radius,x+radius,y+radius), fill="white", outline="#ff20bd", width=2)
        if numbered:
            offset = 10 if index % 2 == 0 else -23
            draw.text((x+offset,y-10), str(index), font=font(17), fill="white", stroke_width=2, stroke_fill="black")
    for name, point in anchors.items():
        x,y = transform(point, box, scale)
        radius = 14 if scale > 1 else 9
        draw.polygon([(x,y-radius),(x+radius,y),(x,y+radius),(x-radius,y)], outline="#ffb52d", width=3)
        draw.text((x-34,y+12), "S" if name == "start" else "T", font=font(23), fill="#ffb52d", stroke_width=2, stroke_fill="black")
    return patch


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,default=Path(__file__).with_name("assumed_route_cases.json"))
    parser.add_argument("--results-dir",type=Path,required=True)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--publish-member")
    parser.add_argument("--audit",type=Path,default=Path(__file__).with_name("assumed_route_audit.json"))
    parser.add_argument("--base-url",default="http://100.64.0.1:8090")
    args=parser.parse_args()
    manifest=json.loads(args.manifest.read_text())
    audits={item["case_id"]:item for item in json.loads(args.audit.read_text())["findings"]} if args.audit.is_file() else {}
    root=(args.manifest.parent/manifest["root_relative_to_manifest"]).resolve()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    records=[]
    for case in manifest["cases"]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+",case["id"]): raise ValueError("Invalid case ID")
        result_path=args.results_dir/case["id"]/"route_json"/"result.json"
        result=json.loads(result_path.read_text())
        audit=audits.get(case["id"])
        if audit and audit["result_sha256"]!=hashlib.sha256(result_path.read_bytes()).hexdigest(): raise ValueError("Audit result hash mismatch")
        if result.get("case_id")!=case["id"] or result.get("task_id")!="route_json": raise ValueError("Wrong result identity")
        entry=case["input"]["images"][0]
        path=(root/entry["path"]).resolve();path.relative_to(root)
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        metadata=result["input_images"][0]
        if digest!=metadata["sha256"]: raise ValueError("Source image hash mismatch")
        image=common.shared.oriented_image(path,metadata.get("rotation_clockwise_deg",0))
        if list(image.size)!=metadata["oriented_size"]: raise ValueError("Coordinate frame size mismatch")
        generated=result_path.with_name("generated.txt").read_text()
        answer=common.parse_answer(generated,result.get("generation_limit_reached") is not False)
        width,height=image.size
        anchors={key:tuple(case["anchors"][key]["pixel_xy"]) for key in ("start","target")}
        supplied={key:(case["anchors"][key]["normalized_xy"][0]*width/1000,case["anchors"][key]["normalized_xy"][1]*height/1000) for key in anchors}
        points=[(p["x"]*width/1000,p["y"]*height/1000) for p in answer["waypoints"]]
        metrics={"definition":"Pixel agreement with supplied hypothetical normalized A/B, not real-world accuracy", "physical_up_inferred":False}
        if points:
            metrics["start_residual_px"]=math.dist(points[0],supplied["start"])
            grasp_indices=[i for i,p in enumerate(answer["waypoints"]) if p["phase"]=="grasp"]
            lift_indices=[i for i,p in enumerate(answer["waypoints"]) if p["phase"]=="lift"]
            metrics["grasp_residuals_px"]=[{"step":i,"distance":math.dist(points[i],supplied["target"])} for i in grasp_indices]
            metrics["lift_deltas_image_px"]=[]
            for i in lift_indices:
                preceding=[g for g in grasp_indices if g<i]
                if preceding:
                    g=preceding[-1]
                    metrics["lift_deltas_image_px"].append({"grasp_step":g,"lift_step":i,"dx":points[i][0]-points[g][0],"dy":points[i][1]-points[g][1]})
        all_points=points+list(anchors.values())
        left,right=min(p[0] for p in all_points),max(p[0] for p in all_points)
        top,bottom=min(p[1] for p in all_points),max(p[1] for p in all_points)
        side=max(150,right-left+70,bottom-top+70)
        cx,cy=(left+right)/2,(top+bottom)/2
        side=min(side,width,height)
        crop_left=max(0,min(width-side,cx-side/2));crop_top=max(0,min(height-side,cy-side/2))
        box=(math.floor(crop_left),math.floor(crop_top),math.ceil(crop_left+side),math.ceil(crop_top+side))
        zoom_scale=min(4,620/max(box[2]-box[0],box[3]-box[1]))
        full=annotate(image,points,anchors,(0,0,width,height),1)
        zoom=annotate(image,points,anchors,box,zoom_scale)
        reason_lines=textwrap.wrap(answer["reason"],110)
        record={"case_id":case["id"],"base_case":case["base_case"],"condition":"coordinates_assumed", "status":answer["status"],
                "label":"始点・目標を仮定した2D作図・実機未実行", "anchor_status":"Hypothetical assumed endpoints; not exact jaw ground truth", "anchors":case["anchors"],
                "waypoints_unmodified":answer["waypoints"], "reason":answer["reason"],"derived_pixel_metrics":metrics,
                "zoom_crop_xyxy":box,"zoom_scale":zoom_scale,"source_sha256":digest,
                "inference_provenance":result,"actual_generated_text":generated,"robot_actions_executed":False}
        if audit:record["independent_numeric_audit"]=audit
        critique=[]
        if points:
            start_residual=audit["start_residual_pixels"] if audit else metrics["start_residual_px"]
            critique.append(f"始点と粗い参照Sの差: {start_residual:.4f} px（2D入力制約との比較、実機精度ではない）")
            if audit:
                for item in audit["grasp_checks"]:
                    location="粗い目標領域内" if item["inside_supplied_coarse_target_region"] else "粗い目標領域の外"
                    critique.append(f"grasp点 {item['step']} と参照Tの差: {item['target_residual_pixels']:.4f} px / {location}")
            else:
                for item in metrics.get("grasp_residuals_px",[]):
                    critique.append(f"grasp点 {item['step']} と指定Tの差: {item['distance']:.4f} px")
            for item in metrics.get("lift_deltas_image_px",[]):
                direction="画像の下向き" if item["dy"]>0 else "画像の上向き" if item["dy"]<0 else "画像y変化なし"
                critique.append(f"lift: Δx={item['dx']:+.2f}, Δy={item['dy']:+.2f} px → {direction}（物理的な上昇ではない）")
        critique.append("仮定した点を与えた作図結果。対象認識・3Dの到達性・把持成功は検証していません。")
        record["visible_critique"]=critique
        height_out=1070+34*len(answer["waypoints"])+31*len(critique)+24*len(reason_lines)
        canvas=Image.new("RGB",(1320,height_out),"#f5f5f2");draw=ImageDraw.Draw(canvas)
        draw.text((20,12),"始点・目標を仮定した2D作図・実機未実行",font=font(31),fill="#172635")
        draw.text((20,60),case["base_case"]+" / Molmo2-ER / "+answer["status"],font=font(23),fill="black")
        draw.text((20,100),"橙色のS/Tひし形＝与えた仮定点　白丸の番号＋桃色の矢印＝モデルが返した点",font=font(22),fill="black")
        draw.text((20,140),"全体像",font=font(24),fill="black");draw.text((680,140),f"局所拡大 ×{zoom_scale:.1f}（座標は変更なし）",font=font(24),fill="black")
        full_thumb=ImageOps.contain(full,(640,620));canvas.paste(full_thumb,(20,185))
        canvas.paste(zoom,(680,185))
        if not points:draw.text((20,825),"経路は返されていません。",font=font(25),fill="#922d32")
        y=835
        draw.text((20,y),"返された点（画像pixel座標。途中点の追加・補正はしていません）",font=font(23),fill="black");y+=42
        for p,xy in zip(answer["waypoints"],points):
            draw.text((25,y),f"{p['step']}  {p['phase']:<10}  x={xy[0]:.2f}  y={xy[1]:.2f}    [normalized: {p['x']}, {p['y']}]",font=font(21),fill="black");y+=34
        y+=15
        for line in critique:draw.text((20,y),line,font=font(22),fill="#922d32");y+=31
        y+=20;draw.text((20,y),"モデルの理由（検証済み事実ではありません）",font=font(22),fill="black");y+=34
        for line in reason_lines:draw.text((20,y),line,font=font(19),fill="#333333");y+=24
        output=args.output_dir/(case["id"]+".jpg");canvas.save(output,quality=94);record["visualization"]=str(output);records.append(record)
    total=sum(Image.open(record["visualization"]).height for record in records)
    overview=Image.new("RGB",(1320,total),"white");y=0
    for record in records:
        with Image.open(record["visualization"]) as image:overview.paste(image,(0,y));y+=image.height
    overview_path=args.output_dir/"overview.jpg";overview.save(overview_path,quality=94)
    summary={"kind":"hypothetical_assumed_anchor_2d_sketches","automatic_scoring":False,"robot_actions_executed":False,"cases":records,"overview":str(overview_path)}
    cards=[]
    for record in records:
        encoded=base64.b64encode(Path(record["visualization"]).read_bytes()).decode()
        cards.append(f'<h2>{common.shared.esc(record["base_case"])}</h2><img src="data:image/jpeg;base64,{encoded}"><details><summary>実prompt・生成文・数値根拠</summary><pre>{common.shared.esc(json.dumps(record,ensure_ascii=False,indent=2))}</pre></details>')
    (args.output_dir/"report.html").write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{font:16px system-ui;max-width:1320px;margin:auto;padding:20px}img{width:100%}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>始点・目標を仮定した2D作図・実機未実行</h1>'+''.join(cards))
    if args.publish_member:
        member=args.publish_member
        if not re.fullmatch(r"[A-Za-z0-9_-]+",member):raise ValueError("Unsafe member")
        analysis=common.shared.discover_hub()/"state"/"analysis";folder=analysis/member
        if not folder.is_dir() or folder.resolve().parent!=analysis.resolve():raise ValueError("Invalid analysis folder")
        prefix=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")+"-molmo2er-assumed-"+uuid.uuid4().hex[:8]
        base=args.base_url.rstrip("/")+"/analysis/"+member+"/"
        for record in records:
            name=prefix+"-"+record["base_case"]+".jpg";common.shared.atomic_write(folder/name,Path(record["visualization"]).read_bytes());record["published_url"]=base+name
        summary["overview_url"],summary["index_url"]=base+prefix+"-overview.jpg",base+prefix+".json"
        common.shared.atomic_write(folder/(prefix+".json"),(json.dumps(summary,ensure_ascii=False,indent=2)+"\n").encode())
        common.shared.atomic_write(folder/(prefix+"-overview.jpg"),overview_path.read_bytes())
    (args.output_dir/"render_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"cases":[{"id":r["case_id"],"metrics":r["derived_pixel_metrics"]} for r in records],"overview":str(overview_path),"overview_url":summary.get("overview_url"),"index_url":summary.get("index_url")},ensure_ascii=False))


if __name__=="__main__":main()
