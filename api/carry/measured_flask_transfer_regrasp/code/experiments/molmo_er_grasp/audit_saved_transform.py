"""Audit accepted transform, axial jaw math and cap-height sensitivity offline.

Created 2026-10-12 after run07 empty close. Reads saved observations, actual
execution/pregrasp reports and current registry JSON; no hub imports, camera,
robot APIs or source changes. Height scenarios are sensitivity calculations,
not measured cap heights and never a suggested movement or correction.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from lift_route import intersect_height, project, height_above_table


def read(path):return json.loads(path.read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--step-report',type=Path,required=True)
    p.add_argument('--pregrasp-report',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();obs_path=args.run_dir/'observation.json';obs=read(obs_path)
    calibration_path=args.hub_root/'registry/calibration'/f"{obs['camera']}.json"
    profile_path=args.hub_root/'arms'/f"{obs['arm']}.json"
    calibration=read(calibration_path);profile=read(profile_path)
    step=read(args.step_report);pre=read(args.pregrasp_report)
    T=np.asarray(calibration['T_robot_camera']);R=T[:3,:3];origin=T[:3,3]
    savedR=np.asarray(obs['camera_to_robot_rotation']);savedOrigin=np.asarray(obs['camera_origin_robot_m'])
    up=np.asarray(profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
    inv=np.linalg.inv(R);plane=obs['table_camera'];normal=np.asarray(plane['normal']);offset=plane['offset_m']
    frame=np.load(args.run_dir/'frame_1.npz');K=frame['intrinsics'];uv=np.mean([r['target_uv_raw'] for r in obs['target_observations']],axis=0)
    h=obs['height_hypothesis_m'];cam=intersect_height(uv,K,normal,offset,R.T@up,h);robot=R@cam+origin
    cam_exact=intersect_height(uv,K,normal,offset,inv@up,h)
    jaw=np.asarray(pre['jaw_robot_m']);desired=np.asarray(pre['intended_jaw_goal']['robot_m'])
    closing=np.asarray(pre['closing_axis_robot']);axis=np.asarray(step['tool_axis']);axis/=np.linalg.norm(axis)
    actual_axis=np.asarray(step['jaw_after']['tool_axis']);actual_axis/=np.linalg.norm(actual_axis)
    ee_goal=np.asarray(step['ee_goal_m']);jaw_offset=np.asarray(profile['tool']['jaw_point_link6_m'])
    one_up=R@intersect_height(uv,K,normal,offset,R.T@up,h+.001)+origin
    derivative=(one_up-robot)/.001;vertical=float(derivative@up);lateral=derivative-up*vertical
    true_plane_normal=inv.T@normal;true_plane_normal/=np.linalg.norm(true_plane_normal)
    rows=[]
    for height in [0.,.005,.010,.015,.020,.025,.030]:
        point=R@intersect_height(uv,K,normal,offset,R.T@up,height)+origin
        delta=point-robot
        rows.append({'hypothetical_height_m':height,'delta_from_15mm_basis_robot_m':delta.tolist(),
            'true_up_delta_m':float(delta@up),'lateral_delta_m':float(np.linalg.norm(delta-up*(delta@up))),
            'along_measured_closing_axis_m':float(delta@closing),'along_rounded_measured_tool_axis_m':float(delta@actual_axis)})
    report={'hardware_actions':False,'capture_actions':False,
        'sources':{str(path.resolve()):sha(path) for path in [obs_path,calibration_path,profile_path,args.step_report,args.pregrasp_report]},
        'transform':{'accepted':calibration['accepted'],'frame':calibration['frame'],
            'current_matches_saved_rotation_max_abs':float(np.max(abs(R-savedR))),
            'current_matches_saved_origin_max_abs_m':float(np.max(abs(origin-savedOrigin))),
            'determinant':float(np.linalg.det(R)),'singular_values':np.linalg.svd(R)[1].tolist(),
            'orthonormality_frobenius':float(np.linalg.norm(R.T@R-np.eye(3))),
            'transpose_vs_inverse_target_lift_difference_m':float(np.linalg.norm(R@(cam-cam_exact))),
            'transpose_vs_inverse_jaw_backprojection_difference_m':float(np.linalg.norm((R.T-inv)@(jaw-origin))),
            'transpose_vs_inverse_jaw_pixel_difference_px':float(np.linalg.norm(project(R.T@(jaw-origin),K)-project(inv@(jaw-origin),K))),
            'note':'Current registered transform is inspected as stored; 6-decimal rotation rounding can produce tiny nonorthogonality.'},
        'jaw_offset':{'runtime_link6_offset_m':jaw_offset.tolist(),
            'axial_offset_required_by_executor':bool(np.linalg.norm(jaw_offset[:2])<1e-9),
            'ee_goal_plus_requested_axis_offset_error_to_desired_jaw_m':float(np.linalg.norm(ee_goal+axis*jaw_offset[2]-desired)),
            'current_runtime_profile_matches_saved_tool':profile['tool']==obs['profile']['tool'],
            'measured_jaw_to_prior_desired_target_m':float(np.linalg.norm(jaw-desired)),
            'pregrasp_found_current_cap_in_both_frames':pre['visible_cap_in_both_frames'],
            'note':'FK-derived jaw offset and historical assumed-height target agree algebraically; this is not independently measured finger-pad/cap alignment.'},
        'height_sensitivity':{'baseline_height_m':h,'mean_target_raw_uv':uv.tolist(),
            'robot_derivative_m_per_m_height':derivative.tolist(),'vertical_gain':vertical,
            'lateral_mm_per_1mm_height':float(np.linalg.norm(lateral)),
            'closing_axis_mm_per_1mm_height':float(derivative@closing),
            'tool_axis_mm_per_1mm_height':float(derivative@actual_axis),
            'ray_elevation_above_support_deg':float(np.degrees(np.arcsin(abs((R@cam/np.linalg.norm(R@cam))@true_plane_normal)))),
            'scenarios_not_measurements':rows,
            'actual_jaw_height_under_saved_plane_m':height_above_table(inv@(jaw-origin),normal,offset,inv@up),
            'reported_tip_height_under_saved_plane_m':height_above_table(inv@(np.asarray(step['jaw_after']['jaw_tip_m'])-origin),normal,offset,inv@up)},
        'remaining_uncertainty':['15 mm is an unmeasured cap-centre prior; two-frame agreement does not verify it.',
            'Registry calibration held-out error and CAD projection metrics do not certify present local 3D jaw-to-cap accuracy.',
            'Current cap is not segmented in either pregrasp frame; no fresh cap-to-jaw numerical error is available.',
            'This audit does not identify actual miss direction or authorize a height/position correction.'],
        'source_evidence':[{'path':'hub/vision.py','line':384,'finding':'Applies registered homogeneous T directly, requires accepted calibration.'},
            {'path':'hub/calibrate.py','line':94,'finding':'Kabsch rigid rotation; no affine scale fit.'},
            {'path':'hub/calibrate.py','line':344,'finding':'Gravity-constrained refinement also Kabsch rotation; later correction is translation.'},
            {'path':'hub/clearance.py','line':69,'finding':'Tool mount rotates around link6 z; axial jaw offset unaffected.'},
            {'path':'hub/clearance.py','line':87,'finding':'Jaw/target conversion uses site-origin + link6 rotation times jaw offset.'},
            {'path':'experiments/molmo_er_grasp/execute_route.py','line':184,'finding':'Explicit axis goal subtracts axial runtime jaw offset from desired jaw.'}]}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'output':str(args.output),'transform':report['transform'],'jaw_offset':report['jaw_offset'],
        'height_sensitivity':{k:v for k,v in report['height_sensitivity'].items() if k!='scenarios_not_measurements'}},indent=2))


if __name__=='__main__':main()
