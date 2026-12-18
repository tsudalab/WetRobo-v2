"""Preview/run the public contact-search API with timestamped images, 2026-10-12.

No joint commands; explicit --execute uses the caller's own lease. Only the
specified target and already-labelled fingers may be contact-permitted/excluded.
Reports always distinguish a load candidate from established table contact.

Reuse audit2026-10-25: this existing public descent runner already captures its
measurement camera; multiview-snapshot supplies the optional post-descent camera
set. Import snapshot_all rather than rebuild capture or manually repeat descent
then capture. Returned load status remains unchanged and never certifies support.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time


def capture_current_views(result, *, arm, output, cameras):
    """Append current multiview evidence without replacing a motion result."""
    if cameras is None:
        return
    try:
        from hub.multiview import snapshot_all
        result['multiview'] = snapshot_all(arm=arm, cameras=cameras, output=Path(output)/'views')
    except Exception as exc:
        result['multiview_error'] = f'{type(exc).__name__}: {exc}'


def placement_parent_provenance(path, current, _seen=None):
    """Bind extra bounded descent to a completed placement, without actuation.

    Checked 2026-10-13. The 0.005 rad/0.01 aperture bounds are explicit
    commissioning policies for small settling, not measured sensor accuracy.
    This preserves episode identity only; it does not prove object support or
    authorize a release, and does not alter the native descent's guards.
    """
    path = Path(path).resolve()
    seen = set() if _seen is None else set(_seen)
    if path in seen or len(seen) >= 16:
        raise ValueError('Placement ancestry is cyclic or too deep')
    seen.add(path)
    raw = path.read_bytes()
    parent = json.loads(raw)
    operations = parent.get('operations') or [parent.get('operation', {})]
    refusal = parent.get('error_report') or {}
    partial = (parent.get('error') == 'Descent geometric path refused' and
        refusal.get('dispatch_attempted') is False and refusal.get('ok') is False and
        refusal.get('path', {}).get('ok') is False and
        not refusal.get('native_guard_fault') and not refusal.get('stop_requested') and
        bool(parent.get('operations')) and all(
            op.get('status') == 'contact_not_detected' and op.get('dispatch_attempted') is True and
            not op.get('error') and not op.get('native_guard_fault') and not op.get('stop_requested')
            for op in operations))
    if ((parent.get('error') and not partial) or parent.get('native_guard_fault') or parent.get('stop_requested') or
            parent.get('dispatch_attempted') is not True):
        raise ValueError('Placement parent must be completed without error, stop, or native fault')
    arm = current.get('arm')
    if not arm or any(parent.get(when, {}).get('arm') != arm for when in ('before', 'after')):
        raise ValueError('Placement parent belongs to another physical arm')
    if not operations or any(op.get('status') not in
            ('contact_not_detected', 'contact_candidate', 'load_event_unclassified') for op in operations):
        raise ValueError('Placement parent has no completed bounded descent')
    previous = parent['after']
    q, prior_q = current.get('q_rad'), previous.get('q_rad')
    aperture, prior_aperture = current.get('gripper_ratio'), previous.get('gripper_ratio')
    finite = lambda value: isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if (not isinstance(q, list) or not isinstance(prior_q, list) or not q or len(q) != len(prior_q) or
            not all(finite(value) for value in q+prior_q+[aperture, prior_aperture])):
        raise ValueError('Placement parent needs finite matching joint/aperture measurements')
    q_change = max(abs(a-b) for a, b in zip(q, prior_q))
    aperture_change = abs(aperture-prior_aperture)
    if q_change > .005 or aperture_change > .01:
        raise ValueError('Placement parent pose/aperture exceeds bounded settling; inspect/replan')
    inherited, sources = {}, {}
    for key in ('lift_report', 'carry_report'):
        if not isinstance(parent.get(key), str) or not parent[key]:
            raise ValueError('Placement parent lacks attributed '+key)
        source_path = Path(parent[key]).resolve()
        source_raw = source_path.read_bytes()
        source = json.loads(source_raw)
        if source.get('before', {}).get('arm') != arm or source.get('error') or source.get('dispatch_attempted') is not True:
            raise ValueError('Placement parent '+key+' is not a completed same-arm primitive')
        inherited[key] = str(source_path)
        sources[key] = {'path': str(source_path), 'sha256': hashlib.sha256(source_raw).hexdigest()}
    carry = json.loads(Path(inherited['carry_report']).read_text())
    if not carry.get('lift_report') or Path(carry['lift_report']).resolve() != Path(inherited['lift_report']):
        raise ValueError('Placement parent lift/carry episode mismatch')
    ancestry = parent.get('placement_parent')
    if ancestry:
        ancestor_path = Path(ancestry['path']).resolve()
        if hashlib.sha256(ancestor_path.read_bytes()).hexdigest() != ancestry.get('sha256'):
            raise ValueError('Placement ancestor report changed')
        ancestor = placement_parent_provenance(ancestor_path, parent['before'], seen)
        if any(ancestor[key] != inherited[key] for key in inherited):
            raise ValueError('Placement ancestor episode mismatch')
        for key, reference in ancestry.get('same_episode_sources', {}).items():
            if key not in sources or reference != sources[key]:
                raise ValueError('Placement ancestor source binding changed')
    return {**inherited, 'placement_parent': {'path': str(path),
        'sha256': hashlib.sha256(raw).hexdigest(), 'same_episode_sources': sources,
        'max_q_change_rad': q_change, 'aperture_change_ratio': aperture_change,
        'policy_bounds': {'q_rad': .005, 'aperture_ratio': .01},
        'parent_outcome': 'partial_descent_then_undispatched_geometric_refusal' if partial else 'completed_bounded_descent',
        'completed_operation_count': len(operations),
        'interpretation': 'Same-episode bounded placement continuation; support remains unverified.'}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',default='arm1')
    p.add_argument('--camera',default='side')
    p.add_argument('--cameras',nargs='+',help='Also capture these current views after descent or refusal')
    p.add_argument('--max-descent-m',type=float,default=.010)
    p.add_argument('--duration-s',type=float,default=5.)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--ignore',nargs='*',default=[])
    p.add_argument('--reviewed-scene',type=Path)
    p.add_argument('--placement-parent',type=Path,
                   help='Completed same-episode placement report for a further bounded descent; preserves lift/carry provenance')
    p.add_argument('--table-point',type=float,nargs=2,
                   help='Fresh normalized raw RGB point on intended support; forwarded to native plane selection')
    p.add_argument('--motion-gain-baseline',action='store_true',
                   help='Measure stationary motion-gain load before descent; caller must establish a clear starting pose')
    p.add_argument('--level-config',type=Path,
                   help='Runtime native level-closing options; reuses the public contact-search executor')
    a = p.parse_args(argv)
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from finish_grasp import capture
    arm = Arm(a.arm)
    a.output.mkdir(parents=True,exist_ok=False)
    result = {'started_s': time.time(), 'before': arm.state(), 'execute_requested': a.execute, 'dispatch_attempted': False}
    try:
        if a.placement_parent is not None:
            result.update(placement_parent_provenance(a.placement_parent, result['before']))
        result['image_before'] = capture(a.camera,a.output,'contact-search-before')
        if result['image_before']['image_quality']['near_black']:
            raise RuntimeError('No usable live image')
        operation = arm.descend_until_contact if a.execute else arm.plan_contact_descent
        options = {'duration_s':a.duration_s,'ignore':a.ignore,'reviewed_scene':a.reviewed_scene}
        if a.level_config is not None:
            options['level_closing'] = json.loads(a.level_config.read_text())
        if a.table_point is not None:
            from table_point_options import validate_table_point
            options['table_point']=validate_table_point(a.table_point).tolist()
        if a.execute:
            options['motion_gain_baseline'] = a.motion_gain_baseline
        result['motion_gain_baseline_requested'] = a.motion_gain_baseline
        result['dispatch_attempted'] = a.execute
        result['operation'] = operation(a.max_descent_m,a.camera,**options)
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
        result['error_report'] = getattr(exc,'report',{})
    finally:
        from settled_observation import attach_settled_observation
        result['action_finished_unix_s'] = time.time()
        attach_settled_observation(result, arm,
            lambda: capture(a.camera,a.output,'contact-search-after'))
        capture_current_views(result,arm=a.arm,output=a.output,cameras=a.cameras)
        result['finished_s'] = time.time()
        result['elapsed_s'] = result['finished_s']-result['started_s']
        (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
        operation = result.get('operation') or result.get('error_report')
        print(json.dumps({'report': str(a.output/'report.json'),'error': result.get('error'),
            'status': operation.get('status'), 'ok': operation.get('ok'),
            'predicted_descent_m': operation.get('predicted_descent_m'),
            'measured_at_stop': operation.get('measured_at_stop'),
            'after': result['after']}))
    if result.get('error'):
        raise SystemExit(1)
    return result


if __name__ == '__main__':
    main()
