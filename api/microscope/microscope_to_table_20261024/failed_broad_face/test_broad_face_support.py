"""Reject unsupported release interpretations without hardware; 2026-10-24."""
import unittest
from support_landmark import verify_broad_face_support


class BroadFaceTests(unittest.TestCase):
    def test_requires_event_matching_image_and_visible_support(self):
        obs={'frame_s':123.}
        contact={'observation':obs,'max_descent_m':.02,'result':{
            'dispatch_attempted':True,'detector':{'event':{'joint_indices':[4]}},
            'measured_at_stop':{'descent_m':.0015}}}
        review={k:True for k in ('resting_face_on_table','face_contact_visible',
            'support_footprint_clear','no_other_support','tool_clear_of_other_objects',
            'stable','opening_sweep_clear')}
        review.update(evidence='Visible face on clear broad table',limitations='Manual RGB judgement')
        self.assertEqual(verify_broad_face_support(contact,obs,review)['measured_descent_m'],.0015)
        for key in ('face_contact_visible','no_other_support','tool_clear_of_other_objects'):
            with self.assertRaises(ValueError):
                verify_broad_face_support(contact,obs,dict(review,**{key:False}))
        with self.assertRaises(ValueError):
            verify_broad_face_support(contact,{'frame_s':124.},review)
        contact['result']['detector']['event']=None
        with self.assertRaises(ValueError):
            verify_broad_face_support(contact,obs,review)


if __name__=='__main__':unittest.main()
