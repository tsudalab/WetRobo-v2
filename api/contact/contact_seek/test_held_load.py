"""Contact identity regression tests, recorded data reviewed 2026-10-12.

No hardware access. The real run16 motor unloading must not become confirmed
table contact when its residual relaxes at the unchanged reported joint pose.
"""
import copy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contact_seek import assess_held_load


def recorded():
    root = Path(__file__).resolve().parents[2]/'see/molmo_er_grasp/run16_contact_seek'
    operation = json.loads((root/'contact_reviewed2/report.json').read_text())['operation']
    post = json.loads((root/'postcontact/report.json').read_text())
    return operation['detector'], operation['after'], [post['before'],post['after']]


def test_recorded_unloading_relaxes_without_pose_change():
    detector, stop, states = recorded()
    report = assess_held_load(detector,stop,states)
    assert report['classification'] == 'load_relaxed_contact_unresolved'
    assert report['stationary']
    assert not report['table_contact_confirmed']
    assert abs(report['held_signed_residual_Nm'][2]-.0538375186) < 1e-8


def test_persistent_load_still_does_not_confirm_contact():
    detector,stop,_ = recorded()
    held = copy.deepcopy(stop)
    held['torque_Nm'][2] = detector['baseline_signed_Nm'][2]+.6
    report = assess_held_load(detector,stop,[held])
    assert report['classification'] == 'load_persists_identity_unresolved'
    assert not report['table_contact_confirmed']


def test_pose_change_prevents_stationary_inference():
    detector,stop,states = recorded()
    states[-1]['q_rad'][0] += .01
    report = assess_held_load(detector,stop,states)
    assert report['classification'] == 'pose_changed_unresolved'


def test_opposite_load_is_not_original_event_persistence():
    detector,stop,_ = recorded()
    held = copy.deepcopy(stop)
    held['torque_Nm'][2] = detector['baseline_signed_Nm'][2]-.6
    report = assess_held_load(detector,stop,[held])
    assert not report['same_sign_event_load_persists']
    assert not report['table_contact_confirmed']
