"""Exact-pixel review of frozen obstacle evidence, reviewed 2026-10-12.

No robot commands or archive modifications. Current state is read from the caller's
arm object; only explicitly listed pixels can be removed. Fresh imagery/state and
an unchanged cloud hash bind a human's classification to one scene. This code
does not infer object identity or authorize motion, and never modifies guards.
"""
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from scipy.spatial import cKDTree


def _finite(value, shape, label):
    result = np.asarray(value, float)
    if result.shape != shape or not np.isfinite(result).all():
        raise ValueError(f'Invalid {label}')
    return result


def _fresh(timestamp, now, label, maximum_s=120):
    if not np.isfinite(timestamp) or not -2 <= now-float(timestamp) <= maximum_s:
        raise ValueError(f'{label} must be within {maximum_s} seconds')


def load_review(arm, camera, review):
    """Validate one explicit frozen-scene review and return its corrected cloud.

Required review keys: source_report (absolute), arrays_sha256, raw_pixels,
reviewed_views (capture_views report path). Pose tolerance 1 mrad, aperture .002.
Source RGB-D must be <=300 seconds; reviewed camera image <=120 seconds old.
"""
    if not isinstance(review, dict):
        review = json.loads(Path(review).read_text())
    source = Path(review['source_report'])
    if not source.is_absolute():
        raise ValueError('source_report must be absolute')
    original = json.loads(source.read_text())
    plan = original.get('error_report', original)
    path = plan['path']
    # Both public checks retain their own exact frozen evidence. Review the
    # actually refused articulated scene when the coarse translated path passed.
    if path.get('ok') is True and plan.get('sweep',{}).get('ok') is False:
        path=plan['sweep']
    if path.get('ok') is not False or plan.get('dispatch_attempted') is not False:
        raise ValueError('Requires original undispatched geometric refusal')
    if plan.get('arm') != arm.name or plan.get('camera') != camera or path.get('camera') != camera:
        raise ValueError('Review arm/camera mismatch')
    if plan['tool_profile'] != arm.profile['tool']:
        raise ValueError('Tool profile changed')
    now = time.time()
    current = _finite(arm.q(), (6,), 'current joint state')
    opening = float(arm.gripper())
    if not np.isfinite(opening) or not 0 <= opening <= 1:
        raise ValueError('Invalid current opening')
    start = _finite(plan['start_q'],(6,), 'source joint state')
    if np.max(abs(current-start)) > .001 or abs(opening-float(plan['opening_ratio'])) > .002:
        raise ValueError('State differs from original refusal')
    views_path = Path(review['reviewed_views'])
    views = json.loads(views_path.read_text())
    if views.get('kind') != 'stationary_multicamera_RGB_review' or views.get('stationary') is not True:
        raise ValueError('Requires stationary capture_views review')
    for key in ('before','after'):
        state = views[key]
        if state.get('arm') != arm.name:
            raise ValueError('Reviewed views arm mismatch')
        q = _finite(state['q_rad'],(6,), 'reviewed joint state')
        ratio = float(state['gripper_ratio'])
        if not np.isfinite(ratio) or np.max(abs(current-q)) > .001 or abs(opening-ratio) > .002:
            raise ValueError('State differs from reviewed views')
    frames = [f for f in views.get('frames',[]) if f.get('camera') == camera and f.get('raw') and f.get('image')]
    if not frames:
        raise ValueError('Reviewed views lack requested camera images')
    _fresh(max(float(f['frame_unix_s']) for f in frames),now,'Reviewed image')
    arrays = Path(path['refusal_evidence']['arrays_path'])
    digest = hashlib.sha256(arrays.read_bytes()).hexdigest()
    if digest != review['arrays_sha256']:
        raise ValueError('Frozen arrays hash mismatch')
    meta = json.loads(arrays.with_suffix('.json').read_text())
    if meta.get('arm') != arm.name or meta.get('camera') != camera:
        raise ValueError('Frozen metadata arm/camera mismatch')
    _fresh(float(meta['frame_unix_s']),now,'Frozen RGB-D evidence',300)
    if abs(float(meta['frame_unix_s'])-float(path['frame_unix_s'])) > .001:
        raise ValueError('Source report and archive frame mismatch')
    with np.load(arrays,allow_pickle=False) as bundle:
        cloud = np.asarray(bundle['cloud'],float).copy()
        rgb = bundle['rgb'].copy()
        transform = _finite(bundle['transform'],(4,4),'transform').copy()
    if cloud.ndim != 2 or cloud.shape[1] != 3 or not len(cloud) or not np.isfinite(cloud).all():
        raise ValueError('Invalid frozen cloud')
    intrinsics = _finite(meta['intrinsics'],(4,),'intrinsics')
    if np.any(intrinsics[:2] <= 0):
        raise ValueError('Invalid focal length')
    local = (cloud-transform[:3,3]) @ np.linalg.inv(transform[:3,:3]).T
    if np.any(local[:,2] <= 0):
        raise ValueError('Frozen cloud contains points behind camera')
    uv = local[:,:2]/local[:,2,None]*intrinsics[:2]+intrinsics[2:]
    requested = np.asarray(review['raw_pixels'],float)
    if requested.ndim != 2 or requested.shape[1] != 2 or not len(requested) or not np.isfinite(requested).all():
        raise ValueError('Explicit finite pixel list required')
    removed = []
    for pixel in requested:
        matches = np.flatnonzero(np.linalg.norm(uv-pixel,axis=1) <= .01)
        if len(matches) != 1 or int(matches[0]) in removed:
            raise ValueError('Each reviewed pixel must identify one unique cloud point; duplicates forbidden')
        removed.append(int(matches[0]))
    keep = np.ones(len(cloud),bool)
    keep[removed] = False
    if not keep.any():
        raise ValueError('Review must leave a nonempty obstacle cloud')
    plane = path['table_contact']['plane']
    _finite(plane['normal'],(3,),'support normal')
    if not np.isfinite(plane['offset_m']):
        raise ValueError('Invalid support offset')
    return {'cloud': cloud[keep], 'rgb': rgb, 'transform': transform,
            'intrinsics': intrinsics.tolist(), 'plane': plane,
            'source_report': str(source), 'source_arrays': str(arrays),
            'frame_unix_s': float(meta['frame_unix_s']),
            'original_refusal': path, 'original_path':plan['path'], 'reviewed_views': str(views_path),
            'evidence': {'arrays_sha256': digest, 'removed_indices': removed,
                         'removed_raw_pixels': uv[removed].tolist(),
                         'removed_robot_points_m': cloud[removed].tolist(),
                         'removed_count': len(removed), 'remaining_count': int(keep.sum()),
                         'source_age_s': now-float(meta['frame_unix_s']),
                         'classification': 'caller_reviewed_pixels_only_no_automatic_object_identity'}}


def audit(cloud, origins, rotations, tool_local, margin_m=.02):
    """Exact all-vertex/cloud sweep with a sampled-travel clearance allowance.

The allowance is maximum corresponding vertex displacement between adjacent
provided poses. It is not a certified bound on an unsampled joint-curve excursion.
Every supplied cloud point participates in the exact nearest-neighbor tree.
"""
    cloud, origins, rotations, tool = [np.asarray(v,float) for v in (cloud,origins,rotations,tool_local)]
    for points,label in ((cloud,'cloud'),(origins,'origins'),(tool,'tool')):
        if points.ndim != 2 or points.shape[1] != 3 or not len(points) or not np.isfinite(points).all():
            raise ValueError(f'Invalid {label}')
    if rotations.shape != (len(origins),3,3) or not np.isfinite(rotations).all():
        raise ValueError('Invalid rotations')
    if not np.allclose(rotations@rotations.transpose(0,2,1),np.eye(3),atol=1e-6) or not np.allclose(np.linalg.det(rotations),1,atol=1e-6):
        raise ValueError('Rotations must be proper orthonormal matrices')
    if not np.isfinite(margin_m) or margin_m < 0:
        raise ValueError('Invalid margin')
    tree = cKDTree(cloud)
    previous = None
    allowance = 0.
    samples = []
    for i,(p,r) in enumerate(zip(origins,rotations)):
        world = tool@r.T+p
        if previous is not None:
            allowance = max(allowance,float(np.linalg.norm(world-previous,axis=1).max()))
        distances,indices = tree.query(world,eps=0)
        vertex = int(np.argmin(distances))
        samples.append({'sample': i, 'clearance_m': float(distances[vertex]),
                        'tool_vertex': vertex, 'cloud_index': int(indices[vertex]),
                        'tool_point_m': world[vertex].tolist(),
                        'obstacle_point_m': cloud[indices[vertex]].tolist()})
        previous = world
    minimum = min(samples,key=lambda item:item['clearance_m'])
    required = float(margin_m+allowance)
    return {'ok': minimum['clearance_m'] >= required,
            'minimum_clearance_m': minimum['clearance_m'], 'minimum_index': minimum['sample'],
            'minimum': minimum, 'margin_m': margin_m,
            'sampled_vertex_travel_allowance_m': allowance, 'required_clearance_m': required,
            'samples': samples, 'cloud_points': len(cloud), 'tool_vertices': len(tool),
            'limitation': 'Exact sampled mesh vertices versus visible frozen cloud; unsampled trajectories, full arm, and hidden surfaces not certified.'}
