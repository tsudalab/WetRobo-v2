"""Read-only measured-target hover direction search, first used 2026-10-11.

One fresh target observation supplies all candidates; no saved joint replay,
path checks or motion calls. Uses exact first-pass public Cartesian IK via
validate_pose. At most 56 candidates: four heights, directional seeds and
three reachable-direction updates for two promising candidates per height.
Rotation about the tool axis is NOT commanded; it remains the API's minimal
rotation choice with joint 6 fixed. A valid pose still needs fresh target,
geometry and load-guard checks before any public move_to execution.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation

from execute_route import observe_target
from validate_pose import plan_pose


def direction_between(current, down, fraction):
    cross = np.cross(current, down)
    angle = np.arctan2(np.linalg.norm(cross), current @ down)
    if np.linalg.norm(cross) < 1e-10:
        if current @ down < 0:
            raise ValueError('Antipodal direction needs an explicit turn plane')
        return current.copy()
    return Rotation.from_rotvec(cross/np.linalg.norm(cross)*angle*fraction).apply(current)


def shortlist(report):
    """Prefer smallest near-target hover, then downward component, then fit."""
    up = np.asarray(report['up_robot_m'])
    result = []
    for height in (.08, .10):
        rows = [row for row in report['candidates'] if row['hover_m'] == height and row['pose']['valid']]
        rows.sort(key=lambda row: (float(np.asarray(row['tool_axis']) @ up), row['score']))
        for row in rows[:3]:
            residual = row['pose']['residuals']['nominal_terminal']
            result.append({'index': row['index'], 'hover_m': height, 'tool_axis': row['tool_axis'],
                           'downward_component': float(-np.asarray(row['tool_axis']) @ up),
                           'position_residual_m': residual['position_to_compensated_m'],
                           'tool_axis_residual_deg': residual['tool_axis_deg']})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--target-point', type=float, nargs=2, help='Fresh raw image fractions for this stationary observation')
    parser.add_argument('--summarize', type=Path, help='Summarize an existing report without observing or connecting to arm')
    args = parser.parse_args()
    if args.summarize:
        report = json.loads(args.summarize.read_text())
        if 'up_robot_m' not in report:
            # Obtain a runtime fact, never infer gravity from coordinate axes.
            profile = json.loads((args.hub_root/'arms'/f'{report["before"]["arm"]}.json').read_text())
            up = np.asarray(profile['frame']['vertical_m'], float)
            report['up_robot_m'] = (up/np.linalg.norm(up)).tolist()
        report['near_target_shortlist'] = shortlist(report)
        args.summarize.write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report['near_target_shortlist'], indent=2))
        return
    sys.path.insert(0, str(args.hub_root))
    from hub import motion
    from hub.motion import Arm
    obs = json.loads((args.run_dir/'observation.json').read_text())
    arm = Arm(obs['arm'])
    folder = args.run_dir/f'hover-search-{time.time_ns()}'
    folder.mkdir()
    report = {'kind': 'read_only_measured_target_hover_search', 'dispatch_attempted': False,
              'observation_source': str((args.run_dir/'observation.json').resolve()),
              'before': arm.state(), 'candidates': []}
    start = arm.q().copy()
    try:
        target = observe_target(arm, obs['camera'], obs, folder, args.target_point)
        report['target'] = target
        if not target['ok']:
            raise RuntimeError('Fresh target observation did not pass stability/visibility check')
        up = np.asarray(arm.profile['frame']['vertical_m'], float)
        up /= np.linalg.norm(up)
        report['up_robot_m'] = up.tolist()
        down, current = -up, arm.tool_axis()
        offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
        if np.linalg.norm(offset[:2]) > 1e-9:
            raise RuntimeError('Nonaxial jaw offset requires complete pose conversion')
        fixed = Rotation.from_euler('xyz', motion.SITE_IN_LINK6).as_matrix().T

        def evaluate(height, axis, source):
            if np.max(np.abs(arm.q()-start)) > .0015:
                raise RuntimeError('Arm changed during read-only search')
            axis = np.asarray(axis, float)/np.linalg.norm(axis)
            jaw = np.asarray(target['target_m'])+height*up
            goal = jaw-axis*offset[2]
            plan = plan_pose(arm, goal, axis)
            arm.ik.update_configuration(plan['predicted_q'])
            predicted_axis = np.asarray(arm.ik.forward_kinematics().rotation().as_matrix()) @ fixed[:, 2]
            arm.ik.update_configuration(start)
            residual = plan['residuals']['nominal_terminal']
            score = residual['position_to_compensated_m']/.0015+residual['tool_axis_deg']/2
            candidate = {'index': len(report['candidates']), 'hover_m': height, 'tool_axis': axis.tolist(),
                         'jaw_goal_m': jaw.tolist(), 'goal': goal.tolist(), 'source': source,
                         'score': float(score), 'predicted_tool_axis': predicted_axis.tolist(), 'pose': plan}
            report['candidates'].append(candidate)
            # Save incrementally: bounded search results survive interruption.
            (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
            return candidate

        seeds = []
        for height in (.08, .10, .12, .15):
            for fraction in (0., 1/3, 2/3, 1.):
                seeds.append(evaluate(height, direction_between(current, down, fraction), {'kind': 'current_to_down', 'fraction': fraction}))
            centre = direction_between(current, down, 1/3)
            for degrees in (-40., -20., 20., 40.):
                axis = Rotation.from_rotvec(up*np.radians(degrees)).apply(centre)
                seeds.append(evaluate(height, axis, {'kind': 'azimuth_about_up', 'degrees': degrees}))
        for height in (.08, .10, .12, .15):
            selected = sorted((row for row in seeds if row['hover_m'] == height), key=lambda row: row['score'])[:2]
            for seed in selected:
                previous = seed
                for iteration in range(3):
                    previous = evaluate(height, previous['predicted_tool_axis'],
                                        {'kind': 'reachable_axis_fixed_point', 'parent_index': previous['index'], 'iteration': iteration+1})
        valid = [row for row in report['candidates'] if row['pose']['valid']]
        # Prefer the best numerical fit; height remains explicit for human review.
        valid.sort(key=lambda row: row['score'])
        report['valid_count'] = len(valid)
        report['best'] = valid[0] if valid else None
        report['near_target_shortlist'] = shortlist(report)
        report['best_invalid'] = min(report['candidates'], key=lambda row: row['score']) if not valid else None
        report['limitations'] = ['pose-only search; no obstacle/path verdict',
                                'single fresh target acquisition under saved height-plane hypothesis',
                                'no independent roll command or joint dispatch',
                                'requires new target observation and full preflight before execution']
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        arm.ik.update_configuration(start)
        report['after'] = arm.state()
        report['finished_unix_s'] = time.time()
        (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        summary = {key: report.get(key) for key in ('error', 'valid_count', 'best', 'best_invalid')}
        print(json.dumps({'report': str(folder/'report.json'), **summary}, indent=2))


if __name__ == '__main__':
    main()
