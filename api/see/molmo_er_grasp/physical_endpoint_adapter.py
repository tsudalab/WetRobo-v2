"""Apply an explicit measured-target endpoint offset to a preserved ER candidate.

Last checked 2026-10-12. The arithmetic mean of saved target_robot_m positions
retains their recorded height hypothesis; it is not new transparent-object depth.
Only grasp, adapter-added H, and lift change. ER approach records remain identical.
The selected saved endpoint probe supplies the tool axis and verifies the desired
jaw position. No robot, GPU, IK, clearance, freshness, or execution authorization.
"""
import argparse
import copy
import json
from pathlib import Path

import numpy as np
from lift_route import sha, project, raw_to_upright, height_above_table


def adapt(original, obs, intrinsics, probe, probe_path, probe_index, jaw_offset_m):
    if original['kind'] != 'er_intermediate_proposals_measured_endpoint_constraints':
        raise ValueError('Expected preserved anchored adapter candidate')
    if not original.get('append_measured_hover_anchor'):
        raise ValueError('The source must contain an explicitly added H')
    selected = next(c for c in probe['candidates'] if c['index'] == probe_index)
    targets = np.asarray([r['target_robot_m'] for r in obs['target_observations']], float)
    mean, last = targets.mean(axis=0), targets[-1]
    up = np.asarray(obs['profile']['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    axis = np.asarray(selected['requested_tool_axis'], float)
    if not np.isclose(np.linalg.norm(axis), 1., atol=1e-6):
        raise ValueError('Selected axis is not a unit vector')
    grasp = mean + jaw_offset_m * up
    hover_m = original['height_assumptions']['hover_above_grasp_m']
    if not np.allclose(mean, probe['target_mean_robot_m'], atol=1e-10, rtol=0):
        raise ValueError('Saved probe does not use the same mean target')
    if not np.allclose(grasp, selected['desired_jaw_robot_m'], atol=1e-10, rtol=0):
        raise ValueError('Selected probe jaw does not match the explicit physical offset')
    report = copy.deepcopy(original)
    report['kind'] = 'er_approaches_explicit_physical_endpoint_adapter'
    report['condition'] = 'Unchanged ER approach points + fixed mean target and explicit physical jaw offset'
    report['original_anchored_candidate'] = copy.deepcopy(original)
    report['physical_endpoint_adapter'] = {
        'probe_path': str(probe_path.resolve()), 'probe_sha256': sha(probe_path),
        'probe_index': probe_index, 'jaw_offset_true_up_m': jaw_offset_m,
        'mean_target_robot_m': mean.tolist(), 'last_frame_target_robot_m': last.tolist(),
        'last_frame_to_mean_delta_m': (mean-last).tolist(),
        'last_frame_to_mean_distance_m': float(np.linalg.norm(mean-last)),
        'mean_to_grasp_delta_m': (grasp-mean).tolist(),
        'selected_physical_tool_axis': axis.tolist(),
        'axis_is_requested_not_achieved': True,
        'source_height_hypothesis_m': obs['height_hypothesis_m'],
        'physical_motion_applied': False}
    report['requested_tool_axis'] = axis.tolist()
    report['physical_endpoint_overrides'] = []
    R = np.asarray(obs['camera_to_robot_rotation'])
    inverse = np.linalg.inv(R)
    origin = np.asarray(obs['camera_origin_robot_m'])
    normal, offset = np.asarray(obs['table_camera']['normal']), obs['table_camera']['offset_m']
    width, height = report['image_transform']['original_upright_size_wh']
    raw_width, raw_height = (height,width) if obs['display_rotation_cw']==90 else (width,height)
    for row in report['waypoints']:
        phase = row['model_waypoint']['phase']
        is_h = row.get('metric_point_source') == 'adapter_measured_hover_anchor'
        if phase not in ('grasp','lift') and not is_h:
            continue
        xyz = grasp if phase == 'grasp' else grasp + up * hover_m
        camera = inverse @ (xyz-origin)
        raw = project(camera,intrinsics)
        upright = raw_to_upright(raw,raw_width,raw_height,obs['display_rotation_cw'])
        report['physical_endpoint_overrides'].append({
            'step': row['model_waypoint']['step'], 'previous_metric_xyz_m': row['robot_jaw_xyz_m'],
            'adjusted_metric_xyz_m': xyz.tolist(),
            'metric_delta_m': (xyz-np.asarray(row['robot_jaw_xyz_m'])).tolist(),
            'previous_upright_pixel_xy': row['upright_pixel_xy'],
            'adjusted_upright_pixel_xy': upright.tolist(),
            'pixel_delta_xy': (upright-np.asarray(row['upright_pixel_xy'])).tolist()})
        row.update(robot_jaw_xyz_m=xyz.tolist(),camera_xyz_m=camera.tolist(),
                   raw_pixel_uv=raw.tolist(),upright_pixel_xy=upright.tolist(),
                   height_above_table_m=height_above_table(camera,normal,offset,inverse@up),
                   reprojection_error_px=0.,
                   metric_point_source=('adapter_measured_hover_anchor' if is_h else
                       'physical_mean_target_plus_explicit_up_offset' if phase=='grasp' else
                       'physical_true_vertical_lift_from_offset_grasp'))
    report['segments'] = []
    for a,b in zip(report['waypoints'],report['waypoints'][1:]):
        delta = np.asarray(b['robot_jaw_xyz_m'])-a['robot_jaw_xyz_m']
        vertical = float(delta@up)
        lateral = delta-up*vertical
        report['segments'].append({'from_step':a['execution_step'],'to_step':b['execution_step'],
            'to_phase':b['model_waypoint']['phase'],'robot_delta_m':delta.tolist(),
            'vertical_delta_m':vertical,'lateral_delta_m':lateral.tolist(),
            'lateral_distance_m':float(np.linalg.norm(lateral)),'distance_m':float(np.linalg.norm(delta))})
    grasp_row = next(r for r in report['waypoints'] if r['model_waypoint']['phase']=='grasp')
    report['height_assumptions']['grasp_m'] = grasp_row['height_above_table_m']
    report['height_assumptions']['method'] = 'Unchanged ER approach height planes; physical grasp=fixed mean target+explicit up offset; H/lift=physical grasp+hover_m true up'
    approach = [r for r in report['waypoints'] if r['model_waypoint']['phase']=='approach']
    report['adapter_checks']['intermediate_distance_from_measured_start_m'] = [
        float(np.linalg.norm(np.asarray(r['robot_jaw_xyz_m'])-obs['jaw_robot_m'])) for r in approach]
    report['adapter_checks']['all_intermediates_at_or_above_hover'] = all(
        r['height_above_table_m'] >= grasp_row['height_above_table_m'] + hover_m - 1e-8 for r in approach)
    report['adapter_checks']['last_approach_to_grasp_lateral_distance_m'] = next(
        s['lateral_distance_m'] for s in report['segments'] if s['to_phase']=='grasp')
    report['adapter_checks']['physical_pose_and_full_path_verified'] = False
    original_approach = [r for r in original['waypoints'] if r.get('metric_point_source')=='unchanged_ER_approach_pixel_on_adapter_height_plane']
    current_approach = [r for r in report['waypoints'] if r.get('metric_point_source')=='unchanged_ER_approach_pixel_on_adapter_height_plane']
    if current_approach != original_approach:
        raise ValueError('Original ER approach records were modified')
    report['status'] = 'physical_endpoint_candidate_requires_external_validation'
    report['dispatch_eligible'] = False
    report['hardware_actions'] = False
    report['limitations'].extend([
        'Physical grasp no longer has the unchanged model grasp pixel: target averaging and explicit jaw offset are separate adapter choices.',
        'ER approach heights are retained even when below the newly raised H plane; full checked paths remain required.',
        'The selected tool axis is a requested physical pose; it has not been achieved by this offline adapter.'])
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--probe',type=Path,required=True)
    p.add_argument('--probe-index',type=int,required=True)
    p.add_argument('--jaw-offset-m',type=float,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    obs_path=args.run_dir/'observation.json'
    obs=json.loads(obs_path.read_text())
    original=json.loads(args.candidate.read_text())
    probe=json.loads(args.probe.read_text())
    if original['observation_sha256']!=sha(obs_path) or probe['source_sha256']!=sha(obs_path):
        raise ValueError('Observation hash does not match both candidate and probe')
    with np.load(args.run_dir/'frame_1.npz',allow_pickle=False) as archive:
        result=adapt(original,obs,archive['intrinsics'],probe,args.probe,args.probe_index,args.jaw_offset_m)
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'output':str(args.output),'physical_endpoint_adapter':result['physical_endpoint_adapter'],
        'endpoints':[{'step':r['model_waypoint']['step'],'xyz_m':r['robot_jaw_xyz_m']} for r in result['waypoints'] if r['model_waypoint']['phase'] in ('grasp','lift') or r['model_waypoint']['step']=='H']}))


if __name__=='__main__':main()
