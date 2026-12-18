"""Concrete guarded WetRobo adapter for a fixed supported-cap cycle, 2026-10-22.

Uses runtime calibration, tool geometry, roll capability and an existing owned
lease. Does not register actuators, change profiles, cache obstacle exemptions,
or replace native execution guards. No hardware replay qualified yet.
"""
from contextlib import nullcontext
import base64
import copy
import math
from pathlib import Path
import sys
import time
import numpy as np
from cap_loop import digest


class StageRefused(RuntimeError):
    def __init__(self,message,report):
        super().__init__(message);self.report=report


DEFAULTS=dict(direction=1,stroke_limit_deg=360.,lift_m=.04,position_tolerance_m=.004,
    pointing_tolerance_deg=5.,axis_tolerance_deg=2.,angle_tolerance_deg=1.,
    review_joint_tolerance_rad=.005,aperture_tolerance=.02,open_ratio=.98,
    segment_duration_s=1.,grip_duration_s=1.,max_cycles=12,
    margin_m=.01,timeout_s=120.)


def accepted_detection(result):
    """Native find_object returns candidates, including rejected matches."""
    return any(item.get('accepted') is True for item in result.get('found',[]))


def require_calibration(vision,camera):
    """Use the native Nx3 transform contract, including its registration gate."""
    return vision.to_robot(camera,np.zeros((1,3)))


def empty_hover_target(anchor,axis,down,jaw,lift_m,deviation_deg):
    """Preserve the lifted jaw goal while tilting an empty hand away from down."""
    if not math.isfinite(deviation_deg) or not 0<deviation_deg<=20:
        raise ValueError('Reviewed hover deviation must be in (0,20] degrees')
    axis=np.asarray(axis,float);axis/=np.linalg.norm(axis)
    down=np.asarray(down,float);down/=np.linalg.norm(down)
    jaw=np.asarray(jaw,float)
    if np.linalg.norm(jaw[:2])>1e-8 or jaw[2]<=0:
        raise ValueError('Axial jaw offset required for compensated hover')
    tangent=axis-down*(axis@down)
    if np.linalg.norm(tangent)<1e-6:raise ValueError('Reviewed tilt direction required at vertical')
    tangent/=np.linalg.norm(tangent)
    theta=math.acos(np.clip(axis@down,-1,1))+math.radians(deviation_deg)
    proposed=down*math.cos(theta)+tangent*math.sin(theta)
    jaw_goal=np.asarray(anchor)+axis*jaw[2]-down*lift_m
    return dict(hover_m=(jaw_goal-proposed*jaw[2]).tolist(),hover_axis=proposed.tolist())


class HubBackend:
    @classmethod
    def from_config(cls,config):
        # Select the tested native executor before Arm inserts another checkout.
        # Continuous mode fails closed when this public capability is unavailable.
        if config.get('roll_mode', 'goal') == 'continuous':
            sys.path.insert(0,config.get('workspace_root',str(Path(__file__).resolve().parents[3])))
            import rollout.right_joint_motion
        sys.path.insert(0,config['hub_root'])
        from hub.motion import Arm
        from hub import identity,leases
        token=identity.load_token(config['arm'])
        if not token or not leases.check(config['arm'],token):raise RuntimeError('Existing own lease required; no implicit startup motion')
        return cls(Arm(config['arm'],token=token),config,token)

    def __init__(self,arm,config,token):
        self.arm=arm;self.config=copy.deepcopy(config);self.token=token
        if config.get('roll_mode','goal') not in ('goal','continuous'):
            raise ValueError('roll_mode must be goal or continuous')
        self.policy=dict(DEFAULTS,**config.get('policy',{}))
        p=self.policy
        if set(p)!=set(DEFAULTS) or p['direction'] not in (-1,1) or type(p['direction']) is not int:
            raise ValueError('Unknown policy or invalid direction')
        if any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in p.values()):
            raise ValueError('Finite numerical policy required')
        bounds={'stroke_limit_deg':(2,360),'lift_m':(.01,.08),'position_tolerance_m':(.0001,.008),
            'pointing_tolerance_deg':(.1,21),'axis_tolerance_deg':(.1,5),'angle_tolerance_deg':(.1,1),
            'review_joint_tolerance_rad':(.0001,.005),'aperture_tolerance':(.001,.03),
            'open_ratio':(.95,1),'segment_duration_s':(1,10),'grip_duration_s':(.5,10),
            'max_cycles':(1,100),'margin_m':(.001,.1),'timeout_s':(1,300)}
        if any(not lo<=p[k]<=hi for k,(lo,hi) in bounds.items()) or type(p['max_cycles']) is not int:
            raise ValueError('Policy outside supported range')
        if not config.get('scene_key') or not str(config.get('envelope_review','')).strip():
            raise ValueError('Current scene identity and reviewed complete cycle envelope required')
        if p['pointing_tolerance_deg']>5 and config.get('task_kind')!='locked_supported_body':
            raise ValueError('Lid opening/closing requires directly-above pointing')
        if p['axis_tolerance_deg']>2 and config.get('task_kind')!='locked_supported_body':
            raise ValueError('Wider cycle return tolerance is only for reviewed locked-body trials')
        if not config.get('self_labels') or not config.get('target_contact_labels'):
            raise ValueError('Explicit reviewed robot self parts and cap contact identities required')
        if set(config['self_labels']) & set(config['target_contact_labels']):
            raise ValueError('Self and target identities must be distinct')
        cameras=config.get('cameras')
        if (not isinstance(cameras,list) or not cameras
                or any(not isinstance(v,str) or not v.strip() for v in cameras)
                or len(set(cameras))!=len(cameras) or config['camera'] not in cameras):
            raise ValueError('Select distinct review cameras including the motion camera')
        self.artifacts=Path(config['artifacts']);self.artifacts.mkdir(parents=True,exist_ok=True)
        work=Path(config.get('workspace_root',Path(__file__).resolve().parents[3]))
        sys.path.insert(0,str(work/'experiments/molmo_er_grasp'))
        from validate_pose import plan_reviewed_approach, audit_sweep
        from hub import clearance,leases,registry,vision
        from hub.tool_roll import _roll_reference
        self.plan_pose,self.audit_sweep=plan_reviewed_approach,audit_sweep
        self.clearance,self.leases,self.registry=clearance,leases,registry
        # Runtime proof of axis/sign and registered command limits; read-only.
        try:
            _,_,_,self.sign,_=_roll_reference(arm)
        finally:arm._fk_pose(arm.q())
        # Reject withdrawn/unregistered transforms using the hub's own gate.
        require_calibration(vision,config['camera'])

    def binding(self):
        cameras=self.config['cameras']
        calibration={}
        for camera in cameras:
            path=self.registry.ROOT/'registry/calibration'/f'{camera}.json'
            calibration[camera]=digest(path.read_text()) if path.exists() else None
        live_profile=next(a for a in self.registry.arms() if a['name']==self.arm.name)
        return digest(dict(arm=live_profile,calibration=calibration,
            scene_key=self.config['scene_key'],camera=self.config['camera'],cameras=cameras,
            self_labels=self.config['self_labels'],target_labels=self.config['target_contact_labels'],
            task_kind=self.config.get('task_kind'),
            path_check_enabled=self.clearance.path_check_enabled(),
            roll_mode=self.config.get('roll_mode','goal'),
            empty_hover_deviation_deg=self.config.get('empty_hover_deviation_deg',0),
            precision=self.config.get('precision_policy'),envelope_review=self.config['envelope_review']))

    def _lease(self):
        if not self.leases.check(self.arm.name,self.token):raise RuntimeError('Own lease lost')
        self.leases.renew(self.arm.name,self.token)

    def state(self):
        state=self.arm.state()
        state['roll_deg']=float(math.degrees(self.arm.q()[5])*self.sign)
        state['axis']=self.arm.tool_axis().tolist()
        return state

    def setup(self):
        self._lease();s=self.state();p=self.policy
        selection=self.arm.maximum_tool_roll(p['direction'],angle_limit_deg=p['stroke_limit_deg'])
        up=-np.asarray(self.arm.down_axis(),float);up/=np.linalg.norm(up)
        pointing=self._angle(s['axis'],-up)
        empty=self.arm.profile['gripper']['empty_closed_ratio']
        if (pointing>p['pointing_tolerance_deg'] or not empty+.02<s['gripper_ratio']<.9):
            raise RuntimeError(f'Start requires reviewed supported grasp: downward={pointing:.3f}deg '
                               f'(tolerance={p["pointing_tolerance_deg"]}), '
                               f'aperture={s["gripper_ratio"]}, empty={empty}')
        forward=s['roll_deg']+selection['angle_deg']
        registered_span=math.degrees(selection['command_interval_rad'][1]-selection['command_interval_rad'][0])
        reverse=forward-p['direction']*min(p['stroke_limit_deg'],registered_span)
        lo,hi=sorted(math.degrees(v)*self.sign for v in selection['command_interval_rad'])
        # Numerical inset only (one microradian), not a changed hardware limit.
        # Avoid crossing an exact bound after radian/degree round trips.
        inset=math.degrees(1e-6)
        forward=float(np.clip(forward,lo+inset,hi-inset))
        reverse=float(np.clip(reverse,lo+inset,hi-inset))
        setup=dict(anchor_m=s['ee_xyz_m'],hover_m=(np.asarray(s['ee_xyz_m'])+up*p['lift_m']).tolist(),
            axis=s['axis'],initial_roll_deg=s['roll_deg'],roll_start_deg=reverse,roll_end_deg=forward,
            closed_ratio=s['gripper_ratio'],maximum_selection=selection,hardware=True,
            limit_meaning='Endpoints of this reviewed interval within registered command bounds, not a hard-stop search')
        deviation=self.config.get('empty_hover_deviation_deg',0)
        if deviation:
            setup.update(empty_hover_target(setup['anchor_m'],setup['axis'],-up,
                self.arm.profile['tool']['jaw_point_link6_m'],p['lift_m'],deviation))
        return setup

    @staticmethod
    def _angle(a,b):
        a=np.asarray(a);b=np.asarray(b)
        return float(np.degrees(np.arccos(np.clip(a@b/np.linalg.norm(a)/np.linalg.norm(b),-1,1))))

    def assert_unchanged(self,reference):
        s=self.state();p=self.policy
        if (max(abs(a-b) for a,b in zip(s['q_rad'],reference['q_rad']))>p['review_joint_tolerance_rad']
                or abs(s['gripper_ratio']-reference['gripper_ratio'])>.01+1e-12):
            raise RuntimeError('Measured pose/aperture changed since last stage/review')

    def validate_state(self,state,setup,action):
        self._lease();self.setup_data=setup;p=self.policy
        if not state['inside_workspace'] or state['torque_headroom_Nm']<=0:
            raise RuntimeError('Invalid live workspace/load state')
        expected_axis=setup.get('hover_axis',setup['axis']) if action in ('rewind','lower') else setup['axis']
        if self._angle(state['axis'],expected_axis)>p['axis_tolerance_deg']:
            raise RuntimeError('Pointing drift outside original cycle envelope')
        point=setup['hover_m'] if action in ('rewind','lower') else setup['anchor_m']
        if np.linalg.norm(np.asarray(state['ee_xyz_m'])-point)>p['position_tolerance_m']:
            raise RuntimeError('Position drift outside original cycle envelope')
        if action in ('turn','release'):
            if abs(state['gripper_ratio']-setup['closed_ratio'])>p['aperture_tolerance']:
                raise RuntimeError('Grasp width changed; inspect attachment')
        elif state['gripper_ratio']<.95:
            raise RuntimeError('Empty open gripper required for reset/reapproach')
        lo,hi=sorted((setup['roll_start_deg'],setup['roll_end_deg']))
        if not lo-p['angle_tolerance_deg']<=state['roll_deg']<=hi+p['angle_tolerance_deg']:
            raise RuntimeError('Wrist left reviewed interval')
        if action in ('lower','close') and abs(state['roll_deg']-setup['roll_start_deg'])>p['angle_tolerance_deg']:
            raise RuntimeError('Empty reset endpoint not reached')

    def _roll(self,angle,loaded):
        p=self.policy;labels=list(self.config['self_labels'])
        if loaded:labels+=self.config['target_contact_labels']
        with self.arm.attached_payload(aperture_tolerance=p['aperture_tolerance']) if loaded else nullcontext():
            common=dict(camera=self.config['camera'],ignore=labels,
                tolerance_deg=p['angle_tolerance_deg'],endpoint_review=self.config['envelope_review'],
                margin_m=p['margin_m'],precision_policy=self.config.get('precision_policy'))
            if self.config.get('roll_mode','goal')=='continuous':
                result=self.arm.roll_tool_continuous(angle,duration_s=p['segment_duration_s'],
                    aperture_tolerance=p['aperture_tolerance'],**common)
            else:
                result=self.arm.roll_tool_by(angle,segment_duration_s=p['segment_duration_s'],
                    timeout_s=p['timeout_s'],margin_review=self.config['envelope_review'],**common)
        if not result.get('reached'):raise StageRefused('Angular endpoint not reached',result)
        return dict(ok=True,hardware_motion=True,achieved_angle_deg=result['achieved_angle_deg'],
            counts_as_bottle_rotation=loaded,native=result)

    def turn_to_limit(self,angle):return self._roll(angle,True)
    def rewind_to_limit(self,angle):return self._roll(angle,False)

    def release(self):
        result=self.arm.grip(self.policy['open_ratio'],duration_s=self.policy['grip_duration_s'])
        if self.arm.gripper()<.95:raise StageRefused('Opening did not complete; do not lift',result)
        return dict(ok=True,hardware_motion=True,native=result)

    def plan_empty_hover(self,setup,max_deviation_deg):
        """Plan an empty jaw-preserving lift; retain the original loaded anchor."""
        if not math.isfinite(max_deviation_deg) or not 0<max_deviation_deg<=20:
            raise ValueError('Empty hover deviation must be positive and at most20deg')
        self._lease()
        if self.arm.gripper()<.95:
            raise RuntimeError('Only a verified empty open gripper can change hover pointing')
        down=np.asarray(self.arm.down_axis(),float);down/=np.linalg.norm(down)
        axis=np.asarray(setup['axis'],float);axis/=np.linalg.norm(axis)
        jaw=np.asarray(self.arm.profile['tool']['jaw_point_link6_m'],float)
        jaw_goal=np.asarray(setup['anchor_m'])+axis*jaw[2]-down*self.policy['lift_m']
        candidates=[]
        for deviation in sorted(set([min(5.,max_deviation_deg),min(10.,max_deviation_deg),max_deviation_deg])):
            hover=empty_hover_target(setup['anchor_m'],axis,down,jaw,self.policy['lift_m'],deviation)
            proposed=np.asarray(hover['hover_axis']);goal=np.asarray(hover['hover_m'])
            plan=self.plan_pose(self.arm,goal,proposed,solver='position_axis')
            candidates.append(dict(deviation_deg=deviation,goal_m=goal.tolist(),axis=proposed.tolist(),plan=plan))
            if plan['valid']:
                return dict(hover_m=goal.tolist(),hover_axis=proposed.tolist(),
                            empty_hover_plan=dict(candidates=candidates,selected_deviation_deg=deviation,
                                jaw_goal_m=jaw_goal.tolist(),hardware_motion=False))
        raise StageRefused('No feasible empty hover in reviewed cone',dict(candidates=candidates,hardware_motion=False))

    def _move(self,goal,approach):
        arm=self.arm;p=self.policy
        axis=self.setup_data['axis'] if approach else self.setup_data.get('hover_axis',self.setup_data['axis'])
        labels=list(self.config['self_labels'])+self.config['target_contact_labels']
        plan=self.plan_pose(arm,np.asarray(goal),axis,solver='position_axis')
        output=self.artifacts/f'sweep-{time.time_ns()}'
        path=self.clearance.check_path(arm,[goal],camera=self.config['camera'],ignore=labels,margin_m=p['margin_m']) if plan['valid'] else {'ok':False}
        sweep=self.audit_sweep(arm,plan,self.config['camera'],False,labels,output,margin_m=p['margin_m']) if plan['valid'] else {'ok':False}
        report=dict(plan=plan,path=path,sweep=sweep,hardware_motion=False)
        if not plan['valid'] or not path['ok'] or not sweep['ok']:
            raise StageRefused('Fresh native/articulated path refused',report)
        if (max(abs(a-b) for a,b in zip(arm.q(),plan['start_q']))>.0015
                or abs(arm.gripper()-plan['opening_ratio'])>.002):
            raise StageRefused('Pose changed after path planning',report)
        with arm.tabletop_contact('approach') if approach else nullcontext():
            report['hardware_motion']=True
            report['native']=arm.move_to(goal,tool_axis=axis,solver='position_axis',passes=1,
                                        tolerance_m=p['position_tolerance_m'])
        if (not report['native']['within_tolerance'] or
                self._angle(arm.tool_axis(),axis)>p['axis_tolerance_deg']):
            raise StageRefused('Translation endpoint outside cycle tolerance',report)
        report['ok']=True;return report

    def lift(self,goal):return self._move(goal,False)
    def lower(self,goal):return self._move(goal,True)

    def regrasp(self):
        with self.arm.tabletop_contact('approach'):
            result=self.arm.grip(0.,duration_s=self.policy['grip_duration_s'])
        ratio=self.arm.gripper();empty=self.arm.profile['gripper']['empty_closed_ratio']
        if ratio<=empty+.02 or abs(ratio-self.setup_data['closed_ratio'])>self.policy['aperture_tolerance']:
            raise StageRefused('Closure outside observed cap-width band',result)
        return dict(ok=True,hardware_motion=True,native=result,measured_ratio=ratio,
            limitation='Width is a continuity signal, not independent opposing-contact proof')

    def hold(self):return self.arm.hold()

    def capture(self,output):
        from hub.multiview import snapshot_all
        d=snapshot_all(arm=self.arm.name,cameras=self.config['cameras'],output=output)
        if not d.get('stationary') and not d.get('unavailable_cameras'):
            # One fresh read after settling; never relax the snapshot criterion.
            time.sleep(.3)
            d=snapshot_all(arm=self.arm.name,cameras=self.config['cameras'],output=Path(output)/'settled')
        if not d.get('stationary') or d.get('unavailable_cameras'):
            raise RuntimeError('Complete stationary review capture unavailable')
        result=dict(snapshot=d['snapshot'],cameras=[v['camera'] for v in d['frames']],
            captured_s=min(v['frame_unix_s'] for v in d['frames']),
            path_check_enabled=self.clearance.path_check_enabled())
        if Path(output).name.endswith('-start') and result['path_check_enabled']:
            from hub.mcp_server import tool_find_object
            from hub import identity
            result['self_masks']=[]
            for index,label in enumerate(self.config['self_labels']):
                found=tool_find_object(dict(camera=self.config['camera'],name=label))
                encoded=found.pop('image_base64',None)
                if encoded is None:raise RuntimeError('Actual self-part overlay unavailable')
                raw=base64.b64decode(encoded);name=f'cycle-self-{time.time_ns()}-{index}.jpg'
                local=Path(output)/name;local.write_bytes(raw)
                member=identity.current_member() or 'operator'
                published=self.registry.ROOT/'state/analysis'/member
                published.mkdir(parents=True,exist_ok=True);(published/name).write_bytes(raw)
                result['self_masks'].append(dict(name=label,found=accepted_detection(found),
                    detection=found,image=str(local.resolve()),url=f'{self.registry.MONITOR_URL}/analysis/{member}/{name}'))
            self.assert_unchanged(d['after'])
        return result
