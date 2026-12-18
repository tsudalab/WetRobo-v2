"""Run reviewed cap-task phases with public hub APIs and combined image receipts.

Reuse audit 2026-12-02: cap README and find_api returned CapLoop/HubBackend.
This extends that unit for threaded-cap commissioning: reuse HubBackend's turn,
release and capture; supply Cartesian approach, thread-rise and detached-cap
handling as explicit reviewed phases. No second turn/regrasp loop or new guards.
Positions and lease tokens are supplied per run, never stored as defaults.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import traceback
import numpy as np
from hub_backend import HubBackend, DEFAULTS


def relative_tool_target(target, observed_jaw, observed_axis, reference_up,
                         native_jaw, native_axis, native_up):
    """Map a current observed displacement between arms, with measured yaw.

    Uses two reviewed tool-axis landmarks and both runtime verticals. This is a
    local correspondence hypothesis, not a camera calibration or registry write.
    """
    def basis(axis, up):
        z = np.asarray(up, float); z /= np.linalg.norm(z)
        x = np.asarray(axis, float); x -= z * (x @ z); x /= np.linalg.norm(x)
        return np.column_stack((x, np.cross(z, x), z))
    rotation = basis(native_axis, native_up) @ basis(observed_axis, reference_up).T
    delta = rotation @ (np.asarray(target)-np.asarray(observed_jaw))
    return dict(point_robot_m=(np.asarray(native_jaw)+delta).tolist(),
                delta_robot_m=delta.tolist(), reference_to_native_rotation=rotation.tolist(),
                hypothesis='Current visual relative-tool correspondence; not registered calibration')


class NativeCapPhases(HubBackend):
    """Current public hub backend; no legacy kit planner or implicit token lookup."""
    def __init__(self, config):
        sys.path.insert(0, config['hub_root'])
        from hub.motion import Arm
        from hub import calibrate
        self.arm = Arm(config['arm'], token=config['token'])
        self.config = config
        self.policy = dict(DEFAULTS, **config.get('policy', {}))
        self.up = np.asarray(calibrate.arm_vertical(self.arm), float)
        self.up /= np.linalg.norm(self.up)

    def phase(self, action, dry_run=False):
        """Execute one caller-reviewed phase; native receipts retain failures."""
        name = action['kind']
        if name == 'align_reviewed_point':
            measured = self.phase(dict(kind='recovery', phase='measure',
                options={'points':action['points']}, output=action['output']), dry_run)
            source = str(Path(action['output'])/action['moving_point']/'report.json')
            motion = self.phase(dict(kind='move', delta_reports=[source,action['target_report']],
                up_m=action.get('up_m',0.), passes=action.get('passes',1),
                duration_s=action.get('duration_s',8)), dry_run)
            return dict(measurement=measured, motion=motion,
                        meaning='Current observed tool point to current target; no calibration update')
        if name == 'relative_point':
            def point(path):
                return np.asarray(json.loads(Path(path).read_text())['point_robot_m'])
            rotation = np.asarray(json.loads(Path(action['rotation_report']).read_text())['reference_to_native_rotation'])
            target = point(action['target_report']) + self.up * action.get('above_m', 0.)
            mapped = point(action['native_anchor_report']) + rotation @ (target-point(action['reference_anchor_report']))
            result = dict(point_robot_m=mapped.tolist(), reference_point_m=target.tolist(), hypothesis='Relative point from current task correspondence; no calibration registration')
            folder = Path(action['output']); folder.mkdir(parents=True, exist_ok=False)
            (folder/'report.json').write_text(json.dumps(result, indent=2))
            return result
        if name == 'relative_target':
            from hub.clearance import jaw_point
            def point(path):
                return np.asarray(json.loads(Path(path).read_text())['point_robot_m'])
            jaw = point(action['jaw_report'])
            profile_path = Path(self.config['hub_root'])/'site/arms'/f"{action['reference_arm']}.json"
            reference_up = json.loads(profile_path.read_text())['frame']['vertical_m']
            if 'rotation_report' in action:
                rotation = np.asarray(json.loads(Path(action['rotation_report']).read_text())['reference_to_native_rotation'])
                delta = rotation @ (point(action['target_report'])-jaw)
                result = dict(point_robot_m=(np.asarray(jaw_point(self.arm)['jaw_point_m'])+delta).tolist(),
                              delta_robot_m=delta.tolist(), reference_to_native_rotation=rotation.tolist(),
                              hypothesis='Updated observed jaw displacement with reviewed relative arm yaw')
            else:
                shaft = point(action['shaft_report'])
                result = relative_tool_target(point(action['target_report']), jaw, jaw-shaft,
                                              reference_up, jaw_point(self.arm)['jaw_point_m'],
                                              self.arm.tool_axis(), self.up)
            folder = Path(action['output']); folder.mkdir(parents=True, exist_ok=False)
            result['source'] = action
            (folder/'report.json').write_text(json.dumps(result, indent=2))
            return result
        if name == 'recovery':
            sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'carry/right-bottle-from-reviewed-cap'))
            from right_capped_tube import run as recover, preview_yaws
            config = dict(self.config, **action['options'])
            if 'delta_m' in action:
                config['waypoints_m'] = [(self.arm.ee() + np.asarray(action['delta_m'])).tolist()]
            if 'translate_tip_report' in action:
                tip = np.asarray(json.loads(Path(action['translate_tip_report']).read_text())['point_robot_m'])
                target = np.asarray(json.loads(Path(action['destination_report']).read_text())['point_robot_m'])
                goal = self.arm.ee() + target + self.up * action.get('clearance_m', 0.) - tip
                config['waypoints_m'] = [(self.arm.ee() + self.up * action.get('relief_m', 0.)).tolist(), goal.tolist()]
            if 'tip_target_report' in action:
                target = np.asarray(json.loads(Path(action['tip_target_report']).read_text())['point_robot_m'])
                config['tip_target_m'] = (target + self.up * action.get('tip_clearance_m', 0.)).tolist()
            if 'path_report' in action:
                plan = json.loads(Path(action['path_report']).read_text())['plan']
                config.update(waypoints_m=[plan['waypoints_m'][-1]], tool_rotations=[plan['target_rotations'][-1]])
            if 'cap_report' in action:
                cap = np.asarray(json.loads(Path(action['cap_report']).read_text())['point_robot_m'])
                tip = np.asarray(json.loads(Path(action['tip_report']).read_text())['point_robot_m'])
                config.update(body_direction=(tip-cap).tolist(), observed_cap_m=cap.tolist(), observed_tip_m=tip.tolist())
                if action['phase'] == 'approach':
                    heading = tip-cap
                    heading -= self.up * (heading @ self.up)
                    heading /= np.linalg.norm(heading)
                    tilt = np.radians(action.get('approach_down_deg', 0.))
                    config.update(cap_m=cap.tolist(), approach_tool_axis=(heading*np.cos(tilt)-self.up*np.sin(tilt)).tolist())
                if 'attachment_reference' in action:
                    ref = json.loads(Path(action['attachment_reference']).read_text())['before']['q_rad']
                    old = self.arm._fk_pose(np.asarray(ref)).rotation().as_matrix()
                    now = self.arm._fk_pose(self.arm.q()).rotation().as_matrix()
                    config['body_direction'] = (now @ old.T @ (tip-cap)).tolist()
            if 'jaw_delta_m' in action:
                from hub.clearance import jaw_point
                config['jaw_m'] = (np.asarray(jaw_point(self.arm)['jaw_point_m']) + action['jaw_delta_m']).tolist()
            if action['phase'] == 'preview_yaws':
                return preview_yaws(config, action['output'])
            return recover(config, action['phase'], action['output'], dry_run)
        if name == 'surface_point':
            from hub import vision
            sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'carry/right-bottle-from-reviewed-cap'))
            from right_capped_tube import plane_correspondence
            camera = action['source_camera']
            frame = vision.snapshot(camera)
            table_uv = np.asarray(action['table_pixel']) * [frame.rgb.shape[1]-1, frame.rgb.shape[0]-1]
            plane = vision.table_plane(frame, table_pixel=tuple(table_uv))
            table_point = vision.ray_to_plane(frame, plane, *table_uv)
            basis = vision.to_robot(camera, np.vstack([np.zeros(3), np.eye(3)]), arm=self.arm.name)
            rotation = (basis[1:]-basis[0]).T
            normal = rotation @ np.asarray(plane['normal'])
            normal /= np.linalg.norm(normal)
            point = vision.to_robot(camera, np.array([table_point]), arm=self.arm.name)[0]
            folder = Path(action['output']); folder.mkdir(parents=True, exist_ok=False)
            config = dict(self.config, plane_normal=normal.tolist(),
                          plane_point_m=(point + normal * action['height_m']).tolist(),
                          source_camera=camera, target_camera=action['target_camera'],
                          source_pixel=action['source_pixel'])
            result = plane_correspondence(config, folder)
            result.update(table_plane_camera=plane, plane_normal_robot=normal.tolist(),
                          table_point_robot_m=point.tolist(), height_hypothesis_m=action['height_m'])
            if 'point_above_m' in action:
                result['selected_support_point_m'] = result['point_robot_m']
                result['point_robot_m'] = (np.asarray(result['point_robot_m']) + self.up*action['point_above_m']).tolist()
                result['point_above_support_hypothesis_m'] = action['point_above_m']
            (folder/'report.json').write_text(json.dumps(result, indent=2))
            return result
        if name == 'contact_review':
            sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'grasp/review-grasp-contact/scripts'))
            from contact_review import evaluate_contact_review
            capture = json.loads(Path(action['capture_report']).read_text())
            frame = next(f for f in capture['frames'] if f['camera'] == action['camera'])
            review = dict(action['review'], image_path=frame['raw'], frame_s=frame['frame_unix_s'],
                          image_sha256=hashlib.sha256(Path(frame['raw']).read_bytes()).hexdigest())
            return dict(review=review, evaluation=evaluate_contact_review(review, now_s=time.time()))
        if name == 'state':
            return dict(state=self.arm.state(), axis=self.arm.tool_axis().tolist(),
                        vertical=self.up.tolist(), profile=self.arm.profile)
        if name == 'reserve_roll':
            selection = self.arm.maximum_tool_roll(action['direction'],
                angle_limit_deg=action['angle_limit_deg'])
            if dry_run:return dict(selection=selection, motion=False)
            return dict(selection=selection,
                        result=self.rewind_to_limit(selection['angle_deg']))
        if name == 'move':
            goal = np.asarray(action.get('flange_m', self.arm.ee()), float)
            axis = -self.up if action.get('down') else np.asarray(action.get('axis', self.arm.tool_axis()), float)
            if 'pose_report' in action:
                pose = json.loads(Path(action['pose_report']).read_text())
                goal = np.asarray(pose['state']['ee_xyz_m'])
                axis = np.asarray(pose['axis'])
            if 'target_report' in action:
                target = json.loads(Path(action['target_report']).read_text())['point_robot_m']
                if 'tilt_deg' in action:
                    from hub.calibrate_tip import TableFrame
                    radial = np.asarray(target) - TableFrame(self.arm).origin
                    radial -= self.up * (radial @ self.up)
                    radial /= np.linalg.norm(radial)
                    angle = np.radians(action['tilt_deg'])
                    axis = -self.up * np.cos(angle) + radial * np.sin(angle)
                offset = self.arm.profile['tool']['jaw_point_link6_m'][2]
                goal = np.asarray(target) - np.asarray(axis) * offset + self.up * action['jaw_above_m']
            if 'delta_m' in action:
                goal += np.asarray(action['delta_m'])
            if 'standoff_m' in action:
                goal -= np.asarray(axis) * action['standoff_m']
            if 'delta_reports' in action:
                source, target = action['delta_reports']
                point = lambda path: np.asarray(json.loads(Path(path).read_text())['point_robot_m'])
                goal += point(target) - point(source)
            if 'up_m' in action:
                goal += self.up * action['up_m']
            if dry_run:
                return self.arm.plan_path([goal.tolist()], tool_axes=[list(axis)])
            return self.arm.move_to(goal, tool_axis=axis, duration_s=action.get('duration_s', 4), solver='position_axis', passes=action.get('passes', 1))
        if dry_run:
            return dict(planned=action, motion=False)
        if name == 'home':
            return self.arm.go_home()
        if name == 'grip':
            return self.arm.grip(action['ratio'], duration_s=action.get('duration_s'),
                                 effort_mNm=action.get('effort_mNm'))
        if name == 'grip_effort':
            return dict(effort_mNm=self.arm.grip_effort(action.get('effort_mNm')))
        if name == 'turn':
            result = self.turn_to_limit(action['angle_deg'])
            result['counts_as_bottle_rotation'] = False
            result['measurement_scope'] = 'Measured wrist rotation; actual cap/body coupling requires image review'
            return result
        if name == 'rewind':
            return self.rewind_to_limit(action['angle_deg'])
        if name == 'release':
            return self.arm.grip(self.policy['open_ratio'])
        if name == 'park':
            return self.arm.park()
        if name == 'recover_bounds':
            return self.arm.recover_joint_bounds()
        raise ValueError(name)


def run(config, actions, output, dry_run=False):
    """Compose phases and post-images; an exception ends this attempt, never retries."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    backend = NativeCapPhases(config)
    report = dict(start=time.time(), arm=config['arm'], actions=[], dry_run=dry_run,
                  vertical=backend.up.tolist())
    try:
        for action in actions:
            row = dict(request=action, start=time.time(), dispatch='pending')
            report['actions'].append(row)
            (output/'report.json').write_text(json.dumps(report, indent=2))
            row['result'] = backend.phase(action, dry_run)
            row.update(end=time.time(), dispatch='returned')
    except Exception as exc:
        report.update(error=str(exc), traceback=traceback.format_exc(),
                      native_error=getattr(exc, 'report', None))
    finally:
        report['state'] = backend.arm.state()
        report['axis'] = backend.arm.tool_axis().tolist()
        report['capture'] = {'via': 'MCP snapshot_all in reviewedPhase tool-host wrapper'}
        report['end'] = time.time()
        (output/'report.json').write_text(json.dumps(report, indent=2))
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True)
    p.add_argument('--actions', '--phase', dest='actions', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()
    print(json.dumps(run(json.loads(Path(a.config).read_text()),
                         json.loads(Path(a.actions).read_text()), a.output, a.dry_run), indent=2))
