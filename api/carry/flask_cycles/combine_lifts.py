"""Combine measured contiguous lift stages without issuing motion, 2026-10-13.

Preserves first grasp pose and final measured outcome for attached-payload
geometry. Audit booleans are explicit conjunctions of retained native records,
not a new swept-path certification. Each source file is hash-bound.
"""
import argparse,copy,hashlib,json
from pathlib import Path
import numpy as np
from workflow import atomic_json

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def vec(value,n):
    result=np.asarray(value,dtype=float)
    if result.shape!=(n,) or not np.isfinite(result).all():raise ValueError('Finite measured vector required')
    return result

def combine(stages,up,tool_profile):
    if len(stages)<2:raise ValueError('At least two completed lift stages required')
    up=vec(up,3);length=np.linalg.norm(up)
    if length<1e-8:raise ValueError('Runtime vertical missing')
    up=up/length;arm=stages[0]['before']['arm'];continuity=[]
    for index,stage in enumerate(stages):
        if (stage.get('dispatch_attempted') is not True or stage.get('error') or
            stage.get('native_guard_fault') or stage.get('stop_requested') or not stage.get('motion')):
            raise ValueError('Every stage must be completed native motion without fault or stop')
        if (stage.get('path',{}).get('ok') is not True or stage.get('sweep',{}).get('ok') is not True or
            stage.get('pose',{}).get('valid') is not True):raise ValueError('Every native stage audit must pass')
        if stage['pose'].get('tool_profile')!=tool_profile:raise ValueError('Runtime tool profile differs from lift stage')
        if stage.get('settled_observation',{}).get('settled',True) is not True:raise ValueError('Lift did not settle')
        for state in (stage['before'],stage['after']):
            if state['arm']!=arm:raise ValueError('Mixed physical arms')
            vec(state['q_rad'],6)
            if not np.isfinite(state['gripper_ratio']):raise ValueError('Finite aperture required')
        before=vec(stage['jaw_before']['jaw_point_m'],3);after=vec(stage['jaw_after']['jaw_point_m'],3)
        measured=float((after-before)@up)
        reported=float(stage['measured_jaw_retreat']['vertical_m'])
        if not np.isfinite(reported) or measured<=0 or abs(measured-reported)>.001:
            raise ValueError('Positive measured native jaw rise must agree with stage telemetry')
        times=[stage['image_before']['frame_unix_s'],stage['image_after']['frame_unix_s']]
        if not np.isfinite(times).all() or times[1]<times[0]:raise ValueError('Ordered native image evidence required')
        if index:
            previous=stages[index-1]
            qgap=float(np.max(abs(vec(previous['after']['q_rad'],6)-vec(stage['before']['q_rad'],6))))
            aperture=abs(previous['after']['gripper_ratio']-stage['before']['gripper_ratio'])
            if qgap>.0015 or aperture>.01:raise ValueError('Lift stage continuity broken')
            if times[0]<previous['image_after']['frame_unix_s']:raise ValueError('Lift stages out of chronological order')
            continuity.append({'max_q_change_rad':qgap,'aperture_change_ratio':aperture,
                'q_tolerance_rad':.0015,'aperture_tolerance_ratio':.01,
                'jaw_reading_gap_m':float(np.linalg.norm(before-vec(previous['jaw_after']['jaw_point_m'],3)))})
    first,last=stages[0],stages[-1]
    delta=vec(last['jaw_after']['jaw_point_m'],3)-vec(first['jaw_before']['jaw_point_m'],3)
    rise=float(delta@up)
    result={'kind':'derived_contiguous_native_lifts','action':'retreat','dispatch_attempted':True,
        'derived_evidence_only':True,'hardware_actions_by_combiner':False,
        'before':copy.deepcopy(first['before']),'after':copy.deepcopy(last['after']),
        'jaw_before':copy.deepcopy(first['jaw_before']),'jaw_after':copy.deepcopy(last['jaw_after']),
        'image_before':copy.deepcopy(first['image_before']),'image_after':copy.deepcopy(last['image_after']),
        'motion':{'kind':'completed_native_stages','stages':[copy.deepcopy(s['motion']) for s in stages]},
        'measured_jaw_retreat':{'vertical_m':rise,'lateral_m':float(np.linalg.norm(delta-up*rise)),
            'delta_robot_m':delta.tolist(),'runtime_vertical_unit':up.tolist(),
            'requested_vertical_m':sum(float(s['measured_jaw_retreat'].get('requested_vertical_m',0)) for s in stages)},
        'continuity':continuity,'native_stages':copy.deepcopy(stages),
        'limitation':'Measured jaw travel is not object lift proof; current grasp/silhouette still needs review.'}
    for key,passed in (('pose','valid'),('path','ok'),('sweep','ok')):
        result[key]={passed:all(s[key][passed] is True for s in stages),
            'kind':'conjunction_of_original_native_stage_results',
            'stages':[copy.deepcopy(s[key]) for s in stages]}
    result['pose']['tool_profile']=copy.deepcopy(tool_profile)
    for key in ('before_observation',):
        if key in first:result[key]=copy.deepcopy(first[key])
    for key in ('settled_observation','after_at_executor_return'):
        if key in last:result[key]=copy.deepcopy(last[key])
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--reports',type=Path,nargs='+',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();stages=[json.loads(path.read_text()) for path in a.reports]
    arm=stages[0]['before']['arm']
    profile_path=a.hub_root/'arms'/(arm+'.json');profile=json.loads(profile_path.read_text())
    result=combine(stages,profile['frame']['vertical_m'],profile['tool'])
    result['source_reports']=[{'path':str(path.resolve()),'sha256':sha(path)} for path in a.reports]
    result['runtime_arm_profile']={'path':str(profile_path.resolve()),'sha256':sha(profile_path)}
    if a.output.exists():raise FileExistsError('Never overwrite combined lift evidence')
    atomic_json(a.output,result)
    print(json.dumps({'report':str(a.output.resolve()),'measured_jaw_retreat':result['measured_jaw_retreat'],
        'continuity':result['continuity'],'hardware_actions':False}))

if __name__=='__main__':main()
