"""Close a reviewed top grasp and advance the supported turn cycle,2026-10-22.

One durable API owns receipt/image handoffs. Actual postclose visual review is
required before turning; a reviewer callback or a later resume supplies it.
Interrupted physical calls retain intent and cannot be replayed automatically.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import time
import json
import math
import supported_turn_cycle as cycle

read, save = cycle.read, cycle.save


def prepare_grasp(config,output):
    """Reuse actual approach images for independent pointing/contact review."""
    script=Path(__file__).resolve().parents[2]/'skills/grasp-from-above/scripts/grasp_from_above.py'
    args=[sys.executable,str(script),'--hub-root',config['hub_root'],'--arm',config['arm'],
        '--camera',config['camera'],'--run',config['grasp_run'],'review-current-pose',
        '--current-views',config['current_views'],'--scene-review',config['scene_review'],
        '--pointing-tolerance-deg',str(config['pointing_tolerance_deg']),
        '--pointing-review',config['pointing_review']]
    for label in config['grasp_contact_labels']:args+=['--contact-label',label]
    with (output/(Path(config['grasp_run']).name+'-prepare.log')).open('x') as log:
        p=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT)
    path=Path(config['grasp_run'])/'receipt.json'
    result=read(path) if path.exists() else {}
    return dict(returncode=p.returncode,receipt=str(path),result=result,snapshot=result.get('snapshot'))


def close_grasp(grasp_run, contact_review, hub_root, output):
    receipt = read(Path(grasp_run)/'receipt.json')
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skills/grasp-from-above/scripts'))
    from grasp_from_above import TopGrasp
    session=TopGrasp(hub_root=hub_root,arm=receipt['arm'],camera=receipt['camera'],run=grasp_run)
    result=session.close_with_evidence(read(contact_review),bind_reviewed=True,capture_after=True)
    return dict(returncode=0,receipt=str(Path(grasp_run)/'receipt.json'),
                result=result,snapshot=result.get('postclose_views',{}).get('snapshot'))


def close_and_prepare_recovery(run, *, config, grasp_run=None, contact_review=None,
                               recovery_review=None, depth_m=None, retreat_m=None,
                               lateral_delta=(0,0,0), empty_margin=.02, observe=False,toward_camera_m=0.):
    """Close once; measured empty closure returns recovery evidence in the same call.

    Recovery motion needs its actual post-close image review. No automatic reclose
    or turn occurs, and unknown/interrupted closure never enters empty recovery.
    """
    if not 0<empty_margin<=.02:raise ValueError('Empty margin must be in (0,.02]')
    run=Path(run);run.mkdir(parents=True,exist_ok=True);path=run/'report.json'
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skills/supported-cap-loop/scripts'))
    from recover_empty_close import recover
    with cycle.turning.session_lock(path):
        if path.exists():
            d=read(path)
            if str(config)!=d['config']:
                raise ValueError('Recovery config must match the original composition')
            if observe and not d.get('inflight'):
                if d['status']!='needs_recovery_review':raise ValueError('Only pending recovery capture may refresh')
                r=recover(config,d['recovery_run'])
                d['stages']['recovery']=r;d['snapshot']=r['evidence']['snapshot'];save(path,d);return d
            if d.get('inflight') or recovery_review is None:return d
            if d['status']!='needs_recovery_review' or str(config)!=d['config']:
                raise ValueError('Only reviewed recovery may resume this composition')
            d['inflight']='recovery';save(path,d)
            r=recover(config,d['recovery_run'],depth_m,recovery_review,retreat_m,lateral_delta,toward_camera_m)
            d['stages']['recovery']=r;d.update(status=r['status'],snapshot=r.get('after_views',{}).get('snapshot'))
            d.pop('inflight');save(path,d);return d
        if grasp_run is None or contact_review is None:raise ValueError('Grasp attempt and actual contact review required')
        c=read(config);g=read(Path(grasp_run)/'receipt.json')
        if g['arm']!=c['arm'] or g['camera']!=c['camera']:raise ValueError('Grasp/config context mismatch')
        d=dict(status='closing',inflight='close',config=str(config),grasp_run=str(grasp_run),
               recovery_run=str(run/'empty-recovery'),stages={},started_s=time.time())
        save(path,d)
        r=close_grasp(grasp_run,contact_review,c['hub_root'],run)
        d['stages']['close']=r;d['snapshot']=r.get('snapshot');d.pop('inflight')
        child=r['result'];native=child.get('close',{});gap=native.get('after',{}).get('gripper_ratio')
        empty=native.get('empty_closed_ratio')
        d['numbers']=dict(measured_ratio=gap,empty_closed_ratio=empty,empty_margin=empty_margin)
        if child.get('status')=='closed_unverified' and gap is not None and empty is not None and gap<=empty+empty_margin:
            d.update(status='preparing_empty_recovery',inflight='capture');save(path,d)
            recovery=recover(config,d['recovery_run'])
            d['stages']['recovery']=recovery
            d.update(status='needs_recovery_review',snapshot=recovery['evidence']['snapshot']);d.pop('inflight')
        else:d['status']='needs_turn_review' if child.get('status')=='closed_unverified' and gap is not None and empty is not None and gap>empty+empty_margin else 'closure_requires_review'
        save(path,d);return d


def advance(run, *, session=None, grasp_run=None, contact_review=None,
            turn_review=None, maximum_direction=None, angle_deg=None,
            distance_m=None, toward_down_deg=None, release_review=None,
            empty_review=None, reviewer=None, continue_turn=False, observe=False,recover_preflight=False,
            current_views=None,scene_review=None,pointing_tolerance_deg=None,pointing_review=None,retry_preparation=False):
    """Return closure and cycle verdicts, timings, measurements and image links."""
    run=Path(run);run.mkdir(parents=True,exist_ok=True);path=run/'report.json'
    with cycle.turning.session_lock(path):
        if path.exists():
            data=read(path)
            if any(x is not None for x in (session,grasp_run,distance_m,toward_down_deg,
                    current_views,pointing_tolerance_deg,pointing_review)) or (
                    not retry_preparation and (contact_review is not None or scene_review is not None)) or (
                    not continue_turn and (maximum_direction is not None or angle_deg is not None)):
                raise ValueError('Resume with only fresh stage reviews')
        else:
            if not session or not contact_review or (grasp_run is None)==(current_views is None):
                raise ValueError('New cycle requires session, contact review and either grasp run or current views')
            common=read(session);turn=read(common['turn_session'])
            vertical=read(common['vertical_session'])['config']
            if current_views:
                if not scene_review or not scene_review.strip():raise ValueError('Actual scene review required')
                grasp_run=run/'grasp'
                grasp=dict(arm=vertical['arm'],camera=vertical['camera'])
            else:grasp=read(Path(grasp_run)/'receipt.json')
            if (grasp['arm'] != vertical['arm'] or
                    Path(vertical['hub_root']).resolve()!=Path(turn['config']['hub_root']).resolve()):
                raise ValueError('Grasp and cycle must use the same arm and hub')
            if maximum_direction is not None and angle_deg is not None:
                raise ValueError('Choose maximum direction or angle')
            if maximum_direction is None and angle_deg is None:
                maximum_direction=common.get('maximum_direction',1)
            if maximum_direction is not None and maximum_direction not in (-1,1):
                raise ValueError('Direction must be signed one')
            if angle_deg is not None and (not math.isfinite(angle_deg) or
                    not 0<abs(angle_deg)<=turn['config'].get('max_angle_deg',60)):
                raise ValueError('Finite nonzero angle within configured trial ceiling required')
            move_distance=distance_m if distance_m is not None else common.get('distance_m',.04)
            move_pointing=toward_down_deg if toward_down_deg is not None else common.get('toward_down_deg',0)
            cycle.validate_move(dict(hub_root=turn['config']['hub_root'],arm=grasp['arm'],camera=grasp['camera'],
                motion_phase='empty_free',distance_m=move_distance,toward_down_deg=move_pointing,yaw_deg=0,
                lateral_delta=vertical.get('lateral_delta',[0,0,0]),planning_margin_m=vertical.get('planning_margin_m',.02),
                scene_review='Configuration validation before closure; actual empty review required later'))
            data=dict(status='prepare' if current_views else 'close',started_s=time.time(),stages={},config=dict(
                session=str(session),grasp_run=str(grasp_run),contact_review=str(contact_review),
                hub_root=turn['config']['hub_root'],maximum_direction=maximum_direction,
                angle_deg=angle_deg,distance_m=move_distance,
                toward_down_deg=move_pointing,
                contact_labels=common.get('contact_labels'),arm=grasp['arm'],camera=grasp['camera'],
                current_views=str(current_views) if current_views else None,scene_review=scene_review,
                pointing_tolerance_deg=pointing_tolerance_deg if pointing_tolerance_deg is not None else turn['config'].get('pointing_tolerance_deg',2),
                pointing_review=pointing_review if pointing_review is not None else turn['config'].get('pointing_review',''),
                grasp_contact_labels=common.get('grasp_contact_labels',[])))
            save(path,data)
        if recover_preflight and data.get('inflight')=='cycle':
            child_path=Path(data['config'].get('cycle_run',run/'cycle'))/'cycle.json'
            with cycle.turning.session_lock(child_path):
                child=read(child_path)
                if child.get('inflight') or child!=data['stages']['cycle']['result']:
                    raise RuntimeError('Child changed or dispatched; physical recovery review required')
                data.pop('inflight');data.setdefault('recoveries',[]).append(dict(
                    time_s=time.time(),reason='Child receipt identical to pre-call state; no child dispatch intent or physical stage occurred'))
                save(path,data)
        if data.get('inflight'):
            raise RuntimeError('Physical outcome unresolved; inspect child receipt, never replay')
        c=data['config']
        if retry_preparation:
            if (data['status']!='pose_requires_review' or 'close' in data['stages'] or
                    not c.get('current_views') or not contact_review or not scene_review or
                    not data.get('observations') or observe or continue_turn):
                raise ValueError('Only an undispatched pose preparation can retry after fresh observation and contact review')
            child=read(Path(c['grasp_run'])/'receipt.json')
            actual=read(contact_review)
            if (child.get('hardware_motion') is not False or 'close' in child or
                    actual.get('source_views')!=data['snapshot']['source']):
                raise RuntimeError('Preparation outcome or fresh review not established; no retry')
            data.setdefault('previous_preparations',[]).append(data['stages']['prepare'])
            c.update(grasp_run=str(run/('grasp-retry-'+str(len(data['previous_preparations'])))),
                     contact_review=str(contact_review),scene_review=scene_review,
                     current_views=data['snapshot']['source'])
            data['status']='prepare';save(path,data)
        if observe:
            if continue_turn or turn_review is not None or release_review is not None or empty_review is not None:
                raise ValueError('Observe returns actual evidence before any further action')
            common=read(c['session'])
            if data['status'] in ('needs_support_review','needs_empty_review'):
                child=cycle.advance(c.get('cycle_run',run/'cycle'),refresh=True)
                data['stages']['cycle']['result']=child
                stage='support' if data['status']=='needs_support_review' else 'empty'
                result=child['review_evidence'][stage]
            else:
                result=cycle.turning.observe(common['turn_session'],output=run/('observe-'+str(time.time_ns())))
            data['snapshot']=cycle.snapshot(result);data.setdefault('observations',[]).append(result)
            save(path,data);return data
        if continue_turn:
            if data['status']!='needs_support_review' or turn_review is None or (angle_deg is None)==(maximum_direction is None):
                raise ValueError('Continuation requires unchanged attached stage, actual review and explicit next goal')
            child=data['stages']['cycle']['result']
            rotation=child['stages']['source']['result']['rotation']
            if 'release' in child['stages'] or (rotation['attempted'] and rotation.get('profile_restored') is not True):
                raise RuntimeError('Unresolved turn or released grasp cannot continue')
            if angle_deg is not None and (not math.isfinite(angle_deg) or not 0<abs(angle_deg)<=60):
                raise ValueError('Continuation angle must be finite and at most60degrees')
            if maximum_direction is not None and maximum_direction not in (-1,1):
                raise ValueError('Direction must be signed one')
            data.setdefault('previous_cycles',[]).append(data['stages']['cycle'])
            common=read(c['session']);turn_state=read(common['turn_session'])
            c['contact_labels']=common.get('contact_labels',c.get('contact_labels'))
            current_views=turn_state.get('state',{}).get('views')
            if current_views:
                data['snapshot']=read(current_views)['snapshot']
            c.update(angle_deg=angle_deg,maximum_direction=maximum_direction,
                cycle_run=str(run/('cycle-'+str(len(data['previous_cycles'])+1))),continuation=True)
            data['status']='needs_turn_review';save(path,data)
        def dispatch(stage, fn):
            data['inflight']=stage;save(path,data);start=time.monotonic()
            result=fn();data['stages'][stage]=dict(elapsed_s=time.monotonic()-start,result=result)
            save(path,data);return result
        def finish(status):
            data['status']=status;data.pop('inflight',None)
            data['elapsed_s']=time.time()-data['started_s'];save(path,data)
        if data['status']=='prepare':
            result=dispatch('prepare',lambda:prepare_grasp(c,run));data['snapshot']=result.get('snapshot')
            finish('close' if result['returncode']==0 and result['result'].get('pointing',{}).get('passed') is True
                   else 'pose_requires_review')
        if data['status']=='close':
            result=dispatch('close',lambda:close_grasp(c['grasp_run'],c['contact_review'],c['hub_root'],run))
            data['snapshot']=result.get('snapshot')
            finish('needs_turn_review' if result['returncode']==0 and
                   result['result'].get('status')=='closed_unverified' and result.get('snapshot')
                   else 'closure_requires_review')
        if data['status']=='needs_turn_review':
            evidence=dict(snapshot=data['snapshot'],receipt=data['stages']['close']['result']['receipt'])
            review=read(turn_review) if isinstance(turn_review,(str,Path)) else turn_review
            if review is None and reviewer:review=reviewer('turn',evidence)
            if review is None:return data
            if review.get('views') != evidence['snapshot']['source']:
                raise ValueError('Turn review must identify the returned postclose views')
            review_path=run/'turn-review.json';save(review_path,review)
            result=dispatch('cycle',lambda:cycle.advance(c.get('cycle_run',run/'cycle'),session=c['session'],
                grasp=None if c.get('continuation') else evidence['receipt'],views=evidence['snapshot']['source'],turn_review=review_path,
                maximum_direction=c['maximum_direction'],angle_deg=c['angle_deg'],
                distance_m=c['distance_m'],toward_down_deg=c['toward_down_deg'],
                contact_labels=c['contact_labels'],release_review=release_review,
                empty_review=empty_review,reviewer=reviewer))
            data['snapshot']=cycle.snapshot(result.get('stages',{}).get('source',{}).get('result',{}))
            finish(result['status'])
        elif data['status'] in ('needs_support_review','needs_empty_review'):
            if release_review is not None or empty_review is not None or reviewer:
                result=dispatch('cycle',lambda:cycle.advance(c.get('cycle_run',run/'cycle'),release_review=release_review,
                    empty_review=empty_review,reviewer=reviewer))
                last=result.get('stages',{}).get('empty_move') or result.get('stages',{}).get('release') or {}
                data['snapshot']=cycle.snapshot(last.get('result',{}));finish(result['status'])
        return data


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True)
    for key in ('session','grasp-run','contact-review','turn-review','release-review','empty-review',
                'current-views','scene-review','pointing-review'):
        p.add_argument('--'+key)
    g=p.add_mutually_exclusive_group();g.add_argument('--maximum-direction',type=int,choices=(-1,1));g.add_argument('--angle-deg',type=float)
    p.add_argument('--distance-m',type=float);p.add_argument('--toward-down-deg',type=float)
    p.add_argument('--continue-turn',action='store_true',help='Explicit reviewed continuation without repeating closure; supply next angle/direction')
    p.add_argument('--observe',action='store_true',help='Refresh actual all-camera views without motion')
    p.add_argument('--recover-preflight',action='store_true',help='Clear parent intent only when child receipt is identical and has no dispatch intent')
    p.add_argument('--pointing-tolerance-deg',type=float)
    p.add_argument('--retry-preparation',action='store_true',help='Retry a proved motion-free preparation with newly observed actual contact review')
    p.add_argument('--empty-recovery-config');p.add_argument('--recovery-review')
    p.add_argument('--depth-m',type=float);p.add_argument('--retreat-m',type=float)
    p.add_argument('--lateral-delta',nargs=3,type=float,default=[0,0,0])
    p.add_argument('--toward-camera-m',type=float,default=0.)
    options=vars(p.parse_args());config=options.pop('empty_recovery_config')
    if config:
        keys=('run','grasp_run','contact_review','recovery_review','depth_m','retreat_m','lateral_delta','observe','toward_camera_m')
        result=close_and_prepare_recovery(config=config,**{k:options[k] for k in keys})
    else:
        for key in ('recovery_review','depth_m','retreat_m','lateral_delta','toward_camera_m'):options.pop(key)
        result=advance(**options)
    print(json.dumps(result))
