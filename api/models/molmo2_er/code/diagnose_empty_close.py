"""Compare saved pregrasp/closure pixels without recapturing or moving the arm.

Last checked 2026-10-12. Optional offline FK reconstructs before/after closure
separately, including measured small wrist changes. Preserves originals and display rotation,
and exports a shared nearest-neighbor enlarged ROI. A separate row marks saved
FK jaw projection and the older supplied target ray; neither is a measured
image jaw or a newly detected cap. No motion, camera, segmentation or GPU calls.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import uuid
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from lift_route import sha, project, raw_to_upright
import render_routes as common


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--pregrasp',type=Path,required=True)
    p.add_argument('--close-report',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--publish-member')
    p.add_argument('--hub-root',type=Path,help='Read-only FK source; required if joints changed during closure')
    args=p.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    obs=json.loads((args.run_dir/'observation.json').read_text())
    pre=json.loads(args.pregrasp.read_text())
    close=json.loads(args.close_report.read_text())
    if Path(pre['observation_source']).resolve()!=(args.run_dir/'observation.json').resolve():
        raise ValueError('Pregrasp references a different observation')
    with np.load(args.run_dir/'frame_1.npz',allow_pickle=False) as data:
        intrinsics=data['intrinsics']
    r=np.asarray(obs['camera_to_robot_rotation']);origin=np.asarray(obs['camera_origin_robot_m'])
    same_close_pose=bool(np.max(abs(np.asarray(close['after']['q_rad'])-close['before']['q_rad']))<=.0015)
    if not same_close_pose and not args.hub_root:
        raise ValueError('Arm moved during closure; saved before-jaw projection cannot label after-image')
    fk_report={};fk_poses={}
    if args.hub_root:
        sys.path.insert(0,str(args.hub_root));sys.path.insert(0,obs['profile']['checkout'])
        from hub import clearance
        from robot.arm.ik_solver import SingleArmIK
        from scipy.spatial.transform import Rotation
        from assess_pregrasp import assess_geometry,pad_span_geometry
        ik=SingleArmIK(str(Path(obs['profile']['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
            joint_names=[f'left_arm_joint{i}' for i in range(1,7)],ee_frame='left_arm_ee')
        up=np.array(obs['profile']['frame']['vertical_m'],float);up/=np.linalg.norm(up)
        targets=np.array([row['target_robot_m'] for row in obs['target_observations']])
        for name,state in [('close_before',close['before']),('close_after',close['after'])]:
            ik.init(np.array(state['q_rad']));pose=ik.forward_kinematics()
            r6=np.asarray(pose.rotation().as_matrix())@Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
            r6=r6@Rotation.from_euler('z',obs['profile']['tool']['mount_rotation_deg'],degrees=True).as_matrix()
            flange=np.asarray(pose.translation());offset=np.array(obs['profile']['tool']['jaw_point_link6_m'])
            jaw=flange+r6@offset
            geometry=assess_geometry(targets,jaw,r6,up,state['gripper_ratio'],clearance.FINGER_TRAVEL_M)
            geometry.update(pad_span_geometry(targets,jaw,r6,offset,obs['profile']['tool']['jaw_tip_link6_m']))
            geometry.update(jaw_robot_m=jaw.tolist(),tool_axis_robot=r6[:,2].tolist(),q_rad=state['q_rad'],
                target_is_archived_not_relocalized=True)
            normal=np.array(obs['table_camera']['normal']);d=obs['table_camera']['offset_m']
            inverse=np.linalg.inv(r);denominator=float(normal@(inverse@up))
            _,fingers=clearance.tool_parts(state['gripper_ratio'])
            verts=fingers@r6.T+flange
            finger_heights=(((verts-origin)@inverse.T)@normal+d)/denominator
            jaw_cam=inverse@(jaw-origin);ray=jaw_cam/np.linalg.norm(jaw_cam)
            close_cam=inverse@r6[:,1];close_cam/=np.linalg.norm(close_cam)
            geometry.update(minimum_finger_height_above_saved_table_m=float(finger_heights.min()),
                jaw_height_above_saved_table_m=float((normal@jaw_cam+d)/denominator),
                closing_axis_angle_to_camera_ray_deg=float(np.degrees(np.arccos(np.clip(abs(close_cam@ray),0,1)))))
            if name=='close_before':
                from compare_saved_cap import fixed_plane_point
                sensitivity=[]
                for height in (0.,.005,.010,.015,.020,.025,.030):
                    hypothetical=dict(obs,height_hypothesis_m=height)
                    varied=np.array([fixed_plane_point(row['target_uv_raw'],intrinsics,hypothetical) for row in obs['target_observations']])
                    local=(varied-jaw)@r6
                    sensitivity.append({'assumed_cap_height_m':height,'mean_target_offset_tool_frame_m':local.mean(axis=0).tolist()})
                geometry['archived_cap_ray_height_sensitivity']=sensitivity
                geometry['height_sensitivity_note']='Changes the hypothesis on archived pixels only; not a measured target or recommended new goal.'
                geometry['fixed_target_upward_jaw_translation_whatifs']=[]
                for lift in (.004,.006):
                    shifted_jaw=jaw+lift*up
                    geometry['fixed_target_upward_jaw_translation_whatifs'].append({
                        'jaw_translation_true_up_m':lift,
                        'minimum_finger_height_above_saved_table_m':float(finger_heights.min()+lift),
                        'archived_cap_mean_offset_tool_frame_m':((targets-shifted_jaw)@r6).mean(axis=0).tolist(),
                        'scope':'Rigid translation only, not new ray height, IK, path or current target verification.'})
            fk_report[name]=geometry;fk_poses[name]=(r6,flange)
    items=[('prehover',Path(obs['target_observations'][-1]['raw_image']),obs['jaw_robot_m']),
           ('pregrasp',Path(pre['frames'][-1]['raw_image']['path']),pre['jaw_robot_m']),
           ('close_before',Path(close['image_before']['local']),close['jaw_before']['jaw_point_m']),
           ('close_after',Path(close['image_after']['local']),fk_report.get('close_after',{}).get('jaw_robot_m',close['jaw_before']['jaw_point_m']))]
    images=[];records=[];rotation=obs['display_rotation_cw']
    for name,path,jaw in items:
        raw=Image.open(path).convert('RGB');w,h=raw.size
        upright=raw.transpose(Image.Transpose.ROTATE_270) if rotation==90 else raw
        if rotation not in (0,90):raise ValueError('Unsupported recorded rotation')
        uv=project(np.linalg.inv(r)@(np.asarray(jaw)-origin),intrinsics)
        pixel=raw_to_upright(uv,w,h,rotation)
        target=raw_to_upright(obs['target_observations'][-1]['target_uv_raw'],w,h,rotation)
        records.append({'name':name,'source':str(path.resolve()),'source_sha256':sha(path),
                        'saved_fk_jaw_upright_xy':pixel.tolist(),'old_target_upright_xy':target.tolist(),
                        'raw_size_wh':[w,h],
                        'projected_jaw_is_not_measured_image_jaw':True})
        images.append(upright)
    centre=np.mean([r['saved_fk_jaw_upright_xy'] for r in records if r['name']!='prehover'],axis=0)
    radius=95
    left=int(np.clip(round(centre[0])-radius,0,images[0].width-2*radius))
    top=int(np.clip(round(centre[1])-radius,0,images[0].height-2*radius))
    box=[left,top,left+2*radius,top+2*radius]
    size=570;scale=size/(2*radius)
    font=lambda n:ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',n)
    canvas=Image.new('RGB',(size*len(items)+20*(len(items)+1),1370),'#f4f4f0');draw=ImageDraw.Draw(canvas)
    draw.text((20,12),'保存画像の比較：上段=画像のみ、下段=計算投影（実測の指先ではない）',font=font(27),fill='black')
    for i,((name,_,_),im,record) in enumerate(zip(items,images,records)):
        x=20+i*(size+20)
        crop=im.crop(box).resize((size,size),Image.Resampling.NEAREST)
        crop.save(args.output_dir/(name+'_upright_roi.png'))
        im.save(args.output_dir/(name+'_upright.png'))
        draw.text((x,58),name,font=font(25),fill='black')
        canvas.paste(crop,(x,98))
        annotated=crop.copy();ad=ImageDraw.Draw(annotated)
        if name in fk_poses:
            r6,flange=fk_poses[name]
            _,fingers=clearance.tool_parts(close['before' if name=='close_before' else 'after']['gripper_ratio'])
            verts=fingers@r6.T+flange
            camera=(verts-origin)@np.linalg.inv(r).T
            for point in camera[::max(1,len(camera)//1200)]:
                if point[2]<=0:continue
                uv=raw_to_upright(project(point,intrinsics),*record['raw_size_wh'],rotation)
                px,py=(uv-[left,top])*scale
                ad.point((px,py),fill='#88ff88')
        for label,key,color in [('FK jaw','saved_fk_jaw_upright_xy','#00ffff'),('old target','old_target_upright_xy','#ffaa22')]:
            px,py=(np.asarray(record[key])-[left,top])*scale
            ad.line((px-12,py,px+12,py),fill=color,width=3);ad.line((px,py-12,px,py+12),fill=color,width=3)
            ad.text((px+14,py-30),label,font=font(20),fill=color,stroke_width=2,stroke_fill='black')
        canvas.paste(annotated,(x,692))
    draw.text((20,1280),'同じ190px四方を3倍表示。cyan=保存FK jaw、orange=旧目標、green=実測開口のCAD指（画像実測ではない）。',font=font(22),fill='black')
    draw.text((20,1320),'画像上の実際の把持中心・指パッドは別途目視評価。位置差を直接ロボット移動へ変換しない。',font=font(22),fill='black')
    output=args.output_dir/'comparison.jpg';canvas.save(output,quality=95)
    report={'kind':'saved_empty_close_pixel_diagnostic','hardware_actions':False,
            'pregrasp_report_sha256':sha(args.pregrasp),'close_report_sha256':sha(args.close_report),
            'source_observation_sha256':sha(args.run_dir/'observation.json'),
            'display_rotation_cw':rotation,'crop_box_original_upright_xyxy':box,'resize_scale':scale,
            'projection_source':'Saved robot jaw + saved calibration/intrinsics; not visual jaw measurement',
            'calibration_currentness_rechecked':False,'same_close_arm_pose':same_close_pose,
            'empty_baseline_ratio':close['empty_baseline_ratio'],'measured_ratio':close['measured_ratio'],
            'archived_target_geometry':fk_report,
            'close_joint_delta_rad':(np.asarray(close['after']['q_rad'])-close['before']['q_rad']).tolist(),
            'records':records,'comparison_image':str(output.resolve())}
    if args.publish_member:
        if args.publish_member!='labowner':raise ValueError('This diagnostic publishes only to the task member')
        hub=common.shared.discover_hub();folder=hub/'state/analysis'/args.publish_member
        base=json.loads((hub/'registry/site.json').read_text())['monitor_url'].rstrip('/')
        name=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-empty-close-'+uuid.uuid4().hex[:8]
        report['publication']={'image_url':f'{base}/analysis/{args.publish_member}/{name}.jpg',
                               'summary_url':f'{base}/analysis/{args.publish_member}/{name}.json'}
        common.shared.atomic_write(folder/(name+'.jpg'),output.read_bytes())
        common.shared.atomic_write(folder/(name+'.json'),(json.dumps(report,indent=2)+'\n').encode())
    (args.output_dir/'diagnostic.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
