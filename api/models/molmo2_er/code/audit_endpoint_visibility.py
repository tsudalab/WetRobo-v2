"""Offline CAD occlusion of saved cap pixels at candidate poses, 2026-10-12.

Reconstructs nominal q from endpoint_probe with offline IK/FK (no Arm/RPC), uses
the exact tool triangles at saved measured opening, and computes ray/triangle
depth at each cap-mask pixel. Cap surface is a declared height-plane proxy at
range endpoints, NOT a measured 3D cap or verified future visibility. Full arm,
calibration bias and actual inner-pad visibility are outside this audit.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation


def triangle_depth_at_pixels(triangles_camera, pixels, intrinsics):
    """Nearest camera z from triangle barycentrics with perspective correction."""
    triangles=np.asarray(triangles_camera,float).reshape(-1,3,3)
    triangles=triangles[np.all(triangles[:,:,2]>1e-6,axis=1)]
    pixels=np.asarray(pixels,float);fx,fy,cx,cy=intrinsics
    uv=triangles[:,:,:2]/triangles[:,:,2,None]*[fx,fy]+[cx,cy]
    keep=np.all(uv.max(axis=1)>=pixels.min(axis=0),axis=1)&np.all(uv.min(axis=1)<=pixels.max(axis=0),axis=1)
    triangles,uv=triangles[keep],uv[keep]
    depth=np.full(len(pixels),np.inf)
    for i in range(0,len(uv),128):
        q=uv[i:i+128];z=triangles[i:i+128,:,2]
        a,b,c=q[:,0],q[:,1],q[:,2]
        denominator=(b[:,1]-c[:,1])*(a[:,0]-c[:,0])+(c[:,0]-b[:,0])*(a[:,1]-c[:,1])
        good=np.abs(denominator)>1e-10
        if not good.any():continue
        a,b,c,z,denominator=a[good],b[good],c[good],z[good],denominator[good]
        px=pixels[None,:,0]-c[:,None,0];py=pixels[None,:,1]-c[:,None,1]
        wa=((b[:,1]-c[:,1])[:,None]*px+(c[:,0]-b[:,0])[:,None]*py)/denominator[:,None]
        wb=((c[:,1]-a[:,1])[:,None]*px+(a[:,0]-c[:,0])[:,None]*py)/denominator[:,None]
        wc=1-wa-wb;inside=(wa>=-1e-8)&(wb>=-1e-8)&(wc>=-1e-8)
        inverse_depth=wa/z[:,0,None]+wb/z[:,1,None]+wc/z[:,2,None]
        hit=np.full_like(inverse_depth,np.inf)
        np.divide(1,inverse_depth,out=hit,where=inside&(inverse_depth>0))
        depth=np.minimum(depth,hit.min(axis=0))
    return depth


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--probe',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    probe=json.loads(args.probe.read_text());source=Path(probe['source']);obs=json.loads(source.read_text())
    sys.path.insert(0,str(args.hub_root));sys.path.insert(0,obs['profile']['checkout'])
    from hub import clearance
    from robot.arm.ik_solver import SingleArmIK
    ik=SingleArmIK(str(Path(obs['profile']['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
                   joint_names=[f'left_arm_joint{i}' for i in range(1,7)],ee_frame='left_arm_ee')
    housing,fingers=clearance.tool_parts(probe['opening_ratio']);triangles=np.vstack([housing,fingers]).reshape(-1,3,3)
    camera_rotation=np.array(obs['camera_to_robot_rotation']);origin=np.array(obs['camera_origin_robot_m']);inverse=np.linalg.inv(camera_rotation)
    up=np.array(probe['up_robot_m']);normal=np.array(obs['table_camera']['normal']);offset=obs['table_camera']['offset_m']
    heights=sorted(set(probe.get('cap_height_envelope',{}).get('range_m',[])+[obs['height_hypothesis_m']]))
    frames=[dict(np.load(source.parent/f'frame_{i}.npz',allow_pickle=False)) for i in range(2)]
    output={'kind':'predicted_CAD_cap_occlusion_not_observed_visibility','robot_or_camera_calls':False,
            'probe':str(args.probe.resolve()),'candidates':[],
            'limits':['Only gripper tool triangles, not full arm; cap depth uses parallel height-plane hypotheses over the saved mask.',
                      'Visible cap pixels do not verify opposing inner-pad contact, or remove calibration/height/systematic uncertainty.']}
    args.output.mkdir(parents=True,exist_ok=True);seen=set();filters=probe['feasibility_filters']
    for row in probe['candidates']:
        geo=row['nominal_command_geometry']
        if row['hover_above_cap_m'] or not row['pose']['valid']:continue
        key=tuple(np.round(geo['tool_axis_robot'],6))+tuple(np.round(row['desired_jaw_robot_m'],6))
        if key in seen:continue
        seen.add(key)
        feasible=(geo['minimum_finger_height_above_table_m'] >= (filters['min_open_finger_height_mm'] or 0)/1000
            and (filters['max_closing_tilt_deg'] is None or geo['closing_axis_from_level_deg']<=filters['max_closing_tilt_deg'])
            and geo['cap_height_envelope_fit']['fits_with_declared_margin']
            and geo['inside_gap_after_repeatability_allowance'] and geo['cap_centre_inside_inferred_pad_span_with_repeatability'])
        ik.init(np.array(row['pose']['nominal_terminal_q']));pose=ik.forward_kinematics()
        r6=np.asarray(pose.rotation().as_matrix())@Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
        r6=r6@Rotation.from_euler('z',obs['profile']['tool']['mount_rotation_deg'],degrees=True).as_matrix()
        robot=triangles@r6.T+np.asarray(pose.translation());camera=(robot-origin)@inverse.T
        housing_camera=(housing@r6.T+np.asarray(pose.translation())-origin)@inverse.T
        denominator=float(normal@(inverse@up))
        minimum_housing=float(np.min((housing_camera@normal+offset)/denominator))
        minimum_full=float(min(minimum_housing,geo['minimum_finger_height_above_table_m']))
        reasons=[]
        if filters['max_closing_tilt_deg'] is not None and geo['closing_axis_from_level_deg']>filters['max_closing_tilt_deg']:reasons.append('closing_axis_tilt')
        if geo['minimum_finger_height_above_table_m']<(filters['min_open_finger_height_mm'] or 0)/1000:reasons.append('open_finger_height')
        if geo['cap_height_envelope_fit']['minimum_lateral_surface_margin_m']<filters['cap_envelope_margin_mm']/1000:reasons.append('height_envelope_lateral_margin')
        if geo['cap_height_envelope_fit']['minimum_axial_center_margin_m']<filters['cap_envelope_margin_mm']/1000:reasons.append('height_envelope_axial_center_margin')
        if not geo['inside_gap_after_repeatability_allowance']:reasons.append('nominal_gap_repeatability')
        if not geo['cap_centre_inside_inferred_pad_span_with_repeatability']:reasons.append('nominal_pad_span_repeatability')
        if minimum_housing<0:reasons.append('housing_below_table')
        result={'index':row['index'],'tool_axis':row['requested_tool_axis'],'jaw_offset_m':row['jaw_true_up_offset_from_fixed_cap_m'],
                'label':row['label'],'physical_rejection_reasons':reasons,
                'original_probe_filters_pass':feasible,'housing_above_support':minimum_housing>=0,
                'physical_filters_pass':feasible and minimum_housing>=0,'level_deg':geo['closing_axis_from_level_deg'],
                'minimum_finger_height_m':geo['minimum_finger_height_above_table_m'],
                'minimum_housing_height_m':minimum_housing,'minimum_full_tool_height_m':minimum_full,
                'gap_visibility':geo['gap_visibility'],'envelope_fit':geo['cap_height_envelope_fit'],'frames':[]}
        for index,frame in enumerate(frames):
            yy,xx=np.nonzero(frame['cap_mask']);pixels=np.c_[xx,yy];K=frame['intrinsics'];fx,fy,cx,cy=K
            tool_z=triangle_depth_at_pixels(camera,pixels,K)
            rays=np.c_[(xx-cx)/fx,(yy-cy)/fy,np.ones(len(xx))]
            record={'frame_index':index,'mask_pixels':len(xx),'height_cases':[]}
            for height in heights:
                d=offset-height*float(normal@(camera_rotation.T@up));cap_z=-d/(rays@normal)
                hidden=tool_z<cap_z
                record['height_cases'].append({'cap_height_m':height,'occluded_fraction':float(hidden.mean())})
            result['frames'].append(record)
            if result['physical_filters_pass'] and index==1:
                pic=frame['rgb'].copy();last=np.array([case['occluded_fraction'] for case in record['height_cases']])
                d=offset-obs['height_hypothesis_m']*float(normal@(camera_rotation.T@up));hidden=tool_z<(-d/(rays@normal))
                pic[yy,xx]=np.where(hidden[:,None],[255,50,50],[50,255,80])
                image=Image.fromarray(pic).rotate(-obs['display_rotation_cw'],expand=True)
                ImageDraw.Draw(image).text((12,12),f'PREDICTED candidate {row["index"]}; red CAD covers cap, green uncovered',fill='yellow',stroke_width=1,stroke_fill='black')
                image.save(args.output/f'candidate-{row["index"]}.png')
        result['worst_cap_occluded_fraction']=max(case['occluded_fraction'] for frame in result['frames'] for case in frame['height_cases'])
        output['candidates'].append(result)
    feasible=[row for row in output['candidates'] if row['physical_filters_pass']]
    feasible.sort(key=lambda row:(row['worst_cap_occluded_fraction'],-row['gap_visibility']['projected_gap_length_px']))
    output['visibility_ranked_feasible_indices']=[row['index'] for row in feasible]
    output['rejection_counts_among_unique_valid_poses']={reason:sum(reason in row['physical_rejection_reasons'] for row in output['candidates']) for reason in sorted({reason for row in output['candidates'] for reason in row['physical_rejection_reasons']})}
    near=sorted(output['candidates'],key=lambda row:(len(row['physical_rejection_reasons']),row['worst_cap_occluded_fraction'],-row['gap_visibility']['closing_axis_angle_to_view_ray_deg']))
    output['fewest_constraint_failures_then_visibility_indices']=[row['index'] for row in near[:8]]
    output['low_occlusion_but_not_necessarily_feasible_indices']=[row['index'] for row in sorted(output['candidates'],key=lambda row:row['worst_cap_occluded_fraction'])[:5]]
    (args.output/'report.json').write_text(json.dumps(output,indent=2)+'\n')
    summary={'feasible_indices':output['visibility_ranked_feasible_indices'],
        'rejection_counts_among_unique_valid_poses':output['rejection_counts_among_unique_valid_poses'],
        'shortlist_or_nearest_failures':[{'index':r['index'],'offset_mm':r['jaw_offset_m']*1000,'level_deg':r['level_deg'],
                      'lowest_mm':r['minimum_finger_height_m']*1000,'worst_occluded_fraction':r['worst_cap_occluded_fraction'],
                      'lowest_housing_mm':r['minimum_housing_height_m']*1000,
                      'lateral_envelope_margin_mm':r['envelope_fit']['minimum_lateral_surface_margin_m']*1000,
                      'axial_center_envelope_margin_mm':r['envelope_fit']['minimum_axial_center_margin_m']*1000,
                      'view_angle_deg':r['gap_visibility']['closing_axis_angle_to_view_ray_deg'],
                      'reasons':r['physical_rejection_reasons']} for r in (feasible or near[:6])]}
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
