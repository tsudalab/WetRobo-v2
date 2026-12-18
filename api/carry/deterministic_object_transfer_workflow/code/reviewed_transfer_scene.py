"""Frozen exact-pixel scene correction for guarded transfers, 2026-10-13.

Only an attributed review removes points. This module reads hardware but never
actuates; caller must audit both tool and payload against its identical cloud.
"""
import json
from pathlib import Path
import time
import numpy as np
from reviewed_lift import review_source, corrected_cloud, sha
from live_observation import LiveObserver, compare_rgb
from workflow import atomic_json


def check_binding(source, selected, review, arm, camera, now):
    geometry = selected['geometry']
    if source['before']['arm'] != arm.name or geometry['camera'] != camera:
        raise ValueError('Reviewed scene arm/camera mismatch')
    if source['pose']['tool_profile'] != arm.profile['tool']:
        raise ValueError('Reviewed runtime tool changed')
    if np.max(abs(arm.q()-source['before']['q_rad'])) > .001 or abs(arm.gripper()-selected['opening_ratio']) > .002:
        raise ValueError('Reviewed source pose/aperture changed')
    if not 0 <= now-geometry['frame_unix_s'] <= 300:
        raise ValueError('Frozen source exceeded 300 seconds; obtain fresh refusal')
    if not review.get('reviewed_by') or not 0 <= now-review['reviewed_at_s'] <= 120:
        raise ValueError('Fresh attributed scene review required')


def load_reviewed_scene(arm, camera, review_path, views_path, hub_root, output):
    from PIL import Image
    from finish_grasp import validate_review
    review = json.loads(Path(review_path).read_text())
    source_path = Path(review['source_report'])
    source = json.loads(source_path.read_text())
    selected = review_source(source)
    check_binding(source, selected, review, arm, camera, time.time())
    if review.get('source_report_sha256') != sha(source_path):
        raise ValueError('Reviewed source report hash mismatch')
    arrays_path = Path(selected['arrays_path'])
    if review.get('arrays_sha256') != sha(arrays_path):
        raise ValueError('Reviewed cloud archive hash mismatch')
    with np.load(arrays_path, allow_pickle=False) as saved:
        bundle = {key: saved[key].copy() for key in saved.files}
    if selected['kind'] == 'native_path':
        metadata = Path(selected['metadata_path'])
        if review.get('metadata_sha256') != sha(metadata):
            raise ValueError('Reviewed native metadata hash mismatch')
        meta = json.loads(metadata.read_text())
        if (meta.get('arm') != arm.name or meta.get('camera') != camera or
                abs(meta['frame_unix_s']-selected['geometry']['frame_unix_s']) > .001):
            raise ValueError('Frozen native metadata mismatch')
        bundle['intrinsics'] = np.asarray(meta['intrinsics'])
    profile = json.loads(Path(review['observer_profile']).read_text())
    if profile['physical_arm'] != arm.name or profile['metric_camera'] != camera:
        raise ValueError('Observer profile arm/camera mismatch')
    observer = LiveObserver(str(hub_root), profile, Path(output)/'review-observations')
    calibration_path = Path(hub_root)/'registry/calibration'/(camera+'.json')
    calibration = json.loads(calibration_path.read_text())
    if not calibration.get('accepted') or not np.allclose(bundle['transform'], calibration['T_robot_camera'], atol=1e-9, rtol=0):
        raise ValueError('Frozen scene calibration changed')
    validation = validate_review(json.loads(Path(views_path).read_text()), arm.q(), arm.name, time.time(), camera)
    observed = observer.observe(after_s=review['reviewed_at_s'])
    if (observed['stop_requested'] or not observed['lease'].get('own_token_confirmed') or
            not observed['capture']['stationary'] or not observed['publication']['available']):
        raise ValueError('Fresh stationary published observation on own lease required')
    raw = next(frame for frame in observed['frames'] if frame['camera'] == camera)
    current = np.asarray(Image.open(raw['raw_path']).convert('RGB'))
    continuity = compare_rgb(bundle['rgb'], current, profile['review_rgb_continuity_policy'])
    if not continuity['unchanged']:
        raise ValueError('Frozen reviewed RGB scene changed')
    cloud, pixels = corrected_cloud(bundle, review)
    evidence = {'source_report': str(source_path.resolve()), 'source_report_sha256': sha(source_path),
        'source_arrays': str(arrays_path.resolve()), 'source_arrays_sha256': sha(arrays_path),
        'original_refusal': selected['geometry'], 'reviewed_pixels': pixels,
        'rgb_continuity': continuity, 'view_validation': validation,
        'before_observation': observed['capture']['report_path'], 'review': review}
    def revalidate():
        check_binding(source, selected, review, arm, camera, time.time())
        lease, stop = observer._lease_and_stop()
        if stop or not lease.get('own_token_confirmed'):
            raise ValueError('Stop or own lease changed before dispatch')
        latest = json.loads(calibration_path.read_text())
        if not latest.get('accepted') or not np.allclose(bundle['transform'], latest['T_robot_camera'], atol=1e-9, rtol=0):
            raise ValueError('Calibration changed during corrected audit')
    return {'bundle': bundle, 'cloud': cloud, 'evidence': evidence,
            'geometry': selected['geometry'], 'revalidate': revalidate}


def audit_current_tool(arm, plan, scene, output):
    from hub import clearance, contact_seek_review, motion
    from scipy.spatial.transform import Rotation
    from validate_pose import nominal_commands, _pose
    commands, _, _ = nominal_commands(plan['start_q'], plan['predicted_q'],
        plan['duration_s_per_segment'], motion.MAX_SEGMENT_RAD, motion.DEADBAND_RAD)
    poses = [_pose(arm, q) for q in commands]
    origins = np.asarray([pose[0] for pose in poses])
    fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
    mount = Rotation.from_euler('z', arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
    rotations = np.asarray([pose[1]@fixed@mount for pose in poses])
    arm.ik.update_configuration(arm.q())
    tool = clearance.tool_model(arm.gripper())
    geometry, bundle = scene['geometry'], scene['bundle']
    sweep = contact_seek_review.audit(scene['cloud'], origins, rotations, tool,
        margin_m=max(.02, geometry['margin_m']))
    workspace = bool(np.all(origins >= arm.wmin) and np.all(origins <= arm.wmax))
    sweep.update(camera=geometry['camera'], frame_unix_s=geometry['frame_unix_s'],
        opening_ratio=arm.gripper(), sampling_allowance_m=sweep['sampled_vertex_travel_allowance_m'],
        reasons=([] if sweep['ok'] else ['tool_obstacle_clearance'])+
            ([] if workspace else ['intermediate_flange_outside_workspace']))
    arrays = dict(q=commands, origins=origins, rotations=rotations, tool_local=tool,
        cloud=scene['cloud'], rgb=bundle['rgb'], intrinsics=bundle['intrinsics'], transform=bundle['transform'])
    archive = Path(output)/'corrected-current-sweep.npz'
    np.savez_compressed(archive, **arrays)
    sweep['evidence'] = {'arrays_path': str(archive.resolve()), 'metadata_path': str(archive.with_suffix('.json').resolve())}
    atomic_json(archive.with_suffix('.json'), {**scene['evidence'], 'sweep': sweep})
    path = {'ok': bool(sweep['ok'] and workspace), 'camera': geometry['camera'],
        'workspace_ok': workspace, 'original_native_refusal': geometry, 'corrected_full_tool_audit': sweep}
    return path, sweep, arrays


def payload_candidates(scene, vertices, origin, rotation, jaw, output):
    """Publish original-cloud interior candidates for review; exclude nothing."""
    from scipy.spatial import ConvexHull
    bundle = scene['bundle']; cloud = bundle['cloud']
    local = (cloud-origin)@rotation
    hull = ConvexHull(vertices)
    indices = np.flatnonzero(np.max(local@hull.equations[:, :3].T+hull.equations[:, 3], axis=1) <= 0)
    cam = (cloud-bundle['transform'][:3, 3])@np.linalg.inv(bundle['transform'][:3, :3]).T
    uv = cam[:, :2]/cam[:, 2, None]*bundle['intrinsics'][:2]+bundle['intrinsics'][2:]
    result = {'source_report': scene['evidence']['source_report'], 'classification': 'unreviewed_candidates_only',
        'source_arrays': scene['evidence']['source_arrays'], 'cloud_indices': indices.tolist(),
        'raw_uv': uv[indices].tolist(), 'points_robot_m': cloud[indices].tolist(),
        'jaw_distance_m': np.linalg.norm(cloud[indices]-jaw, axis=1).tolist(), 'removed_count': 0}
    atomic_json(Path(output)/'payload-interior-candidates.json', result)
    return result
