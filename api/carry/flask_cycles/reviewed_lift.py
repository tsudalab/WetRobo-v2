"""Bounded lift after exact-pixel articulated-depth review, 2026-10-13.

Prepare is read-only; execute is explicit and durably claimed once. A native
coarse or articulated geometric refusal is retained verbatim. Only reviewed frozen pixels are removed; every
remaining point is re-audited against the complete mounted tool at current
nominal poses. Native lease/workspace/tracking/torque and contact guards remain.
No target relocalization is attempted while fingers intentionally occlude it.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np

from workflow import atomic_json
from live_observation import LiveObserver, compare_rgb


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def review_source(source):
    """Select actual refused geometry; workspace violations are never reviewable."""
    if source.get('dispatch_attempted') is not False or not source.get('pose', {}).get('valid'):
        raise ValueError('Requires an undispatched valid Cartesian pose')
    path = source['path']
    # A prior reviewed preview retains its exact remaining cloud and provenance;
    # another review can classify newly exposed blockers without restoring or
    # silently removing any other points. Its source timestamp is unchanged.
    previous_sweep = source.get('sweep') or {}
    if (source.get('kind') == 'reviewed_exact_pixel_lift' and source.get('reviewed_pixels')
            and previous_sweep.get('reasons') == ['tool_obstacle_clearance']):
        return {'kind': 'articulated_sweep', 'geometry': previous_sweep,
                'arrays_path': previous_sweep['evidence']['arrays_path'],
                'metadata_path': previous_sweep['evidence']['metadata_path'],
                'opening_ratio': previous_sweep['opening_ratio']}
    if path.get('ok') is False:
        segments = path.get('segments', [])
        if not segments or any(s.get('inside_workspace') is not True for s in segments):
            raise ValueError('Workspace refusal is not a pixel classification exception')
        arrays = Path(path['refusal_evidence']['arrays_path'])
        return {'kind': 'native_path', 'geometry': path, 'arrays_path': str(arrays),
                'metadata_path': str(arrays.with_suffix('.json')),
                'opening_ratio': path['gripper_opening_ratio']}
    sweep = source.get('sweep') or {}
    if path.get('ok') is not True or sweep.get('reasons') != ['tool_obstacle_clearance']:
        raise ValueError('Only isolated geometric obstacle-depth refusal is reviewable')
    return {'kind': 'articulated_sweep', 'geometry': sweep,
            'arrays_path': sweep['evidence']['arrays_path'],
            'metadata_path': sweep['evidence'].get('metadata_path'),
            'opening_ratio': sweep['opening_ratio']}


def corrected_cloud(bundle, review):
    """Remove only unique explicitly reviewed raw pixels; retain all others."""
    if review.get('classification') not in ('visually_reviewed_phantom_or_robot_self_depth',
            'reviewed_background_depth_and_permitted_target_contact',
            'attached_target_permitted_contact') or not review.get('reason'):
        raise ValueError('Explicit attributed pixel classification/reason required')
    cloud, transform = bundle['cloud'], bundle['transform']
    cam = (cloud-transform[:3, 3])@np.linalg.inv(transform[:3, :3]).T
    intrinsics = bundle['intrinsics']
    uv = cam[:, :2]/cam[:, 2, None]*intrinsics[:2]+intrinsics[2:]
    pixels = np.asarray(review['raw_pixels'], dtype=float)
    if pixels.ndim != 2 or pixels.shape[1] != 2 or not len(pixels) or not np.isfinite(pixels).all():
        raise ValueError('Finite exact raw-pixel list required')
    removed = []
    for point in pixels:
        match = np.flatnonzero(np.linalg.norm(uv-point, axis=1) < .01)
        if len(match) != 1 or int(match[0]) in removed:
            raise ValueError('Each reviewed pixel must identify one unique point, no duplicates')
        removed.append(int(match[0]))
    keep = np.ones(len(cloud), dtype=bool); keep[removed] = False
    if not keep.any():
        raise ValueError('Review must leave an obstacle cloud')
    return cloud[keep], {'removed_indices': removed, 'raw_pixels': pixels.tolist(),
                         'removed_count': len(removed), 'remaining_count': int(keep.sum()),
                         'classification': review['classification'], 'reason': review['reason']}


def run(spec, folder, execute=False):
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, spec['hub_root'])
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub import clearance, contact_seek_review, motion
    from scipy.spatial.transform import Rotation
    from PIL import Image
    from validate_pose import plan_pose, nominal_commands, _pose
    from finish_grasp import capture, retreat_goal, validate_review
    from settled_observation import attach_settled_observation
    source = json.loads(Path(spec['source_report']).read_text())
    review = json.loads(Path(spec['review']).read_text())
    views = json.loads(Path(spec['reviewed_views']).read_text())
    profile = json.loads(Path(spec['observer_profile']).read_text())
    observer = LiveObserver(spec['hub_root'], profile, folder/'observations')
    arm, camera = observer.arm, profile['metric_camera']
    # Observer Arm deliberately has no auth; the public execution adapter loads
    # only the current workspace member's own token when execution is requested.
    if execute:
        arm = motion.Arm(profile['physical_arm'])
    report = {'before': arm.state(), 'dispatch_attempted': False,
              'source_report': spec['source_report'], 'source_sha256': sha(spec['source_report']),
              'review': review, 'kind': 'reviewed_exact_pixel_lift'}
    guard = None
    try:
        selected = review_source(source)
        geometry = selected['geometry']
        report['original_refusal'] = {'kind': selected['kind'], 'geometry': geometry}
        if source['before']['arm'] != arm.name or geometry['camera'] != camera:
            raise ValueError('Source arm/camera mismatch')
        if arm.profile['tool'] != source['pose']['tool_profile']:
            raise ValueError('Runtime tool changed')
        if np.max(abs(arm.q()-source['before']['q_rad'])) > .001 or abs(arm.gripper()-selected['opening_ratio']) > .002:
            raise ValueError('Source pose/aperture changed')
        age = time.time()-geometry['frame_unix_s']
        if not 0 <= age <= 300:
            raise ValueError('Frozen source exceeded 300 seconds; obtain a new refusal')
        if not review.get('reviewed_by') or not 0 <= time.time()-review['reviewed_at_s'] <= 120:
            raise ValueError('Fresh attributed review required')
        arrays = Path(selected['arrays_path'])
        if sha(arrays) != review['arrays_sha256']:
            raise ValueError('Exact reviewed archive changed')
        if review.get('source_report_sha256') and review['source_report_sha256'] != report['source_sha256']:
            raise ValueError('Reviewed source report changed')
        with np.load(arrays, allow_pickle=False) as saved:
            bundle = {name: saved[name].copy() for name in saved.files}
        if selected['kind'] == 'native_path':
            metadata_path = Path(selected['metadata_path'])
            if review.get('metadata_sha256') != sha(metadata_path):
                raise ValueError('Native frozen metadata requires exact reviewed hash')
            meta = json.loads(metadata_path.read_text())
            if (meta.get('arm') != arm.name or meta.get('camera') != camera or
                    abs(meta['frame_unix_s']-geometry['frame_unix_s']) > .001):
                raise ValueError('Native archive metadata does not match source camera/frame')
            bundle['intrinsics'] = np.asarray(meta['intrinsics'], dtype=float)
        calibration = json.loads((Path(spec['hub_root'])/'registry/calibration'/(camera+'.json')).read_text())
        if not calibration.get('accepted') or not np.allclose(bundle['transform'], calibration['T_robot_camera'], atol=1e-9, rtol=0):
            raise ValueError('Current accepted calibration differs from frozen scene')
        report['view_validation'] = validate_review(views, arm.q(), arm.name, time.time(), camera)
        observed = observer.observe(after_s=review['reviewed_at_s'])
        if (observed['stop_requested'] or not observed['lease'].get('own_token_confirmed') or
                not observed['capture']['stationary'] or not observed['publication']['available']):
            raise ValueError('Fresh stationary published evidence and own lease required')
        raw = next(f for f in observed['frames'] if f['camera'] == camera)
        image = np.asarray(Image.open(raw['raw_path']).convert('RGB'))
        report['rgb_continuity'] = compare_rgb(bundle['rgb'], image, profile['review_rgb_continuity_policy'])
        if not report['rgb_continuity']['unchanged']:
            raise ValueError('RGB scene changed since exact frozen review')
        report['before_observation'] = observed['capture']['report_path']
        cloud, report['reviewed_pixels'] = corrected_cloud(bundle, review)
        up = np.asarray(arm.profile['frame']['vertical_m'], dtype=float); up /= np.linalg.norm(up)
        report['jaw_before'] = clearance.jaw_point(arm)
        distance = float(spec['lift_m'])
        if not .03 <= distance <= .1:
            raise ValueError('Bounded 30–100 mm vertical lift required')
        goal, axis = retreat_goal(report['jaw_before']['jaw_point_m'], arm.ee(),
            arm.profile['tool']['jaw_point_link6_m'], up, None, distance)
        plan = plan_pose(arm, goal, axis); report['pose'] = plan
        if not plan['valid']:
            raise ValueError('Current public Cartesian pose plan invalid')
        commands, _, _ = nominal_commands(plan['start_q'], plan['predicted_q'],
            plan['duration_s_per_segment'], motion.MAX_SEGMENT_RAD, motion.DEADBAND_RAD)
        poses = [_pose(arm, q) for q in commands]
        origins = np.asarray([p[0] for p in poses])
        fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
        mount = Rotation.from_euler('z', arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
        rotations = np.asarray([p[1]@fixed@mount for p in poses])
        arm.ik.update_configuration(arm.q())
        tool = clearance.tool_model(arm.gripper())
        report['sweep'] = contact_seek_review.audit(cloud, origins, rotations,
            tool, margin_m=max(.02, geometry['margin_m']))
        workspace = bool(np.all(origins >= arm.wmin) and np.all(origins <= arm.wmax))
        report['sweep'].update(camera=camera, frame_unix_s=geometry['frame_unix_s'],
            opening_ratio=arm.gripper(), sampling_allowance_m=report['sweep']['sampled_vertex_travel_allowance_m'],
            reasons=([] if report['sweep']['ok'] else ['tool_obstacle_clearance'])+
                    ([] if workspace else ['intermediate_flange_outside_workspace']))
        archive = folder/'corrected-current-sweep.npz'
        np.savez_compressed(archive, q=commands, origins=origins, rotations=rotations,
            tool_local=tool, cloud=cloud, intrinsics=bundle['intrinsics'],
            rgb=bundle['rgb'], transform=bundle['transform'])
        report['sweep']['evidence'] = {'arrays_path': str(archive.resolve()),
                                    'metadata_path': str(archive.with_suffix('.json').resolve())}
        atomic_json(archive.with_suffix('.json'), {'arm': arm.name, 'camera': camera,
            'frame_unix_s': geometry['frame_unix_s'], 'intrinsics': bundle['intrinsics'].tolist(),
            'source_arrays': str(arrays), 'source_arrays_sha256': review['arrays_sha256'],
            'removed_pixels': report['reviewed_pixels'], 'sweep': report['sweep']})
        report['path'] = {'ok': bool(report['sweep']['ok'] and workspace),
            'camera': camera, 'workspace_ok': workspace, 'original_native_path': source['path'],
            'corrected_full_tool_audit': report['sweep'], 'classification': review['classification']}
        if not report['path']['ok']:
            raise ValueError('Unreviewed obstacles or workspace still block the full current lift')
        report['image_before'] = capture(camera, folder, 'reviewed-lift-before')
        if execute:
            lease, stop = observer._lease_and_stop()
            if stop or not lease.get('own_token_confirmed'):
                raise ValueError('Stop or lease change before dispatch')
            if (np.max(abs(arm.q()-plan['start_q'])) > .001 or
                    abs(arm.gripper()-plan['opening_ratio']) > .002 or
                    time.time()-geometry['frame_unix_s'] > 300):
                raise ValueError('State/source changed during complete sweep audit')
            claim = folder.parent/'execute.claim.json'
            with claim.open('x') as stream:
                json.dump({'source_sha256': report['source_sha256'], 'created_at_s': time.time()}, stream)
                stream.flush()
                import os
                os.fsync(stream.fileno())
            report['dispatch_attempted'] = True
            with arm.tabletop_contact('retreat') as guard:
                report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.0015, passes=1)
            report['jaw_after'] = clearance.jaw_point(arm)
            change = np.asarray(report['jaw_after']['jaw_point_m'])-report['jaw_before']['jaw_point_m']
            rise = float(change@up)
            report['measured_jaw_retreat'] = {'vertical_m': rise,
                'lateral_m': float(np.linalg.norm(change-up*rise)), 'requested_vertical_m': distance}
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if guard is not None:
            report['contact_load'] = guard.report()
        attach_settled_observation(report, arm, lambda: capture(camera, folder, 'reviewed-lift-after'))
        atomic_json(folder/'report.json', report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__); sub = p.add_subparsers(dest='operation', required=True)
    prepare = sub.add_parser('prepare')
    for field in ('hub-root', 'source-report', 'review', 'reviewed-views', 'observer-profile', 'output'):
        prepare.add_argument('--'+field, type=Path, required=True)
    prepare.add_argument('--lift-m', type=float, default=.05)
    execute = sub.add_parser('execute'); execute.add_argument('--prepared', type=Path, required=True)
    preview = sub.add_parser('preview'); preview.add_argument('--prepared', type=Path, required=True)
    preview.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if a.operation == 'prepare':
        spec = {k: str(v.resolve()) if isinstance(v, Path) else v for k, v in vars(a).items() if k not in ('operation', 'output')}
        a.output.mkdir(parents=True, exist_ok=False)
        spec['input_sha256'] = {spec[k]: sha(spec[k]) for k in ('source_report', 'review', 'reviewed_views', 'observer_profile')}
        atomic_json(a.output/'prepared.json', spec)
        report = run(spec, a.output/'preview')
    else:
        spec = json.loads(a.prepared.read_text())
        for path, expected in spec['input_sha256'].items():
            if sha(path) != expected:
                raise ValueError('Prepared evidence changed')
        if (a.prepared.parent/'execute.claim.json').exists():
            raise ValueError('Previous dispatch outcome must be reconciled; no replay')
        report = (run(spec, a.output, execute=False) if a.operation == 'preview' else
                  run(spec, a.prepared.parent/'execute', execute=True))
    print(json.dumps({k: report.get(k) for k in ('error', 'dispatch_attempted', 'before_observation', 'measured_jaw_retreat')}))
    if report.get('error'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
