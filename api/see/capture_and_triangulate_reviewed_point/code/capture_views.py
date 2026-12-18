"""One-call shared multicamera snapshot adapter; validated 2026-10-22.

Uses the hub API; keeps the historical CLI/report format for task callers.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def capture_views(*, hub_root, output, arm='arm1', cameras=None, regions=None):
    """Import the existing runtime multicamera snapshot API."""
    sys.path.insert(0, str(hub_root))
    from hub.multiview import snapshot_all
    return snapshot_all(arm=arm, cameras=cameras, output=output, regions=regions)


def _triangulator():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'cap_rotation'))
    from triangulate_reviewed_point import triangulate_reviewed_point
    return triangulate_reviewed_point


def capture_and_triangulate(*, hub_root, output, selections, measurement_output=None,
                            arm='arm1', ray_tolerance_m=.005, max_frame_age_s=5.,
                            max_frame_span_s=.5, max_condition_number=100.):
    """Capture current arm/views, then measure reviewed points in those exact frames.

    No robot motion, stored poses, or automatic landmark identity claims. Inspect
    the returned marked images before using a geometrically consistent candidate.
    First physical validation is recorded separately from offline tests.
    """
    output = Path(output).resolve()
    measurement_output = Path(measurement_output).resolve() if measurement_output else output/'measurement'
    if output.exists() or measurement_output.exists():
        raise FileExistsError('New capture and measurement output directories required')
    if output == measurement_output or measurement_output in output.parents:
        raise ValueError('Measurement output must not contain capture output')
    measure = _triangulator()
    spec = json.loads(Path(selections).read_text())
    if len(spec.get('cameras', {})) < 2:
        raise ValueError('At least two reviewed camera selections required')
    started = time.monotonic()
    result = dict(kind='capture_and_triangulate', status='started', motion_commanded=False,
                  stages={}, receipt=str(output/'composition.json'))
    stage = 'capture'
    try:
        tick = time.monotonic()
        captured = capture_views(hub_root=hub_root, arm=arm, output=output)
        result['stages'][stage] = dict(status='captured', report=captured, elapsed_s=time.monotonic()-tick)
        if captured.get('stationary') is not True:
            raise ValueError('Arm moved during capture; measurement withheld')
        stage = 'triangulation'
        tick = time.monotonic()
        measured = measure(hub_root=hub_root, selections=selections, output=measurement_output,
            capture_report=output/'report.json', ray_tolerance_m=ray_tolerance_m,
            max_frame_age_s=max_frame_age_s, max_frame_span_s=max_frame_span_s,
            max_condition_number=max_condition_number)
        result['stages'][stage] = dict(status='candidate' if measured['usable_candidate'] else 'rejected',
                                      report=measured, elapsed_s=time.monotonic()-tick)
        result['status'] = 'needs_image_review' if measured['usable_candidate'] else 'rejected'
    except Exception as exc:
        result['status'] = stage+'_error'
        result['stages'].setdefault(stage, {})['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        result['elapsed_s'] = time.monotonic()-started
        if output.is_dir():
            temporary = output/'composition.json.tmp'
            temporary.write_text(json.dumps(result, indent=2)+'\n')
            temporary.replace(output/'composition.json')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--cameras', nargs='+')
    parser.add_argument('--regions', type=Path, help='Normalized raw-image detail boxes by camera')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--selections', type=Path, help='Compose capture with reviewed landmark triangulation')
    parser.add_argument('--measurement-output', type=Path)
    parser.add_argument('--ray-tolerance-m', type=float, default=.005)
    parser.add_argument('--max-frame-age-s', type=float, default=5.)
    parser.add_argument('--max-frame-span-s', type=float, default=.5)
    parser.add_argument('--max-condition-number', type=float, default=100.)
    args = parser.parse_args()
    if args.selections:
        if args.cameras or args.regions:
            parser.error('Combined measurement captures all runtime views; omit cameras/regions')
        values = vars(args); values.pop('cameras'); values.pop('regions')
        result = capture_and_triangulate(**values)
    else:
        result = capture_views(hub_root=args.hub_root, arm=args.arm, cameras=args.cameras, output=args.output,
            regions=json.loads(args.regions.read_text()) if args.regions else None)
    print(json.dumps(result))
    if args.selections and result['status'].endswith('_error'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
