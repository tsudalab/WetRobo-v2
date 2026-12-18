"""Hardware-free checks of evidence binding and image-change measurement."""
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from PIL import Image
from compare_capture_pair import compare_pair


class PairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.reports=[]
        for i in range(2):
            pixels=np.zeros((10,10,3),dtype='uint8')
            if i: pixels[2:4,2:4]=255
            path=self.root/f'{i}.png';Image.fromarray(pixels).save(path)
            report={'stationary':True,'after':{'arm':'a','q_rad':[0.,0.], 'gripper_ratio':i},
                    'frames':[{'camera':'c','raw':str(path),'frame_unix_s':i,'display_rotated_cw_deg':0}]}
            p=self.root/f'{i}.json';p.write_text(json.dumps(report));self.reports.append(p)

    def run_pair(self, **kw):
        return compare_pair(*self.reports,{'c':[0,0,1,1]},self.root/'out',**kw)

    def test_counts_and_provenance(self):
        result=self.run_pair()
        self.assertEqual(result['cameras']['c']['changed_pixels'],4)
        self.assertEqual(result['opening_ratios'],[0,1])
        self.assertEqual(len(result['cameras']['c']['source_sha256'][0]),64)

    def test_changed_pose_refused_before_output(self):
        p=self.reports[1];r=json.loads(p.read_text());r['after']['q_rad'][0]=.1;p.write_text(json.dumps(r))
        with self.assertRaises(ValueError):self.run_pair()
        self.assertFalse((self.root/'out').exists())

    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):self.run_pair(threshold=float('nan'))


if __name__=='__main__':unittest.main()
