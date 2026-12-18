"""Bounded position-and-axis IK for public Cartesian motion, 2026-10-22.

Ordinary pointing keeps the axial wrist measured. An explicit full site rotation
uses the runtime driven joints to preserve that rotation. No actuator access,
profile changes or learned overshoot. Motion guards remain in Arm.
"""
import numpy as np
import json
from pathlib import Path
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

# Position first: the weight of the orientation terms when a fit that missed the point is pulled onto it.
POSITION_FIRST_WEIGHT = 0.03
# Ranking answers that reach the point: this many degrees of orientation residual cost as much as one
# radian of joint travel (10 degrees ~ 1 rad), so a 3 rad swing is not taken to save a few degrees.
ORIENTATION_DEG_PER_RAD = 10.0


def level_trace(arm, log_path, settings):
    """Summarize closing tilt from recorded measured joints, not commanded IK.

    Native sample times and current kinematics/mount define this estimate.
    It is not independent optical metrology. No execution/acceptance gate.
    """
    closing = np.asarray(settings['closing_axis_site'], float)
    closing /= np.linalg.norm(closing)
    normal = np.asarray(settings['normal_robot'], float)
    normal /= np.linalg.norm(normal)
    start = arm.q().copy()
    rows = []
    try:
        for line in Path(log_path).read_text().splitlines():
            sample = json.loads(line)
            if 'q' not in sample:
                continue
            rotation = np.asarray(arm._fk_pose(np.asarray(sample['q'])).rotation().as_matrix())
            angle = float(np.degrees(np.arcsin(np.clip(abs((rotation@closing)@normal), 0, 1))))
            rows.append(dict(unix_s=sample['unix_s'], phase=sample['phase'],
                             closing_tilt_deg=angle, q_rad=sample['q']))
    finally:
        arm.ik.update_configuration(start)
    if not rows:
        return dict(sample_count=0, interpretation='No measured joint samples in native log')
    return dict(sample_count=len(rows),
                maximum_closing_tilt_deg=max(row['closing_tilt_deg'] for row in rows),
                final_closing_tilt_deg=rows[-1]['closing_tilt_deg'],
                maximum_sample_gap_s=max(np.diff([row['unix_s'] for row in rows]), default=0.),
                log=str(log_path), samples=rows,
                interpretation='Measured encoder trajectory through runtime tool model; not independent optical levelness')


def level_closing_settings(arm, options):
    """Resolve task settings from runtime geometry, keeping arm data out of code.

    A different arm adapter can provide axes in its profile tool entry or as
    arguments. The existing hub mounted-tool geometry supplies this bench's
    fallback. No camera transform or arm configuration is changed.
    """
    settings = dict(options)
    tool = arm.profile.get('tool', {})
    for name in ('tool_axis_site', 'closing_axis_site'):
        if name not in settings and name in tool:
            settings[name] = tool[name]
    if 'normal_robot' not in settings:
        settings['normal_robot'] = arm.profile['frame']['vertical_m']
    if 'tool_axis_site' not in settings or 'closing_axis_site' not in settings:
        from hub.clearance import link6_pose
        mounted, _ = link6_pose(arm)
        site = np.asarray(arm._fk_pose(arm.q()).rotation().as_matrix())
        settings.setdefault('tool_axis_site', (site.T @ mounted[:, 2]).tolist())
        settings.setdefault('closing_axis_site', (site.T @ mounted[:, 1]).tolist())
    if settings.get('target_point') == 'jaw' and 'point_offset_site_m' not in settings:
        if 'jaw_point_site_m' in tool:
            settings['point_offset_site_m'] = tool['jaw_point_site_m']
        else:
            from hub.clearance import link6_pose
            mounted, _ = link6_pose(arm)
            site = np.asarray(arm._fk_pose(arm.q()).rotation().as_matrix())
            settings['point_offset_site_m'] = (site.T @ mounted @ np.asarray(tool['jaw_point_link6_m'])).tolist()
    return settings


def solve_position_axis(arm, start, goal, axis, *, rotation=None, level_closing=None):
    """Return a bounded model candidate; valid is not collision/motion approval.

    Full-rotation paths retain rotation as an optimization objective, selecting
    the nearest position-valid branch and reporting its angular residual. A
    small orientation residual must not force a distant wrist flip. Ordinary
    axis-only pointing retains its existing position-and-axis validity contract.
    Reuse audit 2026-10-25: fix this shared selector after trial717 selected a
    4.27rad branch over a0.088rad local solution with5.49deg angular residual.
    2026-12-03: with a rotation (or level) objective, an answer nearer than every
    valid one is refitted position-first, and answers are ranked by joint travel
    plus orientation residual (ORIENTATION_DEG_PER_RAD), after a 10 cm lift on
    arm1 swung the shoulder 3.1 rad onto another branch and moved the microscope.

    level_closing adds a closing-line/support-normal objective with variable
    pointing. Tool axes, normal and held joint indices are runtime inputs.
    It reuses this IK and its bounds; no new motion rejection criterion is added.
    Reuse audit2026-10-28 found endpoint alignment/roll tools, but no path-level
    closing-line objective that can retain a measured wrist during transport.
    """
    from hub.motion import SITE_IN_LINK6, TOOL_AXIS_TOLERANCE_DEG
    start, goal, axis = (np.asarray(v, float) for v in (start, goal, axis))
    if start.ndim != 1 or (level_closing is None and start.shape != (6,)) or goal.shape != (3,) or axis.shape != (3,) or not np.isfinite(np.r_[start,goal,axis]).all():
        raise ValueError('Finite joint state, Cartesian position and direction required')
    if np.linalg.norm(axis) < 1e-8:
        raise ValueError('Nonzero tool axis required')
    axis = axis/np.linalg.norm(axis)
    if level_closing is None and arm.profile.get('driven_joints') not in ([0,1,2,3,4], [0,1,2,3,4,5]):
        raise ValueError('Position-axis solver requires the five positioning joints, with optional driven axial wrist')
    # Cartesian position/pointing has no roll objective. Preserve measured q6
    # for both layouts unless a full rotation objective is explicitly requested.
    # An explicit full site rotation adds a roll objective. Use only the runtime
    # driven joints; ordinary pointing keeps the original measured-q6 behavior.
    target_rotation = None if rotation is None else Rotation.from_matrix(rotation)
    driven = np.arange(5) if rotation is None else np.asarray(arm.profile['driven_joints'])
    level = None
    if level_closing is not None:
        if rotation is not None:
            raise ValueError('Choose full rotation or level closing with variable pointing')
        level = dict(level_closing)
        for key in ('closing_axis_site', 'normal_robot', 'tool_axis_site'):
            value = np.asarray(level[key], float)
            if value.shape != (3,) or not np.isfinite(value).all() or np.linalg.norm(value) == 0:
                raise ValueError('Level closing requires finite nonzero axes and normal')
            level[key] = value / np.linalg.norm(value)
        held = set(level.get('held_joints', []))
        if any(not isinstance(i, int) or not 0 <= i < len(start) for i in held):
            raise ValueError('Held joint indices must belong to this arm')
        driven = np.asarray([i for i in arm.profile['driven_joints'] if i not in held], dtype=int)
        level_scale = float(level.get('level_objective_scale', 1e-4))
        pointing_scale = float(level.get('pointing_objective_scale', .2))
        point_offset = np.asarray(level.get('point_offset_site_m', [0.,0.,0.]), float)
        if point_offset.shape != (3,) or not np.isfinite(point_offset).all():
            raise ValueError('Finite tool-point offset required')
        if not np.isfinite([level_scale, pointing_scale]).all() or min(level_scale, pointing_scale) <= 0:
            raise ValueError('Positive finite objective scales required')
    bounds = np.asarray(arm.joint_ranges())[driven]
    if bounds.shape != (len(driven),2) or not np.isfinite(bounds).all() or np.any(bounds[:,0] >= bounds[:,1]):
        raise ValueError('Finite runtime joint bounds required')
    fixed = Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T[:,2]
    if level is not None:
        fixed = level['tool_axis_site']
    def measure(x):
        q = start.copy(); q[driven] = x
        pose = arm._fk_pose(q)
        matrix = np.asarray(pose.rotation().as_matrix())
        xyz = np.asarray(pose.translation())
        if level is not None:
            xyz = xyz + matrix @ point_offset
        return q, xyz, matrix@fixed, matrix
    def residual(x, angular_weight=1.):
        q,xyz,direction,matrix = measure(x)
        if level is not None:
            inclination = (matrix @ level['closing_axis_site']) @ level['normal_robot']
            return np.r_[(xyz-goal)/.0015, angular_weight*inclination/level_scale,
                         angular_weight*(direction-axis)/pointing_scale, (q-start)[driven]*.001]
        angular = (direction-axis if target_rotation is None else
                   (target_rotation.inv()*Rotation.from_matrix(matrix)).as_rotvec())
        return np.r_[(xyz-goal)/.0015,angular_weight*angular/np.radians(TOOL_AXIS_TOLERANCE_DEG),(q-start)[driven]*.001]
    # With a rotation or level objective, the orientation is a preference and the point is the goal.
    position_first = target_rotation is not None or level is not None
    seeds = [np.clip(start[driven],bounds[:,0],bounds[:,1]),
        np.clip(np.asarray(arm.profile['home_q_rad'])[driven],bounds[:,0],bounds[:,1])]
    rng = np.random.default_rng(0)
    seeds.extend(rng.uniform(bounds[:,0],bounds[:,1]) for _ in range(4))
    rows = []
    def add(x, evaluations, refit=False):
        q,xyz,direction,matrix = measure(x)
        position = float(np.linalg.norm(xyz-goal))
        angle = float(np.degrees(np.arccos(np.clip(direction@axis,-1,1))))
        rows.append(dict(q=q.tolist(),position_residual_m=position,axis_error_deg=angle,
            valid=bool(position<=.0015 and (target_rotation is not None or level is not None or angle<=TOOL_AXIS_TOLERANCE_DEG)),
            joint_distance_rad=float(np.linalg.norm(q-start)),
            largest_joint_change_rad=float(np.max(np.abs(q-start))),evaluations=evaluations))
        if refit:
            rows[-1]['position_first_refit'] = True
        if target_rotation is not None:
            rows[-1]['rotation_error_deg'] = float(np.degrees(
                (target_rotation.inv()*Rotation.from_matrix(matrix)).magnitude()))
        if level is not None:
            rows[-1]['flange_m'] = (xyz-matrix@point_offset).tolist()
            rows[-1]['closing_tilt_deg'] = float(np.degrees(np.arcsin(np.clip(
                abs((matrix @ level['closing_axis_site']) @ level['normal_robot']), 0, 1))))
            rows[-1]['actual_tool_axis'] = direction.tolist()
    def fit_from(seed, weight=1.):
        return least_squares(lambda x: residual(x, weight),seed,bounds=(bounds[:,0],bounds[:,1]),max_nfev=300,
            ftol=1e-10,xtol=1e-10,gtol=1e-10)
    try:
        for seed in seeds:
            fit = fit_from(seed)
            add(fit.x, fit.nfev)
        valid = [r for r in rows if r['valid']]
        if position_first and valid:
            # An answer nearer than every valid one that missed the point only because it also chased
            # the orientation is pulled onto the point (orientation kept as far as that allows) and
            # competes in the ranking below. 2026-12-02, arm1: a 10 cm lift keeping the measured
            # rotation missed by 3.1 mm on the local branch; the plan swung the shoulder 3.1 rad onto
            # another branch (with a worse rotation) and the arm moved the microscope. Only when some
            # answer is already valid: a plan that reaches nothing stays as it was.
            nearest_valid = min(r['joint_distance_rad'] for r in valid)
            for r in [r for r in rows if not r['valid'] and r['joint_distance_rad'] < nearest_valid]:
                refined = fit_from(np.asarray(r['q'])[driven], POSITION_FIRST_WEIGHT)
                add(refined.x, refined.nfev, refit=True)
        def cost(r):
            # Among answers that reach the point: the least joint travel, with every
            # ORIENTATION_DEG_PER_RAD of orientation residual counted as one radian of travel, so a
            # near answer a few degrees off beats a distant one that is exact (no answer is refused).
            if not r['valid']:
                return (True, r['position_residual_m']/.0015+r['axis_error_deg']/TOOL_AXIS_TOLERANCE_DEG)
            off = r.get('rotation_error_deg', r.get('closing_tilt_deg', 0.)) if position_first else 0.
            return (False, r['joint_distance_rad']+off/ORIENTATION_DEG_PER_RAD)
        rows.sort(key=cost)
        return dict(rows[0],solver='position_level_closing' if level is not None else ('position_axis' if rotation is None else 'position_rotation'),position_compensation=False,
            non_driven_joints_fixed=True,axial_wrist_fixed=5 not in driven,candidates=rows,motion_commanded=False)
    finally:
        arm.ik.update_configuration(start)
