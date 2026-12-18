"""Preview/run the public contact-search API with timestamped images, 2026-10-12.

No joint commands; explicit --execute uses the caller's own lease. Only the
specified target and already-labelled fingers may be contact-permitted/excluded.
Reports always distinguish a load candidate from established table contact.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',default='arm1')
    p.add_argument('--camera',default='side')
    p.add_argument('--max-descent-m',type=float,default=.010)
    p.add_argument('--duration-s',type=float,default=5.)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--ignore',nargs='*',default=[])
    p.add_argument('--reviewed-scene',type=Path)
    p.add_argument('--table-point',type=float,nargs=2,
                   help='Fresh normalized raw RGB point on intended support; forwarded to native plane selection')
    p.add_argument('--motion-gain-baseline',action='store_true',
                   help='Measure stationary motion-gain load before descent; caller must establish a clear starting pose')
    a = p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from hub.motion import Arm
    from finish_grasp import capture
    arm = Arm(a.arm)
    a.output.mkdir(parents=True,exist_ok=False)
    result = {'before': arm.state(), 'execute_requested': a.execute}
    try:
        result['image_before'] = capture(a.camera,a.output,'contact-search-before')
        if result['image_before']['image_quality']['near_black']:
            raise RuntimeError('No usable live image')
        operation = arm.descend_until_contact if a.execute else arm.plan_contact_descent
        options = {'duration_s':a.duration_s,'ignore':a.ignore,'reviewed_scene':a.reviewed_scene}
        if a.table_point is not None:
            from table_point_options import validate_table_point
            options['table_point']=validate_table_point(a.table_point).tolist()
        if a.execute:
            options['motion_gain_baseline'] = a.motion_gain_baseline
        result['motion_gain_baseline_requested'] = a.motion_gain_baseline
        result['operation'] = operation(a.max_descent_m,a.camera,**options)
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
        result['error_report'] = getattr(exc,'report',{})
    finally:
        result['after'] = arm.state()
        result['action_finished_unix_s'] = time.time()
        # Broker freshness alone can return a frame preceding executor cleanup.
        time.sleep(.3)
        result['image_after'] = capture(a.camera,a.output,'contact-search-after')
        result['post_action_frame_confirmed'] = result['image_after']['frame_unix_s'] > result['action_finished_unix_s']
        (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
        operation = result.get('operation') or result.get('error_report')
        print(json.dumps({'report': str(a.output/'report.json'),'error': result.get('error'),
            'status': operation.get('status'), 'ok': operation.get('ok'),
            'predicted_descent_m': operation.get('predicted_descent_m'),
            'measured_at_stop': operation.get('measured_at_stop'),
            'after': result['after']}))
    if result.get('error'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
