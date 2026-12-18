#!/usr/bin/env python3
"""Compare current ER abstention with a byte-identical archived positive control.

Created 2026-10-11. Each route is drawn only on its own hashed source image.
Uses existing strict parsing/overlay helpers; no metric conversion or robot calls.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import textwrap
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from lift_route import sha
import render_routes as common
from render_assumed_routes import annotate, font


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment-dir',type=Path,default=Path(__file__).with_name('run01_exact_ab_controls'))
    p.add_argument('--publish-member')
    args=p.parse_args()
    manifest_path=args.experiment_dir/'manifest.json'
    manifest=json.loads(manifest_path.read_text())
    root=(manifest_path.parent/manifest['root_relative_to_manifest']).resolve()
    previous=root/'experiments/molmo2_er_offline/results-assumed/target_after_withdrawal__coordinates_assumed/route_json/generated.txt'
    records=[]
    cards=[]
    for case in manifest['cases']:
        entry=case['input']['images'][0]
        source=root/entry['path']
        folder=args.experiment_dir/'results'/case['id']/'route_json'
        result=json.loads((folder/'result.json').read_text())
        if result['case_id']!=case['id'] or result['question']!=case['input']['question']:
            raise ValueError('Case or prompt mismatch')
        if sha(source)!=entry['sha256'] or result['input_images'][0]['sha256']!=sha(source):
            raise ValueError('Source image provenance mismatch')
        answer=common.parse_answer((folder/'generated.txt').read_text(),result.get('generation_limit_reached',True))
        image=common.shared.oriented_image(source,entry['rotation_clockwise_deg'])
        if result['input_images'][0]['oriented_size']!=list(image.size):
            raise ValueError('Image coordinate frame mismatch')
        old=case['id']=='old_success_exact_AB_positive_control'
        identical=(folder/'generated.txt').read_bytes()==previous.read_bytes() if old else None
        if old and not identical:
            raise ValueError('Archived positive-control output was not byte identical')
        points=[(row['x']*image.width/1000,row['y']*image.height/1000) for row in answer['waypoints']]
        anchors={key:(val['normalized_xy'][0]*image.width/1000,val['normalized_xy'][1]*image.height/1000)
                 for key,val in case['anchors'].items()}
        full=annotate(image,points,anchors,(0,0,image.width,image.height),1)
        union=np.asarray(points+list(anchors.values()))
        left,top=np.maximum(np.floor(union.min(axis=0)-65),[0,0]).astype(int)
        right,bottom=np.minimum(np.ceil(union.max(axis=0)+65),image.size).astype(int)
        box=(int(left),int(top),int(right),int(bottom))
        zoom=annotate(image,points,anchors,box,min(3.2,550/(right-left),550/(bottom-top)))
        card=Image.new('RGB',(1280,850),'#f4f4f0')
        draw=ImageDraw.Draw(card)
        title='旧観測：経路生成を再現した対照条件' if old else '現在観測（run01）：経路なし'
        draw.text((24,15),title,font=font(31),fill='#182b3c')
        subtitle='5点の生成文は旧結果とバイト単位で一致。実機成功ではありません。' if old else 'A/Bの元の質問でも insufficient_visibility、waypoints=[]。'
        draw.text((24,62),subtitle,font=font(23),fill='#a52e3a')
        for pic,x in [(full,20),(zoom,680)]:
            thumbnail=ImageOps.contain(pic,(620,500))
            card.paste(thumbnail,(x+(620-thumbnail.width)//2,110+(500-thumbnail.height)//2))
        if not points:
            draw.rectangle((48,150,455,205),fill='#172736')
            draw.text((63,155),'NO ROUTE RETURNED',font=font(29),fill='white')
        draw.text((24,625),'左：この条件の元画像＋出力　右：同じ画像の拡大。橙S/Tは供給アンカー(A/B)。',font=font(21),fill='#182b3c')
        if old:
            phases=' → '.join(f"{r['step']}:{r['phase']}" for r in answer['waypoints'])
            notes=[phases,'旧画像専用の2D作図。現在画像への転記・実機実行・物理検証はありません。',
                   '画像も始点/目標も異なるため、棄権原因を画像だけに断定できません。']
        else:
            notes=['モデル理由（未検証）:']+textwrap.wrap(answer['reason'],100)
        for i,note in enumerate(notes):
            draw.text((24,665+i*29),note,font=font(20),fill='#182b3c')
        records.append({'case_id':case['id'],'source_sha256':sha(source),'result_sha256':sha(folder/'result.json'),
            'generated_sha256':sha(folder/'generated.txt'),'answer':answer,'old_output_byte_identical':identical,
            'source_image':entry['path'],'old_observation':old,'physical_execution':False})
        cards.append(card)
    summary_path=Path(__file__).with_name('current_route_summary.json')
    current_summary=json.loads(summary_path.read_text())
    current=[r for r in current_summary['results'] if not r['old_observation_control']]
    for row in current:
        path=summary_path.parent/row['result_path']
        if sha(path)!=row['result_sha256']:
            raise ValueError('Current six-condition summary provenance mismatch')
        if sha(path.with_name('generated.txt'))!=row['generated_sha256']:
            raise ValueError('Generated summary provenance mismatch')
    abstentions=sum(r['status']=='insufficient_visibility' and r['waypoint_count']==0 for r in current)
    overview=Image.new('RGB',(1280,1800),'#f4f4f0')
    draw=ImageDraw.Draw(overview)
    draw.text((24,15),f'ER比較：現在観測は{abstentions}/{len(current)}条件で経路なし／旧画像の生成は再現',font=font(30),fill='#182b3c')
    draw.text((24,63),'同一モデル・別画像の比較。実機未実行／古い経路を現在画像へ移していません。',font=font(22),fill='#a52e3a')
    for i,card in enumerate(cards):overview.paste(card,(0,100+850*i))
    output=args.experiment_dir/'control_comparison.jpg'
    overview.save(output,quality=94)
    report={'kind':'current_abstention_vs_archived_positive_control','hardware_actions':False,
            'old_route_copied_to_current_scene':False,'current_observation_conditions':len(current),
            'current_abstentions':abstentions,'records':records,'image':str(output)}
    if args.publish_member:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',args.publish_member):raise ValueError('Invalid member')
        hub=common.shared.discover_hub()
        analysis=hub/'state/analysis'
        folder=analysis/args.publish_member
        if not folder.is_dir() or folder.resolve().parent!=analysis.resolve():raise ValueError('Invalid analysis folder')
        base=json.loads((hub/'registry/site.json').read_text())['monitor_url'].rstrip('/')
        name=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-er-control-comparison-'+uuid.uuid4().hex[:8]
        report['publication']={'image_url':f'{base}/analysis/{args.publish_member}/{name}.jpg',
            'summary_url':f'{base}/analysis/{args.publish_member}/{name}.json'}
        common.shared.atomic_write(folder/(name+'.json'),(json.dumps(report,indent=2)+'\n').encode())
        common.shared.atomic_write(folder/(name+'.jpg'),output.read_bytes())
    output.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'output':str(output),'publication':report.get('publication')}))


if __name__=='__main__':main()
