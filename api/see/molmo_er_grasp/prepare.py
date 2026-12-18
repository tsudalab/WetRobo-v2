"""Measure fresh S/T anchors for an ER image-route trial without moving the arm.

Created 2026-10-10. Reuses accepted hub calibration, tool geometry and named SAM
cap detection. The transparent cap height is an explicit hypothesis, not depth
measurement. Saves exact raw frames, masks, poses and provenance for 3D lifting.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image, ImageDraw
from table_point_options import validate_table_point


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--object', default='flask_cap')
    p.add_argument('--height-m', type=float, default=.015)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--exemplar-frame',type=Path,
                   help='Reviewed run-local NPZ RGB/cap_mask exemplar; no shared label update')
    p.add_argument('--target-point', type=float, nargs=2, help='Fresh raw-image fractions, only for this stationary capture')
    p.add_argument('--target-negative-point', type=float, nargs=2,
                   help='Fresh raw-image SAM exclusion point; requires --target-point')
    p.add_argument('--table-point', type=float, nargs=2,
                   help='Fresh visible bare support point, raw unrotated image fractions [0,1]')
    args = p.parse_args()
    if args.target_negative_point is not None and args.target_point is None:
        p.error('--target-negative-point requires --target-point')
    table_point = None if args.table_point is None else validate_table_point(args.table_point)
    sys.path.insert(0, str(args.hub_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'models/molmo2_er_offline'))
    from hub import clearance, registry, vision, objects
    from hub.motion import Arm
    from infer_fresh_route import supplied_endpoint_question

    args.output.mkdir(parents=True, exist_ok=False)
    arm = Arm(args.arm, token='')
    before = arm.state()
    q0 = arm.q()
    basis = vision.to_robot(args.camera, np.vstack([np.zeros(3), np.eye(3)]))
    rotation = (basis[1:] - basis[0]).T
    origin = basis[0]
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    jaw = np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
    observations = []
    plane = None
    frames = []
    for index in range(2):
        frame = vision.snapshot(args.camera)
        if frame.camera != args.camera or not 0 <= frame.age_s < 2 or (frames and frame.unix_s <= frames[-1].unix_s):
            raise RuntimeError('Fresh distinct frames required')
        if plane is None:
            if table_point is None:
                plane = vision.table_plane(frame)
            else:
                h, w = frame.rgb.shape[:2]
                pixel = tuple((table_point * [w-1, h-1]).tolist())
                plane = {**vision.table_plane(frame, table_pixel=pixel),
                         'selected_by_raw_table_point': table_point.tolist(),
                         'selected_table_pixel': list(pixel), 'selected_frame_unix_s': frame.unix_s}
        if np.max(np.abs(arm.q()-q0)) > .0015:
            raise RuntimeError('Arm moved; do not reuse a point from before motion')
        if args.target_point is None:
            if args.exemplar_frame is not None:
                from instance_find import find_instance
                found=find_instance(args.exemplar_frame,frame,plane)
            else:
                found=objects.find(args.object, frame, plane)
            (args.output/f'finder_{index}.json').write_text(json.dumps({
                'source':str(args.exemplar_frame) if args.exemplar_frame else 'shared_named_finder',
                'candidates':[{k:v for k,v in h.items() if k!='_mask'} for h in found['found']]},indent=2)+'\n')
            hits = [h for h in found['found'] if h['accepted']]
        else:
            from assess_pregrasp import fresh_point_hit
            from hub import segment
            hit = fresh_point_hit(frame.rgb, args.target_point, segment.segment, args.target_negative_point)
            hit['measurement'] = vision.measure_mask(frame, hit['_mask'], plane)
            hits = [hit]
        if len(hits) != 1:
            raise RuntimeError(f'Expected exactly one accepted target, got {len(hits)}')
        hit = hits[0]
        mask = hit['_mask']
        yy, xx = np.nonzero(mask)
        target_uv = np.array([xx.mean(), yy.mean()])
        elevated_plane = dict(plane)
        elevated_plane['offset_m'] -= args.height_m * float(np.dot(plane['normal'], rotation.T @ up))
        target_cam = vision.ray_to_plane(frame, elevated_plane, *target_uv)
        if target_cam is None:
            raise RuntimeError('Target ray does not intersect the height hypothesis')
        target = vision.to_robot(args.camera, np.asarray([target_cam]))[0]
        path = args.output / f'raw_{index}.png'
        Image.fromarray(frame.rgb).save(path)
        np.savez_compressed(args.output / f'frame_{index}.npz', rgb=frame.rgb, depth=frame.depth,
            cap_mask=mask, intrinsics=[frame.fx, frame.fy, frame.cx, frame.cy],
            depth_to_rgb_scale=[frame.scale_x, frame.scale_y], camera_to_robot_rotation=rotation,
            camera_origin_robot_m=origin, q_rad=q0, frame_unix_s=frame.unix_s)
        observations.append({'frame_unix_s': frame.unix_s, 'target_uv_raw': target_uv.tolist(),
            'target_robot_m': target.tolist(), 'box_raw_xyxy': hit['box_rgb_xyxy'],
            'measurement': hit['measurement'], 'raw_image': str(path.resolve()),
            'prompt_uv_raw': hit.get('prompt_uv_raw'), 'negative_prompt_uv_raw': hit.get('negative_prompt_uv_raw'),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        frames.append(frame)
    frame = frames[-1]
    if np.max(np.abs(arm.q() - q0)) > .0015:
        raise RuntimeError('Robot changed during observation')
    camera_jaw = rotation.T @ (jaw-origin)
    start_uv = np.array([frame.fx*camera_jaw[0]/camera_jaw[2]+frame.cx,
                         frame.fy*camera_jaw[1]/camera_jaw[2]+frame.cy])
    target_uv = np.asarray(observations[-1]['target_uv_raw'])
    h, w = frame.rgb.shape[:2]
    if camera_jaw[2] <= 0 or np.any(start_uv < 0) or np.any(start_uv >= [w,h]):
        raise RuntimeError('Measured jaw projects outside the camera image')
    # This capture uses the registered side camera; rotation is a display transform.
    devices = json.loads((registry.ROOT / 'registry/devices.json').read_text())
    camera_records = devices.get('cameras', [])
    if isinstance(camera_records, dict):
        camera_records = list(camera_records.values())
    record = next((item for item in camera_records if item.get('name') == args.camera), None)
    if record is None:
        raise RuntimeError('Camera display rotation is missing from runtime registry')
    cw = int(record.get('rotate_cw_deg') or 0)
    if cw not in (0, 90):
        raise ValueError('Only raw or clockwise 90 display mapping implemented')
    def upright(uv):
        return np.array([h-1-uv[1], uv[0]]) if cw == 90 else uv
    size = np.array([h,w] if cw == 90 else [w,h])
    s = (upright(start_uv)/size*1000).round(4).tolist()
    t = (upright(target_uv)/size*1000).round(4).tolist()
    image_record = observations[-1]
    manifest = {'root_relative_to_manifest': '.', 'hardware_actions': False, 'cases': [{
        'id': 'fresh_flask_cap', 'anchors': {'start': {'normalized_xy':s}, 'target': {'normalized_xy':t}},
        'input': {'images': [{'path': Path(image_record['raw_image']).name,
            'sha256':image_record['sha256'], 'rotation_clockwise_deg': cw}],
            'question': supplied_endpoint_question(s,t), 'experiment_condition':'coordinates_assumed'},
        'interpretation':'Measured projected jaw and SAM cap supplied as 2D drafting anchors; metric feasibility checked separately'}]}
    (args.output/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    delta = np.asarray(observations[1]['target_robot_m'])-observations[0]['target_robot_m']
    delta -= up*(delta@up)
    report = {'hardware_actions':False, 'arm':args.arm, 'camera':args.camera, 'object':args.object,
        'localization': ('run_local_exemplar' if args.exemplar_frame else 'named_finder') if args.target_point is None else 'fresh_raw_point_SAM_stationary_capture',
        'exemplar_frame':str(args.exemplar_frame) if args.exemplar_frame else None,
        'target_point_raw_fractions':args.target_point,
        'target_negative_point_raw_fractions':args.target_negative_point,
        'table_point_raw_fractions':args.table_point,
        'before':before, 'after':arm.state(), 'profile':arm.profile, 'table_camera':plane,
        'camera_to_robot_rotation':rotation.tolist(), 'camera_origin_robot_m':origin.tolist(),
        'jaw_robot_m':jaw.tolist(), 'jaw_uv_raw':start_uv.tolist(),
        'height_hypothesis_m':args.height_m, 'target_observations':observations,
        'paired_target_difference_m':float(np.linalg.norm(delta)), 'display_rotation_cw':cw,
        'manifest':str((args.output/'manifest.json').resolve())}
    pic = Image.fromarray(frame.rgb)
    if cw == 90:
        pic = pic.transpose(Image.Transpose.ROTATE_270)
    draw = ImageDraw.Draw(pic)
    for name, uv, color in [('S measured jaw',upright(start_uv),'lime'),('T cap mask centre',upright(target_uv),'magenta')]:
        x,y=uv
        draw.ellipse((x-6,y-6,x+6,y+6),outline=color,width=3)
        draw.text((x+9,y-15),name,fill=color,stroke_width=1,stroke_fill='black')
    local = args.output/'anchors.jpg'
    pic.save(local)
    public=registry.ROOT/'state/analysis/labowner'/f'er-anchors-{time.time_ns()}.jpg'
    pic.save(public)
    report['anchor_image_url']=f'{registry.MONITOR_URL}/analysis/labowner/{public.name}'
    (args.output/'observation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'manifest':report['manifest'], 'anchors':manifest['cases'][0]['anchors'],
        'paired_target_difference_m':report['paired_target_difference_m'], 'image_url':report['anchor_image_url']}))


if __name__ == '__main__':
    main()
