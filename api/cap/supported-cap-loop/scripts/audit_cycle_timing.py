"""Measure loop wall time, phase calls and native log intervals; first used 2026-10-23.

python audit_cycle_timing.py RUN/report.json --output timing.json
No robot access. Missing native logs are explicit, never zero-time measurements.
"""
import argparse
import json
from pathlib import Path


def audit(report):
    data=json.loads(Path(report).read_text());phases={};strokes=[]
    for event in data['events']:
        phase=event['action'];elapsed=event.get('elapsed_s')
        entry=phases.setdefault(phase,dict(calls=0,total_s=0.,missing_times=0))
        entry['calls']+=1
        if elapsed is None:entry['missing_times']+=1
        else:entry['total_s']+=elapsed
        if phase not in ('turn','rewind'):continue
        native=event['result'].get('native',{});log=native.get('stream',{}).get('log')
        row=dict(phase=phase,angle_deg=event['result'].get('achieved_angle_deg'),
                 interrupted=event['result'].get('interrupted',False),call_s=elapsed,log=log)
        if log and Path(log).exists():
            records=[json.loads(line) for line in Path(log).read_text().splitlines() if line.strip()]
            groups={}
            for r in records:
                if 'unix_s' in r:groups.setdefault(r.get('phase','unknown'),[]).append(r['unix_s'])
            row['phase_spans_s']={k:max(v)-min(v) for k,v in groups.items()}
            row['log_span_s']=records[-1]['unix_s']-records[0]['unix_s'] if records else None
            row['trajectory']=native.get('trajectory')
        else:row['log_unavailable']=True
        strokes.append(row)
    elapsed=data.get('finished_s',data['started_s'])-data['started_s']
    phase_total=sum(v['total_s'] for v in phases.values())
    batch=data.get('stable_cycle_batch');batch_timing=None
    if batch:
        start=max(batch['reference_event_indices'])+1
        final=next((r for r in reversed(data['reviews']) if r['boundary']=='final'),None)
        end=final['observation']['captured_s'] if final else None
        tail=data['events'][start:]
        batch_timing=dict(events=len(tail),
            achieved_deg=sum(e['result'].get('achieved_angle_deg',0) for e in tail if e['action']=='turn'),
            elapsed_to_final_capture_s=end-batch['enabled_s'] if end else None,
            phase_call_s=sum(e.get('elapsed_s',0) for e in tail),
            normal_intermediate_reviews=0,
            limitation='Measured from same-run batch authorization through final capture; excludes earlier qualification reviews.')
    return dict(source=str(report),status=data['status'],achieved_deg=data['achieved_deg'],
        elapsed_wall_s=elapsed,recorded_phase_call_s=phase_total,
        unallocated_wall_s=elapsed-phase_total,phases=phases,strokes=strokes,stable_batch=batch_timing,
        limitation='Unallocated time includes review, code changes, refreshes and repairs; phase spans are first-to-last samples, not exclusive CPU costs.')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('report');p.add_argument('--output',required=True)
    args=p.parse_args();result=audit(args.report)
    Path(args.output).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
