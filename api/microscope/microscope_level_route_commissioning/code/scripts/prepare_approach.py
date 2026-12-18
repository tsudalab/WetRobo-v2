"""Measure one reviewed target and inspect a side-approach route without motion.

Reuse audit2026-10-28: measure_scene supplies retained depth/plane evidence,
clearance.grasp_target maps jaw to flange, inspect_route calls native planning
and interpolation. Compose these instead of copying perception or IK. The
retreat distance and final standoff are caller hypotheses. First trial pending.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

from inspect_route import inspect_route


def prepare_approach(*, hub_root, arm_name, camera, points, target, table_point,
                     output, retreat_m, standoff_m, duration_s, rate_hz):
    sys.path.insert(0, str(hub_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'experiments/bottle_to_front'))
    from hub.motion import Arm
    from hub import clearance
    from hub.rt.right_joint_motion import waypoint_commands
    from hub.multiview import snapshot_all
    from measure_scene import measure_scene

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    views = snapshot_all(arm=arm_name, output=output/'views')
    observation = next(f['observation'] for f in views['frames'] if f['camera'] == camera)
    measured = measure_scene(hub_root=hub_root, camera=camera, points=points,
        output=output/'measurement', table_point=table_point, observation=observation)
    arm = Arm(arm_name)
    point = measured['selections'][target]['point_robot_m']
    grasp = clearance.grasp_target(arm, point)
    axis = np.asarray(grasp['tool_axis'])
    axis /= np.linalg.norm(axis)
    goal = np.asarray(grasp['ee_target_m'])
    start = np.asarray(arm.ee())
    waypoints = [start-retreat_m*axis, goal-retreat_m*axis, goal-standoff_m*axis]
    mounted, _ = clearance.link6_pose(arm)
    site = np.asarray(arm._fk_pose(arm.q()).rotation().as_matrix())
    route = dict(waypoints_m=[p.tolist() for p in waypoints],
                 duration_s=duration_s, rate_hz=rate_hz)
    (output/'route.json').write_text(json.dumps(route, indent=2)+'\n')
    report = inspect_route(arm, site.T@mounted[:, 1], arm.profile['frame']['vertical_m'],
        waypoints=waypoints, duration_s=duration_s, rate_hz=rate_hz, sampler=waypoint_commands)
    report.update(measurement=measured, grasp_target=grasp, views=views,
                  retreat_hypothesis_m=retreat_m, standoff_hypothesis_m=standoff_m)
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('hub-root', 'points', 'output'):
        p.add_argument('--'+name, type=Path, required=True)
    for name in ('arm-name', 'camera', 'target'):
        p.add_argument('--'+name, required=True)
    p.add_argument('--table-point', nargs=2, type=float, required=True)
    for name in ('retreat-m', 'standoff-m', 'duration-s', 'rate-hz'):
        p.add_argument('--'+name, type=float, required=True)
    result = prepare_approach(**vars(p.parse_args()))
    print(json.dumps(dict(valid=result['plan']['valid'],
        maximum_model_jaw_tilt_deg=result['maximum_model_jaw_tilt_deg'],
        final_model_jaw_tilt_deg=result['final_model_jaw_tilt_deg'],
        grasp_target=result['grasp_target'],
        path_q_rad=[s['q'] for s in result['plan']['stages']],
        image=result['measurement'].get('image_url')), indent=2))


if __name__ == '__main__':
    main()
