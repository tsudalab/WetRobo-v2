"""Offline regression: translation unchanged; exact rotational snapshots rendered."""
import hashlib
import importlib.util
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod


def bundle():
    return {'model':np.array([[-.01,0,0],[.01,0,0],[0,0,.02]]),'cloud':np.array([[.04,0,0]]),
        'start':np.zeros(3),'waypoints':np.array([[.03,0,0]]),'up':[0,0,1],
        'result':{'margin_m':.02,'segments':[{'segment':0,'closest_obstacle_m':[.04,0,0],'min_clearance_m':.01}]}}


def test_original_translation_pixel_identical():
    old=load(ROOT/'baseline/hub/refusal_video.py','baseline_video')
    new=load(ROOT/'proposed/hub/refusal_video.py','proposed_video')
    expected=[hashlib.sha256(np.asarray(im).tobytes()).hexdigest() for im in old.render(bundle())]
    actual=[hashlib.sha256(np.asarray(im).tobytes()).hexdigest() for im in new.render(bundle())]
    assert actual==expected


def test_rotating_world_snapshots_change_display_without_translation():
    new=load(ROOT/'proposed/hub/refusal_video.py','rotating_video');b=bundle()
    b['waypoints']=np.array([[0,0,0]])
    b['models_world']=np.array([b['model'],[[0,-.01,0],[0,.01,0],[.02,0,0]]])
    images=new.render(b)
    assert len(images)==75
    assert np.count_nonzero(np.asarray(images[0])!=np.asarray(images[-1]))>10
