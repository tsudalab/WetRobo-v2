import unittest
from gripper_contact import contact_candidate

class ContactTests(unittest.TestCase):
    def history(self):
        return [{'t':i*.02,'position':20.,'current':8,'load':60} for i in range(12)]

    def test_loaded_stopped_closing_is_contact(self):
        self.assertTrue(contact_candidate(self.history(),18))

    def test_free_motion_is_not_contact(self):
        h=self.history()
        for i,x in enumerate(h):x['position']-=i*.05
        self.assertFalse(contact_candidate(h,18))

    def test_unloaded_stop_is_not_contact(self):
        h=self.history()
        for x in h:x['current']=0
        self.assertFalse(contact_candidate(h,18))

    def test_goal_reached_is_not_contact(self):
        self.assertFalse(contact_candidate(self.history(),20))

    def test_brief_spike_is_not_contact(self):
        self.assertFalse(contact_candidate(self.history()[:5],18))

if __name__=='__main__':unittest.main()
