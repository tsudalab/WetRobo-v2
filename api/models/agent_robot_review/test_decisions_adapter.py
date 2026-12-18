"""Offline adapter contract tests, last checked 2026-10-09; HTTP is always mocked.

Checks reuse of existing eight-question schema, resume identity, per-run limits,
unknown/crop labels, batch accounting, and rejection/uncertain delivery behavior.
"""
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
from decisions_adapter import compare, legacy_modules


class DecisionsAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.modules = legacy_modules()
        self.client, _, _ = self.modules
        Image.new('RGB', (32, 48), '#789abc').save(self.root/'rgb.jpg')
        self.catalogue = [dict(name=n, text_prompt=n) for n in ('culture_flask', 'gripper', 'flask_cap')]
        (self.root/'catalogue.json').write_text(json.dumps(self.catalogue))
        (self.root/'measurements.json').write_text(json.dumps(dict(find_object={'culture_flask':
            {'found': [dict(accepted=True, box_rgb_xyxy=[8, 8, 24, 24])]}})))
        unknown = {q['name']: dict(value=None, status='unknown', reason='unreviewed')
                   for q in self.client.questions(self.catalogue)}
        self.frame = dict(id='side_000', camera='side', image='rgb.jpg',
            image_sha256=hashlib.sha256((self.root/'rgb.jpg').read_bytes()).hexdigest(),
            measurements='measurements.json', display_rotated_cw_deg=90,
            ground_truth=unknown, crop_ground_truth=unknown)
        self.manifest = self.root/'manifest.jsonl'
        self.manifest.write_text(json.dumps(self.frame)+'\n')
        self.args = SimpleNamespace(data=self.root, frame_id='side_000', modes='upright,crop',
                                    live=False, resume=None, max_calls=2, budget_usd=.1)
        self.out = self.root/'out'

    def response(self, request, key):
        answers = []
        for q in request['questions']:
            if q['type'] == 'predicate':
                answers.append(dict(name=q['name'], type='predicate',
                                    probability=.9 if q['name']=='flask_on_table' else .1))
            else:
                answers.append(dict(name=q['name'], type='refusal'))
        return dict(model=self.client.MODEL, answers=answers,
                    usage=dict(input_tokens=100, output_tokens=0, total_tokens=100)), .3

    def live(self, effect=None):
        self.args.live = True
        with patch.object(self.client, 'load_key', return_value='fake-key'), \
             patch.object(self.client, 'call', side_effect=effect or self.response) as calls, \
             patch('decisions_adapter.time.sleep'):
            result = compare(self.args, self.out, self.modules)
            return result, calls.call_count

    def test_dry_no_credentials_or_network(self):
        with patch.object(self.client, 'load_key', side_effect=AssertionError('key read')), \
             patch.object(self.client, 'call', side_effect=AssertionError('network')):
            result = compare(self.args, self.out, self.modules)
        self.assertEqual(result['planned_calls'], 2)
        body = json.loads(gzip.decompress((self.out/'upright.request.json.gz').read_bytes()))
        self.assertEqual(len(body['questions']), 8)
        self.assertNotIn('ground_truth', json.dumps(body))

    def test_two_batches_usage_counted_once_and_unknown_unscored(self):
        result, count = self.live()
        self.assertEqual(count, 2)
        state = json.loads((self.out/'decisions.json').read_text())
        self.assertEqual(state['input_tokens'], 200)
        self.assertAlmostEqual(state['actual_usage_cost_usd'], .00002)
        self.assertTrue(state['advisory_only'])
        for request in state['requests']:
            self.assertTrue(all(a['assessment']['agreement'] is None for a in request['answers']))
            self.assertIn('table_support_yes_but_flask_visible_no', request['consistency_flags'])

    def test_bounded_run_then_resume_skips_paid_calls(self):
        self.args.max_calls = 1
        self.assertEqual(self.live()[1], 1)
        self.args.resume = self.out
        self.assertEqual(self.live()[1], 1)
        with patch.object(self.client, 'load_key', side_effect=AssertionError('already done')), \
             patch.object(self.client, 'call', side_effect=AssertionError('paid repeat')):
            result = compare(self.args, self.out, self.modules)
        self.assertEqual(result['new_calls'], 0)

    def test_changed_labels_refuse_resume_and_preserve_original_request(self):
        self.live()
        self.args.resume = self.out
        before = (self.out/'upright.request.json.gz').read_bytes()
        self.frame['ground_truth']['flask_visible']['value'] = True
        self.manifest.write_text(json.dumps(self.frame)+'\n')
        with self.assertRaisesRegex(ValueError, 'changed'):
            compare(self.args, self.out, self.modules)
        self.assertEqual(before, (self.out/'upright.request.json.gz').read_bytes())

    def test_daily_limit_stops_once_and_is_resumable(self):
        with self.assertRaises(RuntimeError):
            self.live(RuntimeError('Decisions HTTP 429; requests per day limit'))
        state = json.loads((self.out/'decisions.json').read_text())
        self.assertEqual(state['api_attempts'], 1)
        self.assertEqual(state['requests'][0]['status'], 'rejected')
        self.args.resume = self.out
        self.assertEqual(self.live()[1], 2)

    def test_timeout_is_not_retried_automatically(self):
        with self.assertRaises(RuntimeError):
            self.live(RuntimeError('connection timeout'))
        self.args.resume = self.out
        with self.assertRaisesRegex(ValueError, 'Uncertain'):
            compare(self.args, self.out, self.modules)

    def test_budget_prevents_credentials_and_network(self):
        self.args.live = True
        self.args.budget_usd = .001
        with patch.object(self.client, 'load_key', side_effect=AssertionError('unneeded key')):
            result = compare(self.args, self.out, self.modules)
        self.assertEqual(result['new_calls'], 0)

    def test_missing_crop_skipped_not_replaced_with_full_frame(self):
        (self.root/'measurements.json').write_text(json.dumps(dict(find_object={})))
        self.assertEqual(self.live()[1], 1)
        state = json.loads((self.out/'decisions.json').read_text())
        self.assertEqual(state['requests'][1]['status'], 'skipped')


if __name__ == '__main__':
    unittest.main()
