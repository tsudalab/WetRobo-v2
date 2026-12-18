"""Archive-only closure/lift evidence summary, checked 2026-10-12.

Reports native closure holding and measured jaw lift; image interpretation is a
separate observer assertion, never inferred from opening or FK. No RPC/motion.
"""
import argparse
import json
from pathlib import Path

import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('alignment','close','lift','post_views','output'):
        p.add_argument('--'+name.replace('_','-'),type=Path,required=True)
    p.add_argument('--descents',type=Path,nargs='+',required=True)
    a=p.parse_args()
    read=lambda path:json.loads(path.read_text())
    align,close,lift,views=map(read,(a.alignment,a.close,a.lift,a.post_views))
    native=Path(close['gripper_result']['log'])
    rows=[json.loads(s) for s in native.read_text().splitlines() if s.strip()]
    commands=[r for r in rows if r.get('phase')=='gripper_command']
    observed=[r for r in rows if 'q' in r and 'torque_Nm' in r]
    q=np.asarray([r['q'] for r in observed]);held=np.asarray([r['held_q'] for r in commands])
    result={'sources':{name:str(getattr(a,name)) for name in ('alignment','close','lift','post_views')},
        'alignment':{'before':align['before_alignment'],'after':align['after_alignment'],
                     'jaw_drift_mm':1000*align['jaw_drift_m']},
        'descents':[],
        'closure':{'native_log':str(native),'held_command_range_rad':np.ptp(held,axis=0).tolist(),
                   'observed_joint_range_rad':np.ptp(q,axis=0).tolist(),
                   'ramp_elapsed_s':close['gripper_result']['command_ramp_elapsed_s'],
                   'measured_ratio':close['measured_ratio'],'empty_baseline_ratio':close['empty_baseline_ratio'],
                   'load_guard_fault':close['contact_load']['fault'],
                   'late_joint_change_to_lift_start_rad':(np.asarray(lift['before']['q_rad'])-np.asarray(close['after']['q_rad'])).tolist()},
        'lift':{'jaw_displacement':lift['measured_jaw_retreat'],
                'opening_before':lift['before']['gripper_ratio'],'opening_after':lift['after']['gripper_ratio'],
                'load_guard_fault':lift['contact_load']['fault'],
                'public_position_residual_mm':lift['motion']['residual_mm'],
                'within_requested_position_tolerance':lift['motion']['within_tolerance']},
        'post_lift_views':views.get('frames'),
        'visual_evidence_status':'Requires separate image review; opening and jaw displacement alone do not establish object lift.',
        'limitation':'One supervised sequence only. No zero-pose replay, relocated-object trial, calibrated contact force or payload stability certification.'}
    for path in a.descents:
        doc=read(path);operation=doc.get('operation',doc)
        result['descents'].append({'source':str(path),'status':operation.get('status'),
            'measured_at_stop':operation.get('measured_at_stop'),
            'closure_height_prediction':operation.get('plan',{}).get('closure_height_prediction'),
            'table_contact_confirmed':operation.get('table_contact_confirmed',False)})
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
