"""Regression checks for added public aperture monitoring, 2026-10-22."""
import unittest
from attachment_guard import ApertureGuard,monitored_executor
class Tests(unittest.TestCase):
    def test_stable(self):
        g=ApertureGuard(.64,.0014)
        for v in [.64,.63,.61,.64]:g.observe(v)
        self.assertIsNone(g.fault)
    def test_empty_stops_immediately(self):
        with self.assertRaises(RuntimeError):ApertureGuard(.64,.0014).observe(.0014)
    def test_three_changes_stop(self):
        g=ApertureGuard(.64,.0014)
        g.observe(.4);g.observe(.4)
        with self.assertRaises(RuntimeError):g.observe(.4)
    def test_missing(self):
        with self.assertRaises(RuntimeError):ApertureGuard(.64,.0014).observe(float('nan'))
    def test_cleanup_records_not_blocked(self):
        class Base:
            def __init__(self):self.records=[]
            def record(self,**data):self.records.append(data)
        g=ApertureGuard(.64,.0014)
        executor=monitored_executor(Base,g,lambda:.0014)()
        with self.assertRaises(RuntimeError):executor.record(phase='pre_step')
        executor.record(phase='fault');executor.record(phase='hold_measured')
        self.assertEqual(executor.records[-1]['phase'],'hold_measured')
    def test_empty_initial_refused(self):
        with self.assertRaises(ValueError):ApertureGuard(.0014,.0014)
if __name__=='__main__':unittest.main()
