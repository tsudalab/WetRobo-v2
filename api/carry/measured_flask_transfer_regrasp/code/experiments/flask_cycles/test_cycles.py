"""Offline invariants for transfer geometry and honest outcomes, 2026-10-13."""
import unittest
import numpy as np
from translate import ray_points
from metrics import summarize


class CycleTests(unittest.TestCase):
    def test_ray_volume_stays_between_declared_support_and_height(self):
        # Camera looks down onto z=0 from z=1, arbitrary image dimensions.
        points=ray_points([.4,.3,.6,.7],(801,601),[500,500,400,300],
            np.diag([1,-1,-1]),np.array([0,0,1]),np.array([0,0,1]),0,.04)
        self.assertAlmostEqual(float(points[:,2].min()),0)
        self.assertAlmostEqual(float(points[:,2].max()),.04)
        self.assertGreater(np.ptp(points[:,0]),0)

    def test_bad_box_rejected(self):
        with self.assertRaises(ValueError):
            ray_points([.6,.3,.4,.7],(801,601),[500,500,400,300],np.eye(3),np.zeros(3),np.array([0,0,1]),-1,.04)

    def test_lift_and_encoder_alone_are_not_complete_cycle(self):
        result=summarize([{'id':'a','lift':{'observed':True,'evidence':'actual-image'}}])
        self.assertEqual(result['attempts'],1)
        self.assertEqual(result['verified_complete_cycles'],0)

    def test_every_transition_needs_evidence(self):
        t={'id':'a',**{k:{'observed':True,'evidence':'actual-image'} for k in ('lift','supported_release','fresh_relocalization','regrasp_lift')}}
        self.assertEqual(summarize([t])['verified_complete_cycles'],1)
        t['fresh_relocalization']['evidence']=None
        self.assertEqual(summarize([t])['verified_complete_cycles'],0)

    def test_recovered_cycle_keeps_failed_grasp_in_denominator(self):
        t={'id':'a',**{k:{'observed':True,'evidence':'actual'} for k in ('lift','supported_release','fresh_relocalization','regrasp_lift')},
           'grasp_attempts':[{'id':'miss','lift_observed':False,'evidence':'miss-image'},
                             {'id':'retry','lift_observed':True,'evidence':'lift-image'}]}
        result=summarize([t])
        self.assertEqual(result['verified_complete_cycles'],1)
        self.assertEqual(result['grasp_verified_fraction'],.5)


if __name__=='__main__':unittest.main()
