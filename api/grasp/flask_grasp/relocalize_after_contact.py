"""Measure target displacement after withdrawing from a load stop, 2026-10-10.

Read-only: compare the last descent's pre-contact detection with new unoccluded
observations. Does not authorize closure or execute a replacement target.
"""
import json
from pathlib import Path
import sys
import time
import argparse

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub.motion import Arm
import target_motion


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reference', type=Path, help='Revalidate the target_after of a completed raised alignment')
    parser.add_argument('--approach', type=Path, help='Compare pre-contact target from this approach after a checked retreat')
    parser.add_argument('--observation-record', type=Path, help='Audit a saved post-contact observation, without acquiring a new one')
    args = parser.parse_args()
    root = Path(__file__).parent
    previous = json.loads((args.reference or args.approach).read_text()) if (args.reference or args.approach) else next(json.loads(path.read_text()) for path in sorted(root.glob('descent-*.json'), reverse=True)
                    if 'target_before' in json.loads(path.read_text()))
    before = previous['target_after'] if args.reference else previous['target_before']
    if args.reference and (previous.get('action') != 'align' or not previous.get('motion', {}).get('within_tolerance')):
        raise RuntimeError('Reference must be a successfully executed raised alignment')
    arm = Arm('arm1', token='')
    up = arm.profile['frame']['vertical_m']
    current = json.loads(args.observation_record.read_text()) if args.observation_record else target_motion.observe('side', up, before.get('object_name', 'culture_flask'))
    from hub import registry
    registration = json.loads((registry.ROOT/'registry/calibration/side.json').read_text())
    changed = registration.get('cad_image_refinement', {}).get('when_unix_s', 0)
    decision = ({'decision':'hold', 'reason':'Reference predates camera-coordinate refinement; no movement distance can be inferred'}
                if before['unix_s'] < changed else target_motion.compare(before, current, up))
    target_motion.save_state(current, decision, 'alignment_revalidated' if args.reference else 'post_contact_relocalization')
    report = {'before': before, 'after': current,
              'target_motion': decision, 'motion_commanded': False}
    output = root / f'post-contact-{time.time_ns()}.json'
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'report': str(output), **report}, indent=2))


if __name__ == '__main__':
    main()
