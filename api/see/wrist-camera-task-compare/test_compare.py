"""Offline protocol regression tests. No Arm instance or frame broker."""
import unittest
import tempfile
from judge import wilson,metrics,tabulate
from trial import read,Path,views,write_csv,dump,np
from slide import watch_shift

class TestComparison(unittest.TestCase):
    def test_small_n(self):
        self.assertAlmostEqual(wilson(0,5)[1],.43448,4)
        self.assertAlmostEqual(wilson(5,5)[0],.56552,4)
        self.assertAlmostEqual(wilson(2,5)[1],.76928,4)
    def test_errors(self):
        case=dict(motion_error=[3,4,5],cam_error=[0,-11,4],travel=[3,0,-24])
        s=metrics(case)
        self.assertEqual((s['camera_xy'],s['motion_xy'],s['travel_xy']),(11,5,3))
        case['travel']=[0,0,0]
        self.assertIsNone(metrics(case)['motion_xy'])
    def test_patch_slide(self):
        image=np.random.default_rng(12).integers(0,256,(90,120,3),dtype=np.uint8)
        follow=watch_shift(image,np.roll(image,5,axis=1),[60,45])
        self.assertAlmostEqual(follow['shift_px'],5.,delta=.25)
    def test_vary(self):
        for name in ['clear','circle','cap']:
            t=read(Path(__file__).parent/(name+'.json'))
            starts=[tuple(next(views(t,i))[0]) for i in range(10)]
            self.assertEqual(len(set(starts)),10)
    def test_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'run'
            d=root/'S01'
            d.mkdir(parents=True)
            dump(d/'trial.json',dict(start=1,id='S01',camera='M',success=0,total_s=1))
            write_csv(root)
            tabulate(root)
            self.assertIn('S01',(root.parent/'TRIALS.md').read_text())

class Evidence(unittest.TestCase):
    """Read compact rows if present. Raw frames can already have moved to the archive."""
    def setUp(self):
        path=Path(__file__).parent/'run/results.json'
        if not path.exists():self.skipTest('Run data local to the workspace')
        self.rows=read(path)
    def test_crossover(self):
        for task in ['circle','cap','clear']:
            block=[r for r in self.rows if r['task']==task]
            for i,r in enumerate(block):
                self.assertEqual(r['camera'],'MDDM'[i%4])
                other={'M':'d405','D':'module2'}[r['camera']]
                self.assertFalse(any(other in path for path in r['pictures']))
                if task=='clear' or r['camera']=='M':self.assertEqual(r['method'],'colour stereo')
    def test_scored(self):
        for r in self.rows:
            self.assertIn(r['success'],[0,1])
            np.testing.assert_allclose(np.subtract(r['point'],r['reference']),r['cam_error'],atol=.001)
            np.testing.assert_allclose(np.subtract(r['endpoint'],r['goal']),r['motion_error'],atol=.001)
            if r['task']=='circle':self.assertEqual(r['success'],int(r['arrival'] and r['landing_mm']<=5))
            elif r['success']:
                self.assertGreater(r['width_mm'],0)
                self.assertIn('lift_width',r)
                self.assertIn('return_error',r)
                self.assertFalse(r['slide_release'])
                for phase in ('lift','back','after'):
                    self.assertTrue(any('/'+phase+'/' in path for path in r['pictures']))
