"""Bound a visually reviewed SAM exception to one stationary view, 2026-10-12.

No capture/motion imports. NPZ and PNG hashes bind reviewed evidence; current
state, age and prompts are revalidated before each fresh mask. A low SAM score
remains explicitly below the original heuristic even when review permits it.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_review(path, *, arm, camera, q_rad, positive_point, negative_point,
                    now=None):
    path = Path(path)
    data = json.loads(path.read_text())
    if data.get('schema') != 'stationary_cap_mask_review_v1':
        raise ValueError('Unknown mask review schema')
    if data.get('arm') != arm or data.get('camera') != camera:
        raise ValueError('Mask review arm/camera mismatch')
    q, saved = np.asarray(q_rad, float), np.asarray(data['q_rad'], float)
    if q.shape != (6,) or saved.shape != q.shape or not np.isfinite(q).all() or not np.isfinite(saved).all() or np.max(np.abs(q-saved)) > .0015:
        raise ValueError('Mask review belongs to a different stationary pose')
    for actual, key in [(positive_point, 'positive_point_raw_fractions'),
                        (negative_point, 'negative_point_raw_fractions')]:
        expected = data.get(key)
        if actual is None or expected is None:
            if actual is not None or expected is not None:
                raise ValueError('Mask review prompt mismatch')
        else:
            a, b = np.asarray(actual, float), np.asarray(expected, float)
            if a.shape != (2,) or b.shape != (2,) or not np.isfinite(a).all() or not np.isfinite(b).all() or not np.allclose(a, b, atol=1e-12, rtol=0):
                raise ValueError('Mask review prompt mismatch')
    age = (time.time() if now is None else now) - float(data['frame_unix_s'])
    if not np.isfinite(age) or not 0 <= age <= 900:
        raise ValueError('Mask review frame age is outside 0..900 seconds')
    if not isinstance(data.get('rationale'), str) or not data['rationale'].strip():
        raise ValueError('Mask review requires a semantic rationale')
    reference = Path(data['reference_npz'])
    rgb_path = Path(data['source_rgb_path'])
    if not reference.is_absolute(): reference = path.parent/reference
    if not rgb_path.is_absolute(): rgb_path = path.parent/rgb_path
    if sha(reference) != data['reference_npz_sha256'] or sha(rgb_path) != data['source_rgb_sha256']:
        raise ValueError('Reviewed mask/source image hash mismatch')
    with np.load(reference, allow_pickle=False) as archive:
        mask = np.asarray(archive[data['mask_key']])
    with Image.open(rgb_path) as image:
        shape = (image.height, image.width)
    if mask.shape != shape or not np.isfinite(mask).all() or not np.isin(mask, [0, 1]).all():
        raise ValueError('Reviewed mask shape or values invalid')
    mask = mask.astype(bool)
    if not 0 < mask.sum() <= .01*mask.size:
        raise ValueError('Reviewed mask is not cap-sized')
    return {'mask': mask, 'evidence': {
        'path': str(path.resolve()), 'review_sha256': sha(path),
        'reference_npz_sha256': data['reference_npz_sha256'],
        'source_rgb_sha256': data['source_rgb_sha256'],
        'age_s': age, 'rationale': data['rationale'],
        'max_joint_difference_rad': float(np.max(np.abs(q-saved))),
        'scope': 'same_stationary_pose_before_motion_only'}}


def reviewed_agreement(mask, review):
    reference = review['mask']
    if mask.shape != reference.shape:
        raise RuntimeError('Fresh and reviewed mask shapes differ')
    return float(np.count_nonzero(mask & reference)/np.count_nonzero(mask | reference))


def main():
    """Build review evidence from an already inspected offline SAM candidate."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--audit', type=Path, required=True)
    p.add_argument('--views', type=Path, required=True)
    p.add_argument('--candidate', type=int, required=True)
    p.add_argument('--rationale', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    audit, views = json.loads(a.audit.read_text()), json.loads(a.views.read_text())
    candidate = next(c for c in audit['sam_candidates'] if c['index'] == a.candidate)
    frame = next(f for f in views['frames'] if f['camera'] == 'side')
    if not views['stationary'] or abs(frame['frame_unix_s']-audit['after_frame_unix_s']) > 1e-6:
        raise ValueError('Reviewed image/state timestamps or stationary evidence disagree')
    reference, rgb = (a.audit.parent/f'candidate{a.candidate}.npz').resolve(), Path(frame['raw']).resolve()
    review = {'schema': 'stationary_cap_mask_review_v1', 'arm': views['after']['arm'],
        'camera': frame['camera'], 'q_rad': views['after']['q_rad'],
        'positive_point_raw_fractions': candidate['positive_raw_fractions'],
        'negative_point_raw_fractions': candidate['negative_raw_fractions'],
        'reference_npz': str(reference), 'reference_npz_sha256': sha(reference), 'mask_key': 'mask',
        'source_rgb_path': str(rgb), 'source_rgb_sha256': sha(rgb),
        'frame_unix_s': frame['frame_unix_s'], 'rationale': a.rationale,
        'reviewed_source_score': candidate['score'], 'original_score_threshold_pass': candidate['score'] >= .85}
    a.output.write_text(json.dumps(review, indent=2)+'\n')
    print(json.dumps(review, indent=2))


if __name__ == '__main__': main()
