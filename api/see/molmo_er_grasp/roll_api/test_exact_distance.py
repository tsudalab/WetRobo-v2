"""Exact broad-phase distance regression; no hub, hardware or saved state calls."""
import numpy as np
import pytest
from scipy.spatial import cKDTree
from test_tool_roll import roll


@pytest.mark.parametrize('seed',range(12))
def test_broad_phase_matches_all_pairs_nearest_query(seed):
    rng=np.random.default_rng(seed)
    world=rng.normal(size=(400,3))*.03+[.3,.2,.6]
    world=np.vstack([world,world[::3]])
    cloud=rng.normal(size=(2000,3))*.2+[.3,.2,.6]
    tree=cKDTree(cloud);expected=tree.query(world)[0].min()
    actual,j,k=roll._nearest_surface_pair(world,cloud,tree)
    assert actual==pytest.approx(expected,abs=1e-13,rel=1e-13)
    assert np.linalg.norm(world[j]-cloud[k])==pytest.approx(expected,abs=1e-13)


@pytest.mark.parametrize('scale',[0.,1e-12,1.,1e3])
def test_exact_zero_tiny_distance_and_ties(scale):
    world=np.array([[0.,0,0],[2.,0,0],[0,0,0]])*scale
    cloud=np.array([[1.,0,0],[-1.,0,0],[0,1.,0],[1.,0,0]])*scale
    tree=cKDTree(cloud)
    actual,j,k=roll._nearest_surface_pair(world,cloud,tree)
    assert actual==pytest.approx(tree.query(world)[0].min(),abs=1e-13)
    assert actual==pytest.approx(np.linalg.norm(world[j]-cloud[k]),abs=1e-13)


def test_unsampled_nearest_vertex_is_still_retained():
    world=np.zeros((1024,3));world[:,0]=np.arange(1024)*.01
    cloud=np.array([[.07,0,.0001],[100,100,100]])
    actual,j,k=roll._nearest_surface_pair(world,cloud,cKDTree(cloud))
    assert j==7 and k==0 and actual==pytest.approx(.0001)
