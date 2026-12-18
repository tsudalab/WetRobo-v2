"""Cartesian jaw-point/axis extension using the unchanged hub guarded streamer.

This bench prototype is not a certified transfer skill. No recorded joint target
is replayed: goals come from fresh vision and joint targets from bounded IK.
Default is read-only. --execute advances exactly one guarded primitive so its
fresh image can be reviewed before the next call. Never closes the gripper.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision
from hub.motion import Arm, MAX_SEGMENT_RAD

ROOT = Path(__file__).resolve().parent


def envelope():
    """Solid cylinder encloses official meshes at every opening and every roll."""
    xml = ET.parse(ROOT / 'grasp_diagnosis/upstream/piper_description.urdf').getroot()
    parts = [clearance._stl(clearance.ASSETS / (n + '.stl'))
             for n in ('link6', 'gripper_base')]
    for name in ('joint7', 'joint8'):
        joint = xml.find("joint[@name='%s']" % name)
        origin = joint.find('origin')
        rotation = Rotation.from_euler('xyz', np.fromstring(origin.get('rpy'), sep=' '))
        shift = np.fromstring(origin.get('xyz'), sep=' ')
        axis = np.fromstring(joint.find('axis').get('xyz'), sep=' ')
        mesh = clearance._stl(clearance.ASSETS / (joint.find('child').get('link') + '.stl'))
        for limit in ('lower', 'upper'):
            offset = float(joint.find('limit').get(limit)) * axis
            parts.append(rotation.apply(mesh + offset) + shift)
    points = np.vstack(parts)
    return (float(np.max(np.linalg.norm(points[:, :2], axis=1))) + .002,
            float(points[:, 2].min()) - .002, float(points[:, 2].max()) + .002)


class CartesianJawArm(Arm):
    """Specify a jaw point in metres and a direction; preserve hub execution."""

    def tool_pose(self, q):
        self.ik.update_configuration(q)
        pose = self.ik.forward_kinematics()
        rotation = pose.rotation().as_matrix() @ Rotation.from_euler(
            'xyz', clearance.SITE_IN_LINK6).as_matrix().T
        origin = np.asarray(pose.translation())
        jaw = origin + rotation @ np.asarray(self.profile['tool']['jaw_point_link6_m'])
        return jaw, rotation, origin

    def solve_jaw_pose(self, jaw_m, axis, measured_q):
        driven = np.asarray(self.profile['driven_joints'])
        limits = self.ik.model.jnt_range[self.ik.dof_ids]
        if np.any(measured_q < limits[:, 0]) or np.any(measured_q > limits[:, 1]):
            raise RuntimeError('Measured joints outside model limits')
        bounds = limits[driven]
        if np.linalg.norm(axis) < 1e-6:
            raise ValueError('Missing tool direction')
        axis = axis / np.linalg.norm(axis)
        def full(values):
            q = measured_q.copy()
            q[driven] = values
            return q
        def error(values):
            jaw, rotation, _ = self.tool_pose(full(values))
            return np.r_[jaw - jaw_m, .1 * (rotation[:, 2] - axis)]
        seeds = [measured_q[driven], np.asarray(self.profile['zero_q_rad'])[driven]]
        rng = np.random.default_rng(3)
        seeds += [rng.uniform(bounds[:, 0] + .001, bounds[:, 1] - .001) for _ in range(4)]
        accepted = []
        for seed in seeds:
            fit = least_squares(error, np.clip(seed, bounds[:, 0]+1e-7, bounds[:, 1]-1e-7),
                                bounds=(bounds[:, 0], bounds[:, 1]), max_nfev=200,
                                ftol=1e-10, xtol=1e-10, gtol=1e-10)
            target = full(fit.x)
            jaw, rotation, origin = self.tool_pose(target)
            if (np.linalg.norm(jaw-jaw_m) <= .001
                    and np.linalg.norm(rotation[:, 2]-axis) <= .001
                    and np.all(origin >= self.wmin) and np.all(origin <= self.wmax)):
                accepted.append(target)
        if not accepted:
            raise RuntimeError('No bounded jaw pose solution; motion not ready')
        return min(accepted, key=lambda q: float(np.linalg.norm(q-measured_q)))

    def audit(self, start, target, cloud, normal, plane_point, shape):
        radius, zlo, zhi = shape
        margin = clearance.DEFAULT_MARGIN_M
        rows = []
        current = start.copy()
        while np.max(np.abs(target-current)) > 1e-3:
            end = current + np.clip(target-current, -MAX_SEGMENT_RAD, MAX_SEGMENT_RAD)
            closest, table_distance = np.inf, np.inf
            closest_point, closest_fraction = None, None
            inside = True
            for fraction in np.linspace(0, 1, 21):
                _, rotation, origin = self.tool_pose(current + fraction*(end-current))
                local = (cloud-origin) @ rotation
                radial = np.maximum(np.linalg.norm(local[:, :2], axis=1)-radius, 0.)
                axial = np.maximum(np.maximum(zlo-local[:, 2], local[:, 2]-zhi), 0.)
                distances = np.hypot(radial, axial)
                index = int(np.argmin(distances))
                if distances[index] < closest:
                    closest = float(distances[index])
                    closest_point = cloud[index].tolist()
                    closest_fraction = float(fraction)
                n = rotation.T @ normal
                lower = ((origin-plane_point) @ normal + min(n[2]*zlo, n[2]*zhi)
                         - radius*np.linalg.norm(n[:2]))
                table_distance = min(table_distance, float(lower))
                inside &= bool(np.all(origin >= self.wmin) and np.all(origin <= self.wmax))
            ok = closest >= margin and table_distance >= margin and inside
            rows.append(dict(clearance_m=closest, table_clearance_m=table_distance,
                             closest_obstacle_m=closest_point,
                             closest_fraction=closest_fraction,
                             inside_workspace=inside, ok=ok))
            if not ok:
                break
            current = end
        return dict(ok=all(r['ok'] for r in rows), margin_m=margin, segments=rows)

    def advance_jaw_pose(self, goal_m, axis, frame, table, execute, out):
        measured = self.q()
        target = self.solve_jaw_pose(goal_m, axis, measured)
        next_q = measured + np.clip(target-measured, -MAX_SEGMENT_RAD, MAX_SEGMENT_RAD)
        up = np.asarray(self.profile['frame']['vertical_m'], float)
        up /= np.linalg.norm(up)
        camera_origin = np.asarray(table['normal']) * -table['offset_m']
        plane_point, displaced = vision.to_robot(frame.camera, np.asarray(
            [camera_origin, camera_origin+np.asarray(table['normal'])]))
        normal = displaced-plane_point
        normal /= np.linalg.norm(normal)
        if normal @ up < 0:
            normal = -normal
        # No target object or table is erased for this non-contact approach.
        cloud = clearance.obstacles(self, frame.camera)['points']
        shape = envelope()
        audit = self.audit(measured, target, cloud, normal, plane_point, shape)
        _, _, endpoint = self.tool_pose(next_q)
        hub_check = clearance.check_path(self, [endpoint.tolist()], camera=frame.camera)
        report = dict(created_s=time.time(), measured_start=self.state(), goal_jaw_m=goal_m.tolist(),
                      axis=axis.tolist(), frozen_joints_preserved=True,
                      envelope=dict(radius_m=shape[0], z_min_m=shape[1], z_max_m=shape[2]),
                      audit=audit, hub_check=hub_check, target_q_preview=target.tolist(),
                      next_q_preview=next_q.tolist(), motion_ready=audit['ok'] and hub_check['ok'],
                      executed=False)
        def save():
            (out / 'result.json').write_text(json.dumps(report, indent=2)+'\n')
        save()
        print(json.dumps(dict(run=str(out), motion_ready=report['motion_ready'],
                              remaining_segments=len(audit['segments']),
                              minimum_clearance_m=min((r['clearance_m'] for r in audit['segments']), default=None),
                              minimum_table_clearance_m=min((r['table_clearance_m'] for r in audit['segments']), default=None),
                              hub_check=hub_check)), flush=True)
        if not report['motion_ready']:
            raise RuntimeError('Geometry audit refused the approach')
        if not execute:
            return
        if np.max(np.abs(self.q()-measured)) > .0015:
            raise RuntimeError('Arm moved during planning')
        if self.gripper() < .95:
            raise RuntimeError('Expected an open empty gripper')
        if np.max(abs(target-measured)) < .02:
            report['checkpoint_reached'] = True
            save()
            return
        # All motor commands, gains, MIT bring-up, tracking/torque stops and
        # measured-pose cleanup remain inside the existing hub primitive.
        try:
            report['primitive'] = self._stream(next_q, duration_s=3.)
            report['executed'] = True
        except Exception as exc:
            report['motion_error'] = str(exc)
            raise
        finally:
            report['measured_end'] = self.state()
            save()
            print(json.dumps(dict(executed=report['executed'],
                                  measured_end=report['measured_end'],
                                  error=report.get('motion_error'))), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    parser.add_argument('--height', type=float, default=.08)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    arm = CartesianJawArm(args.arm, token=None if args.execute else '')
    frame = vision.snapshot(args.camera)
    table = vision.table_plane(frame)
    hits = [x for x in objects.find('culture_flask', frame, table)['found'] if x['accepted']]
    if len(hits) != 1:
        raise RuntimeError('Flask identity ambiguous')
    support = vision.to_robot(args.camera, np.asarray(
        hits[0]['measurement']['table_under_mask_centre_m'])[None])[0]
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    goal = support + args.height*up
    out = ROOT / 'pose_run' / time.strftime('%Y%m%d-%H%M%S')
    out.mkdir(parents=True)
    metadata = json.loads((Path(clearance.ROOT)/'state/frames'/f'{args.camera}.json').read_text())
    rotation = metadata.get('display_rotated_cw_deg', 0)
    monitor = Path(clearance.ROOT)/'state/analysis/labowner'
    def publish(f, name):
        Image.fromarray(f.rgb).rotate(-rotation, expand=True).save(out/name)
        (monitor/(out.name+'-'+name)).write_bytes((out/name).read_bytes())
    publish(frame, 'before-pose-approach.jpg')
    try:
        arm.advance_jaw_pose(goal, -up, frame, table, args.execute, out)
    finally:
        publish(vision.snapshot(args.camera), 'after-pose-approach.jpg')


if __name__ == '__main__':
    main()
