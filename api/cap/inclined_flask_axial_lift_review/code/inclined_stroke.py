"""One reviewed in-place stroke on a held inclined flask, with an axial lift.

find_api found turn-in-place (vertical lift) and two-arm-threaded-cap. Reuse
turn/regrip and the rotation ledger. Use reviewed_phase.js for the lifted
wrist and fixed images before deciding to remove or return and regrip.
Supervised hardware trial 2026-12-15. All lengths in mm except native fields.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
ROOT = next(p for p in Path(__file__).resolve().parents if (p/'hub/motion.py').exists())
sys.path[:0] = [str(ROOT), str(ROOT/'api/cap/turn-in-place'), str(Path(__file__).resolve().parents[2]/'cap_rotation')]
import turn_in_place as tip
import cap_rotation_ledger as ledger
from hub import clearance, identity
from hub.calibrate_tip import TableFrame
from hub.motion import Arm


def state(arm):
    return dict(geometry=clearance.jaw_point(arm), width=arm.gripper()*1000*arm.profile['gripper']['max_opening_m'],
                measured=arm.state())


def pull_point(pose, mm, outward=None):
    """Translate along a measured outward neck vector or opposite the tool axis."""
    direction = -np.asarray(pose['tool_axis']) if outward is None else np.asarray(outward)
    return np.array(pose['ee_m']) + direction/np.linalg.norm(direction)*mm/1000


def travel(run):
    """Compare both hands in the turner frame. Jaw separation is not thread travel."""
    sys.path.insert(0,str(ROOT/'api/move/top-down-reach'))
    from top_down_reach import arm_to_arm
    rows=[]
    for f in sorted(run.glob('*/report.json')):
        r=ledger.read(f)
        if not r.get('turn',{}).get('achieved_deg') or 'lifted' not in r:
            continue
        a,b=[r['seated'][k]['measured']['arm'] for k in ('body','cap')]
        t=arm_to_arm(a,b)
        def separation(s):
            g=r[s]
            p,q=[np.asarray(g[k]['geometry']['jaw_point_m']) for k in ('body','cap')]
            return 1000*(q-(t['transform']@np.r_[p,1])[:3])
        p,q=separation('seated'),separation('lifted')
        axial=(p-q)@r['seated']['cap']['geometry']['tool_axis']
        rows.append(dict(run=f.parent.name,camera=t['through_camera'],seated_mm=round(np.linalg.norm(p),2),
                         lifted_mm=round(np.linalg.norm(q),2),relative_lift_mm=round(float(axial),2)))
        print(rows[-1])
    ledger.save(run/'relative_travel.json',rows)


def run(cfg, phase, out, dry=False):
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
    end=observe('lifted')
    print('axial travel mm',round(float(np.subtract(start['jaw_point_m'],end['jaw_point_m']) @ start['tool_axis'])*1000,2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ('config','phase','output'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    if args.phase=='travel':
        travel(Path(args.output))
    else:
        run(ledger.read(args.config),args.phase,Path(args.output),args.dry_run)
