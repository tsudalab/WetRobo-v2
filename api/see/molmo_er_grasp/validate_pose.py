"""Read-only first-pass Arm.move_to preflight; source audited 2026-10-10.

No motion methods are called. Call plan_pose, then audit_sweep with a stationary
leased arm. The caller must separately use the hub check_path and motion guards,
and execute only passes=1 with default duration. Predictions assume perfect joint
feedback at segment boundaries: actual feedback and subsequent Cartesian passes
are NOT certified. Only the measured-opening tool mesh and visible depth cloud
are checked, not full-arm/self collision, unseen obstacles or contact dynamics.
Every geometric rejection saves exact samples plus a predicted GIF, published on
the current member's analysis page when the hub's analysis directory is available.
"""
from pathlib import Path
import json
import shutil
import time

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def _vector(value, length):
    result = np.asarray(value, dtype=float)
    if result.shape != (length,) or not np.isfinite(result).all():
        raise ValueError(f'Expected finite vector of length {length}')
    return result


def nominal_commands(start, target, duration_s, max_segment_rad, deadband_rad):
    """Mirror component-clipped move_joints_to and 30 Hz minimum-jerk commands."""
    current, target = _vector(start, 6).copy(), _vector(target, 6)
    if duration_s <= 0 or max_segment_rad <= 0 or deadband_rad < 0:
        raise ValueError('Invalid execution parameters')
    commands, segments = [current.copy()], [0]
    steps = max(1, int(np.ceil(duration_s * 30)))
    attempted = 0
    while attempted < 24:
        remaining = target-current
        if np.max(np.abs(remaining)) < 1e-3:
            break
        step = np.clip(remaining, -max_segment_rad, max_segment_rad)
        if np.max(np.abs(step)) < deadband_rad and attempted:
            break
        for i in range(1, steps+1):
            t = i/steps
            commands.append(current + step*(10*t**3-15*t**4+6*t**5))
            segments.append(attempted)
        current += step
        attempted += 1
    return np.asarray(commands), np.asarray(segments), attempted


def _pose(arm, q):
    arm.ik.update_configuration(q)
    pose = arm.ik.forward_kinematics()
    return np.asarray(pose.translation()).copy(), np.asarray(pose.rotation().as_matrix()).copy()


def joint_envelope_valid(commands, limits, limited, start_settle_tolerance_rad=np.radians(.5)):
    """Accept bounded trajectories, or monotonically recover small measured overshoot.

    The first sample is measured feedback, not a new target. All terminal targets
    must be inside existing model bounds. This read-only criterion never changes
    runtime limits or the public executor's native guards. Checked 2026-10-22.
    """
    q=np.asarray(commands,float)[:,np.asarray(limited,bool)]
    bounds=np.asarray(limits,float)[np.asarray(limited,bool)]
    if not np.isfinite(q).all() or not np.isfinite(bounds).all():return False
    excess=np.maximum(bounds[:,0]-q,0)+np.maximum(q-bounds[:,1],0)
    if np.any(excess[0]>start_settle_tolerance_rad) or np.any(excess[-1]>1e-8):return False
    # In-range joints may never leave; out-of-range joints may never go farther.
    return bool(np.all(np.diff(excess,axis=0)<=1e-8))


def plan_pose(arm, goal, tool_axis=None, duration_s=None, solver='legacy',
              start_settle_tolerance_rad=np.radians(.5)):
    """Predict precisely the first public move_to IK solve, without commanding it.

    Residual acceptance is 1.5 mm at the *compensated* position and the API's
    2 degree pointing tolerance. These are numerical tests, not grasp accuracy
    guarantees. The uncompensated goal error is separately exposed.
    """
    import mink
    from hub import motion
    goal = _vector(goal, 3)
    if solver not in ('legacy','position_axis') or (solver=='position_axis' and tool_axis is None):
        raise ValueError('Position-axis solver requires an explicit tool axis')
    if not np.isfinite(start_settle_tolerance_rad) or not 0<=start_settle_tolerance_rad<=np.radians(2):
        raise ValueError('Measured start recovery allowance must be between0and2degrees')
    start = _vector(arm.q(), 6).copy()
    reasons = []
    try:
        live = getattr(arm.rpc, f'get_{arm.side}_ee_pose')()
        origin = np.asarray(live.translation()).copy()
        site_rotation = np.asarray(live.rotation().as_matrix()).copy()
        fixed = Rotation.from_euler('xyz', motion.SITE_IN_LINK6).as_matrix().T
        current_axis = site_rotation @ fixed[:, 2]
        axis = current_axis if tool_axis is None else _vector(tool_axis, 3)
        if np.linalg.norm(axis) < 1e-12:
            raise ValueError('Zero tool axis')
        axis = axis/np.linalg.norm(axis)
        turn = float(np.degrees(np.arccos(np.clip(current_axis @ axis, -1, 1))))
        delta = goal-origin
        distance = float(np.linalg.norm(delta))
        if np.any(goal < arm.wmin) or np.any(goal > arm.wmax):
            reasons.append('goal_outside_workspace')
        supported_layouts = ([0, 1, 2, 3, 4], [0, 1, 2, 3, 4, 5]) if solver == 'position_axis' else ([0, 1, 2, 3, 4],)
        if arm.profile.get('driven_joints') not in supported_layouts:
            reasons.append('unsupported_driven_joint_layout_for_current_public_API')
        no_op = distance < .0015 and turn < motion.TOOL_AXIS_TOLERANCE_DEG
        if not no_op and distance < motion.DEADBAND_M and turn < motion.TOOL_AXIS_TOLERANCE_DEG:
            reasons.append('public_API_displacement_deadband')
        compensated = np.clip(origin + np.asarray([
            delta[i]/max(arm._gain(i, delta[i] >= 0), .6) for i in range(3)
        ]), arm.wmin, arm.wmax)
        if solver == 'position_axis': compensated = goal.copy()
        wanted_rotation = site_rotation.copy()
        if tool_axis is not None and turn > 1e-5:
            cross = np.cross(current_axis, axis)
            if np.linalg.norm(cross) < 1e-10:
                raise ValueError('Antipodal axis is undefined in the public API')
            wanted_rotation = Rotation.from_rotvec(cross/np.linalg.norm(cross)*np.radians(turn)).as_matrix() @ site_rotation
        arm.ik.update_configuration(start)
        if no_op:
            solution, converged = start.copy(), True
            compensated = origin.copy()
        elif solver == 'position_axis':
            from hub.pointing import solve_position_axis
            pointing_plan = solve_position_axis(arm,start,goal,axis)
            solution, converged = np.asarray(pointing_plan['q']), pointing_plan['valid']
        else:
            target = mink.SE3.from_rotation_and_translation(mink.SO3.from_matrix(wanted_rotation), compensated)
            solution, converged = arm.ik.solve_ik(target, max_iter=10 if tool_axis is None else 200)
            solution = _vector(solution, 6).copy()
            solution[5] = start[5]
        seconds = float(np.clip(1.2+distance*45, 1.5, 5)) if duration_s is None else float(duration_s)
        if not np.isfinite(seconds) or seconds <= 0:
            raise ValueError('Positive finite motion duration required')
        if tool_axis is not None:
            seconds = max(seconds, 1.5+turn/15)
        commands, _, count = nominal_commands(start, solution, seconds, motion.MAX_SEGMENT_RAD, motion.DEADBAND_RAD)
        allowed = motion.BRANCH_JUMP_RAD_PER_METRE*max(distance, 1e-3)+np.radians(turn)*1.5
        jump = float(np.max(np.abs(solution-start)))
        if jump > allowed:
            reasons.append('public_API_branch_jump')
        limits = arm.ik.model.jnt_range[arm.ik.dof_ids]
        limited = arm.ik.model.jnt_limited[arm.ik.dof_ids].astype(bool)
        if not joint_envelope_valid(commands,limits,limited,start_settle_tolerance_rad):
            reasons.append('joint_limit')
        residuals = {}
        for label, q in [('solver', solution), ('nominal_terminal', commands[-1])]:
            position, rotation = _pose(arm, q)
            residuals[label] = {
                'position_to_compensated_m': float(np.linalg.norm(position-compensated)),
                'position_to_goal_m': float(np.linalg.norm(position-goal)),
                'tool_axis_deg': float(np.degrees(np.arccos(np.clip((rotation @ fixed[:, 2]) @ axis, -1, 1)))),
                'site_rotation_deg': float(np.degrees(Rotation.from_matrix(wanted_rotation.T @ rotation).magnitude())),
                'flange_m': position.tolist(),
            }
            if residuals[label]['position_to_compensated_m'] > .0015:
                reasons.append(label+'_position_residual')
            if residuals[label]['tool_axis_deg'] > motion.TOOL_AXIS_TOLERANCE_DEG:
                reasons.append(label+'_axis_residual')
        return {'valid': not reasons, 'reasons': reasons, 'start_q': start.tolist(), 'solver': solver,
                'start_settle_tolerance_rad':float(start_settle_tolerance_rad),
                'predicted_q': solution.tolist(), 'nominal_terminal_q': commands[-1].tolist(),
                'goal': goal.tolist(), 'start_m': origin.tolist(), 'compensated_goal': compensated.tolist(),
                'tool_axis': None if tool_axis is None else axis.tolist(), 'residuals': residuals,
                'solver_converged': bool(converged), 'branch_jump_rad': jump, 'branch_allowance_rad': float(allowed),
                'duration_s_per_segment': seconds, 'nominal_segments': count, 'no_op': no_op,
                'opening_ratio': float(arm.gripper()), 'arm': arm.name, 'created_unix_s': time.time(),
                'execution_contract': 'public move_to, passes=1, requested/default duration; nominal perfect segment feedback',
                'requested_duration_s': duration_s,
                'tool_profile': arm.profile.get('tool', {}), 'position_tolerance_m': .0015,
                'axis_tolerance_deg': motion.TOOL_AXIS_TOLERANCE_DEG}
    finally:
        arm.ik.update_configuration(start)


def plan_reviewed_approach(arm, goal, tool_axis=None, **options):
    """Apply the existing 8 mm jaw-bound criterion to an image-reviewed approach.

    Only terminal position residual from the public deadband may be accepted.
    Solver, axis, joint and branch criteria remain strict. Actual contact still
    requires fresh images. Created 2026-10-23; no execution logic is duplicated.
    """
    from execute_route import task_pose_acceptance
    plan = plan_pose(arm, goal, tool_axis, **options)
    acceptance = task_pose_acceptance(plan, 'approach',
        float(np.linalg.norm(arm.profile['tool']['jaw_point_link6_m'])), .008)
    plan['task_acceptance'] = acceptance
    if not plan['valid'] and acceptance['ok']:
        plan['strict_pose_valid'] = False
        plan['strict_pose_reasons'] = list(plan['reasons'])
        plan['valid'] = True
        plan['reasons'] = []
    return plan


def sweep_distances(local_tool, origins, rotations, cloud):
    """Exact vertex/cloud minima with the tested tool-roll spatial broad phase.

    Checked 2026-10-12 against the former full-cloud formula. Remove only exact
    duplicate local vertices; preserve every unique surface point and pose.
    Each pose keeps the original matrix multiplication and returns an actual
    nearest vertex/obstacle pair. Equal-distance ties may choose another pair.
    """
    try:
        from hub.tool_roll import _nearest_surface_pair       # the installed form of the roll_api proposal
    except ImportError:
        from roll_api.tool_roll import _nearest_surface_pair
    cloud = np.asarray(cloud, float)
    if cloud.ndim != 2 or cloud.shape[1] != 3 or not len(cloud) or not np.isfinite(cloud).all():
        raise ValueError('A nonempty finite obstacle cloud is required')
    tree = cKDTree(cloud)
    distances, tool_points, obstacle_points = [], [], []
    local_tool = np.asarray(local_tool)
    _, first = np.unique(local_tool, axis=0, return_index=True)
    local_tool = local_tool[np.sort(first)]
    for origin, rotation in zip(origins, rotations):
        vertices = local_tool @ rotation.T + origin
        distance, vertex, obstacle = _nearest_surface_pair(vertices, cloud, tree)
        distances.append(distance)
        tool_points.append(vertices[vertex])
        obstacle_points.append(cloud[obstacle])
    return np.asarray(distances), np.asarray(tool_points), np.asarray(obstacle_points)


def _animate(arrays, result, prefix):
    """Render the exact articulated samples, decimated for display only."""
    from PIL import Image, ImageDraw
    rgb = Image.fromarray(arrays['rgb'].astype('uint8')).convert('RGB')
    original = rgb.size
    rgb.thumbnail((900, 650))
    transform = arrays['transform']
    fx, fy, cx, cy = arrays['intrinsics']
    def project(points):
        points = (points-transform[:3, 3]) @ transform[:3, :3]
        points = points[points[:, 2] > .01]
        uv = np.c_[points[:, 0]/points[:, 2]*fx+cx, points[:, 1]/points[:, 2]*fy+cy]
        uv *= [rgb.width/original[0], rgb.height/original[1]]
        return uv[(uv[:, 0]>=0)&(uv[:, 0]<rgb.width)&(uv[:, 1]>=0)&(uv[:, 1]<rgb.height)]
    indices = np.unique(np.r_[np.linspace(0, len(arrays['q'])-1, min(50, len(arrays['q']))).astype(int), result['minimum_sample']])
    frames = []
    for index in indices:
        frame = Image.new('RGB', (max(650, rgb.width), rgb.height+85), 'white')
        frame.paste(rgb, (0, 80))
        draw = ImageDraw.Draw(frame)
        draw.text((8, 5), 'PREDICTED ARTICULATED TOOL SWEEP - no robot motion / not physics', fill='black')
        draw.text((8, 23), f'Sample {index}/{len(arrays["q"])-1}; clearance {arrays["distances"][index]*1000:.2f} mm', fill='black')
        draw.text((8, 41), 'Animation decimated; NPZ contains every evaluated joint/pose and obstacle point.', fill='black')
        draw.text((8, 59), 'Cyan: rotated tool vertices. Red: nearest retained obstacle.', fill='black')
        vertices = arrays['tool_local'] @ arrays['rotations'][index].T + arrays['origins'][index]
        for x, y in project(vertices):
            draw.point((x, y+80), fill='cyan')
        for x, y in project(arrays['closest_obstacles'][index:index+1]):
            draw.ellipse((x-5, y+75, x+5, y+85), outline='red', width=2)
        frames.append(frame)
    frames[0].save(prefix.with_suffix('.gif'), save_all=True, append_images=frames[1:], duration=100, loop=0)
    frames[0].save(prefix.with_suffix('.jpg'))


def audit_sweep(arm, plan, camera, allow_table_contact, ignore_labels, output_dir, task_acceptance=None, table_point=None, *, margin_m=None):
    """Capture one hub-filtered cloud and audit the nominal articulated tool path.

    ignore_labels must contain only caller-authorized target labels. Table contact
    permission never disables the caller's live arm-load guard. Writes evidence;
    never invokes check_path or any robot command.
    """
    from hub import clearance, motion, vision
    if not clearance.path_check_enabled():
        # Honor the operator's site policy without capturing or filtering depth.
        # Keep the modeled intermediate workspace check as well as live guards.
        current = _vector(arm.q(), 6)
        if not plan['valid']:
            return {'ok': False, 'reasons': ['invalid_pose_plan']}
        if np.max(np.abs(current-np.asarray(plan['start_q']))) > .0015:
            return {'ok': False, 'reasons': ['start_pose_changed']}
        try:
            samples, _, _ = nominal_commands(plan['start_q'], plan['predicted_q'],
                plan['duration_s_per_segment'], motion.MAX_SEGMENT_RAD, motion.DEADBAND_RAD)
            origins = [_pose(arm, row)[0] for row in samples]
            result = clearance.skipped_check(camera, arm, origins)
            result.update(kind='workspace_only', robot_motion_executed=False,
                sample_count=len(origins), reasons=[] if result['ok'] else ['intermediate_flange_outside_workspace'])
            return result
        finally:
            arm.ik.update_configuration(current)
    margin = clearance.DEFAULT_MARGIN_M if margin_m is None else float(margin_m)
    if not np.isfinite(margin) or margin <= 0:
        raise ValueError('A finite positive planning margin is required')
    from table_point_options import table_point_options
    support_options = table_point_options(clearance, table_point, required=('obstacles',))
    if support_options and not allow_table_contact:
        raise ValueError('table_point requires explicit allow_table_contact=True')
    current = _vector(arm.q(), 6)
    # A hover's declared endpoint tolerance can exceed the solver tolerance.
    # This changes no cloud, collision margin, IK solution, or execution guard.
    approach_ok = (task_acceptance is not None and task_acceptance.get('ok') is True
                   and task_acceptance.get('phase') == 'approach'
                   and set(plan['reasons']) == {'nominal_terminal_position_residual'}
                   and task_acceptance.get('predicted_jaw_error_upper_bound_m', float('inf')) <=
                       task_acceptance.get('approach_endpoint_tolerance_m', 0) <= .008)
    if not plan['valid'] and not approach_ok:
        return {'ok': False, 'reasons': ['invalid_pose_plan'], 'plan_reasons': plan['reasons']}
    if np.max(np.abs(current-np.asarray(plan['start_q']))) > .0015:
        return {'ok': False, 'reasons': ['start_pose_changed']}
    ratio = float(arm.gripper())
    if abs(ratio-plan['opening_ratio']) > .002:
        return {'ok': False, 'reasons': ['opening_changed']}
    if arm.profile.get('tool', {}) != plan['tool_profile']:
        return {'ok': False, 'reasons': ['tool_profile_changed']}
    try:
        q, segments, count = nominal_commands(plan['start_q'], plan['predicted_q'], plan['duration_s_per_segment'], motion.MAX_SEGMENT_RAD, motion.DEADBAND_RAD)
        local_tool = clearance.tool_model(ratio)
        fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
        mount = Rotation.from_euler('z', arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
        poses = [_pose(arm, row) for row in q]
        origins = np.asarray([pose[0] for pose in poses])
        rotations = np.asarray([pose[1] @ fixed @ mount for pose in poses])
        # obstacles' own-tool exclusion reads live pose; reset local IK first.
        arm.ik.update_configuration(current)
        frame = vision.snapshot(camera)
        if not 0 <= frame.age_s < 2:
            return {'ok': False, 'reasons': ['depth_frame_stale']}
        capture_age = float(frame.age_s)
        processing_start = time.monotonic()
        observed = clearance.obstacles(arm, camera, ignore=list(ignore_labels), frame=frame, opening_ratio=ratio, allow_table_contact=bool(allow_table_contact), **support_options)
        distances, near_tool, near_cloud = sweep_distances(local_tool, origins, rotations, observed['points'])
        smallest = int(np.argmin(distances))
        # Bound between-command travel by translation + radius * rotation angle.
        radius = float(np.max(np.linalg.norm(local_tool, axis=1)))
        angles = Rotation.from_matrix(np.einsum('nji,njk->nik', rotations[:-1], rotations[1:])).magnitude()
        travel = np.linalg.norm(np.diff(origins, axis=0), axis=1) + radius*angles
        sampling_allowance = float(np.max(travel, initial=0))
        collision = float(distances[smallest]) < margin+sampling_allowance
        workspace = bool(np.all(origins >= arm.wmin) and np.all(origins <= arm.wmax))
        reasons = (['tool_obstacle_clearance'] if collision else []) + ([] if workspace else ['intermediate_flange_outside_workspace'])
        result = {'ok': not reasons, 'reasons': reasons, 'kind': 'nominal_articulated_geometric_prediction',
                  'robot_motion_executed': False, 'minimum_sample': smallest, 'min_clearance_m': float(distances[smallest]),
                  'margin_m': margin, 'sampling_allowance_m': sampling_allowance, 'sample_count': len(q),
                  'nearest_neighbor_query': {'eps': 0, 'method': 'exact_expanded_AABB_broad_phase', 'exact_duplicate_vertices_removed': True, 'all_unique_tool_vertices_retained': True, 'all_poses_retained': True},
                  'nominal_segments': count, 'camera': camera, 'frame_unix_s': frame.unix_s,
                  'capture_age_s': capture_age, 'cloud_and_sweep_processing_s': time.monotonic()-processing_start,
                  'contact_policy': {'allow_table_contact': bool(allow_table_contact), 'ignore_labels': list(ignore_labels)},
                  'table_contact': observed.get('table_contact'), 'closest_tool_m': near_tool[smallest].tolist(),
                  'closest_obstacle_m': near_cloud[smallest].tolist(), 'opening_ratio': ratio,
                  'limitations': ['perfect joint feedback assumed; actual receding segments can differ',
                                  'only first Cartesian pass covered; not a replacement for hub path/load guards',
                                  'visible-cloud tool vertices only; no full-arm/self-collision or unseen surfaces',
                                  'between-sample allowance is a rigid-pose endpoint estimate, not certified joint-curve bound']}
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        prefix = directory/f'articulated-sweep-{time.time_ns()}'
        arrays = {'q': q, 'segments': segments, 'tool_local': local_tool, 'origins': origins, 'rotations': rotations,
                  'cloud': observed['points'], 'distances': distances, 'closest_tool': near_tool,
                  'closest_obstacles': near_cloud, 'rgb': frame.rgb, 'transform': observed['evidence_transform'],
                  'intrinsics': np.asarray([frame.fx, frame.fy, frame.cx, frame.cy])}
        np.savez_compressed(prefix.with_suffix('.npz'), **arrays)
        result['evidence'] = {'arrays_path': str(prefix.with_suffix('.npz')), 'metadata_path': str(prefix.with_suffix('.json'))}
        if not result['ok']:
            try:
                _animate(arrays, result, prefix)
                result['evidence']['animation_path'] = str(prefix.with_suffix('.gif'))
                from hub import identity, registry
                who = identity.current_member()
                published = registry.ROOT/'state/analysis'/who
                published.mkdir(parents=True, exist_ok=True)
                for ext in ('.npz', '.gif', '.jpg'):
                    shutil.copy2(prefix.with_suffix(ext), published/(prefix.name+ext))
                base = f'{registry.MONITOR_URL}/analysis/{who}/{prefix.name}'
                result['evidence'].update(animation_url=base+'.gif', evidence_url=base+'.json', page_url=f'{registry.MONITOR_URL}/analysis/{who}')
                (published/(prefix.name+'.json')).write_text(json.dumps({'result': result, 'plan': plan}, indent=2)+'\n')
            except Exception as exc:
                result['evidence']['publication_error'] = str(exc)
        prefix.with_suffix('.json').write_text(json.dumps({'result': result, 'plan': plan}, indent=2)+'\n')
        return result
    finally:
        arm.ik.update_configuration(current)
