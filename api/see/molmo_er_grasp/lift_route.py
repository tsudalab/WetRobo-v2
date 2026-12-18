#!/usr/bin/env python3
"""Lift a recorded ER 2D sketch onto explicitly assumed table-height planes.

Created 2026-10-10 for run01. Pure offline geometry; no hub/robot/camera/GPU
connections. Original model points are preserved. Heights and the small-start
substitution are adapter interventions, not model predictions. A candidate is
not execution permission: fresh state, IK, swept geometry and guards are separate.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'models/molmo2_er_offline'))
from render_routes import parse_answer


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def raw_to_upright(uv, width, height, rotation):
    u, v = np.asarray(uv, float)
    if rotation == 90:
        return np.array([height-1-v, u])
    if rotation == 0:
        return np.array([u, v])
    raise ValueError('Only 0 or 90 degree display rotations supported')


def upright_to_raw(uv, width, height, rotation):
    x, y = np.asarray(uv, float)
    if rotation == 90:
        return np.array([y, height-1-x])
    if rotation == 0:
        return np.array([x, y])
    raise ValueError('Only 0 or 90 degree display rotations supported')


def project(camera_xyz, intrinsics):
    x, y, z = camera_xyz
    if z <= 0:
        raise ValueError('Point behind camera')
    fx, fy, cx, cy = intrinsics
    return np.array([fx*x/z+cx, fy*y/z+cy])


def intersect_height(uv, intrinsics, normal, offset, up_camera, height):
    fx, fy, cx, cy = intrinsics
    ray = np.array([(uv[0]-cx)/fx, (uv[1]-cy)/fy, 1.])
    elevated_offset = offset-height*float(normal@up_camera)
    denominator = float(normal@ray)
    if abs(denominator) < 1e-8:
        raise ValueError('Ray parallel to assumed height plane')
    distance = -elevated_offset/denominator
    if distance <= 0:
        raise ValueError('Height-plane intersection behind camera')
    return distance*ray


def height_above_table(camera_xyz, normal, offset, up_camera):
    denominator = float(normal@up_camera)
    if abs(denominator) < .5*np.linalg.norm(normal):
        raise ValueError('Table normal incompatible with declared vertical')
    return float((normal@camera_xyz+offset)/denominator)


def phase_heights(points, current_height, grasp_height, hover):
    phases = [point['phase'] for point in points]
    if phases[0] != 'start' or phases.count('start') != 1 or phases.count('grasp') != 1:
        raise ValueError('Require exactly one initial start and one grasp')
    grasp_index = phases.index('grasp')
    if grasp_index < 2 or grasp_index == len(phases)-1:
        raise ValueError('Require approach before grasp and lift after grasp')
    if any(p != 'approach' for p in phases[1:grasp_index]) or any(p != 'lift' for p in phases[grasp_index+1:]):
        raise ValueError('Expected start, approach(s), grasp, lift(s) in order')
    heights = [current_height]
    count = grasp_index-1
    for i in range(1, grasp_index):
        heights.append(current_height+(grasp_height+hover-current_height)*i/count)
    heights.append(grasp_height)
    heights.extend([grasp_height+hover]*(len(phases)-grasp_index-1))
    return heights


def model_to_original_upright(normalized, model_size, transform):
    """Undo optional PIL crop/resize in pixel-center convention; never round."""
    pixel = np.asarray(normalized, float)*np.asarray(model_size)/1000
    if transform is None:
        return pixel
    scale = np.broadcast_to(np.asarray(transform['resize_scale'], float), (2,))
    if not np.isfinite(scale).all() or np.any(scale <= 0):
        raise ValueError('Invalid resize scale')
    # PIL resize maps the centers of output pixels to centers in the source.
    return (pixel+.5)/scale-.5+np.asarray(transform['crop_box_xyxy'][:2], float)


def convert(run, result_path, start_tolerance_px=5., hover_m=.05, manifest_path=None, case_id=None):
    obs_path, frame_path = run/'observation.json', run/'frame_1.npz'
    manifest_path = manifest_path or run/'manifest.json'
    obs, manifest = json.loads(obs_path.read_text()), json.loads(manifest_path.read_text())
    if case_id is None and result_path.is_file():
        case_id=json.loads(result_path.read_text())['case_id']
    selected=[c for c in manifest['cases'] if case_id is None or c['id']==case_id]
    if len(selected)!=1:
        raise ValueError('Select exactly one manifest case using --case-id or result case_id')
    case = selected[0]
    with np.load(frame_path, allow_pickle=False) as frame:
        rgb, mask = frame['rgb'].copy(), frame['cap_mask'].astype(bool)
        intrinsics = frame['intrinsics'].copy()
        saved_rotation, saved_origin = frame['camera_to_robot_rotation'], frame['camera_origin_robot_m']
    height, width = rgb.shape[:2]
    if mask.shape != (height, width):
        raise ValueError('Cap mask must match full raw RGB; no implicit resizing')
    rotation = int(obs['display_rotation_cw'])
    upright_size = np.array([height, width] if rotation == 90 else [width, height])
    entry = case['input']['images'][0]
    model_rotation = int(entry['rotation_clockwise_deg'])
    image_root = (manifest_path.parent/manifest.get('root_relative_to_manifest','.')).resolve()
    model_source = image_root/entry['path']
    model_size = np.array(Image.open(model_source).size)
    if model_rotation == 90:
        model_size = model_size[::-1]
    elif model_rotation != 0:
        raise ValueError('Only 0 or 90 degree model input rotations supported')
    transform = case.get('image_transform')
    if transform is not None:
        if transform['original_upright_size_wh'] != upright_size.tolist():
            raise ValueError('Variant source size or rotation mismatch')
        if transform.get('source_raw_rotation_clockwise_deg',rotation) != rotation:
            raise ValueError('Variant raw display rotation mismatch')
        if transform.get('source_observation_sha256',sha(obs_path)) != sha(obs_path):
            raise ValueError('Variant source observation provenance mismatch')
        if transform.get('source_manifest_sha256',sha(run/'manifest.json')) != sha(run/'manifest.json'):
            raise ValueError('Variant source manifest provenance mismatch')
        box = np.asarray(transform['crop_box_xyxy'], float)
        if box.shape != (4,) or not np.isfinite(box).all() or np.any(box[:2] < 0) or np.any(box[2:] > upright_size) or np.any(box[2:] <= box[:2]):
            raise ValueError('Invalid original-upright crop box')
        scale = np.broadcast_to(np.asarray(transform['resize_scale'], float), (2,))
        if model_rotation != 0 and (model_rotation != rotation or not np.array_equal(box,[0,0,*upright_size]) or not np.array_equal(scale,[1,1])):
            raise ValueError('Rotated raw input only supports identity upright transform')
        if transform.get('source_frame_npz_sha256',sha(frame_path)) != sha(frame_path):
            raise ValueError('Variant frame NPZ provenance mismatch')
        if not np.allclose((box[2:]-box[:2])*scale, model_size, atol=1e-8, rtol=0):
            raise ValueError('Crop / scale / actual model size mismatch')
    elif model_rotation != rotation or not np.array_equal(model_size,upright_size):
        raise ValueError('Original model input orientation mismatch')
    R = np.asarray(obs['camera_to_robot_rotation'], float)
    origin = np.asarray(obs['camera_origin_robot_m'], float)
    if not np.allclose(R, saved_rotation, atol=1e-9, rtol=0) or not np.allclose(origin, saved_origin, atol=1e-9, rtol=0):
        raise ValueError('NPZ / observation calibration mismatch')
    if np.max(abs(R.T@R-np.eye(3))) > 1e-4 or abs(np.linalg.det(R)-1) > 1e-4:
        raise ValueError('Invalid camera-to-robot rotation')
    inverse = np.linalg.inv(R)
    up_robot = np.asarray(obs['profile']['frame']['vertical_m'], float)
    up_robot /= np.linalg.norm(up_robot)
    up_camera = inverse@up_robot
    normal = np.asarray(obs['table_camera']['normal'], float)
    offset = float(obs['table_camera']['offset_m'])
    jaw = np.asarray(obs['jaw_robot_m'], float)
    jaw_camera = inverse@(jaw-origin)
    jaw_raw = project(jaw_camera, intrinsics)
    anchor_upright = model_to_original_upright(case['anchors']['start']['normalized_xy'], model_size, transform)
    anchor_raw = upright_to_raw(anchor_upright, width, height, rotation)
    anchor_residual = float(np.linalg.norm(anchor_raw-jaw_raw))
    saved_jaw_residual = float(np.linalg.norm(np.asarray(obs['jaw_uv_raw'])-jaw_raw))
    if max(anchor_residual, saved_jaw_residual) > .05:
        raise ValueError('Supplied S / saved jaw projection disagrees with measured jaw')
    target_upright = model_to_original_upright(case['anchors']['target']['normalized_xy'], model_size, transform)
    target_raw = upright_to_raw(target_upright, width, height, rotation)
    target_anchor_residual = float(np.linalg.norm(target_raw-np.asarray(obs['target_observations'][-1]['target_uv_raw'])))
    if target_anchor_residual > .05:
        raise ValueError('Supplied T does not match saved SAM target center')
    current_height = height_above_table(jaw_camera, normal, offset, up_camera)
    grasp_height = float(obs['height_hypothesis_m'])
    if not 0 < grasp_height < .1 or not 0 < hover_m < .3:
        raise ValueError('Invalid explicit height hypothesis')
    source = run/Path(obs['target_observations'][-1]['raw_image']).name
    if sha(source) != obs['target_observations'][-1]['sha256'] or sha(model_source) != entry['sha256']:
        raise ValueError('Input PNG provenance mismatch')
    if transform is not None and transform['source_raw_sha256'] != sha(source):
        raise ValueError('Variant does not bind the original saved raw frame')
    if transform is None and sha(model_source) != sha(source):
        raise ValueError('Untransformed model input differs from saved raw frame')
    if not np.array_equal(np.asarray(Image.open(source).convert('RGB')), rgb):
        raise ValueError('NPZ RGB / model input PNG disagree')
    output = {'kind':'er_2d_route_height_plane_candidate', 'case_id':case['id'], 'hardware_actions':False,
        'dispatch_eligible':False, 'motion_candidate':False, 'status':'awaiting_model_result',
        'observation_sha256':sha(obs_path), 'manifest_sha256':sha(manifest_path),
        'frame_sha256':sha(frame_path), 'source_raw_image_sha256':sha(source),
        'model_image_sha256':sha(model_source), 'image_transform':transform,
        'height_assumptions':{'grasp_m':grasp_height, 'hover_above_grasp_m':hover_m,
            'current_measured_jaw_height_above_table_m':current_height,
            'method':'approach heights linearly interpolate current jaw height to grasp+hover; grasp=height hypothesis; lift=grasp+hover'},
        'supplied_start_projection_residual_px':anchor_residual,
        'supplied_target_center_residual_px':target_anchor_residual,
        'saved_jaw_projection_residual_px':saved_jaw_residual,
        'start_tolerance_px':start_tolerance_px,
        'additional_vertical_retreat_required':current_height < grasp_height+hover_m,
        'additional_vertical_retreat_m':max(grasp_height+hover_m-current_height, 0.),
        'waypoints':[], 'blocking_reasons':[],
        'limitations':['The model predicts only 2D pixels; metric heights are explicit adapter assumptions.',
          'Tiny reprojection error checks algebra, not calibration accuracy or a correct grasp.',
          'Only the first 3D point may use the measured jaw when its model pixel residual is within tolerance.',
          'No IK, collision, freshness, torque or actual grasp checks have been performed here.',
          'Original model points are not corrected, added, clamped or reordered.']}
    if not result_path.is_file():
        return output
    result = json.loads(result_path.read_text())
    if result['case_id'] != case['id'] or result['task_id'] != 'route_json' or result['question'] != case['input']['question']:
        raise ValueError('Result identity/question mismatch')
    inp = result['input_images'][0]
    if len(result['input_images']) != 1 or inp['sha256'] != sha(model_source) or inp['rotation_clockwise_deg'] != model_rotation or inp['oriented_size'] != model_size.tolist():
        raise ValueError('Result source image or orientation mismatch')
    generated = result_path.with_name('generated.txt')
    route = parse_answer(generated.read_text(), result.get('generation_limit_reached', True))
    output.update(result_sha256=sha(result_path), generated_sha256=sha(generated), model_route=route)
    if route['status'] != 'proposed':
        output['status'] = 'model_returned_no_route'
        return output
    points = route['waypoints']
    heights = phase_heights(points, current_height, grasp_height, hover_m)
    blockers = output['blocking_reasons']
    if output['additional_vertical_retreat_required']:
        blockers.append('Measured jaw is below hover height; a separate vertical retreat and fresh observation are required.')
    for point, h in zip(points, heights):
        model_pixel = np.array([point['x'],point['y']], float)*model_size/1000
        if np.any(model_pixel < 0) or np.any(model_pixel > model_size-1):
            raise ValueError('Model point outside actual model pixel-center domain; no clamping')
        upright = model_to_original_upright([point['x'],point['y']], model_size, transform)
        raw = upright_to_raw(upright, width, height, rotation)
        if np.any(raw < 0) or np.any(raw > [width-1, height-1]):
            raise ValueError('Model point outside actual pixel-center domain; no clamping')
        camera_xyz = intersect_height(raw, intrinsics, normal, offset, up_camera, h)
        robot_xyz = R@camera_xyz+origin
        source_name = 'ray_intersection_with_assumed_height_plane'
        start_residual = None
        if point['phase'] == 'start':
            start_residual = float(np.linalg.norm(raw-jaw_raw))
            if start_residual > start_tolerance_px:
                blockers.append('Model start does not agree with projected measured jaw within configured tolerance.')
            else:
                camera_xyz, robot_xyz = jaw_camera.copy(), jaw.copy()
                source_name = 'measured_jaw_substitution_within_pixel_tolerance'
        row = {'model_waypoint':point.copy(), 'model_pixel_xy':model_pixel.tolist(),
            'upright_pixel_xy':upright.tolist(), 'raw_pixel_uv':raw.tolist(),
            'height_above_table_m':h, 'camera_xyz_m':camera_xyz.tolist(), 'robot_jaw_xyz_m':robot_xyz.tolist(),
            'metric_point_source':source_name,
            'reprojection_error_px':float(np.linalg.norm(project(inverse@(robot_xyz-origin), intrinsics)-raw))}
        if start_residual is not None:
            row['model_start_to_measured_jaw_px'] = start_residual
        if point['phase'] == 'grasp':
            u, v = np.rint(raw).astype(int)
            inside = bool(mask[v,u])
            row['grasp_inside_cap_mask_nearest_pixel'] = inside
            if not inside:
                blockers.append('Model grasp pixel is outside the exact saved SAM cap mask; no mask dilation or target snapping.')
        output['waypoints'].append(row)
    output['motion_candidate'] = not blockers
    output['status'] = 'candidate_requires_external_validation' if not blockers else 'candidate_blocked'
    output['max_reprojection_error_px'] = max(r['reprojection_error_px'] for r in output['waypoints'])
    segments = []
    for before, after in zip(output['waypoints'], output['waypoints'][1:]):
        delta = np.asarray(after['robot_jaw_xyz_m'])-np.asarray(before['robot_jaw_xyz_m'])
        vertical = float(delta@up_robot)
        lateral = delta-up_robot*vertical
        segments.append({'from_step':before['model_waypoint']['step'],
            'to_step':after['model_waypoint']['step'], 'to_phase':after['model_waypoint']['phase'],
            'robot_delta_m':delta.tolist(), 'vertical_delta_m':vertical,
            'lateral_delta_m':lateral.tolist(), 'lateral_distance_m':float(np.linalg.norm(lateral)),
            'distance_m':float(np.linalg.norm(delta))})
    output['segments'] = segments
    output['lift_interpretation'] = ('A model lift pixel intersected with grasp+hover height may add lateral travel. '
        'This candidate is not a default true-vertical retreat; consult each lift segment lateral_distance_m.')
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir', type=Path, default=Path(__file__).with_name('run01'))
    p.add_argument('--result', type=Path)
    p.add_argument('--manifest', type=Path, help='Optional marked/cropped variant manifest; --run-dir remains original observation directory')
    p.add_argument('--case-id')
    p.add_argument('--output', type=Path)
    p.add_argument('--start-tolerance-px', type=float, default=5.)
    p.add_argument('--hover-m', type=float, default=.05)
    args=p.parse_args()
    result=args.result or args.run_dir/'results/fresh_flask_cap/route_json/result.json'
    output=args.output or args.run_dir/'lifted_route.json'
    if args.start_tolerance_px < 0 or not np.isfinite(args.start_tolerance_px):
        raise ValueError('Invalid start tolerance')
    report=convert(args.run_dir, result, args.start_tolerance_px, args.hover_m, args.manifest,args.case_id)
    output.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'output':str(output), 'status':report['status'], 'motion_candidate':report['motion_candidate'],
                      'height_assumptions':report['height_assumptions'], 'blocking_reasons':report['blocking_reasons']}))


if __name__=='__main__':main()
