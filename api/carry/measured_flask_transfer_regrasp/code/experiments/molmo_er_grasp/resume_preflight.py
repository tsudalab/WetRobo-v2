"""Capture a new session's state and optionally initialize via public go_zero.

Created 2026-10-12. Reads live registration and geometry; records calibration
checks and fresh upright images. Initialization never replays a saved pose.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from PIL import Image


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--initialize', action='store_true')
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import calibrate, clearance, identity, registry, vision
    from hub.motion import Arm
    a.output.mkdir(parents=True, exist_ok=False)
    arm = Arm(a.arm)
    report = {'before': arm.state(), 'initialize_requested': a.initialize,
              'created_unix_s': time.time()}
    try:
        if a.initialize:
            report['initialization'] = arm.go_zero()
            if not report['initialization']['at_home']:
                raise RuntimeError('Public zero/home initialization did not reach home')
        report['calibration'] = json.loads((registry.ROOT/'registry/calibration'/f'{a.camera}.json').read_text())
        report['registration_check'] = calibrate.check(a.arm, [a.camera])
        member = identity.current_member()
        publish = registry.ROOT/'state/analysis'/member
        for label, rgb in [('view', vision.snapshot(a.camera).rgb),
                           ('overlay', clearance.overlay(arm, camera=a.camera))]:
            pic = Image.fromarray(rgb)
            if label == 'view':
                device = next(c for c in registry.DEVICES['cameras'].values() if c['name']==a.camera)
                pic = pic.rotate(-int(device.get('rotate_cw_deg') or 0), expand=True)
            name = f'er-resume-{label}-{time.time_ns()}.jpg'
            pic.save(a.output/name)
            pic.save(publish/name)
            report[label+'_url'] = f'{registry.MONITOR_URL}/analysis/{member}/{name}'
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        report['after'] = arm.state()
        (a.output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({k:v for k,v in report.items() if k!='calibration'}, indent=2))
    if report.get('error'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
