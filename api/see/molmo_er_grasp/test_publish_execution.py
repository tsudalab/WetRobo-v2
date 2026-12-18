"""Offline regression of actual checkpoint provenance and raw display rotation."""
import json
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from publish_execution import load_records, same_recorded_pose, stage_name


class CheckpointTests(unittest.TestCase):
    def test_preparation_label_and_finite_arm_identity(self):
        self.assertIn('ER経路ではない',stage_name({'kind':'deterministic_preparation_hover'}))
        self.assertIn('途中停止',stage_name({'step':1,'error':'partial move','measured_joint_change_rad':.2,
            'metric_waypoint':{'metric_point_source':'unchanged_ER_approach_pixel_on_adapter_height_plane'}}))
        before={'arm':'a','q_rad':[0.,.1]}
        self.assertTrue(same_recorded_pose(before,before))
        self.assertFalse(same_recorded_pose(before,{'arm':'b','q_rad':[0.,.1]}))
        self.assertFalse(same_recorded_pose(before,{'arm':'a','q_rad':[float('nan'),.1]}))
    def test_failed_move_raw_after_image_is_rotated_and_dry_run_excluded(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'observation.json').write_text(json.dumps({'display_rotation_cw':90}))
            folder=root/'step-1-1000000000000000';folder.mkdir()
            image=folder/'after.png';Image.new('RGB',(72,96),'red').save(image)
            record={'dispatch_attempted':True,'error':'partial move','after':{'arm':'a','q_rad':[0,.1]},
                    'image_after':{'path':str(image),'frame_unix_s':1000,'raw_unrotated':True}}
            (folder/'report.json').write_text(json.dumps(record))
            dry=root/'dry';dry.mkdir();(dry/'report.json').write_text(json.dumps({'dispatch_attempted':False}))
            rows,excluded=load_records(root,[])
            self.assertEqual(len(rows),1);self.assertEqual(len(excluded),1)
            self.assertEqual(rows[0]['representative_after_image']['display_rotation_cw'],90)
            self.assertEqual(rows[0]['time_unix_s'],1000)
            self.assertEqual(rows[0]['error'],'partial move')
            # The supported string form also preserves evidence without .get errors.
            record['image_after']=str(image)
            (folder/'report.json').write_text(json.dumps(record))
            rows,_=load_records(root,[])
            self.assertEqual(rows[0]['representative_after_image']['path'],str(image))


if __name__=='__main__':unittest.main()
