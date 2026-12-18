"""Recorder reuses native guarded opening, never writes calibration or wrist motion."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from calibrate_mount_run import record_mount


class RecorderTests(unittest.TestCase):
    def test_native_policy_companion_frames_and_final_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            state={'arm':'a','q_rad':[0,0], 'gripper_ratio':1.}
            class Arm:
                def __init__(self,name):self.name=name
                def state(self):return dict(state)
            frame=types.SimpleNamespace(rgb=np.zeros((8,8,3),dtype='uint8'),depth=np.ones((4,4)),
                fx=10,fy=10,cx=4,cy=4,scale_x=2,scale_y=2,unix_s=1.)
            calls=[]
            vision=types.SimpleNamespace(snapshot=lambda name:frame)
            def native(name,camera,**kw):
                calls.append((name,camera,kw))
                for _ in range(13):vision.snapshot(camera)
                return {'measured':True}
            hub=types.ModuleType('hub')
            hub.vision=vision;hub.calibrate=types.SimpleNamespace(mount_rotation=native)
            hub.registry=types.SimpleNamespace(ROOT=root,MONITOR_URL='http://test')
            hub.identity=types.SimpleNamespace(current_member=lambda:'tester')
            motion=types.ModuleType('hub.motion');motion.Arm=Arm
            with patch.dict(sys.modules,{'hub':hub,'hub.motion':motion}):
                result=record_mount(hub_root=root,output=root/'run',arm_name='a',camera='side',companion_cameras=['head'])
            self.assertEqual(calls,[('a','side',{'wrist_turns_rad':(0.,),'record':False})])
            self.assertEqual(result['cameras']['head']['frames'],13)
            self.assertFalse(result['calibration_changed'])
            self.assertEqual(result['max_joint_change_rad'],0)
            self.assertTrue((root/'run'/'report.json').exists())


if __name__=='__main__':unittest.main()
