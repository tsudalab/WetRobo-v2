"""Measure a reviewed target, preview a route, optionally execute its approach.

Reuse audit2026-10-28: measure_scene supplies retained depth/plane evidence,
clearance.grasp_target maps jaw to flange, inspect_route calls native planning
and interpolation. Compose these instead of copying perception or IK. The
retreat distance and final standoff are caller hypotheses. Default is read-only;
--execute delegates to the existing move_reviewed public-motion adapter.
The level-closing API has an empty-retreat trial; target approach is not proven.
Reuse audit2026-10-28: capture_plan_and_approach already composes two-view
landmarks with approach planning, but does not expose this level-closing path.
Optional selections imports its existing capture_and_triangulate stage here;
neither triangulation nor camera calibration is reimplemented.
The existing native move receipt already includes measured_level_trace: retain
and summarize it here, along with contact_load faults, instead of requiring a
separate inspect_route invocation after every move (repeat directive2026-10-28).
Reuse audit2026-10-28: clearance.grasp_target supplies current-axis geometry.
pointing_only forwards that axis to the existing planner and move adapter, which
retain measured axial wrist position; it does not constrain finger inclination.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

from inspect_route import inspect_route


def prepare_approach(*, hub_root, arm_name, camera, points, target, table_point,
                     output, retreat_m, standoff_m, duration_s, rate_hz,
                     level_config=None, already_clear=False, execute=False,
                     scene_review='', motion_phase='empty_free', selections=None,
                     ray_tolerance_m=.005, pointing_only=False, hover_m=0.):
    sys.path.insert(0, str(hub_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'carry/bottle_to_front'))
    from hub.motion import Arm
    from hub import clearance
    from hub.rt.right_joint_motion import waypoint_commands
    from hub.multiview import snapshot_all
    from measure_scene import measure_scene
    from hub.pointing import level_closing_settings

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    if selections is None:
        views = snapshot_all(arm=arm_name, output=output/'views')
        observation = next(f['observation'] for f in views['frames'] if f['camera'] == camera)
        measured = measure_scene(hub_root=hub_root, camera=camera, points=points,
            output=output/'measurement', table_point=table_point, observation=observation)
        point = measured['selections'][target]['point_robot_m']
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'see/molmo_er_grasp'))
        from capture_views import capture_and_triangulate
        captured = capture_and_triangulate(hub_root=hub_root, arm=arm_name,
            selections=selections, output=output/'views', ray_tolerance_m=ray_tolerance_m)
        views = captured['stages']['capture']['report']
        measured = captured['stages'].get('triangulation', {}).get('report', {})
        if not measured.get('usable_candidate'):
            raise ValueError(f"Existing triangulator returned {captured['status']}; see its receipt")
        point = measured['point_robot_m']
    arm = Arm(arm_name)
    # A coarse approach can end above the measured target. Read vertical from
    # this arm; the offset is a requested hover, never a measured object height.
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    approach_point = np.asarray(point) + float(hover_m)*up
    grasp = clearance.grasp_target(arm, approach_point)
    axis = np.asarray(grasp['tool_axis'])
    axis /= np.linalg.norm(axis)
    goal = np.asarray(grasp['ee_target_m'])
    start = np.asarray(arm.ee())
    level = None
    if level_config is not None:
        options = json.loads(Path(level_config).read_text())
        level = level_closing_settings(arm, dict(options, target_point='jaw'))
        pose = arm._fk_pose(arm.q())
        start = np.asarray(pose.translation()) + np.asarray(pose.rotation().as_matrix()) @ np.asarray(level['point_offset_site_m'])
        goal = approach_point
    waypoints = [goal-retreat_m*axis, goal-standoff_m*axis]
    if not already_clear:
        waypoints.insert(0, start-retreat_m*axis)
    mounted, _ = clearance.link6_pose(arm)
    site = np.asarray(arm._fk_pose(arm.q()).rotation().as_matrix())
    route = dict(waypoints_m=[p.tolist() for p in waypoints],
                 duration_s=duration_s, rate_hz=rate_hz)
    (output/'route.json').write_text(json.dumps(route, indent=2)+'\n')
    report = inspect_route(arm, site.T@mounted[:, 1], arm.profile['frame']['vertical_m'],
        waypoints=waypoints, duration_s=duration_s, rate_hz=rate_hz, sampler=waypoint_commands,
        level_closing=level, tool_axes=axis if pointing_only else None)
    report.update(measurement=measured, grasp_target=grasp, views=views,
                  retreat_hypothesis_m=retreat_m, standoff_hypothesis_m=standoff_m,
                  measured_target_m=np.asarray(point).tolist(),
                  requested_hover_m=float(hover_m), approach_point_m=approach_point.tolist())
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    deltas = [(point-start).tolist() for point in waypoints]
    (output/'deltas.json').write_text(json.dumps(deltas, indent=2)+'\n')
    if level is not None:
        (output/'level_config.json').write_text(json.dumps(level, indent=2)+'\n')
    if execute:
        from move_reviewed import move_path_and_capture
        report['execution'] = move_path_and_capture(hub_root=hub_root,
            output=output/'motion', arm=arm_name, camera=camera,
            authorization=scene_review, duration_s=duration_s, waypoint_deltas=deltas,
            execute=True, motion_phase=motion_phase, level_closing=level,
            preserve_rotation=level is None and not pointing_only,
            tool_axis=axis.tolist() if pointing_only else None)
        moved = report['execution'].get('stages', {}).get('motion', {}).get('result', {})
        trace = moved.get('measured_level_trace')
        if trace is not None:
            (output/'measured_level_trace.json').write_text(json.dumps(trace, indent=2)+'\n')
            report['measured_level_trace'] = {k: v for k, v in trace.items() if k != 'samples'}
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def summarize_approach(result):
    """Expose actual execution and load evidence beside predicted path validity."""
    execution = result.get('execution', {})
    return dict(valid=result['plan']['valid'],
        maximum_model_jaw_tilt_deg=result['maximum_model_jaw_tilt_deg'],
        final_model_jaw_tilt_deg=result['final_model_jaw_tilt_deg'],
        grasp_target=result['grasp_target'],
        execution_status=execution.get('status', 'not_dispatched'),
        contact_load=execution.get('contact_load'),
        measured_level_trace=result.get('measured_level_trace'),
        grasp_confirmed=False,
        image=result['measurement'].get('image_url'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('hub-root', 'output'):
        p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--points', type=Path)
    p.add_argument('--selections', type=Path)
    p.add_argument('--ray-tolerance-m', type=float, default=.005,
                   help='Forward existing triangulator tolerance; >5mm is coarse-hover evidence only')
    for name in ('arm-name', 'camera', 'target'):
        p.add_argument('--'+name, required=True)
    p.add_argument('--table-point', nargs=2, type=float)
    p.add_argument('--level-config', type=Path)
    p.add_argument('--already-clear', action='store_true')
    p.add_argument('--pointing-only', action='store_true',
                   help='Preserve tool pointing with native measured axial wrist; permit finger inclination')
    p.add_argument('--hover-m', type=float, default=0.,
                   help='Requested height above measured target along runtime vertical')
    p.add_argument('--execute', action='store_true')
    p.add_argument('--scene-review', default='')
    p.add_argument('--motion-phase', choices=('empty_free', 'approach'), default='empty_free')
    for name in ('retreat-m', 'standoff-m', 'duration-s', 'rate-hz'):
        p.add_argument('--'+name, type=float, required=True)
    args = vars(p.parse_args())
    if args['selections'] is None and (args['points'] is None or args['table_point'] is None):
        p.error('Provide --selections or both --points and --table-point')
    result = prepare_approach(**args)
    print(json.dumps(summarize_approach(result), indent=2))


if __name__ == '__main__':
    main()
