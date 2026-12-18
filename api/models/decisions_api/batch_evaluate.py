"""Rate-paced full evaluation: independent questions share each image request."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import time

from client import build_request,call,estimate_tokens,load_key,validate_response,wire_bytes,PRICE_PER_MILLION
from conditions import MODES,prepare,truth_for
from evaluate import assess,summarize,percentile
HERE=Path(__file__).resolve().parent


def save(out,requests,rows,frames,complete,prior_cost):
    done=[r for r in requests if 'usage' in r]
    metrics=summarize(rows)
    for m in metrics:
        # Each question participated in the entire request. API does not expose
        # marginal question tokens/time: report shared totals and explicit allocation.
        m['shared_request_input_tokens']=m.pop('input_tokens')
        m['shared_request_output_tokens']=m.pop('output_tokens')
        m['shared_request_cost_usd']=m.pop('nominal_cost_usd')
        m['usage_scope']='whole batch containing this question; do not sum across questions'
        selected=[r for r in rows if r['question']==m['question'] and r['mode']==m['mode'] and (m['camera']=='all' or r['camera']==m['camera'])]
        m['equal_share_allocated_cost_usd']=sum(r.get('usage',{}).get('input_tokens',0)/r['batch_question_count'] for r in selected)*PRICE_PER_MILLION/1e6
    tokens=sum(r['usage']['input_tokens'] for r in done)
    result=dict(status='live_batched',complete=complete,frames=len(frames),api_calls=len(done),
        frames_evaluated=len({r['frame_id'] for r in done}),
        attempted_calls=sum(r.get('attempt_count',int('usage' in r)+len(r.get('rate_limit_events',[]))) for r in requests),
        planned_conditions=len(frames)*len(MODES),skipped_conditions=sum('skip_reason' in r for r in requests),
        pricing=dict(source='https://developers.openai.com/api/docs/guides/decisions',input_usd_per_million=PRICE_PER_MILLION,
            basis='Actual response usage at published standard rate; invoice not queried. Batch cost counted once.'),
        totals=dict(input_tokens=tokens,output_tokens=sum(r['usage']['output_tokens'] for r in done),
            actual_usage_cost_usd=tokens*PRICE_PER_MILLION/1e6,prior_single_question_cost_usd=prior_cost,
            whole_experiment_cost_usd=prior_cost+tokens*PRICE_PER_MILLION/1e6,
            latency_p50_s=percentile([r['latency_s'] for r in done],.5),latency_p95_s=percentile([r['latency_s'] for r in done],.95)),
        conditions=list(MODES),metrics=metrics,requests=requests,records=rows,
        manifest_sha256=hashlib.sha256(json.dumps(frames,sort_keys=True).encode()).hexdigest(),
        limitations=['One stationary scene; camera and visible-flask class confounded.',
            'Agent visual labels, not independent human labels; invisible transparent objects remain unknown.',
            'Latency and tokens shared across eight questions. Equal allocation is bookkeeping, not measured marginal cost.'])
    (out/'results.json').write_text(json.dumps(result,indent=2)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,default=HERE/'evaluation_data')
    p.add_argument('--out',type=Path,default=HERE/'evaluation_run')
    p.add_argument('--interval-s',type=float,default=6.2)
    p.add_argument('--resume',action='store_true')
    a=p.parse_args(); key=load_key()
    frames=[json.loads(x) for x in (a.data/'manifest.jsonl').read_text().splitlines()]
    catalogue=json.loads((a.data/'catalogue.json').read_text())
    prior_path=HERE/'single_question_pilot/results.json'
    prior=json.loads(prior_path.read_text())['totals']['actual_usage_cost_usd'] if prior_path.exists() else 0.
    a.out.mkdir(exist_ok=True,parents=True); (a.out/'requests').mkdir(exist_ok=True)
    old_requests={}; old_rows={}; old_pending={}
    if (a.out/'results.json').exists():
        if not a.resume: raise ValueError('Choose a new output or --resume')
        old=json.loads((a.out/'results.json').read_text())
        if old['manifest_sha256']!=hashlib.sha256(json.dumps(frames,sort_keys=True).encode()).hexdigest(): raise ValueError('Changed manifest')
        old_requests={r['id']:r for r in old['requests'] if 'usage' in r or 'skip_reason' in r}
        old_pending={r['id']:r for r in old['requests'] if r['id'] not in old_requests}
        old_rows={r['id']:r for r in old['records']}
    requests=[]; rows=[]; complete=False; last_start=time.monotonic()
    spent=prior+sum(r.get('usage',{}).get('input_tokens',0) for r in old_requests.values())*PRICE_PER_MILLION/1e6
    try:
        for index,f in enumerate(frames):
            variants=prepare(f,a.data,a.out)
            shift=(index//2)%4
            for mode in MODES[shift:]+MODES[:shift]:
                rid=f"{f['id']}_{mode}"; variant=variants[mode]
                if rid in old_requests:
                    if 'usage' in old_requests[rid]:
                        current=build_request(variant['path'],catalogue,mode!='text_only')
                        if hashlib.sha256(wire_bytes(current)).hexdigest()!=old_requests[rid]['request_sha256']:
                            raise ValueError('Cannot resume with changed prompts or preprocessing')
                    requests.append(old_requests[rid]); rows.extend(r for r in old_rows.values() if r['request_id']==rid); continue
                request=dict(id=rid,frame_id=f['id'],camera=f['camera'],mode=mode,preprocessing={k:str(v) if k=='path' and v is not None else v for k,v in variant.items()})
                if rid in old_pending:
                    request['rate_limit_events']=old_pending[rid].get('rate_limit_events',[])
                    request['attempt_count']=old_pending[rid].get('attempt_count',len(request['rate_limit_events']))
                requests.append(request)
                if 'skip_reason' in variant:
                    request['skip_reason']=variant['skip_reason']; continue
                req=build_request(variant['path'],catalogue,mode!='text_only'); wire=wire_bytes(req)
                request.update(request_sha256=hashlib.sha256(wire).hexdigest(),estimate=estimate_tokens(req))
                with gzip.open(a.out/'requests'/(rid+'.json.gz'),'wb') as dst: dst.write(wire)
                reserve=max(.01,request['estimate']['sensitivity_range'][1]*20*PRICE_PER_MILLION/1e6)
                if spent+reserve>.90: raise RuntimeError('Budget reservation exceeds $0.90 including prior calls')
                for attempt in range(6):
                    time.sleep(max(0,a.interval_s-(time.monotonic()-last_start)))
                    last_start=time.monotonic(); request['attempted']=True
                    request['attempt_count']=request.get('attempt_count',0)+1
                    try:
                        response,latency=call(req,key); break
                    except RuntimeError as e:
                        message=str(e)
                        if 'HTTP 429;' not in message or 'rate_limit_exceeded' not in message: raise
                        event=dict(unix_s=time.time(),error=message)
                        request.setdefault('rate_limit_events',[]).append(event)
                        save(a.out,requests,rows,frames,False,prior)
                        detail=json.loads(message.split('; ',1)[1]); wait=float(detail.get('rate_limit_headers',{}).get('retry-after',6))
                        if attempt==5 or wait>60 or 'requests per day' in message:
                            request['error']='Daily/long rate limit: stopped with saved results; resume after account capacity is available.'
                            raise RuntimeError(request['error']) from None
                        # No concurrent calls during backoff; keep chunks <=60 seconds.
                        print(f'{rid}: HTTP 429; waiting {wait}s',flush=True)
                        while wait>0:
                            chunk=min(wait,60); time.sleep(chunk); wait-=chunk
                request.update(response=response,usage=response['usage'],latency_s=latency)
                answers=validate_response(response,req['questions'])
                spent+=response['usage']['input_tokens']*PRICE_PER_MILLION/1e6
                for answer in answers:
                    truth=truth_for(f,mode,answer['name'])
                    rows.append(dict(id=rid+'_'+answer['name'],request_id=rid,camera=f['camera'],frame_id=f['id'],mode=mode,
                        question=answer['name'],truth=truth,answer=answer,assessment=assess(answer,truth),
                        batch_question_count=len(answers),latency_s=latency,usage=response['usage'],estimate=request['estimate']))
                with (a.out/'responses.jsonl').open('a') as dst: dst.write(json.dumps(request)+'\n')
                save(a.out,requests,rows,frames,False,prior)
                print(f'{len(requests)}/{len(frames)*4} conditions; {len(rows)} answers; total cost ${spent:.6f}',flush=True)
                if spent>=.90: raise RuntimeError('Actual cost reached budget')
        complete=True
    finally:
        # A failure during resume must not erase already completed responses
        # whose position in the iteration has not yet been visited.
        seen_requests={r['id'] for r in requests}
        requests.extend(r for rid,r in old_requests.items() if rid not in seen_requests)
        seen_rows={r['id'] for r in rows}
        rows.extend(r for rid,r in old_rows.items() if rid not in seen_rows)
        save(a.out,requests,rows,frames,complete,prior)

if __name__=='__main__': main()
