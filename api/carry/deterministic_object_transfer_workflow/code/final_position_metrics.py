"""Read-only three-position cap metrology with provenance, 2026-10-13.

Compares matched ray/plane estimates under one explicit height hypothesis.
Reports image-pair scatter separately from return error; neither quantifies
systematic calibration/height error. Does not read or move the arm or take a lease.
"""
import argparse,json,time
from pathlib import Path
import numpy as np
from plan_return_leg import summarize,file_hash
from workflow import atomic_json

def displacement(start,end,up):
    delta=np.asarray(end)-np.asarray(start);vertical=float(delta@up);horizontal=delta-up*vertical
    return {'delta_robot_m':delta.tolist(),'full_distance_m':float(np.linalg.norm(delta)),
        'horizontal_delta_robot_m':horizontal.tolist(),'horizontal_distance_m':float(np.linalg.norm(horizontal)),
        'signed_vertical_m':vertical}

def run(original,outward,final,base_config,output):
    config=json.loads(Path(base_config).read_text());root=Path(config['hub_root']);arm=config['arm'];camera=config['camera']
    facts_path=root/'arms'/(arm+'.json');calib_path=root/'registry/calibration'/(camera+'.json')
    facts=json.loads(facts_path.read_text());calib=json.loads(calib_path.read_text())
    if calib.get('accepted') is not True or calib.get('arm')!=arm:raise ValueError('Current accepted calibration for arm required')
    up=np.asarray(facts['frame']['vertical_m'],float)
    if up.shape!=(3,) or not np.isfinite(up).all() or np.linalg.norm(up)==0:raise ValueError('Runtime vertical invalid')
    up=up/np.linalg.norm(up)
    positions={};samples={}
    for label,path in (('original',original),('outward',outward),('final',final)):
        positions[label]=summarize(path,arm,camera,calib)
        data=json.loads(Path(path).read_text());points=np.asarray([s['target_robot_m'] for s in data['target_observations']])
        samples[label]=points
        pairs=[displacement(points[i],points[j],up) for i in range(len(points)) for j in range(i+1,len(points))]
        positions[label]['sample_target_robot_m']=points.tolist()
        positions[label]['pair_scatter']={'pair_count':len(pairs),
            'maximum_full_distance_m':max(p['full_distance_m'] for p in pairs),
            'maximum_horizontal_distance_m':max(p['horizontal_distance_m'] for p in pairs),
            'meaning':'Observed within-position image-pair scatter; not a confidence interval or absolute accuracy'}
    first=positions['original']
    for label in ('outward','final'):
        if (positions[label]['object_part']!=first['object_part'] or
            positions[label]['height_hypothesis_m']!=first['height_hypothesis_m']):
            raise ValueError('Same object reference and height hypothesis required')
    if not (max(first['frame_unix_s'])<min(positions['outward']['frame_unix_s']) and
            max(positions['outward']['frame_unix_s'])<min(positions['final']['frame_unix_s'])):
        raise ValueError('Episode position observations must be chronologically ordered')
    metrics={name:displacement(positions[a]['mean_target_robot_m'],positions[b]['mean_target_robot_m'],up)
        for name,a,b in (('outbound','original','outward'),('return','outward','final'),('final_return_error','original','final'))}
    cross=[displacement(a,b,up) for a in samples['original'] for b in samples['final']]
    metrics['final_return_error']['all_original_final_sample_pairs']={
        'count':len(cross),'full_distance_range_m':[min(x['full_distance_m'] for x in cross),max(x['full_distance_m'] for x in cross)],
        'horizontal_distance_range_m':[min(x['horizontal_distance_m'] for x in cross),max(x['horizontal_distance_m'] for x in cross)],
        'meaning':'Descriptive combinations of observed samples; not a statistical uncertainty interval'}
    result={'created_at_s':time.time(),'hardware_actions':False,'lease_acquired':False,'arm':arm,'camera':camera,
        'reference':first['object_part'],'method':'Arithmetic mean of paired cap ray/plane localizations; runtime vertical projection',
        'height_hypothesis_m':first['height_hypothesis_m'],'positions':positions,'metrics':metrics,
        'runtime_vertical_unit':up.tolist(),'runtime_arm_profile':{'path':str(facts_path),'sha256':file_hash(facts_path)},
        'accepted_calibration':{'path':str(calib_path),'sha256':file_hash(calib_path)},
        'measurement_scope':'Camera-derived cap reference displacement, not jaw travel or independent 3D object metrology.',
        'limitations':['Height is an explicit ray-plane hypothesis, not measured cap height.',
            'Calibration, cap segmentation, flask orientation and height errors can create systematic position bias.',
            'Paired-frame scatter does not bound those systematic errors.',
            'Supported release and empty-gripper verification are separate visual evidence.']}
    if output.exists():raise FileExistsError('Do not overwrite final position evidence')
    atomic_json(output,result)
    mm=lambda x:f'{x*1000:.3f}'
    text=('Camera-derived cap position results\n\n'
        f"Outbound: {mm(metrics['outbound']['horizontal_distance_m'])} mm horizontal; {mm(metrics['outbound']['full_distance_m'])} mm 3D.\n"
        f"Return: {mm(metrics['return']['horizontal_distance_m'])} mm horizontal; {mm(metrics['return']['full_distance_m'])} mm 3D.\n"
        f"Final distance from original: {mm(metrics['final_return_error']['horizontal_distance_m'])} mm horizontal; {mm(metrics['final_return_error']['full_distance_m'])} mm 3D.\n"
        'Within-position paired-frame scatter (3D): '+', '.join(f"{k} {mm(v['pair_scatter']['maximum_full_distance_m'])} mm" for k,v in positions.items())+'.\n\n'
        f"These are cap ray-plane estimates using the same {mm(first['height_hypothesis_m'])} mm height hypothesis and accepted calibration, not jaw travel. Paired-frame scatter is not absolute accuracy; systematic height/calibration error remains.\n")
    output.with_suffix('.txt').write_text(text)
    print(text)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for field in ('original','outward','final','base-config','output'):p.add_argument('--'+field,type=Path,required=True)
    a=p.parse_args();run(a.original,a.outward,a.final,a.base_config,a.output)
