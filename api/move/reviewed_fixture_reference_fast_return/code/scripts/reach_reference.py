"""Match fresh fixture imagery then execute one checked reference reach, 2026-10-22.

Captures once, checks reference/IK once, delegates ALL path checks to the normal
guarded executor once. Returns timings, decisions and existing image links.
Stored reference is valid only after current object and fixture image review.

2026-10-29 reuse audit: find_api found this skill, object_displacement and
reviewed_vertical_move. Extend this entry with registration and quick routing;
call its audit matcher, the existing fixture fallback and native move/capture.
No new controller, calibration, collision checker or copied lower-layer code.
"""
import argparse
import hashlib
import inspect
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np

from audit_fixture_pose import compare_fixture_observations


def _read(path):
    return json.loads(Path(path).read_text())


def _save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2)+'\n')
    temporary.replace(path)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _find_motion(data):
    """Unwrap existing composition receipts; never substitute a planned target."""
    if isinstance(data, dict):
        if data.get('kind') == 'move_path_and_capture':
            return data
        for value in data.values():
            result = _find_motion(value)
            if result is not None: return result
    return None


def _successful_route(moved, backend):
    """Retain the completed native route as Cartesian hypotheses, not joint replay.

    Only the endpoints have measured states. Interior points come from the
    actual executed plan and remain labelled planned, never measured facts.
    Keeping these knots avoids replacing the reviewed route with a new chord.
    """
    route = [dict(backend.pose(moved['before']),provenance='measured_entrance')]
    plan = moved.get('stages',{}).get('motion',{}).get('result',{}).get('plan',{})
    for stage in plan.get('stages',[])[:-1]:
        route.append(dict(backend.pose({'q_rad':stage['q']}),
                          provenance='Cartesian FK of executed plan; not measured intermediate pose'))
    route.append(dict(backend.pose(moved['after']),provenance='measured_endpoint'))
    return route


class HubReferenceBackend:
    """Use native state/FK, shared capture, and the public Cartesian executor."""
    def __init__(self, hub_root, arm):
        self.hub_root, self.arm = Path(hub_root), arm
        sys.path.insert(0, str(hub_root))
        from hub.motion import Arm
        self.robot = Arm(arm)
        root = Path(__file__).resolve().parents[3]
        for folder in ('molmo_er_grasp', 'bottle_to_front'):
            sys.path.insert(0, str(root/'experiments'/folder))

    def binding(self, cameras):
        """Bind local references to the current hardware, site and camera records."""
        files = [self.hub_root/'registry/site.json']
        files += [self.hub_root/'registry/calibration'/f'{name}.json' for name in cameras]
        records = {str(path.relative_to(self.hub_root)):
                   hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
                   for path in files}
        profile = _digest(self.robot.profile)
        return dict(arm=self.arm, profile_sha256=profile, records=records,
                    scope='local hardware registration; not transferable coordinates')

    def runtime(self):
        state = self.robot.state()
        state = {k:v.tolist() if isinstance(v,(np.ndarray,np.generic)) else v for k,v in state.items()}
        return dict(state=state, measured_at_s=time.time(),
            supports_rotations=all('tool_rotations' in inspect.signature(getattr(self.robot,name)).parameters
                for name in ('plan_path','move_path') if callable(getattr(self.robot,name,None)))
                and all(callable(getattr(self.robot,name,None)) for name in ('plan_path','move_path')))

    def pose(self, state):
        pose = self.robot._fk_pose(np.asarray(state['q_rad'],float))
        return dict(position_m=np.asarray(pose.translation()).tolist(),
                    rotation=np.asarray(pose.rotation().as_matrix()).tolist())

    def capture(self, output):
        from capture_views import capture_views
        return capture_views(hub_root=self.hub_root,arm=self.arm,output=output)

    def move(self, **options):
        from move_reviewed import move_capture_and_mark_event
        return move_capture_and_mark_event(hub_root=self.hub_root,arm=self.arm,**options)


def register_fixture_success(*, hub_root, arm, receipt, review, output, target,
                             camera_patches, large_shift_fraction,
                             min_match_score=.8, search_fraction=.15,
                             intrinsic_shift_fraction=.01, aperture_change_ratio=.1,
                             fixture_model=None, backend=None):
    """Register an actual, image-reviewed empty-hand success for quick returns.

    camera_patches maps cameras to named normalized UPRIGHT boxes covering the
    support and upper/side obstacles. This explicit review is local setup once;
    no LLM is needed on a matching return. Large-shift and similarity values are
    task routing hypotheses, not measured clearance. A new robot registers its
    own success. No motion, lease acquisition or calibration occurs here.
    """
    source = _read(receipt)
    if isinstance(fixture_model,(str,Path)):
        fixture_model = _read(fixture_model)
    if fixture_model is not None:
        fixture_model = dict(fixture_model)
        for key in ('completion','scene_report'):
            fixture_model[key] = str(Path(fixture_model[key]).resolve(strict=True))
    reviewed = _read(review) if not isinstance(review,dict) else review
    moved = _find_motion(source)
    if (moved is None or moved.get('motion_commanded') is not True or
            moved.get('status') != 'needs_image_review' or source.get('motion_outcome_unknown')):
        raise ValueError('Register an executed, normally completed move, not a plan or uncertain outcome')
    if reviewed.get('kind') != 'success' or reviewed.get('payload_state') != 'empty' or not reviewed.get('note'):
        raise ValueError('Registration needs an actual success review identifying the empty hand')
    capture = moved['stages']['capture']['report']
    if Path(reviewed['views']).resolve() != Path(capture['snapshot']['source']).resolve():
        raise ValueError('Success review must identify the exact post-motion capture')
    if moved['after']['arm'] != arm or moved.get('motion_phase') == 'payload':
        raise ValueError('This reference API registers empty-hand success on the specified arm')
    if not camera_patches or any(len(boxes)<2 for boxes in camera_patches.values()):
        raise ValueError('Select support and upper/side fixture patches in each reference camera')
    if not 0 < large_shift_fraction < search_fraction or not 0 < min_match_score <= 1:
        raise ValueError('Routing search must extend beyond the positive large-shift criterion')
    backend = backend or HubReferenceBackend(hub_root,arm)
    output = Path(output).resolve(); output.mkdir(parents=True,exist_ok=False)
    frames = {row['camera']:row for row in capture['frames']}
    cameras = {}
    for name, boxes in camera_patches.items():
        original = Path(frames[name]['observation'])
        destination = output/'observations'/name
        destination.mkdir(parents=True)
        for filename in ('report.json','frame.npz','raw.png','upright.png'):
            if (original/filename).is_file(): shutil.copy2(original/filename,destination/filename)
        # Self-comparison checks input geometry and records the reviewed boxes.
        comparison = compare_fixture_observations(destination,destination,boxes,
            large_shift_fraction=large_shift_fraction,min_match_score=min_match_score,
            search_fraction=search_fraction,intrinsic_shift_fraction=intrinsic_shift_fraction,
            output=output/'review'/name)
        if comparison['route'] != 'reuse':
            raise ValueError('Reference patches need visible distinctive fixture structure: '+name)
        cameras[name] = dict(observation=str(destination.relative_to(output)),patches=boxes,
                             source=str(original),review_image=comparison['image'])
    route = _successful_route(moved,backend)
    result = dict(kind='successful_fixture_reference',schema_version=1,arm=arm,target=target,
        created_s=time.time(),source_receipt=str(Path(receipt).resolve()),
        source_sha256=_digest(source),review=reviewed,cameras=cameras,
        binding=backend.binding(cameras),route=route,
        aperture_ratio=moved['after']['gripper_ratio'],payload_state='empty',
        fixture_model=fixture_model,policy=dict(large_shift_fraction=large_shift_fraction,
            min_match_score=min_match_score,search_fraction=search_fraction,
            intrinsic_shift_fraction=intrinsic_shift_fraction,
            aperture_change_ratio=aperture_change_ratio),
        scope='Measured endpoints and labelled Cartesian knots of the executed plan; current-start route must still be planned. Not payload/support certification.',
        receipt=str(output/'reference.json'))
    _save(result['receipt'],result)
    return result


def _compare_reference(reference, root, captured):
    """Delegate matching to the existing image audit, retaining every verdict."""
    frames = {row['camera']:row for row in captured.get('frames',[])}
    policy = {k:v for k,v in reference['policy'].items() if k != 'aperture_change_ratio'}
    comparisons, reasons = {}, []
    for name, row in reference['cameras'].items():
        if name not in frames:
            reasons.append(name+':camera_unavailable'); continue
        try:
            result = compare_fixture_observations(Path(reference['_directory'])/row['observation'],
                frames[name]['observation'],row['patches'],output=root/'comparison'/name,**policy)
            comparisons[name] = result
            reasons.extend(name+':'+reason for reason in result['reasons'])
        except Exception as exc:
            reasons.append(name+':'+str(exc))
    return dict(route='remeasure' if reasons else 'reuse',reasons=reasons,cameras=comparisons)


def reach_cached_fixture(*, hub_root, arm, target, reference, output, duration_s,
                         mode='plan', fallback=None, backend=None, event_reviewer=None,
                         payload_state='empty', fixture_model=None):
    """Quick comparison -> one native Cartesian dispatch, or ordinary fallback.

    fallback(context) must obtain current geometry, not reuse the displaced
    model. It is called only BEFORE any dispatch. A contact, stop or unknown
    execution result is returned without another movement. Registration is
    separate: a new commanded endpoint alone never becomes a successful pose.
    """
    if mode not in ('observe','plan','execute'): raise ValueError('Unknown mode')
    output = Path(output).resolve(); output.mkdir(parents=True,exist_ok=False)
    result = dict(kind='cached_fixture_reach',mode=mode,arm=arm,target=target,
        status='comparing',motion_commanded=False,stages={},receipt=str(output/'report.json'))
    started = time.monotonic()
    dispatched = False
    try:
        backend = backend or HubReferenceBackend(hub_root,arm)
        ref = _read(reference); ref['_directory'] = str(Path(reference).resolve().parent)
        if ref.get('kind') != 'successful_fixture_reference': raise ValueError('Expected registered success')
        runtime = backend.runtime()
        result['stages']['runtime'] = runtime
        reasons = []
        if ref['arm'] != arm or ref['binding'] != backend.binding(ref['cameras']):
            reasons.append('hardware_site_or_camera_registration_changed')
        if ref['target'] != target: reasons.append('target_identity_changed')
        if payload_state != ref['payload_state']: reasons.append('payload_context_changed')
        aperture_delta = abs(runtime['state']['gripper_ratio']-ref['aperture_ratio'])
        result['aperture_change_ratio'] = aperture_delta
        if aperture_delta > ref['policy']['aperture_change_ratio']:
            reasons.append('tool_opening_changed')
        if not runtime['supports_rotations']: reasons.append('native_rotation_path_api_unavailable')
        tick = time.monotonic()
        captured = backend.capture(output/'current')
        result['stages']['capture'] = dict(report=captured,elapsed_s=time.monotonic()-tick)
        result['snapshot'] = captured.get('snapshot')
        comparison = _compare_reference(ref,output,captured)
        comparison['reasons'] = reasons+comparison['reasons']
        comparison['route'] = 'remeasure' if comparison['reasons'] else 'reuse'
        result['stages']['comparison'] = comparison
        result['route'] = comparison['route']
        _save(result['receipt'],result)
        if result['route'] == 'remeasure':
            result['status'] = 'needs_remeasurement'
            if fallback is not None:
                result['status'] = 'remeasuring'; _save(result['receipt'],result)
                # The fallback may itself execute; on a lost reply do not retry.
                dispatched = mode == 'execute'
                renewed = fallback(dict(reasons=comparison['reasons'],capture=captured,
                                        output=output/'remeasured',mode=mode))
                result['stages']['fallback'] = renewed
                result.update(status=renewed['status'],motion_commanded=renewed.get('motion_commanded',False),
                    motion_outcome_unknown=renewed.get('motion_outcome_unknown',False))
                if renewed.get('snapshot'): result['snapshot'] = renewed['snapshot']
            return result
        if mode == 'observe':
            result['status'] = 'reference_reusable'; return result
        options = dict(output=str(output/'move'),camera=next(iter(ref['cameras'])),
            authorization='Registered empty-hand success; current support and overhead patch comparison retained in '+result['receipt'],
            motion_phase='empty_free',duration_s=duration_s,execute=mode=='execute',
            waypoint_targets=[pose['position_m'] for pose in ref['route']],
            tool_rotations=[pose['rotation'] for pose in ref['route']],
            fixture_model=fixture_model if fixture_model is not None else ref.get('fixture_model'))
        if event_reviewer is not None: options['reviewer'] = event_reviewer
        result['motion_request'] = options.copy()
        result['motion_request'].pop('reviewer',None)
        result['status'] = 'dispatching' if mode=='execute' else 'planning'
        _save(result['receipt'],result)
        dispatched = mode == 'execute'
        moved = backend.move(**options)
        result['stages']['move'] = moved
        native = _find_motion(moved) or moved
        result.update(status=native.get('status',moved['status']),
            motion_commanded=native.get('motion_commanded',False),
            motion_outcome_unknown=moved.get('status')=='motion_outcome_unknown' or moved.get('motion_outcome_unknown',False))
        final = native.get('stages',{}).get('capture',{}).get('report',{})
        if final.get('snapshot'): result['snapshot'] = final['snapshot']
    except Exception as exc:
        result.update(status='reference_error',error=f'{type(exc).__name__}: {exc}',
                      motion_outcome_unknown=dispatched)
    finally:
        result['elapsed_s'] = time.monotonic()-started
        _save(result['receipt'],result)
    return result


def reach_reference(*, hub_root, arm, camera, reference, output, fixture_boxes,
                    scene_review, vertical_offset_m=0., planning_margin_m=.01,
                    contact_labels=(), intrinsic_tolerance_px=.5, intrinsic_review='',
                    workspace_root=None, motion_phase='empty_free', fixture_shift_tolerance_px=3.):
    root=Path(workspace_root or Path.cwd())
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    if not scene_review.strip():raise ValueError('Actual scene interpretation required')
    r=dict(status='running',motion_commanded=False,stages={},scene_review=scene_review,
           reference=str(reference),started_s=time.time())
    def save():(output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    def call(stage,script,args):
        tick=time.monotonic();log=output/(stage+'.log')
        r['inflight']=stage;save()
        with log.open('x') as stream:
            p=subprocess.run([sys.executable,str(root/script),'--hub-root',str(hub_root),
                              *map(str,args)],stdout=stream,stderr=subprocess.STDOUT)
        r['stages'][stage]=dict(returncode=p.returncode,elapsed_s=time.monotonic()-tick,log=str(log))
        r.pop('inflight',None);save()
        if p.returncode:raise RuntimeError(f'{stage} failed; inspect {log}; do not replay an uncertain move')
    save()
    try:
        call('capture','experiments/molmo_er_grasp/capture_views.py',
             ['--arm',arm,'--output',output/'before'])
        views=json.loads((output/'before/report.json').read_text())
        obs=next(f['observation'] for f in views['frames'] if f['camera']==camera)
        args=['--reference',reference,'--current',obs,'--output',output/'reference',
              '--solver','position_axis','--defer-path-to-executor',
              '--vertical-offset-m',vertical_offset_m,'--intrinsic-tolerance-px',intrinsic_tolerance_px,
              '--intrinsic-review',intrinsic_review,'--workspace-root',root,
              '--fixture-shift-tolerance-px',fixture_shift_tolerance_px]
        for box in fixture_boxes:args+=['--fixture-box',*box]
        call('reference','skills/reach-reviewed-fixture-pose/scripts/audit_fixture_pose.py',args)
        candidate=json.loads((output/'reference/candidate.json').read_text())
        if not candidate['plan']['valid']:
            r.update(status='no_valid_plan',reasons=candidate['plan']['reasons']);return r
        args=['--arm',arm,'--camera',camera,'--candidate',output/'reference/candidate.json',
              '--output',output/'move','--planning-margin-m',planning_margin_m,
              '--motion-phase',motion_phase,'--authorization',scene_review,'--execute']
        for label in contact_labels:args+=['--contact-label',label]
        call('move','experiments/bottle_to_front/move_reviewed.py',args)
        result=json.loads((output/'move/report.json').read_text())
        r.update(motion_commanded=result.get('motion_commanded',False),
                 path=result.get('path'),audit=result.get('audit'),result=result.get('result'),
                 after=result.get('after'),error=result.get('error'),
                 snapshot=result.get('multiview',{}).get('snapshot'),
                 status='needs_image_review' if result.get('motion_commanded') else 'path_refused')
    except Exception as exc:
        r.update(status='review_required',error=str(exc))
    finally:
        r['elapsed_s']=time.time()-r['started_s'];save()
    return r


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1] in ('register','cached'):
        operation = sys.argv.pop(1)
        parser = argparse.ArgumentParser(description='Register a reviewed success or use its quick return path')
        parser.add_argument('--spec',type=Path,required=True,help='JSON keyword arguments; no per-run defaults')
        arguments = _read(parser.parse_args().spec)
        action = register_fixture_success if operation=='register' else reach_cached_fixture
        result = action(**arguments)
        print(json.dumps({k:result[k] for k in ('receipt','status','motion_commanded','elapsed_s') if k in result}))
        raise SystemExit(0 if result.get('status','registered') in ('registered','reference_reusable','planned','needs_image_review') else 1)
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','arm','camera','reference','output','scene-review'):p.add_argument('--'+key,required=True)
    p.add_argument('--fixture-box',dest='fixture_boxes',type=float,nargs=4,action='append',required=True)
    p.add_argument('--vertical-offset-m',type=float,default=0.)
    p.add_argument('--planning-margin-m',type=float,default=.01)
    p.add_argument('--contact-label',dest='contact_labels',action='append',default=[])
    p.add_argument('--intrinsic-tolerance-px',type=float,default=.5)
    p.add_argument('--intrinsic-review',default='')
    p.add_argument('--fixture-shift-tolerance-px',type=float,default=3.)
    p.add_argument('--workspace-root')
    p.add_argument('--motion-phase',choices=['empty_free','approach'],default='empty_free')
    print(json.dumps(reach_reference(**vars(p.parse_args()))))
