"""Recover an image-reviewed empty hand through public motion and capture APIs.

2026-10-24: extend the existing bounds recovery with Cartesian withdrawal along
the measured tool axis. find_api found recover_empty and reviewed_vertical_move;
the latter's retained pointing is unsuitable for the current recovery. No raw
joint targets, gain changes, repeated dispatch, or stored target poses. Physical
validation of the new withdrawal mode is recorded in each execution receipt.
First withdrawal trial331 failed: the legacy trajectory contacted and displaced
the microscope, including its native upward detour. It is not a proven retreat.
2026-10-25 reuse audit: capture/find_api returned this existing recovery and
empty-jaw-relief. Forward the public bounds margin here rather than separating
recovery from its before/after capture. The margin is a caller trial parameter,
not a new joint limit or an automatic retry.
The method empty_public_tool_axis_withdrawal archives this same implementation
and its failed331 retreat, not a separate successful controller. Reviewed-
vertical-move already owns vertical/pointing planning and capture; empty-jaw-
relief plans fixed-jaw pointing candidates; reviewed-fixture-contact supplies
the public tabletop_contact policy used here. Reuse those for their respective
jobs. This adapter only composes public recovery and before/after observations.
"""
import argparse
import json
import sys
import time
from pathlib import Path
import numpy as np


def withdrawal_delta(axis, distance):
    """Requested displacement opposite the runtime pointing axis, in metres."""
    direction = np.asarray(axis, float)
    return -float(distance)*direction/np.linalg.norm(direction)


def outcome_status(result):
    """Keep physical contact and incomplete endpoints explicit in the receipt."""
    if result.get('error'):
        return 'motion_error'
    motion = result.get('result', {})
    if motion.get('contacts'):
        return 'contact_detected'
    if motion.get('within_tolerance') is False or motion.get('recovered') is False:
        return 'goal_unconfirmed'
    return 'needs_image_review'


def recover_empty(*, hub_root, observation, output, review,
                  retreat_along_tool_m=None, dry_run=False, bounds_margin_rad=None):
    sys.path.insert(0, str(hub_root))
    sys.path.insert(0, str(Path(__file__).parents[2]/'calibrate/position_calibration'))
    from hub.motion import Arm
    from hub import identity, leases
    from hub.multiview import snapshot_all
    obs = json.loads((Path(observation)/'report.json').read_text())
    robot = Arm(obs['after']['arm'])
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    current = snapshot_all(arm=robot.name, output=output/'before')
    result = dict(before=robot.state(), review=review,
        reviewed_observation=str(observation), current_observation=current,
        motion_commanded=False, guards_unchanged=True,
        mode='joint_bounds' if retreat_along_tool_m is None else 'tool_withdrawal')
    bounds_options = {} if bounds_margin_rad is None else dict(margin_rad=bounds_margin_rad)
    result['bounds_options'] = bounds_options
    def save():
        (output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    delta = None
    if retreat_along_tool_m is not None:
        delta = withdrawal_delta(robot.tool_axis(), retreat_along_tool_m)
        up = -np.asarray(robot.down_axis())
        result.update(delta_m=delta.tolist(), flange_goal_m=(robot.ee()+delta).tolist(),
            requested_up_component_m=float(delta@up),
            pointing_policy='Public Cartesian legacy solver; pointing may change')
    save()
    if dry_run:
        result['status'] = 'dry_run'
        save()
        return result
    leases.renew(robot.name, identity.load_token(robot.name))
    started = time.monotonic()
    try:
        with robot.tabletop_contact('retreat') as guard:
            try:
                result.update(motion_commanded=True, started_s=time.time())
                save()
                result['result'] = (robot.recover_joint_bounds(**bounds_options) if delta is None else
                    robot.move_by(dx=delta[0], dy=delta[1], dz=delta[2], passes=1))
            finally:
                result['contact_load'] = guard.report()
    except Exception as exc:
        result['error'] = str(exc)
    finally:
        robot.hold()
        result.update(after=robot.state(), motion_elapsed_s=time.monotonic()-started)
        save()
        result['views'] = snapshot_all(arm=robot.name, output=output/'views')
        result['status'] = outcome_status(result)
        save()
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root', 'observation', 'output'):
        parser.add_argument('--'+key, type=Path, required=True)
    parser.add_argument('--review', required=True)
    parser.add_argument('--retreat-along-tool-m', type=float)
    parser.add_argument('--bounds-margin-rad', type=float, help='Forward the public recovery margin; omitted uses its default')
    parser.add_argument('--dry-run', action='store_true')
    print(json.dumps(recover_empty(**vars(parser.parse_args()))))
