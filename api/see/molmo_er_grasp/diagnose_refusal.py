#!/usr/bin/env python3
"""Project an exact recorded path-check blocker; no robot or checker changes.

Created 2026-10-11; archived-target fallback added 2026-10-12. Computes blocker
heights against recorded table planes (no live observation),
compares target projection and preceding checker results, and draws the exact
refusal RGB plus final predicted tool/obstacle pair. Object identity is a visual
audit, not inferred merely from pixel overlap or an assumed transparent depth.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from scipy.spatial import cKDTree
from lift_route import sha, project, raw_to_upright
import render_routes as common


def font(size):return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',size)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--previous-report',type=Path)
    p.add_argument('--output-dir',type=Path)
    p.add_argument('--publish-member')
    p.add_argument('--visual-audit',type=Path)
    p.add_argument('--allow-archived-target-reference',action='store_true',
                   help='If target_before is absent, use saved observation ONLY as a historical display reference; never a current cap or SAM seed')
    p.add_argument('--segment-saved-cap',action='store_true',help='Run point SAM only on the archived exact rejection RGB; no capture')
    args=p.parse_args()
    report=json.loads(args.report.read_text())
    obs=json.loads(args.observation.read_text())
    if report.get('dispatch_attempted') is not False or report['path']['ok'] is not False:
        raise ValueError('Requires a recorded pre-motion path rejection')
    arrays=Path(report['path']['refusal_evidence']['arrays_path'])
    meta=json.loads(arrays.with_suffix('.json').read_text())
    with np.load(arrays,allow_pickle=False) as data:
        rgb=data['rgb'].copy();T=data['transform'];cloud=data['cloud'];up=data['up'];model=data['model']
    up=up/np.linalg.norm(up)
    inverse=np.linalg.inv(T[:3,:3]);origin=T[:3,3]
    K=np.asarray(meta['intrinsics'])
    sample=min(meta['samples'],key=lambda s:s['clearance_m'])
    blocker=np.asarray(sample['obstacle_m']);tool=np.asarray(sample['tool_point_m'])
    blocker_cam=inverse@(blocker-origin)
    tool_cam=inverse@(tool-origin)
    uv=project(blocker_cam,K)
    height,width=rgb.shape[:2]
    rotation=obs['display_rotation_cw']
    upright=lambda p:raw_to_upright(p,width,height,rotation)
    target_record=report.get('target_before')
    archived_target=target_record is None
    if archived_target:
        if not args.allow_archived_target_reference:
            raise ValueError('No target_before; explicitly opt into a historical observation reference')
        if args.segment_saved_cap:
            raise ValueError('Archived target cannot seed current refusal-frame cap segmentation')
        saved_targets=obs['target_observations']
        target_record={'target_m':np.mean([item['target_robot_m'] for item in saved_targets],axis=0).tolist(),
                       'frame_unix_s':saved_targets[-1]['frame_unix_s'],
                       'localization':'archived_observation_pair_mean_NOT_CURRENT_CAP'}
    target=np.asarray(target_record['target_m'])
    target_cam=inverse@(target-origin)
    target_uv=project(target_cam,K)
    replay_mask=None
    replay_segmentation=None
    if args.segment_saved_cap:
        sys.path.insert(0,str(common.shared.discover_hub()))
        from hub import segment
        segmented=segment.segment(rgb,points=[target_uv.tolist()],part=True)
        if not segmented['masks']:raise ValueError('No saved-frame cap segmentation')
        replay_mask=np.asarray(segmented['masks'][0],bool)
        yy,xx=np.nonzero(replay_mask)
        u,v=np.rint(uv).astype(int)
        replay_segmentation={'kind':'OFFLINE_REPLAY_POINT_SAM_not_original_named_ignore_mask',
            'seed_raw_uv':target_uv.tolist(),'score':float(segmented['scores'][0]),
            'mask_pixel_count':int(replay_mask.sum()),'bbox_raw_xyxy':[int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max())],
            'blocker_inside_replayed_mask_nearest_pixel':bool(replay_mask[v,u]),
            'source_arrays_sha256':sha(arrays),
            'limitation':'Mask replay confirms image-region membership only, not depth identity or original checker exclusion decisions.'}
    planes={}
    refusal_plane=report['path']['table_contact']['plane']
    plane_candidates=[('saved_observation',obs['table_camera']),('exact_refusal',refusal_plane)]
    plane_candidates += [(f'refusal_other_surface_{i}', plane) for i,plane in enumerate(refusal_plane.get('other_surfaces', []))]
    for name,plane in plane_candidates:
        n=np.asarray(plane['normal']);d=plane['offset_m']
        signed=float(n@blocker_cam+d)/np.linalg.norm(n)
        vertical=float((n@blocker_cam+d)/(n@(inverse@up)))
        direction=np.array([(uv[0]-K[2])/K[0],(uv[1]-K[3])/K[1],1.])
        table_z=float(-d/(n@direction))
        planes[name]={'signed_normal_height_m':signed,'height_along_runtime_vertical_m':vertical,
            'within_6mm_support_exclusion':bool(abs(signed)<=.006),'table_ray_depth_m':table_z,
            'excess_above_6mm_band_m':float(abs(signed)-.006),
            'blocker_minus_table_camera_z_m':float(blocker_cam[2]-table_z),
            'plane':plane}
    neighborhood=cloud[np.linalg.norm(cloud-blocker,axis=1)<.04]
    def replay_distances(points):
        if not len(points):return None
        tree=cKDTree(points)
        return [float(tree.query(model+np.asarray(row['origin_m']),workers=1)[0].min()) for row in meta['samples']]
    original_replay=replay_distances(cloud)
    # Counterfactual only: original exclusions cannot be undone from this cloud.
    cloud_camera=(cloud-origin)@inverse.T
    saved_normal=np.asarray(obs['table_camera']['normal'],float)
    saved_normal/=np.linalg.norm(saved_normal)
    for name in planes:
        if name=='exact_refusal':continue
        plane=planes[name]['plane'];n=np.asarray(plane['normal'])
        if abs(float(n@saved_normal))/np.linalg.norm(n)<np.cos(np.deg2rad(5)):continue
        keep=np.abs(cloud_camera@n+plane['offset_m'])/np.linalg.norm(n)>.006
        replay=replay_distances(cloud[keep])
        planes[name]['additional_support_removal_counterfactual']={
            'removed_from_retained_cloud_count':int((~keep).sum()),
            'remaining_count':int(keep.sum()),'sample_minimum_clearances_m':replay,
            'minimum_clearance_m':None if replay is None else min(replay),
            'limitation':'Retained cloud only: cannot restore points already removed by the originally selected plane/other masks. Not a new full checker result or motion authorization.'}
    output={'kind':'read_only_exact_refusal_diagnostic','robot_actions':False,'checker_modified':False,
        'report_sha256':sha(args.report),'arrays_sha256':sha(arrays),'observation_sha256':sha(args.observation),
        'frame_unix_s':meta['frame_unix_s'],'blocker_robot_m':blocker.tolist(),'blocker_camera_m':blocker_cam.tolist(),
        'blocker_raw_uv':uv.tolist(),'blocker_upright_xy':upright(uv).tolist(),
        'min_clearance_m':sample['clearance_m'],'minimum_at_fraction':sample['fraction'],
        'target_reference_raw_uv':target_uv.tolist(),'target_reference_to_blocker_pixel_distance':float(np.linalg.norm(uv-target_uv)),
        'target_reference_age_at_check_s':meta['frame_unix_s']-target_record['frame_unix_s'],
        'target_reference_localization':target_record.get('localization'),
        'target_reference_is_archived_not_current_cap':archived_target,
        'target_reference_note':'Historical display reference only; target may have moved since capture.' if archived_target else 'Saved target_before from this execution report; not simultaneous with the refusal frame.',
        'blocker_distance_to_target_reference_m':float(np.linalg.norm(blocker-target)),
        'table_comparisons':planes,'retained_cloud_points_within_40mm':len(neighborhood),
        'requested_final_ignore':meta['final_ignore'],
        'named_ignore_actual_hits':'not recorded in exact evidence; named-finder failure is not proven by this NPZ',
        'evidence_video_url':report['path']['refusal_evidence']['video_url'],
        'classification':'requires visual review; no additional exclusions authorized by this diagnostic'}
    output['original_saved_cloud_replay']={'sample_minimum_clearances_m':original_replay,
        'maximum_difference_from_recorded_m':float(np.max(np.abs(np.asarray(original_replay)-[row['clearance_m'] for row in meta['samples']])))}
    if replay_segmentation is not None:output['offline_cap_segmentation']=replay_segmentation
    if args.visual_audit:
        audit=json.loads(args.visual_audit.read_text())
        if audit['arrays_sha256']!=sha(arrays):raise ValueError('Visual audit belongs to a different refusal frame')
        output['visual_audit']=audit
        output['classification']=audit['classification']
    if args.previous_report:
        prior=json.loads(args.previous_report.read_text())
        output['previous_check']={'report_sha256':sha(args.previous_report),'dispatch_attempted':prior['dispatch_attempted'],
            'frame_unix_s':prior['path']['frame_unix_s'],'min_clearance_m':prior['path']['segments'][0]['min_clearance_m'],
            'time_gap_to_rejected_check_s':meta['frame_unix_s']-prior['path']['frame_unix_s'],
            'same_before_joints':prior['before']['q_rad']==report['before']['q_rad'],
            'same_ee_goal':prior['ee_goal_m']==report['ee_goal_m'],
            'sweep_min_clearance_m':prior.get('sweep',{}).get('min_clearance_m'),
            'sweep_frame_unix_s':prior.get('sweep',{}).get('frame_unix_s')}
    image=Image.fromarray(rgb)
    if rotation==90:image=image.transpose(Image.Transpose.ROTATE_270)
    marked=image.copy();draw=ImageDraw.Draw(marked)
    mapped={'BLOCKER':(upright(uv),'#ff3030'),'PREDICTED TOOL':(upright(project(tool_cam,K)),'#31e3ef'),
            ('ARCHIVED TARGET (not current)' if archived_target else 'earlier target'):(upright(target_uv),'#ffd52b')}
    for i,(name,(xy,color)) in enumerate(mapped.items()):
        x,y=xy
        draw.ellipse((x-5,y-5,x+5,y+5),outline=color,width=3)
        draw.text((x+12,y-25+i*25),name,font=font(17),fill=color,stroke_width=2,stroke_fill='black')
    center=(upright(uv)+upright(target_uv))/2
    box=(int(center[0]-95),int(center[1]-95),int(center[0]+95),int(center[1]+95))
    zoom=image.crop(box).resize((570,570),Image.Resampling.LANCZOS)
    drawz=ImageDraw.Draw(zoom)
    for i,(name,(xy,color)) in enumerate(mapped.items()):
        x,y=(xy-np.asarray(box[:2]))*3
        drawz.ellipse((x-9,y-9,x+9,y+9),outline=color,width=3)
        drawz.text((20,18+i*30),name,font=font(20),fill=color,stroke_width=2,stroke_fill='black')
        drawz.line((x,y,20+150,30+i*30),fill=color,width=2)
    page=Image.new('RGB',(1280,1400),'#f4f4f0');dr=ImageDraw.Draw(page)
    dr.text((25,15),'拒否された検査の正確なフレームと最短距離点',font=font(30),fill='#192d3f')
    dr.text((25,60),'実機動作なし／幾何予測。赤=障害点、cyan=予測工具点、黄=過去の参考目標。',font=font(23),fill='#a3293c')
    thumb=ImageOps.contain(marked,(630,570));page.paste(thumb,(20,110+(570-thumb.height)//2));page.paste(zoom,(685,110))
    lines=[f"最小距離 {sample['clearance_m']*1000:.3f}mm / margin 20mm / 経路fraction {sample['fraction']:.1f}",
        f"障害点 raw uv=({uv[0]:.2f}, {uv[1]:.2f}) / 参考目標と {np.linalg.norm(uv-target_uv):.2f}px 離れる",
        f"参考目標は検査の {output['target_reference_age_at_check_s']:.3f}s 前。保存観測の代用={archived_target}（現在位置ではない）。"]
    for name,values in planes.items():
        lines.append(f"{name}: 机面の法線方向 {values['signed_normal_height_m']*1000:.2f}mm / 6mm除外帯内={values['within_6mm_support_exclusion']}")
        lines.append(f"同じrayの机面depthとの差 {values['blocker_minus_table_camera_z_m']*1000:+.2f}mm（負なら机より手前）")
    if 'previous_check' in output:
        old=output['previous_check']
        lines.append(f"前回check {old['min_clearance_m']*1000:.1f}mm / {old['time_gap_to_rejected_check_s']:.2f}s後に拒否 / 同一関節={old['same_before_joints']}")
    lines+=['named-ignoreの実ヒット・除外maskは保存されていません。名前検索失敗を断定できません。',
             '画素上の重なりだけでは接触物の同定はできません。表面分類は画像・高さを合わせて監査。']
    if 'visual_audit' in output:
        lines+=output['visual_audit']['display_findings_ja']
    if replay_segmentation is not None:
        lines.append(f"保存RGBのSAM再解析 score={replay_segmentation['score']:.3f} / 障害点がcap mask内={replay_segmentation['blocker_inside_replayed_mask_nearest_pixel']}")
    for i,line in enumerate(lines):dr.text((25,715+i*32),line,font=font(21),fill='#192d3f')
    out=args.output_dir or args.report.parent/'blocker_diagnostic';out.mkdir(parents=True,exist_ok=True)
    page.save(out/'diagnostic.jpg',quality=94)
    if replay_mask is not None:
        np.savez_compressed(out/'offline_cap_sam.npz',mask=replay_mask,seed_raw_uv=target_uv,source_arrays_sha256=sha(arrays))
    # Preserve the exact source separately and inspect the animation's final frame.
    image.save(out/'exact_refusal_rgb.png')
    gif=Image.open(arrays.with_suffix('.gif'));gif.seek(gif.n_frames-1)
    gif.convert('RGB').save(out/'predicted_animation_final.jpg',quality=94)
    if args.publish_member:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',args.publish_member):raise ValueError('Invalid member')
        hub=common.shared.discover_hub();folder=hub/'state/analysis'/args.publish_member
        if not folder.is_dir() or folder.resolve().parent!=(hub/'state/analysis').resolve():raise ValueError('Invalid analysis folder')
        base=json.loads((hub/'registry/site.json').read_text())['monitor_url'].rstrip('/')
        name=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-er-blocker-'+uuid.uuid4().hex[:8]
        output['publication']={'image_url':f'{base}/analysis/{args.publish_member}/{name}.jpg','summary_url':f'{base}/analysis/{args.publish_member}/{name}.json'}
        common.shared.atomic_write(folder/(name+'.json'),(json.dumps(output,indent=2)+'\n').encode())
        common.shared.atomic_write(folder/(name+'.jpg'),(out/'diagnostic.jpg').read_bytes())
    (out/'diagnostic.json').write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps(output))


if __name__=='__main__':main()
