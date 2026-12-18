"""Rank horizontal carry directions using an archived refined payload/cloud.

Created 2026-10-13. Read-only runtime IK plus approximate rigid-translation
ranking. Frozen cloud, old reviewed silhouette, and constant wrist orientation
are NOT fresh motion authorization. A full fresh native articulated/tool/payload
audit remains required, even for a direction with a favorable ranking.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.spatial import ConvexHull


def clearance(vertices, cloud):
    hull = ConvexHull(vertices)
    gap = np.maximum(0,np.max(cloud@hull.equations[:,:3].T+hull.equations[:,3],axis=1))
    gap = np.maximum(gap,np.linalg.norm(cloud-np.clip(cloud,vertices.min(axis=0),vertices.max(axis=0)),axis=1))
    index = int(np.argmin(gap))
    return float(gap[index]),index


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root',type=Path,required=True)
    parser.add_argument('--arm',required=True)
    parser.add_argument('--arrays',type=Path,required=True)
    parser.add_argument('--refinement',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    sys.path.insert(0,str(args.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub.clearance import jaw_point
    from validate_pose import plan_pose,_pose
    arm=Arm(args.arm,token='')
    before=arm.state()
    q=arm.q()
    archive=dict(np.load(args.arrays))
    refinement=json.loads(args.refinement.read_text())
    if np.max(abs(q-archive['q'][0]))>.0015:
        raise ValueError('Current arm no longer matches archived payload attachment pose')
    vertices=np.array(refinement['refined_vertices_local_m'])
    origin,rotation=_pose(arm,q)
    local_cloud=(archive['cloud']-origin)@rotation
    initial,index=clearance(vertices,local_cloud)
    jaw=jaw_point(arm)
    jaw_world=np.array(jaw['jaw_point_m'])
    nearest_jaw_index=int(np.argmin(np.linalg.norm(archive['cloud']-jaw_world,axis=1)))
    up=np.array(arm.profile['frame']['vertical_m'],dtype=float);up/=np.linalg.norm(up)
    seed=np.eye(3)[np.argmin(abs(up))]
    x=seed-up*(seed@up);x/=np.linalg.norm(x)
    y=np.cross(up,x)
    ee=arm.ee();axis=arm.tool_axis()
    rows=[]
    for angle in range(0,360,45):
        direction=x*np.cos(np.radians(angle))+y*np.sin(np.radians(angle))
        delta=.05*direction
        # Constant attached rotation is an approximation for ranking only.
        samples=[clearance(vertices,local_cloud-t*delta@rotation)[0] for t in np.linspace(0,1,11)]
        plan=plan_pose(arm,ee+delta,axis)
        rows.append({'angle_deg':angle,'direction':direction.tolist(),
            'requested_delta_m':delta.tolist(),'fixed_rotation_gap_samples_m':samples,
            'approximate_minimum_clearance_m':min(samples),
            'approximate_terminal_clearance_m':samples[-1],
            'approximate_nondecreasing':bool(np.min(np.diff(samples))>=-1e-6),
            'pose_plan':plan})
    rows.sort(key=lambda row:(row['pose_plan']['valid'],
                             row['approximate_minimum_clearance_m'],
                             row['approximate_terminal_clearance_m']),reverse=True)
    result={'hardware_actions':False,'live_motion_authority':False,'created_unix_s':time.time(),
        'before':before,'after':arm.state(),'frozen_cloud_arrays':str(args.arrays.resolve()),
        'refinement_path':str(args.refinement.resolve()),'initial_clearance_m':initial,
        'initial_nearest_cloud_index':index,
        'initial_nearest_obstacle_robot_m':archive['cloud'][index].tolist(),
        'current_jaw':jaw,
        'jaw_to_initial_payload_blocker_m':float(np.linalg.norm(archive['cloud'][index]-jaw_world)),
        'jaw_to_nearest_retained_cloud_m':float(np.linalg.norm(archive['cloud'][nearest_jaw_index]-jaw_world)),
        'jaw_nearest_retained_cloud_index':nearest_jaw_index,
        'initial_passes_20mm_without_sampling_allowance':initial>=.02,
        'candidates':rows,
        'limitations':['Archived cloud and reviewed silhouette are stale.',
            'Only rigid translation ranked; actual wrist rotation changes payload shape.',
            'Native 20 mm margin, sampling allowance and all cloud points remain required.',
            'No direction is authorized by this result.']}
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='candidates'}))
    print(json.dumps([{'direction':r['direction'],'ik_valid':r['pose_plan']['valid'],
        'min_gap_m':r['approximate_minimum_clearance_m'],'end_gap_m':r['approximate_terminal_clearance_m'],
        'nondecreasing':r['approximate_nondecreasing']} for r in rows]))


if __name__=='__main__':
    main()
