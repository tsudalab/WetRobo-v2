"""Finish a reviewed empty retreat and prepare the next grasp; 2026-10-22.

Own the cycle-to-preparation receipt handoff and retain all child decisions,
timings and image links. Actual image reviews stay at their existing boundaries.
Uncertain physical dispatches are never automatically replayed.
"""
import argparse
from pathlib import Path
import json
import time
import grasp_turn_cycle as grasp
import find_and_prepare_grasp as finder

read,save=grasp.read,grasp.save


def advance(run, *, session=None, cycle_run=None, preparation_run=None,
            reset_angle_deg=None, empty_review=None, mask_review=None, observe=False):
    run=Path(run);run.mkdir(parents=True,exist_ok=True);path=run/'report.json'
    with grasp.cycle.turning.session_lock(path):
        if path.exists():
            data=read(path)
            if any(v is not None for v in (session,cycle_run,preparation_run,reset_angle_deg)):
                raise ValueError('Resume with fresh stage reviews only')
        else:
            if not session or not cycle_run:raise ValueError('Session and previous cycle required')
            policy=read(session)
            for key in ('regrasp_config','reference'):
                if not policy.get(key):raise ValueError('Session missing '+key)
            data=dict(status='finish_cycle',stages={},config=dict(session=str(session),cycle_run=str(cycle_run),
                preparation_run=str(preparation_run or run/'next'),reset_angle_deg=reset_angle_deg))
            save(path,data)
        if data.get('inflight'):raise RuntimeError('Unresolved child dispatch; inspect child receipts, never replay')
        c=data['config'];policy=read(c['session'])
        def dispatch(stage,action):
            data['inflight']=stage;save(path,data);tick=time.monotonic()
            result=action();data['stages'][stage]=dict(result=result,elapsed_s=time.monotonic()-tick)
            data.pop('inflight');save(path,data);return result
        if data['status']=='finish_cycle':
            if mask_review is not None and empty_review is not None:
                raise ValueError('Future mask evidence cannot accompany a new empty move')
            result=dispatch('cycle',lambda:grasp.advance(c['cycle_run'],empty_review=empty_review,observe=observe))
            data['snapshot']=result.get('snapshot')
            if result['status']!='needs_final_image_review' or observe:
                save(path,data);return data
            child=result['stages']['cycle']['result']['stages']
            if not child.get('release') or not child.get('empty_move'):
                raise RuntimeError('Completed supported release and empty move required')
            source=child['source']['result']['receipt'];release=child['release']['result']['receipt']
            existing=Path(c['preparation_run'])/'report.json'
            if existing.exists():
                known=read(existing)['config']
                expected=dict(config=policy['regrasp_config'],turn_receipt=source,release=release,reference=policy['reference'])
                if any(Path(known[k]).resolve()!=Path(v).resolve() for k,v in expected.items()):
                    raise ValueError('Existing preparation belongs to another cycle/policy')
                if c['reset_angle_deg'] is not None and known.get('reset_angle_deg') != c['reset_angle_deg']:
                    raise ValueError('Existing preparation uses a different reset angle')
            c.update(turn_receipt=source,release=release);data['status']='prepare_next';save(path,data)
        if data['status']=='prepare_next':
            if empty_review is not None and 'find' in data['stages']:
                raise ValueError('Empty stage already completed')
            existing=(Path(c['preparation_run'])/'report.json').exists()
            kwargs=dict(review=mask_review,refresh=observe) if existing else dict(
                config=policy['regrasp_config'],turn_receipt=c['turn_receipt'],release=c['release'],
                reference=policy['reference'],reset_angle_deg=c['reset_angle_deg'],review=mask_review)
            result=dispatch('find',lambda:finder.advance(c['preparation_run'],**kwargs))
            data['snapshot']=result.get('snapshot')
            data['status']='prepare_next' if result['status']=='needs_mask_review' else result['status']
            data['next_requirement']=result['status'];save(path,data)
        return data


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True)
    for key in ('session','cycle-run','preparation-run','empty-review','mask-review'):p.add_argument('--'+key)
    p.add_argument('--reset-angle-deg',type=float);p.add_argument('--observe',action='store_true')
    print(json.dumps(advance(**vars(p.parse_args()))))
