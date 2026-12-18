"""Blocker acceleration preserves the original full sampled point union."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from inspect_sweep_blockers import blocking_indices


def test_matches_original_with_duplicates_ties_and_many_poses():
    rng=np.random.default_rng(7)
    local=rng.normal(size=(100,3))*.03
    local=np.vstack([local,local])
    cloud=np.vstack([rng.normal(size=(900,3))*.15, local, local+[.02,0,0]])
    origins=rng.normal(size=(12,3))*.1
    origins[0]=0
    rotations=Rotation.random(12,random_state=rng).as_matrix();rotations[0]=np.eye(3)
    radius=.02
    expected=np.zeros(len(cloud),bool);tree=cKDTree(cloud)
    for origin,rotation in zip(origins,rotations):
        for indices in tree.query_ball_point(local@rotation.T+origin,np.nextafter(radius,0)):
            expected[indices]=True
    np.testing.assert_array_equal(blocking_indices(local,origins,rotations,cloud,radius),expected)
