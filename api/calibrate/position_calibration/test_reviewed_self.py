"""Check bounded image-mask removal without hardware access, 2026-10-16."""
import unittest
import numpy as np
from reviewed_self import cloud_mask


class ReviewMaskTests(unittest.TestCase):
    def test_retains_external_and_unprojectable_points(self):
        mask=np.zeros((10,10),bool);mask[4,5]=True
        points=np.array([[5,4,1],[6,4,1],[5,5,1],[5,4,-1],[15,4,1],[0,0,0]],float)
        removed,_=cloud_mask(points,np.eye(4),[1,1,0,0],mask)
        np.testing.assert_array_equal(removed,[True,False,False,False,False,False])

    def test_uses_measured_camera_transform(self):
        mask=np.zeros((10,10),bool);mask[4,5]=True
        transform=np.eye(4);transform[:3,3]=[10,20,30]
        removed,_=cloud_mask(np.array([[15,24,31],[5,4,1]],float),transform,[1,1,0,0],mask)
        np.testing.assert_array_equal(removed,[True,False])


if __name__=='__main__':unittest.main()
