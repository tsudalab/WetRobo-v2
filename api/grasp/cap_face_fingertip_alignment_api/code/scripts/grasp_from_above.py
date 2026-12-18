"""Compose checked downward approach and image-reviewed closure, 2026-10-21.

Uses existing public motion adapters; never treats closure as verified grasp.
The result is resumable at the visual review boundary. No joint/profile changes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

WORK = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(WORK / 'skills/review-grasp-contact/scripts'))
from contact_review import evaluate_contact_review
sys.path.insert(0, str(WORK / 'skills/align-grasp-direction/scripts'))
from face_alignment import HubAlignmentAdapter, align_face_to_fingers


def downward_check(axis, down, tolerance_deg=2.):
    """Independently compare measured tool direction with registered down."""
    if not np.isfinite(tolerance_deg) or not 0 < tolerance_deg < 90:
        raise ValueError('Finite positive downward tolerance below90degrees required')
    a, d = np.asarray(axis, float), np.asarray(down, float)
    if (a.shape != (3,) or d.shape != (3,) or not np.isfinite([a, d]).all()
            or min(np.linalg.norm(a), np.linalg.norm(d)) < 1e-9):
        raise ValueError('Finite nonzero 3D axes required')
    error = float(np.degrees(np.arccos(np.clip(a @ d / np.linalg.norm(a) / np.linalg.norm(d), -1, 1))))
    return dict(passed=error <= tolerance_deg, error_deg=error, tolerance_deg=tolerance_deg)


def alignment_options(jaw_offset_hypothesis_m, target_ray_tolerance_m, review):
    """Validate explicit local alignment hypotheses without changing grasp gates."""
    offset=np.asarray(jaw_offset_hypothesis_m,float)
    if offset.shape!=(3,) or not np.isfinite(offset).all() or np.linalg.norm(offset)>.04:
        raise ValueError('Finite local jaw offset of at most40mm required')
    if not 0<target_ray_tolerance_m<=.01:
        raise ValueError('Target ray tolerance must be positive and at most10mm')
    if (np.linalg.norm(offset)>0 or target_ray_tolerance_m!=.005) and not review.strip():
        raise ValueError('Changed image alignment hypotheses require an explicit review')
    return offset


def approach_cone_deviations(tolerance_deg):
    """Use the reviewed cone while reserving two degrees for solver error."""
    available = max(0., float(tolerance_deg)-2.)
    return sorted(set([min(2.5, available), available])) if available else []


class TopGrasp:
    """One durable top-grasp attempt with independent pointing/contact receipts.

    approach() localizes a reviewed target pixel, derives the jaw/flange goal,
    checks the complete tool sweep and executes a public Cartesian approach.
    close() resumes only from the resulting current, hash-bound finger review.
    A caller with a visual reviewer can use run() for the complete composition.
    """

    def __init__(self, *, hub_root, arm, camera, run, review_cameras=None,
                 face_camera=None, face_tolerance_deg=None, review_face=None,
                 correct_face=None, face_detail_box=None, face_detail_scale=4,
                 find_api_query=None, find_api_limit=7):
        self.hub_root = Path(hub_root).resolve()
        self.arm_name, self.camera = arm, camera
        self.directory = Path(run).resolve()
        self.review_cameras = list(review_cameras) if review_cameras is not None else None
        self.face_camera = face_camera or camera
        self.face_tolerance_deg = face_tolerance_deg
        self.review_face, self.correct_face = review_face, correct_face
        self.face_detail_box, self.face_detail_scale = face_detail_box, face_detail_scale
        if self.review_cameras is not None and camera not in self.review_cameras:
            raise ValueError('Approach camera must be included in review cameras')
        sys.path.insert(0, str(self.hub_root))
        self.api_search = None
        if find_api_query is not None:
            self._discover_apis(find_api_query, limit=find_api_limit)

    def _discover_apis(self, query, *, limit):
        """Import hub find_api before this grasp action; retain suggestions only.

        find_api(calls=['find_api','grasp_from_above']) on 2026-10-24 found no
        existing composition. Extend TopGrasp instead of creating another
        grasp implementation. Catalog results never execute suggested code.
        Failure is recorded as advisory, not a new physical-motion restriction.
        """
        if not isinstance(query, str) or not query.strip() or not isinstance(limit, int) or limit < 1:
            raise ValueError('Nonempty find_api query and positive limit required')
        self.directory.mkdir(parents=True, exist_ok=True)
        record = dict(query=query, limit=limit, started_s=time.time(), status='running')
        started = time.monotonic()
        try:
            from hub.apis import search
            record.update(result=search(query=query, limit=limit), status='returned')
        except Exception as exc:
            record.update(status='error', error=f'{type(exc).__name__}: {exc}')
        record['elapsed_s'] = time.monotonic()-started
        path = self.directory/f'api-search-{time.time_ns()}.json'
        record['receipt'] = str(path)
        path.write_text(json.dumps(record, indent=2)+'\n')
        self.api_search = record

    def _confirm_cap_face(self, receipt, phase):
        """Mandatory cap plane/finger-line check before final approach and close.

        Operator requested this inside the grasp flow on 2026-10-24. find_api
        found TopGrasp, face_alignment and measure_body_plane; compose them here.
        The caller reviews the physical cap-front plane and visible fingertips
        for approximate parallelism in current images. A numerical angle or
        depth dropout cannot override that review; tolerances only annotate
        measurements. No automatic hidden-tip guess or universal angular limit.
        correct_face may perform a reviewed public correction; every correction
        is followed by fresh measurement, never by reusing a previous pass.
        """
        if self.review_face is None:
            receipt['cap_face_parallel_confirmed'] = False
            receipt.update(status='needs_cap_face_review',
                next_step='Review current cap-front face and both fingertips for approximate parallelism; numerical angle is supporting evidence.')
            self._save(receipt)
            return False
        adapter = HubAlignmentAdapter(self.hub_root, self.arm_name, self.face_camera,
                                      cameras=self.review_cameras)
        while True:
            folder = self.directory/f'{phase}-cap-face-{time.time_ns()}'
            result = align_face_to_fingers(adapter, self.review_face, folder,
                measure_only=True, tolerance_deg=self.face_tolerance_deg,
                detail_box=self.face_detail_box, detail_scale=self.face_detail_scale)
            receipt.setdefault('cap_face_checks', []).append(dict(phase=phase, **result))
            measured = result.get('before', {})
            receipt['cap_face'] = measured
            confirmed = (measured.get('kind') == 'camera_frame_line_plane_alignment'
                         and measured.get('approximately_parallel') is True)
            target_id = measured.get('target_id')
            if target_id:
                expected = receipt.setdefault('cap_face_target_id', target_id)
                if target_id != expected:
                    confirmed = False
                    receipt['cap_face_identity_error'] = 'Measured face belongs to a different target'
            receipt['cap_face_parallel_confirmed'] = confirmed
            self._save(receipt)
            if confirmed:
                return True
            receipt.update(status='needs_cap_face_alignment',
                           next_step='Review actual cap front and both fingertips; reveal/correct their orientation and remeasure before final approach or close.')
            self._save(receipt)
            # Never rotate after the pre-close contact review: correction there
            # needs a new approach/contact observation, not an old closing receipt.
            if phase == 'before_close' or self.correct_face is None:
                return False
            correction = self.correct_face(result)
            receipt['cap_face_checks'][-1]['correction'] = correction
            self._save(receipt)
            if not correction or (isinstance(correction, dict) and correction.get('reached') is not True):
                return False

    def _save(self, receipt):
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.api_search is not None:
            history = receipt.setdefault('api_search_history', [])
            if not any(item.get('receipt') == self.api_search['receipt'] for item in history):
                history.append(self.api_search)
            receipt['api_search'] = self.api_search
        temporary = self.directory / 'receipt.tmp'
        temporary.write_text(json.dumps(receipt, indent=2) + '\n')
        temporary.replace(self.directory / 'receipt.json')
        return receipt

    def _call(self, script, *args):
        command = [sys.executable, str(WORK / script), '--hub-root', str(self.hub_root), *map(str, args)]
        name = Path(script).stem
        with (self.directory / f'{name}.log').open('a') as log:
            completed = subprocess.run(command, cwd=WORK, stdout=log, stderr=subprocess.STDOUT)
        if completed.returncode:
            raise RuntimeError(f'{name} failed; inspect {self.directory / (name + ".log")}')

    def approach(self, *, target_pixel=None, target_measurement=None,
                 pad_below_top_m, target_review, contact_labels=(), planning_margin_m=None, hover_m=0.,
                 solver='legacy', pad_depth_review='', native_contact_box=None, self_review=None,
                 pointing_tolerance_deg=2., pointing_review='',
                 jaw_offset_hypothesis_m=(0.,0.,0.), alignment_review='', target_ray_tolerance_m=.005):
        """Approach a freshly localized opaque top surface; return review request.

        target_pixel is normalized raw-image (u,v), reviewed in the current scene.
        pad_below_top_m is an explicit hypothesis, never a measured cap dimension.
        contact_labels are only operator-authorized, visually identified objects.
        This checks a complete direct approach; it does not assume a reachable
        hover or silently substitute a tilted grasp when down is unreachable.
        """
        from hub.motion import Arm
        from hub import identity, leases

        if self.directory.exists():
            raise FileExistsError('New attempt directory required; use close() to resume')
        if not np.isfinite(hover_m) or not 0 <= hover_m <= .10:
            raise ValueError('Hover standoff must be finite and between0and100mm')
        if (target_pixel is None) == (target_measurement is None):
            raise ValueError('Supply either reviewed pixel or fresh multiview measurement')
        if target_pixel is not None:
            uv = np.asarray(target_pixel, float)
            if uv.shape != (2,) or not np.isfinite(uv).all() or np.any((uv < 0) | (uv > 1)):
                raise ValueError('Reviewed raw-image fractions required')
        if (not 0 <= pad_below_top_m <= .04 or not target_review.strip()
                or (pad_below_top_m > .02 and not pad_depth_review.strip())):
            raise ValueError('Pad depth above20mm requires explicit cap/neck/pad-coverage review; maximum40mm trial')
        if solver not in ('legacy','position_axis'):
            raise ValueError('Unknown pointing solver')
        downward_check([0,0,-1], [0,0,-1], pointing_tolerance_deg)
        if pointing_tolerance_deg != 2. and not pointing_review.strip():
            raise ValueError('Changed task pointing tolerance requires a recorded reason')
        if planning_margin_m is not None and (not np.isfinite(planning_margin_m) or planning_margin_m <= 0):
            raise ValueError('Finite positive planning margin required')
        offset=alignment_options(jaw_offset_hypothesis_m,target_ray_tolerance_m,alignment_review)
        unavailable = []
        if self.review_cameras is None:
            from hub import registry
            self.review_cameras = []
            for configured in registry.devices()['cameras'].values():
                name = configured['name']
                try:
                    meta = json.loads((self.hub_root/'state/frames'/f'{name}.json').read_text())
                    live = not meta.get('error') and 0 <= time.time()-meta['unix_s'] < 2
                except (OSError, KeyError, ValueError):
                    live = False
                (self.review_cameras if live else unavailable).append(name)
            if self.camera not in self.review_cameras:
                raise RuntimeError('Approach camera is not publishing fresh frames')
        leases.renew(self.arm_name, identity.load_token(self.arm_name))
        arm = Arm(self.arm_name)
        # The current adapter supports only an axial jaw point. Refuse other
        # tools rather than inventing their orientation-dependent offset.
        jaw = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
        if jaw.shape != (3,) or not np.isfinite(jaw).all() or np.linalg.norm(jaw[:2]) > 1e-8 or jaw[2] <= 0:
            raise ValueError('Current adapter requires an axial runtime jaw point')
        if arm.gripper() < .9:
            raise RuntimeError('Visually verified empty open gripper required')
        receipt = dict(api='grasp_from_above', status='localizing', arm=self.arm_name,
                       camera=self.camera, started_s=time.time(), grasp_confirmed=False,
                       target_review=target_review, pointing=None, contact=None,
                       contact_labels=list(contact_labels), pad_below_top_m=pad_below_top_m, hover_m=hover_m,
                       solver=solver, pad_depth_review=pad_depth_review,
                       jaw_offset_hypothesis_m=offset.tolist(), alignment_review=alignment_review,
                       target_ray_tolerance_m=target_ray_tolerance_m,
                       pointing_tolerance_deg=pointing_tolerance_deg, pointing_review=pointing_review,
                       native_contact_box=native_contact_box,
                       self_review=None if self_review is None else str(self_review),
                       planning_margin_m=planning_margin_m,
                       review_cameras=self.review_cameras, unavailable_cameras=unavailable)
        self._save(receipt)
        if not hover_m and not self._confirm_cap_face(receipt, 'before_descent'):
            return receipt
        points = self.directory / 'points.json'
        if target_pixel is not None:
            points.write_text(json.dumps({'cap_top': uv.tolist()}))
        try:
            sys.path.insert(0, str(WORK/'experiments/bottle_to_front'))
            from measure_scene import measure_scene
            from plan_grasp import plan_grasp
            from move_reviewed import move_reviewed
            measurement = self.directory / 'measurement'
            if target_measurement is None:
                measured = measure_scene(hub_root=self.hub_root, camera=self.camera,
                                         points=points, output=measurement)
            else:
                source = json.loads(Path(target_measurement).read_text())
                if (source.get('kind') != 'reviewed_multiview_point_hypothesis'
                        or not source.get('usable_candidate') or len(source['views']) < 2
                        or max(source['ray_distance_m']) >= target_ray_tolerance_m):
                    raise RuntimeError('Reviewed consistent multiview target required')
                measured = dict(camera=self.camera, frame_s=min(v['frame_s'] for v in source['views']),
                                selections={'cap_top': {'point_robot_m': source['point_robot_m']}},
                                multiview_source=source)
                measurement.mkdir()
                (measurement/'report.json').write_text(json.dumps(measured, indent=2)+'\n')
            top = np.asarray(measured['selections']['cap_top']['point_robot_m'], float)
            if top.shape != (3,) or not np.isfinite(top).all() or not 0 <= time.time()-measured['frame_s'] < 120:
                raise RuntimeError('Fresh valid top-surface measurement required')
            down = arm.down_axis()
            measured['selections']['cap'] = dict(point_robot_m=(top + pad_below_top_m * down).tolist())
            measured['hypothesis'] = dict(pad_below_top_m=pad_below_top_m, review=target_review)
            target = self.directory / 'target.json'
            target.write_text(json.dumps(measured, indent=2)+'\n')
            plan_dir = self.directory / 'plan'
            plans = plan_grasp(hub_root=self.hub_root, arm=self.arm_name,
                target=target, output=plan_dir, lifts=[hover_m], tilts=[90.], yaws=[0.],
                solver=solver, jaw_shift=offset,
                tool_axis=arm.tool_axis() if not hover_m else None)
            if not plans['candidates'] and hover_m and pointing_tolerance_deg > 2.:
                # Different azimuths have different joint-limit feasibility.
                # Use the requested tolerance in planning as well as after motion.
                for deviation in approach_cone_deviations(pointing_tolerance_deg):
                    plan_dir = self.directory / f'plan-cone-{deviation:g}'
                    plans = plan_grasp(hub_root=self.hub_root, arm=self.arm_name,
                        target=target, output=plan_dir, lifts=[hover_m], tilts=[90.-deviation],
                        yaws=[0.,90.,180.,270.], solver=solver, jaw_shift=offset)
                    receipt.setdefault('cone_search', []).append(dict(
                        deviation_deg=deviation, report=str(plan_dir/'report.json'),
                        accepted_candidates=len(plans['candidates'])))
                    if plans['candidates']:
                        receipt['planning_axis_deviation_deg'] = deviation
                        break
            if not plans['candidates']:
                receipt.update(status='approach_unreachable', plan=plans)
                return self._save(receipt)
            receipt['status'] = 'approaching'
            receipt['selected_candidate']=str(plan_dir/'candidate0.json')
            self._save(receipt)
            move_dir = self.directory / 'approach'
            move = move_reviewed(hub_root=self.hub_root, arm=self.arm_name,
                camera=self.camera, candidate=plan_dir/'candidate0.json', output=move_dir,
                authorization=target_review, contact_label=list(contact_labels),
                planning_margin_m=planning_margin_m, review_native_contact_box=native_contact_box,
                self_review=self_review, execute=True)
            receipt['approach'] = move
            if not move.get('motion_commanded') or 'error' in move:
                receipt['status'] = 'approach_interrupted'
                return self._save(receipt)
            obs = move['observation']
            receipt['observation'] = str(move_dir/'observation')
            receipt['pointing'] = downward_check(obs['tool_axis'], down, pointing_tolerance_deg)
            receipt['position_residual_mm'] = move['result']['residual_mm']
            receipt['status'] = ('needs_contact_review' if receipt['pointing']['passed']
                                 and receipt['position_residual_mm'] <= 8 else 'needs_pose_correction')
            if hover_m:
                receipt['status'] = 'needs_target_refresh'
                receipt['next_step'] = 'Review current target after orientation/hover motion, then localize anew for descent. Closure is not allowed at this boundary.'
            if move.get('multiview'):
                receipt['review_views'] = str(move_dir/'views/report.json')
                receipt['snapshot'] = move['multiview']['snapshot']
                # Bind closure to the same settled observation the reviewer sees.
                # The earlier endpoint capture can precede normal hold settling.
                for frame in move['multiview']['frames']:
                    if frame['camera'] == self.camera:
                        receipt['observation'] = frame['observation']
                        break
            else:
                self._capture_all_views(receipt)
            return self._save(receipt)
        except Exception as exc:
            receipt.update(status='interrupted', error=str(exc))
            self._save(receipt)
            raise

    def refine_pose(self, scene_review):
        """Recheck one underreached pose goal; never certify unchanged target position."""
        from hub.motion import Arm
        receipt = json.loads((self.directory/'receipt.json').read_text())
        if receipt['status'] != 'needs_pose_correction' or not scene_review.strip():
            raise RuntimeError('Underreached pose and new actual scene review required')
        arm = Arm(self.arm_name)
        previous = receipt['approach']
        if arm.gripper() < .9 or np.max(np.abs(arm.q()-np.asarray(previous['after']['q_rad']))) > .0015:
            raise RuntimeError('Expected unchanged open approach pose')
        output = self.directory/f'correction-{time.time_ns()}'
        receipt.setdefault('corrections', []).append(dict(previous_approach=previous, scene_review=scene_review))
        receipt.update(status='correcting_pose', pointing=None, contact=None)
        self._save(receipt)
        labels = [value for label in receipt['contact_labels'] for value in ('--contact-label', label)]
        margin = receipt.get('planning_margin_m')
        margin_args = [] if margin is None else ['--planning-margin-m', margin]
        try:
            self._call('experiments/bottle_to_front/move_reviewed.py', '--arm', self.arm_name,
                       '--camera', self.camera, '--candidate', receipt.get('selected_candidate',self.directory/'plan/candidate0.json'),
                       '--output', output, '--authorization', scene_review, *labels, *margin_args, '--execute')
            move = json.loads((output/'report.json').read_text())
            receipt['approach'] = move
            if not move.get('motion_commanded') or 'error' in move:
                receipt['status'] = 'approach_interrupted'
            else:
                receipt['observation'] = str(output/'observation')
                receipt['pointing'] = downward_check(move['observation']['tool_axis'], arm.down_axis(),
                                                     receipt.get('pointing_tolerance_deg', 2.))
                receipt['position_residual_mm'] = move['result']['residual_mm']
                receipt['status'] = ('needs_contact_review' if receipt['pointing']['passed']
                    and receipt['position_residual_mm'] <= 8 else 'needs_pose_correction')
                self._capture_all_views(receipt)
        except Exception as exc:
            receipt.update(status='interrupted', error=str(exc))
            self._save(receipt)
            raise
        return self._save(receipt)

    def review_current_pose(self, *, scene_review, pointing_tolerance_deg=2., pointing_review='', contact_labels=(), current_views=None):
        """Start a fresh visual grasp review at the current open pose; no arm move.

        Useful after supported release or empty wrist reset. Does not claim the
        pose is centered; close() still requires independent current finger views.
        """
        from hub.motion import Arm
        if (self.directory/'receipt.json').exists():
            raise RuntimeError('A new grasp attempt directory is required')
        if not scene_review.strip() or (pointing_tolerance_deg!=2. and not pointing_review.strip()):
            raise ValueError('Current scene and changed pointing criterion require review')
        arm=Arm(self.arm_name)
        if arm.gripper()<.9:
            raise RuntimeError('Current-pose review requires an open gripper')
        if self.review_cameras is None:
            from hub import registry
            self.review_cameras=[]
            for configured in registry.devices()['cameras'].values():
                name=configured['name']
                try:
                    meta=json.loads((self.hub_root/'state/frames'/f'{name}.json').read_text())
                    if not meta.get('error') and 0<=time.time()-meta['unix_s']<2:
                        self.review_cameras.append(name)
                except (OSError,KeyError,ValueError):pass
            if self.camera not in self.review_cameras:
                raise RuntimeError('Review camera is not publishing fresh frames')
        receipt=dict(arm=self.arm_name,camera=self.camera,kind='current_pose_top_grasp_review',
            review_cameras=self.review_cameras, contact_labels=list(contact_labels),
            pointing_tolerance_deg=pointing_tolerance_deg,pointing_review=pointing_review,
            target_review=scene_review,hardware_motion=False,grasp_confirmed=False,
            status='observing')
        self._save(receipt)
        if current_views is None:
            self._capture_all_views(receipt)
        else:
            existing=json.loads(Path(current_views).read_text())
            if (existing.get('after',{}).get('arm')!=self.arm_name or
                {f['camera'] for f in existing['frames']}!=set(self.review_cameras) or
                any(not 0<=time.time()-f['frame_unix_s']<120 for f in existing['frames']) or
                abs(arm.gripper()-existing['after']['gripper_ratio'])>.002):
                raise RuntimeError('Existing current views are stale, changed, or incomplete')
            receipt.update(review_views=str(current_views),snapshot=existing['snapshot'],
                           reused_current_views=True)
        views=json.loads(Path(receipt['review_views']).read_text())
        if not views['stationary'] or np.max(abs(arm.q()-np.asarray(views['after']['q_rad'])))>.0015:
            raise RuntimeError('Current pose changed during visual review capture')
        receipt['observation']=next(f['observation'] for f in views['frames'] if f['camera']==self.camera)
        receipt['pointing']=downward_check(arm.tool_axis(),arm.down_axis(),pointing_tolerance_deg)
        receipt['status']='needs_contact_review' if receipt['pointing']['passed'] else 'needs_pose_correction'
        self._confirm_cap_face(receipt, 'current_pose')
        return self._save(receipt)

    def close(self, interpretation):
        """Verify measured downward axis AND both fingers, then guarded closure."""
        from hub.motion import Arm
        receipt = json.loads((self.directory/'receipt.json').read_text())
        if receipt['arm'] != self.arm_name or receipt['camera'] != self.camera:
            raise RuntimeError('Attempt belongs to a different arm/camera')
        if receipt['status'] not in ('needs_contact_review', 'contact_review_required',
                                      'needs_cap_face_review', 'needs_cap_face_alignment'):
            raise RuntimeError('Approach must reach its reviewed pose before closure')
        obs_dir = Path(receipt['observation'])
        obs = json.loads((obs_dir/'report.json').read_text())
        arm = Arm(self.arm_name)
        receipt['pointing'] = downward_check(arm.tool_axis(), arm.down_axis(),
                                             receipt.get('pointing_tolerance_deg', 2.))
        if (not receipt['pointing']['passed'] or
                np.max(np.abs(arm.q()-np.asarray(obs['after']['q_rad']))) > .0015):
            receipt['status'] = 'needs_pose_correction'
            return self._save(receipt)
        review = dict(interpretation)
        # A downward axis alone also occurs beside the cap. Require the
        # independent image judgement of position before any cap closure.
        if review.get('directly_above_target') is not True:
            receipt.update(status='contact_review_required',
                           contact={'reasons': ['directly_above_target_not_verified']})
            return self._save(receipt)
        views_path = receipt.get('review_views')
        if views_path is None:
            receipt.update(status='contact_review_required', contact={'reasons': ['all_views_required']})
            return self._save(receipt)
        views = json.loads(Path(views_path).read_text())
        reviewed = review.get('views', {})
        view_reasons = []
        if {f['camera'] for f in views['frames']} != set(receipt['review_cameras']):
            view_reasons.append('missing_expected_camera')
        for frame in views['frames']:
            entry = reviewed.get(frame['camera'], {})
            expected_hash = hashlib.sha256(Path(frame['raw']).read_bytes()).hexdigest()
            if (entry.get('image_sha256') != expected_hash or not entry.get('evidence', '').strip()
                    or entry.get('consistent_with_cap_grasp') is not True):
                view_reasons.append(frame['camera']+'_not_reviewed_or_inconsistent')
            if not 0 <= time.time()-frame['frame_unix_s'] < 120:
                view_reasons.append(frame['camera']+'_stale')
        if (not views['stationary'] or np.max(np.abs(arm.q()-np.asarray(views['after']['q_rad']))) > .0015):
            view_reasons.append('review_views_pose_changed')
        if view_reasons:
            receipt.update(status='contact_review_required', contact={'reasons': view_reasons})
            return self._save(receipt)
        image = obs_dir/'raw.png'
        review.update(image_path=str(image), image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                      frame_s=obs['frame_s'])
        receipt['contact'] = evaluate_contact_review(review, now_s=time.time())
        if not receipt['contact'].get('closure_candidate'):
            receipt['status'] = 'contact_review_required'
            return self._save(receipt)
        # Always remeasure at closure, even if the hover or approach passed.
        # The check does not replace the separate opposing-surface review above.
        if not self._confirm_cap_face(receipt, 'before_close'):
            return receipt
        review_path = self.directory/'contact-review.json'
        review_path.write_text(json.dumps(review, indent=2)+'\n')
        # Persist dispatch intent so an interrupted close cannot be repeated by
        # resuming the same attempt without reviewing what happened physically.
        receipt['status'] = 'closing'
        self._save(receipt)
        try:
            close_dir = self.directory/'close'
            self._call('experiments/bottle_to_front/close_reviewed.py', '--observation', obs_dir,
                       '--interpretation', review_path, '--output', close_dir)
            receipt['close'] = json.loads((close_dir/'report.json').read_text())
            receipt['status'] = 'closure_interrupted' if 'error' in receipt['close'] else 'closed_unverified'
        except Exception as exc:
            receipt.update(status='closure_interrupted', error=str(exc))
        receipt['grasp_confirmed'] = False
        return self._save(receipt)

    def approach_step(self, *, distance_m, scene_review, lateral_delta=(0.,0.,0.),
                      pointing_tolerance_deg=2., pointing_review=''):
        """Measure approximate parallelism, make one reviewed approach and recapture.

        Imports reviewed_vertical_move; runtime vertical/current pointing and
        public motion stay in that lower API. Distance is this observation's
        reviewed hypothesis: combine clear travel, then inspect final descents.
        """
        receipt = self.review_current_pose(scene_review=scene_review,
            pointing_tolerance_deg=pointing_tolerance_deg, pointing_review=pointing_review)
        if not receipt.get('cap_face_parallel_confirmed'):
            return receipt
        sys.path.insert(0, str(WORK/'experiments/cap_rotation'))
        from reviewed_vertical_move import reviewed_vertical_move
        receipt['status'] = 'approaching'
        self._save(receipt)
        move = reviewed_vertical_move(hub_root=self.hub_root, arm=self.arm_name, camera=self.camera,
            output=self.directory/'approach-step', distance_m=distance_m, lateral_delta=lateral_delta,
            motion_phase='approach', scene_review=scene_review, execute=True)
        receipt['approach_step'] = move
        receipt['hardware_motion'] = bool(move.get('motion_commanded'))
        receipt['pointing_before_approach'] = receipt.pop('pointing', None)
        from hub.motion import Arm
        arm = Arm(self.arm_name)
        receipt['pointing'] = downward_check(arm.tool_axis(), arm.down_axis(), pointing_tolerance_deg)
        receipt['status'] = 'needs_contact_review' if move.get('motion_commanded') and not move.get('move', {}).get('error') else 'approach_interrupted'
        views = move.get('move', {}).get('multiview')
        if views:
            receipt.update(snapshot=views['snapshot'], review_views=views['snapshot']['source'])
            receipt['observation'] = next(f['observation'] for f in views['frames'] if f['camera']==self.camera)
        return self._save(receipt)

    def close_with_evidence(self, interpretation, *, bind_reviewed=False, capture_after=True):
        """Compose the existing contact binding, closure and all-camera evidence."""
        if bind_reviewed:
            from bind_multiview_review import bind
            receipt=json.loads((self.directory/'receipt.json').read_text())
            interpretation=bind(json.loads(Path(receipt['review_views']).read_text()),interpretation)
        result=self.close(interpretation)
        if capture_after and result.get('status') in ('closed_unverified','closure_interrupted'):
            from hub.multiview import snapshot_all
            result['postclose_views']=snapshot_all(arm=self.arm_name,cameras=result['review_cameras'],
                output=self.directory/'postclose-views')
            self._save(result)
        return result

    def observe(self):
        """Refresh a stationary review image without moving or accepting old prose."""
        from hub.motion import Arm
        receipt = json.loads((self.directory/'receipt.json').read_text())
        if receipt['status'] not in ('needs_contact_review', 'contact_review_required'):
            raise RuntimeError('Only an unchanged pre-close pose can refresh its review')
        old = json.loads((Path(receipt['observation'])/'report.json').read_text())
        arm = Arm(self.arm_name)
        if np.max(np.abs(arm.q()-np.asarray(old['after']['q_rad']))) > .0015:
            raise RuntimeError('Pose changed; re-plan the approach')
        observation = self.directory/f'review-{time.time_ns()}'
        self._call('experiments/position_calibration/empirical_motion.py', 'capture',
                   '--arm', self.arm_name, '--camera', self.camera, '--output', observation)
        receipt.update(observation=str(observation), contact=None, status='needs_contact_review')
        self._capture_all_views(receipt)
        return self._save(receipt)

    def _capture_all_views(self, receipt):
        output = self.directory/f'views-{time.time_ns()}'
        self._call('experiments/molmo_er_grasp/capture_views.py', '--arm', self.arm_name,
                   '--cameras', *receipt['review_cameras'], '--output', output)
        receipt['review_views'] = str(output/'report.json')
        receipt['snapshot'] = json.loads((output/'report.json').read_text())['snapshot']

    def run(self, *, review_contact=None, **target):
        """One high-level call when a visual reviewer is available as a callback."""
        result = self.approach(**target)
        if result['status'] == 'needs_contact_review' and review_contact is not None:
            return self.close(review_contact(result))
        return result


def grasp_from_above(*, hub_root, arm, camera, run, target_pixel=None, target_measurement=None,
                     pad_below_top_m, target_review, review_contact=None,
                     contact_labels=(), review_cameras=None, planning_margin_m=None, hover_m=0.,
                     solver='legacy', pad_depth_review='', native_contact_box=None, self_review=None,
                     pointing_tolerance_deg=2., pointing_review='',
                     jaw_offset_hypothesis_m=(0.,0.,0.), alignment_review='', target_ray_tolerance_m=.005,
                     face_camera=None, face_tolerance_deg=None, review_face=None, correct_face=None,
                     face_detail_box=None, face_detail_scale=4,
                     find_api_query=None, find_api_limit=7):
    """Confirm cap plane alignment, approach, review opposing fingers and close."""
    return TopGrasp(hub_root=hub_root, arm=arm, camera=camera, run=run, review_cameras=review_cameras,
        face_camera=face_camera, face_tolerance_deg=face_tolerance_deg, review_face=review_face,
        correct_face=correct_face, face_detail_box=face_detail_box, face_detail_scale=face_detail_scale,
        find_api_query=find_api_query, find_api_limit=find_api_limit).run(
        target_pixel=target_pixel, target_measurement=target_measurement, pad_below_top_m=pad_below_top_m,
        target_review=target_review, review_contact=review_contact,
        contact_labels=contact_labels, planning_margin_m=planning_margin_m, hover_m=hover_m,
        solver=solver, pad_depth_review=pad_depth_review, native_contact_box=native_contact_box,
        self_review=self_review, pointing_tolerance_deg=pointing_tolerance_deg,
        pointing_review=pointing_review, jaw_offset_hypothesis_m=jaw_offset_hypothesis_m,
        alignment_review=alignment_review, target_ray_tolerance_m=target_ray_tolerance_m)


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('hub-root', 'arm', 'camera', 'run'):
        p.add_argument('--'+name, required=True)
    p.add_argument('--review-camera', dest='review_cameras', action='append')
    p.add_argument('--find-api-query', help='Search hub APIs before this action and retain both stages in the grasp receipt')
    p.add_argument('--find-api-after-query', help='Optionally search after the action using the same imported catalog API')
    p.add_argument('--find-api-limit', type=int, default=7)
    p.add_argument('--face-camera', help='RGB-D view of cap front and both fingertips')
    p.add_argument('--face-tolerance-deg', type=float, help='Optional numerical reporting tolerance, not grasp permission')
    p.add_argument('--face-detail-box', nargs=4, type=int)
    p.add_argument('--face-detail-scale', type=int, default=4)
    p.add_argument('--review-face', action='store_true',
                   help='Request fresh exact-image cap/fingertip selections inside the grasp flow')
    p.add_argument('--face-roll-deg', type=float, nargs='+',
                   help='Explicit reviewed correction hypotheses; each public roll is followed by a fresh face measurement')
    p.add_argument('--face-roll-duration-s', type=float, default=5.)
    commands = p.add_subparsers(dest='command', required=True)
    a = commands.add_parser('approach')
    target = a.add_mutually_exclusive_group(required=True)
    target.add_argument('--target-pixel', nargs=2, type=float)
    target.add_argument('--target-measurement', type=Path)
    a.add_argument('--pad-below-top-m', type=float, required=True)
    a.add_argument('--hover-m', type=float, default=0., help='Orientation/hover stage only; refresh target before descent and closure')
    a.add_argument('--target-review', required=True)
    a.add_argument('--contact-label', action='append', default=[])
    a.add_argument('--planning-margin-m', type=float)
    a.add_argument('--solver',choices=['legacy','position_axis'],default='legacy')
    a.add_argument('--pad-depth-review',default='')
    a.add_argument('--pointing-tolerance-deg',type=float,default=2.)
    a.add_argument('--pointing-review',default='')
    a.add_argument('--jaw-offset-hypothesis-m',type=float,nargs=3,default=[0.,0.,0.])
    a.add_argument('--alignment-review',default='')
    a.add_argument('--target-ray-tolerance-m',type=float,default=.005)
    a.add_argument('--review-native-contact-box', dest='native_contact_box', type=float, nargs=4)
    a.add_argument('--self-review', type=Path)
    c = commands.add_parser('close')
    c.add_argument('--review', type=Path, required=True)
    c.add_argument('--bind-reviewed-interpretation',action='store_true',
                   help='Bind supplied actual all-camera judgments to this attempt snapshot')
    c.add_argument('--capture-after',action='store_true',
                   help='Capture all review cameras after closure in the same call')
    commands.add_parser('observe')
    current = commands.add_parser('review-current-pose')
    current.add_argument('--scene-review',required=True)
    current.add_argument('--pointing-tolerance-deg',type=float,default=2.)
    current.add_argument('--pointing-review',default='')
    current.add_argument('--contact-label',action='append',default=[])
    current.add_argument('--current-views',type=Path,help='Reuse fresh unchanged approach images; same all-camera/contact checks apply')
    step = commands.add_parser('approach-step')
    step.add_argument('--distance-m', type=float, required=True, help='Signed displacement along measured vertical; negative is down')
    step.add_argument('--lateral-delta', type=float, nargs=3, default=[0.,0.,0.])
    step.add_argument('--scene-review', required=True)
    step.add_argument('--pointing-tolerance-deg', type=float, default=2.)
    step.add_argument('--pointing-review', default='')
    correction = commands.add_parser('refine-pose')
    correction.add_argument('--scene-review', required=True)
    args = p.parse_args()
    def select_face(views, image, phase):
        request_root = Path(image).parent.parent
        selection_path = request_root/'cap-face-selection.json'
        request = dict(image=image, snapshot=views['snapshot'], detail=views.get('alignment_detail'),
            selection_file=str(selection_path),
            instruction='Select cap FRONT interior as face_polygon and matching actual finger_points; null for hidden tips. Bind to this image SHA256. Set approximately_parallel to your visual judgment and explain it in parallelism_evidence. Approximate alignment is sufficient; angle and depth are supporting measurements, not required numerical gates. This review is mandatory inside the grasp flow.')
        (request_root/'cap-face-request.json').write_text(json.dumps(request, indent=2)+'\n')
        print(json.dumps(request), flush=True)
        while not selection_path.is_file():
            time.sleep(.25)
        return json.loads(selection_path.read_text())
    corrections = iter(args.face_roll_deg or [])
    def correct_face(result):
        angle = next(corrections, None)
        if angle is None:
            return False
        adapter = HubAlignmentAdapter(args.hub_root, args.arm, args.camera,
            cameras=args.review_cameras, duration_s=args.face_roll_duration_s)
        try:
            return adapter.roll(angle)
        except Exception as exc:
            return dict(reached=False, error=str(exc), native=getattr(exc, 'report', {}))
    session = TopGrasp(hub_root=args.hub_root, arm=args.arm, camera=args.camera, run=args.run,
        review_cameras=args.review_cameras, face_camera=args.face_camera,
        face_tolerance_deg=args.face_tolerance_deg, review_face=select_face if args.review_face else None,
        face_detail_box=args.face_detail_box, face_detail_scale=args.face_detail_scale,
        correct_face=correct_face if args.face_roll_deg else None,
        find_api_query=args.find_api_query, find_api_limit=args.find_api_limit)
    if args.command == 'close':
        interpretation=json.loads(args.review.read_text())
        result=session.close_with_evidence(interpretation,
            bind_reviewed=args.bind_reviewed_interpretation,capture_after=args.capture_after)
    elif args.command == 'observe':
        result = session.observe()
    elif args.command == 'refine-pose':
        result = session.refine_pose(args.scene_review)
    elif args.command == 'review-current-pose':
        result=session.review_current_pose(scene_review=args.scene_review,
            pointing_tolerance_deg=args.pointing_tolerance_deg,pointing_review=args.pointing_review,
            contact_labels=args.contact_label,current_views=args.current_views)
    elif args.command == 'approach-step':
        result = session.approach_step(distance_m=args.distance_m, lateral_delta=args.lateral_delta,
            scene_review=args.scene_review, pointing_tolerance_deg=args.pointing_tolerance_deg,
            pointing_review=args.pointing_review)
    else:
        result = session.run(target_pixel=args.target_pixel, target_measurement=args.target_measurement,
                             pad_below_top_m=args.pad_below_top_m, hover_m=args.hover_m,
                             target_review=args.target_review, contact_labels=args.contact_label,
                             planning_margin_m=args.planning_margin_m,
                             solver=args.solver,pad_depth_review=args.pad_depth_review,
                             native_contact_box=args.native_contact_box, self_review=args.self_review,
                             pointing_tolerance_deg=args.pointing_tolerance_deg,
                             pointing_review=args.pointing_review,
                             jaw_offset_hypothesis_m=args.jaw_offset_hypothesis_m,
                             alignment_review=args.alignment_review,
                             target_ray_tolerance_m=args.target_ray_tolerance_m)
    if args.find_api_after_query is not None:
        session._discover_apis(args.find_api_after_query, limit=args.find_api_limit)
        result = session._save(result)
    print(json.dumps({key: result.get(key) for key in
                      ('status', 'pointing', 'contact', 'observation', 'grasp_confirmed', 'error', 'api_search')}
                     | {'receipt': str(session.directory/'receipt.json')}, indent=2))


if __name__ == '__main__':
    main()
