"""Generate an explicit fresh-target recovery after an empty grasp, 2026-10-12.

Preserves the prior ER trial as provenance. New hover/grasp/lift points are
deterministic recovery, not new model output. No hardware calls. Cap height and
jaw up-offset stay separate. All Cartesian/path/contact checks remain external.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from lift_route import sha, project, raw_to_upright


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--prior-candidate',type=Path,required=True)
    p.add_argument('--empty-close-report',type=Path,required=True)
    p.add_argument('--jaw-up-offset-m',type=float,default=0.)
    p.add_argument('--hover-m',type=float,default=.08)
    p.add_argument('--axis',type=float,nargs=3,required=True)
    p.add_argument('--direct-from-hover',action='store_true',help='Use measured clear hover as start and descend directly to fresh target')
    args=p.parse_args()
    if not 0<=args.jaw_up_offset_m<=.012 or not .05<=args.hover_m<=.15:
        raise ValueError('Explicit offset/hover outside bounded recovery range')
    close=json.loads(args.empty_close_report.read_text())
    if close.get('encoder_holding_candidate') is not False or not close.get('dispatch_attempted'):
        raise ValueError('Recovery requires recorded empty closure')
    obs_path=args.run_dir/'observation.json'
    obs=json.loads(obs_path.read_text())
    up=np.asarray(obs['profile']['frame']['vertical_m'],float)
    up/=np.linalg.norm(up)
    cap=np.mean([x['target_robot_m'] for x in obs['target_observations']],axis=0)
    grasp=cap+args.jaw_up_offset_m*up
    points=[np.asarray(obs['jaw_robot_m']),cap+args.hover_m*up,grasp,grasp+.05*up]
    phases=['start','approach','grasp','lift']
    if args.direct_from_hover:
        delta=points[0]-cap
        if delta@up<.04 or np.linalg.norm(delta-up*(delta@up))>.02:
            raise ValueError('Direct descent requires measured >=40mm hover and <=20mm lateral target offset')
        points=[points[0],grasp,grasp+.05*up];phases=['start','grasp','lift']
    data=np.load(args.run_dir/'frame_1.npz')
    rgb=data['rgb']
    h,w=rgb.shape[:2]
    rotation=np.asarray(obs['camera_to_robot_rotation'])
    origin=np.asarray(obs['camera_origin_robot_m'])
    axis=np.asarray(args.axis,float)
    axis/=np.linalg.norm(axis)
    candidate={'kind':'explicit_fresh_target_recovery_not_new_ER_output',
        'observation_sha256':sha(obs_path),'motion_candidate':True,
        'hardware_actions':False,'dispatch_eligible':False,
        'prior_ER_candidate':{'path':str(args.prior_candidate.resolve()),'sha256':sha(args.prior_candidate)},
        'empty_close_report':{'path':str(args.empty_close_report.resolve()),'sha256':sha(args.empty_close_report)},
        'fixed_fresh_cap_mean_m':cap.tolist(),'cap_height_hypothesis_m':obs['height_hypothesis_m'],
        'jaw_true_up_offset_m':args.jaw_up_offset_m,'requested_tool_axis':axis.tolist(),
        'direct_from_measured_hover':args.direct_from_hover,
        'reason':f'Relocalized after empty closure. Explicit recovery with {args.jaw_up_offset_m*1000:g} mm true-up jaw offset and requested tool direction, under permitted table contact and live load guards.',
        'waypoints':[],'limitations':['Not a new ER prediction.','Height remains a prior; cap depth is mixed with table.','Table proximity alone is not a veto; live load/kinematic checks required.']}
    image=Image.fromarray(rgb)
    if obs['display_rotation_cw']:
        image=image.rotate(-obs['display_rotation_cw'],expand=True)
    draw=ImageDraw.Draw(image)
    pixels=[]
    for i,(point,phase) in enumerate(zip(points,phases)):
        camera=np.linalg.inv(rotation)@(point-origin)
        uv=project(camera,data['intrinsics'])
        xy=raw_to_upright(uv,w,h,obs['display_rotation_cw'])
        pixels.append(tuple(xy))
        candidate['waypoints'].append({'model_waypoint':{'step':i,'phase':phase,'not_model_prediction':True},
            'execution_step':i,'robot_jaw_xyz_m':point.tolist(),'raw_pixel_uv':uv.tolist(),
            'upright_pixel_xy':xy.tolist(),'metric_point_source':'explicit_fresh_target_recovery_'+phase})
    draw.line(pixels,fill='cyan',width=3)
    for i,xy in enumerate(pixels):
        draw.ellipse((xy[0]-4,xy[1]-4,xy[0]+4,xy[1]+4),outline='orange',width=2)
        draw.text((xy[0]+7,xy[1]),str(i),fill='orange')
    draw.text((12,12),'RECOVERY ADAPTER ONLY / NOT NEW MODEL OUTPUT / NOT EXECUTED',fill='cyan')
    output=args.run_dir/'recovery_candidate.json'
    output.write_text(json.dumps(candidate,indent=2)+'\n')
    image.save(args.run_dir/'recovery_candidate.png')
    print(json.dumps({'candidate':str(output),'image':str(args.run_dir/'recovery_candidate.png'),
                      'fixed_fresh_cap_mean_m':cap.tolist(),'waypoints':[x.tolist() for x in points]}))


if __name__=='__main__':
    main()
