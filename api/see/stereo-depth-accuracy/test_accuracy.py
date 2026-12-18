"""Offline checks of the pinhole conversion, finite depth, repeat statistics and saved experiment."""
import unittest
from evaluate import Path, read, np, measure, map_pixel, score, diagnose

class Accuracy(unittest.TestCase):
    def test_pixel(self):
        k=dict(fx=100,fy=200,cx=18,cy=15)
        m=dict(fx=90,fy=180,cx=17,cy=12,colour_intrinsics=k)
        np.testing.assert_allclose(map_pixel(m,[28,35]),[26,30])
    def test_patch(self):
        m=dict(fx=10,fy=10,cx=3,cy=3)
        z=np.zeros((7,7))
        z[0,0]=np.nan
        self.assertEqual(measure(m,z,(3,3),True),(None,0))
        z[2,2]=.12
        p,cov=measure(m,z,(3,3),True)
        self.assertAlmostEqual(cov,1/49)
        np.testing.assert_allclose(p,[0,0,120])
    def test_stats(self):
        a=[dict(fs=dict(coverage=1,level_mm=np.array([3,4,x])),B=np.eye(3)) for x in (-2,2)]
        r=score(a,np.zeros(3),'fs')
        self.assertEqual(r['horizontal'],5)
        self.assertEqual(r['vertical'],2)
        self.assertAlmostEqual(r['spread'],np.sqrt(8))
    def test_run(self):
        rows=read(Path(__file__).parent/'results/measurements.json')
        self.assertEqual(len(rows),14)
        times=set()
        for r in rows:
            frames=r['frames']
            self.assertEqual(len({s['time'] for s in frames}),5)
            times.update(s['time'] for s in frames)
            for k in ('native','fs','literal'):
                e=np.array([s[k]['error_robot'] for s in frames if s[k]['level_mm'] is not None])
                self.assertAlmostEqual(np.linalg.norm(e,axis=1).mean(),r[k]['distance'])
                self.assertTrue(0<=r[k]['coverage']<=1)
        self.assertEqual(len(times),35)
        self.assertGreater(min(r['fs']['distance'] for r in rows if r['target']=='Clear face'),25)
        self.assertGreater(min(diagnose(rows)['heldout_rms_mm']),10)
