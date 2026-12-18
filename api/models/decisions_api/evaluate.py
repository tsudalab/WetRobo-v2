"""Paired image/text-only evaluation; dry run makes no network calls."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import time

from client import build_request, call, estimate_tokens, load_key, PRICE_PER_MILLION, validate_request, validate_response, wire_bytes
from conditions import MODES, prepare, truth_for
HERE=Path(__file__).resolve().parent


def percentile(values,p):
    if not values: return None
    v=sorted(values); x=(len(v)-1)*p; low=int(x); high=math.ceil(x)
    return v[low]+(v[high]-v[low])*(x-low)


def assess(answer,truth):
    if truth['value'] is None: return dict(agreement=None,reason='unknown ground truth')
    if answer['type']=='refusal': return dict(agreement=None,reason='refusal')
    actual=truth['value']
    if answer['type']=='predicate':
        probability=answer['probability']
        return dict(agreement=(probability>=.5)==actual,brier=(probability-int(actual))**2,prediction=probability>=.5)
    if answer['type']=='choice': return dict(agreement=answer['choice']==actual,prediction=answer['choice'])
    pred=math.floor(answer['score']+.5)
    return dict(agreement=pred==actual,prediction=pred,absolute_error=abs(answer['score']-actual))


def summarize(rows):
    groups={}
    for row in rows:
        for camera in (row['camera'],'all'):
            key=(row['question'],row['mode'],camera)
            groups.setdefault(key,[]).append(row)
    result=[]
    for (q,mode,camera),rs in sorted(groups.items()):
        valid=[r for r in rs if 'assessment' in r and r['assessment']['agreement'] is not None]
        lat=[r['latency_s'] for r in rs if r.get('latency_s') is not None]
        statuses=Counter(r['truth']['status'] for r in rs)
        item=dict(question=q,mode=mode,camera=camera,n=len(rs),truth_status_counts=dict(statuses),
            evaluated_n=len(valid),agreement=statistics.mean(r['assessment']['agreement'] for r in valid) if valid else None,
            latency_p50_s=percentile(lat,.5),latency_p95_s=percentile(lat,.95),
            input_tokens=sum(r.get('usage',{}).get('input_tokens',0) for r in rs) if lat else None,
            output_tokens=sum(r.get('usage',{}).get('output_tokens',0) for r in rs) if lat else None,
            estimated_input_tokens=sum(r['estimate']['input_tokens_estimate'] for r in rs),
            refusals=sum(r.get('answer',{}).get('type')=='refusal' for r in rs),
            errors=sum('error' in r for r in rs))
        item['nominal_cost_usd']=item['input_tokens']*PRICE_PER_MILLION/1e6 if item['input_tokens'] is not None else None
        item['estimated_cost_usd']=item['estimated_input_tokens']*PRICE_PER_MILLION/1e6
        for status in ('measured','proxy','visual_review'):
            subset=[r for r in valid if r['truth']['status']==status]
            item[status+'_agreement']=statistics.mean(r['assessment']['agreement'] for r in subset) if subset else None
        for metric in ('brier','absolute_error'):
            values=[r['assessment'][metric] for r in valid if metric in r['assessment']]
            item[metric]=statistics.mean(values) if values else None
        for actual, label in ((True,'yes'),(False,'no')):
            subset=[r for r in valid if r['truth']['value'] is actual and r.get('answer',{}).get('type')=='predicate']
            item[label+'_n']=len(subset)
            item['mean_probability_on_'+label]=statistics.mean(r['answer']['probability'] for r in subset) if subset else None
            item[label+'_agreement']=statistics.mean(r['assessment']['agreement'] for r in subset) if subset else None
        item['balanced_accuracy']=(item['yes_agreement']+item['no_agreement'])/2 if item['yes_n'] and item['no_n'] else None
        result.append(item)
    return result


def write_results(out,rows,dry,frames,complete,budget_usd=.90):
    summary=summarize(rows)
    result=dict(status='dry_run' if dry else 'live',complete=complete,frames=len(frames),
                requests=len(rows),api_calls=0 if dry else sum('latency_s' in r for r in rows),
                pricing=dict(input_usd_per_million=PRICE_PER_MILLION,output_usd=0,
                             caveat='Nominal input cost; regional/long-context premiums excluded. Full usage retained.'),
                metrics=summary,records=rows)
    completed=[r for r in rows if 'usage' in r]
    result['totals']=dict(input_tokens=sum(r['usage'].get('input_tokens',0) for r in completed),
        output_tokens=sum(r['usage'].get('output_tokens',0) for r in completed),
        actual_usage_cost_usd=sum(r['usage'].get('input_tokens',0) for r in completed)*PRICE_PER_MILLION/1e6,
        budget_usd=budget_usd,skipped=sum('skip_reason' in r for r in rows),
        latency_p50_s=percentile([r['latency_s'] for r in completed],.5),
        latency_p95_s=percentile([r['latency_s'] for r in completed],.95))
    result['pricing']['source']='https://developers.openai.com/api/docs/guides/decisions'
    result['conditions']=list(dict.fromkeys(r['mode'] for r in rows))
    result['ground_truth_review_sha256']=hashlib.sha256(json.dumps(frames,sort_keys=True).encode()).hexdigest()
    (out/'results.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    lines=['# Decisions bench evaluation — labowner','',
        f"Status: {result['status']}; complete: {complete}. {len(frames)} frames, {len(rows)} requests built.",
        'No API call was made. Accuracy, latency and billed tokens are unmeasured.' if dry else 'One question per request: latency and cost are attributable to that question.',
        '', '| Question | Mode | Scored / total | Agreement | p50 / p95 seconds | Input tokens | Nominal USD |',
        '|---|---|---:|---:|---:|---:|---:|']
    def fmt(x): return 'unmeasured' if x is None else f'{x:.4g}'
    for m in summary:
        if m['camera']=='all':
            lines.append(f"| {m['question']} | {m['mode']} | {m['evaluated_n']} / {m['n']} | {fmt(m['agreement'])} | {fmt(m['latency_p50_s'])} / {fmt(m['latency_p95_s'])} | {fmt(m['input_tokens'])} | {fmt(m['nominal_cost_usd'])} |")
    total_est=sum(r['estimate']['input_tokens_estimate'] for r in rows)
    lines += ['',f"Actual reported usage: {result['totals']['input_tokens']:,} input tokens; standard-rate cost ${result['totals']['actual_usage_cost_usd']:.6f}. Invoice not queried.",'',f'Heuristic estimate: {total_est:,} input tokens, ${total_est*PRICE_PER_MILLION/1e6:.6f}. This is not measured usage or a billing bound.',
        '', 'Ground truth coverage (one label per frame):']
    for q in frames[0]['ground_truth']:
        counts=Counter((f['ground_truth'][q]['status'],str(f['ground_truth'][q]['value'])) for f in frames)
        lines.append(f'- {q}: '+', '.join(f'{s}/{v}: {n}' for (s,v),n in sorted(counts.items())))
    lines += ['', '| Predicate | Condition | Yes n | Mean P on yes | No n | Mean P on no | Brier |',
        '|---|---|---:|---:|---:|---:|---:|']
    for m in summary:
        if m['camera']=='all' and (m['yes_n'] or m['no_n']):
            lines.append(f"| {m['question']} | {m['mode']} | {m['yes_n']} | {fmt(m['mean_probability_on_yes'])} | {m['no_n']} | {fmt(m['mean_probability_on_no'])} | {fmt(m['brier'])} |")
    lines += ['', 'Predicate labels combine explicit agent visual reviews with hub geometric proxies; neither verifies physical support, seal, or absence of transparent glassware. Unknown labels are excluded from agreement. Refusals are counted separately. See ../README.md for derivations.',
        'Repeated stationary frames are correlated; this is an acquisition/integration pilot, not evidence of generalization. Text-only requests contain exactly the same text and choices with the image removed; no hub measurements or answers are sent.',
        'The score measures image-space proximity, not safe physical clearance. This experiment does not control motion. The advertised 10x Responses speedup is not tested by this baseline.']
    (out/'report.md').write_text('\n'.join(lines)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--data',type=Path,default=HERE/'evaluation_data')
    p.add_argument('--out',type=Path)
    p.add_argument('--budget-usd',type=float,default=.90)
    p.add_argument('--modes',nargs='+',choices=MODES,default=list(MODES))
    p.add_argument('--resume',action='store_true')
    p.add_argument('--interval-s',type=float,default=1.3,help='Minimum time between request starts')
    a=p.parse_args()
    if not 0<a.budget_usd<1: p.error('budget must be positive and strictly below $1')
    if len(set(a.modes))!=len(a.modes): p.error('duplicate modes')
    key=None if a.dry_run else load_key()
    frames=[json.loads(x) for x in (a.data/'manifest.jsonl').read_text().splitlines()]
    if not frames: raise ValueError('No frames')
    counts=Counter(f['camera'] for f in frames)
    if any(counts[c]<20 for c in ('side','overhead')): raise ValueError('Need at least 20 frames per camera')
    if len({(f['camera'],f['unix_s']) for f in frames})!=len(frames): raise ValueError('Duplicate timestamps')
    catalogue=json.loads((a.data/'catalogue.json').read_text())
    out=a.out or HERE/('dry_run' if a.dry_run else 'live_run_'+time.strftime('%Y%m%d-%H%M%S'))
    out.mkdir(parents=True,exist_ok=True)
    existing={}
    if (out/'results.json').exists() or (out/'records.jsonl').exists():
        if not a.resume: raise ValueError('Results already exist; choose a new --out or --resume')
        old=json.loads((out/'results.json').read_text())
        expected=hashlib.sha256(json.dumps(frames,sort_keys=True).encode()).hexdigest()
        if old['ground_truth_review_sha256']!=expected: raise ValueError('Cannot resume with changed labels')
        existing={r['id']:r for r in old['records'] if 'assessment' in r or 'skip_reason' in r}
    reqdir=out/'requests'; reqdir.mkdir(exist_ok=True)
    rows=[]; complete=False
    spent=sum(r.get('usage',{}).get('input_tokens',0) for r in existing.values())*PRICE_PER_MILLION/1e6
    attempts=0; last_start=0.
    try:
        for index,f in enumerate(frames):
            variants=prepare(f,a.data,out)
            for qi,q in enumerate(build_request(a.data/f['image'],catalogue)['questions']):
                # Rotate condition order across frames AND questions.
                shift=(index//2+qi)%len(a.modes)
                modes=a.modes[shift:]+a.modes[:shift]
                for mode in modes:
                    variant=variants[mode]
                    rid=f"{f['id']}_{q['name']}_{mode}"
                    if rid in existing:
                        rows.append(existing[rid]); continue
                    row=dict(id=rid,frame_id=f['id'],camera=f['camera'],question=q['name'],mode=mode,
                        truth=truth_for(f,mode,q['name']),
                        preprocessing={k:str(v) if k=='path' and v is not None else v for k,v in variant.items()})
                    if 'skip_reason' in variant:
                        row.update(skip_reason=variant['skip_reason'],estimate=dict(input_tokens_estimate=0))
                        rows.append(row)
                        continue
                    req=build_request(variant['path'],catalogue,mode!='text_only'); req['questions']=[q]
                    validate_request(req); wire=wire_bytes(req)
                    with gzip.open(reqdir/(rid+'.json.gz'),'wb') as dst: dst.write(wire)
                    row.update(request_sha256=hashlib.sha256(wire).hexdigest(),
                        request_bytes=len(wire),estimate=estimate_tokens(req))
                    rows.append(row)
                    if not a.dry_run:
                        # Conservative local reservation (>=100k input tokens) before
                        # every attempt. Actual usage debited after response; no retries.
                        reserve=max(.01,row['estimate']['sensitivity_range'][1]*20*PRICE_PER_MILLION/1e6)
                        if spent+reserve>a.budget_usd:
                            row['error']='Budget reservation would exceed limit'
                            raise RuntimeError(row['error'])
                        if attempts>=2000: raise RuntimeError('Request count safety cap reached')
                        attempts+=1
                        try:
                            time.sleep(max(0,a.interval_s-(time.monotonic()-last_start)))
                            last_start=time.monotonic()
                            response,latency=call(req,key)
                            row.update(latency_s=latency,response=response,usage=response.get('usage',{}))
                            answers=validate_response(response,[q])
                            spent+=row['usage']['input_tokens']*PRICE_PER_MILLION/1e6
                            row.update(answer=answers[0],assessment=assess(answers[0],row['truth']))
                            if spent>=a.budget_usd: raise RuntimeError('Actual usage reached budget; stopped')
                        except (RuntimeError,ValueError,KeyError,TypeError) as exc:
                            row['error']=str(exc)
                            raise RuntimeError(f'Live evaluation stopped at {rid}: {exc}') from None
                        finally:
                            with (out/'records.jsonl').open('a') as dst: dst.write(json.dumps(row)+'\n')
                    if len(rows)%32==0: print(f'{len(rows)} requests processed; usage cost ${spent:.6f}',flush=True)
            write_results(out,rows,a.dry_run,frames,False,a.budget_usd)
        complete=True
    finally:
        write_results(out,rows,a.dry_run,frames,complete,a.budget_usd)
    print(f'Results: {out}/report.md')

if __name__=='__main__':
    try: main()
    except (RuntimeError,ValueError,OSError) as exc:
        print(f'Error: {exc}',file=sys.stderr); sys.exit(2)
