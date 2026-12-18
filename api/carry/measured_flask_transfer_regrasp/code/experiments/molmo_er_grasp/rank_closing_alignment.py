"""Rank sign-equivalent closing directions without pretending roll is driven.

Last checked 2026-10-12. Pure --probe ranking or optional --run-dir public pose
search with a frozen, accepted-calibration observation and unchanged live q.
The search keeps the measured cap goal plus explicit true-up jaw offset, varies
only public tool_axis, and separates alignment from tilt and table geometry.
No capture, lease acquisition, motion, joint commands or path checks. Bounded
search failure is not proof that every public pointing direction is impossible.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation


def alignment(closing, desired, up):
    """Closing jaws are an unoriented line; +axis and -axis are equivalent."""
    closing, desired, up = [np.array(v, float, copy=True) for v in (closing, desired, up)]
    if any(v.shape != (3,) or not np.isfinite(v).all() or np.linalg.norm(v) < 1e-10 for v in (closing, desired, up)):
        raise ValueError('Alignment needs three finite nonzero 3-vectors')
    closing /= np.linalg.norm(closing); up /= np.linalg.norm(up)
    desired = desired-up*(desired@up)
    if np.linalg.norm(desired) < 1e-8: raise ValueError('Desired direction has no support-plane component')
    desired /= np.linalg.norm(desired)
    planar = closing-up*(closing@up)
    angle = None if np.linalg.norm(planar) < 1e-8 else float(np.degrees(np.arccos(np.clip(abs(planar@desired)/np.linalg.norm(planar), 0, 1))))
    return {'support_plane_alignment_deg': angle,
            'full_3d_alignment_deg': float(np.degrees(np.arccos(np.clip(abs(closing@desired), 0, 1)))),
            'closing_axis_tilt_from_support_deg': float(np.degrees(np.arcsin(np.clip(abs(closing@up), 0, 1)))),
            'desired_closing_direction_robot': desired.tolist()}


def rank(probe, desired):
    ranked = []
    for row in probe['candidates']:
        geo = row['nominal_command_geometry']
        item = {'index': row['index'], 'pose_valid': row['pose']['valid'],
                'pose_reasons': row['pose']['reasons'], 'tool_axis': row['requested_tool_axis'],
                'jaw_offset_m': row['jaw_true_up_offset_from_fixed_cap_m'],
                **alignment(geo['closing_axis_robot'], desired, probe['up_robot_m']),
                'minimum_finger_height_m': geo['minimum_finger_height_above_table_m'],
                'minimum_housing_height_m': geo.get('minimum_housing_height_above_table_m'),
                'minimum_full_tool_height_m': geo.get('minimum_full_tool_height_above_table_m'),
                'cap_gap_fit_with_pair_scatter': geo['inside_gap_after_repeatability_allowance'],
                'cap_axial_center_proxy_fit': geo['cap_centre_inside_inferred_pad_span_with_repeatability'],
                'jaw_target_error_m_each_frame': geo['jaw_target_error_m_each_frame']}
        ranked.append(item)
    ranked.sort(key=lambda r:(not r['pose_valid'], r['support_plane_alignment_deg'] if r['support_plane_alignment_deg'] is not None else 180,
                             r['full_3d_alignment_deg']))
    return ranked


def search(args, desired):
    from assess_pregrasp import assess_geometry, pad_span_geometry
    from endpoint_probe import relative_heights
    from validate_pose import plan_pose
    sys.path.insert(0, str(args.hub_root))
    from hub import clearance, vision
    from hub.motion import Arm
    source = args.run_dir/'observation.json'; obs = json.loads(source.read_text())
    arm = Arm(obs['arm']); start = arm.q().copy()
    if np.max(np.abs(start-np.asarray(obs['after']['q_rad']))) > .0015:
        raise ValueError('Observation pose is stale; no saved-q replay')
    basis = vision.to_robot(obs['camera'], np.vstack([np.zeros(3),np.eye(3)]))
    camera_r, camera_t = (basis[1:]-basis[0]).T, basis[0]
    if not np.allclose(camera_r,obs['camera_to_robot_rotation'],atol=1e-6,rtol=0) or not np.allclose(camera_t,obs['camera_origin_robot_m'],atol=1e-6,rtol=0):
        raise ValueError('Calibration changed since observation')
    up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
    wanted=np.asarray(alignment([1,0,0],desired,up)['desired_closing_direction_robot'])
    tangent=np.cross(up,wanted)
    targets=np.asarray([r['target_robot_m'] for r in obs['target_observations']])
    jaw=targets.mean(axis=0)+args.jaw_offset_mm/1000*up
    offset=np.asarray(arm.profile['tool']['jaw_point_link6_m']);tip=np.asarray(arm.profile['tool']['jaw_tip_link6_m'])
    if np.linalg.norm(offset[:2])>1e-9: raise ValueError('Nonaxial jaw offset is unsupported')
    ratio=arm.gripper();housing,fingers=clearance.tool_parts(ratio)
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    r6,flange=clearance.link6_pose(arm)
    current=r6[:,2]
    report={'kind':'public_tool_axis_coupled_alignment_search','motion_commanded':False,
            'independent_roll_available':False,'source':str(source.resolve()),
            'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'before':arm.state(),'exact_start_q_rad':start.tolist(),'opening_ratio':ratio,
            'up_robot_m':up.tolist(),'desired_jaw_robot_m':jaw.tolist(),'candidates':[],
            'limits':['Alignment, closing-axis tilt and table geometry are separate; no blanket 2-degree or contact veto.',
                      'Axes are sampled through public plan_pose with fixed joint 6; no independent roll.',
                      'No path verdict; axial pad span, cap diameter and cap height remain explicit proxies.']}

    def evaluate(axis,label):
        if np.max(np.abs(arm.q()-start))>.0015: raise RuntimeError('Live pose changed during probe')
        axis=np.asarray(axis,float);axis/=np.linalg.norm(axis)
        pose=plan_pose(arm,jaw-axis*offset[2],axis)
        arm.ik.update_configuration(pose['nominal_terminal_q']); endpoint=arm.ik.forward_kinematics()
        rotation=np.asarray(endpoint.rotation().as_matrix())@fixed@mount;position=np.asarray(endpoint.translation())
        predicted_jaw=position+rotation@offset
        geometry=assess_geometry(targets,predicted_jaw,rotation,up,ratio,clearance.FINGER_TRAVEL_M)
        geometry.update(pad_span_geometry(targets,predicted_jaw,rotation,offset,tip))
        heights=[]
        for name,vertices in [('finger',fingers),('housing',housing)]:
            value=float(relative_heights(vertices@rotation.T+position,camera_r,camera_t,
                np.asarray(obs['table_camera']['normal']),obs['table_camera']['offset_m'],up).min())
            geometry[f'minimum_{name}_height_above_table_m']=value;heights.append(value)
        geometry['minimum_full_tool_height_above_table_m']=min(heights)
        arm.ik.update_configuration(start)
        report['candidates'].append({'index':len(report['candidates']),'label':label,
            'requested_tool_axis':axis.tolist(),'jaw_true_up_offset_from_fixed_cap_m':args.jaw_offset_mm/1000,
            'hover_above_cap_m':0,'pose':pose,'nominal_command_geometry':geometry})

    try:
        evaluate(current,'current');evaluate(-up,'down')
        for tilt in (10,25,45,65,85):
            for azimuth in range(0,360,45):
                axis=-up*np.cos(np.radians(tilt))+np.sin(np.radians(tilt))*(wanted*np.cos(np.radians(azimuth))+tangent*np.sin(np.radians(azimuth)))
                evaluate(axis,f'tilt_{tilt}_azimuth_{azimuth}')
        # Two promising public directions; local +/-5-degree pointing changes only.
        seeds=[r for r in rank(report,desired) if r['pose_valid']][:2]
        for seed in seeds:
            axis=np.asarray(seed['tool_axis']);a1=np.cross(axis,up)
            if np.linalg.norm(a1)<1e-8:a1=wanted
            a1/=np.linalg.norm(a1);a2=np.cross(axis,a1)
            for around in (a1,-a1,a2,-a2):
                evaluate(Rotation.from_rotvec(around*np.radians(5)).apply(axis),f'local5_from_{seed["index"]}')
    except Exception as exc:report['error']=f'{type(exc).__name__}: {exc}'
    finally:
        arm.ik.update_configuration(start);report['after']=arm.state()
        report['stationary']=bool(np.max(np.abs(arm.q()-start))<=.0015)
        report['finished_unix_s']=time.time()
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--probe',type=Path);group.add_argument('--run-dir',type=Path)
    p.add_argument('--direction',type=Path,required=True,help='JSON with closing_direction_robot and provenance')
    p.add_argument('--hub-root',type=Path)
    p.add_argument('--jaw-offset-mm',type=float)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.run_dir and (a.hub_root is None or a.jaw_offset_mm is None or not np.isfinite(a.jaw_offset_mm)):
        p.error('Live read-only search requires --hub-root and explicit finite --jaw-offset-mm')
    direction=json.loads(a.direction.read_text());desired=direction['closing_direction_robot']
    probe=json.loads(a.probe.read_text()) if a.probe else search(a,desired)
    result={'direction_source':str(a.direction.resolve()),'direction_evidence':direction,
            'probe':probe,'ranked':rank(probe,desired)}
    result['within_10deg_planar_valid_indices']=[r['index'] for r in result['ranked'] if r['pose_valid'] and r['support_plane_alignment_deg'] is not None and r['support_plane_alignment_deg']<=10]
    result['within_10deg_full3d_valid_indices']=[r['index'] for r in result['ranked'] if r['pose_valid'] and r['full_3d_alignment_deg']<=10]
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'output':str(a.output),'error':probe.get('error'),'stationary':probe.get('stationary'),
        'within_10deg_planar_valid_indices':result['within_10deg_planar_valid_indices'],
        'within_10deg_full3d_valid_indices':result['within_10deg_full3d_valid_indices'],'shortlist':result['ranked'][:5]},indent=2))


if __name__=='__main__':main()
