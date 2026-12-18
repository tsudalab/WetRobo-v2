"""Check that explicit self-edge review cannot remove points outside its box."""
import numpy as np
import pytest
from self_mask_boundary import reviewed_boundary


def test_padding_is_bounded_and_reviewed():
    mask=np.zeros((9,9),bool);mask[4,4]=True
    inside=np.zeros_like(mask);inside[3:6,3:6]=True
    with pytest.raises(ValueError):reviewed_boundary(mask,inside,1)
    with pytest.raises(ValueError):reviewed_boundary(mask,inside,4,'reviewed')
    assert np.array_equal(reviewed_boundary(mask,inside),mask)
    padded=reviewed_boundary(mask,inside,3,'Actual bare robot boundary')
    assert np.array_equal(padded,inside)
