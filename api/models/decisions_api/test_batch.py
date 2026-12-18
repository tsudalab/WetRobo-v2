import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
import batch_evaluate as batch
import client
import collect

CAT=[dict(name=n,text_prompt=n) for n in ('culture_flask','flask_cap','gripper')]


class BatchTests(unittest.TestCase):
    def dataset(self,root):
        image=root/'rgb.jpg'; Image.new('RGB',(32,32)).save(image)
        (root/'catalogue.json').write_text(json.dumps(CAT))
        (root/'measurements.json').write_text(json.dumps(dict(find_object={})))
        frames=[dict(id=cam+'_000',camera=cam,unix_s=1,image='rgb.jpg',
            image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),display_rotated_cw_deg=0,
            measurements='measurements.json',ground_truth=collect.derive({},['culture_flask','flask_cap'])) for cam in ('side','overhead')]
        (root/'manifest.jsonl').write_text('\n'.join(json.dumps(x) for x in frames))

    @staticmethod
    def response(req,key):
        answers=[]
        for q in req['questions']:
            if q['type']=='predicate': a=dict(type='predicate',name=q['name'],probability=.1)
            elif q['type']=='choice':
                a=dict(type='choice',name=q['name'],choice=q['choices'][0]['value'],confidence=1,
                    probabilities=[dict(value=x['value'],probability=int(i==0)) for i,x in enumerate(q['choices'])])
            else:
                a=dict(type='score',name=q['name'],score=0,confidence=1,
                    probabilities=[dict(value=i,probability=int(i==0)) for i in range(len(q['levels']))])
            answers.append(a)
        return dict(model=client.MODEL,answers=answers,usage=dict(input_tokens=100,output_tokens=0,total_tokens=100)),.3

    def test_shared_usage_counted_once_and_resume_no_repeats(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); self.dataset(root)
            argv=['batch_evaluate.py','--data',str(root),'--out',str(root/'out'),'--interval-s','0']
            with patch.object(batch,'HERE',root),patch('sys.argv',argv),patch.object(batch,'load_key',return_value='dummy'),patch.object(batch,'call',side_effect=self.response) as call:
                batch.main()
                self.assertEqual(call.call_count,6)
            result=json.loads((root/'out/results.json').read_text())
            self.assertTrue(result['complete'])
            self.assertEqual(result['api_calls'],6)
            self.assertEqual(len(result['records']),48)
            self.assertEqual(result['totals']['input_tokens'],600)
            self.assertAlmostEqual(result['totals']['actual_usage_cost_usd'],.00006)
            self.assertAlmostEqual(sum(m['equal_share_allocated_cost_usd'] for m in result['metrics'] if m['camera']=='all'),.00006)
            with patch.object(batch,'HERE',root),patch('sys.argv',argv+['--resume']),patch.object(batch,'load_key',return_value='dummy'),patch.object(batch,'call',side_effect=AssertionError('paid repeat')):
                batch.main()
            resumed=json.loads((root/'out/results.json').read_text())
            self.assertEqual(resumed['api_calls'],6)
            self.assertEqual(resumed['records'],result['records'])
            original=batch.build_request
            def changed(*args,**kwargs):
                req=original(*args,**kwargs)
                req['input'][0]['content'][0]['text']+=' changed'
                return req
            with patch.object(batch,'HERE',root),patch('sys.argv',argv+['--resume']),patch.object(batch,'load_key',return_value='dummy'),patch.object(batch,'build_request',side_effect=changed),patch.object(batch,'call',side_effect=AssertionError('paid repeat')):
                with self.assertRaisesRegex(ValueError,'changed prompts'): batch.main()
            preserved=json.loads((root/'out/results.json').read_text())
            self.assertEqual(preserved['api_calls'],6)
            self.assertEqual(preserved['records'],result['records'])

    def test_daily_limit_stops_without_long_sleep(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); self.dataset(root)
            error='Decisions HTTP 429; '+json.dumps(dict(error=dict(code='rate_limit_exceeded',message='requests per day limit'),rate_limit_headers={'retry-after':'1728'}))
            argv=['batch_evaluate.py','--data',str(root),'--out',str(root/'out'),'--interval-s','0']
            with patch.object(batch,'HERE',root),patch('sys.argv',argv),patch.object(batch,'load_key',return_value='dummy'),patch.object(batch,'call',side_effect=RuntimeError(error)) as call,patch.object(batch.time,'sleep') as sleep:
                with self.assertRaisesRegex(RuntimeError,'Daily/long'): batch.main()
                self.assertEqual(call.call_count,1)
                self.assertTrue(all(c.args[0]<1 for c in sleep.call_args_list))
            result=json.loads((root/'out/results.json').read_text())
            self.assertFalse(result['complete'])
            self.assertEqual(result['api_calls'],0)
            self.assertIn('Daily/long',result['requests'][0]['error'])

if __name__=='__main__': unittest.main()
