"""Approach a fresh measured table height through existing Cartesian APIs.

Created 2026-10-24 for placing a detached flask cap. find_api searched table
plane/jaw/target and supported placement: existing plan_vertical_translation and
move_reviewed supply planning and actuation; historical supported-return APIs
need an earlier supported attachment. This composition measures today's plane.
Requested jaw height is a task hypothesis, not proof of object support.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np


def vertical_distance(normal, plane_point, jaw, up, target_height):
    normal, plane_point, jaw, up = map(np.asarray, (normal, plane_point, jaw, up))
    current = float(normal @ (jaw-plane_point)/(normal@up))
    return current, float(target_height-current)


def motion_status(move):
    """Preserve lower-stage faults; a commanded endpoint still needs image review."""
    if move.get('error'):
        return 'motion_interrupted'
    if move.get('attachment_guard', {}).get('fault'):
        return 'attachment_uncertain'
    if move.get('motion_commanded'):
        return 'needs_image_review'
    return 'planned'


def table_waypoint_deltas(lateral, vertical_distance_m, up):
    """Translate at current height, then approach measured table height."""
    lateral, up = np.asarray(lateral), np.asarray(up)
    if np.linalg.norm(lateral) == 0:
        return [(vertical_distance_m*up).tolist()]
    return [lateral.tolist(), (lateral+vertical_distance_m*up).tolist()]


def run(hub_root, arm, camera, height_m, output, review, execute=False, point_down=False,
        table_point=None, path_duration_s=None):
    sys.path.insert(0, str(hub_root))
    sys.path.insert(0, str(Path(__file__).parents[2]/'carry/bottle_to_front'))
    from hub import vision, clearance
    from hub.motion import Arm
    from hub.multiview import snapshot_all
    from plan_vertical_translation import plan_vertical_translation
    from move_reviewed import move_reviewed, move_path_and_capture
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = dict(started_s=time.time(), review=review, release_authorized=False,
                  requested_jaw_height_m=height_m, motion_commanded=False)
    def save():
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    save()
    robot = Arm(arm)
    try:
        report['before_views'] = snapshot_all(arm=arm, output=output/'before')
        frame = vision.snapshot(camera)
        plane = vision.table_plane(frame)
        n = np.asarray(plane['normal'])
        point = -float(plane['offset_m'])*n/(n@n)
        transformed = vision.to_robot(camera, np.array([point, point+n]))
        normal = transformed[1]-transformed[0]
        jaw = np.asarray(clearance.jaw_point(robot)['jaw_point_m'])
        up = np.asarray(robot.profile['frame']['vertical_m'])
        up /= np.linalg.norm(up)
        current, distance = vertical_distance(normal, transformed[0], jaw, up, height_m)
        lateral = np.zeros(3)
        if table_point is not None:
            h, w = frame.rgb.shape[:2]
            selected = vision.ray_to_plane(frame, plane,
                table_point[0]*(w-1), table_point[1]*(h-1))
            destination = vision.to_robot(camera, np.array([selected]))[0] + height_m*up
            delta = destination-jaw
            distance = float(delta@up)
            lateral = delta-distance*up
            report.update(selected_table_point_norm=table_point,
                          jaw_target_m=destination.tolist())
        report.update(plane=plane, camera=camera, frame_s=frame.unix_s,
                      jaw_before_m=jaw.tolist(), current_jaw_height_m=current,
                      distance_m=distance)
        save()
        if path_duration_s is not None:
            if point_down:
                raise ValueError('Path mode preserves current pointing; use the existing pointing planner separately')
            deltas = table_waypoint_deltas(lateral, distance, up)
            report['move'] = move_path_and_capture(hub_root=hub_root, arm=arm,
                camera=camera, output=output/'move', authorization=review,
                waypoint_deltas=deltas, duration_s=path_duration_s,
                execute=execute, motion_phase='payload')
            report['motion_commanded'] = report['move']['motion_commanded']
            report['status'] = report['move']['status']
            return report
        turn = (float(np.degrees(np.arccos(np.clip(np.asarray(robot.tool_axis())@(-up), -1, 1))))
                if point_down else 0.)
        report['plan'] = plan_vertical_translation(hub_root=hub_root, arm=arm,
            distance_m=distance, output=output/'plan.json', solver='position_axis',
            toward_down_deg=turn, lateral_delta=lateral)
        save()
        if not report['plan']['plan']['valid']:
            report['status'] = 'no_valid_plan'
            return report
        report['move'] = move_reviewed(hub_root=hub_root, arm=arm, camera=camera,
            candidate=output/'plan.json', output=output/'move',
            authorization=review, execute=execute, motion_phase='payload')
        report['motion_commanded'] = report['move']['motion_commanded']
        report['status'] = motion_status(report['move'])
    except Exception as exc:
        report.update(status='error', error=str(exc))
    finally:
        receipt = output/'move/report.json'
        if receipt.exists():
            report['move'] = json.loads(receipt.read_text())
            report['motion_commanded'] = report['move'].get('motion_commanded', False)
            if report.get('status') != 'error' and path_duration_s is None:
                report['status'] = motion_status(report['move'])
        report['elapsed_s'] = time.time()-report['started_s']
        save()
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root', 'arm', 'camera', 'output', 'review'):
        parser.add_argument('--'+key, required=True)
    parser.add_argument('--height-m', type=float, required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--point-down', action='store_true')
    parser.add_argument('--path-duration-s', type=float,
                        help='Use existing multiwaypoint API: lateral first, then measured table approach')
    parser.add_argument('--table-point', type=float, nargs=2,
                        help='Reviewed normalized point on clear table in current camera')
    print(json.dumps(run(**vars(parser.parse_args()))))
