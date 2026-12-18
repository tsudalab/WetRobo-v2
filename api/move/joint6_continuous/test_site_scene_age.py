"""Regression: skipped collision frames have no fabricated image timestamp."""
from pathlib import Path
import sys
import unittest
import json
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[5]))
from hub import tool_roll,clearance


class SceneAgeTests(unittest.TestCase):
    def test_skip_receipt_is_strict_json_without_fake_clearance(self):
        receipt=clearance.skipped_check('side')
        json.dumps(receipt,allow_nan=False)
        self.assertIsNone(receipt['frame_unix_s'])
        self.assertIsNone(receipt['segments'][0]['min_clearance_m'])

    def test_explicit_current_opt_out(self):
        with patch.object(clearance,'path_check_enabled',return_value=False):
            self.assertEqual(tool_roll.scene_age_s({'skipped':'site policy','frame_unix_s':None}),0.)

    def test_enabled_policy_invalidates_skipped_receipt(self):
        with patch.object(clearance,'path_check_enabled',return_value=True):
            with self.assertRaisesRegex(RuntimeError,'timestamp'):
                tool_roll.scene_age_s({'skipped':'site policy','frame_unix_s':None})

    def test_missing_frame_without_explicit_skip_refuses(self):
        with patch.object(clearance,'path_check_enabled',return_value=False):
            with self.assertRaises(RuntimeError):tool_roll.scene_age_s({'frame_unix_s':None})

    def test_real_frame_age_preserved(self):
        with patch.object(tool_roll.time,'time',return_value=123.):
            self.assertEqual(tool_roll.scene_age_s({'frame_unix_s':100.}),23.)


if __name__=='__main__':unittest.main()
