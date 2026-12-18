"""Reviewed cap-righting phases through existing hub APIs, 2026-12-02.

Reuse audit: carry/grasp Start here and find_api selected this existing unit,
triangulate_reviewed_point, and Arm.move_path. These lower APIs do the work.
multiview-snapshot is used by the caller through MCP snapshot_all after a phase,
because publication belongs to the hub and shell writes are workspace-only.
Targets, closing axes and object directions are current run inputs. No hub
configuration or calibration is changed. Image review establishes grasp/support.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

WORK = next(p for p in Path(__file__).resolve().parents if (p/'AREAS.json').exists())
sys.path.insert(0, str(WORK/'cap/cap_rotation'))

def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, default=lambda x: x.tolist())+'\n')

def measure(hub_root, arm, points, output):
    """Call shared triangulation for named current normalized RAW landmarks."""
    from triangulate_reviewed_point import triangulate_reviewed_point
    results={}
    for name, cameras in points.items():
        selections=output/f'{name}-selection.json'
        save(selections,dict(cameras={c:dict(point=p,review=name+' selected in both current images') for c,p in cameras.items()}))
        results[name]=triangulate_reviewed_point(hub_root=hub_root,arm=arm,
            selections=selections,output=output/name)
    return results

def rotation_for_grasp(down, closing, site_in_link6):
    """Align physical opening to unmounted link6 x, per measured run input."""
    z=np.asarray(down,float); z/=np.linalg.norm(z)
    x=np.asarray(closing,float); x-=z*np.dot(x,z); x/=np.linalg.norm(x)
    return np.column_stack((x,np.cross(z,x),z)) @ Rotation.from_euler('xyz',site_in_link6).as_matrix()

def run(config, phase, output, dry_run=False):
    """Execute one reviewed phase; caller pairs its receipt with MCP snapshot_all."""
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,config['hub_root'])
    if phase=='measure':
        result=measure(config['hub_root'],config['arm'],config['points'],output)
        save(output/'report.json',result);return result
    from hub.motion import Arm,SITE_IN_LINK6
    from hub.clearance import jaw_point
    robot=Arm(config['arm'],token=config['token'])
    up=-robot.down_axis();current=robot.state()
    result=dict(phase=phase,before=current,dry_run=dry_run,steps=[],next_review='MCP snapshot_all front and side')
    save(output/'report.json',result)
    try:
        if phase in ('home','park'):
            if not dry_run: result['steps'].append(robot.go_home() if phase=='home' else robot.park())
        else:
            q=robot.q();site=np.asarray(robot._fk_pose(q).rotation().as_matrix())
            if phase=='approach':
                cap=np.asarray(config['cap_m']);heading=np.asarray(config['body_direction']);heading-=up*np.dot(heading,up);heading/=np.linalg.norm(heading)
                rotation=rotation_for_grasp(-up,np.cross(heading,up)*config.get('closing_sign',1),SITE_IN_LINK6)
                jaw=cap+float(config.get('cap_inset_m',0))*heading
                flange=jaw+float(robot.profile['tool']['jaw_point_link6_m'][2])*up
                points=[flange+float(config['hover_m'])*up,flange]
                rotations=[rotation,rotation]
            elif phase=='close_lift':
                points=[robot.ee()+float(config['lift_m'])*up];rotations=[site]
            elif phase=='right':
                body=np.asarray(config['body_direction'],float);body/=np.linalg.norm(body)
                target=-up;cross=np.cross(body,target);angle=np.arctan2(np.linalg.norm(cross),np.dot(body,target))
                turn=Rotation.from_rotvec(cross/np.linalg.norm(cross)*angle).as_matrix()
                rotation=turn@site
                jaw=np.asarray(jaw_point(robot)['jaw_point_m'])
                destination=np.asarray(config.get('jaw_m',jaw))
                link6=rotation@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T
                points=[destination-link6@np.asarray(robot.profile['tool']['jaw_point_link6_m'])];rotations=[rotation]
            elif phase=='move':
                points=np.asarray(config['waypoints_m']);rotations=config.get('tool_rotations',[site]*len(points))
            elif phase=='release':
                points=[robot.ee()+float(config['retreat_m'])*up];rotations=[site]
            else: raise ValueError(phase)
            result['plan']=robot.plan_path(points,tool_rotations=rotations)
            save(output/'report.json',result)
            if not dry_run:
                if phase=='approach':result['steps'].append(dict(grip=robot.grip(config['open_ratio'],duration_s=1.)))
                if phase=='close_lift':result['steps'].append(dict(grip=robot.grip(0.,duration_s=1.,expect='object')))
                if phase=='release':result['steps'].append(dict(grip=robot.grip(config['open_ratio'],duration_s=1.)))
                save(output/'report.json',result)
                result['steps'].append(robot.move_path(points,tool_rotations=rotations,duration_s=config.get('duration_s',7.)))
        result['after']=robot.state();result['geometry']=jaw_point(robot)
    except Exception as exc:
        result['error']=str(exc);result['motion_report']=getattr(exc,'motion_report',None)
    finally:save(output/'report.json',result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True);p.add_argument('--phase',required=True)
    p.add_argument('--output',required=True);p.add_argument('--dry-run',action='store_true')
    a=p.parse_args();r=run(json.loads(Path(a.config).read_text()),a.phase,a.output,a.dry_run)
    if a.phase=='measure': print(json.dumps({k:{f:v.get(f) for f in ('point_robot_m','ray_distance_m','usable_candidate')} for k,v in r.items()},indent=2))
    else:
        print(json.dumps({k:v for k,v in r.items() if k not in ('plan','steps')},default=lambda x:x.tolist(),indent=2))
        if 'plan' in r:print(json.dumps(dict(valid=r['plan']['valid'],stages=[{k:s.get(k) for k in ('goal_m','position_residual_m','rotation_error_deg','q')} for s in r['plan']['stages']]),indent=2))
