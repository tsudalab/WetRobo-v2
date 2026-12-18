"""Audit an ordered bottle360-out/360-back journey from measured receipts.

Created2026-10-22. Never counts an empty reset or the commanded angle. Object
attachment must be visually reviewed for each stroke; angle remains encoder
derived and is not independent bottle metrology. Partial strokes are retained.
"""
import argparse
import json
import math
from pathlib import Path


def summarize(spec):
    if spec['outbound_sign'] not in (-1,1) or not 0<spec['endpoint_tolerance_deg']<=1:
        raise ValueError('Signed outbound direction and bounded endpoint tolerance required')
    legs=spec.get('legs',['outbound','return'])
    if legs not in (['outbound'],['outbound','return']):raise ValueError('Choose outbound360 or outbound360 then return360')
    totals={leg:0. for leg in legs}
    seen=set();rows=[];phase='outbound'
    for item in spec['strokes']:
        path=Path(item['receipt'])
        if str(path.resolve()) in seen:raise ValueError('Duplicate stroke')
        seen.add(str(path.resolve()))
        receipt=json.loads(path.read_text())
        if receipt.get('counts_as_bottle_rotation') is False:raise ValueError('Empty reset cannot count')
        if not receipt.get('motion_attempted') or not receipt.get('profile_restored'):
            raise ValueError('Actual attempted turn with restored profile required')
        if item.get('body_corotation_reviewed') is not True or not item.get('image_evidence'):
            raise ValueError('Actual body attachment imagery required')
        result=receipt.get('result') or receipt.get('refusal_report') or {}
        angle=float(result['achieved_angle_deg'])
        if not math.isfinite(angle):raise ValueError('Finite measured angle required')
        leg=item['leg']
        if leg not in totals or (phase=='return' and leg!='return'):
            raise ValueError('Journey order violated')
        if leg=='return' and phase=='outbound':
            if abs(totals['outbound']-360)>spec['endpoint_tolerance_deg']:
                raise ValueError('Return begins before outbound360')
            phase='return'
        sign=spec['outbound_sign']*(1 if leg=='outbound' else -1)
        if angle*sign<0:raise ValueError('Opposite-direction stroke inside leg')
        totals[leg]+=angle*sign
        rows.append(dict(receipt=str(path),leg=leg,measured_wrist_angle_deg=angle,
                         tool_goal_reached=bool(result.get('reached'))))
    return dict(totals_deg=totals,remaining_deg={k:360-v for k,v in totals.items()},
        complete=all(abs(v-360)<=spec['endpoint_tolerance_deg'] for v in totals.values()),
        phase=phase,strokes=rows,
        limitation='Encoder angles with visually reviewed attachment; no independent bottle-angle measurement. Empty resets excluded.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    result=summarize(json.loads(a.manifest.read_text()))
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
