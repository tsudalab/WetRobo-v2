"""Read-only fresh-image hover sweep; first exercised 2026-10-10.

Compare several relative hover heights through the existing hub displacement
planner. Every candidate preserves current wrist orientation, just as move_by
does. Diagnostics are not execution approval; no lease or motor call is used.
Capture/localization is shared so changing image inputs do not confound the sweep.
"""
import argparse
import os
from pathlib import Path

from bench_runner import Blocked, HubBackend, Receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, default=Path(os.environ.get(
        'WETROBO_HUB_ROOT', '/home/user/src/google/wetrobo-hub')))
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    parser.add_argument('--object', default='culture_flask')
    args = parser.parse_args()
    receipt = Receipt(Path(__file__).resolve().parent / 'runs', 'reachability-sweep')
    backend = HubBackend(args, receipt)
    try:
        for name in ('observe', 'context', 'detect'):
            receipt.step(name, getattr(backend, name))
        for height in (150, 120, 100, 80):
            args.height_mm = height
            try:
                receipt.step(f'hover-{height}mm', backend.plan)
            except Blocked:
                pass
            finally:
                plan = receipt.directory / 'plan.json'
                if plan.exists():
                    plan.rename(receipt.directory / f'plan-{height}mm.json')
        receipt.data['status'] = 'completed'
        receipt.data['note'] = 'Completed diagnostics only; inspect each candidate; no execution.'
    except Exception as exc:
        receipt.data.update(status='blocked' if isinstance(exc, Blocked) else 'error',
                            error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        receipt.save()
        print(receipt.directory)


if __name__ == '__main__':
    main()
