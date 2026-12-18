"""Bind an explicitly viewed raw-image polygon to live observer evidence, 2026-10-13.

This records caller semantic review only; it neither discovers object geometry
nor grants movement. The translation adapter checks freshness and measured pose.
"""
import argparse
import json
from pathlib import Path
from live_observation import sha_file
from workflow import atomic_json


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--polygon', type=Path, required=True,
                   help='JSON with raw_normalized_polygon and explicit semantic review fields')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    obs = json.loads(a.observation.read_text())
    review = json.loads(a.polygon.read_text())
    camera = obs['calibration']['camera']
    frame = next(f for f in reversed(obs['frames']) if f['camera'] == camera)
    if a.output.exists():
        raise ValueError('Do not overwrite prior review')
    for key in ('complete_object_enclosed', 'occluded_parts_enclosed', 'rigid_no_slip_reviewed'):
        if review.get(key) is not True:
            raise ValueError('Explicit reviewed assumption missing: ' + key)
    if not review.get('reason') or not review.get('reviewed_by'):
        raise ValueError('Attributed review required')
    atomic_json(a.output, {**review, 'observer_json': str(a.observation.resolve()),
        'observer_sha256': sha_file(a.observation), 'camera': camera,
        'frame_id': frame['frame_id'], 'raw_sha256': frame['raw_sha256']})
    print(json.dumps({'review': str(a.output), 'hardware_actions': False}))


if __name__ == '__main__':
    main()
