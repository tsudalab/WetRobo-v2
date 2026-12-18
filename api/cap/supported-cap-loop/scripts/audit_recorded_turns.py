"""Audit old turn receipts for stability, without motion; created2026-10-22.

This diagnostic cannot issue a loop qualification: old turn-only records do not
prove a complete repeated release/lift/reset/regrasp cycle.
"""
import argparse
from pathlib import Path
from cap_loop import read,save


def audit(manifest):
    rows=[]
    for item in read(manifest)['strokes']:
        receipt=read(item['receipt']);r=receipt.get('result') or receipt.get('refusal_report') or {}
        rows.append(dict(receipt=item['receipt'],achieved_deg=r.get('achieved_angle_deg'),
            reached=r.get('reached') is True,error=r.get('error') or receipt.get('error'),
            profile_restored=receipt.get('profile_restored') is True))
    interruptions=sum(not r['reached'] or bool(r['error']) or not r['profile_restored'] for r in rows)
    return dict(hardware_motion=False,strokes=rows,count=len(rows),interrupted=interruptions,
        endpoint_review_qualified=False,
        reason='Turn-only legacy records; new complete observed-loop replay evidence required',
        measured_wrist_sum_deg=sum(r['achieved_deg'] or 0 for r in rows))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();r=audit(a.manifest);save(a.output,r)
    print({k:v for k,v in r.items() if k!='strokes'})
