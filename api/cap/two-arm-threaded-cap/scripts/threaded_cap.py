"""Open/close an upright threaded container using current two-view measurements.

Reuse audit 2026-12-02: cap README/find_api identify CapLoop, NativeCapPhases,
relative_tool_target and triangulate_reviewed_point. This module only sequences
those units; it does not implement a second turn/regrasp loop or calibration.
Review and capture are injected, allowing MCP publication outside shell writes.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time
import traceback
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'cap/supported-cap-loop/scripts'), str(ROOT/'cap/cap_rotation')]
from cap_loop import CapLoop
from native_cap_phases import NativeCapPhases
from triangulate_reviewed_point import triangulate_reviewed_point

# Initial classifier hypotheses, NOT robot guards. Free opening strokes today
# undertravelled 0.400--1.276 deg and peaked at 0.279--0.386 Nm on wrist J6.
# No snug stroke has yet established a positive example; record actual values.
SNUG_SHORTFALL_DEG = 3.0
SNUG_WRIST_RISE_NM = 0.45
OPEN_LIFT_M = 0.02
# After each opening stroke, before anything lets go of the cap: lift this little, still holding it, and measure.
# A cap still on its threads hardly rises and the arm's load goes up; a free cap rises with the hand. Initial
# hypotheses, NOT guards (2026-12-03, from a collaborator's comment on the opening video: a cap that comes free
# near the end of a stroke and is then let go rolls off; check while holding, and keep it when it is free).
PROBE_LIFT_M = 0.003
PROBE_FREE_RISE = 0.7          # free when it rose at least this share of PROBE_LIFT_M ...
PROBE_LOAD_RISE_NM = 0.6       # ... and the shoulder/elbow load rose less than this
DEFAULT_EFFORT_MNM = 1000
JAW_CLEARANCE_M = 0.007  # Total extra gap, not per finger; commissioning choice.


def opening_for_object(diameter_m, maximum_m, clearance_m=JAW_CLEARANCE_M):
    """Object width plus total clearance, with no added clamp or motion guard."""
    return (diameter_m + clearance_m) / maximum_m


def relocation_phases(role, target_report, lift_m, jaw_above_m=0.):
    """Carry an already held object: lift, cross above destination, set down.

    Target is a freshly measured destination jaw point in this role's frame.
    Native moves preserve current pointing; no grasp, tilt, slide or release is
    inferred. Actual support and hold remain reviewed between phases.
    """
    return [dict(role=role,action=action) for action in (
        dict(kind='move',up_m=lift_m),
        dict(kind='move',target_report=target_report,jaw_above_m=jaw_above_m+lift_m),
        dict(kind='move',target_report=target_report,jaw_above_m=jaw_above_m))]


def dump(path, value):
    Path(path).write_text(json.dumps(value, indent=2, default=lambda v: v.tolist())+'\n')


def turn_sign(operation, tool_axis, vertical):
    """Signed axial roll: positive about downward axis is clockwise from above."""
    downward_sign = -1 if np.dot(tool_axis, vertical) < 0 else 1
    return downward_sign if operation == 'open' else -downward_sign


def snug_observation(requested, achieved, wrist_before, wrist_peak,
                     shortfall_deg=SNUG_SHORTFALL_DEG, load_rise_nm=SNUG_WRIST_RISE_NM):
    shortfall = abs(requested)-abs(achieved)
    rise = abs(wrist_peak)-abs(wrist_before)
    return dict(done=bool(shortfall >= shortfall_deg and rise >= load_rise_nm),
                shortfall_deg=shortfall, wrist_rise_Nm=rise,
                shortfall_parameter_deg=shortfall_deg, load_rise_parameter_Nm=load_rise_nm)


def wrist_load_from_receipt(receipt):
    """Read actual native wrist samples; missing samples remain unknown.

    Reuses native_operation's receipt unwrapping from contact/contact_seek.
    Baseline and active peak are measurements, not a contact identity verdict.
    """
    sys.path.insert(0,str(ROOT/'contact/contact_seek'))
    from analyze_run import native_operation
    _,operation=native_operation(receipt.get('native',receipt))
    path=operation.get('log')
    if not path:return dict(available=False)
    rows=[json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    baseline=[abs(r['torque_Nm'][5]) for r in rows if r.get('phase')=='baseline' and 'torque_Nm' in r]
    active=[abs(r['torque_Nm'][5]) for r in rows if r.get('phase')!='baseline' and 'torque_Nm' in r]
    if not active:return dict(available=False,log=path)
    return dict(available=True,log=path,samples=len(active),
                baseline_Nm=float(np.median(baseline)) if baseline else None,
                peak_Nm=max(active))


class FileBridge:
    """Host supplies captures and reviewed phase data; this API dispatches phases."""
    def __init__(self, folder):
        self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True);self.index=0

    def __call__(self, kind, **payload):
        self.index+=1;key=f'{self.index:04d}'
        dump(self.folder/f'{key}.request.json', dict(kind=kind, created_s=time.time(), **payload))
        answer=self.folder/f'{key}.response.json'
        while not answer.exists():time.sleep(.2)
        return json.loads(answer.read_text())


class ThreadedTask:
    """One invocation owns sequencing, measurements, correction and cleanup."""
    def __init__(self, config, run, bridge, dry_run=False):
        self.c=config;self.run=Path(run);self.run.mkdir(parents=True,exist_ok=True)
        self.bridge=bridge;self.dry=dry_run;self.steps=[];self.n=0
        self.report=dict(start_s=time.time(),steps=self.steps,dry_run=dry_run)
        self.backends={role:NativeCapPhases(dict(config['native'], **config[role]))
                       for role in ('holder','turner')}
        self.held={'holder':False,'turner':False}
        self.cleanup_needed=False
        self.stopped_roles=set()
        self.scene_revision=0
        self.measurement_index=0

    def save(self):dump(self.run/'report.json',self.report)

    def capture(self,label):
        # Do not confuse triangulation cameras with contact-review cameras.
        # Omission lets snapshot_all(arm=...) use the site's current full set.
        options={}
        if self.c.get('review_cameras') is not None:
            options['cameras']=self.c['review_cameras']
        result=self.bridge('capture',label=label,arm=self.c['turner']['arm'],**options)
        self.report.setdefault('pictures',[]).append(dict(label=label,**result));self.save()
        return result

    def review(self,label,result=None):
        pictures=self.capture(label)
        answer=self.bridge('review',label=label,result=result,pictures=pictures,
                           states={r:b.phase({'kind':'state'}) for r,b in self.backends.items()},
                           instruction='Review both complete fingers and their sweep, rack top/underside and other tubes in every available view. Mark finger_over_obstacle or non_target_contact when observed; choose rearrange instead of another downward correction. An unreachable cap pose calls for changing the scene, not a tilted rim search.')
        self.report.setdefault('reviews',[]).append(dict(label=label,time_s=time.time(),**answer));self.save()
        self.stopped_roles.update(answer.get('stopped_roles',[]))
        if answer.get('terminate'):
            self.report['termination']=answer
            raise RuntimeError(answer.get('evidence','Task terminated by explicit review'))
        if any(answer.get(key) for key in ('rearrange','finger_over_obstacle','non_target_contact')):
            self.rearrange(label,answer,pictures)
            return dict(answer,scene_changed=True,continue_after_correction=True)
        # Review each correction's actual result before selecting the next one.
        # The old batch dispatched every correction against one stale picture.
        corrections=answer.get('corrections',[])
        if corrections:
            correction=corrections[0]
            receipt=self.step(correction['role'],correction['action'],label+' correction')
            return self.review(label+' corrected',dict(receipt=receipt,
                remaining_suggestions=corrections[1:],previous_result=result))
        return answer

    def rearrange(self,label,observation,pictures):
        """Change the scene through existing phases, then measure it afresh.

        The bridge supplies reviewed geometry and action phases, not a boolean
        clearance certificate. This is recovery routing, not a new refusal gate.
        """
        plan=self.bridge('scene_plan',label=label,pictures=pictures,observation=observation,
            held=dict(self.held),measurements=self.report.get('measurements'),
            strategies=['move_obstacle','relocate_container','lift_and_relocate_cap'],
            instruction='Choose a reachable working area with space for the whole hand. Prefer relocating an allowed obstacle or carrying the upright held tube to a reachable assembly area. Moving the tube alone does not fix an unreachable loose-cap pickup. For an already held object supply transfer {role,target_report,lift_m,jaw_above_m?}; the API lifts, crosses above destination and sets down preserving pointing. Supply preparation phases [{role,action,held_after?}] for contact disengagement or pickup, then optional finish_phases for supported release/regrasp. If a finger is under a rack deck, support the rack and withdraw out from under it before lifting; do not just open and lift. Use fresh measured geometry, supported placement and renewed low body hold before the turner returns. Supply strategy and rationale; no replayed coordinates.')
        self.report.setdefault('scene_plans',[]).append(plan);self.save()
        if not self.dry:self.cleanup_needed=True
        phases=list(plan.get('phases',[]))
        if plan.get('transfer'):phases.extend(relocation_phases(**plan['transfer']))
        phases.extend(plan.get('finish_phases',[]))
        for phase in phases:
            result=self.step(phase['role'],phase['action'],'scene rearrangement: '+plan['strategy'])
            if not self.dry:
                if 'held_after' in phase:self.held[phase['role']]=phase['held_after']
                review=self.review('scene rearrangement phase',result)
                if review.get('scene_changed'):return
        if self.dry:
            self.report['remeasure_after_planned_rearrangement']=True
        else:
            self.measure()
        self.scene_revision+=1

    def opening(self,role,diameter=None):
        diameter=diameter if diameter is not None else self.c[
            'body_diameter_m' if role=='holder' else 'cap_diameter_m']
        return opening_for_object(diameter,
            self.backends[role].arm.profile['gripper']['max_opening_m'],
            self.c.get('jaw_clearance_m',JAW_CLEARANCE_M))

    def approach_review(self,role,point,diameter,label):
        """Describe the intended opening and complete tool for image review."""
        return self.review(label,dict(role=role,target=str(self.points.get(str(point),point)),
            object_diameter_m=diameter,open_ratio=self.opening(role,diameter),
            gap_m=diameter+self.c.get('jaw_clearance_m',JAW_CLEARANCE_M),
            tool_profile=self.backends[role].arm.profile,
            alternatives=['move_obstacle','relocate_container','lift_and_relocate_cap'],
            instruction='Compare the full finger bodies, tips, housing and approach sweep with rack deck, underside, tubes and table. Half the jaw gap is only the inner-face distance, not the outer finger reach. If obstructed, return rearrange with observed contact and object identities. Remeasure after moving the scene.'))

    def step(self,role,action,label=None):
        action=dict(action)
        if action['kind'] in ('move','align_reviewed_point'):
            action.setdefault('passes',1)
        if action['kind']=='recovery' and action.get('phase')=='approach':
            action['options']=dict(action.get('options',{}))
            action['options'].setdefault('open_ratio',self.opening(role))
        self.n+=1
        row=dict(index=self.n,label=label or action['kind'],role=role,action=action,start_s=time.time())
        self.steps.append(row);self.save()
        try:
            row['result']=self.backends[role].phase(action,self.dry)
            row['state']=self.backends[role].phase({'kind':'state'})
            row['verdict']='planned' if self.dry else 'returned'
        except Exception as exc:
            row.update(error=str(exc),native_error=getattr(exc,'report',None),verdict='exception')
            self.save()
            answer=self.review(row['label']+' exception',row)
            if answer.get('continue_after_correction'):
                row['recovered_by_review']=answer;return row
            raise
        finally:
            row['end_s']=time.time();self.save()
        return row['result']

    def measure(self):
        self.measurement_index+=1
        folder=self.run/f'measurements-{self.measurement_index:03d}'
        folder.mkdir(parents=True,exist_ok=True)
        pictures=self.capture('before')
        reference_arm=self.c.get('reference_arm',self.c['turner']['arm'])
        relative_role='holder' if self.c['holder']['arm']!=reference_arm else 'turner'
        selection=self.bridge('select',pictures=pictures,points=self.c.get('points'),
            required=['mouth','base','cap',relative_role+'_jaw',relative_role+'_shaft'],
            calibrated_cameras=self.c['native']['cameras'],
            instruction='Same current landmark in both raw calibrated views only; the extra review cameras are not calibrated measurements. Relative tool landmarks must be current.')
        self.report['selection']=selection;self.save()
        points={}
        for name,spec in selection['points'].items():
            path=folder/f'{name}.selection.json';dump(path,spec)
            result=triangulate_reviewed_point(hub_root=self.c['native']['hub_root'],
                selections=path,output=folder/f'measured-{name}',arm=reference_arm)
            points[name]=str(folder/f'measured-{name}/report.json')
        self.step(relative_role,dict(kind='relative_target',target_report=points['mouth'],
            jaw_report=points[relative_role+'_jaw'],shaft_report=points[relative_role+'_shaft'],
            reference_arm=reference_arm,output=str(folder/'relative-mouth')), 'measure current relative arms')
        def p(name):return np.asarray(json.loads(Path(points[name]).read_text())['point_robot_m'])
        body=p('base')+(p('mouth')-p('base'))*self.c['body_grip_fraction']
        dump(self.run/'body-point.json',dict(point_robot_m=body.tolist()))
        mapping=json.loads((folder/'relative-mouth/report.json').read_text())
        native_body=(np.asarray(mapping['point_robot_m'])+np.asarray(mapping['reference_to_native_rotation'])@(body-p('mouth'))
                     if relative_role=='holder' else body)
        dump(self.run/'native-body.json',dict(point_robot_m=native_body.tolist()))
        self.reference_points=points.copy()
        if relative_role=='turner':
            for name in ('mouth','base','cap','cap_destination'):
                if name not in points:continue
                target_folder=folder/f'turner-{name}'
                self.step('turner',dict(kind='relative_point',target_report=points[name],
                    rotation_report=str(folder/'relative-mouth/report.json'),
                    native_anchor_report=str(folder/'relative-mouth/report.json'),
                    reference_anchor_report=self.reference_points['mouth'],output=str(target_folder)))
                points[name]=str(target_folder/'report.json')
        self.points=points;self.report['measurements']=dict(points=points,relative=mapping,
             reference_arm=reference_arm,relative_role=relative_role,
             body_point_m=body.tolist(),native_body_m=native_body.tolist());self.save()

    def target_move(self,role,point,above=0.,**extra):
        point=self.points.get(str(point),point)
        return self.step(role,dict(kind='move',target_report=str(point),jaw_above_m=above,down=True,**extra))

    def grasp(self,role,point,diameter,effort,tilt=0.):
        while True:
            self.approach_review(role,point,diameter,role+' approach scene')
            if role=='turner' and not self.held['holder']:
                self.grasp('holder',self.run/'native-body.json',self.c['body_diameter_m'],
                           self.c['hold_effort_mNm'],self.c['holder_tilt_deg'])
                continue
            revision=self.scene_revision
            self.step(role,dict(kind='grip',ratio=self.opening(role,diameter),effort_mNm=effort))
            if role=='holder':
                self.target_move(role,point,tilt_deg=tilt,standoff_m=self.c['body_standoff_m'])
            else:
                self.target_move(role,point,above=self.c['hover_m'],tilt_deg=tilt)
            if revision!=self.scene_revision:continue
            self.approach_review(role,point,diameter,role+' hover: inspect before descent')
            if revision!=self.scene_revision:continue
            self.target_move(role,point,above=0. if role=='holder' else self.c['cap_jaw_above_m'],tilt_deg=tilt)
            if revision!=self.scene_revision:continue
            self.approach_review(role,point,diameter,role+' opposing contact before close')
            if revision==self.scene_revision:break
        self.step(role,dict(kind='grip',ratio=0.,effort_mNm=effort))
        self.held[role]=True
        self.review(role+' grasp')

    def cleanup(self):
        """Turning fingers clear first; body hold remains until cap arm is away."""
        if not self.cleanup_needed:return
        for role in ('turner','holder'):
            if role in getattr(self,'stopped_roles',set()):
                self.report.setdefault('cleanup_errors',[]).append(dict(role=role,error='Explicit stop remains final; no motion attempted'))
                continue
            try:
                self.step(role,dict(kind='grip',ratio=self.opening(role)))
                self.held[role]=False
                self.step(role,dict(kind='move',up_m=self.c['retreat_m']))
                self.step(role,dict(kind='park'))
            except Exception as exc:
                self.report.setdefault('cleanup_errors',[]).append(dict(role=role,error=str(exc)))

    def execute(self,operation):
        self.report['operation']=operation
        try:
            self.measure()
            self.approach_review('turner','cap',self.c['cap_diameter_m'],
                                 'initial scene: choose working area before body hold')
            if self.dry:
                return self.plan(operation)
            self.review('current measurements and planned body-first approach',self.report['measurements'])
            self.cleanup_needed=True
            self.grasp('holder',self.run/'native-body.json',self.c['body_diameter_m'],
                       self.c['hold_effort_mNm'],self.c['holder_tilt_deg'])
            turner=self.backends['turner']
            direction=turn_sign(operation,-turner.up,turner.up)
            # Reserve the stroke with an empty reverse move before cap contact.
            self.step('turner',dict(kind='home'))
            self.step('turner',dict(kind='reserve_roll',direction=-direction,
                                   angle_limit_deg=self.c['empty_rewind_deg']))
            self.grasp('turner','cap',self.c['cap_diameter_m'],
                       self.c['cap_effort_mNm'],self.c['turner_tilt_deg'])
            if operation=='close' and self.c['loose_cap']:
                self.step('turner',dict(kind='move',up_m=self.c['pickup_lift_m']))
                self.review('loose cap lift: rim grasp and top-up orientation')
                self.target_move('turner','mouth',above=self.c['hover_m'],tilt_deg=self.c['turner_tilt_deg'])
                self.target_move('turner','mouth',above=self.c['seat_jaw_above_m'],tilt_deg=self.c['turner_tilt_deg'])
                self.review('cap seated squarely on upright mouth')
            backend=LoopAdapter(self,operation,direction)
            loop=CapLoop(backend,self.run/'turn-loop')
            self.report['loop_start']=loop.start(self.c['total_deg']);self.save()
            result=loop.run_until(backend.reviewer,backend.stop_condition)
            self.report['loop']=result
            self.report['task_condition_met']=bool(result.get('task_stop',{}).get('done'))
            if operation=='open' and self.report['task_condition_met']:
                self.target_move('turner','cap_destination',above=self.c['hover_m'],tilt_deg=self.c['turner_tilt_deg'])
                self.target_move('turner','cap_destination',above=self.c['cap_jaw_above_m'],tilt_deg=self.c['turner_tilt_deg'])
                self.review('removed cap supported top-up')
        except Exception as exc:
            self.report.update(error=str(exc),traceback=traceback.format_exc())
        finally:
            if not self.dry:
                try:self.cleanup()
                finally:
                    for role,backend in self.backends.items():
                        try:self.report.setdefault('effort_reset',{})[role]=backend.phase(dict(kind='grip_effort',effort_mNm=DEFAULT_EFFORT_MNM))
                        except Exception as exc:self.report.setdefault('effort_reset_errors',{})[role]=str(exc)
                self.report['final_review']=self.review('after: upright tube, cap state, other tubes unchanged, arms folded')
            self.report['end_s']=time.time();self.save()
        return self.report

    def plan(self,operation):
        routes=[('holder',self.run/'native-body.json',0.,self.c['holder_tilt_deg']),
                ('turner',self.points['cap'],self.c['hover_m'],self.c['turner_tilt_deg']),
                ('turner',self.points['cap'],self.c['cap_jaw_above_m'],self.c['turner_tilt_deg']),
                ('turner',self.points['mouth'],self.c['hover_m'],self.c['turner_tilt_deg']),
                ('turner',self.points['mouth'],self.c['seat_jaw_above_m'],self.c['turner_tilt_deg'])]
        for role,point,above,tilt in routes:self.target_move(role,point,above,tilt_deg=tilt)
        self.report['conditional_plan']=dict(body_hold_first=True,operation=operation,
            stroke_deg=self.c['stroke_deg'],total_deg=self.c['total_deg'],
            stop='lift shows cap clear' if operation=='open' else 'angular shortfall and rising wrist load',
            reset='CapLoop release, lift, rewind, lower, regrasp',
            cleanup=['turner release/lift/park','holder release/retreat/park','both efforts 1000'],
            note='Future contact paths replan from measured state; no dry-run actuator commands')
        self.save();return self.report


class LoopAdapter:
    """Adapt native phases to existing CapLoop, retaining raw receipts and views."""
    def __init__(self,task,operation,direction):
        self.task=task;self.native=task.backends['turner'];self.arm=self.native.arm
        self.operation=operation;self.policy=dict(self.native.policy,direction=direction)
        self.last_turn={}

    def binding(self):return dict(arm=self.arm.name,operation=self.operation)
    def state(self):
        s=self.arm.state();s.update(axis=self.arm.tool_axis().tolist(),roll_deg=math.degrees(self.arm.q()[5]));return s
    def assert_unchanged(self,reference):pass  # Native server enforces lease/stop; no added refusal layer.
    def validate_state(self,state,setup,action):self.setup_data=setup
    def setup(self):
        s=self.state();self.setup_data=dict(anchor_m=s['ee_xyz_m'],
            hover_m=(np.asarray(s['ee_xyz_m'])+self.native.up*self.task.c['reset_lift_m']).tolist(),
            axis=s['axis'],roll_start_deg=s['roll_deg'],
            roll_end_deg=s['roll_deg']+self.policy['direction']*self.task.c['stroke_deg'],
            initial_roll_deg=s['roll_deg'],closed_ratio=s['gripper_ratio'],hardware=True)
        return self.setup_data
    def capture(self,output):
        d=self.task.capture(Path(output).name)
        return dict(snapshot=d['snapshot'],cameras=[f['camera'] for f in d['frames']],
                    captured_s=min(f['frame_unix_s'] for f in d['frames']),path_check_enabled=False)
    def reviewer(self,pending):
        return self.task.bridge('loop_review',pending=pending)
    def hold(self):return self.arm.hold()
    def turn_to_limit(self,angle):
        before=self.arm.state()
        try:r=self.native.phase(dict(kind='turn',angle_deg=angle))
        except Exception as exc:
            raw=getattr(exc,'report',None)
            if raw is None:raise
            r=dict(ok=True,hardware_motion=True,native=raw,
                   achieved_angle_deg=raw.get('achieved_angle_deg',math.degrees(self.arm.q()[5]-before['q_rad'][5])),
                   partial=True,error=str(exc))
        after=self.arm.state();r.update(before=before,after=after,requested_angle_deg=angle,
                                      wrist_load=wrist_load_from_receipt(r))
        self.last_turn=r;return r
    def release(self):return dict(ok=True,native=self.task.step('turner',
        dict(kind='grip',ratio=self.task.opening('turner'))))
    def lift(self,goal):return dict(ok=True,native=self.task.step('turner',dict(kind='move',flange_m=goal,axis=self.setup_data['axis'])))
    def lower(self,goal):return self.lift(goal)
    def rewind_to_limit(self,angle):return dict(ok=True,native=self.task.step('turner',dict(kind='rewind',angle_deg=angle)))
    def regrasp(self):return dict(ok=True,native=self.task.step('turner',dict(kind='grip',ratio=0.,effort_mNm=self.task.c['cap_effort_mNm'])))
    def probe_free(self):
        """Still holding the cap, lift it PROBE_LIFT_M and measure: did it come up freely?"""
        c=self.task.c;lift=c.get('probe_lift_m',PROBE_LIFT_M)
        up=np.asarray(self.native.up,float);before=self.arm.state()
        self.task.step('turner',dict(kind='move',up_m=lift),'opening probe: lift while holding')
        after=self.arm.state()
        rose=float((np.asarray(after['ee_xyz_m'])-np.asarray(before['ee_xyz_m']))@up)
        load=float(np.max(np.abs(np.asarray(after['torque_Nm'][1:3])-np.asarray(before['torque_Nm'][1:3]))))
        free=(rose>=c.get('probe_free_rise',PROBE_FREE_RISE)*lift and
              load<c.get('probe_load_rise_Nm',PROBE_LOAD_RISE_NM))
        return dict(free=bool(free),commanded_m=lift,rose_m=rose,load_rise_Nm=load,
                    gripper_before=before.get('gripper_ratio'),gripper_after=after.get('gripper_ratio'))

    def stop_condition(self,result,loop):
        if self.operation=='open':
            # The cap is held until we know: a small lift first. Still threaded: back down, and CapLoop lets go and
            # turns again (a threaded cap cannot fall). Free: keep holding, lift clear and confirm in the pictures;
            # the task then carries it to its place instead of opening on the tube.
            probe=self.probe_free()
            if not probe['free']:
                if probe['rose_m']>.0002:
                    self.task.step('turner',dict(kind='move',up_m=-probe['rose_m']),'opening probe: back down')
                return dict(done=False,probe=probe,review=dict(skipped='the probe found the cap still on its threads'))
            rest=self.task.c.get('open_lift_m',OPEN_LIFT_M)-probe['rose_m']
            if rest>0:self.task.step('turner',dict(kind='move',up_m=rest))
            review=self.task.review('opening lift: cap clear of mouth?',dict(result,probe=probe))
            done=review.get('cap_clear_of_mouth') is True
            if not done:self.task.step('turner',dict(kind='move',up_m=-self.task.c.get('open_lift_m',OPEN_LIFT_M)))
            return dict(done=done,probe=probe,review=review)
        review=self.task.review('tightening stroke: inspect body, threads and load',result)
        peak=result.get('wrist_load',{}).get('peak_Nm',review.get('measured_wrist_peak_Nm',abs(result['after']['torque_Nm'][5])))
        decision=snug_observation(result['requested_angle_deg'],result['achieved_angle_deg'],
            result['before']['torque_Nm'][5],peak,
            self.task.c.get('snug_shortfall_deg',SNUG_SHORTFALL_DEG),
            self.task.c.get('snug_load_rise_Nm',SNUG_WRIST_RISE_NM))
        decision.update(review=review)
        decision['done']=decision['done'] and review.get('cap_seated') is True and review.get('body_stationary') is True and review.get('wrist_limit_cause') is not True
        if self.task.c.get('stop_condition'):
            decision=self.task.c['stop_condition'](result,review,decision)
        return decision


def open_cap(*,config,run,bridge,dry_run=False):
    """One call: current pictures, low hold, unscrew, lift, place cap, park."""
    return ThreadedTask(config,run,bridge,dry_run).execute('open')


def close_cap(*,config,run,bridge,dry_run=False):
    """One call: current pictures, low hold, loose-cap pickup, seat, tighten, park."""
    return ThreadedTask(config,run,bridge,dry_run).execute('close')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('operation',choices=['open','close'])
    p.add_argument('--config',required=True);p.add_argument('--run',required=True);p.add_argument('--dry-run',action='store_true')
    args=p.parse_args();config=json.loads(Path(args.config).read_text())
    fn=open_cap if args.operation=='open' else close_cap
    result=fn(config=config,run=args.run,bridge=FileBridge(Path(args.run)/'bridge'),dry_run=args.dry_run)
    print(json.dumps(dict(report=str(Path(args.run)/'report.json'),error=result.get('error'),done=result.get('task_condition_met'))))
