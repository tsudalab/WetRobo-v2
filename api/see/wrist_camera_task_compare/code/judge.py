"""Wilson scoring of trial receipts. multiview-snapshot, saved-rgbd-correspondence-review, videos and inspect-grasp-alignment lack binomial scoring."""
import sys, math, statistics
from trial import Path, read, dump, write_csv, np
def review(root,key,score,note,miss=None):
    p=root/key/'trial.json'; r=read(p)
    r.update(success=int(score),note=note)
    if miss is not None:r['miss_mm']=float(miss)
    dump(p,r);write_csv(root)
def wilson(k,n):
    z=1.959963984540054;p=k/n
    centre=(p+z*z/(2*n))/(1+z*z/n)
    half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return centre-half,centre+half
def metrics(r):
    def xy(v): return float(np.linalg.norm(np.array(v)[:2]))
    h=r.get('hover',{})
    e=r.get('motion_error')
    cam=r.get('cam_error')
    t=r.get('travel')
    desc=t is not None and np.linalg.norm(t)>0
    return dict(camera_xy=xy(cam) if cam is not None else None,camera_z=cam[2] if cam is not None else None,
                motion_xy=xy(e) if e is not None and desc else None,motion_z=e[2] if e is not None and desc else None,
                travel_xy=xy(t) if desc else None,travel_z=t[2] if desc else None,
                hover_ee=float(np.linalg.norm(h['flange_mm'])) if 'flange_mm' in h else None,
                hover_drift=float(np.linalg.norm(h['drift'])) if 'drift' in h else None,
                return_xy=xy(r['return_error']) if 'return_error' in r else None)

def tabulate(root):
    rows=read(root/'results.json')
    lines=['# Trial evidence','','Distances are millimetres. The camera and endpoint columns give horizontal distance and signed vertical error. Travel is horizontal displacement and signed change in height. EE is the settled flange residual from the intended vertical hover. The last two times are seconds from pictures to action start and total elapsed seconds. Offset links show a separate review mark versus the actual XY endpoint or, for a hover withdrawal, the XY projection at hover (H). The trial IDs link to phase images. Motion compares the endpoint with the task goal before motion compensation. Hover withdrawals have no descent error. The goal, pre-descent and achieved vectors are in results.json.','','|ID|Sensor|Success|Camera xy / z|EE|Motion xy / z|Travel xy / z|Offset|Lift / return xy|Times|Observation|','|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|']
    f=lambda x:'—' if x is None else f'{x:.1f}'
    for r in rows:
        m=metrics(r);k=r['id']
        pair=lambda a,b:f(a)+' / '+f(b)
        item=[f'[{k}]({root.name}/{k}/review.jpg)',r['camera'],str(r['success']),pair(m['camera_xy'],m['camera_z']),f(m['hover_ee']),pair(m['motion_xy'],m['motion_z']),pair(m['travel_xy'],m['travel_z']),f"[{f(r.get('landing_mm'))}{' H' if m['motion_xy'] is None else ''}]({root.name}/{k}/scored.jpg)",pair(r.get('lift_mm'),m['return_xy']),pair(r.get('pictures_to_action_s'),r['total_s']),r.get('note','')]
        lines.append('|'+ '|'.join(item)+'|')
    (root.parent/'TRIALS.md').write_text('\n'.join(lines)+'\n')

def summary_rows(rows):
    lines=['|Task|Camera|Success|Wilson 95%|Pictures to action|Total|Camera XY|Camera absolute Z|EE hover|Motion XY|Motion absolute Z|','|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for task in ['circle','hole','cap','clear']:
        for c in 'MD':
            group=[r for r in rows if r['task']==task and r['camera']==c and r['success'] is not None]
            if not group:continue
            n=len(group)
            k=sum(r['success'] for r in group)
            ci='–'.join(f'{max(0,x)*100:.1f}%' for x in wilson(k,n))
            vals=[task,c,f'{k}/{n}',ci]
            for key in ['pictures_to_action_s','total_s']:
                vals.append(f'{statistics.mean(r[key] for r in group):.1f}')
            for key in ['camera_xy','camera_z','hover_ee','motion_xy','motion_z']:
                values=[abs(metrics(r)[key]) for r in group if metrics(r)[key] is not None]
                vals.append(f'{statistics.median(values):.1f}' if values else '—')
            lines.append('|'+ '|'.join(vals)+'|')
    return lines

def fisher(rows,task):
    """Rows M, D. Columns successes, failures. Exclude unscored rows."""
    from scipy.stats import fisher_exact
    table=[]
    for c in 'MD':
        scores=[r['success'] for r in rows if r['task']==task and r['camera']==c and r['success'] is not None]
        table.append([sum(scores),len(scores)-sum(scores)])
    return table,float(fisher_exact(table,alternative='two-sided')[1])

def report_tables(root):
    """Summarize each block separately, then pool only repeated tasks."""
    rows=read(root/'results.json')
    lines=['# Measured results','','Times in seconds are arithmetic means including supervised review and interruptions. Errors in mm are medians across observed values. Missing descents have no motion error.','','## First block','']
    lines+=summary_rows([r for r in rows if r['index']<10])
    grasps=[r for r in rows if r['task'] in ('cap','clear')]
    second=[r for r in grasps if r['index']>=10]
    if second:
        lines+=['','## Second block','']+summary_rows(second)
        lines+=['','## Pooled grasps','']+summary_rows(grasps)
        lines+=['','|Task|M success / miss|D success / miss|Two-sided Fisher p|','|---|---:|---:|---:|']
        for task in ('cap','clear'):
            (m,d),p=fisher(grasps,task)
            lines.append(f'|{task}|{m[0]} / {m[1]}|{d[0]} / {d[1]}|{p:.6f}|')
    (root.parent/'SUMMARY.md').write_text('\n'.join(lines)+'\n')
    tabulate(root)
    print('\n'.join(lines[6:]))

def diagnostic_rows(root):
    """Join matching and release evidence, leave unexecuted motion fields empty in the analysis export."""
    import csv
    fields='id ncc_a ncc_b gap depth_valid depth_z_mm height_mm hover_ee hover_drift camera_xy camera_z motion_xy motion_z travel_xy travel_z return_xy close_count max_shift_px release_delay_ms interruption'.split()
    with (root/'diagnostics.csv').open('w') as stream:
        log=csv.DictWriter(stream,fieldnames=fields)
        log.writeheader()
        for r in read(root/'results.json'):
            d=root/r['id']
            loc=read(d/'localization.json')
            entry=dict(id=r['id'],ncc_a=loc['ncc'][0],ncc_b=loc['ncc'][1],gap=loc['gap'],depth_valid=loc['fraction'],
                       depth_z_mm=loc['depth'][2] if loc['depth'] is not None else None,height_mm=r['point'][2],
                       interruption=r.get('recovery'),close_count=int((d/'close.json').is_file()),**metrics(r))
            if entry['close_count']:
                close=read(d/'close.json')
                shifts=[x['shift_px'] for x in close['samples'] if 'shift_px' in x]
                entry['max_shift_px']=max(shifts,default=None)
                if close['released']:
                    onset=next((x['time'] for x in close['samples'] if x.get('shift_px',0)>=3 or x.get('score',1)<.55),None)
                    if onset is not None:entry['release_delay_ms']=1000*(close['release_time']-onset)
            log.writerow(entry)


if __name__=='__main__':
    root=Path('run')
    if len(sys.argv)>1:review(root,*sys.argv[1:])
    report_tables(root)
    diagnostic_rows(root)
