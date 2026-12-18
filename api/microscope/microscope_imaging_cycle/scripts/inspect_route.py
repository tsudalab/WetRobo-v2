"""Read-only level-jaw route evidence; first used 2026-10-28.

Reuse audit: find_api found clearance (tool geometry/path clearance),
align-grasp-direction (endpoint image alignment), reach-tool-angle (roll
execution), and empty-jaw-relief (endpoint pointing candidates). None evaluates
closing-axis tilt along the native interpolated Cartesian route. Compose
Arm.plan_path, waypoint_commands, clearance.link6_pose and the existing
rank_closing_alignment.alignment; do not duplicate their implementations.
Model predictions are not measured tool alignment.
No additional motion gates or tolerances are installed.
2026-11-10: operator explicitly requested whole-arm height/fixture previews.
fixture_preview imports capture_geometry.arm_geometry and native command
sampling. It reports conservative part/link bounds and overhead deficits,
without commanding motion, overriding site policy or certifying free space.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'see/molmo_er_grasp'))
from rank_closing_alignment import alignment


def tilt_deg(rotation, closing_axis_site, up):
    """Unsigned inclination of the configured closing line above horizontal."""
    closing = np.asarray(rotation) @ np.asarray(closing_axis_site)
    vertical = np.asarray(up) / np.linalg.norm(up)
    basis = np.eye(3)[np.argmin(np.abs(vertical))]
    return alignment(closing, basis, vertical)['closing_axis_tilt_from_support_deg']


def bounds_relation(vertices, fixture, margin_m):
    """Conservative axis-aligned bounds; overlap is a concern, not proven contact."""
    low, high = np.min(vertices,axis=0), np.max(vertices,axis=0)
    bottom, top = np.min(fixture,axis=0), np.max(fixture,axis=0)
    separation = np.maximum(bottom-high, low-top)
    return dict(link_bounds=[low.tolist(),high.tolist()],
                fixture_bounds=[bottom.tolist(),top.tolist()],
                signed_axis_separation_m=separation.tolist(),
                bounds_overlap_with_margin=bool(np.all(separation < margin_m)),
                horizontal_overlap_with_margin=bool(np.all(separation[:2] < margin_m)))


def fixture_preview(arm, *, native_plan, scene_report, completion, margin_m,
                    duration_s, rate_hz, output, landmarks=None, endpoint_only=False):
    """Read-only full-link sampled sweep beside newly measured fixture parts."""
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'calibrate/position_calibration'))
    from capture_geometry import arm_geometry
    from hub.rt.right_joint_motion import waypoint_commands
    from hub.clearance import link6_pose
    scene=json.loads(Path(scene_report).read_text())
    basis=np.asarray(scene['basis_robot_to_level']); shift=np.asarray(scene['level_shift'])
    with np.load(Path(completion).parent/'parts.npz') as archive:
        parts={key.removesuffix('_vertices'):np.asarray(archive[key])
               for key in archive.files if key.endswith('_vertices')}
    top=max(float(v[:,2].max()) for v in parts.values())
    start=np.asarray(native_plan['start_q_rad'])
    knots=[row['q'] for row in native_plan['stages']]
    commands=([np.asarray(knots[-1])] if endpoint_only else
              waypoint_commands(start,knots[-1],duration_s,rate_hz,waypoints=knots[:-1]))
    opening=arm.gripper(); rows=[]
    measured=arm.q(); mounted,_=link6_pose(arm)
    current_site=np.asarray(arm._fk_pose(measured).rotation().as_matrix())
    reference=dict(q=measured,site_to_mounted=current_site.T@mounted)
    selected={} if landmarks is None else json.loads(Path(landmarks).read_text())['selections']
    for index,q in enumerate([start,*commands]):
        geometry=arm_geometry(arm,np.asarray(q),opening,reference=reference)
        xyz=geometry['points']@basis.T-shift
        links={}
        for link in np.unique(geometry['link_ids']):
            vertices=xyz[geometry['link_ids']==link]
            relations={name:bounds_relation(vertices,v,margin_m) for name,v in parts.items()}
            links[str(link)]=dict(height_min_m=float(vertices[:,2].min()),
                height_max_m=float(vertices[:,2].max()),
                margin_above_column_top_m=float(vertices[:,2].min()-top-margin_m),
                parts=relations)
        pose=arm._fk_pose(np.asarray(q))
        rows.append(dict(sample=index,q_rad=np.asarray(q).tolist(),
                         flange_m=np.asarray(pose.translation()).tolist(),links=links,
                         measured_point_distances_m={name:float(np.linalg.norm(
                             geometry['points']-np.asarray(point['point_robot_m']),axis=1).min())
                             for name,point in selected.items()}))
    result=dict(kind='whole_arm_fixture_bounds_preview',motion_commanded=False,
        fixture_top_above_table_m=top,margin_hypothesis_m=margin_m,
        scene_report=str(scene_report),completion=str(completion),native_plan=native_plan,
        landmarks=None if landmarks is None else str(landmarks),
        endpoint_only=endpoint_only,
        geometry_source='runtime production arm CAD plus mounted hub.clearance tool',
        sample_count=len(rows),samples=rows,
        interpretation='Conservative link/part bounds at native command samples. Bounds overlap does not establish physical collision; unobserved fixture geometry, cables and between-sample travel remain uncertain. No motion authority is granted.')
    Path(output).parent.mkdir(parents=True,exist_ok=True)
    Path(output).write_text(json.dumps(result,indent=2)+'\n')
    return result


def inspect_route(arm, closing_axis_site, up, *, waypoints=None,
                  duration_s=None, rate_hz=None, sampler=None, level_closing=None,
                  tool_axes=None):
    """Inspect measured start and the native command samples without motion."""
    before = arm.state()
    start = np.asarray(before['q_rad'])
    pose = arm._fk_pose(start)
    result = dict(motion_commanded=False, before=before,
        closing_axis_site=np.asarray(closing_axis_site).tolist(),
        vertical_m=np.asarray(up).tolist(),
        start_model_jaw_tilt_deg=tilt_deg(pose.rotation().as_matrix(),
                                         closing_axis_site, up))
    try:
        if waypoints is not None:
            options = {'preserve_rotation': True} if level_closing is None else {'level_closing': level_closing}
            if tool_axes is not None:
                options.pop('preserve_rotation', None)
                options['tool_axes'] = tool_axes
            plan = arm.plan_path(waypoints, **options)
            result['plan'] = plan
            knots = [stage['q'] for stage in plan['stages']]
            commands = sampler(start, knots[-1], duration_s, rate_hz,
                               waypoints=knots[:-1])
            rows = []
            for q in commands:
                sampled_pose = arm._fk_pose(np.asarray(q))
                rows.append(dict(ee_m=np.asarray(sampled_pose.translation()).tolist(),
                    model_jaw_tilt_deg=tilt_deg(sampled_pose.rotation().as_matrix(),
                                               closing_axis_site, up)))
            result.update(command_samples=rows,
                maximum_model_jaw_tilt_deg=max(r['model_jaw_tilt_deg'] for r in rows),
                final_model_jaw_tilt_deg=rows[-1]['model_jaw_tilt_deg'])
    finally:
        arm.ik.update_configuration(start)
    result['interpretation'] = ('Measured encoder start, model-derived closing direction; '
        'native interpolated route predictions, not physical levelness or clearance certification')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--route', type=Path,
                   help='JSON: waypoints_m, duration_s, rate_hz')
    p.add_argument('--level-config', type=Path,
                   help='JSON with held_joints, spacing_m and optional objective scales')
    p.add_argument('--motion-report', type=Path, help='Audit measured native log from move_path_and_capture')
    p.add_argument('--native-plan',type=Path,help='Native plan JSON for whole-arm fixture preview')
    p.add_argument('--home-endpoint',action='store_true',help='Preview runtime home endpoint only; reads pose-preserve policy and commands no motion')
    p.add_argument('--scene-report',type=Path)
    p.add_argument('--completion',type=Path)
    p.add_argument('--landmarks',type=Path,help='Independent measure_scene points; retain native depths and per-sample nearest CAD-vertex distances')
    p.add_argument('--margin-m',type=float,default=.05,help='Explicit overhead-preview clearance hypothesis')
    p.add_argument('--duration-s',type=float,default=12.)
    p.add_argument('--rate-hz',type=float,default=10.)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub.motion import Arm
    from hub.clearance import link6_pose
    from hub.rt.right_joint_motion import waypoint_commands
    arm = Arm(a.arm)
    if a.native_plan or a.home_endpoint:
        if a.home_endpoint:
            # Reuse audit2026-11-10: find_api returned park_arm, inspect_route
            # and empty-jaw-relief. Inspect the public home target policy here;
            # endpoint feasibility is distinct from any proposed approach.
            start=arm.q(); target=start.copy()
            home=arm.profile.get('home_q_rad') or arm.profile.get('zero_q_rad')
            for index in arm._pose_driven_joints():
                target[index]=home[index]
            plan=dict(start_q_rad=start.tolist(),stages=[dict(q=target.tolist())],
                source='runtime Arm.go_home target and pose-preserve policy',
                motion_commanded=False,endpoint_only=True)
        else:
            plan=json.loads(a.native_plan.read_text())
        result=fixture_preview(arm,native_plan=plan,
            scene_report=a.scene_report,completion=a.completion,margin_m=a.margin_m,
            duration_s=a.duration_s,rate_hz=a.rate_hz,output=a.output,landmarks=a.landmarks,
            endpoint_only=a.home_endpoint)
        print(json.dumps({k:v for k,v in result.items() if k not in ('samples','native_plan')},indent=2))
        return
    if a.motion_report:
        from hub.pointing import level_trace
        movement = json.loads(a.motion_report.read_text())['stages']['motion']['result']
        result = level_trace(arm, movement['stream']['log'], movement['plan']['level_closing'])
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps({k:v for k,v in result.items() if k != 'samples'}, indent=2))
        return
    q = arm.q()
    mounted, _ = link6_pose(arm)
    site = np.asarray(arm._fk_pose(q).rotation().as_matrix())
    closing_axis_site = site.T @ mounted[:, 1]
    level = None
    if a.level_config:
        level = dict(json.loads(a.level_config.read_text()),
            closing_axis_site=closing_axis_site.tolist(),
            tool_axis_site=(site.T@mounted[:, 2]).tolist(),
            normal_robot=arm.profile['frame']['vertical_m'])
    route = json.loads(a.route.read_text()) if a.route else {}
    result = inspect_route(arm, closing_axis_site,
        arm.profile['frame']['vertical_m'], waypoints=route.get('waypoints_m'),
        duration_s=route.get('duration_s'), rate_hz=route.get('rate_hz'),
        sampler=waypoint_commands, level_closing=level, tool_axes=route.get('tool_axes'))
    result['arm'] = a.arm
    result['tool_geometry_source'] = 'runtime hub.clearance.link6_pose and arm profile'
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k not in ('plan', 'command_samples')}, indent=2))


if __name__ == '__main__':
    main()
