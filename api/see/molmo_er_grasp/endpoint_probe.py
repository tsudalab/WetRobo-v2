"""Read-only saved-target/current-pose endpoint feasibility probe, 2026-10-12.

Independent deterministic adapter diagnostic, never an ER prediction. Requires
the arm still at the saved observation and unchanged accepted calibration. Tests
50 mm hover and saved cap-height grasp through exact public first-pass plan_pose.
If unchanged orientation cannot grasp, searches at most 35 extra directions.
With --search-clearance, evaluates 75 direction/0-6-12mm true-up jaw-offset
candidates plus four baseline and three compatible-hover poses (82 total).
Cap target rays/height remain fixed; offsets are explicit adapter goals. No camera capture,
path checks, registry edits, motion or joint commands. Predicted endpoint geometry
uses nominal compensated commands, not measured future response or collision proof.
Optional --cap-height-range-mm evaluates endpoint ray hypotheses without changing
the nominal target. Optional level/finger-height filters and cone expansion leave
the default search unchanged. Envelope pad-span is a center proxy, not measured
pad contact. A range is a declared hypothesis, never calibrated uncertainty.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation

from assess_pregrasp import assess_geometry, pad_span_geometry
from search_hover import direction_between
from validate_pose import plan_pose
from compare_saved_cap import fixed_plane_point


def cap_height_envelope(obs, intrinsics_each_frame, bounds_m):
    """Corners of a linear fixed-ray height interval; never mutate nominal obs."""
    low, high = np.asarray(bounds_m, float)
    if not np.isfinite([low, high]).all() or not 0 <= low < high:
        raise ValueError('Cap height range requires finite 0 <= low < high')
    points, labels = [], []
    for index, (row, intrinsics) in enumerate(zip(obs['target_observations'], intrinsics_each_frame)):
        for height in (low, high):
            hypothetical = dict(obs, height_hypothesis_m=float(height))
            points.append(fixed_plane_point(row['target_uv_raw'], intrinsics, hypothetical))
            labels.append({'frame_index': index, 'height_hypothesis_m': float(height)})
    if len(points) != 2*len(obs['target_observations']):
        raise ValueError('Each saved cap frame needs its own intrinsics')
    return np.asarray(points), labels


def envelope_fit(points, jaw, rotation, gap, cap_diameter, pad_half_span, reserve=0.):
    """Minimum lateral and inferred axial CENTER margins over ray corners."""
    local = (np.asarray(points)-jaw) @ rotation
    lateral = gap/2-cap_diameter/2-np.abs(local[:, 1])
    axial = pad_half_span-np.abs(local[:, 2])
    return {'local_tool_offsets_m': local.tolist(),
            'lateral_surface_margin_m_each_corner': lateral.tolist(),
            'axial_center_margin_m_each_corner': axial.tolist(),
            'minimum_lateral_surface_margin_m': float(lateral.min()),
            'minimum_axial_center_margin_m': float(axial.min()),
            'declared_extra_margin_m': float(reserve),
            'fits_with_declared_margin': bool(lateral.min() >= reserve and axial.min() >= reserve),
            'scope': 'Cap diameter prior plus inferred pad-center span. Corner cases span fixed-ray height interpolation; not full cap thickness/contact-patch containment or systematic calibration uncertainty.'}


def gap_visibility(jaw, rotation, gap, camera_rotation, camera_origin, intrinsics):
    """Geometric projected gap only; actual occlusion is unmeasured."""
    inverse = np.linalg.inv(camera_rotation)
    ray = inverse @ (jaw-camera_origin);ray /= np.linalg.norm(ray)
    closing = inverse @ rotation[:, 1];closing /= np.linalg.norm(closing)
    angle = float(np.degrees(np.arccos(np.clip(abs(ray @ closing), 0, 1))))
    ends = np.asarray([jaw-gap/2*rotation[:, 1], jaw+gap/2*rotation[:, 1]])
    camera = (ends-camera_origin) @ inverse.T
    fx, fy, cx, cy = intrinsics
    pixels = np.c_[camera[:, 0]/camera[:, 2]*fx+cx, camera[:, 1]/camera[:, 2]*fy+cy]
    return {'closing_axis_angle_to_view_ray_deg': angle,
            'projected_gap_endpoints_raw_px': pixels.tolist(),
            'projected_gap_length_px': float(np.linalg.norm(pixels[1]-pixels[0])),
            'both_gap_ends_in_front_of_camera': bool(np.all(camera[:, 2] > 0)),
            'note': 'Larger angle means less depth foreshortening; no image visibility or opposing-pad verification.'}


def relative_heights(points, camera_rotation, camera_origin, normal, offset, up):
    """Height along true up above the saved table plane, in metres."""
    inverse = np.linalg.inv(camera_rotation)
    cam = (np.asarray(points)-camera_origin) @ inverse.T
    denominator = float(normal @ (inverse @ up))
    if abs(denominator) < 1e-8:
        raise ValueError('Table normal is inconsistent with true vertical')
    return (cam @ normal+offset)/denominator


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--search-clearance', action='store_true',
                   help='At most 75 axis/jaw-offset candidates plus three compatible hover poses; no target reprojection')
    p.add_argument('--cap-height-range-mm', type=float, nargs=2, metavar=('LOW', 'HIGH'))
    p.add_argument('--cap-envelope-margin-mm', type=float, default=0.)
    p.add_argument('--max-closing-tilt-deg', type=float, help='Optional feasibility filter; e.g. 2')
    p.add_argument('--min-open-finger-height-mm', type=float, help='Optional feasibility filter; e.g. 2')
    p.add_argument('--widen-axis-cone-if-empty', action='store_true', help='Only after no feasible standard-grid grasp: add azimuths +/-60,+/-80 degrees (60 poses)')
    p.add_argument('--broad-axis-grid', action='store_true', help='With --search-clearance replace the original grid by 40 directions: 30/45/60/75/90 degrees from down, eight azimuths, three jaw offsets (120 poses)')
    args = p.parse_args()
    if args.cap_envelope_margin_mm < 0 or not np.isfinite(args.cap_envelope_margin_mm):
        p.error('Envelope margin must be finite and nonnegative')
    sys.path.insert(0, str(args.hub_root))
    from hub import clearance, vision
    from hub.motion import Arm
    source = args.run_dir/'observation.json'
    obs = json.loads(source.read_text())
    arm = Arm(obs['arm'])
    start = arm.q().copy()
    report = {'kind': 'explicit_adapter_endpoint_diagnostic_not_ER', 'motion_commanded': False,
              'source': str(source.resolve()), 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
              'created_unix_s': time.time(), 'before': arm.state(), 'candidates': []}
    try:
        if np.max(abs(start-np.asarray(obs['after']['q_rad']))) > .0015:
            raise RuntimeError('Arm changed since source observation; this saved target/pose pairing is stale')
        basis = vision.to_robot(obs['camera'], np.vstack([np.zeros(3), np.eye(3)]))
        camera_rotation, camera_origin = (basis[1:]-basis[0]).T, basis[0]
        if not np.allclose(camera_rotation, obs['camera_to_robot_rotation'], atol=1e-6, rtol=0) or not np.allclose(camera_origin, obs['camera_origin_robot_m'], atol=1e-6, rtol=0):
            raise RuntimeError('Calibration changed since source observation')
        up = np.asarray(arm.profile['frame']['vertical_m'], float)
        up /= np.linalg.norm(up)
        offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
        tip = np.asarray(arm.profile['tool']['jaw_tip_link6_m'], float)
        if np.linalg.norm(offset[:2]) > 1e-9:
            raise RuntimeError('Nonaxial jaw offset needs a complete predicted orientation conversion')
        ratio = float(arm.gripper())
        current_r6, origin = clearance.link6_pose(arm)
        axis = current_r6[:, 2]
        targets = np.asarray([item['target_robot_m'] for item in obs['target_observations']])
        target = targets.mean(axis=0)
        intrinsics = []
        for index in range(len(obs['target_observations'])):
            with np.load(args.run_dir/f'frame_{index}.npz', allow_pickle=False) as archived:
                intrinsics.append(archived['intrinsics'].copy())
        envelope = None
        if args.cap_height_range_mm is not None:
            envelope, corner_labels = cap_height_envelope(obs, intrinsics, np.asarray(args.cap_height_range_mm)/1000)
            report['cap_height_envelope'] = {'range_m': (np.asarray(args.cap_height_range_mm)/1000).tolist(),
                'corner_labels': corner_labels, 'points_robot_m': envelope.tolist(),
                'nominal_height_unchanged_m': obs['height_hypothesis_m'],
                'nominal_target_unchanged_m': target.tolist(),
                'note': 'Additional hypothetical ray intersections only; not a new current target, measurement or covariance.'}
        fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
        mount = Rotation.from_euler('z', arm.profile['tool']['mount_rotation_deg'], degrees=True).as_matrix()
        housing, fingers = clearance.tool_parts(ratio)
        fingers = np.unique(fingers if envelope is not None else fingers.round(3), axis=0)
        normal, plane_offset = np.asarray(obs['table_camera']['normal']), obs['table_camera']['offset_m']

        def geometry(r6, flange):
            jaw = flange+r6 @ offset
            finger_points = fingers @ r6.T+flange
            heights = relative_heights(finger_points, camera_rotation, camera_origin, normal, plane_offset, up)
            housing_heights = relative_heights(housing @ r6.T+flange, camera_rotation, camera_origin, normal, plane_offset, up)
            result = assess_geometry(targets, jaw, r6, up, ratio, clearance.FINGER_TRAVEL_M)
            result.update(pad_span_geometry(targets, jaw, r6, offset, tip))
            result.update(jaw_robot_m=jaw.tolist(), tool_axis_robot=r6[:, 2].tolist(),
                          minimum_finger_height_above_table_m=float(heights.min()),
                          minimum_housing_height_above_table_m=float(housing_heights.min()),
                          minimum_full_tool_height_above_table_m=float(min(heights.min(),housing_heights.min())),
                          minimum_finger_point_robot_m=finger_points[int(np.argmin(heights))].tolist())
            result['gap_visibility'] = gap_visibility(jaw, r6, result['model_gap_m'], camera_rotation, camera_origin, intrinsics[-1])
            if envelope is not None:
                result['cap_height_envelope_fit'] = envelope_fit(envelope, jaw, r6, result['model_gap_m'],
                    result['cap_product_diameter_prior_m'], tip[2]-offset[2], args.cap_envelope_margin_mm/1000)
            return result

        report.update(current_geometry=geometry(current_r6, origin), cap_height_prior_m=obs['height_hypothesis_m'],
                      target_pair_robot_m=targets.tolist(), target_mean_robot_m=target.tolist(),
                      target_last_frame_unix_s=obs['target_observations'][-1]['frame_unix_s'],
                      up_robot_m=up.tolist(), opening_ratio=ratio, tool_profile=arm.profile['tool'])

        def evaluate(height, pointing, label, jaw_offset=0.):
            wanted_axis = axis if pointing is None else np.asarray(pointing)/np.linalg.norm(pointing)
            jaw = target+(height+jaw_offset)*up
            goal = jaw-wanted_axis*offset[2]
            pose = plan_pose(arm, goal, pointing)
            arm.ik.update_configuration(pose['nominal_terminal_q'])
            endpoint = arm.ik.forward_kinematics()
            r6 = np.asarray(endpoint.rotation().as_matrix()) @ fixed @ mount
            geo = geometry(r6, np.asarray(endpoint.translation()))
            arm.ik.update_configuration(start)
            result = {'index': len(report['candidates']), 'label': label, 'hover_above_cap_m': height,
                      'jaw_true_up_offset_from_fixed_cap_m': jaw_offset,
                      'requested_tool_axis': None if pointing is None else wanted_axis.tolist(),
                      'desired_jaw_robot_m': jaw.tolist(), 'pose': pose, 'nominal_command_geometry': geo}
            report['candidates'].append(result)
            return result

        evaluate(.05, None, 'hover50_keep_current_orientation')
        grasp = evaluate(0., None, 'grasp_keep_current_orientation')
        evaluate(.05, axis, 'hover50_explicit_current_axis')
        explicit = evaluate(0., axis, 'grasp_explicit_current_axis')
        if args.search_clearance:
            if args.broad_axis_grid:
                horizontal = axis-up*(axis@up)
                if np.linalg.norm(horizontal)<1e-6:
                    horizontal=camera_rotation[:,0]-up*(camera_rotation[:,0]@up)
                horizontal/=np.linalg.norm(horizontal);sideways=np.cross(up,horizontal)
                report['broad_axis_basis']={'horizontal_robot':horizontal.tolist(),'second_horizontal_robot':sideways.tolist(),
                    'tilts_from_down_deg':[30,45,60,75,90],'azimuth_step_deg':45}
                for tilt in (30.,45.,60.,75.,90.):
                    for azimuth in range(0,360,45):
                        direction=-up*np.cos(np.radians(tilt))+np.sin(np.radians(tilt))*(horizontal*np.cos(np.radians(azimuth))+sideways*np.sin(np.radians(azimuth)))
                        for jaw_offset in (0.,.006,.012):
                            evaluate(0.,direction,f'broad_tilt_{tilt}_azimuth_{azimuth}_jaw_offset_{jaw_offset}',jaw_offset)
            else:
                for fraction in (0., .25, .5, .75, 1.):
                    base = direction_between(axis, -up, fraction)
                    for azimuth in (-40., -20., 0., 20., 40.):
                        direction = Rotation.from_rotvec(up*np.radians(azimuth)).apply(base)
                        for jaw_offset in (0., .006, .012):
                            evaluate(0., direction, f'clearance_fraction_{fraction}_azimuth_{azimuth}_jaw_offset_{jaw_offset}', jaw_offset)
            def acceptable(row):
                geo = row['nominal_command_geometry']
                return (row['hover_above_cap_m']==0 and row['pose']['valid']
                    and geo['minimum_finger_height_above_table_m'] >= (0 if args.min_open_finger_height_mm is None else args.min_open_finger_height_mm/1000)
                    and (args.max_closing_tilt_deg is None or geo['closing_axis_from_level_deg'] <= args.max_closing_tilt_deg)
                    and geo['inside_gap_after_repeatability_allowance']
                    and geo['cap_centre_inside_inferred_pad_span_with_repeatability']
                    and (envelope is None or geo['cap_height_envelope_fit']['fits_with_declared_margin']))
            feasible = [row for row in report['candidates'] if acceptable(row)]
            report['standard_grid_feasible_count'] = len(feasible)
            report['wider_axis_cone_used'] = False
            if not feasible and args.widen_axis_cone_if_empty:
                report['wider_axis_cone_used'] = True
                for fraction in (0., .25, .5, .75, 1.):
                    base = direction_between(axis, -up, fraction)
                    for azimuth in (-80., -60., 60., 80.):
                        direction = Rotation.from_rotvec(up*np.radians(azimuth)).apply(base)
                        for jaw_offset in (0., .006, .012):
                            evaluate(0., direction, f'wide_fraction_{fraction}_azimuth_{azimuth}_jaw_offset_{jaw_offset}', jaw_offset)
                feasible = [row for row in report['candidates'] if acceptable(row)]
            feasible.sort(key=lambda row: (row['nominal_command_geometry']['minimum_finger_height_above_table_m'] < .002,
                                          row['nominal_command_geometry']['closing_axis_from_level_deg'],
                                          row['jaw_true_up_offset_from_fixed_cap_m']))
            selected = feasible[:3]
            report['clearance_feasible_count'] = len(feasible)
            report['all_clearance_feasible_indices'] = [row['index'] for row in feasible]
            report['feasibility_filters'] = {'max_closing_tilt_deg': args.max_closing_tilt_deg,
                'min_open_finger_height_mm': args.min_open_finger_height_mm,
                'cap_envelope_margin_mm': args.cap_envelope_margin_mm,
                'finger_vertices_rounded_to_mm': envelope is None}
            report['clearance_ranked_grasp_indices'] = [row['index'] for row in selected]
            report['compatible_hover_indices'] = []
            for row in selected:
                hover = evaluate(.05, row['requested_tool_axis'], f'hover50_for_grasp_{row["index"]}')
                report['compatible_hover_indices'].append({'grasp_index': row['index'], 'hover_index': hover['index'],
                                                           'hover_pose_valid': hover['pose']['valid']})
        elif not grasp['pose']['valid']:
            seeds = []
            for fraction in (.2, .4, .6, .8, 1.):
                base = direction_between(axis, -up, fraction)
                for azimuth in (-40., -20., 0., 20., 40.):
                    direction = Rotation.from_rotvec(up*np.radians(azimuth)).apply(base)
                    seeds.append(evaluate(0., direction, f'toward_down_{fraction}_azimuth_{azimuth}'))
            best = sorted(seeds, key=lambda row: (len(row['pose']['reasons']), row['nominal_command_geometry']['closing_axis_from_level_deg']))[:5]
            for row in best:
                for iteration in range(2):
                    row = evaluate(0., row['nominal_command_geometry']['tool_axis_robot'], f'reachable_axis_from_{row["index"]}_{iteration+1}')
        valid = [row for row in report['candidates'] if row['hover_above_cap_m']==0 and row['pose']['valid']]
        valid.sort(key=lambda row: (row['nominal_command_geometry']['closing_axis_from_level_deg'],
                                   row['pose']['residuals']['nominal_terminal']['position_to_compensated_m']))
        report['valid_grasp_count'] = len(valid)
        report['level_ranked_grasp_indices'] = [row['index'] for row in valid[:6]]
        report['limitations'] = ['same saved height prior and target pair; target freshness must be re-established before execution',
                                'nominal compensated endpoint is not actual achieved position',
                                'closing-axis level is evaluated from full mounted rotation; public API has no independent roll',
                                'minimum CAD finger height is not a table-contact veto or depth measurement',
                                'no path check, descent or closure performed']
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        arm.ik.update_configuration(start)
        report['after'] = arm.state()
        report['stationary'] = bool(np.max(abs(arm.q()-start)) <= .0015)
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        indices = list(range(min(4, len(report['candidates']))))+report.get('clearance_ranked_grasp_indices', [])
        summary = {'report': str(args.output), 'error': report.get('error'), 'stationary': report['stationary'],
                   'valid_grasp_count': report.get('valid_grasp_count'), 'clearance_feasible_count': report.get('clearance_feasible_count'),
                   'compatible_hover_indices': report.get('compatible_hover_indices'), 'selected': []}
        for index in indices:
            row = report['candidates'][index]
            geo = row['nominal_command_geometry']
            summary['selected'].append({'index': index, 'label': row['label'], 'tool_axis': row['requested_tool_axis'],
                'jaw_offset_m': row['jaw_true_up_offset_from_fixed_cap_m'], 'pose_valid': row['pose']['valid'],
                'closing_axis_level_deg': geo['closing_axis_from_level_deg'],
                'min_finger_height_m': geo['minimum_finger_height_above_table_m'],
                'min_housing_height_m': geo.get('minimum_housing_height_above_table_m'),
                'closing_offsets_m': geo['cap_closing_axis_offset_m_each_frame'],
                'axial_offsets_m': geo['target_axial_offset_from_jaw_m_each_frame'],
                'pad_overlap_proxy_m': geo['cap_diameter_envelope_pad_axial_overlap_m_each_frame']})
            summary['selected'][-1].update(gap_visibility=geo['gap_visibility'],
                cap_height_envelope_fit=geo.get('cap_height_envelope_fit'))
        args.output.with_suffix('.summary.json').write_text(json.dumps(summary, indent=2)+'\n')
        print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
