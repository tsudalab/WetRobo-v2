#!/usr/bin/env python3
"""Show unchanged ER image routes separately from assumed-height 3D candidates.

Created 2026-10-10. Reads saved observations/results only. No robot or GPU calls.
Optional analysis publication uses the existing hub's runtime site registry.
Empty answers display no route; a reprojected 3D candidate is not executed motion.
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import textwrap
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from lift_route import (convert, model_to_original_upright, project, raw_to_upright, sha)
import render_routes as common


def font(size):
    return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', size)


def arrow(draw, a, b, color):
    draw.line((tuple(a),tuple(b)),fill='black',width=10)
    draw.line((tuple(a),tuple(b)),fill=color,width=6)
    delta=np.asarray(b)-a
    length=float(np.linalg.norm(delta))
    if length < 1:
        return
    tangent=delta/length
    normal=np.array([-tangent[1],tangent[0]])
    head=min(18.,length*.35)
    base=np.asarray(b)-tangent*head
    draw.polygon([tuple(b),tuple(base+normal*head*.5),tuple(base-normal*head*.5)],fill=color)


def panel(image, anchors, points, color, numbered_only=False):
    result=image.copy()
    draw=ImageDraw.Draw(result)
    for a,b in zip(points,points[1:]):
        arrow(draw,a['xy'],b['xy'],color)
    for i,point in enumerate(points):
        x,y=point['xy']
        draw.ellipse((x-8,y-8,x+8,y+8),fill=color,outline='black',width=2)
        if any(np.linalg.norm(np.asarray(p['xy'])-[x,y])<1 for p in points[:i]):
            continue
        same=[p for p in points[i:] if np.linalg.norm(np.asarray(p['xy'])-[x,y])<1]
        label='/'.join(str(p['step']) for p in same)
        # Labels are offset only; endpoint coordinates and connecting arrows are untouched.
        draw.text((x+11,y-18 if i%2==0 else y+7),label if numbered_only else f"{label} {point['phase']}",
                  font=font(19),fill='white',stroke_width=3,stroke_fill='black')
    for name,xy in anchors.items():
        x,y=xy
        draw.polygon([(x,y-13),(x+13,y),(x,y+13),(x-13,y)],outline='#ffb23e',width=3)
        draw.text((x+16,y-37),name,font=font(22),fill='#ffb23e',stroke_width=3,stroke_fill='black')
    if not points:
        draw.rectangle((18,18,440,73),fill='#1d2530')
        draw.text((30,23),'経路なし / NO ROUTE',font=font(30),fill='white')
    return result


def inset(image, anchors, points, color):
    rendered=panel(image,anchors,points,color,True)
    if not points:return rendered
    coords=np.asarray([p['xy'] for p in points]+list(anchors.values()))
    center=(coords.min(axis=0)+coords.max(axis=0))/2
    size=max(150.,float(np.max(coords.max(axis=0)-coords.min(axis=0)))+90)
    left=int(np.clip(center[0]-size/2,0,image.width-size))
    top=int(np.clip(center[1]-size/2,0,image.height-size))
    box=(left,top,int(left+size),int(top+size))
    scale=400/size
    patch=image.crop(box).resize((400,400),Image.Resampling.LANCZOS)
    transform=lambda xy:(np.asarray(xy)-[left,top])*scale
    localized=[{**p,'xy':transform(p['xy'])} for p in points]
    names={name.split()[0]:transform(xy) for name,xy in anchors.items()}
    patch=panel(patch,names,localized,color,True)
    rendered.paste(patch,(image.width-415,15))
    draw=ImageDraw.Draw(rendered)
    draw.rectangle((image.width-415,15,image.width-15,415),outline='white',width=3)
    draw.text((image.width-408,20),'ROI zoom / 同じ点',font=font(19),fill='white',stroke_width=2,stroke_fill='black')
    return rendered


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--manifest',type=Path)
    p.add_argument('--result',type=Path,required=True)
    p.add_argument('--candidate',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--publish-member')
    p.add_argument('--hub-root',type=Path)
    p.add_argument('--side-by-side',action='store_true')
    p.add_argument('--context-note', help='Display-only provenance note; does not modify the candidate')
    args=p.parse_args()
    manifest_path=args.manifest or args.run_dir/'manifest.json'
    manifest=json.loads(manifest_path.read_text())
    result_id=json.loads(args.result.read_text())['case_id']
    case=next(c for c in manifest['cases'] if c['id']==result_id)
    obs=json.loads((args.run_dir/'observation.json').read_text())
    # Recompute to verify all provenance and geometry; a supplied saved candidate
    # must exactly match this conversion, apart from serialization precision.
    saved=json.loads(args.candidate.read_text()) if args.candidate else None
    tolerance=saved['start_tolerance_px'] if saved else 5.
    hover=saved['height_assumptions']['hover_above_grasp_m'] if saved else .05
    candidate=convert(args.run_dir,args.result,start_tolerance_px=tolerance,hover_m=hover,manifest_path=manifest_path)
    physical_condition=bool(saved and saved.get('kind')=='er_approaches_explicit_physical_endpoint_adapter')
    anchored_condition=bool(physical_condition or (saved and saved.get('kind')=='er_intermediate_proposals_measured_endpoint_constraints'))
    if anchored_condition:
        from anchored_adapter import anchored
        with np.load(args.run_dir/'frame_1.npz',allow_pickle=False) as frame:
            candidate=anchored(candidate,obs,frame['intrinsics'],saved['adapter_checks']['descent_lateral_tolerance_m'],saved.get('append_measured_hover_anchor',False))
        if physical_condition:
            from physical_endpoint_adapter import adapt
            if candidate != saved['original_anchored_candidate']:
                raise ValueError('Physical adapter original differs from recomputed anchored candidate')
            details=saved['physical_endpoint_adapter']
            probe_path=Path(details['probe_path'])
            if sha(probe_path)!=details['probe_sha256']:
                raise ValueError('Physical endpoint probe provenance changed')
            probe=json.loads(probe_path.read_text())
            if probe['source_sha256']!=sha(args.run_dir/'observation.json'):
                raise ValueError('Physical probe observation differs')
            with np.load(args.run_dir/'frame_1.npz',allow_pickle=False) as frame:
                candidate=adapt(candidate,obs,frame['intrinsics'],probe,probe_path,details['probe_index'],details['jaw_offset_true_up_m'])
    if args.candidate:
        if saved != candidate:
            raise ValueError('Saved candidate differs from freshly recomputed mapping')
    source=args.run_dir/Path(obs['target_observations'][-1]['raw_image']).name
    image=Image.open(source).convert('RGB')
    raw_width,raw_height=image.size
    rotation=int(obs['display_rotation_cw'])
    if rotation==90:
        image=image.transpose(Image.Transpose.ROTATE_270)
    transform=case.get('image_transform')
    model_record=case['input']['images'][0]
    model_path=manifest_path.parent/manifest.get('root_relative_to_manifest','.')/model_record['path']
    model_size=np.array(Image.open(model_path).size)
    if model_record['rotation_clockwise_deg']==90:
        model_size=model_size[::-1]
    anchors={label:model_to_original_upright(case['anchors'][key]['normalized_xy'],model_size,transform)
             for label,key in [('S supplied jaw','start'),('T supplied cap','target')]}
    model_points=[{'xy':model_to_original_upright([r['x'],r['y']],model_size,transform),
                   'step':r['step'],'phase':r['phase']}
                  for r in candidate.get('model_route',{}).get('waypoints',[])]
    R=np.asarray(obs['camera_to_robot_rotation'])
    origin=np.asarray(obs['camera_origin_robot_m'])
    with np.load(args.run_dir/'frame_1.npz',allow_pickle=False) as frame:
        intrinsics=frame['intrinsics']
    metric_points=[]
    for r in candidate['waypoints']:
        raw_uv=project(np.linalg.inv(R)@(np.asarray(r['robot_jaw_xyz_m'])-origin),intrinsics)
        metric_points.append({'xy':raw_to_upright(raw_uv,raw_width,raw_height,rotation),
                             'step':r['model_waypoint']['step'],'phase':r['model_waypoint']['phase']})
    panels=[inset(image,anchors,model_points,'#ff3ed0'),inset(image,anchors,metric_points,'#31e3ef')]
    lines=['全て保存観測の候補。実機未実行・dispatch_eligible=false。',
           ('左pinkは元モデル、右cyanは明示的なadapter別条件。元モデル点は全て監査に保存。' if anchored_condition else
            'S/Tは供給したアンカー。線と番号はモデル出力。ピクセルを修正していません。'),
           f"status={candidate['status']} / motion_candidate={candidate['motion_candidate']}",
           f"高さ仮定: grasp={candidate['height_assumptions']['grasp_m']*1000:.1f}mm、hover/lift={candidate['height_assumptions']['hover_above_grasp_m']*1000:.1f}mm追加。",
           'approach高度は実測jaw高からhoverへ補間。モデルは3D高度を出していません。']
    if args.context_note:
        lines[1:1] = textwrap.wrap(args.context_note, 85)
    if candidate.get('max_reprojection_error_px') is not None:
        lines.append(f"最大再投影差 {candidate['max_reprojection_error_px']:.5f}px：座標計算の整合性であり実機精度ではありません。")
    for r in candidate['waypoints']:
        xyz=r['robot_jaw_xyz_m']
        lines.append(f"{r['model_waypoint']['step']} {r['model_waypoint']['phase']}: robot jaw XYZ [m]=({xyz[0]:.4f}, {xyz[1]:.4f}, {xyz[2]:.4f}), height={r['height_above_table_m']*1000:.1f}mm")
    for segment in candidate.get('segments',[]):
        if segment['to_phase']=='lift':
            qualification='adapterが鉛直上昇を指定（モデル出力ではない）。' if anchored_condition else '純粋な鉛直退避とは限りません。'
            lines.append(f"lift {segment['from_step']}→{segment['to_step']}: 鉛直 {segment['vertical_delta_m']*1000:+.1f}mm、横移動 {segment['lateral_distance_m']*1000:.1f}mm。{qualification}")
    if anchored_condition:
        lines.insert(1,'ER intermediate proposals + measured endpoint constraints')
        lines.insert(2,'ER approach画素だけを維持。start=実測jaw、grasp=SAM目標＋高さ仮定、lift=鉛直50mm。')
        for override in candidate['provided_anchor_overrides']:
            if override['pixel_delta_norm'] is None:
                lines.append('H = adapterが明示追加した実測目標の50mm上の点。対応するモデル点はありません。')
            else:
                lines.append(f"{override['phase']} endpoint override: 元モデル画素との差 {override['pixel_delta_norm']:.3f}px。")
        lines.append(f"最終approach→grasp 横ずれ {candidate['adapter_checks']['last_approach_to_grasp_lateral_distance_m']*1000:.1f}mm。")
        hover_steps={r['execution_step'] for r in candidate['waypoints']
                     if r.get('metric_point_source')=='adapter_measured_hover_anchor'}
        for segment in candidate['segments']:
            if segment['to_step'] in hover_steps:
                lines.append(f"最後のER approach→追加H: 横移動 {segment['lateral_distance_m']*1000:.1f}mm、鉛直 {segment['vertical_delta_m']*1000:+.1f}mm。実機経路検査は別途必要。")
    if physical_condition:
        details=candidate['physical_endpoint_adapter']
        lines=[line for line in lines if not line.startswith('ER approach画素だけ') and not line.startswith('approach高度は')]
        lines.insert(1,'物理端点adapter別条件：ER approachの画素・3D点は維持。grasp=固定平均target＋true-up 6mm。')
        lines.insert(2,f"last-frame→固定平均target {details['last_frame_to_mean_distance_m']*1000:.3f}mm と、上方offset {details['jaw_offset_true_up_m']*1000:.1f}mmを分離記録。")
        lines.insert(3,'H/lift=変更後graspの鉛直50mm上。下記endpoint overrideは元adapter段階の監査、追加変更は別記。')
        lines.append('物理要求tool axis: '+str(details['selected_physical_tool_axis'])+'（到達姿勢ではない）')
        for change in candidate['physical_endpoint_overrides']:
            shift=float(np.linalg.norm(change['pixel_delta_xy']))
            lines.append(f"追加physical endpoint {change['step']}: 前adapterから画素差 {shift:.3f}px。原モデル把持点と物理把持点は区別。")
    lines.extend(candidate['blocking_reasons'])
    reason=candidate.get('model_route',{}).get('reason','Result not received')
    lines.append('モデルの理由（未検証）:')
    lines.extend(textwrap.wrap(reason,95))
    width=max(1100,image.width+56)
    if args.side_by_side:width=image.width*2+84
    panel_height=round(image.height*min(1.,(width-56)/image.width))
    total_height=225+(panel_height if args.side_by_side else 2*panel_height)+len(lines)*34+90
    canvas=Image.new('RGB',(width,total_height),'#f4f4f0')
    draw=ImageDraw.Draw(canvas)
    draw.text((28,18),'ER元出力と明示的な実測端点adapter（別条件）' if anchored_condition else 'ERの2D作図と高さを仮定した3D候補',font=font(31),fill='#162839')
    draw.text((28,64),'実機未実行 / NOT EXECUTED',font=font(27),fill='#a42637')
    y=110
    for i,(pic,title) in enumerate(zip(panels,['1. 元のモデル2D経路（pink）＋供給S/T（orange）',
                                             '2. 実測端点adapterの再投影（cyan）' if anchored_condition else '2. Adapter 3D候補の再投影（cyan）＋同じ供給S/T'])):
        if args.side_by_side:y=110
        x=28+i*(image.width+28) if args.side_by_side else 28
        draw.text((x,y),title,font=font(23),fill='#162839')
        y+=43
        if pic.height!=panel_height:
            pic=pic.resize((round(pic.width*panel_height/pic.height),panel_height))
        canvas.paste(pic,(x,y))
        y+=panel_height+28
    for line in lines:
        draw.text((28,y),line,font=font(20),fill='#a42637' if 'lift ' in line else '#162839')
        y+=34
    output=args.output or args.result.parent/'route_comparison.jpg'
    output.parent.mkdir(parents=True,exist_ok=True)
    canvas.save(output,quality=94)
    summary={'image':str(output.resolve()),'model_result_sha256':sha(args.result),
             'hardware_actions':False,'dispatch_eligible':False,'candidate':candidate,
             'context_note':args.context_note}
    if args.publish_member:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',args.publish_member):
            raise ValueError('Invalid member')
        hub=args.hub_root or common.shared.discover_hub()
        base=json.loads((hub/'registry/site.json').read_text())['monitor_url'].rstrip('/')
        analysis=hub/'state/analysis'
        folder=analysis/args.publish_member
        if not folder.is_dir() or folder.resolve().parent != analysis.resolve():
            raise ValueError('Invalid existing analysis folder')
        prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-er-grasp-route-'+uuid.uuid4().hex[:8]
        summary['publication']={'image_url':f'{base}/analysis/{args.publish_member}/{prefix}.jpg',
                                'summary_url':f'{base}/analysis/{args.publish_member}/{prefix}.json'}
        common.shared.atomic_write(folder/(prefix+'.json'),(json.dumps(summary,indent=2)+'\n').encode())
        common.shared.atomic_write(folder/(prefix+'.jpg'),output.read_bytes())
    output.with_suffix('.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'output':str(output),'status':candidate['status'],'publication':summary.get('publication')}))


if __name__=='__main__':main()
