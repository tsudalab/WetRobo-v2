"""Offline checks for stroke accounting, including an empty regrip and a recovery."""
from pathlib import Path
import tempfile
import unittest
import json
from summarize import summarize


class SummaryTest(unittest.TestCase):
    def test_strokes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/'result.json').write_text('{"recovery":["reverse"],"open":true,"close":false}')
            for i,(key,angle,credit) in enumerate([
                ('o1',-90,True), ('o2',-90,False), ('reverse',-80,True), ('k1',70,None)
            ]):
                path=d/key
                path.mkdir()
                (path/'step.json').write_text(json.dumps(dict(
                    op='open' if angle < 0 else 'close', angle=angle, rise=1,
                    start=i*30,end=i*30+20,after={'grip':.26},body_end={'grip':.42})))
                (path/'review.json').write_text(json.dumps(dict(relative=credit,note='test')))
            (d/'draw').mkdir()
            (d/'draw/step.json').write_text('{"start":51,"end":59}')
            r,rows=summarize(d)
            self.assertEqual(r['open_wrist_turns'],.25)
            self.assertEqual(r['open_strokes'],2)
            self.assertEqual(r['reviewed'],4)
            self.assertEqual(r['draw_s'],59)
            self.assertIsNone(rows[-1]['relative'])
            self.assertFalse(r['close'])

    def test_incomplete_is_unscored(self):
        with tempfile.TemporaryDirectory() as tmp:
            r,rows=summarize(Path(tmp))
            self.assertEqual(rows,[])
            self.assertNotIn('close',r)


if __name__ == '__main__':
    unittest.main()
