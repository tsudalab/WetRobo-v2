import contextlib
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import client
import collect
import evaluate
import conditions

CAT=[dict(name=n,text_prompt=n) for n in ('culture_flask','flask_cap','gripper','light_bulb')]

class OfflineTests(unittest.TestCase):
    def test_key_missing_env_and_file_fallback(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{},clear=True), patch('client.Path.home',return_value=Path(d)):
            with self.assertRaisesRegex(RuntimeError,'Missing OpenAI API key'): client.load_key()
            folder=Path(d)/'.config/openai'; folder.mkdir(parents=True)
            (folder/'key').write_text('dummy-file-value\n')
            self.assertEqual(client.load_key(),'dummy-file-value')
            with patch.dict(os.environ,{'OPENAI_API_KEY':'dummy-env-value'}):
                self.assertEqual(client.load_key(),'dummy-env-value')

    def test_image_and_exact_baseline(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.jpg'; Image.new('RGB',(64,32)).save(p)
            full=client.build_request(p,CAT)
            text=client.build_request(p,CAT,False)
            removed=copy.deepcopy(full); removed['input'][0]['content'].pop()
            self.assertEqual(text,removed)
            self.assertEqual(json.loads(client.wire_bytes(full)),full)
            self.assertEqual(client.estimate_tokens(full)['image_32px_patches'],2)
            with self.assertRaisesRegex(ValueError,'cap'): client.encode_image(p,cap=1)
            full['input'][0]['content'][1]['image_url']='https://example.com/image.jpg'
            with self.assertRaisesRegex(ValueError,'Inline'): client.validate_request(full)

    def test_response_shapes_refusals_and_accounting(self):
        qs=client.questions(CAT)[:4]
        response=dict(model=client.MODEL,usage=dict(input_tokens=120,output_tokens=0,total_tokens=120),answers=[
            dict(type='predicate',name=qs[0]['name'],probability=.9),
            dict(type='refusal',name=qs[1]['name']),
            dict(type='choice',name=qs[2]['name'],choice='culture_flask',confidence=.8,
                 probabilities=[dict(value=x['value'],probability=p) for x,p in zip(qs[2]['choices'],[.8,.1,.1])]),
            dict(type='score',name=qs[3]['name'],score=1.1,confidence=.7,
                 probabilities=[dict(value=i,label=x['label'],probability=p) for i,(x,p) in enumerate(zip(qs[3]['levels'],[.1,.7,.2]))])])
        client.validate_response(response,qs)
        self.assertIsNone(evaluate.assess(response['answers'][1],dict(value=True))['agreement'])
        self.assertAlmostEqual(evaluate.assess(response['answers'][3],dict(value=1))['absolute_error'],.1)
        response['answers'][0]['probability']=float('nan')
        with self.assertRaises(ValueError): client.validate_response(response,qs)

    def test_unknown_never_counts_as_negative_and_percentiles(self):
        truth=collect.derive({},['culture_flask','flask_cap'])
        self.assertTrue(all(x['value'] is None for x in truth.values()))
        self.assertIsNone(evaluate.assess(dict(type='predicate',probability=0),truth['flask_on_table'])['agreement'])
        self.assertEqual(evaluate.percentile([1,2,3],.5),2)
        self.assertAlmostEqual(evaluate.percentile([1,2,3],.95),2.9)
        self.assertIsNone(evaluate.percentile([],.95))

    def test_no_auth_redirect(self):
        self.assertIsNone(client.NoRedirect().redirect_request(None,None,None,None,None,None))

    def test_rotation_and_crop_anchor_and_missing_truth(self):
        from PIL import Image
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            im=Image.new('RGB',(80,120),'black')
            im.paste('red',(0,0,40,60)); im.save(root/'rgb.jpg')
            frame=dict(id='side_000',image='rgb.jpg',measurements='measurements.json',
                image_sha256=hashlib.sha256((root/'rgb.jpg').read_bytes()).hexdigest(),
                display_rotated_cw_deg=90,ground_truth={'flask_visible':dict(value=True)})
            measurements=dict(find_object={'culture_flask':dict(found=[dict(accepted=True,box_rgb_xyxy=[10,20,30,60])])})
            (root/'measurements.json').write_text(json.dumps(measurements))
            variants=conditions.prepare(frame,root,root/'out')
            with Image.open(variants['upright']['path']) as upright:
                self.assertEqual(upright.size,(120,80))
                self.assertGreater(upright.getpixel((100,10))[0],200) # top-left moved top-right
            self.assertEqual(variants['crop']['crop_box_xyxy'],[0,0,40,80])
            self.assertEqual(variants['crop']['output_size'],[384,192])
            self.assertIsNone(conditions.truth_for(frame,'crop','flask_visible')['value'])
            self.assertTrue(conditions.truth_for(frame,'upright','flask_visible')['value'])
            measurements['find_object']={'gripper':measurements['find_object']['culture_flask']}
            (root/'measurements.json').write_text(json.dumps(measurements))
            self.assertEqual(conditions.prepare(frame,root,root/'fallback')['crop']['anchor'],'gripper')

    def test_budget_stops_before_paid_request(self):
        from PIL import Image
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); im=root/'rgb.jpg'; Image.new('RGB',(32,32)).save(im)
            (root/'catalogue.json').write_text(json.dumps(CAT))
            (root/'measurements.json').write_text(json.dumps(dict(find_object={})))
            frames=[dict(id=f'{cam}_{i}',camera=cam,unix_s=i,image='rgb.jpg',
                image_sha256=hashlib.sha256(im.read_bytes()).hexdigest(),display_rotated_cw_deg=0,
                measurements='measurements.json',ground_truth=collect.derive({},['culture_flask','flask_cap']))
                for cam in ('side','overhead') for i in range(20)]
            (root/'manifest.jsonl').write_text('\n'.join(json.dumps(f) for f in frames))
            with patch('sys.argv',['evaluate.py','--data',str(root),'--out',str(root/'out'),'--budget-usd','0.001']),patch('evaluate.load_key',return_value='dummy'),patch('evaluate.call',side_effect=AssertionError('network')):
                with self.assertRaisesRegex(RuntimeError,'Budget'): evaluate.main()
            result=json.loads((root/'out/results.json').read_text())
            self.assertFalse(result['complete'])
            self.assertEqual(result['api_calls'],0)

    def test_metrics_use_actual_usage_and_exclude_unknown(self):
        rows=[]
        for i,truth in enumerate((True,False,None)):
            answer=dict(type='predicate',probability=.9)
            label=dict(value=truth,status='proxy' if truth is not None else 'unknown')
            rows.append(dict(camera='side',question='flask_on_table',mode='image',truth=label,
                assessment=evaluate.assess(answer,label),answer=answer,latency_s=i+1,
                usage=dict(input_tokens=100,output_tokens=0),estimate=dict(input_tokens_estimate=999)))
        metric=next(m for m in evaluate.summarize(rows) if m['camera']=='all')
        self.assertEqual(metric['evaluated_n'],2)
        self.assertEqual(metric['agreement'],.5)
        self.assertEqual(metric['input_tokens'],300)
        self.assertAlmostEqual(metric['nominal_cost_usd'],.00003)
        self.assertEqual(metric['latency_p50_s'],2)
        self.assertEqual(metric['yes_n'],1)
        self.assertEqual(metric['no_n'],1)
        self.assertEqual(metric['mean_probability_on_yes'],.9)
        self.assertEqual(metric['mean_probability_on_no'],.9)

    def test_dry_run_never_loads_key_or_calls_network(self):
        from PIL import Image
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); im=root/'rgb.jpg'; Image.new('RGB',(32,32)).save(im)
            digest=hashlib.sha256(im.read_bytes()).hexdigest()
            (root/'catalogue.json').write_text(json.dumps(CAT))
            (root/'measurements.json').write_text(json.dumps(dict(find_object={})))
            frames=[dict(id=f'{cam}_{i}',camera=cam,unix_s=i,image='rgb.jpg',image_sha256=digest,
                         display_rotated_cw_deg=0,measurements='measurements.json',ground_truth=collect.derive({},['culture_flask','flask_cap']))
                    for cam in ('side','overhead') for i in range(20)]
            (root/'manifest.jsonl').write_text('\n'.join(json.dumps(f) for f in frames))
            with patch('sys.argv',['evaluate.py','--dry-run','--data',str(root),'--out',str(root/'out')]),patch('evaluate.load_key',side_effect=AssertionError('key read')),patch('evaluate.call',side_effect=AssertionError('network')),contextlib.redirect_stdout(io.StringIO()):
                evaluate.main()
            r=json.loads((root/'out/results.json').read_text())
            self.assertEqual(r['api_calls'],0)
            self.assertEqual(r['requests'],1280)
            self.assertEqual(r['totals']['skipped'],320)
            self.assertTrue(r['complete'])
            self.assertTrue(all(m['agreement'] is None for m in r['metrics']))

if __name__=='__main__': unittest.main()
