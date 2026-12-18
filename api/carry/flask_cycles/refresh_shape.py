"""Reobserve an unchanged reviewed silhouette without actuating, 2026-10-13.

Preserves the semantic review's provenance. Reuse is conditional on unchanged
measured pose/aperture, calibration, and local RGB continuity; it does not infer
object identity or certify hidden geometry. Any change needs a new image review.
"""
import argparse
import json
from pathlib import Path
from live_observation import LiveObserver, sha_file
from workflow import atomic_json, digest


def refresh(hub_root, profile_path, original_path, output):
    original_path, output = Path(original_path), Path(output)
    original = json.loads(original_path.read_text())
    reference = Path(original['observer_json'])
    if sha_file(reference) != original['observer_sha256']:
        raise ValueError('Original observation hash changed')
    old = json.loads(reference.read_text())
    observer = LiveObserver(hub_root, json.loads(Path(profile_path).read_text()), output.parent/'shape_refresh')
    fresh = observer.observe_after_review({'id': digest(original), 'current_observation': old})
    if fresh['stop_requested'] or not fresh['review_continuity']['scene_unchanged']:
        atomic_json(output.with_suffix('.refused.json'), fresh)
        raise ValueError('Scene or stop changed; a new visual review is required')
    if old['calibration'] != fresh['calibration'] or old['scene_revision'] != fresh['scene_revision']:
        raise ValueError('Camera or scene calibration changed')
    frame = next(f for f in fresh['frames'] if f['camera'] == original['camera'])
    result = {**original, 'observer_json': fresh['capture']['report_path'],
        'observer_sha256': sha_file(fresh['capture']['report_path']),
        'frame_id': frame['frame_id'], 'raw_sha256': frame['raw_sha256'],
        'original_semantic_review': {'path': str(original_path.resolve()), 'sha256': sha_file(original_path)},
        'refresh_method': 'New RGB and measured-state continuity; original semantic judgment preserved',
        'continuity': fresh['review_continuity']}
    atomic_json(output, result)
    return {'shape': str(output), 'current_image': frame['url'],
            'observation': fresh['capture']['report_path'], 'native_views': fresh['native_views_report']}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', required=True)
    p.add_argument('--profile', required=True)
    p.add_argument('--original', required=True)
    p.add_argument('--output', required=True)
    a = p.parse_args()
    print(json.dumps(refresh(a.hub_root, a.profile, a.original, a.output)))
