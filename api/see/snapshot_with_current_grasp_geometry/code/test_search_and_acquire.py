"""Offline orchestration test; no arm imported or accessed."""
import unittest
from search_and_acquire import search_and_acquire


class SearchAcquireTest(unittest.TestCase):
    def test_native_receipts_and_order(self):
        calls = []
        def search(**kw):
            calls.append(('search', kw))
            return {'results': []}
        def acquire(args):
            calls.append(('acquire', args))
            return {'leased': False, 'held_by': 'other'}
        result = search_and_acquire('body', {'arm': 'test'}, search=search, acquire=acquire)
        self.assertEqual([item[0] for item in calls], ['search', 'acquire'])
        self.assertEqual(result['acquire_arm']['held_by'], 'other')
        self.assertFalse(result['acquire_arm']['leased'])


if __name__ == '__main__':
    unittest.main()
