"""Replay named gripper masks on exact archived RGB; checked 2026-10-12.

Read-only SAM inference and current frame metadata; no robot commands. Current
depth dimensions supply grid shape only, checked against archived intrinsics.
This replays current exemplars, not the unrecorded original checker's masks.
"""
import argparse
import io
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--hub-root', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import objects, vision, registry, identity
    from hub.segment import _jpeg
    report = json.loads(args.report.read_text())
    arrays = Path(report['path']['refusal_evidence']['arrays_path'])
    meta = json.loads(arrays.with_suffix('.json').read_text())
    blockers = json.loads((args.report.parent / 'path_blockers.json').read_text())
    with np.load(arrays, allow_pickle=False) as data:
        rgb = data['rgb'].copy()
    frame = vision.snapshot(report['path']['camera'])
    if frame.rgb.shape != rgb.shape or not np.allclose([frame.fx, frame.fy, frame.cx, frame.cy], meta['intrinsics']):
        raise ValueError('Current grid metadata differs from saved RGB/intrinsics')
    record = json.loads((objects.OBJECTS / 'gripper.json').read_text())
    examples = record['examples'].get(frame.camera) or [e for exs in record['examples'].values() for e in exs]
    reply = objects._request({'op': 'find', 'exemplars': [e['feature'] for e in examples], 'candidates': 3}, _jpeg(rgb))
    header = json.loads(reply[0])
    masks = [np.asarray(Image.open(io.BytesIO(part))) > 127 for part in reply[1:]]
    output = {'kind': 'exact_saved_RGB_current_exemplars_replay', 'original_masks_known': False,
              'rgb_shape': list(rgb.shape), 'depth_shape': list(frame.depth.shape),
              'scale': [frame.scale_x, frame.scale_y], 'matches': [], 'points': []}
    removal = np.zeros(frame.depth.shape, bool)
    full_mask = np.zeros(rgb.shape[:2], bool)
    distinct = []
    for result, mask in sorted(zip(header['results'], masks), key=lambda pair: -round(float(pair[0]['match']), 3)):
        if all((mask & kept).sum() / max(1, (mask | kept).sum()) < .5 for _, kept in distinct):
            distinct.append((result, mask))
    output['deduplication'] = 'same match ordering and mask IoU<0.5 retention as objects.find'
    for result, mask in distinct:
        accepted = round(float(result['match']), 3) >= .85
        output['matches'].append({**result, 'checker_accepts': accepted, 'mask_pixels': int(mask.sum())})
        if accepted:
            full_mask |= mask
            removal |= vision._mask_to_depth(frame, mask)
    dilated = cv2.dilate(removal.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    for item in blockers['points']:
        u, v = item['raw_uv']
        row, col = vision.rgb_to_depth_index(frame, u, v)
        output['points'].append({'number': item['number'], 'raw_uv': [u, v],
            'accepted_rgb_mask': bool(full_mask[round(v), round(u)]),
            'resized_depth_mask': bool(removal[row, col]),
            'dilated_depth_mask': bool(dilated[row, col])})
    overlay = rgb.copy()
    overlay[full_mask] = (overlay[full_mask] * .55 + np.array([0, 255, 0]) * .45).astype(np.uint8)
    pic = Image.fromarray(overlay)
    draw = ImageDraw.Draw(pic)
    for item in blockers['points']:
        u, v = item['raw_uv']
        draw.ellipse((u - 3, v - 3, u + 3, v + 3), outline='red', width=2)
    camera = next(c for c in registry.DEVICES['cameras'].values() if c['name'] == frame.camera)
    pic = pic.rotate(-int(camera.get('rotate_cw_deg') or 0), expand=True)
    name = args.report.parent.name + '-replayed-gripper-mask.png'
    pic.save(args.report.parent / name)
    published = registry.ROOT / 'state/analysis' / identity.current_member()
    pic.save(published / name)
    output['url'] = f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'
    (args.report.parent / 'gripper_mask_replay.json').write_text(json.dumps(output, indent=2) + '\n')
    np.savez_compressed(args.report.parent / 'gripper_mask_replay.npz', masks=np.asarray(masks), removed_depth=removal, dilated_depth=dilated)
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
