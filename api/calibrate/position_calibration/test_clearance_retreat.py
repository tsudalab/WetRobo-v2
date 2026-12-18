"""Reject worsening, re-entry and insufficient escape in geometric review."""
import unittest
from clearance_retreat import clears_occupied_margin
class ReviewTest(unittest.TestCase):
    def test_escape(self):self.assertTrue(clears_occupied_margin([.015,.018,.022,.028,.026],.02))
    def test_initial_dip(self):self.assertFalse(clears_occupied_margin([.015,.014,.022,.03],.02))
    def test_vertex_exchange(self):self.assertTrue(clears_occupied_margin([.015,.018,.01797,.022,.03],.02))
    def test_approach_oscillation(self):self.assertFalse(clears_occupied_margin([.015,.018,.017,.022,.03],.02))
    def test_reentry(self):self.assertFalse(clears_occupied_margin([.015,.022,.019,.03],.02))
    def test_no_margin(self):self.assertFalse(clears_occupied_margin([.015,.016,.017],.02))
    def test_nonfinite(self):self.assertFalse(clears_occupied_margin([.015,float('nan'),.03],.02))
    def test_near_contact(self):self.assertFalse(clears_occupied_margin([.009,.02,.03],.02))
if __name__=='__main__':unittest.main()
