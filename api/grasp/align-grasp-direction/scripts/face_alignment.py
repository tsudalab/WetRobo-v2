"""Compose face/fingertip measurement, public roll and new-image verification.

Added 2026-10-24; hardware qualification is recorded separately from offline tests.
find_api found inspect-grasp-alignment, direction_alignment and hub.tool_roll;
this module calls those APIs, without copying their geometry or controller.
Selections come from a reviewer/detector callback on each exact captured image.
No cap detector, hidden-tip inference, grasp, descent or automatic retry is implied.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

from direction_alignment import predicted_image_error, signed_line_difference, line_direction

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'inspect-grasp-alignment/scripts'))
from grasp_alignment import write_overlay


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def measure_face_alignment(image, selection, output, *, tolerance_deg=None, observation=None):
    """Annotate observed cap-face reference and matching actual fingertips.

    tolerance_deg is an optional reporting criterion, never an actuator gate.
    Returned parallelism concerns only the selected image projection.
    """
    if 'face_polygon' in selection:
        from face_plane import measure_face_plane
        return measure_face_plane(image, observation, selection, output, tolerance_deg=tolerance_deg)
    if tolerance_deg is not None and not 0 <= tolerance_deg <= 90:
        raise ValueError('Image reporting tolerance must be in [0,90]')
    result = write_overlay(image, selection, output)
    result['parallel_tolerance_deg'] = tolerance_deg
    result['projected_parallel_within_tolerance'] = (
        None if tolerance_deg is None else result['projected_angle_difference_deg'] <= tolerance_deg)
    result['artifacts'] = {name: str(Path(output).resolve()/name)
                           for name in ('overview.svg', 'detail.svg', 'report.json')}
    save(Path(output)/'report.json', result)
    return result


def roll_closing_alignment(mounted, up, angle):
    """Report predicted finger tilt using flask-level-grasp's existing metric.

    Runtime mounted frame and gravity are supplied by the adapter. This is a
    hypothesis for image review, not a contact verdict or movement threshold.
    """
    import numpy as np
    from scipy.spatial.transform import Rotation
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'see/molmo_er_grasp'))
    from rank_closing_alignment import alignment
    closing = mounted@Rotation.from_euler('z', angle, degrees=True).as_matrix()[:, 1]
    desired = np.cross(up, mounted[:, 2])
    if np.linalg.norm(desired) < 1e-8:
        desired = mounted[:, 1]
    return alignment(closing, desired, up)


def rank_roll_candidates(measurement, modeled_start_line, candidates, *, prefer_level=False,
                         prefer_support_reference=False):
    """Rank runtime hypotheses by image error, optionally prioritizing levelness."""
    ranked = []
    for candidate in candidates:
        error = predicted_image_error(measurement['face_line_px'], measurement['finger_line_px'],
                                      modeled_start_line, candidate['modeled_line'])
        ranked.append(dict(candidate, predicted_image_error_deg=error))
    if prefer_support_reference:
        return sorted(ranked, key=lambda r: (r['full_3d_alignment_deg'],
            abs(r['predicted_image_error_deg']), abs(r['angle_deg'])))
    return sorted(ranked, key=lambda r: (
        (r['closing_axis_tilt_from_support_deg'],) if prefer_level else ()) +
        (abs(r['predicted_image_error_deg']), abs(r['angle_deg'])))


def render_alignment_detail(image, output, box, scale=4):
    """Reuse audit_calibration_depth.pixel_zoom before landmark review.

    find_api for audit_calibration_depth + run_face_alignment found no existing
    composition on2026-10-24; extend this workflow rather than create a parallel one.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'see/molmo_er_grasp'))
    from audit_calibration_depth import pixel_zoom
    destination = pixel_zoom(image, box, output, scale=scale)
    return dict(image=str(destination), source_image=str(image), raw_box=list(box),
                scale=scale, status='rendered', interpretation='original pixels enlarged; no inferred detail')


def rotate_to_reveal(adapter, output, angle_deg):
    """One public visibility probe, monitored by the caller with stop_arm.

    The signed extent and duration are trial inputs, not an alignment claim.
    find_api located the existing continuous roll adapter; reuse it unchanged.
    Always retain the native interruption receipt and new images after a stop.
    """
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(kind='reveal_fingertips', status='started', angle_deg=angle_deg,
                  started_s=time.time(), dispatch_attempted=False, alignment_verified=False)
    try:
        report['before_views'] = adapter.observe(output/'before')
        report['native_preview'] = adapter.preview(angle_deg)
        report.update(status='dispatching', dispatch_attempted=True)
        save(output/'report.json', report)
        print(json.dumps(dict(status='dispatching', report=str(output/'report.json'))), flush=True)
        report['motion'] = adapter.roll(angle_deg)
        report['status'] = 'awaiting_visibility_review'
    except Exception as exc:
        report.update(status='interrupted', error=str(exc), motion=getattr(exc, 'report', {}))
    finally:
        report['finished_s'] = time.time()
        save(output/'report.json', report)
        report['after_views'] = adapter.observe(output/'after')
        save(output/'report.json', report)
    return report


def align_face_to_fingers(adapter, select, output, *, execute=False, tolerance_deg=None,
                          detail_box=None, detail_scale=4, measure_only=False):
    """One capture/measure/plan[/roll/capture/measure] call with retained evidence.

    adapter: observe(path), image(views), predict(views, measurement),
    preview(angle), roll(angle). select(views, image_path, phase) returns a
    hash-bound selection after reviewing actual landmarks and the rotation area.
    Use the same physical target identity in both selections. Missing visibility
    may be reported by raising an error; no substitute model landmarks are used.
    An exception from a dispatched move still leads to a new capture and report.
    There are no automatic corrective retries or profile changes.
    """
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(kind='face_fingertip_alignment', status='started', started_s=time.time(),
                  dispatch_attempted=False, alignment_verified=False, grasp_verified=False)
    def persist():
        save(output/'report.json', report)
    def measure(phase):
        views = adapter.observe(output/phase)
        report[phase+'_views'] = views
        persist()
        image = adapter.image(views)
        if detail_box is not None:
            detail = render_alignment_detail(image, output/(phase+'_detail.png'), detail_box, detail_scale)
            if hasattr(adapter, 'publish_detail'):
                detail['url'] = adapter.publish_detail(detail['image'])
            report[phase+'_detail'] = detail
            views['alignment_detail'] = detail
            persist()
        selection = select(views, image, phase)
        measured = measure_face_alignment(image, selection, output/(phase+'_alignment'),
            tolerance_deg=tolerance_deg,
            observation=adapter.frame(views)['observation'] if 'face_polygon' in selection else None)
        if 'face_polygon' in selection and hasattr(adapter, 'publish_detail'):
            measured['image_url'] = adapter.publish_detail(measured['artifacts']['review.png'])
        report[phase] = measured
        persist()
        return views, measured
    try:
        views, before = measure('before')
        if measure_only:
            report['status'] = 'measured_only'
            return report
        report['prediction'] = adapter.predict(views, before)
        ranked = rank_roll_candidates(before, report['prediction']['modeled_start_line'],
                                      report['prediction']['candidates'],
                                      prefer_level=getattr(adapter, 'prefer_level', False),
                                      prefer_support_reference=getattr(adapter, 'support_reference', False))
        report['ranked_candidates'] = ranked
        if not ranked:
            report['status'] = 'no_roll_candidate'
            return report
        selected = ranked[0]
        report['selected'] = selected
        angle = selected['angle_deg']
        report['native_preview'] = (adapter.preview_candidate(selected)
            if hasattr(adapter, 'preview_candidate') else adapter.preview(angle)) if angle != 0 else None
        report['status'] = 'planned'
        persist()
        if not execute:
            return report
        if angle == 0:
            report['status'] = 'no_rotation_selected'
            return report
        report['dispatch_attempted'] = True
        report['status'] = 'dispatching'
        persist()
        try:
            report['motion'] = (adapter.execute_candidate(selected)
                if hasattr(adapter, 'execute_candidate') else adapter.roll(angle))
        except Exception as exc:
            report['motion_error'] = str(exc)
            report['motion'] = getattr(exc, 'report', {})
        # Capture even after a partial move or native refusal; don't blindly retry.
        _, after = measure('after')
        same_target = before['target_id'] is not None and before['target_id'] == after['target_id']
        report['same_target'] = same_target
        before_angle = before.get('projected_angle_difference_deg')
        after_angle = after.get('projected_angle_difference_deg')
        report['observed_angle_improvement_deg'] = (
            before_angle-after_angle
            if same_target and before_angle is not None and after_angle is not None else None)
        report['status'] = ('motion_incomplete' if 'motion_error' in report or
                            report['motion'].get('reached') is not True else
                            'measured_after_motion' if same_target else 'target_identity_changed')
    except Exception as exc:
        report.update(status='incomplete', error=str(exc))
    finally:
        report['finished_s'] = time.time()
        persist()
    return report


class HubAlignmentAdapter:
    """Hardware layer: runtime camera/geometry and public leased axial roll.

    Camera projection must have accepted extrinsics. Extra cameras, including
    RGB-D cameras without extrinsics, remain available for visual/depth review.
    direction=None considers both directions; +/-1 selects an explicitly reviewed
    direction, e.g. away from a previously measured stall. It is not a new limit.
    """
    def __init__(self, hub_root, arm, camera, *, cameras=None, duration_s=5.,
                 sample_step_deg=1., direction=None, prefer_level=False):
        if not math.isfinite(sample_step_deg) or sample_step_deg <= 0 or direction not in (None, -1, 1):
            raise ValueError('Positive search resolution and optional signed direction required')
        sys.path.insert(0, str(hub_root))
        from hub.motion import Arm
        self.arm = Arm(arm, token='')  # read-only until roll() loads the caller lease
        self.arm_name, self.camera, self.cameras = arm, camera, cameras
        self.duration_s, self.sample_step_deg, self.direction = duration_s, sample_step_deg, direction
        self.prefer_level = prefer_level

    def observe(self, output):
        from hub.multiview import snapshot_all
        self.run_output = Path(output).parent
        return snapshot_all(arm=self.arm_name, cameras=self.cameras, output=output)

    def frame(self, views):
        return next(frame for frame in views['frames'] if frame['camera'] == self.camera)

    @staticmethod
    def publish_detail(image):
        import shutil
        from hub import identity, registry
        member = identity.current_member()
        name = f'face-detail-{time.time_ns()}.png'
        destination = registry.ROOT/'state/analysis'/member/name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(image, destination)
        return f'{registry.MONITOR_URL}/analysis/{member}/{name}'

    def image(self, views):
        # Always raw pixels, matching stored intrinsics; never mix display rotation.
        return self.frame(views)['raw']

    def predict(self, views, measurement):
        import numpy as np
        from scipy.spatial.transform import Rotation
        from hub import clearance, vision
        frame = np.load(Path(self.frame(views)['observation'])/'frame.npz')
        fx, fy, cx, cy = frame['intrinsics']
        basis = vision.to_robot(self.camera, np.vstack([np.zeros(3), np.eye(3)]))
        origin_camera, rotation_camera = basis[0], (basis[1:]-basis[0]).T
        mounted, origin = clearance.link6_pose(self.arm)
        jaw = origin+mounted@np.asarray(self.arm.profile['tool']['jaw_point_link6_m'])
        # The segment is a direction probe, not an assumed physical finger span.
        span = np.linalg.norm(self.arm.profile['tool']['jaw_point_link6_m'])
        def projected_line(angle):
            axis = mounted@Rotation.from_euler('z', angle, degrees=True).as_matrix()[:, 1]
            points = (np.array([jaw-span*axis, jaw+span*axis])-origin_camera)@rotation_camera
            return np.column_stack([points[:, 0]/points[:, 2]*fx+cx,
                                    points[:, 1]/points[:, 2]*fy+cy]).tolist()
        def candidate(angle):
            row = dict(angle_deg=angle, modeled_line=projected_line(angle))
            if self.prefer_level:
                # Reuse audit2026-10-25: find_api returned flask-level-grasp and
                # rank_closing_alignment.alignment. Reuse its gravity metric;
                # its historical fixed-q6 controller is not needed for driven roll.
                row.update(roll_closing_alignment(mounted, -self.arm.down_axis(), angle))
            return row
        candidates = [candidate(0.)]
        ranges, unavailable = [], []
        for direction in ((-1, 1) if self.direction is None else (self.direction,)):
            try:
                bound = self.arm.maximum_tool_roll(direction)
            except Exception as exc:
                unavailable.append(dict(direction=direction, error=str(exc)))
                continue
            ranges.append(bound)
            maximum = abs(bound['angle_deg'])
            angles = np.arange(self.sample_step_deg, maximum, self.sample_step_deg).tolist()+[maximum]
            for magnitude in angles:
                angle = direction*magnitude
                candidates.append(candidate(angle))
        return dict(modeled_start_line=projected_line(0.), candidates=candidates,
                    command_ranges=ranges, unavailable_directions=unavailable,
                    runtime_state=self.arm.state(),
                    limitation='Observed line anchors modeled angular change; command bounds are not physical travel certification.')

    def preview(self, angle):
        return self.arm.plan_tool_roll(angle, self.camera)

    def roll(self, angle):
        from hub import identity, leases
        from hub.motion import Arm
        token = identity.load_token(self.arm_name)
        if not token or not leases.check(self.arm_name, token):
            raise RuntimeError('Own active lease required')
        leases.renew(self.arm_name, token)
        self.arm = Arm(self.arm_name, token=token)
        return self.arm.roll_tool_continuous(angle, self.camera, duration_s=self.duration_s)


class HubPointingAlignmentAdapter(HubAlignmentAdapter):
    """Jaw-preserving pointing alternative using the existing Cartesian planner.

    Tilts are explicit experiment candidates, not new actuator limits. Reuses
    validate_pose and move_reviewed from this workspace, also used by the earlier
    operator-approved pointing alignment. The measured wrist remains unchanged.
    The start_recovery_tolerance_deg argument forwards validate_pose's existing
    monotonic inward recovery criterion and move_reviewed's matching argument.
    It does not change model bounds, terminal requirements or public guards.
    """
    def __init__(self, *args, pointing_tilts_deg=None, response_trial=None, azimuth_step_deg=30.,
                 start_recovery_tolerance_deg=.5, support_reference=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.tilts = list(pointing_tilts_deg or [])
        self.response_trial = Path(response_trial) if response_trial else None
        self.azimuth_step = azimuth_step_deg
        self.start_recovery_tolerance_deg = start_recovery_tolerance_deg
        self.support_reference = support_reference
        if (not self.tilts and not self.response_trial) or not all(math.isfinite(t) and 0<t<90 for t in self.tilts):
            raise ValueError('Explicit finite pointing search tilts between0and90degrees required')
        if not math.isfinite(azimuth_step_deg) or azimuth_step_deg <= 0:
            raise ValueError('Positive finite azimuth search resolution required')
        experiments = Path(__file__).resolve().parents[3]
        for folder in ('see/molmo_er_grasp', 'carry/bottle_to_front'):
            sys.path.insert(0, str(experiments/folder))

    def measured_support_reference(self, views, measurement, up):
        """Reuse direction-plane reconstruction for a reviewed horizontal edge.

        find_api2026-10-27 found review_body_vertical and rank_closing_alignment.
        Intersect the selected edge's registered ray plane with runtime up,
        then use the existing full3D line metric for both levelness and heading.
        The caller asserts the edge is horizontal; no depth, stored pose or new
        motion threshold is introduced. This is a hypothesis, not grasp proof.
        """
        from types import SimpleNamespace
        from hub import vision, registry, identity
        sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cap/cap_rotation'))
        from review_body_vertical import review_camera_line, direction_from_planes
        output = self.run_output/'support-reference'
        output.mkdir(parents=True, exist_ok=True)
        options = SimpleNamespace(views=Path(self.frame(views)['observation']).parent,
                                  output=output)
        overlay, normal = review_camera_line(options, self.camera,
            measurement['face_line_px'], up, vision, registry, identity)
        direction, singular = direction_from_planes([normal, up], up)
        return dict(direction_robot=direction.tolist(), constraint_singular_values=singular.tolist(),
                    overlay=overlay, assumption='Reviewed body edge is parallel to the support plane; runtime up is its normal')

    def predict(self, views, measurement):
        if self.response_trial:
            return self.predict_from_response(views, measurement)
        import numpy as np
        from scipy.spatial.transform import Rotation
        from hub import clearance, vision
        from validate_pose import plan_pose
        frame = np.load(Path(self.frame(views)['observation'])/'frame.npz')
        fx, fy, cx, cy = frame['intrinsics']
        basis = vision.to_robot(self.camera, np.vstack([np.zeros(3), np.eye(3)]))
        camera_origin, camera_rotation = basis[0], (basis[1:]-basis[0]).T
        q = self.arm.q().copy()
        mounted, origin = clearance.link6_pose(self.arm)
        offset = np.asarray(self.arm.profile['tool']['jaw_point_link6_m'])
        jaw = origin+mounted@offset
        fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
        mount = Rotation.from_euler('z', self.arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
        def line(rotation, centre):
            axis = rotation[:, 1]*np.linalg.norm(offset)
            p = (np.array([centre-axis, centre+axis])-camera_origin)@camera_rotation
            return np.column_stack([p[:, 0]/p[:, 2]*fx+cx, p[:, 1]/p[:, 2]*fy+cy]).tolist()
        start_line = line(mounted, jaw)
        candidates = [dict(angle_deg=0., kind='no_op', modeled_line=start_line)]
        rejected = []
        down = self.arm.down_axis()
        reference = self.measured_support_reference(views, measurement, -down) if self.support_reference else None
        def attach_alignment(candidate, rotation):
            if reference is not None:
                from rank_closing_alignment import alignment
                candidate.update(alignment(rotation[:, 1], reference['direction_robot'], -down))
            elif self.prefer_level:
                candidate.update(roll_closing_alignment(rotation, -down, 0.))
        attach_alignment(candidates[0], mounted)
        seed = np.eye(3)[np.argmin(abs(down))]
        tangent = np.cross(down, seed); tangent /= np.linalg.norm(tangent)
        other = np.cross(down, tangent)
        try:
            for tilt in self.tilts:
                for azimuth in np.arange(0., 360., self.azimuth_step):
                    axis = down*np.cos(np.radians(tilt))+np.sin(np.radians(tilt))*(
                        tangent*np.cos(np.radians(azimuth))+other*np.sin(np.radians(azimuth)))
                    desired = self.arm._rotation_pointing(axis)@fixed@mount
                    goal = jaw-desired@offset
                    plan = plan_pose(self.arm, goal, axis, duration_s=self.duration_s, solver='position_axis',
                                     start_settle_tolerance_rad=np.radians(self.start_recovery_tolerance_deg))
                    if not plan['valid']:
                        rejected.append(dict(tilt_deg=tilt, azimuth_deg=float(azimuth), reasons=plan['reasons']))
                        continue
                    pose = self.arm._fk_pose(plan['nominal_terminal_q'])
                    rotation = pose.rotation().as_matrix()@fixed@mount
                    predicted_jaw = pose.translation()+rotation@offset
                    candidates.append(dict(kind='pointing', angle_deg=tilt, tilt_deg=tilt,
                        azimuth_deg=float(azimuth), tool_axis=axis.tolist(), plan=plan,
                        modeled_line=line(rotation, predicted_jaw),
                        predicted_jaw_drift_m=float(np.linalg.norm(predicted_jaw-jaw))))
                    attach_alignment(candidates[-1], rotation)
        finally:
            self.arm.ik.update_configuration(q)
        return dict(modeled_start_line=start_line, candidates=candidates, rejected=rejected,
                    support_reference=reference,
                    runtime_state=self.arm.state(),
                    limitation='Local image response hypothesis for jaw-preserving pointing; verify actual tips and cap face afterward.')

    def predict_from_response(self, views, measurement):
        """Use one observed pointing response locally, without changing calibration."""
        import numpy as np
        from hub import clearance
        from validate_pose import plan_pose
        prior = json.loads(self.response_trial.read_text())
        def observation(phase):
            frame = next(f for f in prior[phase+'_views']['frames'] if f['camera'] == self.camera)
            return json.loads((Path(frame['observation'])/'report.json').read_text())
        before, after = observation('before'), observation('after')
        delta = signed_line_difference(prior['after']['finger_direction_deg'], prior['before']['finger_direction_deg'])
        correction = signed_line_difference(measurement['face_direction_deg'], measurement['finger_direction_deg'])
        current_axis = self.arm.tool_axis()
        axis, fraction = response_axis(before['tool_axis'], after['tool_axis'], current_axis,
                                       delta, correction)
        mounted, origin = clearance.link6_pose(self.arm)
        offset = np.asarray(self.arm.profile['tool']['jaw_point_link6_m'])
        jaw = origin+mounted@offset
        # This hardware's registered jaw offset is axial; a non-axial tool uses
        # the ordinary full-rotation predictor instead of this local shortcut.
        if np.any(offset[:2] != 0):
            raise ValueError('Measured-response adapter requires an axial registered jaw offset')
        goal = jaw-offset[2]*axis
        plan = plan_pose(self.arm, goal, axis, duration_s=self.duration_s, solver='position_axis',
                         start_settle_tolerance_rad=np.radians(self.start_recovery_tolerance_deg))
        start_line = measurement['finger_line_px']
        expected = math.radians(measurement['finger_direction_deg']+fraction*delta)
        turn = float(np.degrees(np.arccos(np.clip(current_axis@axis, -1, 1))))
        candidates = [dict(kind='no_op', angle_deg=0., modeled_line=start_line)]
        if plan['valid']:
            candidates.append(dict(kind='pointing', angle_deg=turn, tool_axis=axis.tolist(), plan=plan,
                modeled_line=[[0., 0.], [math.cos(expected), math.sin(expected)]],
                response_fraction=fraction, observed_response_deg=delta,
                response_trial=str(self.response_trial), prediction_source='measured local response'))
        if self.prefer_level:
            from scipy.spatial.transform import Rotation
            up = -self.arm.down_axis()
            candidates[0].update(roll_closing_alignment(mounted, up, 0.))
            if plan['valid']:
                fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
                mount = Rotation.from_euler('z', self.arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
                rotation = self.arm._fk_pose(plan['nominal_terminal_q']).rotation().as_matrix()@fixed@mount
                candidates[-1].update(roll_closing_alignment(rotation, up, 0.))
        return dict(modeled_start_line=start_line, candidates=candidates, response_plan=plan,
                    runtime_state=self.arm.state(),
                    limitation='One observed local pointing response; target and landmark identity must remain consistent; verify new image.')

    def preview_candidate(self, candidate):
        from hub import clearance
        from validate_pose import audit_sweep
        save(self.run_output/'pointing_candidate.json', candidate)
        path = clearance.check_path(self.arm, [candidate['plan']['goal']], camera=self.camera)
        sweep = audit_sweep(self.arm, candidate['plan'], self.camera, False, [],
                            self.run_output/'pointing_sweep')
        return dict(path=path, articulated=sweep)

    def execute_candidate(self, candidate):
        from move_reviewed import move_reviewed
        from hub.motion import TOOL_AXIS_TOLERANCE_DEG
        receipt = move_reviewed(hub_root=__import__('hub.registry', fromlist=['ROOT']).ROOT,
            candidate=self.run_output/'pointing_candidate.json', output=self.run_output/'pointing_motion',
            arm=self.arm_name, camera=self.camera, execute=True, motion_phase='empty_free',
            duration_s=self.duration_s,
            start_recovery_tolerance_deg=self.start_recovery_tolerance_deg,
            authorization='Current all-view empty-hover review and exact-image face/fingertip selection; jaw-preserving pointing correction')
        result = receipt.get('result', {})
        receipt['reached'] = bool(result.get('within_tolerance') and
            result.get('tool_axis_error_deg', float('inf')) <= TOOL_AXIS_TOLERANCE_DEG and not receipt.get('error'))
        return receipt


def response_axis(before_axis, after_axis, current_axis, observed_change_deg, desired_change_deg):
    """Local secant correction from measured axis/image response; no motion."""
    import numpy as np
    if not math.isfinite(observed_change_deg) or observed_change_deg == 0:
        raise ValueError('Nonzero measured image response required')
    fraction = desired_change_deg/observed_change_deg
    axis = np.asarray(current_axis)+fraction*(np.asarray(after_axis)-np.asarray(before_axis))
    length = np.linalg.norm(axis)
    if not np.isfinite(axis).all() or length == 0:
        raise ValueError('Invalid response-axis interpolation')
    return axis/length, fraction


def main():
    """Read-only exact-image measurement CLI; live orchestration is importable."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--selection', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tolerance-deg', type=float)
    args = parser.parse_args()
    result = measure_face_alignment(args.image, json.loads(args.selection.read_text()), args.output,
                                    tolerance_deg=args.tolerance_deg)
    print(json.dumps({key: result[key] for key in ('projected_angle_difference_deg',
                     'projected_parallel_within_tolerance', 'artifacts')}))


if __name__ == '__main__':
    main()
