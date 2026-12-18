"""One reviewed in-place stroke on a held inclined flask, with an axial lift.

find_api found turn-in-place (vertical lift) and two-arm-threaded-cap. Reuse
turn/regrip and the rotation ledger. Use reviewed_phase.js for the lifted
wrist and fixed images before deciding to remove or return and regrip.
Supervised hardware trial 2026-12-15. All lengths in mm except native fields.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import threading
import time
import json
from pathlib import Path
import sys

import numpy as np
ROOT = next(p for p in Path(__file__).resolve().parents if (p/'hub/motion.py').exists())
sys.path[:0] = [str(ROOT), str(ROOT/'api/cap/turn-in-place'), str(ROOT/'api/move/top-down-reach'),
                str(Path(__file__).resolve().parents[2]/'cap_rotation')]
import top_down_reach
import turn_in_place as tip
import cap_rotation_ledger as ledger
from hub import clearance, identity
from hub.calibrate_tip import TableFrame
from hub.motion import Arm, WatchStop


def state(arm):
    return dict(geometry=clearance.jaw_point(arm), width=arm.gripper()*1000*arm.profile['gripper']['max_opening_m'],
                measured=arm.state())


def pull_point(pose, mm, outward=None):
    """Translate along a measured outward neck vector or opposite the tool axis."""
    direction = -np.asarray(pose['tool_axis']) if outward is None else np.asarray(outward)
    return np.array(pose['ee_m']) + direction/np.linalg.norm(direction)*mm/1000


def lift_travel(report):
    """Measure both jaw displacements, projecting on the commanded pull axis."""
    before, after = report['seated'], report['lifted']
    def jaw(row, hand):
        return np.asarray(row[hand]['geometry']['jaw_point_m']) * 1000
    cap, body = [jaw(after, k) - jaw(before, k) for k in ('cap', 'body')]
    axis = np.asarray(report.get('outward_robot', -np.asarray(before['cap']['geometry']['tool_axis'])))
    axis = axis / np.linalg.norm(axis)
    result = dict(cap_mm=round(float(np.linalg.norm(cap)), 2),
                  body_mm=round(float(np.linalg.norm(body)), 2),
                  axial_mm=round(float(cap @ axis), 2))
    mapping = top_down_reach.arm_to_arm(before['body']['measured']['arm'], before['cap']['measured']['arm'])
    transform = mapping['transform']
    result.update(camera=mapping['through_camera'], relative_lift_mm=None)
    if transform is not None:
        relative = cap - transform[:3, :3] @ body
        start = jaw(before, 'cap') - transform[:3, :3] @ jaw(before, 'body') - 1000*transform[:3, 3]
        result.update(seated_mm=round(float(np.linalg.norm(start)), 2),
                      lifted_mm=round(float(np.linalg.norm(start + relative)), 2),
                      relative_lift_mm=round(float(relative @ axis), 2))
    return result


def travel(run):
    """Include turn-free probes and reuse the calibration observed during each lift."""
    rows=[]
    for f in sorted(run.glob('*/report.json')):
        r=ledger.read(f)
        if r.get('dry_run') or 'seated' not in r or 'lifted' not in r:
            continue
        rows.append(dict(run=f.parent.name, **(r.get('travel') or lift_travel(r))))
        print(rows[-1])
    ledger.save(run/'relative_travel.json',rows)


def paired_targets(seated, axis, body_to_cap, distance, apart):
    """Transform a common lift or opposing neck vectors to the two local frames."""
    direction = np.asarray(axis, float) / np.linalg.norm(axis)
    axes = dict(cap=direction, body=body_to_cap[:3,:3].T @ direction * (-1 if apart else 1))
    return {role: pull_point(seated[role]['geometry'], distance, vec).tolist()
            for role, vec in axes.items()}


def torque_peaks(record):
    """Per-joint absolute peaks measured during a reviewed paired draw, N m."""
    return {k:np.max(np.abs([row['tau'] for row in run['rows'] if row['tau'] is not None]),axis=0)
            for k,run in record['runs'].items()}


def load_change(tau, baselines):
    """Largest signed departure from the supplied stationary readings."""
    change = np.asarray(tau)-np.atleast_2d(baselines)
    i,j = np.unravel_index(np.abs(change).argmax(),change.shape)
    return int(j+1),float(change[i,j]),int(i)


def wrist_gap(snapshot, camera, x, shoulder_band, rim_band, half_width=4):
    """Projected px between a reviewed dark shoulder seam and pink rim.

    The observation supplies display rotation. Use narrow reviewed bands along
    one column strip. Occlusion, a moving viewpoint or different neck rotation
    prevent conversion to axial millimetres. No vision calibration is changed.
    """
    from PIL import Image
    frame = next(row for row in snapshot['frames'] if row['camera']==camera)
    with Image.open(frame['raw']) as pic:
        rgb = np.asarray(pic.rotate(-frame['display_rotated_cw_deg'],expand=True),float)
    line = np.median(rgb[:,x-half_width:x+half_width+1,:3],axis=1)
    a,b = shoulder_band
    shoulder = a + int(np.argmin(line[a:b].mean(axis=1)))
    red = line[:,0]-line[:,1:].mean(axis=1)
    a,b = rim_band
    rim = a + int(np.argmax(red[a+3:b+3]-red[a-3:b-3]))
    return dict(url=frame['url'],column=x,shoulder=shoulder,rim=rim,gap_px=rim-shoulder)


def last_command(report):
    """Reconstruct the final sampled setpoint and actual jaw travel via FK only.

    Compare with each hand's initial reading. The observer may have stopped
    before a pre_step sample was sent. This is not a force or cap-gap estimate.
    """
    result = {}
    for role,run in report['runs'].items():
        name = report['seated'][role]['measured']['arm']
        a = Arm(name,token=identity.load_token(name))
        def pose(q):
            return a._fk_pose(np.array(q,float)).rotation().as_matrix()
        ref = report['seated'][role]
        local = pose(ref['measured']['q_rad']).T @ np.subtract(
            ref['geometry']['jaw_point_m'],ref['geometry']['ee_m'])
        def jaw(q):
            return np.array(a.fk(np.array(q,float)))[:3] + pose(q) @ local
        first,last = run['rows'][0],run['rows'][-1]
        result[role] = dict(t=last['t'],torque_Nm=last['tau'],phase=last['phase'],
                            width_mm=last['width'], **{key+'_mm':np.round(
                            (jaw(last[key])-jaw(first['q']))*1000,3).tolist()
                            for key in ('command','q')})
    return result


def shoulder_path(reference, transform, axis, up, distances, angles, rotation):
    """Plan jaw-centred rocking across the neck and a table-parallel shoulder stop.

    find_api found inclined axial translations and separate payload reorientation.
    This adds paired asymmetric targets to those operations. Each angle is absolute
    from the reviewed entry grip. Distances in mm are cumulative from that grip.
    """
    from scipy.spatial.transform import Rotation
    outward = axis / np.linalg.norm(axis)
    across = np.cross(up, outward)
    across /= np.linalg.norm(across)
    flat = np.cross(across, up)
    cap = reference['cap']['geometry']
    jaw = np.array(cap['jaw_point_m'])
    offset = jaw-np.array(cap['ee_m'])
    points, rots, holder = [], [], []
    for (back, draw), angle in zip(distances,angles,strict=True):
        turn = Rotation.from_rotvec(np.deg2rad(angle)*across).as_matrix()
        points.append((jaw + outward*draw/1000 - turn@offset).tolist())
        rots.append((turn@rotation).tolist())
        holder.append(pull_point(reference['body']['geometry'],back,
                                 -transform[:3,:3].T@flat).tolist())
    return {'body':(holder,dict(preserve_rotation=True)), 'cap':(points,dict(tool_rotations=rots))}


def paired(cfg, out, dry):
    """One reviewed simultaneous translation. find_api found vertical moves
    and turn-in-place, neither measuring both hands in paired motion.
    Reference is the current grasp's lift endpoint for cumulative draw goals.
    Run via reviewed_phase.js with captureBefore and review every step.
    """
    out.mkdir(parents=True)
    names = {'body':cfg['holder'], 'cap':cfg['arm']}
    robots = {k:Arm(n,token=identity.load_token(n)) for k,n in names.items()}
    frame = TableFrame(robots['cap'])
    basis = np.array([frame.forward,frame.left,frame.up])
    shoulder = cfg['mode']=='shoulder'
    apart = cfg['mode']=='apart' or shoulder
    axis = np.asarray(cfg['axis_table']) @ basis
    mapping = top_down_reach.arm_to_arm(names['body'],names['cap'])
    def observe():
        return {k:state(a) for k,a in robots.items()}
    start = observe()
    reference = (ledger.read(out.parent/cfg['reference']/'report.json')[cfg.get('reference_phase','lifted')]
                 if 'reference' in cfg else start)
    goals = paired_targets(reference,axis,mapping['transform'],cfg.get('distance_mm',0),apart)
    if 'reference' in cfg:
        for k,a in robots.items():
            ref = reference[k]['geometry']
            requested_jaw = np.asarray(ref['jaw_point_m']) + np.subtract(goals[k],ref['ee_m'])
            goals[k] = clearance.grasp_target(a,requested_jaw)['ee_target_m']
    paths = {k:([g],dict(preserve_rotation=True)) for k,g in goals.items()}
    baselines = None
    if shoulder:
        prior = ledger.read(out.parent/cfg['baseline_file'])
        baselines = {k:[prior[k]['tau'],reference[k]['measured']['torque_Nm']] for k in names}
        rotation = robots['cap']._fk_pose(np.asarray(reference['cap']['measured']['q_rad'])).rotation().as_matrix()
        paths = shoulder_path(reference,mapping['transform'],axis,frame.up,
                              cfg['distances_mm'],cfg['angles_deg'],rotation)
        goals = {k:p[0][-1] for k,p in paths.items()}
    plans = {k:a.plan_path(paths[k][0],**paths[k][1]) for k,a in robots.items()}
    report = dict(dry_run=dry,seated=start,reference=reference,outward_robot=axis,
                  goals=goals,plans=plans,config=cfg,baselines_Nm=baselines)
    def save():
        ledger.save(out/'report.json',tip._jsonable(report))
    save()
    for k,plan in plans.items():
        print(k, 'valid',plan['valid'],'width',start[k]['width'],'delta mm',
              np.round((np.array(goals[k])-start[k]['geometry']['ee_m'])*1000,2),
              'end',str(plan.get('stages', [{}])[-1:])[:380],flush=True)
    if dry or not all(p['valid'] for p in plans.values()):
        return
    ready = threading.Barrier(2)
    stop = threading.Event()
    def worker(k):
        rows = []
        result = dict(rows=rows)
        try:
            a = Arm(names[k],token=identity.load_token(names[k]))
            def watch(q,command,tau,phase):
                width = a.gripper()*a.profile['gripper']['max_opening_m']*1000
                rows.append(dict(t=time.time(),phase=phase,width=width,tau=tau,
                                 q=q,command=command))
                if baselines is not None and tau is not None:
                    joint,change,index = load_change(tau,baselines[k])
                    rows[-1].update(joint=joint,rise=change,baseline_index=index)
                    if abs(change)>=cfg['rise_Nm']:
                        stop.set()
                        raise WatchStop(f'{k} J{joint} change {change:.3f} Nm')
                if guard.fault:
                    stop.set()
                    raise WatchStop(k+' '+guard.fault)
                if stop.is_set():
                    raise WatchStop('paired arm stopped')
            with a.attached_payload() as guard, (a.pressing() if apart else nullcontext()):
                ready.wait()
                with a.watching(watch):
                    result['motion']=a.move_path(paths[k][0],**paths[k][1],
                                                 duration_s=cfg['duration_s'])
                if result['motion'].get('status')=='contact':
                    stop.set()
                result['attachment']=guard.report()
        except Exception as exc:
            ready.abort()
            stop.set()
            result.update(error=str(exc)[:800],motion=getattr(exc,'motion_report',None))
        return result
    with ThreadPoolExecutor(2) as pool:
        work={k:pool.submit(worker,k) for k in robots}
        report['runs']={k:f.result() for k,f in work.items()}
    report['lifted']=observe()
    save()
    for k,r in report['runs'].items():
        motion=r.get('motion') or {}
        print(k,r.get('error'),motion.get('status'),motion.get('stream'),
              'end width',report['lifted'][k]['width'])
        samples=[row for row in r['rows'] if row['tau'] is not None]
        if samples:
            torques=np.array([row['tau'] for row in samples])
            if baselines is not None:
                peak=max(samples,key=lambda row:abs(row['rise']))
                print(k,'peak J',peak['joint'],'rise',peak['rise'],'Nm',peak['tau'])
            print(k,'min/max Nm',torques.min(0).round(3),torques.max(0).round(3),
                  'width range',np.round(np.percentile([row['width'] for row in samples],[0,100]),2))
    report['travel']=lift_travel(report)
    report['total']=lift_travel(dict(report,seated=reference))
    print('step',report['travel'],'from reference',report['total'])
    save()


def run(cfg, phase, out, dry=False):
    if phase=='paired':
        return paired(cfg,out,dry)
    arm, holder = [Arm(n, token=identity.load_token(n)) for n in (cfg['arm'],cfg['holder'])]
    camera = cfg['camera']
    out.mkdir(parents=True)
    report = dict(phase=phase, dry_run=dry)
    def save(key, value):
        report[key] = value
        ledger.save(out/'report.json',tip._jsonable(report))
    def observe(key):
        row = dict(cap=state(arm),body=state(holder))
        save(key,row)
        print(key, row['cap']['geometry'], 'widths',row['cap']['width'],row['body']['width'],flush=True)
        return row['cap']['geometry']
    def translate(name, p):
        pts=[np.asarray(p).tolist()]
        if dry:
            result=arm.plan_path(pts,preserve_rotation=True)
        else:
            result=arm.move_path(pts,preserve_rotation=True,duration_s=cfg['probe_s'])
        save(name,result)
        print(name,{k:result[k] for k in ('valid','status','contact','residual_mm') if k in result},flush=True)
        return result
    start=observe('before')
    if 'previous' in cfg:
        prev=ledger.read(out.parent/cfg['previous']/'report.json')
        save('review',cfg['review'])
        if not dry and cfg.get('relative') is not None:
            ledger.credit_stroke(out.parent/ledger.CAP_LEDGER,cfg['previous']+'#0',cfg['relative'])
        if phase in ('next','reset','rewind'):
            if phase != 'rewind':
                back=translate('return',prev['seated']['cap']['geometry']['ee_m'])
                if back.get('status')=='contact':
                    observe('after_contact')
                    return
            if not dry:
                available=arm.maximum_tool_roll(1,angle_limit_deg=abs(prev['turn']['achieved_deg']))
                save('rewind_plan',available)
                grip=tip.regrip(arm,-available['angle_deg'],cfg['diameter_mm'],camera,cfg['effort_mNm'])
                save('regrip',grip)
                print('regrip',str(grip)[:550],flush=True)
                start=observe('regripped')
                if not grip.get('holding') or not grip['turned_back'].get('achieved_deg'):
                    return
            if phase in ('reset','rewind'):
                return
    if phase in ('next','stroke'):
        if dry:
            plan=arm.plan_tool_roll(-abs(cfg['angle_deg']),camera)
            save('roll_plan',plan)
            print('roll',plan['ok'],plan.get('joint6_roll_sign'))
        else:
            turn=tip.turn(arm,-abs(cfg['angle_deg']),camera,cfg['turn_s'])
            save('turn',turn)
            print('turn',str(turn)[:600],flush=True)
            save('rotation',ledger.record_turn(out.parent/ledger.CAP_LEDGER,run=out.name,arm=arm.name,
                 operation='open',opening_direction=-1,achieved_deg=turn['achieved_deg'],requested_deg=turn['asked_deg']))
            if turn.get('error') or not turn['achieved_deg']:
                observe('after_error')
                return
    start=observe('seated')
    outward=None
    if 'neck_out_table' in cfg:
        frame=TableFrame(arm)
        outward=np.array(cfg['neck_out_table']) @ np.array([frame.forward,frame.left,frame.up])
        save('outward_robot',outward)
    translate('probe',pull_point(start,cfg['lift_mm'],outward))
    observe('lifted')
    if not dry:
        save('travel',lift_travel(report))
        print('jaw travel', report['travel'], 'Review cap clearance in the images. '
              'Holder follow alone cannot establish thread engagement.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--config')
    for name in ('phase','output'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    if args.phase=='travel':
        travel(Path(args.output))
    elif args.phase=='last_command':
        rows=last_command(ledger.read(args.config))
        print(rows)
        ledger.save(Path(args.output),rows)
    elif args.phase=='gaps':
        out=Path(args.output)
        results=[wrist_gap(ledger.read(out.parent/file),**picks)
                 for file,picks in ledger.read(args.config).items()]
        ledger.save(out,results)
        print(results)
    elif not args.config:
        parser.error('--config is needed for arm phases')
    else:
        run(ledger.read(args.config),args.phase,Path(args.output),args.dry_run)
