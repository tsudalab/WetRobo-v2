"""Pure geometry tests for axis-changing jaw goals, 2026-10-13."""
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from carry_jaw_plan import flange_for_jaw

class JawTests(unittest.TestCase):
    def test_changed_rotation_preserves_target_not_old_offset(self):
        offset=np.array([.01,-.02,.12]);target=np.array([.4,.1,.8])
        rotation=Rotation.from_euler('xyz',[.2,-.4,.7]).as_matrix()
        flange=flange_for_jaw(target,rotation,offset)
        np.testing.assert_allclose(flange+rotation@offset,target,atol=1e-14)
        self.assertGreater(np.linalg.norm(flange+offset-target),.01)
    def test_nonfinite_runtime_geometry_rejected(self):
        with self.assertRaises(ValueError):flange_for_jaw([0,0,float('nan')],np.eye(3),[0,0,.12])

if __name__=='__main__':unittest.main()
