"""One reviewed turn and all-camera evidence result, created2026-10-22.

Session stores common policy and current grasp/history. Only changed arguments
are supplied on the next call. Delegates motion and capture to the existing
guarded adapter; never retries or infers visual approval. Optional journey
accounting credits only explicitly reviewed receipts, never requested angles.
"""
import argparse
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time
from journey_session import credit_reviewed, result_with_journey


def read(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    path=Path(path)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,indent=2)+'\n')
    tmp.replace(path)


@contextmanager
def session_lock(path):
    with Path(str(path)+'.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def summarize(receipt, receipt_path, process_error=None):
    measured=receipt.get('result') or receipt.get('refusal_report') or {}
    views=receipt.get('multiview') or {}
    snapshot=views.get('snapshot') or {}
    plan=measured.get('plan') or {}
    sweep=plan.get('sweep') or measured.get('sweep') or {}
    refreshes=measured.get('scene_refreshes') or []
    if refreshes:
        sweep=refreshes[-1].get('sweep') or sweep
    distances=[s['min_clearance_m'] for s in sweep.get('segments',[])
               if s.get('min_clearance_m') is not None]
    return {
        'receipt':str(receipt_path),
        'review':{'pointing':receipt.get('pointing'),
                  'source_views':receipt.get('views')},
        'path':{'ok':sweep.get('ok',plan.get('ok')),'initial_ok':plan.get('ok'),
                'margin_m':sweep.get('margin_m'),
                'minimum_clearance_m':min(distances) if distances else None,
                'refusal_evidence':sweep.get('refusal_evidence')},
        'rotation':{
            'attempted':bool(receipt.get('motion_attempted')),
            'requested_deg':receipt.get('requested_angle_deg'),
            'achieved_deg':measured.get('achieved_angle_deg'),
            'remaining_deg':measured.get('remaining_angle_deg'),
            'elapsed_s':measured.get('elapsed_s'),
            'timings_s':measured.get('timings_s'),
            'maximum_selection':measured.get('maximum_selection') or receipt.get('maximum_selection'),
            'reached':bool(measured.get('reached')),
            'failed_criteria':measured.get('failed_criteria',[]),
            'error':receipt.get('error') or process_error,
            'profile_restored':receipt.get('profile_restored'),
            'after':receipt.get('after')},
        'capture':{
            'status':'captured' if snapshot else 'unavailable',
            'error':receipt.get('multiview_error'),
            'stationary':views.get('stationary'),
            'snapshot':snapshot,
            'cameras':[{k:f.get(k) for k in ('camera','frame_unix_s','raw','url')}
                       for f in views.get('frames',[])]},
        'next':'needs_actual_image_review' if snapshot else 'needs_capture_or_failure_review',
        'bottle_rotation_verified':False}


def build_command(config, state, angle, review, output, maximum_direction=None):
    if (angle is None) == (maximum_direction is None):
        raise ValueError('Choose angle or maximum direction')
    if maximum_direction is not None and (type(maximum_direction) is not int or maximum_direction not in (-1, 1)):
        raise ValueError('Maximum direction must be -1 or 1')
    required=('hub_root','precision_policy','pointing_tolerance_deg','pointing_review',
              'planning_margin_m','margin_review')
    for key in required:
        if key not in config:raise ValueError('Session policy missing '+key)
    args=[sys.executable,str(Path(__file__).with_name('turn_supported_cap.py')),
          '--hub-root',config['hub_root'],'--grasp',state['grasp'],
          '--views',state['views'],'--review',str(review),'--output',str(output),
          '--bind-reviewed-interpretation',
          '--execute-authorized-trial']
    args += ['--angle-deg', str(angle)] if angle is not None else ['--maximum-direction', str(maximum_direction)]
    for key in ('precision_policy','pointing_tolerance_deg','pointing_review',
                'planning_margin_m','margin_review','closure_settle_tolerance_rad',
                'closure_settle_review','max_angle_deg','range_review',
                'segment_duration_s','endpoint_tolerance_deg','endpoint_review','max_corrections'):
        if key in config:args += ['--'+key.replace('_','-'),str(config[key])]
    for key in ('previous_turn','attachment_motion'):
        if state.get(key):args+=['--'+key.replace('_','-'),state[key]]
    for label in state.get('contact_labels',[]):args+=['--contact-label',label]
    return args


def capture_current(config, state, output):
    """Return a read-only snapshot even if the adapter refused before dispatch."""
    sys.path.insert(0,config['hub_root'])
    from hub.multiview import snapshot_all
    grasp=read(state['grasp'])
    return snapshot_all(arm=grasp['arm'],cameras=grasp['review_cameras'],output=output)


def turn(session, *, angle_deg=None, maximum_direction=None, review, output=None, grasp=None, views=None,
         previous_turn=None, attachment_motion=None, contact_labels=None):
    """Execute once and return rotation verdict, measurements, and all image links."""
    session=Path(session)
    with session_lock(session):
        data=read(session)
        if data.get('inflight'):raise RuntimeError('Previous dispatch unresolved; inspect its receipt before recovery')
        credit_reviewed(data, read(review))
        state=dict(data['state'])
        if grasp:
            state={'grasp':str(grasp),
                   'views':read(grasp)['postclose_views']['snapshot']['source']}
        if views:state['views']=str(views)
        if contact_labels is not None:
            if not all(isinstance(v,str) and v.strip() for v in contact_labels):
                raise ValueError('Explicit reviewed label names required')
            state['contact_labels']=list(dict.fromkeys(contact_labels))
        if previous_turn and attachment_motion:raise ValueError('One immediate attachment reference only')
        if previous_turn:
            state.pop('attachment_motion',None);state['previous_turn']=str(previous_turn)
        if attachment_motion:
            state.pop('previous_turn',None);state['attachment_motion']=str(attachment_motion)
        if read(review).get('views')!=state['views']:
            raise ValueError('Review must identify the exact current session views')
        output=Path(output) if output else session.parent/f'turn-{time.time_ns()}'
        if output.exists():raise FileExistsError(output)
        command=build_command(data['config'],state,angle_deg,review,output,maximum_direction)
        output.parent.mkdir(parents=True,exist_ok=True)
        log=output.parent/(output.name+'.log')
        with log.open('x') as stream:
            # Reserve the log before recording dispatch intent: a filename
            # collision cannot have launched the adapter or moved the robot.
            data['inflight']={'output':str(output),'started_s':time.time()}
            save(session,data)
            # Unexpected interruption retains inflight; never redispatch.
            process=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT)
        receipt_path=output/'report.json'
        receipt=read(receipt_path) if receipt_path.exists() else {}
        process_error=None
        if process.returncode:
            lines=log.read_text().strip().splitlines()
            process_error=lines[-1] if lines else f'Adapter exit{process.returncode}; inspect {log}'
        if not receipt:
            receipt=dict(requested_angle_deg=angle_deg,views=state['views'],
                         motion_attempted=False,error=process_error)
        if not receipt.get('multiview',{}).get('snapshot'):
            try:
                receipt['multiview']=capture_current(data['config'],state,output/'fallback-views')
                receipt.pop('multiview_error',None)
            except Exception as exc:
                receipt['multiview_error']=str(exc)
        result=summarize(receipt,receipt_path,
                         process_error)
        result['log']=str(log)
        result['session']=str(session)
        if receipt.get('profile_restored') is False:
            result['next']='requires_profile_recovery_review'
            save(output/'combined-result.json',result)
            return result
        captured=result['capture']['snapshot']
        if captured:
            state['views']=captured['source']
            if receipt_path.exists() and receipt.get('profile_restored'):
                state['previous_turn']=str(receipt_path)
                state.pop('attachment_motion',None)
        data['state']=state
        data.pop('inflight',None)
        result_with_journey(data, result)
        data['last_result']=result
        save(session,data)
        if output.exists():save(output/'combined-result.json',result)
        return result


def observe(session, *, output=None):
    """Capture current views for actual review; never moves or grants approval."""
    session=Path(session)
    with session_lock(session):
        data=read(session)
        if data.get('inflight'):raise RuntimeError('Dispatch unresolved; do not replace its reviewed state')
        output=Path(output) if output else session.parent/f'views-{time.time_ns()}'
        if output.exists():raise FileExistsError(output)
        result=capture_current(data['config'],data['state'],output)
        data['state']['views']=result['snapshot']['source']
        save(session,data)
        return {'next':'needs_actual_image_review','hardware_motion':False,
                'session':str(session),'views':data['state']['views'],
                'capture':result}


def record_reviewed(session, review):
    """Finish visual bookkeeping, including a final stroke, without motion."""
    session = Path(session)
    with session_lock(session):
        data = read(session)
        if data.get('inflight'):
            raise RuntimeError('Dispatch unresolved; inspect its receipt first')
        credit_reviewed(data, read(review))
        accounting = {}
        result_with_journey(data, accounting)
        result = dict(data.get('last_result', {}), **accounting,
                      hardware_motion=False, action='record_visual_review')
        result['visual_review_recorded'] = True
        result['next'] = 'reviewed_turn_requires_next_action'
        data['last_result'] = result
        save(session, data)
        return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',type=Path,required=True)
    p.add_argument('--output',type=Path)
    p.add_argument('--observe',action='store_true')
    p.add_argument('--record-reviewed',action='store_true')
    goal=p.add_mutually_exclusive_group()
    goal.add_argument('--angle-deg',type=float)
    goal.add_argument('--maximum-direction',type=int,choices=(-1,1))
    p.add_argument('--contact-label',action='append')
    for k in ('review','grasp','views','previous-turn','attachment-motion'):
        p.add_argument('--'+k,type=Path)
    a=p.parse_args()
    if a.record_reviewed:
        if (not a.review or a.observe or a.angle_deg is not None or a.maximum_direction is not None or a.grasp or a.views
                or a.previous_turn or a.attachment_motion or a.contact_label or a.output):
            p.error('Record reviewed requires only session and actual review; no motion arguments')
        result = record_reviewed(a.session, a.review)
    elif a.observe:
        if any(getattr(a,k) is not None for k in ('angle_deg','maximum_direction','review','grasp','views','previous_turn','attachment_motion','contact_label')):
            p.error('Observation is read-only; no turn arguments')
        result=observe(a.session,output=a.output)
    else:
        if (a.angle_deg is None and a.maximum_direction is None) or not a.review:p.error('Angle or maximum direction and actual image review required')
        result=turn(a.session,angle_deg=a.angle_deg,maximum_direction=a.maximum_direction,review=a.review,output=a.output,
                    grasp=a.grasp,views=a.views,previous_turn=a.previous_turn,
                    attachment_motion=a.attachment_motion,contact_labels=a.contact_label)
    print(json.dumps(result))


if __name__=='__main__':main()
