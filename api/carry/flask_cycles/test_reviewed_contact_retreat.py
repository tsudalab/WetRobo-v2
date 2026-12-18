"""Reject deeper, lateral, unreviewed or uncleared contact escapes."""
import itertools
import numpy as np
from reviewed_contact_retreat import audit_contact_retreat


def test_escape_constraints():
    cube=np.array(list(itertools.product([-.01,.01],[-.01,.01],[.99,1.01])))
    cloud=np.array([[0,0,.992],[.1,0,1.]])
    world=np.array([cube+[0,0,d] for d in np.linspace(0,.04,9)])
    args=(world,cloud,np.eye(4),[100,100,50,50],(101,101),[0,0,.04],[0,0,1],.02,.005,[[.45,.45,.55,.55]])
    assert audit_contact_retreat(*args)['accepted']
    for idx,value in [(0,world[::-1]),(5,[.01,0,.04]),(9,[[0,0,.1,.1]])]:
        bad=list(args);bad[idx]=value
        assert not audit_contact_retreat(*bad)['accepted']
    bad=list(args);bad[0]=world[:4]
    assert not audit_contact_retreat(*bad)['accepted']
