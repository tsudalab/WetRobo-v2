"""Known-volume and rejected-intersection geometry tests; no robot connections."""
import itertools
import unittest
import numpy as np
from payload_visual_hull import (silhouette_halfspaces, intersect_payload,
                                 sphere_outer_halfspaces, conservative_cloud_gap)
from scipy.spatial import ConvexHull
from translate import audit_payload_cloud


class VisualHullTests(unittest.TestCase):
    def test_known_pyramid_frustum_volume_and_pose_transform(self):
        # |x/z|,|y/z| <= .1 and 1 <= z <= 2: integral .04*z^2 dz = .28/3.
        world=np.array(list(itertools.product((-1,1),(-1,1),(1,2))),dtype=float)
        rotation=np.array([[0,-1,0],[1,0,0],[0,0,1.]])
        origin=np.array([.3,-.2,.4])
        local=(world-origin)@rotation
        cone=silhouette_halfspaces([[-10,-10],[-10,10],[10,10],[10,-10]],
            [100,100,0,0],np.eye(3),np.zeros(3),rotation,origin)
        clipped,result=intersect_payload(local,cone)
        self.assertAlmostEqual(result['refined_volume_m3'],.28/3,places=9)
        camera=clipped@rotation.T+origin
        self.assertTrue(np.all(np.abs(camera[:,:2]/camera[:,2,None])<=.1+1e-9))
        self.assertTrue(np.all(camera[:,2]>=1-1e-9))
        self.assertTrue(np.all(camera[:,2]<=2+1e-9))

    def test_nonoverlapping_silhouette_rejected(self):
        vertices=np.array(list(itertools.product((-.1,.1),(-.1,.1),(1,2))),dtype=float)
        cone=silhouette_halfspaces([[100,100],[100,110],[110,110],[110,100]],
            [100,100,0,0],np.eye(3),np.zeros(3),np.eye(3),np.zeros(3))
        with self.assertRaisesRegex(ValueError,'no nondegenerate'):
            intersect_payload(vertices,cone)

    def test_sphere_planes_are_outer_bound(self):
        center=np.array([.2,-.5,.1]);radius=.136
        planes=sphere_outer_halfspaces(center,radius)
        random=np.random.default_rng(7).normal(size=(3000,3))
        points=center+radius*random/np.linalg.norm(random,axis=1)[:,None]
        self.assertLessEqual(float(np.max(points@planes[:,:3].T+planes[:,3])),1e-12)
        # The tangent polyhedron must contain at least the mathematical ball volume.
        box=center+np.array(list(itertools.product((-.3,.3),repeat=3)))
        vertices,result=intersect_payload(box,planes)
        self.assertGreaterEqual(result['refined_volume_m3'],4*np.pi*radius**3/3)
        self.assertTrue(np.all(np.linalg.norm(vertices-center,axis=1)>=radius-1e-9))

    def test_cloud_broad_phase_preserves_exhaustive_threshold_decisions(self):
        random=np.random.default_rng(51)
        vertices=random.normal(size=(80,3))*.07
        hull=ConvexHull(vertices)
        lower,upper=vertices.min(axis=0),vertices.max(axis=0)
        # Shell outside the hull includes distant points whose face bound differs
        # from AABB distance, and close points requiring the narrow phase.
        points=random.normal(size=(5000,3))
        points=points/np.linalg.norm(points,axis=1)[:,None]*random.uniform(.23,.5,(5000,1))
        faces=np.maximum(0,np.max(points@hull.equations[:,:3].T+hull.equations[:,3],axis=1))
        exhaustive=np.maximum(faces,np.linalg.norm(points-np.clip(points,lower,upper),axis=1))
        for margin in (.001,.01,.02,.05,.1,float(exhaustive.min())-.000001,
                       float(exhaustive.min())+.000001):
            result=conservative_cloud_gap(points,hull,lower,upper,margin)
            self.assertEqual(result['passes_required_margin'],bool(exhaustive.min()>=margin))
            self.assertLessEqual(result['minimum_lower_bound_m'],exhaustive.min()+1e-12)
            self.assertEqual(result['cloud_points_excluded'],0)

    def test_cloud_broad_phase_rejects_box_that_does_not_contain_payload(self):
        vertices=np.array(list(itertools.product((-.1,.1),repeat=3)))
        hull=ConvexHull(vertices)
        with self.assertRaisesRegex(ValueError,'contain the entire'):
            conservative_cloud_gap([[0,0,1]],hull,[-.05]*3,[.05]*3,.02)

    def test_integrated_sweep_includes_actual_sampling_allowance_before_pruning(self):
        vertices=np.array([[0,0,0],[.01,0,0],[0,.01,0],[0,0,.01]])
        cloud=np.array([[.025,.025,.025]])
        rotations=np.array([np.eye(3),np.eye(3)])
        origins=np.array([[0,0,0],[-.01,0,0]])
        result=audit_payload_cloud(vertices,cloud,rotations,origins,.02)
        self.assertAlmostEqual(result['sampling_allowance_m'],.01)
        self.assertAlmostEqual(result['required_margin_m'],.03)
        # AABB gap 25.98 mm exceeds base margin but is below actual 30 mm:
        # the face bound must be evaluated to avoid an unnecessary refusal.
        self.assertEqual(result['bounds'][0]['aabb_candidate_count'],1)
        self.assertTrue(all(b['passes_required_margin'] for b in result['bounds']))
        self.assertGreater(result['distances'].min(),.03)
        np.testing.assert_allclose(result['closest_obstacles'],np.repeat(cloud,2,axis=0))


if __name__=='__main__':
    unittest.main()
