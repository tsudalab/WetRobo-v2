"""Offline invariants for portable image annotations; checked 2026-10-17."""
import base64
import copy
import hashlib
import io
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from PIL import Image
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from grasp_alignment import analyze_alignment,write_overlay


def case(size=(101,101)):
    buffer=io.BytesIO();Image.new('RGB',size,'gray').save(buffer,format='PNG')
    raw=buffer.getvalue()
    selection=dict(schema_version=1,image_sha256=hashlib.sha256(raw).hexdigest(),
        image_size_px=list(size),coordinate_space='normalized',
        face_corners=[[.2,.6],[.6,.6],[.6,.8],[.2,.8]],
        finger_points=[[.2,.2],[.6,.2]],finger_landmark='synthetic corresponding tips',
        provenance='synthetic test, not robot evidence')
    return raw,selection


def test_parallel_and_reversed_fingers():
    raw,s=case();result=analyze_alignment(raw,s)
    assert result['face_line_px']==[[20,70],[60,70]]
    assert result['projected_angle_difference_deg']==pytest.approx(0)
    s['finger_points'].reverse()
    assert analyze_alignment(raw,s)['projected_angle_difference_deg']==pytest.approx(0)


def test_perpendicular_and_scaled_images():
    for size in [(101,101),(201,201),(601,601)]:
        raw,s=case(size);s['finger_points']=[[.4,.1],[.4,.4]]
        assert analyze_alignment(raw,s)['projected_angle_difference_deg']==pytest.approx(90)


def test_pixels_agree_with_normalized():
    raw,s=case();baseline=analyze_alignment(raw,s)
    s['coordinate_space']='pixels'
    s['face_corners']=baseline['face_corners_px'];s['finger_points']=baseline['finger_line_px']
    assert analyze_alignment(raw,s)['face_line_px']==baseline['face_line_px']


@pytest.mark.parametrize('corners',[
    [[.2,.6],[.6,.8],[.6,.6],[.2,.8]], # crossed
    [[.2,.6],[.6,.6],[.4,.65],[.2,.8]], # concave
    [[.2,.6],[.6,.6],[.6,.6],[.2,.8]], # duplicate
    [[.2,.6],[.4,.6],[.6,.6],[.8,.6]], # collinear
])
def test_invalid_quadrilateral_rejected(corners):
    raw,s=case();s['face_corners']=corners
    with pytest.raises(ValueError):analyze_alignment(raw,s)


@pytest.mark.parametrize('field,value',[
    ('image_sha256','wrong'),('image_size_px',[999,999]),('coordinate_space','raw'),
    ('finger_points',[[.2,.2],[.2,.2]]),('finger_points',[[float('nan'),.2],[.4,.2]]),
    ('finger_points',[[1.1,.2],[.4,.2]]),('finger_landmark',''),('provenance',''),
    ('schema_version',2)])
def test_invalid_evidence_rejected(field,value):
    raw,s=case();s[field]=value
    with pytest.raises(ValueError):analyze_alignment(raw,s)


def test_original_bytes_and_dynamic_crop_preserved(tmp_path):
    raw,s=case();source=tmp_path/'source.png';source.write_bytes(raw)
    before=copy.deepcopy(s);out=tmp_path/'out'
    report=write_overlay(source,s,out)
    assert s==before and source.read_bytes()==raw and (out/'source.png').read_bytes()==raw
    assert report['hardware_motion'] is False and report['alignment_verified'] is False
    svg=ET.parse(out/'detail.svg').getroot()
    embedded=svg.find('{http://www.w3.org/2000/svg}image').attrib['{http://www.w3.org/1999/xlink}href']
    assert base64.b64decode(embedded.split(',',1)[1])==raw
    x,y,w,h=report['detail_viewbox_px']
    for px,py in report['face_corners_px']+report['finger_line_px']:
        assert x<=px<=x+w and y<=py<=y+h
    with pytest.raises(FileExistsError):write_overlay(source,s,out)
