"""Conservative transfer-trial accounting; created 2026-10-13.

Input reviews cite actual images and fresh object observations. An unfinished
or unverified trial stays in the denominator. Robot travel is reported separately
from object displacement; setup and review latency are not actuator speed.
"""
import argparse,json,math
from pathlib import Path
import numpy as np


def verified(review, key):
    item=review.get(key,{})
    return item.get('observed') is True and bool(item.get('evidence'))


def summarize(trials):
    rows=[]
    grasps={}
    for trial in trials:
        for attempt in trial.get('grasp_attempts',[]):
            if attempt['id'] in grasps:raise ValueError('Grasp attempt must not be counted twice')
            grasps[attempt['id']]=attempt
        predicates={k:verified(trial,k) for k in ('lift','supported_release','fresh_relocalization','regrasp_lift')}
        complete=all(predicates.values())
        row={'id':trial['id'],'verified_success':complete,'predicates':predicates,
             'interventions':trial.get('interventions',[]),
             'status':trial.get('status','verified_success' if complete else 'unverified_or_incomplete')}
        paths=trial.get('source_observation'),trial.get('destination_observation')
        if all(paths):
            observations=[json.loads(Path(v).read_text()) for v in paths]
            if observations[0]['camera']!=observations[1]['camera'] or not np.allclose(
                observations[0]['camera_to_robot_rotation'],observations[1]['camera_to_robot_rotation'],atol=1e-6) or not np.allclose(
                observations[0]['camera_origin_robot_m'],observations[1]['camera_origin_robot_m'],atol=1e-6):
                raise ValueError('Object comparison requires unchanged accepted calibration')
            stamps=[[v['frame_unix_s'] for v in o['target_observations']] for o in observations]
            if min(stamps[1])<=max(stamps[0]):raise ValueError('Destination must be a newer observation')
            centres=[np.mean([v['target_robot_m'] for v in o['target_observations']],axis=0) for o in observations]
            up=np.asarray(observations[1]['profile']['frame']['vertical_m']);up=up/np.linalg.norm(up)
            delta=centres[1]-centres[0];vertical=float(delta@up)
            row['object_reference_displacement']={'delta_m':delta.tolist(),'horizontal_m':float(np.linalg.norm(delta-up*vertical)),
                'vertical_m':vertical,'reference':observations[1]['object'],
                'limitations':'Height-plane hypotheses and calibration error remain; not full object-pose metrology.'}
        durations=[]
        for path in trial.get('recordings',[]):
            r=json.loads(Path(path).read_text())
            durations.append({'recording':path,'elapsed_s':r['elapsed_s'],'exit_code':r['exit_code'],
                              'url':r['url'],'post_cleanup_frame':r['post_cleanup_frame']})
        row['primitive_durations']=durations
        row['recorded_primitive_total_s']=sum(v['elapsed_s'] for v in durations)
        row['elapsed_note']='Includes preflight/cleanup; excludes gaps for implementation and visual reviews.'
        rows.append(row)
    n=len(rows);k=sum(r['verified_success'] for r in rows)
    interval=None
    if n:
        z=1.96;p=k/n;den=1+z*z/n
        centre=(p+z*z/(2*n))/den
        spread=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
        interval=[max(0,centre-spread),min(1,centre+spread)]
    grasp_successes=sum(a.get('lift_observed') is True and bool(a.get('evidence')) for a in grasps.values())
    return {'attempts':n,'verified_complete_cycles':k,'verified_fraction':k/n if n else None,
            'grasp_attempts':len(grasps),'visually_successful_grasps':grasp_successes,
            'grasp_verified_fraction':grasp_successes/len(grasps) if grasps else None,
            'wilson_95_interval':interval,'interval_note':'Descriptive only: adaptive supervised trials are not independent reliability certification.',
            'portability_status':'single bench; no independent new-site replay','grasp_records':list(grasps.values()),'trials':rows}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--reviews',type=Path,nargs='+',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();result=summarize([t for path in a.reviews for t in json.loads(path.read_text())['trials']])
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
