#!/usr/bin/env python3
"""Publish actual saved robot checkpoints as a contact sheet and checkpoint GIF.

Created 2026-10-11. Offline only: no hardware calls or synthesized motion frames.
Includes dispatch_attempted=true records, excludes dry runs, and uses only their
recorded after images. A GIF of still checkpoints is not continuous video. Encoder
opening and joint load never independently establish a successful grasp.
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from urllib.parse import urlparse
import uuid
import numpy as np

from PIL import Image, ImageDraw, ImageFont, ImageOps
from lift_route import sha
import render_routes as common


def font(size):
    return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',size)


def local_image(report_path, item):
    value=item if isinstance(item,str) else item.get('path',item.get('local',item.get('url','')))
    path=Path(value)
    choices=[path] if path.is_absolute() and not value.startswith(('http:','https:')) else []
    choices += [report_path.parent/path,report_path.parent/Path(urlparse(value).path).name]
    parts=Path(urlparse(value).path).parts
    if len(parts)==4 and parts[1]=='analysis' and re.fullmatch(r'[A-Za-z0-9_-]+',parts[2]):
        choices.append(common.shared.discover_hub()/'state'/'analysis'/parts[2]/parts[3])
    return next((p for p in choices if p.is_file()),None)


def stage_name(report):
    if report.get('kind', '').startswith('deterministic_preparation'):
        return '実測目標上の準備hover（ER経路ではない）'
    metric=report.get('metric_waypoint',{})
    source=metric.get('metric_point_source','')
    phase=report.get('model_waypoint',{}).get('phase',report.get('phase','unknown'))
    step=report.get('step','?')
    if source=='adapter_measured_hover_anchor':return f'{step}: adapter実測hover点 H'
    if source.startswith('unchanged_ER_approach'):
        suffix='（途中停止・到達未確認）' if report.get('error') and not report.get('motion') and report.get('measured_joint_change_rad',0)>.0001 else ''
        return f'{step}: ER接近点＋adapter高度'+suffix
    if phase=='grasp':return f'{step}: adapter実測目標への下降（把持成功判定ではない）'
    return f"{step}: {report.get('stage',report.get('action',phase))}"


def same_recorded_pose(reference, other):
    """Only pair later evidence with finite feedback from the same named arm."""
    if not reference.get('arm') or reference.get('arm')!=other.get('arm'):
        return False
    a,b=np.asarray(reference.get('q_rad',[]),float),np.asarray(other.get('q_rad',[]),float)
    return bool(a.ndim==1 and len(a)>0 and a.shape==b.shape and np.isfinite(a).all()
                and np.isfinite(b).all() and np.max(abs(a-b))<=.0015)


def load_records(run, extras):
    paths=sorted(set(run.rglob('report.json'))|set(extras))
    rows=[]
    excluded=[]
    for path in paths:
        report=json.loads(path.read_text())
        if report.get('dispatch_attempted') is not True:
            excluded.append({'path':str(path),'reason':'dispatch_attempted is not explicitly true'})
            continue
        after=report.get('target_after',{})
        image_refs=after.get('images',report.get('after_images',[]))
        if not image_refs and report.get('image_after'):
            image_refs=[report['image_after']]
        if not isinstance(image_refs,list):raise ValueError('After image references must be a list')
        images=[]
        for ref in image_refs:
            local=local_image(path,ref)
            if local is not None:
                item={'path':str(local.resolve()),'sha256':sha(local),'reference':ref}
                if isinstance(ref,dict) and ref.get('raw_unrotated'):
                    observation_path=run/'observation.json'
                    item['display_rotation_cw']=json.loads(observation_path.read_text())['display_rotation_cw']
                images.append(item)
        captured=report.get('image_after',{})
        time_value=after.get('frame_unix_s',captured.get('frame_unix_s') if isinstance(captured,dict) else None)
        if time_value is None:
            match=re.search(r'-(\d{15,})$',path.parent.name)
            time_value=int(match.group(1))/1e9 if match else path.stat().st_mtime
        rows.append({'report_path':str(path.resolve()),'report_sha256':sha(path),'stage':stage_name(report),
            'step':report.get('step'),'action':report.get('action'),'time_unix_s':time_value,'images':images,
            'representative_after_image':images[-1] if images else None,
            'dispatch_attempted':True,'error':report.get('error'),
            'jaw_after':report.get('jaw_after'),'jaw_endpoint_error_m':report.get('jaw_endpoint_error_m',report.get('jaw_error_m')),
            'contact_load':report.get('contact_load'),'after':report.get('after'),
            'target_after':after,'motion':report.get('motion'),
            'metric_point_source':report.get('metric_waypoint',{}).get('metric_point_source'),
            'grasp_success':'not_inferred_by_renderer'})
    # A later stationary dry-run can supply an explicitly labelled observation
    # at the same measured pose; never pretend it was the missing immediate photo.
    for row in rows:
        if row['representative_after_image'] is not None:
            continue
        for candidate_path in paths:
            later=json.loads(candidate_path.read_text())
            target=later.get('target_before',{})
            timestamp=target.get('frame_unix_s',0)
            if later.get('dispatch_attempted') is not False or timestamp<=row['time_unix_s']:
                continue
            if any(not same_recorded_pose(row.get('after') or {},later.get(key) or {}) for key in ('before','after')):
                continue
            refs=target.get('images',[])
            local=local_image(candidate_path,refs[-1]) if refs else None
            if local is None:
                continue
            item={'path':str(local.resolve()),'sha256':sha(local),'reference':refs[-1]}
            row['images']=[item]
            row['representative_after_image']=item
            row['later_stationary_observation']={'report':str(candidate_path.resolve()),
                'report_sha256':sha(candidate_path),'frame_unix_s':timestamp,
                'note':'Later dry-run before image; same measured pose, no motion dispatched.'}
            break
    return sorted(rows,key=lambda r:r['time_unix_s']),excluded


def render(row, index, count):
    canvas=Image.new('RGB',(1100,1130),'#f4f4f0')
    draw=ImageDraw.Draw(canvas)
    draw.text((25,15),'実写チェックポイント・連続動画ではない',font=font(31),fill='#172d3e')
    draw.text((25,62),f"{index+1}/{count}  {row['stage']}",font=font(25),fill='#9e2d39')
    draw.text((25,103),'停止後の保存写真。中間フレームや予測軌跡を補間していません。',font=font(21),fill='#172d3e')
    image_record=row['representative_after_image']
    if image_record:
        image=Image.open(image_record['path']).convert('RGB')
        if image_record.get('display_rotation_cw'):
            image=image.rotate(-image_record['display_rotation_cw'],expand=True)
        image=ImageOps.contain(image,(1050,750))
        canvas.paste(image,((1100-image.width)//2,150+(750-image.height)//2))
    else:
        draw.text((35,420),'実行後画像なし：以前の写真で代用していません',font=font(28),fill='#9e2d39')
    lines=[]
    if row.get('declared_run_outcome'):
        lines.append('今回の確認済み結果: EMPTY / 空把持。上昇は回復退避であり物体の持上げではありません。')
    if row.get('later_stationary_observation'):
        lines.append('写真は後の静止観測：同じ実測姿勢を確認。到達直後の写真ではありません。')
    error=row['jaw_endpoint_error_m']
    if error is not None:lines.append(f'実測jawの目標誤差: {error*1000:.2f} mm')
    after=row['target_after']
    if after.get('shift_m') is not None:
        lines.append(f"目標の推定変化: {after['shift_m']*1000:.2f} mm / 判定ok={after.get('ok')}（系統誤差は未評価）")
    load=row['contact_load']
    if load:
        lines.append('関節負荷監視 fault: '+str(load.get('fault'))+' / 指圧センサーによる測定ではありません')
    if row['error']:lines.append('実行記録のerror: '+str(row['error']))
    opening=(row.get('after') or {}).get('gripper_ratio')
    if opening is not None:lines.append(f'記録された開閉比: {opening:.4f}（これだけで把持成功とは判定しません）')
    lines.append('この描画器は把持・持ち上げ成功を自動判定しません。')
    for i,line in enumerate(lines):
        draw.text((25,916+i*32),line,font=font(21),fill='#172d3e')
    return canvas


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--extra-report',type=Path,action='append',default=[])
    p.add_argument('--output-dir',type=Path)
    p.add_argument('--publish-member')
    p.add_argument('--frame-duration-ms',type=int,default=1800)
    p.add_argument('--outcome',choices=['empty'],help='Caller-reviewed outcome label; never inferred from encoder or renderer')
    args=p.parse_args()
    if args.frame_duration_ms<500:raise ValueError('Checkpoint slideshow duration must be at least 500 ms')
    rows,excluded=load_records(args.run_dir,args.extra_report)
    if not rows:raise ValueError('No explicitly dispatched records; no execution slideshow created')
    if args.outcome=='empty':
        names={'close':'空把持の閉動作 / EMPTY','retreat':'空把持後の回復退避（物体の持上げではない）',
               'reopen_after_verified_empty_retreat':'空把持・退避確認後の再開口'}
        for row in rows:
            row['declared_run_outcome']='empty_caller_reviewed'
            if row.get('action') in names:row['stage']=names[row['action']]
    output=args.output_dir or args.run_dir/'execution_checkpoints'
    output.mkdir(parents=True,exist_ok=True)
    frames=[render(row,i,len(rows)) for i,row in enumerate(rows)]
    gif=output/'checkpoints.gif'
    frames[0].save(gif,save_all=True,append_images=frames[1:],duration=args.frame_duration_ms,loop=0,disposal=2)
    columns=2 if len(frames)>1 else 1
    sheet=Image.new('RGB',(660*columns,678*math.ceil(len(frames)/columns)),'#f4f4f0')
    for i,frame in enumerate(frames):
        sheet.paste(frame.resize((660,678),Image.Resampling.LANCZOS),((i%columns)*660,(i//columns)*678))
    jpg=output/'contact_sheet.jpg'
    sheet.save(jpg,quality=94)
    summary={'kind':'actual_saved_checkpoint_photographs','continuous_video':False,
        'caller_reviewed_outcome':args.outcome,
        'motion_frames_interpolated':False,'model_waypoints_drawn_over_photos':False,
        'grasp_success_inferred':False,'records':rows,'excluded_non_dispatch_reports':excluded,
        'gif_frame_duration_ms':args.frame_duration_ms,'gif':str(gif),'contact_sheet':str(jpg)}
    if args.publish_member:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',args.publish_member):raise ValueError('Invalid member')
        hub=common.shared.discover_hub()
        folder=hub/'state/analysis'/args.publish_member
        if not folder.is_dir() or folder.resolve().parent!=(hub/'state/analysis').resolve():raise ValueError('Invalid analysis folder')
        base=json.loads((hub/'registry/site.json').read_text())['monitor_url'].rstrip('/')
        name=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-er-execution-'+uuid.uuid4().hex[:8]
        summary['publication']={key:f'{base}/analysis/{args.publish_member}/{name}.{suffix}'
            for key,suffix in [('contact_sheet_url','jpg'),('gif_url','gif'),('summary_url','json')]}
        common.shared.atomic_write(folder/(name+'.json'),(json.dumps(summary,indent=2)+'\n').encode())
        common.shared.atomic_write(folder/(name+'.jpg'),jpg.read_bytes())
        common.shared.atomic_write(folder/(name+'.gif'),gif.read_bytes())
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps({'checkpoints':len(rows),'excluded_non_dispatch':len(excluded),
        'stages':[r['stage'] for r in rows],'output_dir':str(output),'publication':summary.get('publication')}))


if __name__=='__main__':main()
