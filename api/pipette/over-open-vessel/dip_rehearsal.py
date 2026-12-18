"""Reviewed tray rehearsal, 2026-12-18. New measurements and named receipts per run.

find_api selected cap_cycle for turning, over_open_vessel for working-end
geometry and stand_return for hook travel. A full routes.back after dipping
would repeat the descent. Return by reviewed waypoints above the rim instead.
Distances in this runner are mm in the carrier's TableFrame unless a native
cap command is explicitly used. Never operates the pipette controls.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import numpy as np
import over_open_vessel as vessel
from over_open_vessel import bench
WORK = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(WORK/'cap/supported-cap-loop/scripts'),
                str(WORK/'carry/right-bottle-from-reviewed-cap/scripts')]
import cap_cycle as cap
import stand_return as stand
from study import tic, dump, read, at, vision
from hub.motion import Arm
from hub.clearance import grasp_target, check_path


def survey(hand, folder, points, camera_only=False):
    """Coarse planning only. Use upright pixels from a saved fixed RGB-D snapshot."""
    meta = read(folder/'report.json')
    cam = meta['camera']
    data = np.load(folder/'frame.npz')
    intr = SimpleNamespace(**dict(zip(('fx','fy','cx','cy'),data['intrinsics'])))
    h,w = data['rgb'].shape[:2]
    depth = data['depth']
    H,W = depth.shape
    result = {}
    for name,uv in points.items():
        u,v = uv
        if meta['rotation_cw_deg'] == 270:
            u,v = w-1-v,u
        elif meta['rotation_cw_deg'] == 90:
            u,v = v,h-1-u
        x,y = int(u*W/w),int(v*H/h)
        patch = depth[max(y-1,0):y+2,max(x-1,0):x+2]
        sample = patch[np.isfinite(patch) & (patch>0)]
        if not len(sample):
            result[name] = None
            continue
        z = np.median(sample)
        _,d = tic.ray(np.eye(4),intr,[u,v])
        point = d*z/d[2]
        result[name] = dict(camera_mm=(1000*point).round(1), depth_mm=(1000*np.percentile(sample,[0,50,100])).round(1))
        if not camera_only:
            p = vision.to_robot(cam,np.array([point]),arm=hand.name)[0]
            result[name]['table_mm'] = (hand.table(p)*1000).round(1)
    return dict(points=result,frame_s=meta['frame_s'],camera=cam,pose=hand.pose())


def endpoints(cfg):
    """Derive axial jaw poses from observed rim, liquid plane and measured payload."""
    a = SimpleNamespace(**cfg)
    up = bench.unit(a.mouth_axis)
    rim = np.asarray(a.mouth_mm,float)
    a.insert_mm = (rim[2]-a.surface_mm+a.immersion_mm)/up[2]
    a.grip_up_mm = 0  # end_mm is measured from the actual grasp
    points = vessel.mouth_poses(rim/1000,up,a,a.pitch)
    points['exit'] = points['hover']
    return points


def stand_poses(cfg):
    a = SimpleNamespace(**cfg)
    axis,line,_ = vessel.frame(a.grip_az,cfg.get('grip_pitch',0))
    forward,_,up = stand.basis(np.array([0.,0.,1.]),axis)
    grip = vessel.grip_on_stand(np.asarray(a.grip_mm)/1000,a.end_mm,a.grip_az,0)
    lifted = grip + up*a.lift_mm/1000
    return {k:(p,axis,line) for k,p in (
        ('approach',grip-forward*a.back_mm/1000), ('around',grip),
        ('lifted',lifted), ('pulled',lifted-forward*a.back_mm/1000))}


def side_reading(uv, origin_uv, ref_uv, span_mm):
    """Projected distance along a reviewed reference in one side view, for comparison only."""
    line=np.subtract(ref_uv,origin_uv)
    return float(np.subtract(uv,origin_uv)@line/(line@line)*span_mm)


def lead_trace(points):
    """Visible bow and extra path in one view, in pixels. Hidden cable is unmeasured."""
    p=np.asarray(points,float)
    chord=p[-1]-p[0]
    length=np.linalg.norm(chord)
    path=np.linalg.norm(np.diff(p,axis=0),axis=1).sum()
    normal=np.array([-chord[1],chord[0]])/length
    return dict(chord_px=length,excess_px=path-length,bow_px=np.max(np.abs((p-p[0])@normal)))


def lead_review(root, *, baseline, raised, camera, end_uv, cap_uv, cap_height_mm,
                trace=None, lateral_offset_mm=0):
    """Offline estimate of remaining travel to the mouth, independent of cable length.

    Intersect the end ray with a vertical plane through the gripper in the
    recorded level frame. Supply a measured lateral offset if available.
    """
    folder=root/raised
    before=read(root/baseline/'feedback.json')
    after=read(folder/'feedback.json')
    cam=cap.tb.camera(folder,camera)
    origin,direction=cap.tb.ray(cam,end_uv)
    y=read(folder/'pose.json')['tip'][1]+lateral_offset_mm
    end=origin+direction*((y-origin[1])/direction[1])
    crown=cap.tb.plane(cap.tb.ray(cam,cap_uv),cap_height_mm)
    out=dict(end_estimate_mm=end,cap_estimate_mm=crown,
             remaining_horizontal_cm=np.linalg.norm((end-crown)[:2])/10,
             end_plane_offset_mm=lateral_offset_mm,
             jaw_rise_mm=(after['after']['jaw'][2]-before['after']['jaw'][2])*1000)
    if trace is not None:
        out['visible_segment']=lead_trace(trace)
    if 'external_Nm' in before and 'external_Nm' in after:
        out['external_change_Nm']=np.subtract(after['external_Nm'],before['external_Nm'])
    return out


def stand_review(root,dest,cfg,feedback):
    """Track against the initial view and isolate movement since the lead-test grip."""
    ref=root/'stand_view'
    if dest==ref or not (ref/'feedback.json').exists():
        return {}
    req=read(dest/'request.json')
    opts=req['request']
    closing=(opts.get('phase')=='lead' and opts['action']=='aperture'
             and opts['width_mm'] < req['before']['width_mm'])
    baseline=root/'stand_grip.json'
    tracks=cfg['stand_tracks']
    grip=None
    if not closing and baseline.exists():
        saved=read(baseline)
        if saved['tracks']==tracks:
            grip=saved['id']
    tracking=dest/'tracking'
    tracking.mkdir(exist_ok=True)
    link=tracking/'pre'
    if not link.exists():
        link.symlink_to(ref.resolve(),target_is_directory=True)
    immediate=read(root/grip/'tracking/shift.json') if grip else None
    shifts=cap.tb._track_frame(tracking,dest,tracking,cfg,tracks,None,immediate)
    if closing:
        dump(baseline,dict(id=dest.name,tracks=tracks))
    report=dict(shift_px={k:v.get('delta_px',v.get('error')) for k,v in shifts.items()},
                torque_Nm=feedback['load'],external_Nm=feedback.get('external_Nm'))
    report['support_motion']={}
    for key,row in shifts.items():
        relative={k:v for k,v in row.items() if 'relative_to_' in k}
        if relative:
            report['support_motion'][key]=relative
    if grip:
        report['grip_reference']=grip
        report['since_grip_px']={
            k:np.subtract(v['delta_px'],immediate[k]['delta_px']) for k,v in shifts.items()
            if 'delta_px' in v and 'delta_px' in immediate.get(k,{})}
        before=read(root/grip/'feedback.json')
        if 'external_Nm' in before and 'external_Nm' in feedback:
            report['external_change_Nm']=np.subtract(feedback['external_Nm'],before['external_Nm'])
        # Compare carry stages to the first raised view as well as to the grip.
        # The hook can rebound when unloaded. Keep signed vectors for review.
        raised=saved.get('raised')
        if (not raised and opts.get('phase')=='lead' and
                (opts['action']=='lifted' or opts.get('loaded')) and
                feedback['after']['jaw'][2] > before['after']['jaw'][2]):
            raised=dict(id=dest.name,motion=report['support_motion'])
            dump(baseline,dict(saved,raised=raised))
        if raised:
            report['lift_reference']=raised['id']
            report['since_lift_px']={
                key:np.subtract(value,raised['motion'][key][field])
                for key,fields in report['support_motion'].items()
                for field,value in fields.items()
                if field.startswith('drift_relative_to_') and field in raised['motion'].get(key,{})}
    return report


def observed_end(pose, cfg):
    """Forward-project the held end from measured grip feedback, independent of requested pose."""
    axis,closing = np.array(pose['axis']),np.array(pose['closing'])
    basis=np.column_stack([axis,closing,np.cross(axis,closing)])
    e=np.asarray(cfg['end_mm'],float)
    tip=np.asarray(pose['jaw'])*1000 + basis@(e+bench.unit(e)*cfg['tip_length_mm'])
    up=bench.unit(cfg['mouth_axis'])
    delta=tip-cfg['mouth_mm']
    return dict(tip_mm=tip,above_rim_mm=delta@up, lateral_mm=delta-up*(delta@up),
                below_surface_mm=cfg['surface_mm']-tip[2])


def preview(hand,cfg):
    targets = {}
    if 'grip_mm' in cfg:
        targets.update(stand_poses(cfg))
    if 'mouth_mm' in cfg:
        targets.update(endpoints(cfg))
    out = {}
    for k,(p,axis,line) in targets.items():
        r = hand.plan(p,axis,line,at='jaw')
        out[k] = dict(jaw_mm=1000*p,**r)
        if r['q'] and k in ('hover','inside','exit'):
            q=np.array(r['q'])
            B=hand.B.T @ hand.arm._fk_pose(q).rotation().as_matrix() @ hand.site_axes
            pose=dict(jaw=hand.table(hand.arm.fk(q))+B[:,0]*hand.jaw_m,axis=B[:,0],closing=B[:,1])
            out[k]['predicted']=observed_end(pose,cfg)
    return out


def cap_step(root, action, opts, carrier):
    """The cap stays gripped across the handoff. All native cap offsets use level mm."""
    folder=root/'cap'
    opening=action=='open'
    config=dict(opts['layout']) if opening else read(folder/'mouth_state.json')['config']
    config.update(opts.get('update',{}))
    if 'top' in config:
        config['top']=np.asarray(config['top'])
    arms={'holder':carrier,'arm':Arm(config['arm'])}
    cycle=cap.TrayCycle(folder, config, cap.console_review, arms, resume_mouth=not opening)
    if opening:
        cycle.open_bottle()
        return cycle.log['opening_s']
    if action=='close':
        return cycle.close_bottle(opts)['closing_s']
    if action=='aside':
        cycle.position(opts['id'],opts['route'])
    if action=='unbrace':
        name='handoff_'+opts['id']
        cycle.move(name,'holder',width=1000*cap.tb.gripper_maximum_m(carrier))
        cycle.look(name,'upright')
        cycle.reference=None
        cycle.position(opts['id']+'out',opts['route'],'holder')
    if action=='rebrace':
        cycle.position(opts['id']+'in',opts['route'],'holder')
        cycle.move(opts['id'],'holder',width=config['brace']['width'],effort=config['brace']['effort'])
        cycle.look(opts['id'],'flex')
    return {k:cap.tb.holder_reading(a.name) for k,a in arms.items()}


def progress(root):
    """Recover named steps from receipts. Never replay a dispatched move to recover a photograph."""
    records=[]
    for req in root.glob('*/request.json'):
        row=read(req)
        if 'request' not in row:
            continue
        opts=row['request']
        finished=root/(opts['id']+'.json')
        records.append(dict(id=opts['id'],phase=opts.get('phase','preflight'),start=row['start'],
                            motion_receipt=(req.parent/'result.json').exists(),
                            seconds=read(finished)['seconds'] if finished.exists() else None))
    records.sort(key=lambda r:r['start'])
    phases={}
    for rec in records:
        key=rec['phase']
        entry=phases.setdefault(key,dict(start=rec['start'],steps=[],command_s=0))
        entry['steps'].append(rec['id'])
        entry['command_s']+=rec['seconds'] or 0
        entry['elapsed_s']=rec['start']-entry['start']+(rec['seconds'] or 0)
    return dict(phases=phases,last=records[-1] if records else None)


def step(root,cfg,hand,opts,execute):
    """One reviewed block per request. A unique id keeps interrupted dispatches visible."""
    action=opts['action']
    phase=opts.get('phase','preflight')
    dest=root/opts['id']
    target=None
    if action in ('approach','around','lifted','pulled'):
        target=stand_poses(opts['geometry'])[action]
    elif action in ('hover','inside','exit'):
        target=endpoints(opts['geometry'])[action]
    elif action=='waypoint':
        axis,line,_=vessel.frame(opts['az'],opts['pitch'])
        target=np.array(opts['jaw_mm'])/1000,axis,line*opts.get('sign',1)
    if not execute and action!='look':
        if target is None:
            return dict(phase=phase,action=action,motion=False)
        return hand.plan(*target,at='jaw')
    dest.mkdir()
    dump(dest/'request.json',dict(request=opts,start=time.time(),before=hand.pose()))
    if target is not None:
        p,axis,line=target
        goal=hand.robot(hand._flange(p,axis,'jaw')-hand.learned_sag())
        dump(dest/'path_check.json',check_path(hand.arm,[goal],camera=cfg.get('fixed','head')))
        with_payload=opts.get('loaded',action in ('lifted','pulled','hover','inside','exit'))
        from contextlib import nullcontext
        with hand.arm.attached_payload() if with_payload else nullcontext():
            result=hand.go(p,axis,line,at='jaw',duration_s=opts['seconds'],tries=0)
        if action=='exit':
            time.sleep(opts['drip_s'])
    elif action=='shift':
        result=hand.shift(np.asarray(opts['delta_mm'])/1000,opts['seconds'])
    elif action in ('open','aside','unbrace','rebrace','close'):
        result=cap_step(root,action,opts,hand.arm)
    elif action=='aperture':
        result=hand.grip_mm(opts['width_mm'],opts.get('seconds',1),opts.get('effort'))
    elif action=='mark':
        from hub import routes
        routes.MARKS=root/'marks'
        result=routes.mark(hand.name,opts['mark'],hand.arm)
    elif action=='stand':
        params=dict(hub_root=str(bench.ROOT),arm=hand.name,marks_dir=str(root/'marks'),**opts['params'])
        result=stand.run(params,opts['operation'],dest/'hook',False)
    elif action=='park':
        result=Arm(cfg[opts['role']]).park()
    elif action=='look':
        result={}
    else:
        raise ValueError(action)
    dump(dest/'result.json',result)
    after=hand.pose()
    if 'mouth_mm' in opts.get('geometry',{}):
        result['inferred_end']=observed_end(after,opts['geometry'])
    feedback=dict(after=after,load=hand.arm.torque(),tool=grasp_target(hand.arm,hand.robot(after['jaw'])))
    if cfg.get('stand_tracks'):
        expected=hand.arm._expected_torque()
        if expected:
            feedback['external_Nm']=(np.asarray(feedback['load'])-expected(hand.arm.q())).round(3)
    if (root/'cap/mouth_state.json').exists():
        feedback['cap_arm']=cap.tb.holder_reading(cfg['arm'])
    dump(dest/'feedback.json',feedback)
    cams=opts.get('cams',cfg['cams'])
    at(hand.arm,dest,cams,1)
    if cfg.get('stand_tracks'):
        result['stand']=stand_review(root,dest,cfg,feedback)
        dump(dest/'result.json',result)
    pictures=[str(dest/(cam+'0.png')) for cam in cams]
    if action in ('look','waypoint','lifted','pulled','hover','inside','exit') or phase in ('lead','return'):
        cap.sheet(dest,cams)
        pictures.insert(0,str(dest/'review.jpg'))
    return dict(phase=phase,action=action,result=result,after=after,pictures=pictures)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('setup',type=Path)
    parser.add_argument('--lead-review',type=json.loads,help='Offline review of saved lift images and feedback (JSON)')
    parser.add_argument('--execute',action='store_true')
    a=parser.parse_args()
    if a.lead_review is not None:
        report=lead_review(a.root,**a.lead_review)
        dump(a.root/'lead_review.json',dict(inputs=a.lead_review,report=report))
        print(json.dumps(bench.jsonable(report)))
        return
    cfg=read(a.setup)
    a.root.mkdir(parents=True,exist_ok=True)
    hand=bench.Hand(Arm(cfg['holder']))
    last=progress(a.root)['last']
    print('RESUME',last,flush=True)
    first_look=a.execute and last is None and not (a.root/'cap').exists()
    while True:
        try:
            if first_look:
                first_look=False
                print('Inspect the pipette connector, lead over the hook, stand and tip before opening.',flush=True)
                opts=dict(id='stand_view',phase='preflight',action='look')
            else:
                opts=json.loads(input())
            tag=opts['id']
            start=time.time()
            if 'trace' in opts:
                result=lead_trace(opts['trace'])
            elif 'survey' in opts:
                result=survey(hand, Path(opts['survey']),opts['points'],opts.get('camera_only',False))
            elif 'side' in opts:
                result={k:side_reading(p,**opts['side']) for k,p in opts['points'].items()}
            elif 'plan' in opts:
                result=preview(hand,opts['plan'])
            else:
                result=step(a.root,cfg,hand,opts,a.execute)
            receipt=dict(request=opts,result=result,start=start,seconds=time.time()-start)
            dump(a.root/(tag+'.json'),receipt)
            dump(a.root/'progress.json',progress(a.root))
            print(json.dumps(bench.jsonable(result)),flush=True)
        except EOFError:
            break
        except Exception:
            import traceback
            traceback.print_exc()
        print('REVIEW',flush=True)


if __name__ == '__main__':
    main()
