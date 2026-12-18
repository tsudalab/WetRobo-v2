"""Read-only live workflow evidence and review continuity, 2026-10-13.

Uses hub camera snapshots, registered calibration and arm readings. Never acquires
a lease or issues an actuator command. Image similarity is an advisory continuity
check, not object identity, support, grasp success, or metric object localization.
Thresholds are explicit policy hypotheses; validate them on each camera/site.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
import urllib.request

import numpy as np
from PIL import Image, ImageFilter

from workflow import atomic_json, digest


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def commissioning_profile(hub_root, arm, owner, camera):
    """Read site facts now; all other numerical bounds below are policy hypotheses."""
    root = Path(hub_root)
    arm_path = root/'arms'/(arm+'.json')
    facts = json.loads(arm_path.read_text())
    vertical = np.asarray(facts['frame']['vertical_m'], dtype=float)
    vertical /= np.linalg.norm(vertical)
    return {'physical_arm': arm, 'owner': owner, 'required_cameras': [camera],
        'metric_camera': camera, 'vertical_robot': vertical.tolist(),
        'scene_revision': digest({'arm_profile': sha_file(arm_path),
                                  'devices': sha_file(root/'registry/devices.json')}),
        'frame_max_age_s': 15., 'frame_max_skew_s': 2.,
        'reasoning_max_age_s': 120., 'review_q_tolerance_rad': .0015,
        'review_gripper_tolerance_ratio': .01,
        'image_min_mean_255': 10., 'image_min_spread_255': 5.,
        'target_uncertainty_max_m': .025, 'target_move_threshold_m': .01,
        'goal_tolerance_m': .015, 'min_lift_m': .025, 'motion_agreement_m': .015,
        'support_tolerance_m': .008, 'safe_open_clearance_m': .04,
        'max_grasp_retries': 2, 'max_replans': 3,
        'review_rgb_continuity_policy': {'tile_px': 32, 'pixel_difference_255': 25,
            'max_tile_changed_fraction': .2, 'max_tile_mean_difference_255': 8,
            'blur_radius_px': 1},
        'policy_provenance': 'Provisional bounds for commissioning, not measured sensor accuracy. '
            'Vertical only is read and normalized from current arm registry. Scene revision '
            'identifies arm/device configuration; separate RGB comparison checks review continuity.',
        'runtime_facts_source': str(arm_path), 'created_at_s': time.time()}


def image_quality(rgb, policy):
    """Global black/flat-frame screen only; does not establish target visibility."""
    gray = np.asarray(Image.fromarray(rgb).convert('L'), dtype=float)
    low, high = np.percentile(gray, [5, 95])
    mean = float(gray.mean())
    spread = float(high-low)
    return {'usable': bool(mean >= policy['image_min_mean_255'] and
                           spread >= policy['image_min_spread_255']),
            'mean_255': mean, 'p95_minus_p05_255': spread,
            'scope': 'global exposure/contrast only; target visibility unknown'}


def compare_rgb(before, after, policy):
    """Compare native-resolution tiles so local motion is not diluted globally.

    No registration, resizing, or brightness normalization: these could hide a
    moved camera or transparent object. Tiny/subthreshold changes remain possible;
    all bounds and measured scores are recorded. Reject absent/invalid bounds.
    """
    required = ('tile_px', 'pixel_difference_255', 'max_tile_changed_fraction',
                'max_tile_mean_difference_255', 'blur_radius_px')
    if any(k not in policy for k in required):
        raise ValueError('Explicit continuity policy required: '+', '.join(required))
    if (type(policy['tile_px']) is not int or not 4 <= policy['tile_px'] <= 128 or
            not 0 <= policy['pixel_difference_255'] <= 255 or
            not 0 <= policy['max_tile_changed_fraction'] <= 1 or
            not 0 <= policy['max_tile_mean_difference_255'] <= 255 or
            not 0 <= policy['blur_radius_px'] <= 2):
        raise ValueError('Invalid RGB continuity policy')
    if before.shape != after.shape or before.ndim != 3 or before.shape[2] != 3:
        return {'unchanged': False, 'reason': 'image_dimensions_changed'}
    radius = policy['blur_radius_px']
    a = np.asarray(Image.fromarray(before).filter(ImageFilter.GaussianBlur(radius)), dtype=float)
    b = np.asarray(Image.fromarray(after).filter(ImageFilter.GaussianBlur(radius)), dtype=float)
    difference = np.max(np.abs(a-b), axis=2)
    tile = policy['tile_px']
    largest_fraction, largest_mean = 0., 0.
    worst_tile = None
    for y in range(0, difference.shape[0], tile):
        for x in range(0, difference.shape[1], tile):
            values = difference[y:y+tile, x:x+tile]
            fraction = float(np.mean(values > policy['pixel_difference_255']))
            mean = float(values.mean())
            if fraction > largest_fraction:
                largest_fraction, worst_tile = fraction, [x, y]
            largest_mean = max(largest_mean, mean)
    return {'unchanged': bool(largest_fraction <= policy['max_tile_changed_fraction'] and
                             largest_mean <= policy['max_tile_mean_difference_255']),
            'max_tile_changed_fraction': largest_fraction,
            'max_tile_mean_difference_255': largest_mean,
            'worst_tile_raw_xy': worst_tile, 'policy': copy.deepcopy(policy),
            'scope': 'appearance continuity at configured resolution; not metric motion proof'}


class LiveObserver:
    """Fresh hardware reads conforming to workflow.py; actuator-free by design.

    ``scene_revision`` is caller-owned scene/configuration version, NOT a claim
    that objects stayed still. ``observe_after_review`` separately checks RGB.
    ``receipt`` is preserved verbatim; this observer never assigns detector
    evidence references to images a detector did not actually examine.
    """

    def __init__(self, hub_root, profile, output_root, token=None,
                 metric_camera=None, scene_revision=None):
        self.hub_root = Path(hub_root).resolve()
        self.profile = copy.deepcopy(profile)
        self.output_root = Path(output_root).resolve()
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.metric_camera = metric_camera or profile.get('metric_camera')
        self.scene_revision = scene_revision or profile.get('scene_revision')
        if not self.metric_camera or not self.scene_revision:
            raise ValueError('Explicit metric_camera and scene_revision required')
        for key in ('image_min_mean_255', 'image_min_spread_255',
                    'review_q_tolerance_rad', 'review_gripper_tolerance_ratio'):
            value = profile.get(key)
            if not isinstance(value, (int, float)) or not np.isfinite(value) or value < 0:
                raise ValueError('Explicit finite observation policy required: '+key)
        sys.path.insert(0, str(self.hub_root))
        from hub import identity, registry, vision
        from hub.motion import Arm
        if Path(registry.ROOT).resolve() != self.hub_root:
            raise ValueError('A different hub root is already imported')
        self.identity, self.registry, self.vision = identity, registry, vision
        self.member = identity.current_member()
        if self.member != profile['owner']:
            raise PermissionError('Observer owner is not this workspace member')
        self.token = token if token is not None else identity.load_token(profile['physical_arm'])
        # Explicit empty token allows reads while never borrowing a scheduler lease.
        self.arm = Arm(profile['physical_arm'], token='')
        self.last_capture = {}
        self.stop_latched = False

    def _lease_and_stop(self):
        with sqlite3.connect(f'file:{self.hub_root / "state/hub.sqlite"}?mode=ro',
                             uri=True, timeout=1) as db:
            row = db.execute('SELECT token,holder,acquired_s,renewed_s,ttl_s FROM leases WHERE arm=?',
                             (self.profile['physical_arm'],)).fetchone()
            if not row:
                return {}, self.stop_latched
            token_hash, holder, acquired, renewed, ttl = row
            valid = (self.token and holder == self.profile['owner'] and
                     hashlib.sha256(self.token.encode()).hexdigest() == token_hash and
                     renewed+ttl > time.time())
            stop = db.execute('SELECT id,unix_s,holder,detail FROM events WHERE arm=? '
                              'AND kind=? AND unix_s>=? ORDER BY id DESC LIMIT 1',
                              (self.profile['physical_arm'], 'stop', acquired)).fetchone()
        self.stop_latched = self.stop_latched or bool(stop)
        # Public identifier is unrelated to the token hash: no credential export.
        lease = {'id': digest([self.profile['physical_arm'], holder, acquired]),
                 'owner': holder, 'valid_until_s': renewed+ttl,
                 'own_token_confirmed': bool(valid), 'acquired_at_s': acquired}
        if not valid:
            lease['valid_until_s'] = 0.
        return lease, self.stop_latched

    def _calibration(self):
        path = self.hub_root / 'registry/calibration' / (self.metric_camera+'.json')
        record = json.loads(path.read_text())
        if record.get('arm') != self.profile['physical_arm']:
            raise PermissionError('Calibration belongs to a different physical arm')
        # The native acceptance gate is authoritative; no remembered transform.
        self.vision.to_robot(self.metric_camera, np.empty((0, 3)))
        return {'status': 'registered', 'id': digest(record),
                'camera': self.metric_camera, 'path': str(path)}

    def _snapshot_newer(self, camera, after_s):
        deadline = time.monotonic()+min(5., self.profile['frame_max_age_s']+1.)
        while True:
            frame = self.vision.snapshot(camera)
            if frame.unix_s > after_s and 0 <= frame.age_s <= self.profile['frame_max_age_s']:
                return frame
            if time.monotonic() >= deadline:
                raise RuntimeError('No fresh unique camera frame: '+camera)
            time.sleep(.04)

    def observe(self, receipt=None, *, after_s=None, samples_per_camera=1):
        if type(samples_per_camera) is not int or not 1 <= samples_per_camera <= 3:
            raise ValueError('Use one to three evidence samples per camera')
        started = time.time()
        directory = self.output_root / ('observation-'+str(time.time_ns()))
        directory.mkdir()
        calibration = self._calibration()
        lease, stop = self._lease_and_stop()
        before = self.arm.state()
        devices_path = self.hub_root/'registry/devices.json'
        devices = json.loads(devices_path.read_text())
        cameras = {v['name']: v for v in devices['cameras'].values()}
        publication_dir = self.hub_root/'state/analysis'/self.member
        publication_dir.mkdir(parents=True, exist_ok=True)
        frames = []
        for _ in range(samples_per_camera):
            for camera in self.profile['required_cameras']:
                minimum = max(self.last_capture.get(camera, 0.), after_s or started)
                frame = self._snapshot_newer(camera, minimum)
                self.last_capture[camera] = frame.unix_s
                identifier = f'{int(frame.unix_s*1e9)}'
                stem = f'workflow-{camera}-{identifier}'
                raw = directory/(stem+'-raw.png')
                # Monitor serves JPEG/GIF/MP4/JSON; a PNG URL returns the gallery.
                image = directory/(stem+'.jpg')
                Image.fromarray(frame.rgb).save(raw)
                rotation = int(cameras[camera].get('rotate_cw_deg') or 0)
                Image.fromarray(frame.rgb).rotate(-rotation, expand=True).save(image, quality=95)
                published = publication_dir/image.name
                temporary = published.with_suffix('.tmp')
                temporary.write_bytes(image.read_bytes()); temporary.replace(published)
                quality = image_quality(frame.rgb, self.profile)
                frames.append({'camera': camera, 'frame_id': identifier,
                    'captured_at_s': frame.unix_s, 'path': str(image),
                    'sha256': sha_file(image), 'raw_path': str(raw),
                    'raw_sha256': sha_file(raw), 'usable': quality['usable'],
                    'quality': quality, 'display_rotated_cw_deg': rotation,
                    'url': f'{self.registry.MONITOR_URL}/analysis/{self.member}/{image.name}'})
        after = self.arm.state()
        current_calibration = self._calibration()
        current_lease, current_stop = self._lease_and_stop()
        if calibration != current_calibration or lease.get('id') != current_lease.get('id'):
            raise RuntimeError('Calibration or lease changed during capture')
        dq = float(np.max(np.abs(np.asarray(after['q_rad'])-before['q_rad'])))
        dg = abs(after['gripper_ratio']-before['gripper_ratio'])
        stationary = (dq <= self.profile['review_q_tolerance_rad'] and
                      dg <= self.profile['review_gripper_tolerance_ratio'])
        if not stationary:
            # Evidence of a changing state remains saved, but cannot be consumed
            # as the stationary snapshot of a completed primitive.
            for frame in frames:
                frame['usable'] = False
        frame_keys = [f['camera']+':'+f['frame_id'] for f in frames]
        manifest_name = directory.name+'.json'
        publication = {'available': False,
            'url': f'{self.registry.MONITOR_URL}/analysis/{self.member}/{manifest_name}',
            'frame_keys': frame_keys}
        manifest = {'frames': frames, 'hardware_motion': False, 'created_at_s': time.time()}
        atomic_json(publication_dir/manifest_name, manifest)
        # Verify the actual phone-facing route, not merely that a file was saved.
        try:
            with urllib.request.urlopen(publication['url'], timeout=3) as response:
                served = json.load(response)
            publication['available'] = digest(served) == digest(manifest)
            for frame in frames:
                with urllib.request.urlopen(frame['url'], timeout=3) as response:
                    actual_sha = hashlib.sha256(response.read()).hexdigest()
                    if (response.headers.get_content_type() != 'image/jpeg' or
                            actual_sha != frame['sha256']):
                        publication['available'] = False
                        publication['error'] = 'Published image MIME/hash mismatch'
        except Exception as exc:
            publication['error'] = str(exc)
        observation = {'physical_arm': self.profile['physical_arm'],
            'lease': current_lease, 'calibration': current_calibration,
            'scene_revision': self.scene_revision, 'measured_state': after,
            'measured_state_sha256': digest(after), 'frames': frames,
            'publication': publication, 'stop_requested': bool(stop or current_stop),
            'receipt': copy.deepcopy(receipt), 'hardware_motion': False,
            'capture': {'started_at_s': started, 'before': before,
                        'finished_at_s': time.time(), 'stationary': stationary,
                        'max_q_change_rad': dq, 'gripper_change_ratio': dg,
                        'report_path': str(directory/'observation.json')}}
        # Existing guarded close/carry/release primitives consume this shape.
        # It is camera evidence, never an assertion that anybody reviewed it.
        native_views = {'kind': 'stationary_multicamera_RGB_review',
            'before': before, 'after': after, 'stationary': stationary,
            'max_joint_change_rad': dq, 'hardware_motion': False,
            'timestamp_span_s': max(f['captured_at_s'] for f in frames)-
                                min(f['captured_at_s'] for f in frames),
            'frames': [{'camera': f['camera'], 'frame_unix_s': f['captured_at_s'],
                        'raw': f['raw_path'], 'image': f['path'], 'url': f['url'],
                        'display_rotated_cw_deg': f['display_rotated_cw_deg']} for f in frames]}
        native_path = directory/'native_views.json'
        atomic_json(native_path, native_views)
        observation['native_views_report'] = str(native_path)
        atomic_json(directory/'observation.json', observation)
        return observation

    def observe_after_review(self, packet, *, samples_per_camera=1):
        """Capture after reasoning and retain exact visual continuity diagnostics."""
        fresh = self.observe(after_s=time.time(), samples_per_camera=samples_per_camera)
        old = packet['current_observation']
        comparisons = []
        policy = self.profile.get('review_rgb_continuity_policy', {})
        for frame in fresh['frames']:
            candidates = [f for f in old['frames'] if f['camera'] == frame['camera']]
            if not candidates:
                comparisons.append({'camera': frame['camera'], 'unchanged': False,
                                    'reason': 'no_reviewed_camera_reference'})
                continue
            prior = max(candidates, key=lambda f: f['captured_at_s'])
            for ref in (prior, frame):
                if not ref.get('raw_path') or sha_file(ref['raw_path']) != ref.get('raw_sha256'):
                    raise ValueError('Raw image provenance mismatch during review')
            result = compare_rgb(np.asarray(Image.open(prior['raw_path']).convert('RGB')),
                                 np.asarray(Image.open(frame['raw_path']).convert('RGB')), policy)
            comparisons.append({'camera': frame['camera'], 'prior_frame_key':
                prior['camera']+':'+prior['frame_id'], 'fresh_frame_key':
                frame['camera']+':'+frame['frame_id'], **result})
        dq = float(np.max(np.abs(np.asarray(old['measured_state']['q_rad'])-
                                 fresh['measured_state']['q_rad'])))
        dg = abs(old['measured_state']['gripper_ratio']-fresh['measured_state']['gripper_ratio'])
        fresh['review_continuity'] = {'request_id': packet['id'],
            'scene_unchanged': bool(comparisons and all(c['unchanged'] for c in comparisons)
                and dq <= self.profile['review_q_tolerance_rad']
                and dg <= self.profile['review_gripper_tolerance_ratio']
                and fresh['capture']['stationary']),
            'method': 'unregistered native-resolution RGB tile comparison plus measured q/aperture',
            'evidence_frame_keys': [f['camera']+':'+f['frame_id'] for f in fresh['frames']],
            'comparisons': comparisons, 'max_q_change_rad': dq, 'gripper_change_ratio': dg,
            'limitation': 'Does not establish hidden target state or metric object motion.'}
        atomic_json(fresh['capture']['report_path'], fresh)
        return fresh

    def reconciliation_evidence(self, reference, observation):
        """Read-only FK and RGB evidence for explicitly bounded cleanup settling.

        Both poses are measured encoder states, evaluated with this arm's runtime
        model and tool registry. Model geometry is not a new physical measurement
        of the object. Neither native reports nor encoder readings are altered.
        """
        from scipy.spatial.transform import Rotation
        from hub import clearance
        current = observation['measured_state']
        profile_path = self.hub_root/'arms'/(self.arm.name+'.json')
        runtime = json.loads(profile_path.read_text())
        if runtime != self.arm.profile:
            raise ValueError('Runtime arm profile changed; reconstruct observer/model')
        offset = np.asarray(runtime['tool']['jaw_point_link6_m'], dtype=float)
        mount = Rotation.from_euler('z', runtime['tool'].get('mount_rotation_deg', 0.), degrees=True).as_matrix()
        fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
        poses = []
        for measured in (reference, current):
            q = np.asarray(measured['q_rad'], dtype=float)
            if measured.get('arm') != self.arm.name or q.shape != (6,) or not np.isfinite(q).all():
                raise ValueError('Invalid measured pose for runtime FK reconciliation')
            self.arm.ik.update_configuration(q)
            pose = self.arm.ik.forward_kinematics()
            origin = np.asarray(pose.translation(), dtype=float)
            rotation = np.asarray(pose.rotation().as_matrix(), dtype=float) @ fixed @ mount
            poses.append({'flange_m': origin.tolist(), 'jaw_m': (origin+rotation@offset).tolist()})
        self.arm.ik.update_configuration(np.asarray(current['q_rad']))
        comparisons = []
        for camera in self.profile['required_cameras']:
            frames = sorted([f for f in observation['frames'] if f['camera'] == camera],
                            key=lambda f: f['captured_at_s'])
            if len(frames) < 2 or frames[0]['captured_at_s'] >= frames[-1]['captured_at_s']:
                raise ValueError('Cleanup reconciliation needs two fresh frames per required camera')
            selected = [frames[0], frames[-1]]
            for frame in selected:
                if sha_file(frame['raw_path']) != frame['raw_sha256']:
                    raise ValueError('Cleanup reconciliation raw-image hash changed')
            compared = compare_rgb(*[np.asarray(Image.open(f['raw_path']).convert('RGB')) for f in selected],
                                   self.profile['review_rgb_continuity_policy'])
            comparisons.append({'camera': camera,
                'frame_keys': [f['camera']+':'+f['frame_id'] for f in selected], **compared})
        result = {'reference_state_sha256': digest(reference),
            'current_state_sha256': digest(current), 'reference_fk': poses[0], 'current_fk': poses[1],
            'method': 'Runtime hub Arm FK with registered mounted jaw offset; no actuator commands',
            'runtime_arm_profile': {'path': str(profile_path), 'sha256': sha_file(profile_path)},
            'image_comparisons': comparisons,
            'fresh_images_stationary': bool(comparisons and all(c['unchanged'] for c in comparisons)),
            'hardware_motion': False, 'created_at_s': time.time()}
        path = self.output_root/('cleanup-reconciliation-'+str(time.time_ns())+'.json')
        result['report_path'] = str(path)
        atomic_json(path, result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--review-request', type=Path)
    parser.add_argument('--samples-per-camera', type=int, default=1)
    parser.add_argument('--initialize-profile', action='store_true',
                        help='Write provisional policy with current runtime vertical; read-only')
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    parser.add_argument('--stationary-continuity-test', action='store_true')
    parser.add_argument('--reconcile-native-report', type=Path,
                        help='Read-only runtime FK/RGB comparison with native after; no motion authority')
    parser.add_argument('--reconcile-observation', type=Path,
                        help='Compare archived observation only; does not establish current freshness')
    args = parser.parse_args()
    if args.initialize_profile:
        if args.profile.exists():
            raise FileExistsError('Do not overwrite an existing commissioned profile')
        sys.path.insert(0, str(args.hub_root))
        from hub import identity
        atomic_json(args.profile, commissioning_profile(args.hub_root, args.arm,
                                                        identity.current_member(), args.camera))
    observer = LiveObserver(args.hub_root, json.loads(args.profile.read_text()), args.output)
    if args.reconcile_native_report:
        native = json.loads(args.reconcile_native_report.read_text())
        observed = (json.loads(args.reconcile_observation.read_text()) if args.reconcile_observation
                    else observer.observe(samples_per_camera=2))
        result = observer.reconciliation_evidence(native['after'], observed)
        result['comparison_source'] = ('archived_observation_not_current_motion_authority'
            if args.reconcile_observation else 'new_read_only_observation_not_motion_authority')
        atomic_json(result['report_path'], result)
        print(json.dumps(result, indent=2))
        return
    result = (observer.observe_after_review(json.loads(args.review_request.read_text()))
              if args.review_request else observer.observe(samples_per_camera=args.samples_per_camera))
    if args.stationary_continuity_test:
        request = {'current_observation': result, 'id': digest(result)}
        result = observer.observe_after_review(request)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
