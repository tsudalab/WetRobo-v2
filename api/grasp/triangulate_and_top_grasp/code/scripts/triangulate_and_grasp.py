"""Import-composed fresh landmark measurement and top approach, 2026-10-23.

Example: python triangulate_and_grasp.py --session session.json --selections points.json
  --output new-trial --pad-below-top-m .015 --target-review 'Actual matching cap views'
Session fixes hub_root, arm, camera and approach policy. Images still need review.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time

WORK = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(WORK/'experiments/cap_rotation'))
from triangulate_reviewed_point import triangulate_reviewed_point
from grasp_from_above import grasp_from_above


def triangulate_and_grasp(*, session, selections, output, pad_below_top_m,
                          target_review, solver=None, pointing_tolerance_deg=None,
                          pointing_review=None, hover_m=0., pad_depth_review='',
                          review_contact=None):
    """Return both stage verdicts, numbers and images; never infer a contact review."""
    config = dict(session) if isinstance(session, dict) else json.loads(Path(session).read_text())
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = time.time()
    result = dict(api='triangulate_and_grasp', status='measuring', started_s=started,
                  stages=[], images=[], motion_commanded=False, grasp_confirmed=False,
                  grasp_run=str(output/'grasp'))

    def save():
        result['elapsed_s'] = time.time()-started
        temporary = output/'result.tmp'
        temporary.write_text(json.dumps(result, indent=2)+'\n')
        temporary.replace(output/'result.json')
        return result

    save()
    try:
        options = dict(config.get('approach', {}))
        measured = triangulate_reviewed_point(hub_root=config['hub_root'],
            selections=selections, output=output/'measurement',
            ray_tolerance_m=options.get('target_ray_tolerance_m', .005))
        result['stages'].append(dict(stage='triangulate_reviewed_point',
            verdict='usable' if measured['usable_candidate'] else 'inconsistent',
            report=str(output/'measurement/report.json'), numbers={key: measured[key] for key in
            ('point_robot_m', 'ray_distance_m', 'condition_number')}))
        result['images'].extend(measured.get('images', []))
        if not measured['usable_candidate']:
            result['status'] = 'target_inconsistent'
            return save()
        for key, value in [('solver', solver), ('pointing_tolerance_deg', pointing_tolerance_deg),
                           ('pointing_review', pointing_review)]:
            if value is not None:
                options[key] = value
        result['status'] = 'approach_dispatch_pending'
        save()  # Do not auto-repeat an uncertain dispatch after interruption.
        grasp = grasp_from_above(hub_root=config['hub_root'], arm=config['arm'],
            camera=config['camera'], run=output/'grasp',
            target_measurement=output/'measurement/report.json',
            pad_below_top_m=pad_below_top_m, target_review=target_review,
            hover_m=hover_m, pad_depth_review=pad_depth_review,
            review_contact=review_contact, **options)
        result['status'] = grasp['status']
        result['motion_commanded'] = grasp.get('approach', {}).get('motion_commanded', False)
        result['grasp_confirmed'] = grasp.get('grasp_confirmed', False)
        result['stages'].append(dict(stage='grasp_from_above', verdict=grasp['status'],
            report=str(output/'grasp/receipt.json'), numbers={key: grasp.get(key) for key in
            ('pointing', 'position_residual_mm', 'planning_axis_deviation_deg')},
            review_views=grasp.get('review_views')))
        if grasp.get('snapshot'):
            snapshot = grasp['snapshot']
            result['images'].append(snapshot.get('url', snapshot.get('image'))
                                    if isinstance(snapshot, dict) else snapshot)
        if grasp.get('review_views'):
            views = json.loads(Path(grasp['review_views']).read_text())
            result['view_report'] = grasp['review_views']
            result['views'] = views.get('frames', [])
            result['images'].extend(frame.get('url', frame['raw']) for frame in result['views'])
        return save()
    except Exception as exc:
        # Lower receipts retain any actual dispatch even if reporting failed later.
        receipt = output/'grasp/receipt.json'
        if receipt.exists():
            lower = json.loads(receipt.read_text())
            result['lower_receipt'] = str(receipt)
            result['motion_commanded'] = lower.get('approach', {}).get('motion_commanded')
        elif result['status'] == 'approach_dispatch_pending':
            result['motion_commanded'] = None
        result.update(status='interrupted', error=str(exc))
        save()
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('session', 'selections', 'output', 'target-review'):
        p.add_argument('--'+name, required=True)
    p.add_argument('--pad-below-top-m', type=float, required=True)
    p.add_argument('--hover-m', type=float, default=0.)
    p.add_argument('--pad-depth-review', default='')
    p.add_argument('--solver', choices=['legacy', 'position_axis'])
    p.add_argument('--pointing-tolerance-deg', type=float)
    p.add_argument('--pointing-review')
    print(json.dumps(triangulate_and_grasp(**vars(p.parse_args())), indent=2))


if __name__ == '__main__':
    main()
