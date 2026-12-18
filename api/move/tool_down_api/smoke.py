"""Check shared API discovery and runtime vertical without RPC; 2026-10-17.

Uses __new__ only, never constructs an Arm controller or reads hardware state.
"""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--arm', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub.motion import Arm
    from hub.workspace import arm_api_markdown
    profile = json.loads((args.hub_root / 'arms' / (args.arm + '.json')).read_text())
    arm = Arm.__new__(Arm)
    arm.profile = profile
    def forbidden(*a, **kw):
        raise AssertionError('Unexpected hardware access')
    arm.ee = arm.q = arm._stream = forbidden
    down = arm.down_axis()
    docs = arm_api_markdown()
    names = ('down_axis', 'point_down', 'move_to_down')
    for name in names:
        assert f'`{name}(' in docs, name
    report = dict(ok=True, hardware_motion=False, rpc_constructed=False,
                  module=sys.modules[Arm.__module__].__file__,
                  runtime_down_axis=down.tolist(), discoverable_methods=names)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
