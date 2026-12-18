"""Offline geometry regression for the 2026-12-15 inclined pull."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import numpy as np
from inclined_stroke import lift_travel, pull_point, travel, shoulder_path, torque_peaks, load_change


def probe():
    def hand(name, xyz):
        return dict(measured=dict(arm=name), geometry=dict(jaw_point_m=xyz, tool_axis=[0, 0, -1]))
    return dict(phase='probe', outward_robot=[2, 0, 0],
                seated=dict(body=hand('holder', [0, 0, 0]), cap=hand('turner', [.2, 0, 0])),
                lifted=dict(body=hand('holder', [0, .01, 0]), cap=hand('turner', [.215, 0, 0])))


class PullTest(unittest.TestCase):
    def test_opposing_shoulder_and_rocking_jaw(self):
        ref = probe()['seated']
        for row in ref.values():
            row['geometry']['ee_m'] = np.add(row['geometry']['jaw_point_m'], [0,0,.1])
        paths = shoulder_path(ref,np.eye(4),np.array([4.,0,3]),np.array([0.,0,1]),
                              [[20,25],[40,50]],[8,-8],np.eye(3))
        np.testing.assert_allclose(paths['body'][0][-1],[-.04,0,.1])
        for i,rot in enumerate(paths['cap'][1]['tool_rotations']):
            jaw = paths['cap'][0][i] + np.array(rot) @ [0,0,-.1]
            np.testing.assert_allclose(jaw,[.2+.02*(i+1),0,.015*(i+1)])

    def test_signed_loads(self):
        rows = [dict(tau=None),dict(tau=[-2,1]),dict(tau=[1,3])]
        np.testing.assert_equal(torque_peaks(dict(runs=dict(body=dict(rows=rows))))['body'],[2,3])
        self.assertEqual(load_change([0,-1.75],[[.1,-.25],[0,-1.8]]),(2,-1.5,0))

    def test_irregular_vector_is_normalized(self):
        pose = dict(ee_m=[.3, .1, .4], tool_axis=[0, 0, -1])
        np.testing.assert_allclose(pull_point(pose, 25, [3, 4, 0]), [.315, .12, .4])
        np.testing.assert_allclose(pull_point(pose, 25), [.3, .1, .425])

    def test_rotated_holder_and_measured_neck(self):
        t = np.array([[0, 1, 0, .1], [-1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
        with patch('top_down_reach.arm_to_arm', return_value=dict(transform=t, through_camera='shared')):
            result = lift_travel(probe())
        self.assertEqual(result, dict(cap_mm=15, body_mm=10, axial_mm=15, camera='shared',
                                      seated_mm=100, lifted_mm=105, relative_lift_mm=5))

    def test_without_shared_camera_keep_local_displacements(self):
        with patch('top_down_reach.arm_to_arm', return_value=dict(transform=None, through_camera=None)):
            result = lift_travel(probe())
        self.assertIsNone(result['relative_lift_mm'])
        self.assertEqual((result['cap_mm'], result['body_mm']), (15, 10))

    def test_audit_keeps_turn_free_probe_and_skips_preview(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for name, dry in [('draw', False), ('preview', True)]:
                (root/name).mkdir()
                (root/name/'report.json').write_text(json.dumps(dict(probe(), dry_run=dry, travel={'cap_mm':15})))
            travel(root)
            self.assertEqual(json.loads((root/'relative_travel.json').read_text()), [dict(run='draw',cap_mm=15)])


if __name__ == '__main__':
    unittest.main()
