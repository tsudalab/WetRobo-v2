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
sys.path[:0] = [str(ROOT/'cap/supported-cap-loop/scripts'), str(ROOT/'cap/cap_rotation'),
                str(Path(__file__).resolve().parent)]
import body_hold
from cap_loop import CapLoop, reset_style, RESET_IN_PLACE, RESET_LIFT
import cap_rotation_ledger as ledger_api
from native_cap_phases import NativeCapPhases, summarize_result, gripper_maximum_m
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
PROBE_RETURN_M = 0.0002        # below this the hand is already back where it turned
# What the load decides is how far the lift goes, never whether anybody looks
# (2026-12-11, the same Slack thread: 「開ける: その場で少し回す→掴んだまま上げる
# →上がらなかったら元の位置に戻る→開いて戻す→つかみなおす。カメラの確認はもちろん
# いつもする」). Every opening stroke lifts while still holding the cap, every
# lift is photographed and reviewed -- a loaded one too, where the lift stops at
# the probe height instead of pulling on the threads -- and a cap the pictures
# do not show clear of the mouth is set back down by its measured rise, which is
# where `LoopAdapter.open_lift_test` ends and the loop's in-place reset (open,
# unwind, take it again) carries on.
# These two are the test, taken with the cap still held and undone by the
# measured rise when it says the cap is not free. They are not the hand going up
# and away between strokes: that is gone (2026-12-11, a person in Slack under
# the opening video -- 「いちいち上に上げてるのだとしたらそれやめて、離したら
# その場で回転戻してまた戻って回すのがいい」). Once the fingers let go, the empty
# wrist unwinds where it stands and closes on the same cap again; see the
# `reset` policy in cap_loop (default `in_place`).
# Closing is not opening read backwards (2026-12-11, a person in Slack under the opening video:
# 「今後、閉める場合は逆に、もういいかなと思ったら一回持ち上げてみる。それまでは持ち上げずに
# その場で回す」). While tightening, the cap turns in place and nothing lifts; when the turning
# itself says the cap may be home, lift this much once, still holding it, and look at the body:
# a cap whose threads have taken hold brings the flask up with it. The flask is set back down by
# its measured rise either way. A lift height, not a limit: nothing here refuses a move.
CLOSE_LIFT_M = 0.02
DEFAULT_EFFORT_MNM = 1000
JAW_CLEARANCE_M = 0.007  # Total extra gap, not per finger; commissioning choice.
RELOCATION_GUIDANCE = (
    'For an upright capped tube outside the turner reach, first plan the holder body grasp, '
    'straight upward extraction, and upright carry into the turner reach. Use '
    'move/top-down-reach.hold_point(turner, cap_top_m, holder=holder) with a current '
    'measured cap top and the task dimensions; its answer is a model plan, not a motion. '
    'Preserve the source hole measurement for return. Follow task constraints on the rack, '
    'cables and cameras; moving the rack is not the default. '
    'Include each wrist-camera cable from gripper to its table connection in the carry sweep: '
    'a clear gripper path and slack at one pose do not establish cable clearance during lift. '
    'Use wrist RGB for local alignment and fixed views for the whole cable and both pads; '
    'a cap filling the wrist image can hide both fingers. '
    'After carrying, measure the cap in the turning arm frame again: the requested hold point '
    'and unchanged aperture do not measure the cap or the holder housing. Choose the holding '
    'direction using both complete grippers, rails and the tube bottom, not the reach ring alone. '
    'Missing stereo alone does '
    'not rule out another supported measurement, but a clipped mask centroid or table '
    'depth is not a measured cap centre.'
)


# A person at the bench, on the 2026-12-07 opening video: the arms could not move because the wrist
# cable was tangled. The run had only suspected the cable. Every review therefore carries how far
# each wrist has turned since the run began, and a stall is first read as a possible cable tangle.
# Information for the review, NOT a guard: nothing here refuses or limits a move.
WRIST_JOINTS = {'j4': 3, 'j6': 5}   # 0-based indices into q_rad; the joints that wind a wrist cable
CABLE_STALL_GUIDANCE = (
    'A person confirmed on 2026-12-07 that a tangled wrist cable is what stopped these arms. '
    'When a move stops short, reports contact or a joint outside its range, or a rack or tube moves '
    'with nothing visible in the way, suspect the wrist cable first: trace it in the fixed views from '
    'the gripper to where it is tied down, write what you see (or that a stretch is hidden) in '
    'wrist_review.cable, and compare wrist_twist_since_start. If the wrist has turned far from where it '
    'started, unwind it toward its start angle (rewind / roll back the net J6 turn) before trying the '
    'same approach again, and choose a route that does not wrap the cable further round the wrist. '
    'Repeating the move or reversing only the last rotation did not free it on 2026-12-07.'
)


def wrist_twist(start_q, now_q):
    """Net turn of the cable-winding wrist joints since `start_q`, in degrees.

    Returns {'j4_deg': .., 'j6_deg': ..}; joints missing from either vector are
    left out. Measurement only, for the review; no limit is applied.
    """
    out = {}
    for name, index in WRIST_JOINTS.items():
        if start_q is not None and now_q is not None and len(start_q) > index and len(now_q) > index:
            out[name + '_deg'] = round(math.degrees(float(now_q[index]) - float(start_q[index])), 1)
    return out


def _q_from_state(state):
    """q_rad from a NativeCapPhases 'state' answer ({'state': {'q_rad': ..}}) or None."""
    if not isinstance(state, dict):
        return None
    inner = state.get('state', state)
    return inner.get('q_rad') if isinstance(inner, dict) else None


def reset_description(policy):
    """How the turner gets back to the start of the next stroke, in words.

    Default (Slack, 2026-12-11, under the opening video): nothing travels. The
    fingers open around the cap, the empty wrist unwinds where the stroke ended,
    and the same fingers close on the same cap again.
    """
    style=(policy or {}).get('reset', RESET_IN_PLACE)
    return ('CapLoop release, rewind in place, regrasp; the hand does not travel '
            'between strokes (Slack, 2026-12-11)' if style==RESET_IN_PLACE
            else 'CapLoop release, lift, rewind, lower, regrasp')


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
        self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True)
        self.index=max((int(p.name.split('.')[0]) for p in self.folder.glob('*.request.json')),default=0)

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
        states={r:b.phase({'kind':'state'}) for r,b in self.backends.items()}
        twist=self.wrist_twists(states)
        answer=self.bridge('review',label=label,result=result,measured_outcome=summarize_result(result),pictures=pictures,
                           states=states,wrist_twist_since_start=twist,
                           instruction='Start with the acting hand in pictures.wrist_views, then the other wrist and fixed views. Record each wrist observation in wrist_review, including hidden pads or cable segments rather than inferring them as seen. Before closure describe each pad against the cap skirt or body, including engagement along the pad; projected overlap or closure width alone is not a stable grasp. During carries and nearby moves compare the full cable sweep and protected racks in fixed views. Review both complete fingers, rack top/underside and other tubes. Mark finger_over_obstacle or non_target_contact when observed; choose rearrange instead of another downward correction. An unreachable cap pose calls for changing the scene, not a tilted rim search. '+CABLE_STALL_GUIDANCE)
        self.report.setdefault('reviews',[]).append(dict(label=label,time_s=time.time(),**answer));self.save()
        self.held.update(answer.get('held_after', {}))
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
            if isinstance(receipt,dict) and receipt.get('recovered_by_review') is not None:
                # The exception handler already reviewed the correction's end
                # state. Do not unwind through duplicate captures of that pose.
                return receipt['recovered_by_review']
            # Prior receipts already live in steps/reviews. Re-embedding the
            # whole history made each correction's bridge message grow again.
            return self.review(label+' corrected',dict(receipt=receipt,
                remaining_suggestions=corrections[1:]))
        return answer

    def wrist_twists(self,states):
        """Per role, net J4/J6 turn since the first state this run saw (cable winding)."""
        start=self.__dict__.setdefault('wrist_start_q',{})
        out={}
        for role,state in states.items():
            q=_q_from_state(state)
            if q is None:continue
            start.setdefault(role,list(q))
            out[role]=wrist_twist(start[role],q)
        self.report['wrist_start_q']=start
        return out

    def rearrange(self,label,observation,pictures):
        """Change the scene through existing phases, then measure it afresh.

        The bridge supplies reviewed geometry and action phases, not a boolean
        clearance certificate. This is recovery routing, not a new refusal gate.
        """
        plan=self.bridge('scene_plan',label=label,pictures=pictures,observation=observation,
            held=dict(self.held),measurements=self.report.get('measurements'),
            strategies=['relocate_container','lift_and_relocate_cap','move_obstacle'],
            relocation_guidance=RELOCATION_GUIDANCE,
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
            gripper_maximum_m(self.backends[role].arm),
            self.c.get('jaw_clearance_m',JAW_CLEARANCE_M))

    def approach_review(self,role,point,diameter,label):
        """Describe the intended opening and complete tool for image review."""
        return self.review(label,dict(role=role,target=str(self.points.get(str(point),point)),
            object_diameter_m=diameter,open_ratio=self.opening(role,diameter),
            gap_m=diameter+self.c.get('jaw_clearance_m',JAW_CLEARANCE_M),
            tool_profile=self.backends[role].arm.profile,
            alternatives=['relocate_container','lift_and_relocate_cap','move_obstacle'],
            alignment_entry='NativeCapPhases: align_reviewed_point with moving_point=tips_midpoint, target_point=cap, points from the acting arm current stereo views',
            instruction=('Compare both arms: actual finger ends and their gap centre, full finger bodies, housing, rails and approach sweep with the held cap/body, rack deck, underside, tubes and table. Start positional correction from the measured real fingertip-gap-to-cap displacement using align_reviewed_point, rather than repeatedly commanding the model jaw point. Half the jaw gap is only the inner-face distance, not the outer finger reach. If the holder hides the cap, use the existing scene_plan to expose it before selecting cap pixels; a projected hidden point is a hypothesis. If obstructed, return rearrange with observed contact and object identities. Remeasure after moving the scene.'+(body_hold.LOW_HOLD_GUIDANCE if role=='holder' else ''))))

    def step(self,role,action,label=None):
        action=dict(action)
        self.n+=1
        row=dict(index=self.n,label=label or action.get('kind','correction'),role=role,action=action,start_s=time.time())
        self.steps.append(row);self.save()
        try:
            # Preparation failures use the same reviewed recovery as dispatch
            # failures; a missing key must not jump straight into cleanup.
            if action['kind']=='move' and self.held.get(role) and not action.get('pressing'):
                action.setdefault('verified_payload', True)
            if action['kind'] in ('move','align_reviewed_point'):
                action.setdefault('passes',1)
            if action['kind']=='recovery' and action.get('phase')=='approach':
                action['options']=dict(action.get('options',{}))
                action['options'].setdefault('open_ratio',self.opening(role))
            self.save()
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

    def prepare_scene(self):
        """Use the existing scene review before asking for hidden tool landmarks.

        Roles and runtime profiles are evidence, not new permission checks.
        The reviewer can use existing scene_plan phases to expose the target;
        no home, park, calibration or other motion is inferred from visibility.
        """
        return self.review('initial scene: working area and visible tool landmarks',
            dict(roles={role:dict(arm=self.c[role]['arm'],
                                 runtime_profile=backend.arm.profile)
                        for role,backend in self.backends.items()},
                 calibrated_cameras=self.c['native']['cameras'],
                 relocation_guidance=RELOCATION_GUIDANCE,
                 instruction='Identify each arm and the same target in both views. Expose the actual holder pads and shaft before selecting their points; a hidden base or pad centre is unknown. Include the whole rack, cables, attached items and protected neighbors in the working-area choice. Runtime profiles describe configured capabilities, not a newly measured travel range. Use scene_plan for any authorized visibility or relocation phases.'))

    def measure(self, pictures=None):
        if self.c.get('measurement_frame_mode', 'per_arm') == 'per_arm':
            return self.measure_per_arm(pictures)
        self.measurement_index+=1
        folder=self.run/f'measurements-{self.measurement_index:03d}'
        folder.mkdir(parents=True,exist_ok=True)
        pictures=pictures if pictures is not None else self.capture('before')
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
        # Low on the body by default: a hold up near the neck is a lever for the
        # cap's torque (2026-12-11 Slack; see body_hold). Measured base-to-mouth
        # share, so it follows whatever object this run measured.
        fraction=float(self.c.get('body_grip_fraction',body_hold.BODY_GRIP_FRACTION))
        body=p('base')+(p('mouth')-p('base'))*fraction
        dump(self.run/'body-point.json',dict(point_robot_m=body.tolist(),
            body_grip_fraction=fraction,
            default_fraction=body_hold.BODY_GRIP_FRACTION,
            measured_base_to_mouth_m=round(float(np.linalg.norm(p('mouth')-p('base'))),4)))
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
             body_grip_fraction=fraction,
             body_point_m=body.tolist(),native_body_m=native_body.tolist());self.save()

    def measure_per_arm(self, pictures=None):
        """Measure each role directly; never transfer a point between arm frames.

        Reuses the existing stereo reader and bridge. The holder body landmark
        is selected above the rack; the carried cap is remeasured by refresh_cap.
        """
        self.measurement_index += 1
        folder=self.run/f'measurements-{self.measurement_index:03d}'
        folder.mkdir(parents=True,exist_ok=True)
        pictures=pictures if pictures is not None else self.capture('before')
        selection=self.bridge('select', pictures=pictures,
            required_by_role={'holder':['body','cap'],
                'turner':(['mouth','cap'] if self.report.get('operation')=='close'
                          else ['cap_destination'])},
            arms={r:self.c[r]['arm'] for r in self.backends},
            calibrated_cameras=self.c['native']['cameras'],
            body_grip_fraction=float(self.c.get('body_grip_fraction',body_hold.BODY_GRIP_FRACTION)),
            instruction='Select identical visible landmarks in both raw views. Each role uses only its own accepted calibration; no relative-arm conversion.'+body_hold.LOW_HOLD_GUIDANCE)
        points={}; measurements={}
        for role, specs in selection['roles'].items():
            measurements[role]={}
            for name, spec in specs.items():
                path=folder/f'{role}-{name}.selection.json';dump(path,spec)
                result=triangulate_reviewed_point(hub_root=self.c['native']['hub_root'],
                    selections=path,output=folder/f'{role}-{name}',arm=self.c[role]['arm'])
                target=str(folder/f'{role}-{name}/report.json')
                measurements[role][name]=target
                if role=='turner':points[name]=target
                if role=='holder' and name=='body':dump(self.run/'native-body.json',result)
        self.points=points;self.reference_points=points.copy()
        self.report['measurements']={'mode':'per_arm','by_role':measurements,'selection':selection}
        self.save()

    def target_move(self,role,point,above=0.,**extra):
        point=self.points.get(str(point),point)
        return self.step(role,dict(kind='move',target_report=str(point),jaw_above_m=above,down=True,**extra))

    def refresh_cap(self, pictures=None):
        """Remeasure the carried cap before the turner approaches, without motion.

        Reuse the existing stereo measurement and scene-review bridge. A hold
        target is a destination hypothesis, not the cap's observed arrival.
        Reuse the approach review's images and select only the cap when the
        turner is the calibrated reference; do not ask again for hidden bases.
        Other reference-arm configurations retain the existing relative-arm
        measurement workflow. No new geometric tolerance or refusal is added.
        """
        turner=self.c['turner']['arm']
        if (self.c.get('measurement_frame_mode', 'per_arm') != 'per_arm' and
                self.c.get('reference_arm',turner)!=turner):
            self.measure(pictures=pictures)
            return 'cap'
        pictures=pictures if pictures is not None else self.capture('current carried cap')
        self.measurement_index+=1
        folder=self.run/f'cap-handoff-{self.measurement_index:03d}'
        folder.mkdir(parents=True,exist_ok=True)
        selection=self.bridge('select',pictures=pictures,points=None,required=['cap'],
            calibrated_cameras=self.c['native']['cameras'],
            instruction='Select the current physical cap top in the raw calibrated views. Do not reuse the requested hold point, old cap pixels, or a projection onto the hidden holder housing. The preceding approach review handles visibility/repositioning through scene_plan.')
        path=folder/'cap.selection.json';dump(path,selection['points']['cap'])
        result=triangulate_reviewed_point(hub_root=self.c['native']['hub_root'],
            selections=path,output=folder/'measured-cap',arm=turner)
        target=str(folder/'measured-cap/report.json')
        previous=self.points.get('cap');self.points['cap']=target
        self.report.setdefault('cap_handoffs',[]).append(dict(
            previous_target=previous,target=target,arm=turner,selection=selection,
            measurement=result,pictures=pictures))
        self.save()
        return 'cap'

    def grasp(self,role,point,diameter,effort,tilt=0.):
        while True:
            self.approach_review(role,point,diameter,role+' approach scene')
            if role=='turner' and not self.held['holder']:
                self.grasp('holder',self.run/'native-body.json',self.c['body_diameter_m'],
                           self.c['hold_effort_mNm'],self.c['holder_tilt_deg'])
                continue
            if role=='turner':
                pictures=self.report.get('pictures',[])
                point=self.refresh_cap(pictures=pictures[-1] if pictures else None)
            revision=self.scene_revision
            self.step(role,dict(kind='grip',ratio=self.opening(role,diameter),effort_mNm=effort))
            if role=='holder':
                self.target_move(role,point,tilt_deg=tilt,standoff_m=self.c['body_standoff_m'])
            else:
                self.target_move(role,point,above=self.c['hover_m'],tilt_deg=tilt)
            if revision!=self.scene_revision:continue
            self.approach_review(role,point,diameter,role+' hover: inspect before descent')
            if revision!=self.scene_revision:continue
            self.target_move(role,point,above=0. if role=='holder' else self.c['cap_jaw_above_m'],tilt_deg=tilt,
                             pressing=role=='turner')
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
                if self.c.get('reviewed_return'):
                    self.review(role+' cleanup: support and return before release',
                                dict(held=dict(self.held),instruction='Return the held tube to its original rack hole or support the detached cap top-up before approving release. Use existing measured seat/transfer phases; review every contact receipt.'))
                # An explicitly empty arm needs withdrawal, not another opening.
                # Unknown/held states still use the reviewed release sequence.
                if self.held.get(role, True):
                    self.step(role,dict(kind='grip',ratio=self.opening(role)))
                self.held[role]=False
                self.step(role,dict(kind='move',up_m=self.c['retreat_m']))
                self.step(role,dict(kind='park'))
            except Exception as exc:
                self.report.setdefault('cleanup_errors',[]).append(dict(role=role,error=str(exc)))

    def prepare_turner(self, operation):
        """Reserve empty wrist travel while the source tube is still supported.

        Reorders the existing native reservation, without a new capability gate.
        Use the current pose by default; home changes the cable sweep and is an
        explicit preparation option, not an automatic action beside a held tube.
        """
        turner = self.backends['turner']
        direction = turn_sign(operation, -turner.up, turner.up)
        if self.c.get('turner_home_before_reserve', False):
            self.step('turner', dict(kind='home'))
        self.step('turner', dict(kind='reserve_roll', direction=-direction,
                               angle_limit_deg=self.c['empty_rewind_deg']))
        return direction

    def execute(self,operation):
        self.report['operation']=operation
        try:
            resumed = getattr(self, 'c', {}).get('resume_preparation', False)
            if resumed:
                self.restore_preparation()
            else:
                self.prepare_scene()
            # Rearrangement already remeasures. Otherwise reuse the reviewed
            # stationary snapshot; do not spend another capture on the same pose.
            if not self.measurement_index:
                pictures=self.report.get('pictures',[])
                self.measure(pictures=pictures[-1] if pictures else None)
            if self.dry:
                return self.plan(operation)
            self.cleanup_needed=True
            direction = (turn_sign(operation, -self.backends['turner'].up,
                                   self.backends['turner'].up) if resumed
                         else self.prepare_turner(operation))
            if self.c.get('reviewed_holder_preparation'):
                self.review('holder pickup and relocation: establish upright hold inside turning reach',
                    dict(measurements=self.report['measurements'],instruction='Use existing measured holder grasp, lift and carry phases in its own frame, then review actual attachment and cap/holder clearance. Return held_after holder=true once verified.'))
            else:
                self.grasp('holder',self.run/'native-body.json',self.c['body_diameter_m'],
                           self.c['hold_effort_mNm'],self.c['holder_tilt_deg'])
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
            # How much of the opening angle has actually been turned, on the
            # task's own report and not only inside the loop's events.
            self.report['cap_rotation']=result.get('cap_rotation')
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

    def restore_preparation(self):
        """Restore a reviewed pre-loop interruption without replaying any action.

        Reuses the durable report and normal holder review/correction bridge.
        The caller supplies current held states and existing measurement paths;
        the next step captures again before choosing a correction. Last reviewed
        responses are evidence, never a queue of commands to redispatch.
        """
        self.report=json.loads((self.run/'report.json').read_text())
        self.steps=self.report['steps'];self.n=len(self.steps)
        self.held=dict(self.c['resume_held'])
        self.points=dict(self.c['resume_points'])
        self.reference_points=self.points.copy()
        self.measurement_index=max(1, len(list(self.run.glob('measurements-*')))
                                   +len(list(self.run.glob('cap-handoff-*'))))
        self.cleanup_needed=True
        self.report.setdefault('preparation_resumes',[]).append(dict(
            time_s=time.time(),held=dict(self.held),points=dict(self.points),
            note='Fresh review next; no previous action replayed'))
        self.save()

    def resume_loop(self, operation):
        """Resume a recorded pending loop using CapLoop.observe; replay no setup or stroke.

        Reuses the existing durable loop, reviews and cleanup. The caller ends the
        old waiting client first; leases and physical state remain unchanged.
        """
        self.report=json.loads((self.run/'report.json').read_text())
        self.steps=self.report['steps'];self.n=len(self.steps)
        self.held=dict(self.c['resume_held'])
        self.points=dict(self.c['resume_points']);self.cleanup_needed=True
        backend=LoopAdapter(self,operation,-1 if operation=='open' else 1)
        loop=CapLoop(backend,self.run/'turn-loop')
        try:
            loop.observe()
            result=loop.run_until(backend.reviewer,backend.stop_condition)
            self.report['loop']=result
            # How much of the opening angle has actually been turned, on the
            # task's own report and not only inside the loop's events.
            self.report['cap_rotation']=result.get('cap_rotation')
            self.report['task_condition_met']=bool(result.get('task_stop',{}).get('done'))
            if operation=='open' and self.report['task_condition_met']:
                self.target_move('turner','cap_destination',above=self.c['hover_m'],tilt_deg=self.c['turner_tilt_deg'])
                self.target_move('turner','cap_destination',above=self.c['cap_jaw_above_m'],tilt_deg=self.c['turner_tilt_deg'])
                self.review('removed cap supported top-up')
        except Exception as exc:
            self.report.update(error=str(exc),traceback=traceback.format_exc())
        finally:
            self.cleanup()
            self.report['final_review']=self.review('after: upright tube, cap state, other tubes unchanged, arms folded')
            self.report['end_s']=time.time();self.save()
        return self.report

    def plan(self,operation):
        routes=[('holder',self.run/'native-body.json',0.,self.c['holder_tilt_deg'])]
        # Per-arm opening has no turner target until the holder arrives. A dry
        # run cannot measure that future cap or borrow the holder's coordinate.
        for name,height_key in [('cap','hover_m'),('cap','cap_jaw_above_m'),
                                ('mouth','hover_m'),('mouth','seat_jaw_above_m')]:
            if name in self.points:
                routes.append(('turner',self.points[name],self.c[height_key],self.c['turner_tilt_deg']))
        for role,point,above,tilt in routes:self.target_move(role,point,above,tilt_deg=tilt)
        self.report['conditional_plan']=dict(body_hold_first=True,operation=operation,
            stroke_deg=self.c['stroke_deg'],total_deg=self.c['total_deg'],
            stop=('lift shows cap clear' if operation=='open' else
                  'angular shortfall and rising wrist load, then one lift showing the body come up with the cap'),
            lift=('after each stroke, still holding the cap' if operation=='open' else
                  'none while tightening; turn in place, then one lift once the turning says it may be home'),
            reset=reset_description(getattr(self.backends.get('turner'),'policy',None)),
            cleanup=['turner release/lift/park','holder release/retreat/park','both efforts 1000'],
            turner_measurement_after_holder_arrival='cap' not in self.points,
            note='Future contact paths replan from measured state; no dry-run actuator commands')
        self.save();return self.report


class LoopAdapter:
    """Adapt native phases to existing CapLoop, retaining raw receipts and views."""
    def __init__(self,task,operation,direction):
        self.task=task;self.native=task.backends['turner'];self.arm=self.native.arm
        self.operation=operation;self.policy=dict(self.native.policy,direction=direction)
        self.last_turn={}
        # CapLoop records every stroke in the shared cap-rotation ledger; keep
        # one record for the whole task rather than one per loop folder.
        # `cap_operation` lets that record say when a lift is the test.
        self.config=dict(arm=self.arm.name,cap_operation=operation,
                         cap_rotation_ledger=str(task.run/'cap_rotation.json'))

    def binding(self):return dict(arm=self.arm.name,operation=self.operation)
    def state(self):
        s=self.arm.state();s.update(axis=self.arm.tool_axis().tolist(),roll_deg=math.degrees(self.arm.q()[5]));return s
    def assert_unchanged(self,reference):pass  # Native server enforces lease/stop; no added refusal layer.
    def validate_state(self,state,setup,action):self.setup_data=setup
    def setup(self):
        # Between strokes the hand does not travel: the fingers open around the
        # cap, the wrist unwinds where the stroke ended and the same fingers
        # close again (Slack, 2026-12-11). `reset_lift_m` applies only to a run
        # that explicitly asks for the old lift reset (policy reset='lift').
        s=self.state()
        lift=self.task.c.get('reset_lift_m',0.) if reset_style(self.policy)==RESET_LIFT else 0.
        self.setup_data=dict(anchor_m=s['ee_xyz_m'],reset=reset_style(self.policy),
            hover_m=(np.asarray(s['ee_xyz_m'])+self.native.up*lift).tolist(),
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
        try:r=self.native.phase(dict(kind='turn',angle_deg=angle,pressing=True))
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
    def lift(self,goal):
        if self.task.c.get('reset_preserve_rotation', True):
            output=self.task.run/f'reset-path-{time.time_ns()}'
            action=dict(kind='recovery',phase='move',
                delta_m=(np.asarray(goal)-np.asarray(self.arm.ee())).tolist(),
                options=dict(duration_s=self.task.c.get('reset_duration_s',4.),verified_payload=False),
                output=str(output))
        else:action=dict(kind='move',flange_m=goal,axis=self.setup_data['axis'])
        return dict(ok=True,native=self.task.step('turner',action))
    def lower(self,goal):return self.lift(goal)
    def rewind_to_limit(self,angle):return dict(ok=True,native=self.task.step('turner',dict(kind='rewind',angle_deg=angle)))
    def regrasp(self):return dict(ok=True,native=self.task.step('turner',dict(kind='grip',ratio=0.,effort_mNm=self.task.c['cap_effort_mNm'])))
    def probe_free(self):
        """Still holding the cap, lift it PROBE_LIFT_M and measure: did it come up freely?"""
        c=self.task.c;lift=c.get('probe_lift_m',PROBE_LIFT_M)
        up=np.asarray(self.native.up,float);before=self.arm.state()
        self.task.step('turner',dict(kind='move',up_m=lift,pressing=True),'opening probe: lift while holding')
        after=self.arm.state()
        rose=float((np.asarray(after['ee_xyz_m'])-np.asarray(before['ee_xyz_m']))@up)
        load=float(np.max(np.abs(np.asarray(after['torque_Nm'][1:3])-np.asarray(before['torque_Nm'][1:3]))))
        free=(rose>=c.get('probe_free_rise',PROBE_FREE_RISE)*lift and
              load<c.get('probe_load_rise_Nm',PROBE_LOAD_RISE_NM))
        loaded=load>=c.get('probe_load_rise_Nm',PROBE_LOAD_RISE_NM)
        return dict(free=bool(free),commanded_m=lift,rose_m=rose,load_rise_Nm=load,
                    loaded=bool(loaded),
                    interpretation=('loaded' if loaded else 'free_candidate' if free else 'low_load_undertravel'),
                    before_ee_m=before['ee_xyz_m'],
                    gripper_before=before.get('gripper_ratio'),gripper_after=after.get('gripper_ratio'))

    def ledger(self,call,**fields):
        """Write to the shared cap-rotation record; never raise into the motion.

        `call` is a `cap_rotation_ledger` function. A record that cannot be
        written is reported on the task, exactly as the stroke accounting is.
        """
        try:
            return call(self.config['cap_rotation_ledger'],**fields)
        except Exception as exc:
            self.task.report.setdefault('cap_rotation_errors',[]).append(str(exc))
            return None

    def hold_body(self,closed):
        """Take the standing body again, or let it go for the lift test.

        Only the fingers move; the holder stays where it grasped, so the flask
        comes back down between the same pads and one close re-establishes the
        hold that resists the next stroke.
        """
        c=self.task.c
        action=(dict(kind='grip',ratio=0.,effort_mNm=c['hold_effort_mNm']) if closed
                else dict(kind='grip',ratio=self.task.opening('holder',c['body_diameter_m'])))
        self.task.step('holder',action,'closing check: '+('take the body again' if closed
                                                          else 'let the standing body go'))
        self.task.held['holder']=bool(closed)

    def confirm_closed_by_lift(self,result,decision,review):
        """The one lift of a tightening, at the moment the turning says it may be home.

        Slack, 2026-12-11, under the opening video: while closing, turn in place
        and do not lift; once it seems done, lift once. So nothing lifts between
        tightening strokes -- the cap sits on the mouth either way and a lift
        only takes the body off its support -- and here, where the stroke fell
        short against rising wrist load and the pictures showed seated threads
        and a still body, one lift asks the flask itself: a cap whose threads
        have taken hold brings the whole flask up with it.

        The body must be free to rise for that to mean anything, so a holder
        still gripping it opens first, and closes again on the same standing
        body if the cap turns out not to be home. With no reviewed support for
        letting go, the lift is not taken and the receipt says so instead of a
        lift that would only measure the holder's grip.

        The flask is set back down by its *measured* rise whatever the pictures
        say (a native contact or a reviewed correction may have changed the
        lift), and a reviewer who cannot tell leaves `done` false and the loop
        turning, rather than a closed cap being claimed.
        """
        c=self.task.c;lift=c.get('close_lift_m',CLOSE_LIFT_M)
        self.ledger(ledger_api.judge_ready,why=
            f"stroke fell {decision.get('shortfall_deg')} deg short with wrist rise "
            f"{decision.get('wrist_rise_Nm')} Nm; pictures show the cap seated and the body still")
        held=self.task.held.get('holder')
        if held and review.get('body_supported') is not True:
            close_lift=dict(skipped='the holder still grips the body and the review did not show it '
                            'standing on its own support; lifting would measure that grip, not the threads',
                            next='review the standing body, let the holder open, then lift once by the cap')
            self.task.report.setdefault('close_lifts',[]).append(close_lift)
            return dict(close_lift=close_lift)
        up=np.asarray(self.native.up,float)
        if held:
            self.hold_body(False)
        before=self.arm.state()
        self.task.step('turner',dict(kind='move',up_m=lift),'closing check: lift once, still holding the cap')
        after=self.arm.state()
        rose=float((np.asarray(after['ee_xyz_m'])-np.asarray(before['ee_xyz_m']))@up)
        lift_review=self.task.review('closing lift: did the body come up with the cap?',
            dict(result,lift=dict(commanded_m=lift,rose_m=rose),
                 instruction='Compare the body with its support in the current pictures. '
                 'body_came_up true only if the flask itself rose with the cap; false if it '
                 'stayed down (the cap is not home -- keep turning in place). Omit it if the '
                 'pictures do not show the body and its support.'))
        current=self.arm.state()
        risen=float((np.asarray(current['ee_xyz_m'])-np.asarray(before['ee_xyz_m']))@up)
        if risen>.0002:
            self.task.step('turner',dict(kind='move',up_m=-risen),'closing check: set the flask back down')
        came_up=lift_review.get('body_came_up')
        close_lift=dict(commanded_m=lift,rose_m=rose,lowered_m=risen,body_came_up=came_up,
                        holder_released=bool(held),review=lift_review)
        close_lift['cap_rotation']=self.ledger(ledger_api.record_lift,run=self.task.run.name,
            source=str(self.task.run),index=len(self.task.report.get('close_lifts',())),
            operation='close',commanded_m=lift,rose_m=rose,body_came_up=came_up)
        if held and came_up is not True:
            # Not home: the next stroke needs the body held again.
            self.hold_body(True)
        self.task.report.setdefault('close_lifts',[]).append(close_lift)
        return dict(done=came_up is True,close_lift=close_lift)

    def open_lift_test(self,result):
        """One opening cycle's lift test: lift while holding, look, come back down.

        The cycle a person in Slack asked for on 2026-12-11, under the
        "Opening the flask's cap" video:
        「開ける: その場で少し回す→掴んだまま上げる→上がらなかったら元の位置に
        戻る→開いて戻す→つかみなおす。カメラの確認はもちろんいつもする」 --
        turn a little where it stands, lift it still holding, and if it did not
        come up, go back to where it was turned, open, unwind and take it again.
        The stroke before this call did the turning in place; CapLoop's
        `in_place` reset does the opening, unwinding and regrasp after it. What
        happens here is the middle: the lift, the pictures, and the return.

        **The pictures are looked at every time** -- that is the last sentence
        of the comment, and it is the part this did not do: a probe whose load
        rose used to go straight back down with `review: skipped`, so a whole
        cycle passed with nobody looking. The only thing the load now decides is
        how far the lift goes: a cap that resists is not pulled the remaining
        centimetre, it is photographed where it is. The verdict comes from the
        pictures (`cap_clear_of_mouth`), not from the load classifier, and
        everything the lift measured goes into the shared cap-rotation ledger.

        Nothing here refuses a move: every branch lifts, reviews and returns.
        """
        probe=self.probe_free()
        commanded=probe['commanded_m']
        if not probe['loaded']:
            # Nothing resisted the first few millimetres: carry the retained
            # lift to the full height, so the pictures can show a cap clear of
            # the mouth rather than a cap still inside it.
            rest=self.task.c.get('open_lift_m',OPEN_LIFT_M)-probe['rose_m']
            if rest>0:
                self.task.step('turner',dict(kind='move',up_m=rest));commanded+=rest
        review=self.task.review(
            'opening lift: did the cap come up with the hand?',
            dict(result,probe=probe,instruction=(
                'The cap is still held and the hand has lifted '
                f"{'a few millimetres (it resisted)' if probe['loaded'] else 'clear'}. "
                'Report cap_clear_of_mouth: true only when the pictures show the cap away '
                'from the mouth, false when it is still on the threads or the flask came up '
                'hanging from it. Say so in body_came_up when the whole body rose, and in '
                'something_fell when anything -- a cap, a finger pad, a tube -- has left '
                'where it was since the last pictures. The hand returns to the turn position '
                'and the loop opens, unwinds and takes the cap again when the cap is not clear.')))
        done=review.get('cap_clear_of_mouth') is True
        # A native contact/backoff or a reviewed correction may have changed the
        # lift. Come back down by measured travel, not by what was requested.
        current=self.arm.state()
        risen=float((np.asarray(current['ee_xyz_m'])-np.asarray(probe['before_ee_m']))@self.native.up)
        returned=0.
        if not done and risen>PROBE_RETURN_M:
            # Seating the cap back on the mouth it resisted leaving is purposeful
            # pressure, exactly as the probe that lifted it was.
            back=dict(kind='move',up_m=-risen)
            if probe['loaded']:back['pressing']=True
            self.task.step('turner',back,'opening lift: it did not come up -- back to the turn position')
            returned=risen
        lift=dict(commanded_m=commanded,rose_m=risen,loaded=probe['loaded'],
                  cap_clear_of_mouth=review.get('cap_clear_of_mouth'),
                  body_came_up=review.get('body_came_up'),
                  something_fell=review.get('something_fell'),
                  returned_m=returned,probe=probe,review=review)
        lift['cap_rotation']=self.ledger(ledger_api.record_lift,run=self.task.run.name,
            source=str(self.task.run),index=len(self.task.report.get('open_lifts',())),
            operation='open',commanded_m=commanded,rose_m=risen,
            cap_clear_of_mouth=review.get('cap_clear_of_mouth'),
            body_came_up=review.get('body_came_up'),
            note=('loaded probe: lifted only the probe height' if probe['loaded'] else None))
        self.task.report.setdefault('open_lifts',[]).append(lift)
        return dict(done=done,probe=probe,review=review,open_lift=lift)

    def stop_condition(self,result,loop):
        if self.operation=='open':
            return self.open_lift_test(result)
        review=self.task.review('tightening stroke: inspect body, threads and load',
            dict(result,instruction='Report cap_seated, body_stationary and wrist_limit_cause. '
                 'Also body_supported: true when the body stands on its own support, so the '
                 'holder may open its fingers for the one lift that ends a tightening -- the '
                 'cap is only shown to be home when the flask comes up with it.'))
        peak=result.get('wrist_load',{}).get('peak_Nm',review.get('measured_wrist_peak_Nm',abs(result['after']['torque_Nm'][5])))
        decision=snug_observation(result['requested_angle_deg'],result['achieved_angle_deg'],
            result['before']['torque_Nm'][5],peak,
            self.task.c.get('snug_shortfall_deg',SNUG_SHORTFALL_DEG),
            self.task.c.get('snug_load_rise_Nm',SNUG_WRIST_RISE_NM))
        decision.update(review=review)
        decision['done']=decision['done'] and review.get('cap_seated') is True and review.get('body_stationary') is True and review.get('wrist_limit_cause') is not True
        if self.task.c.get('stop_condition'):
            decision=self.task.c['stop_condition'](result,review,decision)
        if decision.get('done'):
            # "もういいかな": everything so far says the cap may be home, so take
            # the one lift and let the flask answer (Slack, 2026-12-11). Until
            # here the loop has only turned in place.
            decision.update(self.confirm_closed_by_lift(result,decision,review))
        return decision


def open_cap(*,config,run,bridge,dry_run=False):
    """One call: current pictures, low hold, unscrew, lift, place cap, park."""
    return ThreadedTask(config,run,bridge,dry_run).execute('open')


def close_cap(*,config,run,bridge,dry_run=False):
    """One call: current pictures, low hold, loose-cap pickup, seat, tighten, park."""
    return ThreadedTask(config,run,bridge,dry_run).execute('close')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('operation',choices=['open','close'])
    p.add_argument('--config',required=True);p.add_argument('--run',required=True);p.add_argument('--dry-run',action='store_true');p.add_argument('--resume-loop',action='store_true')
    args=p.parse_args();config=json.loads(Path(args.config).read_text())
    fn=open_cap if args.operation=='open' else close_cap
    bridge=FileBridge(Path(args.run)/'bridge')
    result=(ThreadedTask(config,args.run,bridge).resume_loop(args.operation) if args.resume_loop
            else fn(config=config,run=args.run,bridge=bridge,dry_run=args.dry_run))
    print(json.dumps(dict(report=str(Path(args.run)/'report.json'),error=result.get('error'),done=result.get('task_condition_met'))))
