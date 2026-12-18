"""Offline per-stroke and per-cycle receipts from cycle.py and its picture reviews.
The arm encoders measure wrist travel, never infer thread turns from them.
"""
import csv
import json
from pathlib import Path
from argparse import ArgumentParser


def read(p):
    return json.loads(p.read_text()) if p.exists() else {}


def summarize(folder):
    decision = read(folder/'result.json')
    steps = {p.parent.name: read(p) for p in folder.glob('*/step.json')}
    strokes = []
    for key, s in sorted(steps.items(), key=lambda pair: pair[1]['start']):
        if 'angle' not in s:
            continue
        d = folder/key
        review = read(d/'review.json')
        rewind = read(d/'rewind.json')
        strokes.append(dict(
            cycle=folder.name, step=key, operation=s['op'],
            recovery=key in decision.get('recovery', []),
            degrees=round(s['angle'], 2), axial_mm=round(s['rise'], 2),
            rewind_deg=rewind.get('achieved_deg'), rewind_axial_mm=rewind.get('rise_mm'),
            seconds=round(s['end']-s['start'], 2), opening=s['after']['grip'],
            holder_opening=s['body_end']['grip'], reviewed=bool(review),
            relative=review.get('relative'), note=review.get('note',''),
            wrist=f'{folder.name}/{key}/d405strip.jpg', fixed=f'{folder.name}/{key}/orbbecstrip.jpg'))
    sums = dict(cycle=folder.name, **decision)
    for op in ['open', 'close']:
        rows = [r for r in strokes if r['operation']==op and not r['recovery']]
        held = [r for r in rows if r['relative'] is not False]
        sums[op+'_strokes'] = len(rows)
        sums[op+'_wrist_turns'] = round(sum(abs(r['degrees']) for r in held)/360, 3)
    sums['reviewed'] = sum(r['reviewed'] for r in strokes)
    sums['n'] = len(strokes)
    if strokes:
        start = steps[strokes[0]['step']]['start']
        for k in ['draw','draw2','proof','proof2','back']:
            if k in steps:
                sums[k+'_s'] = round(steps[k]['end']-start,1)
                sums[k+'_review'] = read(folder/k/'review.json').get('note')
        sums['recovered_receipts']=[name for name,s in steps.items() if s.get('recovered')]
        sums['check_images']=[f'{folder.name}/{key}/orbbec0.png'
                              for key in ('draw','draw2','proof','proof2','back') if key in steps]
    return sums, strokes


def save(root):
    rows, cycles = [], []
    for d in sorted(root.glob('c[0-9]*')):
        if not d.is_dir():
            continue
        obs, turns = summarize(d)
        rows.extend(turns)
        cycles.append(obs)
        print(d.name,obs.get('open_strokes'),obs.get('open_wrist_turns'),
              obs.get('close_strokes'),obs.get('close_wrist_turns'),
              obs['reviewed'],obs['n'],obs.get('draw_s'),obs.get('proof_s'),obs.get('back_s'))
    if rows:
        with (root/'strokes.csv').open('w',newline='') as fp:
            writer = csv.DictWriter(fp, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    (root/'cycles.json').write_text(json.dumps(cycles,indent=2)+'\n')


if __name__ == '__main__':
    ap = ArgumentParser()
    ap.add_argument('root',type=Path)
    save(ap.parse_args().root)
