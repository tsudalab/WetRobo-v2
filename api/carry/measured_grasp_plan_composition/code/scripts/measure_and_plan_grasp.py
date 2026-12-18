"""Measure a source or destination and call the existing grasp planner once.

Created 2026-10-23. No motion. Session holds fixed setup; each call returns stage
verdicts, measured numbers, candidate files and original image links together.
Example: python measure_and_plan_grasp.py --session setup.json --points points.json --output trial
"""
import argparse
import json
from pathlib import Path
import sys
import time


def measure_and_plan_grasp(*, session, points, output, target=None,
                           lifts=(0.,), tilts=(90.,), yaws=(0.,)):
    """New measurement is the target, or destination support if target is supplied."""
    config = json.loads(Path(session).read_text()) if not isinstance(session, dict) else dict(session)
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    sys.path.insert(0, str(work/'experiments/bottle_to_front'))
    from measure_scene import measure_scene
    from plan_grasp import plan_grasp
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = dict(kind='measure_and_plan_grasp', motion_commanded=False, stages={},
                  session=config, output=str(output), status='started', images=[])
    def save():
        (output/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    save()
    stage = 'measurement'
    started = time.monotonic()
    try:
        measured = measure_scene(hub_root=config['hub_root'], camera=config['camera'],
                               points=points, output=output/'measurement')
        image = str(output/'measurement/raw.png')
        result['images'].append(dict(path=image, url=measured.get('image_url',Path(image).as_uri())))
        required = 'support_surface' if target else 'cap'
        valid = measured['selections'].get(required, {}).get('point_robot_m') is not None
        result['stages'][stage] = dict(verdict='measured' if valid else 'missing_depth',
            elapsed_s=time.monotonic()-started, report=measured,
            report_path=str(output/'measurement/report.json'), images=result['images'])
        if not valid:
            result['status']='measurement_failed'
            return result
        save()
        stage = 'planning'
        started = time.monotonic()
        source = str(target) if target else str(output/'measurement/report.json')
        destination = str(output/'measurement/report.json') if target else None
        planned = plan_grasp(hub_root=config['hub_root'], arm=config['arm'],
            target=source, destination_support=destination, output=output/'planning',
            solver=config.get('solver', 'position_axis'),
            jaw_shift=config.get('jaw_shift', [0.,0.,0.]), lifts=lifts, tilts=tilts, yaws=yaws)
        result['stages'][stage] = dict(verdict='candidates_ready' if planned['candidates'] else 'no_candidate',
            elapsed_s=time.monotonic()-started, report=planned,
            report_path=str(output/'planning/report.json'),
            candidate_paths=[str(output/'planning'/f'candidate{i}.json') for i in range(len(planned['candidates']))])
        result['handoff'] = dict(target=source, destination_support=destination,
            meaning='Destination preview using the supplied source cap height; not a fresh grasp authorization'
                    if target else 'Fresh source measurement; contact identity still needs image review')
        result['status'] = result['stages'][stage]['verdict']
        return result
    except Exception as exc:
        result['status']='error'
        result['stages'][stage]=dict(verdict='error',error=str(exc),elapsed_s=time.monotonic()-started)
        raise
    finally:
        save()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('session','points','output'):p.add_argument('--'+key,required=True,type=Path)
    p.add_argument('--target',type=Path)
    for key,default in [('lifts',[0.]),('tilts',[90.]),('yaws',[0.])]:
        p.add_argument('--'+key,type=float,nargs='+',default=default)
    print(json.dumps(measure_and_plan_grasp(**vars(p.parse_args())),indent=2))


if __name__ == '__main__':main()
