"""Return a reviewed empty arm to runtime home and capture its resulting scene.

Created 2026-10-24. find_api(query='empty go_home capture snapshot',
calls=['go_home']) found no composition. Calls public Arm.go_home and the
existing snapshot adapter; no stored joint pose, joint commands or new limits.
The caller reviews that the arm is empty and its home route is appropriate.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def run(*, hub_root, arm, output, review, execute=False):
    sys.path.insert(0, str(hub_root))
    sys.path.insert(0, str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import identity, leases
    from capture_views import capture_views
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    robot = Arm(arm)
    report = dict(review=review, before=robot.state(), started_s=time.time(),
                  motion_commanded=False, status='preview_only')
    def save():
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    save()
    try:
        if execute:
            leases.renew(arm, identity.load_token(arm))
            report.update(motion_commanded=True, status='dispatched')
            save()
            report['motion'] = robot.go_home()
            report['status'] = 'needs_image_review'
    except Exception as exc:
        report.update(status='motion_error', error=str(exc))
    finally:
        if execute:
            robot.hold()
        report['after'] = robot.state()
        save()
        report['views'] = capture_views(hub_root=hub_root, arm=arm, output=output/'views')
        report['elapsed_s'] = time.time()-report['started_s']
        save()
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','arm','output','review'):
        parser.add_argument('--'+key, required=True)
    parser.add_argument('--execute', action='store_true')
    print(json.dumps(run(**vars(parser.parse_args()))))
