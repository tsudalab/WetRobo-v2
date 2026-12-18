"""Read-only small tool-direction search for one fixed saved jaw waypoint.

Last checked 2026-10-12. Searches 5/10/20 degree tilts about requested and
measured tool axes, with optional +/-10 degree azimuth around runtime true-up.
Candidates are sorted by angular distance from the requested direction; the
first passing exact plan_pose + declared 8 mm approach tolerance is selected.
Live state must match a named saved report throughout. No moves, joint commands,
path checks, camera captures, or implicit endpoint changes are performed.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation
from execute_route import task_pose_acceptance
from validate_pose import plan_pose
from lift_route import sha
from resume_validation import canonical_axis


def angle(a,b):
    return float(np.degrees(np.arccos(np.clip(np.dot(a,b),-1,1))))


def direction_candidates(requested,current,up):
    result=[]
    for source,base in [('requested',requested),('measured',current)]:
        tilt_axis=np.cross(base,up)
        if np.linalg.norm(tilt_axis)<1e-9:
            raise ValueError('Parallel direction requires an explicit tilt plane')
        tilt_axis/=np.linalg.norm(tilt_axis)
        for tilt in (0.,5.,-5.,10.,-10.,20.,-20.):
            tilted=Rotation.from_rotvec(tilt_axis*np.radians(tilt)).apply(base)
            for yaw in (0.,-10.,10.):
                direction=canonical_axis(Rotation.from_rotvec(up*np.radians(yaw)).apply(tilted))
                if any(np.allclose(direction,r['tool_axis'],atol=1e-9,rtol=0) for r in result):
                    continue
                result.append({'source':source,'tilt_away_from_down_deg':tilt,'yaw_about_up_deg':yaw,
                               'tool_axis':direction.tolist(),'deviation_from_requested_deg':angle(direction,requested),
                               'deviation_from_measured_deg':angle(direction,current)})
    return sorted(result,key=lambda r:(r['deviation_from_requested_deg'],r['deviation_from_measured_deg']))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--state-report',type=Path,required=True)
    p.add_argument('--step',type=int,required=True)
    p.add_argument('--axis',type=float,nargs=3,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.hub_root))
    from hub.motion import Arm
    from hub import clearance
    obs_path=args.run_dir/'observation.json'
    obs=json.loads(obs_path.read_text())
    candidate=json.loads(args.candidate.read_text())
    state_report=json.loads(args.state_report.read_text())
    if candidate['observation_sha256']!=sha(obs_path):
        raise ValueError('Candidate observation provenance differs')
    waypoint=candidate['waypoints'][args.step]
    if waypoint['model_waypoint']['phase']!='approach':
        raise ValueError('This bounded search applies only to approach phases')
    expected=state_report['after']
    arm=Arm(obs['arm'])
    start=np.asarray(arm.q(),float).copy()
    if expected['arm']!=obs['arm'] or np.max(abs(start-np.asarray(expected['q_rad'])))>.0015:
        raise ValueError('Live state does not match named saved state report')
    requested=canonical_axis(args.axis)
    up=canonical_axis(arm.profile['frame']['vertical_m'])
    r6,_=clearance.link6_pose(arm)
    current=canonical_axis(r6[:,2])
    offset=np.asarray(arm.profile['tool']['jaw_point_link6_m'],float)
    if np.linalg.norm(offset[:2])>1e-9:
        raise ValueError('Nonaxial jaw reference requires a full orientation adapter')
    jaw=np.asarray(waypoint['robot_jaw_xyz_m'],float)
    candidates=direction_candidates(requested,current,up)
    report={'kind':'read_only_fixed_waypoint_axis_search','motion_commanded':False,'camera_captured':False,
            'path_checked':False,'candidate_sha256':sha(args.candidate),'state_report_sha256':sha(args.state_report),
            'observation_sha256':sha(obs_path),'created_unix_s':time.time(),'step':args.step,
            'fixed_jaw_robot_m':jaw.tolist(),'before':arm.state(),'runtime_up':up.tolist(),
            'requested_axis':requested.tolist(),'measured_axis':current.tolist(),
            'candidate_count':len(candidates),'evaluated':[],'selected':None}
    try:
        for row in candidates:
            if np.max(abs(np.asarray(arm.q())-start))>.0015:
                raise RuntimeError('Live state changed during read-only search')
            axis=np.asarray(row['tool_axis'])
            goal=jaw-axis*offset[2]
            pose=plan_pose(arm,goal,axis)
            acceptance=task_pose_acceptance(pose,'approach',float(np.linalg.norm(offset)),.008)
            evaluated={**row,'ee_goal_m':goal.tolist(),'pose':pose,'task_acceptance':acceptance}
            report['evaluated'].append(evaluated)
            print(json.dumps({'index':len(report['evaluated'])-1,'axis':row['tool_axis'],
                'deviation_deg':row['deviation_from_requested_deg'],'ok':acceptance['ok'],'reasons':pose['reasons']}),flush=True)
            if acceptance['ok']:
                report['selected']=evaluated
                report['selection']='Smallest requested-axis deviation among enumerated candidates (ordered search stops at first accepted pose)'
                break
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        report['after']=arm.state()
        report['state_unchanged']=bool(np.max(abs(np.asarray(report['after']['q_rad'])-start))<=.0015)
        if not report['state_unchanged']:
            report['selected']=None
            report['error']='Live state changed; no selection is current'
        args.output.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'output':str(args.output),'selected_axis':report['selected']['tool_axis'] if report['selected'] else None,
                     'state_unchanged':report['state_unchanged']}),flush=True)


if __name__=='__main__':main()
