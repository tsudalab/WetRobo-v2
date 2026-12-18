"""Inspect blockers in an archived translated/articulated path; checked 2026-10-13.

Uses saved evidence only, with no RPC or hardware access. Publishes an annotated
image and JSON for human classification, never changes geometry or authorizes a
motion. Covers every saved articulated mesh when present, plus recorded nearest
obstacles. Unsampled continuous motion and omitted mesh samples are not certified.
"""
import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy.spatial import cKDTree


def refusal_geometry(plan):
    """Select the refused archive, including reviewed-cloud sweep wrappers."""
    path = plan['path']
    sweep = plan.get('sweep', {})
    if (sweep.get('ok') is False and sweep.get('refusal_evidence') and
            (path.get('ok') is True or not path.get('refusal_evidence'))):
        return sweep
    if not path.get('refusal_evidence'):
        raise ValueError('Refusal has no archived path or sweep evidence')
    return path


def required_gap(path):
    return path.get('required_clearance_m', path['margin_m'] +
        path.get('rotational_sampling_allowance_m', path.get('sampled_vertex_travel_allowance_m', 0.)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--hub-root', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import registry, identity
    report = json.loads(args.report.read_text())
    # Public contact-search refusals preserve their planning report under this key.
    plan=report if 'path' in report else report['error_report']
    path=refusal_geometry(plan)
    arrays = Path(path['refusal_evidence']['arrays_path'])
    meta = json.loads(arrays.with_suffix('.json').read_text())
    if meta['camera'] != plan.get('camera', path.get('camera')):
        raise ValueError('Archive camera differs from source plan')
    review_source = args.report.resolve()
    if path is not plan['path'] and not path.get('camera'):
        # Schema adapter only: preserve the native report byte-for-byte and make
        # its exact sweep evidence readable by the existing strict load_review.
        adapted = copy.deepcopy(plan)
        adapted['path'] = copy.deepcopy(path)
        adapted['path']['camera'] = meta['camera']
        adapted.pop('sweep', None)
        adapted['evidence_schema_adapter'] = {
            'kind': 'native_articulated_refusal_as_path_archive',
            'source_report': str(args.report.resolve()),
            'source_report_sha256': hashlib.sha256(args.report.read_bytes()).hexdigest(),
            'selected_native_field': 'sweep',
            'interpretation': 'Exact archived sweep evidence; no new geometry, classification, or motion authority.'}
        review_source = args.report.parent/'articulated_review_source.json'
        review_source.write_text(json.dumps(adapted, indent=2)+'\n')
    with np.load(arrays, allow_pickle=False) as data:
        cloud = data['cloud'].copy()
        model = data['model'].copy()
        transform = data['transform'].copy()
        rgb = data['rgb'].copy()
        world_models=data['models_world'].copy() if 'models_world' in data else None
    origins = np.asarray([sample['origin_m'] for sample in meta['samples']])
    if world_models is not None:
        # Native refusal archives retain articulated models through the first
        # bad sample; the metadata can still describe the entire planned path.
        origins=origins[:len(world_models)]
    nearest = np.full(len(cloud), np.inf)
    closest_sample = np.zeros(len(cloud), int)
    initial_distance = None
    for index, origin in enumerate(origins):
        world=model+origin if world_models is None else world_models[index]
        distance = cKDTree(world).query(cloud)[0]
        if index == 0:
            initial_distance = distance.copy()
        improved = distance < nearest
        closest_sample[improved] = index
        nearest = np.minimum(nearest, distance)
    required_margin=required_gap(path)
    # Later nominal samples can outlast the archived video mesh prefix. Their
    # recorded nearest obstacle is still exact evidence from the original sweep.
    tree=cKDTree(cloud)
    for index,sample in enumerate(meta['samples']):
        if sample.get('min_clearance_m',float('inf'))>=required_margin:continue
        point=sample.get('closest_obstacle_m')
        if point is None:continue
        distance,cloud_index=tree.query(point)
        if distance>1e-6:raise ValueError('Metadata obstacle is absent from frozen cloud')
        if sample['min_clearance_m']<nearest[cloud_index]:
            nearest[cloud_index]=sample['min_clearance_m'];closest_sample[cloud_index]=index
    ids = np.flatnonzero(nearest < required_margin)
    points = cloud[ids]
    camera_points = (points - transform[:3, 3]) @ np.linalg.inv(transform[:3, :3]).T
    fx, fy, cx, cy = meta['intrinsics']
    uv = np.column_stack((camera_points[:, 0] / camera_points[:, 2] * fx + cx,
                          camera_points[:, 1] / camera_points[:, 2] * fy + cy))
    pic = Image.fromarray(rgb)
    marked = pic.copy()
    draw = ImageDraw.Draw(marked)
    records = []
    for number, (cloud_index, (x, y)) in enumerate(zip(ids, uv), 1):
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline='red', width=2)
        draw.text((x + 4, y + 3), str(number), fill='yellow', stroke_width=1, stroke_fill='black')
        records.append({
            'number': number, 'cloud_index': int(cloud_index),
            'raw_uv': [float(x), float(y)], 'robot_m': cloud[cloud_index].tolist(),
            'minimum_sampled_clearance_m': float(nearest[cloud_index]),
            'closest_sample_index': int(closest_sample[cloud_index]),
            'distance_from_initial_tool_m': float(initial_distance[cloud_index]),
            'excess_beyond_15mm_self_exclusion_m': float(initial_distance[cloud_index] - .015),
        })
    camera = next(c for c in registry.DEVICES['cameras'].values() if c['name'] == meta['camera'])
    rotation = int(camera.get('rotate_cw_deg') or 0)
    upright = marked.rotate(-rotation, expand=True) if rotation else marked
    if len(uv):
        low = np.maximum(np.floor(uv.min(axis=0) - 45), 0).astype(int)
        high = np.minimum(np.ceil(uv.max(axis=0) + 45), [pic.width, pic.height]).astype(int)
        crop = marked.crop((*low, *high))
        if rotation:
            crop = crop.rotate(-rotation, expand=True)
        crop = ImageOps.contain(crop, (850, 850))
    else:
        crop = Image.new('RGB', (100, 100), 'white')
    full = ImageOps.contain(upright, (1050, 850))
    page = Image.new('RGB', (full.width + crop.width + 40, max(full.height, crop.height) + 75), '#eeeeee')
    page.paste(full, (10, 65))
    page.paste(crop, (full.width + 25, 65))
    ImageDraw.Draw(page).text((12, 10), f'{len(ids)} known blockers from saved mesh samples and recorded nearest obstacles; required gap {required_margin * 1000:g} mm\nSaved RGB; red circles + IDs. Re-audit the full path after classification. No movement authorized.', fill='black')
    # Generic primitive directories recur; a source hash prevents old evidence
    # URLs from silently showing a later action. JPEG is served as image by Hub.
    name = args.report.parent.name + '-' + hashlib.sha256(arrays.read_bytes()).hexdigest()[:12] + '-all-path-blockers.jpg'
    page.save(args.report.parent / name)
    published = registry.ROOT / 'state/analysis' / identity.current_member()
    published.mkdir(parents=True, exist_ok=True)
    page.save(published / name)
    result = {
        'source_report': str(args.report),
        'review_source_report': str(review_source.resolve()),
        'source_arrays': str(arrays),
        'source_arrays_sha256': hashlib.sha256(arrays.read_bytes()).hexdigest(),
        'frame_unix_s': meta['frame_unix_s'],
        'blocking_points': len(records), 'margin_m': path['margin_m'], 'required_margin_m':required_margin,
        'sample_count': len(origins), 'points': records,
        'classification': 'requires visual review; no exclusion inferred',
        'limitation': 'Saved samples only; articulated archives can end at first refusal. Re-audit the full path after review; continuous motion is not certified.',
        'url': f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}',
    }
    output = args.report.parent / 'path_blockers.json'
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
