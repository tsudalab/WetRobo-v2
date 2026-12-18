"""One measured, guarded approach step; never grasp or descend to contact.

Run with --execute to send the displacement after fresh path and IK checks.
The support-relative checkpoint is only for approach, not an object contact pose.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import mink
import numpy as np
from PIL import Image

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, vision, objects
from hub.motion import Arm


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    arm = Arm(args.arm, token=None if args.execute else '')
    out = Path(__file__).resolve().parent / 'approach_run' / time.strftime('%Y%m%d-%H%M%S')
    out.mkdir(parents=True)
    hub = Path(clearance.ROOT)
    meta = json.loads((hub / 'state/frames' / (args.camera + '.json')).read_text())
    rotation = meta.get('display_rotated_cw_deg', 0)
    monitor = hub / 'state/analysis/labowner'

    def publish(frame, name):
        Image.fromarray(frame.rgb).rotate(-rotation, expand=True).save(out / name)
        (monitor / (out.name + '-' + name)).write_bytes((out / name).read_bytes())

    frame = vision.snapshot(args.camera)
    publish(frame, 'before-approach.jpg')
    table = vision.table_plane(frame)
    hits = [x for x in objects.find('culture_flask', frame, table)['found'] if x['accepted']]
    if len(hits) != 1:
        raise RuntimeError('Flask identity is ambiguous')
    hit = hits[0]
    overlay = vision.overlay(frame, boxes=[hit['box_rgb_xyxy']], masks=[hit['_mask']],
                             labels=['culture_flask'], max_width=frame.rgb.shape[1])
    (out / 'detection.jpg').write_bytes(overlay)
    (monitor / (out.name + '-detection.jpg')).write_bytes(overlay)
    support = vision.to_robot(args.camera, np.asarray(
        hit['measurement']['table_under_mask_centre_m'])[None])[0]
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    delta = support + .15 * up - np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
    if np.linalg.norm(delta) < .01:
        raise RuntimeError('Approach checkpoint reached; contact needs separate review')
    delta *= min(.03 / np.linalg.norm(delta), 1.)
    before = arm.state()
    q, origin = arm.q(), arm.ee()
    goal = origin + delta
    compensated = origin + np.array([
        delta[i] / max(arm._gain(i, delta[i] >= 0), .6) for i in range(3)])
    compensated = np.clip(compensated, arm.wmin, arm.wmax)
    path = clearance.check_path(arm, [compensated.tolist()], camera=args.camera)
    pose = getattr(arm.rpc, 'get_' + arm.side + '_ee_pose')()
    arm.ik.update_configuration(q)
    solution, solved = arm.ik.solve_ik(
        mink.SE3.from_rotation_and_translation(pose.rotation(), compensated))
    frozen = [i for i in range(len(q)) if i not in arm.profile['driven_joints']]
    frozen_change = max(abs((solution - q)[frozen]), default=0.)
    report = dict(created_s=time.time(), before=before, source_frame_s=frame.unix_s,
                  support_robot_m=support.tolist(), step_m=delta.tolist(),
                  goal_m=goal.tolist(), compensated_m=compensated.tolist(), path=path,
                  ik_solved=bool(solved), frozen_joint_change_rad=float(frozen_change),
                  ik_residual_m=float(np.linalg.norm(arm.fk(solution) - compensated)),
                  executed=False)
    def save():
        (out / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    save()
    print(json.dumps(report, indent=2), flush=True)
    if not path['ok'] or not solved or frozen_change > .01:
        raise RuntimeError('Approach preflight refused; no move_by command sent')
    if not args.execute:
        return
    if arm.gripper() < .95:
        raise RuntimeError('Expected an already open empty gripper')
    if np.max(np.abs(arm.q() - q)) > .0015:
        raise RuntimeError('Arm moved during planning')
    try:
        report['motion'] = arm.move_by(*delta.tolist(), passes=1,
                                      tolerance_m=.005, duration_s=3.)
        report['executed'] = True
    except Exception as exc:
        report['motion_error'] = str(exc)
        raise
    finally:
        report['after'] = arm.state()
        save()
        publish(vision.snapshot(args.camera), 'after-approach.jpg')
    print(json.dumps(report['motion'], indent=2), flush=True)


if __name__ == '__main__':
    main()
