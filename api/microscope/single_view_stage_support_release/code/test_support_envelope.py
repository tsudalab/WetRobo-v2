"""Metric footprint regressions: projected overlap must not permit overhang."""
import unittest
import numpy as np
from audit_support_envelope import planar_margins

class FootprintTests(unittest.TestCase):
    def test_fully_inside_with_uncertainty(self):
        support=np.array([[0,0],[.14,0],[.14,.10],[0,.10]])
        body=np.array([[.03,.025],[.11,.025],[.11,.075],[.03,.075]])
        self.assertGreaterEqual(planar_margins(body,support).min(),.02)

    def test_centre_inside_does_not_certify_corners(self):
        support=np.array([[0,0],[.14,0],[.14,.10],[0,.10]])
        body=np.array([[-.01,.02],[.10,.02],[.10,.08],[-.01,.08]])
        self.assertGreater(planar_margins(body.mean(axis=0)[None],support).min(),0)
        self.assertLess(planar_margins(body,support).min(),0)

    def test_edge_contact_has_no_uncertainty_margin(self):
        support=np.array([[0,0],[1,0],[1,1],[0,1]])
        self.assertEqual(planar_margins([[0,.5]],support).min(),0)

if __name__=='__main__':unittest.main()
