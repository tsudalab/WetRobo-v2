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
from face_alignment import (HubAlignmentAdapter, HubPointingAlignmentAdapter,
                            align_face_to_fingers, render_alignment_detail)


def render_review_detail(views, *, camera, box, scale, output):
    """Render the selected raw frame through the existing pixel_zoom adapter.

    Reuse audit 2026-10-25: find_api(calls=['grasp_from_above',
    'audit_calibration_depth']) found no composition. Extend TopGrasp, importing
    face_alignment.render_alignment_detail -> audit_calibration_depth.pixel_zoom.
    This is pixel inspection, not a calibration check or a grasp verdict.
    """
    frame = next(frame for frame in views['frames'] if frame['camera'] == camera)
    source = Path(frame['raw'])
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    if box is None:
        from PIL import Image
        with Image.open(source) as image:
            box = [0, 0, *image.size]
    identity = dict(camera=camera, source_image=str(source),
                    source_sha256=source_hash, raw_box=list(box), scale=scale,
                    frame_unix_s=frame.get('frame_unix_s'))
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    folder = Path(output)/key
    folder.mkdir(parents=True, exist_ok=True)
    record = folder/'detail.json'
    if record.exists():
        saved = json.loads(record.read_text())
        if Path(saved['image']).is_file() and saved.get('url'):
            return saved
    started = time.monotonic()
    result = dict(render_alignment_detail(source, folder/'detail.png', box, scale),
                  **{k: v for k, v in identity.items() if k not in ('source_image', 'raw_box', 'scale')})
    try:
        result['url'] = HubAlignmentAdapter.publish_detail(result['image'])
    except Exception as exc:
        result['publication_error'] = f'{type(exc).__name__}: {exc}'
    result['elapsed_s'] = time.monotonic()-started
    record.write_text(json.dumps(result, indent=2)+'\n')
    return result


def run_face_correction(adapter, select, output):
    """Reuse existing measured alignment correction and retain its full receipt.

    Reuse audit2026-10-25 found align-grasp-direction already predicts a public
    axial roll from observed pixels and runtime geometry. Expose that adapter in
    this grasp flow instead of requiring a manually guessed wrist angle. This
    correction alone never establishes grasp readiness or triggers closure.
    """
    correction = align_face_to_fingers(adapter, select, output, execute=True)
    motion = dict(correction.get('motion', {}))
    motion.update(composition_status=correction['status'], composition=correction,
        hardware_motion=bool(correction.get('dispatch_attempted')))
    return motion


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
                 find_api_query=None, find_api_limit=7, grasp_part='auto',
                 body_fits_opening=None):
        self.hub_root = Path(hub_root).resolve()
        self.arm_name, self.camera = arm, camera
        self.directory = Path(run).resolve()
        self.review_cameras = list(review_cameras) if review_cameras is not None else None
        self.face_camera = face_camera or camera
        self.face_tolerance_deg = face_tolerance_deg
        self.review_face, self.correct_face = review_face, correct_face
        self.face_detail_box, self.face_detail_scale = face_detail_box, face_detail_scale
        if grasp_part not in ('auto', 'body', 'cap'):
            raise ValueError('grasp_part must be auto, body or cap')
        self.grasp_part = grasp_part
        self.body_fits_opening = body_fits_opening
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

    def _grasp_part(self, receipt):
        """Prefer the body when current observation/operator confirms it fits.

        Reuse audit 2026-10-25: find_api found TopGrasp and align-grasp-direction.
        Extend their target selection, not their geometry or motion controller.
        None means fit is unknown, never a measured width. Explicit cap selection
        remains available for cap manipulation. Resume the recorded target part.
        """
        if self.grasp_part != 'auto':
            return self.grasp_part
        if self.body_fits_opening is True:
            return 'body'
        if self.body_fits_opening is False:
            return 'cap'
        return receipt.get('grasp_part', 'cap')

    def act_and_find(self, action, *, query, limit=7, continue_with=None):
        """Run one existing grasp action, search, optionally review and continue.

        Reuse audit 2026-10-25: find_api(calls=['grasp_from_above','find_api'])
        found no additional composition. TopGrasp already has post-action
        discovery; expose that implementation to Python and the CLI. The
        triangulate_and_grasp and grasp_turn_cycle compositions have different
        measurement/cap-cycle handoffs, so extend this existing API.

        action(session) returns the unmodified lower-level verdict. An optional
        continue_with(first_result, search_record) callback inspects actual
        evidence and invokes an existing action on an appropriate TopGrasp
        session (a fresh run for a new approach). It may return None to finish.
        Catalog entries are suggestions, never executed automatically. Each
        stage retains its complete numbers and image links in one durable
        sequence receipt. Exceptions are recorded and re-raised, never retried.
        """
        if not isinstance(query, str) or not query.strip() or not isinstance(limit, int) or limit < 1:
            raise ValueError('Nonempty find_api query and positive limit required')
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory/f'grasp-search-{time.time_ns()}.json'
        sequence = dict(kind='grasp_search_continue', receipt=str(path),
                        started_s=time.time(), status='running', stages=[])

        def save():
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(sequence, indent=2)+'\n')
            temporary.replace(path)

        def stage(name, call):
            record = dict(name=name, status='running', started_s=time.time())
            sequence['stages'].append(record)
            save()  # Intent survives an interrupted physical dispatch.
            started = time.monotonic()
            try:
                result = call()
                # Snapshot the lower receipt before subsequent _save mutates it.
                record.update(status='returned', result=json.loads(json.dumps(result)))
                return result
            except Exception as exc:
                record.update(status='error', error=f'{type(exc).__name__}: {exc}')
                lower_path = self.directory/'receipt.json'
                if name == 'grasp' and lower_path.exists():
                    record['last_saved_grasp_receipt_path'] = str(lower_path)
                    try:
                        record['last_saved_grasp_receipt'] = json.loads(lower_path.read_text())
                    except (OSError, ValueError) as read_error:
                        record['receipt_read_error'] = str(read_error)
                sequence['status'] = 'interrupted'
                raise
            finally:
                record['elapsed_s'] = time.monotonic()-started
                save()

        first = stage('grasp', lambda: action(self))

        def search():
            self._discover_apis(query, limit=limit)
            return self.api_search

        discovered = stage('find_api', search)
        first['api_sequence'] = str(path)
        self._save(first)
        final = first
        if continue_with is not None:
            next_result = stage('continuation', lambda: continue_with(first, discovered))
            if next_result is not None:
                final = next_result
        sequence.update(status='returned', final_status=final.get('status'),
                        finished_s=time.time())
        save()
        # Do not overwrite the first attempt with the next attempt's state.
        return dict(final, api_sequence=str(path), sequence=sequence)

    def _confirm_cap_face(self, receipt, phase):
        """Compatibility entrypoint; review the currently selected grasp part."""
        return self._confirm_grasp_face(receipt, phase)

    def _confirm_grasp_face(self, receipt, phase):
        """Selected object-face/finger-line review before approach and close.

        Operator requested this inside the grasp flow on 2026-10-24. find_api
        found TopGrasp, face_alignment and measure_body_plane; compose them here.
        The caller reviews the selected body face or cap-front plane and fingertips
        for approximate parallelism in current images. A numerical angle or
        depth dropout cannot override that review; tolerances only annotate
        measurements. No automatic hidden-tip guess or universal angular limit.
        correct_face may perform a reviewed public correction; every correction
        is followed by fresh measurement, never by reusing a previous pass.
        """
        part = self._grasp_part(receipt)
        prefix = part + '_face'
        receipt['grasp_part'] = part
        if self.review_face is None:
            receipt[prefix+'_parallel_confirmed'] = False
            receipt.update(status='needs_'+prefix+'_review',
                next_step=f'Review current {part} reference face and both fingertips for approximate alignment; numerical angle is supporting evidence.')
            self._save(receipt)
            return False
        adapter = HubAlignmentAdapter(self.hub_root, self.arm_name, self.face_camera,
                                      cameras=self.review_cameras)
        previous_status = receipt.get('status')
        corrected = False
        correction_interrupted = False
        while True:
            folder = self.directory/f'{phase}-{part}-face-{time.time_ns()}'
            result = align_face_to_fingers(adapter, self.review_face, folder,
                measure_only=True, tolerance_deg=self.face_tolerance_deg,
                detail_box=self.face_detail_box, detail_scale=self.face_detail_scale)
            receipt.setdefault(prefix+'_checks', []).append(dict(phase=phase, **result))
            measured = result.get('before', {})
            receipt[prefix] = measured
            if corrected and result.get('before_views'):
                views = result['before_views']
                receipt.update(snapshot=views['snapshot'], review_views=views['snapshot']['source'])
                receipt['observation'] = next(f['observation'] for f in views['frames']
                                              if f['camera'] == self.camera)
                from hub.motion import Arm
                arm = Arm(self.arm_name)
                receipt['pointing'] = downward_check(arm.tool_axis(), arm.down_axis(),
                                                     receipt.get('pointing_tolerance_deg', 2.))
            confirmed = (measured.get('kind') == 'camera_frame_line_plane_alignment'
                         and measured.get('approximately_parallel') is True)
            target_id = measured.get('target_id')
            if target_id:
                expected = receipt.setdefault(prefix+'_target_id', target_id)
                if target_id != expected:
                    confirmed = False
                    receipt[prefix+'_identity_error'] = 'Measured face belongs to a different target'
            receipt[prefix+'_parallel_confirmed'] = confirmed
            self._save(receipt)
            if correction_interrupted:
                receipt.update(status='face_correction_interrupted',
                    next_step='Fresh views retained after incomplete correction; review native outcome before a new action.')
                self._save(receipt)
                return False
            if confirmed:
                if corrected:
                    receipt['status'] = previous_status or 'needs_contact_review'
                    if receipt.get('pointing', {}).get('passed') is False:
                        receipt['status'] = 'needs_pose_correction'
                    receipt.pop('next_step', None)
                    self._save(receipt)
                return True
            receipt.update(status='needs_'+prefix+'_alignment',
                           next_step=f'Review actual {part} reference face and both fingertips; preserve an accepted orientation and review opposing contact.')
            self._save(receipt)
            # Never rotate after the pre-close contact review: correction there
            # needs a new approach/contact observation, not an old closing receipt.
            if phase == 'before_close' or self.correct_face is None:
                return False
            correction = self.correct_face(result)
            receipt[prefix+'_checks'][-1]['correction'] = correction
            if isinstance(correction, dict):
                receipt['hardware_motion'] = bool(receipt.get('hardware_motion') or
                    correction.get('hardware_motion') or correction.get('native', {}).get('hardware_motion'))
            corrected = True
            self._save(receipt)
            if not correction:
                return False
            correction_interrupted = isinstance(correction, dict) and correction.get('reached') is not True

    def _save(self, receipt):
        receipt['grasp_part'] = self._grasp_part(receipt)
        if self.body_fits_opening is not None:
            receipt['body_fits_opening'] = self.body_fits_opening
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.api_search is not None:
            history = receipt.setdefault('api_search_history', [])
            if not any(item.get('receipt') == self.api_search['receipt'] for item in history):
                history.append(self.api_search)
            receipt['api_search'] = self.api_search
        self._attach_review_detail(receipt)
        temporary = self.directory / 'receipt.tmp'
        temporary.write_text(json.dumps(receipt, indent=2) + '\n')
        temporary.replace(self.directory / 'receipt.json')
        return receipt

    def _attach_review_detail(self, receipt):
        """Attach current action imagery; never substitute pre-close for post-close.

        Existing face-camera/detail-box/scale arguments select the output. With
        no box, enlarge the full raw frame. No new capture, motion or success
        inference is performed. Rendering errors preserve the physical receipt.
        """
        views = receipt.get('postclose_views')
        source_stage = 'postclose_views' if views is not None else 'review_views'
        if views is None:
            views = receipt.get('review_views')
        if views is None:
            return
        try:
            if isinstance(views, (str, Path)):
                views = json.loads(Path(views).read_text())
            if source_stage == 'postclose_views':
                # The top-level/CLI overview must describe the same action as
                # the detail. Pre-close evidence remains in review_views.
                receipt.pop('snapshot', None)
                if views.get('snapshot') is not None:
                    receipt['snapshot'] = views['snapshot']
            result = render_review_detail(views, camera=self.face_camera,
                box=self.face_detail_box, scale=self.face_detail_scale,
                output=self.directory/'review-details')
            receipt['review_detail'] = dict(result, source_stage=source_stage)
        except Exception as exc:
            receipt['review_detail'] = dict(status='error', source_stage=source_stage,
                camera=self.face_camera, error=f'{type(exc).__name__}: {exc}')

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
        """Review the open pose, optionally correcting face orientation via callback.

        Useful after supported release or empty wrist reset. Does not claim the
        pose is centered; close() still requires independent current finger views.
        No translation or closure is implicit. A supplied correct_face callback
        may rotate; its native receipt and subsequent fresh views are retained.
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

    def close(self, interpretation, *, duration_s=1., settle_s=1.2):
        """Verify measured downward axis AND both fingers, then guarded closure."""
        from hub.motion import Arm
        receipt = json.loads((self.directory/'receipt.json').read_text())
        if receipt['arm'] != self.arm_name or receipt['camera'] != self.camera:
            raise RuntimeError('Attempt belongs to a different arm/camera')
        if receipt['status'] not in ('needs_contact_review', 'contact_review_required',
                                      'needs_cap_face_review', 'needs_cap_face_alignment',
                                      'needs_body_face_review', 'needs_body_face_alignment'):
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
                    or entry.get('consistent_with_'+self._grasp_part(receipt)+'_grasp') is not True):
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
            sys.path.insert(0, str(WORK/'experiments/bottle_to_front'))
            from close_reviewed import close_reviewed
            receipt['close'] = close_reviewed(hub_root=self.hub_root, observation=obs_dir,
                interpretation=review_path, output=close_dir, duration_s=duration_s, settle_s=settle_s)
            receipt['hardware_motion'] = bool(receipt.get('hardware_motion') or
                                              receipt['close'].get('motion_commanded'))
            receipt['status'] = 'closure_interrupted' if 'error' in receipt['close'] else 'closed_unverified'
        except Exception as exc:
            receipt.update(status='closure_interrupted', error=str(exc))
            partial = self.directory/'close/report.json'
            if partial.is_file():
                receipt['close'] = json.loads(partial.read_text())
                receipt['hardware_motion'] = bool(receipt.get('hardware_motion') or
                                                  receipt['close'].get('motion_commanded'))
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
        if not receipt.get(self._grasp_part(receipt)+'_face_parallel_confirmed'):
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

    def close_with_evidence(self, interpretation, *, bind_reviewed=False, capture_after=True,
                            duration_s=1., settle_s=1.2, find_api_query=None,
                            find_api_limit=7, review_event=None):
        """Close, search/capture current views, and record an image-reviewed event.

        Reuse audit2026-10-25: find_api located TopGrasp and
        reviewed-move-capture-and-event; extend this composition by importing
        close_reviewed, capture_views and the existing event review backend.
        review_event(result) supplies a judgment bound to postclose_views; no
        collision/drop/success is inferred from aperture alone. Receipt retains
        timings, native outcomes and images even if capture/review fails.
        """
        if bind_reviewed:
            from bind_multiview_review import bind
            receipt=json.loads((self.directory/'receipt.json').read_text())
            interpretation=bind(json.loads(Path(receipt['review_views']).read_text()),interpretation)
        started = time.monotonic()
        result=self.close(interpretation, duration_s=duration_s, settle_s=settle_s)
        if (capture_after or review_event is not None or find_api_query is not None) and result.get('status') in ('closed_unverified','closure_interrupted'):
            tick = time.monotonic()
            try:
                sys.path.insert(0, str(WORK/'experiments/molmo_er_grasp'))
                from capture_views import capture_views, capture_and_find_api
                options = dict(hub_root=self.hub_root, arm=self.arm_name,
                    cameras=result['review_cameras'], output=self.directory/'postclose-views')
                if find_api_query is None:
                    result['postclose_views'] = capture_views(**options)
                else:
                    captured = capture_and_find_api(**options, query=find_api_query,
                        limit=find_api_limit, search_first=True)
                    result['postclose_capture_search'] = captured
                    result['postclose_views'] = captured['stages']['capture']['report']
                result['postclose_capture'] = dict(status='captured', elapsed_s=time.monotonic()-tick)
            except Exception as exc:
                result['postclose_capture'] = dict(status='error', error=str(exc), elapsed_s=time.monotonic()-tick)
            self._save(result)
            if review_event is not None and 'postclose_views' in result:
                try:
                    result = self.review_close_event(review_event(result))
                except Exception as exc:
                    result['postclose_review_error'] = str(exc)
        result['close_composition_elapsed_s'] = time.monotonic()-started
        self._save(result)
        return result

    def review_close_event(self, review):
        """Resume only event review after closure; never dispatch closure again.

        Reuses move_reviewed's exact-view event binding and hub.clips.request
        (the MCP mark_event backend), including observed_at_s when supplied.
        An inflight/unknown event is not retried because it may already exist.
        """
        result = json.loads((self.directory/'receipt.json').read_text())
        event_dir = self.directory/'postclose-event'
        event_path = event_dir/'report.json'
        if event_path.exists():
            result['postclose_event'] = json.loads(event_path.read_text())
            return self._save(result)
        views = result['postclose_views']
        report = dict(kind='reviewed_close_event', status='awaiting_event_review', stages={
            'move_capture': dict(report=dict(before=dict(arm=self.arm_name),
                stages=dict(capture=dict(report=views))))})
        sys.path.insert(0, str(WORK/'experiments/bottle_to_front'))
        from move_reviewed import _review_event
        event_dir.mkdir(exist_ok=True)
        try:
            _review_event(report, review, self.hub_root, event_dir, None)
        finally:
            result['postclose_event'] = report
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
                     find_api_query=None, find_api_limit=7, grasp_part='auto',
                     body_fits_opening=None):
    """Select the grasp part, review alignment and opposing fingers, then close."""
    return TopGrasp(hub_root=hub_root, arm=arm, camera=camera, run=run, review_cameras=review_cameras,
        face_camera=face_camera, face_tolerance_deg=face_tolerance_deg, review_face=review_face,
        correct_face=correct_face, face_detail_box=face_detail_box, face_detail_scale=face_detail_scale,
        find_api_query=find_api_query, find_api_limit=find_api_limit,
        grasp_part=grasp_part, body_fits_opening=body_fits_opening).run(
        target_pixel=target_pixel, target_measurement=target_measurement, pad_below_top_m=pad_below_top_m,
        target_review=target_review, review_contact=review_contact,
        contact_labels=contact_labels, planning_margin_m=planning_margin_m, hover_m=hover_m,
        solver=solver, pad_depth_review=pad_depth_review, native_contact_box=native_contact_box,
        self_review=self_review, pointing_tolerance_deg=pointing_tolerance_deg,
        pointing_review=pointing_review, jaw_offset_hypothesis_m=jaw_offset_hypothesis_m,
        alignment_review=alignment_review, target_ray_tolerance_m=target_ray_tolerance_m)


def continue_cli_action(first_result, search_record, arguments_path):
    """Let the reviewer supply the next existing CLI action after actual results.

    Reuses main's argument parsing and public actions; no second grasp runner.
    The JSON is an argument list, not a shell command or a catalog suggestion.
    """
    path = Path(arguments_path)
    request = dict(arguments_file=str(path.resolve()), status=first_result.get('status'),
        snapshot=first_result.get('snapshot'), search_receipt=search_record.get('receipt'),
        instruction='Review the actual result, then supply the next existing grasp CLI argument list as JSON, or null to finish. No shell command and no automatic catalog execution.')
    print(json.dumps(request), flush=True)
    while not path.is_file():
        time.sleep(.25)
    arguments = json.loads(path.read_text())
    if arguments is None:
        return None
    if not isinstance(arguments, list) or not all(isinstance(arg, str) for arg in arguments):
        raise ValueError('Continuation must be a JSON list of CLI arguments, or null')
    return main(arguments)


def main(argv=None):
    """Reuse TopGrasp discovery and current-state action from one command.

    Reuse audit 2026-10-25: the catalog and existing TopGrasp already provide
    search-before-action. HubAlignmentAdapter already accepts direction; expose
    it here after trial675 stalled, without copying its runtime angle predictor.
    """
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('hub-root', 'arm', 'camera', 'run'):
        p.add_argument('--'+name, required=True)
    p.add_argument('--review-camera', dest='review_cameras', action='append')
    p.add_argument('--find-api-query', help='Search hub APIs before this action and retain both stages in the grasp receipt')
    p.add_argument('--find-api-after-query', help='Optionally search after the action using the same imported catalog API')
    p.add_argument('--continue-args', type=Path,
                   help='After action/search, wait for an agent-reviewed JSON argument list for the next existing CLI action (null finishes)')
    p.add_argument('--find-api-limit', type=int, default=7)
    p.add_argument('--grasp-part', choices=['auto', 'body', 'cap'], default='auto')
    p.add_argument('--body-fits-opening', action=argparse.BooleanOptionalAction, default=None,
                   help='Current measured/visually reviewed fit; auto prefers body when true')
    p.add_argument('--face-camera', help='RGB-D view of selected object face and both fingertips')
    p.add_argument('--face-tolerance-deg', type=float, help='Optional numerical reporting tolerance, not grasp permission')
    p.add_argument('--face-detail-box', nargs=4, type=int)
    p.add_argument('--face-detail-scale', type=int, default=4)
    p.add_argument('--review-face', action='store_true',
                   help='Request fresh exact-image object-face/fingertip selections inside the grasp flow')
    p.add_argument('--face-roll-deg', type=float, nargs='+',
                   help='Explicit reviewed correction hypotheses; each public roll is followed by a fresh face measurement')
    p.add_argument('--face-roll-duration-s', type=float, default=5.)
    p.add_argument('--face-auto-roll', action='store_true',
                   help='Use existing image-directed axial-roll correction once after a negative face review')
    p.add_argument('--face-roll-direction', type=int, choices=[-1, 1],
                   help='Optional reviewed search direction for auto-roll, e.g. away from an observed stall; angle remains measured at runtime')
    p.add_argument('--face-pointing-tilts-deg', type=float, nargs='+',
                   help='Use existing jaw-preserving pointing alignment after a negative face review; absolute tilt hypotheses from runtime down, not changes from the current axis')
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
    c.add_argument('--duration-s', type=float, default=1.)
    c.add_argument('--settle-s', type=float, default=1.2)
    c.add_argument('--postclose-find-api-query')
    c.add_argument('--postclose-find-api-limit', type=int, default=7)
    c.add_argument('--review-event', action='store_true',
                   help='Capture after close and wait for agent image review, then mark event in this call')
    event = commands.add_parser('close-event-review')
    event.add_argument('--review', type=Path, required=True)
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
    args = p.parse_args(argv)
    if args.continue_args is not None and args.find_api_after_query is None:
        p.error('--continue-args requires --find-api-after-query')
    def select_face(views, image, phase, *, projected=False):
        request_root = Path(image).parent.parent
        receipt_path = session.directory/'receipt.json'
        part = session._grasp_part(json.loads(receipt_path.read_text()) if receipt_path.exists() else {})
        stem = (part+'-direction-'+phase) if projected else part+'-face'
        face_description = 'cap FRONT interior' if part == 'cap' else 'reviewed body reference face (identify its physical landmark, not the cap)'
        selection_path = request_root/(stem+'-selection.json')
        request = dict(image=image, snapshot=views['snapshot'], detail=views.get('alignment_detail'),
            selection_file=str(selection_path),
            grasp_part=part,
            instruction=('Select a reviewed in-plane reference_line and matching actual finger_points on this exact raw image. Record target_id, face_landmark, finger_landmark, image SHA256/dimensions and provenance. This projected correction hypothesis is followed by a new object-face review; it does not certify3D alignment.' if projected else
            f'Select {face_description} as face_polygon and matching actual finger_points; null for hidden tips. Bind to this image SHA256. Set approximately_parallel to your visual judgment and explain it in parallelism_evidence. Approximate alignment is sufficient; preserve an operator-accepted orientation rather than optimizing a numerical angle. Angle and depth are supporting measurements, not required numerical gates.'))
        (request_root/(stem+'-request.json')).write_text(json.dumps(request, indent=2)+'\n')
        print(json.dumps(request), flush=True)
        while not selection_path.is_file():
            time.sleep(.25)
        return json.loads(selection_path.read_text())
    corrections = iter(args.face_roll_deg or [])
    pointing_used = False
    def correct_face(result):
        nonlocal pointing_used
        if (args.face_auto_roll or args.face_pointing_tilts_deg) and not pointing_used:
            # Reuse the existing correction composition and geometry; do not
            # turn the screen angle into a joint command or copy its planner.
            pointing_used = True
            if args.face_auto_roll:
                adapter = HubAlignmentAdapter(args.hub_root, args.arm, args.face_camera or args.camera,
                    cameras=args.review_cameras, duration_s=args.face_roll_duration_s,
                    direction=args.face_roll_direction)
            else:
                adapter = HubPointingAlignmentAdapter(args.hub_root, args.arm, args.face_camera or args.camera,
                    cameras=args.review_cameras, duration_s=args.face_roll_duration_s,
                    pointing_tilts_deg=args.face_pointing_tilts_deg)
            return run_face_correction(adapter,
                lambda views, image, phase: select_face(views, image, phase, projected=True),
                Path(args.run)/f'face-direction-correction-{time.time_ns()}')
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
        correct_face=correct_face if args.face_auto_roll or args.face_roll_deg or args.face_pointing_tilts_deg else None,
        find_api_query=args.find_api_query, find_api_limit=args.find_api_limit,
        grasp_part=args.grasp_part, body_fits_opening=args.body_fits_opening)
    def action(session):
        if args.command == 'close':
            interpretation=json.loads(args.review.read_text())
            def review_event(result):
                selection = session.directory/'postclose-event-review.json'
                request = dict(selection_file=str(selection.resolve()),
                    views=result['postclose_views']['snapshot']['source'],
                    snapshot=result['postclose_views']['snapshot'],
                    instruction='Inspect every current panel. Supply views, kind (native event kind or null), note, task and optional observed_at_s. Event review never authorizes another closure.')
                (session.directory/'postclose-event-request.json').write_text(json.dumps(request, indent=2)+'\n')
                print(json.dumps(request), flush=True)
                while not selection.is_file():
                    time.sleep(.25)
                return json.loads(selection.read_text())
            result=session.close_with_evidence(interpretation,
                bind_reviewed=args.bind_reviewed_interpretation,capture_after=args.capture_after,
                duration_s=args.duration_s, settle_s=args.settle_s,
                find_api_query=args.postclose_find_api_query, find_api_limit=args.postclose_find_api_limit,
                review_event=review_event if args.review_event else None)
        elif args.command == 'close-event-review':
            result=session.review_close_event(json.loads(args.review.read_text()))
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
        return result

    result = (session.act_and_find(action, query=args.find_api_after_query,
                                  limit=args.find_api_limit,
                                  continue_with=(lambda first, search: continue_cli_action(
                                      first, search, args.continue_args)) if args.continue_args else None)
              if args.find_api_after_query is not None else action(session))
    print(json.dumps({key: result.get(key) for key in
                      ('status', 'pointing', 'contact', 'observation', 'grasp_confirmed', 'error',
                       'api_search', 'api_sequence', 'snapshot', 'review_detail')}
                     | {'receipt': str(session.directory/'receipt.json')}, indent=2))
    return result


if __name__ == '__main__':
    main()
