"""Repeat a measured supported-cap interval without rediscovering its pose.

Created 2026-10-22. Offline orchestration tests are not hardware qualification.
Backend operations retain native guards. Visual judgments are supplied, never
manufactured. Endpoint-only review requires successful observed replay evidence.
"""
from __future__ import annotations
import argparse
import copy
import fcntl
import hashlib
import json
import math
from pathlib import Path
import time
import uuid


def read(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n');tmp.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()


def distance(a,b):
    return math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))


def qualify(reports, *, now=None, minimum_replays=3, valid_for_s=3600):
    """Derive eligibility from complete observed runs, never from a success flag.

    Three replays/one hour are conservative starting policies, not measured
    reliability guarantees. Every record remains referenced and hash-bound.
    """
    now=time.time() if now is None else now
    if minimum_replays<3 or not 0<valid_for_s<=86400:
        raise ValueError('At least3 observed replays and at most24h validity')
    paths=[str(Path(p).resolve()) for p in reports]
    if len(set(paths))!=len(paths) or len(paths)<minimum_replays:
        raise ValueError('Distinct complete replay reports required')
    runs=[read(p) for p in paths];base=runs[0]
    identities=[r.get('run_id') for r in runs]
    if not all(identities) or len(set(identities))!=len(runs):
        raise ValueError('Distinct physical runs required; copied reports are not replays')
    for r in runs:
        if (r['status']!='complete' or r['mode']!='observed' or r.get('fault') or r.get('inflight') or r.get('repairs') or r.get('empty_reset_batch') or r.get('stable_cycle_batch')
                or r['cycles']<1 or r['setup']['hardware'] is not True
                or r['binding']!=base['binding'] or r['policy']!=base['policy']
                or not 0<=now-r['finished_s']<valid_for_s):
            raise ValueError('Only recent, matching, fault-free physical observed replays qualify')
        events=r['events'];reviews=r['reviews']
        numbers=[r['started_s'],r['finished_s'],r['requested_deg'],r['achieved_deg'],
                 *(e['result'].get('achieved_angle_deg',0) for e in events)]
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in numbers):
            raise ValueError('Finite measured angle/time evidence required')
        if not r['started_s']<=r['finished_s'] or r['requested_deg']<=0:
            raise ValueError('Invalid run interval or requested angle')
        if len(reviews)!=len(events)+1 or [v['event_index'] for v in reviews]!=list(range(len(events)+1)):
            raise ValueError('Actual start and every-stage image reviews required')
        boundaries=['start']+[e['action'] for e in events[:-1]]+['final']
        for v,boundary in zip(reviews,boundaries):
            if v.get('boundary')!=boundary:
                raise ValueError('Image review belongs to another stage')
            validate_review(v,v.get('observation',{}),boundary,'observed',v.get('reviewed_s',float('nan')))
        for e in events:
            if e.get('fault') or not e['result'].get('ok') or e['result'].get('hardware_motion') is not True:
                raise ValueError('Every physical stage must have a successful receipt')
        if not any(e['action']=='close' for e in events):raise ValueError('A full regrasp loop was not exercised')
        expected=['turn','release','lift','rewind','lower','close']*r['cycles']+['turn','release','lift']
        if [e['action'] for e in events]!=expected:
            raise ValueError('Missing or reordered physical cycle stages')
        measured=sum(e['result']['achieved_angle_deg']*r['policy']['direction'] for e in events if e['action']=='turn')
        if abs(measured-r['achieved_deg'])>1e-9 or abs(measured-r['requested_deg'])>r['policy']['angle_tolerance_deg']:
            raise ValueError('Measured angle ledger does not reach the requested goal')
        if distance(r['setup']['anchor_m'],base['setup']['anchor_m'])>r['policy']['position_tolerance_m']:
            raise ValueError('Replay anchor changed')
        if (any(abs(r['setup'][key]-base['setup'][key])>r['policy']['angle_tolerance_deg'] for key in ('initial_roll_deg','roll_start_deg','roll_end_deg'))
                or distance(r['setup']['axis'],base['setup']['axis'])>2*math.sin(math.radians(r['policy']['axis_tolerance_deg'])/2)
                or abs(r['setup']['closed_ratio']-base['setup']['closed_ratio'])>r['policy']['aperture_tolerance']):
            raise ValueError('Replay rotation/contact envelope changed')
    return dict(reports=[dict(path=p,sha256=digest(r)) for p,r in zip(paths,runs)],
        binding=base['binding'],policy=base['policy'],setup=base['setup'],
        max_cycles=min(r['cycles'] for r in runs),
        max_total_deg=min(r['requested_deg'] for r in runs),
        expires_s=min(r['finished_s'] for r in runs)+valid_for_s,
        minimum_replays=minimum_replays,valid_for_s=valid_for_s,
        limitation='Observed repeatability under the same reviewed scene, not independent slip detection')


GROUPS={'turn':{'turn'},'release_lift':{'release','lift'},'rewind':{'rewind'},'regrasp':{'lower','close'}}


def validate_review(actual,ev,boundary,mode,now):
    """Validate the actual observation contract both online and in replay evidence."""
    attached=boundary in ('start','turn','close')
    required=('accepted','bottle_supported','both_pads_on_cap' if attached else 'empty_gripper')
    if ev.get('path_check_enabled', True):required+=('sweep_clear',)
    if mode=='endpoints' and boundary=='start':required+=('scene_unchanged',)
    if (not ev.get('cameras') or not math.isfinite(now)
            or actual.get('snapshot')!=ev.get('snapshot',{}).get('source')
            or set(actual.get('reviewed_cameras',[]))!=set(ev['cameras'])
            or not all(actual.get(k) is True for k in required)
            or not str(actual.get('evidence','')).strip()
            or not 0<=now-ev.get('captured_s',float('nan'))<120):
        raise ValueError('Fresh actual all-camera review for this boundary required')
    masks=ev.get('self_masks',[])
    if masks and (set(actual.get('reviewed_self_masks',[]))!={v['name'] for v in masks}
                  or any(v['found'] is not True for v in masks)):
        raise ValueError('Inspect every initial robot-part mask; labels alone are not evidence')


class CapLoop:
    """Durable one-call loop; returns a pending review or a combined final receipt."""
    def __init__(self, backend, run):
        self.backend=backend;self.run=Path(run);self.path=self.run/'report.json'
        self.run.mkdir(parents=True,exist_ok=True)

    def start(self, total_deg, *, mode='observed', qualification=None):
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            return self._start(total_deg,mode=mode,qualification=qualification)

    def _start(self,total_deg,*,mode,qualification):
        if self.path.exists():raise ValueError('Run already exists; resume it instead')
        if not math.isfinite(total_deg) or total_deg<=0 or mode not in ('observed','endpoints'):
            raise ValueError('Positive finite angle and observed/endpoints mode required')
        setup=self.backend.setup();policy=self.backend.policy
        binding=self.backend.binding()
        cycle_budget=policy['max_cycles'];qualification_sha=None
        if mode=='endpoints':
            if not qualification:raise ValueError('Observed stability evidence required')
            q=read(qualification)
            current=qualify([v['path'] for v in q['reports']],minimum_replays=q['minimum_replays'],valid_for_s=q['valid_for_s'])
            if q!=current or q['binding']!=binding or q['policy']!=policy:
                raise ValueError('Qualification changed or belongs to another configuration')
            if (total_deg>q['max_total_deg']
                    or distance(setup['anchor_m'],q['setup']['anchor_m'])>policy['position_tolerance_m']
                    or distance(setup['axis'],q['setup']['axis'])>2*math.sin(math.radians(policy['axis_tolerance_deg'])/2)
                    or abs(setup['closed_ratio']-q['setup']['closed_ratio'])>policy['aperture_tolerance']
                    or abs(setup['roll_start_deg']-q['setup']['roll_start_deg'])>policy['angle_tolerance_deg']
                    or abs(setup['initial_roll_deg']-q['setup']['initial_roll_deg'])>policy['angle_tolerance_deg']
                    or abs(setup['roll_end_deg']-q['setup']['roll_end_deg'])>policy['angle_tolerance_deg']):
                raise ValueError('Requested envelope exceeds observed stable replays')
            cycle_budget=min(cycle_budget,q['max_cycles']);qualification_sha=digest(q)
        data=dict(run_id=uuid.uuid4().hex,status='running',phase='turn',requested_deg=total_deg,achieved_deg=0.,cycles=0,
            setup=setup,policy=copy.deepcopy(policy),binding=binding,mode=mode,
            qualification=str(qualification) if qualification else None,events=[],reviews=[],
            qualification_sha=qualification_sha,cycle_budget=cycle_budget,
            started_s=time.time(),last_state=self.backend.state(),inflight='initial_capture')
        save(self.path,data)
        try:
            self._capture(data,'start');data.pop('inflight');save(self.path,data)
        except BaseException as exc:
            data['failure_receipt']=getattr(exc,'report',{})
            self._stop_at_boundary(data,f'{type(exc).__name__}: {exc}')
            if not isinstance(exc,Exception):raise
        return data

    def _capture(self,d,boundary,*,refresh=False):
        label=f'views-{len(d["events"])}'
        if refresh:label+=f'-refresh-{time.time_ns()}'
        evidence=self.backend.capture(self.run/f'{label}-{boundary}')
        self.backend.assert_unchanged(d['last_state'])
        d['pending']=dict(boundary=boundary,event_index=len(d['events']),evidence=evidence)
        d['last_state']=self.backend.state()
        d['status']='needs_review';save(self.path,d)

    def observe(self):
        """Refresh an aged pending image without motion, replay or pose rebasing."""
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            capture_only=(d['status']=='fault'
                and d.get('fault')=='RuntimeError: Complete stationary review capture unavailable'
                and not d.get('failure_receipt') and d.get('events')
                and d.get('inflight')==d['events'][-1]['action']
                and d['events'][-1]['result'].get('ok') is True)
            if capture_only:
                if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                    raise ValueError('Runtime context/policy changed')
                self.backend.assert_unchanged(d['last_state'])
                boundary='final' if d['phase']=='finish' else d['events'][-1]['action']
                self._capture(d,boundary,refresh=True)
                d.setdefault('capture_recoveries',[]).append(dict(time_s=time.time(),
                    event_index=len(d['events']),fault=d.pop('fault')))
                d.pop('inflight');d.pop('failure_receipt');save(self.path,d)
                return d
            if d.get('inflight') or d['status']!='needs_review' or not d.get('pending'):
                raise ValueError('Only a pending visual review can be refreshed')
            if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                raise ValueError('Runtime context/policy changed')
            self.backend.assert_unchanged(d['last_state'])
            self._capture(d,d['pending']['boundary'],refresh=True)
            return d

    def repair_empty_hover(self,*,max_deviation_deg,review):
        """Repair only a pre-dispatch lift-plan refusal, retaining measured progress."""
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            failure=d.get('failure_receipt',{})
            if (d['mode']!='observed' or d['status']!='fault' or d['phase']!='lift'
                    or d.get('inflight')!='lift' or failure.get('hardware_motion') is not False
                    or not failure.get('plan') or failure['plan'].get('valid') is not False
                    or not str(review).strip()):
                raise ValueError('Only an explicitly reviewed, undispatched lift-plan refusal can be repaired')
            if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                raise ValueError('Runtime context/policy changed')
            self.backend.assert_unchanged(d['last_state'])
            update=self.backend.plan_empty_hover(d['setup'],max_deviation_deg)
            d.setdefault('repairs',[]).append(dict(time_s=time.time(),review=review,
                fault=d['fault'],failure_receipt=failure,previous_setup=copy.deepcopy(d['setup']),
                updated_hover=update))
            d['setup'].update(update)
            d.pop('fault');d.pop('failure_receipt');d.pop('inflight')
            d['last_state']=self.backend.state()
            self._capture(d,'release',refresh=True)
            return d

    def enable_empty_reset_batch(self,review):
        """Batch proven empty reset stages; retain post-turn, pre-close and post-close views."""
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            if (d['mode']!='observed' or d['status']!='needs_review' or d['phase']!='release'
                    or d.get('inflight') or d['cycles']<1 or not str(review).strip()):
                raise ValueError('An observed completed regrasp and pending post-turn review are required')
            sequence=[e['action'] for e in d['events']]
            if sequence[-6:]!=['release','lift','rewind','lower','close','turn']:
                raise ValueError('Matching complete empty reset evidence required')
            if not all(e['result'].get('ok') and e['result'].get('hardware_motion') for e in d['events'][-6:]):
                raise ValueError('Every reference reset stage must have physically succeeded')
            if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                raise ValueError('Runtime context/policy changed')
            self.backend.assert_unchanged(d['last_state'])
            d['empty_reset_batch']=dict(review=review,enabled_s=time.time(),
                reference_event_indices=list(range(len(sequence)-6,len(sequence))),
                retained_boundaries=['turn','lower','close','final'])
            save(self.path,d);return d

    def enable_stable_cycle_batch(self,review):
        """Continue this unchanged run after three clean reviewed physical reset cycles.

        This is a bounded in-run continuation, not a transferable replay certificate.
        Every native guard and measured pose/aperture check remains active.
        """
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            if (d['mode']!='observed' or d['status']!='needs_review' or d['phase']!='release'
                    or d.get('inflight') or d.get('repairs') or d.get('pending',{}).get('boundary')!='turn' or d['cycles']<3
                    or d['setup'].get('hardware') is not True or not str(review).strip()):
                raise ValueError('Three clean physically reviewed cycles in this unchanged run required')
            tail=d['events'][-18:]
            if [e['action'] for e in tail]!=['release','lift','rewind','lower','close','turn']*3:
                raise ValueError('Three complete reset/turn sequences required')
            if any(e['result'].get('ok') is not True or e['result'].get('hardware_motion') is not True
                   or e['result'].get('interrupted') for e in tail):
                raise ValueError('Interrupted or unverified stages cannot establish stability')
            # Current post-turn evidence is consumed by advance(), before any dispatch.
            n=len(d['events']);reviews={v['event_index']:v for v in d['reviews']}
            for index in range(n-18,n):
                action=d['events'][index]['action'];boundary_index=index+1
                if action not in ('lower','close','turn') or boundary_index==n:continue
                v=reviews.get(boundary_index)
                if not v or v['boundary']!=action:raise ValueError('All actual contact and body reviews required')
                validate_review(v,v['observation'],action,'observed',v['reviewed_s'])
            if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                raise ValueError('Runtime context/policy changed')
            self.backend.assert_unchanged(d['last_state'])
            if time.time()-d['started_s']>1800:raise ValueError('Current stability evidence aged out')
            d['stable_cycle_batch']=dict(review=review,enabled_s=time.time(),expires_s=time.time()+900,
                reference_event_indices=list(range(n-18,n)),retained_boundaries=['final','exception'],
                limitation='Same-run repeatability only; no independent bottle slip measurement')
            save(self.path,d);return d

    def accept_seated_partial_turn(self,review):
        """Credit an explicitly image-reviewed aperture-seating interruption, then release.

        Never retries the interrupted stroke or changes a guard. Other faults
        remain latched. The partial event and original failure remain in history.
        """
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path);failure=d.get('failure_receipt',{})
            if (d['mode']!='observed' or d['status']!='fault' or d['phase']!='turn'
                    or d.get('inflight')!='turn' or failure.get('hardware_motion') is not True
                    or failure.get('error')!='Continuous roll gripper opening changed'):
                raise ValueError('Only a reviewed continuous aperture-seating interruption is supported')
            if self.backend.binding()!=d['binding']:
                raise ValueError('Runtime context changed')
            changed={k for k in self.backend.policy if self.backend.policy[k]!=d['policy'][k]}
            if changed and (changed!={'aperture_tolerance'} or
                    not d['policy']['aperture_tolerance']<self.backend.policy['aperture_tolerance']<=.03):
                raise ValueError('Only a reviewed aperture tolerance increase up to0.03 is allowed here')
            validate_review(review,d['exception_views'],'turn','observed',time.time())
            if review.get('body_followed') is not True or review.get('cap_seated_further') is not True:
                raise ValueError('Actual body following and retained deeper cap seating must be reviewed')
            state=self.backend.state();plan=failure['plan']
            if (max(abs(a-b) for a,b in zip(state['q_rad'],failure['final_q_rad']))>d['policy']['review_joint_tolerance_rad']
                    or not 0<=plan['gripper_ratio']-state['gripper_ratio']<=.05):
                raise ValueError('Expected stable pose and small narrowing, not opening or release')
            # Rebase width only for the reviewed supported release. Never widen
            # the loaded-turn envelope or reuse this width after the reset.
            release_setup=dict(d['setup'],closed_ratio=state['gripper_ratio'])
            self.backend.validate_state(state,release_setup,'release')
            angle=math.degrees(state['q_rad'][5]-plan['start_q_rad'][5])*plan['joint6_roll_sign']
            measured=angle*d['policy']['direction']
            if not 0<measured<=abs(failure['requested_angle_deg'])+d['policy']['angle_tolerance_deg']:
                raise ValueError('Finite positive partial progress within requested stroke required')
            d.setdefault('repairs',[]).append(dict(time_s=time.time(),kind='reviewed_partial_turn',
                fault=d['fault'],failure_receipt=copy.deepcopy(failure),actual_review=review,
                previous_policy=d['policy'],reviewed_policy=copy.deepcopy(self.backend.policy),
                observation=d['exception_views'],settled_achieved_angle_deg=angle))
            d['events'].append(dict(action='turn',elapsed_s=failure.get('timings_s',{}).get('total'),
                result=dict(ok=False,hardware_motion=True,interrupted=True,reviewed_body_followed=True,
                    achieved_angle_deg=angle,native=failure)))
            d['achieved_deg']+=measured
            d['policy']=copy.deepcopy(self.backend.policy)
            d['last_state']=state;d['phase']='release'
            d['reviewed_release_setup']=release_setup
            d.pop('fault');d.pop('failure_receipt');d.pop('inflight')
            self._capture(d,'turn',refresh=True)
            return d

    def accept_supported_release(self,review):
        """Recover an undispatched width refusal using actual supported-release evidence."""
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            if (d['mode']!='observed' or d['status']!='fault' or d['phase']!='release'
                    or d.get('inflight')!='release' or d.get('failure_receipt')
                    or d['fault']!='RuntimeError: Grasp width changed; inspect attachment'):
                raise ValueError('Only an undispatched supported-release width refusal is supported')
            if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                raise ValueError('Runtime context/policy changed')
            validate_review(review,d['exception_views'],'turn','observed',time.time())
            self.backend.assert_unchanged(d['last_state'])
            state=self.backend.state()
            if not 0<=d['setup']['closed_ratio']-state['gripper_ratio']<=.05:
                raise ValueError('Only small retained-cap narrowing is supported')
            setup=dict(d['setup'],closed_ratio=state['gripper_ratio'])
            self.backend.validate_state(state,setup,'release')
            d.setdefault('repairs',[]).append(dict(kind='reviewed_supported_release',
                fault=d['fault'],actual_review=review,observation=d['exception_views'],time_s=time.time()))
            d['reviewed_release_setup']=setup;d['last_state']=state
            d.pop('fault');d.pop('failure_receipt');d.pop('inflight')
            self._capture(d,'turn',refresh=True)
            return d

    def accept_pointing_settling(self,review):
        """Review a pre-dispatch cycle-return tolerance change; never alter native roll precision."""
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            if (d['mode']!='observed' or d['status']!='fault' or d['phase']!='turn'
                    or d.get('inflight')!='turn' or d.get('failure_receipt')
                    or d['fault']!='RuntimeError: Pointing drift outside original cycle envelope'):
                raise ValueError('Only a pre-dispatch cycle pointing refusal can be reviewed')
            if self.backend.binding()!=d['binding']:
                raise ValueError('Runtime context changed')
            changed={k for k in self.backend.policy if self.backend.policy[k]!=d['policy'][k]}
            if not changed or not changed<={'axis_tolerance_deg','pointing_tolerance_deg'}:
                raise ValueError('Only explicit cycle pointing tolerances may change')
            validate_review(review,d['exception_views'],'close','observed',time.time())
            self.backend.assert_unchanged(d['last_state'])
            state=self.backend.state()
            self.backend.validate_state(state,d['setup'],'turn')
            d.setdefault('repairs',[]).append(dict(kind='reviewed_cycle_pointing',time_s=time.time(),
                fault=d['fault'],old_policy=d['policy'],new_policy=copy.deepcopy(self.backend.policy),
                actual_review=review,observation=d['exception_views']))
            d['policy']=copy.deepcopy(self.backend.policy)
            d.pop('fault');d.pop('failure_receipt');d.pop('inflight')
            self._capture(d,'close',refresh=True)
            return d

    def _stop_at_boundary(self,d,reason):
        d.update(status='fault',fault=reason);save(self.path,d)
        try:self.backend.hold()
        except Exception as exc:d['hold_error']=str(exc)
        try:d['exception_views']=self.backend.capture(self.run/f'exception-{time.time_ns()}')
        except Exception as exc:d['capture_error']=str(exc)
        save(self.path,d);return d

    def _review(self,d,reviewer):
        p=d.get('pending')
        if not p:return True
        actual=reviewer(copy.deepcopy(p)) if reviewer else None
        if actual is None:return False
        ev=p['evidence'];reviewed_s=time.time()
        validate_review(actual,ev,p['boundary'],d['mode'],reviewed_s)
        self.backend.assert_unchanged(d['last_state'])
        d['reviews'].append(dict(actual,event_index=p['event_index'],boundary=p['boundary'],
                                observation=copy.deepcopy(ev),reviewed_s=reviewed_s))
        d.pop('pending');d['status']='running';save(self.path,d);return True

    def _execute(self,d,action):
        b=self.backend;s=d['setup'];p=d['policy']
        if b.binding()!=d['binding']:raise RuntimeError('Runtime context changed during loop')
        state=b.state();b.assert_unchanged(d['last_state'])
        b.validate_state(state,d.get('reviewed_release_setup',s) if action=='release' else s,action)
        if action=='turn':
            remaining=d['requested_deg']-d['achieved_deg']
            travel=p['direction']*(s['roll_end_deg']-state['roll_deg'])
            angle=p['direction']*min(remaining,travel)
            if abs(angle)<=p['angle_tolerance_deg']:raise RuntimeError('No useful travel; re-establish the interval')
            result=b.turn_to_limit(angle)
        elif action=='release':result=b.release()
        elif action=='lift':result=b.lift(s['hover_m'])
        elif action=='rewind':result=b.rewind_to_limit(s['roll_start_deg']-state['roll_deg'])
        elif action=='lower':result=b.lower(s['anchor_m'])
        elif action=='close':result=b.regrasp()
        else:raise ValueError('Unknown phase')
        if not result.get('ok'):raise RuntimeError('Backend did not certify stage completion')
        return result

    def advance(self, reviewer=None, *, group=None, stop_condition=None):
        """Run all authorized transitions without another model turn between them."""
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            d=read(self.path)
            if d.get('inflight') or d['status']=='fault':return d
            if d['status']=='complete':return d
            if self.backend.binding()!=d['binding'] or self.backend.policy!=d['policy']:
                raise ValueError('Runtime context/policy changed; do not resume an old envelope')
            if d['mode']=='endpoints':
                q=read(d['qualification'])
                if digest(q)!=d['qualification_sha'] or time.time()>=q['expires_s']:
                    raise ValueError('Stability evidence changed or expired')
            if not self._review(d,reviewer):return d
            while d['phase']!='finish':
                action=d['phase']
                if d.get('stable_cycle_batch') and time.time()>=d['stable_cycle_batch']['expires_s']:
                    return self._stop_at_boundary(d,'In-run stability window expired')
                if group and action not in GROUPS[group]:return d
                if d['mode']=='endpoints' and time.time()>=q['expires_s']:
                    return self._stop_at_boundary(d,'Stability evidence expired during run')
                if d['cycles']>=d['cycle_budget'] and action=='rewind':
                    return self._stop_at_boundary(d,'Cycle budget exhausted')
                tick=time.monotonic();d['inflight']=action;save(self.path,d)
                try:
                    result=self._execute(d,action)
                    d['events'].append(dict(action=action,result=result,elapsed_s=time.monotonic()-tick))
                    d['last_state']=self.backend.state()
                    if action=='turn':
                        measured=result['achieved_angle_deg']*d['policy']['direction']
                        if not math.isfinite(measured) or (measured<=0 and stop_condition is None):raise RuntimeError('No measured forward progress')
                        d['achieved_deg']+=measured
                        d['phase']='release'
                    elif action=='release':
                        d.pop('reviewed_release_setup',None)
                        d['phase']='lift'
                    elif action=='lift':
                        done=abs(d['requested_deg']-d['achieved_deg'])<=d['policy']['angle_tolerance_deg']
                        if d['achieved_deg']>d['requested_deg']+d['policy']['angle_tolerance_deg']:
                            raise RuntimeError('Goal overshot')
                        d['phase']='finish' if done else 'rewind'
                    elif action=='rewind':d['phase']='lower'
                    elif action=='lower':d['phase']='close'
                    else:d['cycles']+=1;d['phase']='turn'
                    if action=='turn' and stop_condition is not None:
                        decision=stop_condition(result, d)
                        d.setdefault('stop_observations', []).append(decision)
                        d['last_state']=self.backend.state()
                        if decision.get('done'):
                            d['phase']='finish';d['task_stop']=decision
                    batch_empty=d.get('empty_reset_batch') and action in ('release','lift','rewind')
                    if (d['mode']=='observed' and not batch_empty and not d.get('stable_cycle_batch')) or d['phase']=='finish':
                        self._capture(d,action if d.get('task_stop') else ('final' if d['phase']=='finish' else action))
                    d.pop('inflight');save(self.path,d)
                except BaseException as exc:
                    if d.get('stable_cycle_batch'):
                        d.setdefault('revoked_batches',[]).append(d.pop('stable_cycle_batch'))
                    d.update(status='fault',fault=f'{type(exc).__name__}: {exc}',
                        failure_receipt=getattr(exc,'report',{}))
                    # Intent remains: a lost reply must never duplicate a physical action.
                    save(self.path,d)
                    try:self.backend.hold()
                    except Exception as hold_error:d['hold_error']=str(hold_error)
                    try:
                        d['exception_views']=self.backend.capture(self.run/f'exception-{time.time_ns()}')
                    except Exception as capture_error:d['capture_error']=str(capture_error)
                    save(self.path,d)
                    if not isinstance(exc,Exception):raise
                    return d
                if not self._review(d,reviewer):return d
            d.update(status='complete',finished_s=time.time(),remaining_deg=d['requested_deg']-d['achieved_deg'],
                angle_basis='Measured wrist accumulation; actual final body review, not independent bottle-angle metrology')
            save(self.path,d);return d

    def turn_to_limit(self,reviewer=None):return self.advance(reviewer,group='turn')
    def release_and_lift(self,reviewer=None):return self.advance(reviewer,group='release_lift')
    def rewind_to_limit(self,reviewer=None):return self.advance(reviewer,group='rewind')
    def lower_and_regrasp(self,reviewer=None):return self.advance(reviewer,group='regrasp')
    def run_to_angle(self,reviewer=None):return self.advance(reviewer)

    def run_until(self, reviewer, stop_condition):
        """Use the existing turn/reset loop with a measured task stop predicate.

        The predicate runs after a returned turn, may perform a reviewed lift
        through its backend, and returns its evidence and done flag. A task stop
        leaves release/placement to the calling task's ordered cleanup.
        """
        return self.advance(reviewer, stop_condition=stop_condition)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('qualify');q.add_argument('--reports',nargs='+',required=True);q.add_argument('--output',required=True)
    for name in ('start','run','turn','release_lift','rewind','regrasp','observe','repair_hover','accept_partial','accept_pointing','accept_release'):
        s=sub.add_parser(name);s.add_argument('--config',required=True);s.add_argument('--run',required=True)
        s.add_argument('--review')
        if name=='run':
            s.add_argument('--batch-empty-reset-review')
            s.add_argument('--batch-stable-cycles-review')
        if name=='start':
            s.add_argument('--angle-deg',type=float,required=True);s.add_argument('--mode',choices=['observed','endpoints'],default='observed');s.add_argument('--qualification')
        if name=='repair_hover':
            s.add_argument('--max-deviation-deg',type=float,required=True)
            s.add_argument('--reason',required=True)
    a=p.parse_args()
    if a.command=='qualify':
        result=qualify(a.reports);save(a.output,result)
    else:
        from hub_backend import HubBackend
        backend=HubBackend.from_config(read(a.config));loop=CapLoop(backend,a.run)
        if a.command=='start':result=loop.start(a.angle_deg,mode=a.mode,qualification=a.qualification)
        supplied=[read(a.review)] if a.review else []
        reviewer=lambda pending:supplied.pop() if supplied else None
        if a.command=='run' and a.batch_empty_reset_review:
            loop.enable_empty_reset_batch(a.batch_empty_reset_review)
        if a.command=='run' and a.batch_stable_cycles_review:
            loop.enable_stable_cycle_batch(a.batch_stable_cycles_review)
        if a.command=='accept_release':result=loop.accept_supported_release(read(a.review))
        elif a.command=='accept_pointing':result=loop.accept_pointing_settling(read(a.review))
        elif a.command=='accept_partial':result=loop.accept_seated_partial_turn(read(a.review))
        elif a.command=='repair_hover':result=loop.repair_empty_hover(max_deviation_deg=a.max_deviation_deg,review=a.reason)
        else:result=loop.observe() if a.command=='observe' else loop.advance(reviewer,group=None if a.command in ('start','run') else a.command)
    print(json.dumps(result,allow_nan=False))


if __name__=='__main__':main()
