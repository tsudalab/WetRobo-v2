#!/usr/bin/env python3
"""Explicit alternate condition: ER intermediates plus measured endpoint constraints.

Created 2026-10-11. Preserves all original model points in the audit, uses the
measured jaw for start and measured SAM ray plus assumed height for grasp, and
replaces illustrative lift by true vertical 50 mm. No hardware calls. The altered
endpoints are deterministic adapter constraints, never model predictions.
"""
import argparse
import copy
import json
from pathlib import Path

import numpy as np
from lift_route import convert, intersect_height, project, raw_to_upright, height_above_table


def anchored(original, obs, intrinsics, descent_lateral_tolerance_m=.008, append_measured_hover_anchor=False):
    report=copy.deepcopy(original)
    report['kind']='er_intermediate_proposals_measured_endpoint_constraints'
    report['condition']='ER intermediate proposals + measured endpoint constraints'
    report['original_unmodified_candidate']=copy.deepcopy(original)
    report['original_model_waypoints']=copy.deepcopy(original.get('model_route',{}).get('waypoints',[]))
    report['provided_anchor_overrides']=[]
    report['append_measured_hover_anchor']=bool(append_measured_hover_anchor)
    report['blocking_reasons']=[]
    report['dispatch_eligible']=False
    report['motion_candidate']=False
    if not original['waypoints']:
        report['status']='no_model_intermediates'
        return report
    R=np.asarray(obs['camera_to_robot_rotation'])
    inverse=np.linalg.inv(R)
    origin=np.asarray(obs['camera_origin_robot_m'])
    up=np.asarray(obs['profile']['frame']['vertical_m'],float)
    up/=np.linalg.norm(up)
    normal=np.asarray(obs['table_camera']['normal'])
    offset=float(obs['table_camera']['offset_m'])
    grasp_height=original['height_assumptions']['grasp_m']
    lift=original['height_assumptions']['hover_above_grasp_m']
    target_raw=np.asarray(obs['target_observations'][-1]['target_uv_raw'])
    grasp_camera=intersect_height(target_raw,intrinsics,normal,offset,inverse@up,grasp_height)
    grasp=R@grasp_camera+origin
    current=np.asarray(obs['jaw_robot_m'])
    substitutions={'start':current,'grasp':grasp,'lift':grasp+up*lift}
    sources={'start':'deterministic_measured_jaw_endpoint',
             'grasp':'deterministic_measured_SAM_target_ray_with_height_hypothesis',
             'lift':'deterministic_true_vertical_lift_from_measured_grasp'}
    frame=report['image_transform']
    upright_w,upright_h=frame['original_upright_size_wh']
    raw_w,raw_h=(upright_h,upright_w) if obs['display_rotation_cw']==90 else (upright_w,upright_h)
    for row in report['waypoints']:
        phase=row['model_waypoint']['phase']
        if phase=='approach':
            row['metric_point_source']='unchanged_ER_approach_pixel_on_adapter_height_plane'
            continue
        if phase not in substitutions:
            raise ValueError('Unexpected phase for anchored adapter')
        old_pixel=np.asarray(row['upright_pixel_xy'])
        xyz=substitutions[phase]
        camera=inverse@(xyz-origin)
        raw=project(camera,intrinsics)
        upright=raw_to_upright(raw,raw_w,raw_h,obs['display_rotation_cw'])
        report['provided_anchor_overrides'].append({'step':row['model_waypoint']['step'],'phase':phase,
            'original_model_waypoint':copy.deepcopy(row['model_waypoint']),
            'original_upright_pixel_xy':old_pixel.tolist(),'adapter_upright_pixel_xy':upright.tolist(),
            'pixel_delta_xy':(upright-old_pixel).tolist(),'pixel_delta_norm':float(np.linalg.norm(upright-old_pixel)),
            'original_metric_xyz_m':row['robot_jaw_xyz_m'],'adapter_metric_xyz_m':xyz.tolist(),
            'metric_delta_m':(xyz-np.asarray(row['robot_jaw_xyz_m'])).tolist(),
            'reason':sources[phase]})
        row.update(robot_jaw_xyz_m=xyz.tolist(),camera_xyz_m=camera.tolist(),raw_pixel_uv=raw.tolist(),
            upright_pixel_xy=upright.tolist(),metric_point_source=sources[phase],
            height_above_table_m=height_above_table(camera,normal,offset,inverse@up),
            reprojection_error_px=0.)
        row['original_model_pixel_xy']=row.pop('model_pixel_xy')
        if phase=='grasp':
            row.pop('grasp_inside_cap_mask_nearest_pixel',None)
    if append_measured_hover_anchor:
        xyz=grasp+up*lift
        camera=inverse@(xyz-origin)
        raw=project(camera,intrinsics)
        upright=raw_to_upright(raw,raw_w,raw_h,obs['display_rotation_cw'])
        index=next(i for i,r in enumerate(report['waypoints']) if r['model_waypoint']['phase']=='grasp')
        hover_row={'model_waypoint':{'step':'H','phase':'approach','not_model_prediction':True,
                    'compatibility_note':'Phase-only executor interface; this is an adapter-added point, not an ER waypoint.'},
            'original_model_waypoint':None,'metric_point_source':'adapter_measured_hover_anchor',
            'robot_jaw_xyz_m':xyz.tolist(),'camera_xyz_m':camera.tolist(),'raw_pixel_uv':raw.tolist(),
            'upright_pixel_xy':upright.tolist(),'height_above_table_m':grasp_height+lift,
            'reprojection_error_px':0.}
        report['waypoints'].insert(index,hover_row)
        report['provided_anchor_overrides'].append({'step':'H','phase':'approach','original_model_waypoint':None,
            'original_upright_pixel_xy':None,'adapter_upright_pixel_xy':upright.tolist(),
            'pixel_delta_xy':None,'pixel_delta_norm':None,'adapter_metric_xyz_m':xyz.tolist(),
            'reason':'OPT-IN insertion: adapter_measured_hover_anchor, no corresponding model point'})
    for i,row in enumerate(report['waypoints']):row['execution_step']=i
    segments=[]
    for a,b in zip(report['waypoints'],report['waypoints'][1:]):
        delta=np.asarray(b['robot_jaw_xyz_m'])-a['robot_jaw_xyz_m']
        vertical=float(delta@up)
        lateral=delta-up*vertical
        segments.append({'from_step':a['execution_step'],'to_step':b['execution_step'],
            'to_phase':b['model_waypoint']['phase'],'robot_delta_m':delta.tolist(),
            'vertical_delta_m':vertical,'lateral_delta_m':lateral.tolist(),
            'lateral_distance_m':float(np.linalg.norm(lateral)),'distance_m':float(np.linalg.norm(delta))})
    report['segments']=segments
    descent=next(s for s in segments if s['to_phase']=='grasp')
    intermediate=[r for r in report['waypoints'] if r['model_waypoint']['phase']=='approach']
    distances=[float(np.linalg.norm(np.asarray(r['robot_jaw_xyz_m'])-current)) for r in intermediate]
    finite=bool(np.isfinite([r['robot_jaw_xyz_m'] for r in report['waypoints']]).all())
    above_hover=all(r['height_above_table_m']>=grasp_height+lift-1e-8 for r in intermediate)
    report['adapter_checks']={'all_metric_points_finite':finite,
        'intermediate_distance_from_measured_start_m':distances,
        'last_approach_to_grasp_lateral_distance_m':descent['lateral_distance_m'],
        'descent_lateral_tolerance_m':descent_lateral_tolerance_m,
        'last_approach_allows_vertical_descent':descent['lateral_distance_m']<=descent_lateral_tolerance_m,
        'all_intermediates_at_or_above_hover':above_hover,
        'geometric_clearance_verified':False,'IK_verified':False}
    if original['additional_vertical_retreat_required']:
        report['blocking_reasons'].append('Current jaw is below the assumed approach hover height.')
    if not finite:
        report['blocking_reasons'].append('Non-finite metric candidate')
    if not above_hover:
        report['blocking_reasons'].append('An intermediate is below the declared grasp+hover plane')
    if descent['lateral_distance_m']>descent_lateral_tolerance_m:
        report['blocking_reasons'].append('Last unchanged ER approach is not vertically aligned over measured grasp; an explicitly planned hover alignment is required before descent.')
    report['motion_candidate']=not report['blocking_reasons']
    report['status']='anchored_candidate_requires_external_validation' if report['motion_candidate'] else 'anchored_candidate_blocked'
    report['lift_interpretation']='Adapter lift is exactly grasp + runtime vertical unit vector * hover_m; original model lift is discarded for motion and retained in original_model_waypoints.'
    report['max_reprojection_error_px']=max(r['reprojection_error_px'] for r in report['waypoints'])
    report['limitations']=['This is a NEW explicit adapter condition, not an unmodified model trajectory.',
        'Only approach pixels are preserved; start/grasp/lift endpoints are deterministic constraints.',
        'SAM plus a 15 mm height hypothesis is not measured transparent-object depth.',
        'Finite points and endpoint agreement do not establish collision clearance, IK, freshness or grasp success.',
        'Original model points and their discarded endpoint deltas remain archived.']
    if append_measured_hover_anchor:
        report['limitations'].append('H is an explicitly opted-in measured-target hover anchor added by the adapter after all ER approach points; it is not an ER proposal.')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--result',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--descent-lateral-tolerance-m',type=float,default=.008)
    p.add_argument('--append-measured-hover-anchor',action='store_true')
    args=p.parse_args()
    original=convert(args.run_dir,args.result,manifest_path=args.manifest)
    obs=json.loads((args.run_dir/'observation.json').read_text())
    with np.load(args.run_dir/'frame_1.npz',allow_pickle=False) as frame:
        intrinsics=frame['intrinsics']
    result=anchored(original,obs,intrinsics,args.descent_lateral_tolerance_m,args.append_measured_hover_anchor)
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'output':str(args.output),'motion_candidate':result['motion_candidate'],
        'checks':result.get('adapter_checks'),'blocking_reasons':result['blocking_reasons']}))


if __name__=='__main__':main()
