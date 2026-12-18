"""Offline articulated-distance equivalence tests; checked 2026-10-12.

Compare the optimized routine with the original full-cloud KD query, including
random rotations, duplicate mesh/cloud points, ties and an unsampled minimum.
No hub, hardware, images, leases or motion calls.
"""
import unittest
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from validate_pose import sweep_distances


class ExactSweepTests(unittest.TestCase):
    def assert_original_equivalent(self, local, origins, rotations, cloud):
        distance, tool, obstacle = sweep_distances(local, origins, rotations, cloud)
        tree = cKDTree(cloud)
        for i, (origin, rotation) in enumerate(zip(origins, rotations)):
            world = local @ rotation.T+origin
            original_distance, original_index = tree.query(world, workers=4)
            closest = np.argmin(original_distance)
            self.assertAlmostEqual(distance[i], original_distance[closest], delta=1e-13)
            self.assertAlmostEqual(np.linalg.norm(tool[i]-obstacle[i]), original_distance[closest], delta=1e-13)
            self.assertLess(np.linalg.norm(world-tool[i], axis=1).min(), 1e-13)
            self.assertLess(np.linalg.norm(cloud-obstacle[i], axis=1).min(), 1e-13)

    def test_random_rotations_translations_duplicates(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                rng = np.random.default_rng(seed)
                local = rng.normal(size=(400,3))*.04
                local = np.vstack([local, local[::2], local[::3]])
                cloud = rng.normal(size=(2500,3))*.4
                cloud = np.vstack([cloud, cloud[::4]])
                rotations = Rotation.random(9, random_state=rng).as_matrix()
                origins = rng.normal(size=(9,3))*.2
                self.assert_original_equivalent(local,origins,rotations,cloud)

    def test_zero_and_symmetric_ties_across_scales(self):
        for scale in (0.,1e-12,1.,1e3):
            local = np.array([[0.,0,0],[2.,0,0],[0,0,0]])*scale
            cloud = np.array([[1.,0,0],[-1.,0,0],[0,1.,0],[1.,0,0]])*scale
            self.assert_original_equivalent(local,np.zeros((1,3)),np.eye(3)[None],cloud)

    def test_unsampled_vertex_minimum_preserved(self):
        local = np.zeros((1024,3)); local[:,0] = np.arange(1024)*.01
        cloud = np.array([[.07,0,.0001],[100,100,100]])
        self.assert_original_equivalent(local,np.zeros((1,3)),np.eye(3)[None],cloud)

    def test_many_poses_preserved(self):
        rotations = Rotation.from_euler('z',np.linspace(0,180,131),degrees=True).as_matrix()
        local = np.array([[.1,0,0],[0,0,0],[.1,0,0]])
        cloud = np.array([[0,.1,0],[.1,0,.02]])
        self.assert_original_equivalent(local,np.zeros((131,3)),rotations,cloud)


if __name__ == '__main__': unittest.main()
