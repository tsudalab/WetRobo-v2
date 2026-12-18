"""Offline 3D criterion: projected parallel lines must not imply parallel planes."""
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from face_plane import fit_observed_plane, line_plane_angle, measure_face_plane


def test_angle_is_line_to_plane_and_rotation_invariant():
    assert line_plane_angle([[0,0,1], [1,0,1]], [0,0,-1]) == pytest.approx(0)
    # Both lines project horizontally; one goes strongly into depth.
    assert line_plane_angle([[0,0,1], [1,0,2]], [0,0,-1]) == pytest.approx(45)
    assert line_plane_angle([[0,0,2], [1,0,1]], [0,0,1]) == pytest.approx(45)
    rotation = np.linalg.qr(np.random.default_rng(10).normal(size=(3,3)))[0]
    points = np.array([[0,0,1], [1,0,2]])@rotation.T + [10,20,30]
    assert line_plane_angle(points, rotation@[0,0,1]) == pytest.approx(45)


def test_plane_fit_reusable_without_cli_or_robot():
    x,y = np.meshgrid(np.linspace(-.02,.02,9), np.linspace(-.02,.02,9))
    points = np.c_[x.ravel(), y.ravel(), (.7+.3*x-.2*y).ravel()]
    result, keep = fit_observed_plane(points)
    expected = np.array([.3,-.2,-1]); expected /= np.linalg.norm(expected)
    assert result['face_normal_camera'] == pytest.approx(expected)
    assert result['rms_m'] < 1e-12 and keep.all()
    with pytest.raises(ValueError, match='Collinear'):
        fit_observed_plane(np.c_[np.arange(12),np.zeros(12),np.ones(12)])


@pytest.fixture
def frame_case(tmp_path):
    rgb = np.zeros((40,40,3), dtype=np.uint8)
    depth = np.ones((40,40))
    Image.fromarray(rgb).save(tmp_path/'image.png')
    np.savez(tmp_path/'frame.npz', rgb=rgb, depth=depth, intrinsics=[100,100,20,20])
    (tmp_path/'report.json').write_text(json.dumps(dict(camera='offline', frame_s=1.)))
    selection = dict(schema_version=1,
        image_sha256=hashlib.sha256((tmp_path/'image.png').read_bytes()).hexdigest(),
        image_size_px=[40,40], coordinate_space='pixels', target_id='cap',
        face_polygon=[[10,20],[30,20],[30,30],[10,30]],
        finger_points=[[10,5],[30,5]], finger_landmark='synthetic pad points',
        face_landmark='synthetic front plane', provenance='Offline simulation')
    def frame(camera,rgb,depth,fx,fy,cx,cy,sx,sy,unix_s):
        return SimpleNamespace(camera=camera,rgb=rgb,depth=depth,fx=fx,fy=fy,cx=cx,cy=cy,
                               scale_x=sx,scale_y=sy,unix_s=unix_s)
    vision = SimpleNamespace(Frame=frame, valid_depth=lambda d: np.isfinite(d)&(d>0),
        rgb_to_depth_index=lambda f,u,v: (int(v),int(u)),
        backproject=lambda f,r,c: np.c_[(c-20)/100,(r-20)/100,np.ones(len(r))],
        point_at=lambda f,u,v,window: dict(point_m=[u/100,v/100,1.], valid_fraction=1.))
    return tmp_path, selection, vision


def test_measurement_keeps_hidden_finger_unknown(frame_case):
    path, selection, vision = frame_case
    selection['finger_points'][1] = None
    r = measure_face_plane(path/'image.png', path, selection, path/'out', vision=vision, tolerance_deg=5)
    assert r['plane']['points'] > 12
    assert r['line_plane_angle_deg'] is None and r['parallel_within_tolerance'] is None
    assert not r['hardware_motion'] and not r['extrinsics_used']


def test_real_3d_measurement_keeps_original_source(frame_case):
    path, selection, vision = frame_case
    r = measure_face_plane(path/'image.png', path, selection, path/'out', vision=vision, tolerance_deg=5)
    assert r['line_plane_angle_deg'] == pytest.approx(0)
    assert r['parallel_within_tolerance'] is True and not r['grasp_verified']
    assert (path/'image.png').read_bytes() == (path/'out/source.png').read_bytes()


def test_visual_approximation_survives_depth_dropout(frame_case):
    path, selection, vision = frame_case
    selection.update(approximately_parallel=True, parallelism_evidence='Operator accepts actual visible orientation')
    vision.point_at = lambda *a, **k: dict(point_m=None, valid_fraction=0.)
    r = measure_face_plane(path/'image.png', path, selection, path/'out', vision=vision)
    assert r['line_plane_angle_deg'] is None and r['approximately_parallel'] is True
    assert r['parallelism_evidence'] == selection['parallelism_evidence']


def test_approximate_review_is_not_invented_for_hidden_tips(frame_case):
    path, selection, vision = frame_case
    selection.update(approximately_parallel=True, parallelism_evidence='Synthetic review')
    selection['finger_points'][1] = None
    r = measure_face_plane(path/'image.png', path, selection, path/'out', vision=vision)
    assert r['approximately_parallel'] is None


def test_rgb_and_depth_exposure_must_match(frame_case):
    path, selection, vision = frame_case
    Image.new('RGB', (40,40), 'white').save(path/'image.png')
    selection['image_sha256'] = hashlib.sha256((path/'image.png').read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='RGB-D frame'):
        measure_face_plane(path/'image.png', path, selection, path/'out', vision=vision)
