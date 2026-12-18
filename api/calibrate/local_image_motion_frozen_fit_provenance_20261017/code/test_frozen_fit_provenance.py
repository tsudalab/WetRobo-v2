"""Independent-holdout provenance regressions; synthetic only, 2026-10-17."""
import json
from pathlib import Path
import tempfile
import unittest
from probe_image_goal import validated_reference


class FrozenFitProvenance(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.parent=dict(motion_rank=3,holdout_last=True,rows=[dict(prediction_error_px=1.5)],
            baseline_sha256='frame',selection={'tool':'observed'},jacobian_px_per_m=[[1,0,0],[0,1,0]])
        self.path=Path(self.tmp.name)/'fit.json';self.path.write_text(json.dumps(self.parent))
        self.refresh={**self.parent,'holdout_last':False,'fixed_fit':str(self.path)}
    def test_unchanged_frozen_refresh_keeps_holdout(self):
        self.assertTrue(validated_reference(self.refresh)['holdout_last'])
    def test_changed_jacobian_rejected(self):
        self.refresh['jacobian_px_per_m']=[[2,0,0],[0,1,0]]
        with self.assertRaises(RuntimeError):validated_reference(self.refresh)
    def test_failed_independent_holdout_rejected(self):
        self.parent['rows'][0]['prediction_error_px']=3
        self.path.write_text(json.dumps(self.parent))
        with self.assertRaises(RuntimeError):validated_reference(self.refresh)


if __name__=='__main__':unittest.main()
