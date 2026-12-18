"""Align empty jaws to a fresh annotated flask axis via guarded roll, 2026-10-12.

Assumes the annotated flask long axis lies parallel to the support plane. Uses
accepted live calibration and measured tool pose; does not replay saved joints.
Temporary q6 registration requires the separately retained commissioning motion.
All geometry, torque, tracking and response guards in public roll_tool apply.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image

from commission_once import temporary_profile
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from derive_tool_roll import closing_roll_candidates
from lift_route import upright_to_raw


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--commission',type=Path,required=True)
    p.add_argument('--long-axis-upright',type=float,nargs=4,required=True)
    p.add_argument('--arm',default='arm1');p.add_argument('--camera',default='side')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--direction',choices=['either','positive','negative'],default='either')
    p.add_argument('--max-turn-deg',type=float,help='Explicit partial alignment; cap magnitude without changing direction or limits')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    if a.max_turn_deg is not None and not 0 < a.max_turn_deg <= 180:
        raise ValueError('max-turn-deg must be in (0,180]')
    sys.path.insert(0,str(a.hub_root))
    from hub import clearance,identity,vision
    from hub.motion import Arm
    if a.execute and not identity.load_token(a.arm):raise RuntimeError('Caller lease required')
    commission=json.loads(a.commission.read_text())
    achieved=np.array(commission['measured_joint_delta_rad'])
    if not commission['profile_restored'] or not .02<achieved[5]<.06 or max(abs(achieved[:5]))>.001:
        raise RuntimeError('No isolated measured commissioning response')
    measured_plan=(commission.get('result') or commission['refusal_report'])['plan']
    sign=measured_plan['joint6_roll_sign']
    views=json.loads(a.reviewed_views.read_text())
    image_info=next(f for f in views['frames'] if f['camera']==a.camera)
    if not views['stationary'] or not 0<=time.time()-image_info['frame_unix_s']<300:
        raise RuntimeError('Review fresh stationary flask image first')
    raw=Path(image_info['raw']);width,height=Image.open(raw).size
    marks=np.array(a.long_axis_upright).reshape(2,2)
    frame=vision.snapshot(a.camera)
    if frame.age_s>=2:raise RuntimeError('Fresh intrinsics required')
    if frame.rgb.shape[:2]!=(height,width):raise RuntimeError('Camera dimensions changed')
    transform=vision.to_robot(a.camera,np.vstack([np.zeros(3),np.eye(3)]))
    rotation=(transform[1:]-transform[0]).T
    path=a.hub_root/'arms'/f'{a.arm}.json';original=path.read_bytes();profile=json.loads(original)
    up=np.array(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    rays=[]
    for pixel in marks:
        uv=upright_to_raw(pixel,width,height,image_info['display_rotated_cw_deg'])
        ray=rotation@np.array([(uv[0]-frame.cx)/frame.fx,(uv[1]-frame.cy)/frame.fy,1.])
        if abs(ray@up)<1e-6:raise RuntimeError('Axis ray parallel to support')
        rays.append(ray/(ray@up))
    desired=np.cross(up,rays[1]-rays[0]);desired/=np.linalg.norm(desired)
    proposal=json.loads((Path(__file__).parent/'limit_profile_proposal.json').read_text())
    profile['limits'].update(proposal['proposed_limits_fields'])
    profile['driven_joints']=sorted(set(profile['driven_joints']+[5]))
    profile['driven_joints_note']='TEMPORARY guarded alignment following measured isolated q6 response; original restored. '+str(a.output)
    report={'kind':'fresh_image_axis_public_tool_roll','executed_request':False,
        'assumption':'Flask long axis parallel to support; image marks are manual, approx +/-3 pixels.',
        'annotation':{'raw_image':str(raw),'sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),'long_axis_upright_xy':marks.tolist()},
        'desired_closing_direction_robot':desired.tolist(),'commission_evidence':str(a.commission)}
    arm=None
    try:
        with temporary_profile(path,profile,a.output):
            arm=Arm(a.arm);report['before']=arm.state()
            if max(abs(arm.q()-np.array(views['after']['q_rad'])))>.0015:raise RuntimeError('Reviewed pose changed')
            mounted,_=clearance.link6_pose(arm)
            derived=closing_roll_candidates(mounted[:,1],mounted[:,2],desired)
            bounds=profile['limits']['tool_roll_joint_rad'];q6=float(arm.q()[5])
            candidates=[angle for angle in derived['angle_candidates_deg']
                        if a.direction=='either' or (angle>0 if a.direction=='positive' else angle<0)]
            report['direction_solution']=derived
            report['requested_direction']=a.direction
            report['full_goal_candidates']=[{'angle_deg':angle,'joint6_target_rad':q6+np.radians(angle)/sign,
                'inside_verified_limits':bool(bounds[0]<=q6+np.radians(angle)/sign<=bounds[1])} for angle in candidates]
            turns=[float(np.sign(angle)*min(abs(angle),a.max_turn_deg)) if a.max_turn_deg is not None else angle for angle in candidates]
            valid=[angle for angle in turns if bounds[0]<=q6+np.radians(angle)/sign<=bounds[1]]
            if not valid:raise RuntimeError('No sign-equivalent roll inside verified limits')
            angle=valid[0];report['direction_solution']=derived;report['selected_angle_deg']=angle
            report['partial_alignment']=not any(abs(angle-full)<1e-8 for full in candidates)
            if a.execute:
                report['executed_request']=True
                report['motion']=arm.roll_tool(angle,a.camera,duration_s=3.)
            else:report['plan']=arm.plan_tool_roll(angle,a.camera)
    except BaseException as exc:
        report['error']=str(exc);report['error_type']=type(exc).__name__
        if hasattr(exc,'report'):report['refusal_report']=exc.report
    finally:
        report['profile_restored']=path.read_bytes()==original
        if arm is not None:
            report['after']=arm.state()
            mounted,_=clearance.link6_pose(arm)
            report['remaining_direction_solution']=closing_roll_candidates(mounted[:,1],mounted[:,2],desired)
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
    if report.get('error') or not report['profile_restored']:raise SystemExit(1)


if __name__=='__main__':main()
