"""Exercise transfer handoffs without hardware, including measured retry."""
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
import transfer_held_tube as transfer


def test_measure_plan_binds_fresh_hole_without_motion(tmp_path, monkeypatch):
    events = []
    def measure(config, output):
        events.append('measure')
        return {'measurements': {'hole': {'point_m': [.2, .3, .4]}}}
    def preview(config, output):
        events.append('preview')
        assert config['insertion_hole_m'] == [.2, .3, .4]
        return [{'valid': True}]
    monkeypatch.setattr(transfer, 'measure_transfer_landmarks', measure)
    monkeypatch.setattr(transfer.tube, 'preview_yaws', preview)
    result = transfer.measure_and_plan({'planning': {
        'phase': 'preview_yaws', 'config': {'insertion_hole_m': [9,9,9]},
        'bindings': {'insertion_hole_m': 'hole'}}}, tmp_path)
    assert events == ['measure', 'preview']
    assert result['motion_commanded'] is False


def test_short_output_exposes_native_failure_despite_valid_plan(capsys):
    # Real failure shape: planning succeeded, execution stopped, then park was
    # visually folded but did not report reached. Neither can disappear behind
    # the much larger state/IK dumps.
    result = {'phase': 'move', 'plan': {'valid': True, 'stages': []},
              'steps': [{'status': 'contact', 'residual_mm': 29.6},
                        {'reached': False, 'worst_joint_error_rad': .0563}],
              'after': {'gripper_ratio': .326}, 'traceback': 'large details '*1000}
    transfer.tube.print_motion_receipt(result, '/run/example')
    output = capsys.readouterr().out
    assert 'report=/run/example/report.json' in output
    assert '"status": "contact"' in output and '29.6' in output
    assert '"reached": false' in output and '0.0563' in output
    assert '"plan_valid": true' in output
    assert 'large details' not in output


def test_measure_plan_hands_current_insertion_geometry_to_preview(tmp_path, monkeypatch):
    events = []
    current = {'measurements': {}, 'points': {'held_tip': {'head': [.2,.3]}},
               'hole': {'centre_m': [.3,.2,.1]}, 'length_mm': 119.,
               'insertion_body_direction': [0.,0.,-.119]}
    monkeypatch.setattr(transfer, 'measure_transfer_landmarks',
                        lambda *a: events.append('measure') or current)
    def phase(config, name, output, dry_run):
        events.append(name)
        assert dry_run is True
        if name == 'seat':
            for key in ('points','hole','length_mm','insertion_body_direction'):
                assert config[key] == current[key]
        return {'status': 'planned'}
    monkeypatch.setattr(transfer.tube, 'run', phase)
    transfer.measure_and_plan({'before_phase': {'phase':'free_holes','config':{}},
        'planning': {'phase':'seat',
                     'config':{'points':{'stale':True}}}}, tmp_path)
    assert events == ['free_holes', 'measure', 'seat']


def test_insertion_check_reuses_the_reviewed_capture(tmp_path, monkeypatch):
    measured = {'measurements': {'held_tip': {'point_m':[.2,.1,.05]}},
                'points': {'held_tip': {'head':[.2,.3]}},
                'hole': {'centre_m':[.2,.1,.1]}, 'length_mm': 115.}
    monkeypatch.setattr(transfer, 'measure_transfer_landmarks', lambda *a: measured)
    def second_capture(*args):
        raise AssertionError('Do not capture and triangulate the same selections again')
    monkeypatch.setattr(transfer.tube, 'run', second_capture)
    def insertion(config, points):
        assert points is measured['measurements']
        assert config['hole'] == measured['hole']
        assert config['length_mm'] == 115.
        return {'insertion': {'verdict':'in'}}
    monkeypatch.setattr(transfer.tube, 'insertion_from_measurements', insertion)
    result = transfer.measure_and_plan({'planning': {'phase':'check_insertion',
        'config': {'hole':{'stale':True},'length_mm':1.}}}, tmp_path)
    assert result['planning']['insertion']['verdict'] == 'in'
    assert result['motion_commanded'] is False


def test_seating_summary_retains_nested_native_contact(capsys):
    result = {'phase': 'seat', 'status': 'insertion_attempted', 'steps': [],
              'move': {'status': 'contact', 'residual_mm': 17.2},
              'plan': {'valid': True, 'stages': []}}
    summary = transfer.tube.execution_summary(result)
    assert summary['native_receipts'] == [{'status': 'contact', 'residual_mm': 17.2}]
    transfer.tube.print_motion_receipt(result, '/run/seat')
    output = capsys.readouterr().out
    assert '"status": "contact"' in output
    assert '"status": "insertion_attempted"' in output


def test_lying_target_uses_current_attachment_and_tilted_table():
    class Frame:
        up = np.array([0., 1., 1.])/np.sqrt(2)
        forward = np.array([1., 0., 0.])
        left = np.cross(up, forward)
        origin = np.array([.01, .2, .2])
        def robot(self, x, y, h):
            return self.origin+x*self.forward+y*self.left+h*self.up
        def table(self, p):
            d = np.asarray(p)-self.origin
            return np.array([d@self.forward,d@self.left,d@self.up])
    f = Frame()
    middle = f.robot(.32, .12, .064)
    offset = np.array([.01,.08,.08])
    r = transfer.lying_transfer_targets(f, middle+offset, middle,
                                      [.21,.05], .014, .05)
    np.testing.assert_allclose(np.asarray(r['place_m'])-offset, f.robot(.21,.05,.014))
    np.testing.assert_allclose(f.table(np.asarray(r['carry_m'][-1])-offset), [.21,.05,.064])
    # A different attachment and higher start are measured anew.
    middle2 = f.robot(.28,-.02,.10)
    r2 = transfer.lying_transfer_targets(f, middle2-offset, middle2,
                                       [.21,.05], .014, .05)
    np.testing.assert_allclose(np.asarray(r2['place_m'])+offset, f.robot(.21,.05,.014))
    assert len(r2['carry_m']) == 1


def test_the_lift_labels_the_close_in_the_wrist_picture_set(tmp_path, monkeypatch):
    """The close is written down with the jaws' width as its label; the lift is the first independent word
    on it, and the review's word replaces that one. Without those, a classifier of held-versus-empty would
    only learn the width rule it is meant to improve on (labowner's reader, 2026-12-08 video)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent/'grasp/wrist-grasp-outcome'))
    import wrist_grasp_outcome as outcome
    monkeypatch.setattr(outcome, 'records_dir', lambda: tmp_path)
    monkeypatch.setitem(sys.modules, 'grip_cap', SimpleNamespace(
        wrist_picture=lambda arm, tag, wait_s=12.: f'/pictures/{tag}.jpg'))
    arm = SimpleNamespace(name='arm4', gripper=lambda: .334,
                          profile={'gripper': {'empty_closed_ratio': .0014}})
    record = outcome.note('arm4', {'after-close': '/pictures/after-close.jpg'}, held=True, records=tmp_path)
    cfg = {'hub_root': '/unused', 'grasp_record': record}
    said = transfer.label_the_lift(arm, cfg, {'rise_mm': 86.5, 'holding': {'change_ratio': -.06}})
    assert said['record'] == record and said['held'] is True and said['label_source'] == 'lift'
    assert said['wrist_after_lift'] == '/pictures/after-lift.jpg'
    rows = outcome.rows('arm4', records=tmp_path)
    assert rows[-1]['confirms'] == record and rows[-1]['facts']['rise_mm'] == 86.5
    trainable = outcome.dataset('arm4', records=tmp_path)
    assert len(trainable) == 1 and trainable[0]['label_source'] == 'lift' and trainable[0]['jaws_held'] is True
    under_load = outcome.dataset('arm4', tag='after-lift', records=tmp_path)
    assert under_load[0]['picture'] == '/pictures/after-lift.jpg'      # the pads under load are an example too
    # An empty hand after the lift is the other half of the set, and the reviewer may overrule both.
    dropped = SimpleNamespace(name='arm4', gripper=lambda: .0016, profile=arm.profile)
    assert transfer.label_the_lift(dropped, cfg, {'rise_mm': 86.5})['held'] is False
    transfer.label_the_lift(arm, cfg, {}, held=True, label_source='image review')
    assert outcome.dataset('arm4', records=tmp_path)[0]['label_source'] == 'image review'


def test_a_lift_without_a_wrist_camera_leaves_the_set_alone(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent/'grasp/wrist-grasp-outcome'))
    import wrist_grasp_outcome as outcome
    monkeypatch.setattr(outcome, 'records_dir', lambda: tmp_path)
    monkeypatch.setitem(sys.modules, 'grip_cap', SimpleNamespace(wrist_picture=lambda arm, tag, wait_s=12.: None))
    arm = SimpleNamespace(name='arm4', gripper=lambda: .334, profile={})
    assert transfer.label_the_lift(arm, {'hub_root': '/unused'}, {'rise_mm': 80.}) == {}
    assert outcome.rows('arm4', records=tmp_path) == []


def test_retry_reuses_seat_and_checks_before_release(tmp_path, monkeypatch):
    events = []
    class Arm:
        p = np.zeros(3)
        aperture = .394
        def down_axis(self): return [0, 0, -1]
        def ee(self): return self.p
        def gripper(self): return self.aperture
        def grip(self, *args, **kwargs): raise AssertionError('Do not re-close after extraction')
        def move_path(self, points, **kwargs):
            self.p = np.asarray(points[-1]); self.aperture = .334; events.append('lift'); return {}
        def attached_payload(self): return self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def report(self): return {'samples': 3}
    # No close adapter exists in this fake: a repeated close must not be hidden
    # in the wrapper. A width change stays visible for the lift review.
    monkeypatch.setitem(sys.modules, 'grip_cap', SimpleNamespace(
        release=lambda a, **kw: events.append('release') or {}))
    monkeypatch.setattr(transfer.tube, 'seat', lambda *a: events.append('seat') or {})
    monkeypatch.setattr(transfer.tube, 'check_insertion', lambda *a: events.append('check') or {})
    measured = {'held_top': {'point_m': [0, 0, .128]},
                'held_tip': {'point_m': [0, 0, 0]}}
    def check_measured(config, current):
        assert current is measured
        events.append('check_measured')
        return {'measurements': current}
    monkeypatch.setattr(transfer.tube, 'insertion_from_measurements', check_measured)
    checks = []
    def review(label, receipt):
        events.append(label)
        if label == 'lifted':
            assert receipt['holding']['gripper_ratio'] == .334
            assert np.isclose(receipt['holding']['change_ratio'], -.06)
            assert 'holding_something' not in receipt['holding']
        if label == 'checked':
            checks.append(1)
            return {'action': 'retry' if len(checks) == 1 else 'release'}
        if label == 'seated' and checks:
            return {'measurements': measured}
        return {}
    r = transfer.transfer_held_tube(Arm(), {'hub_root': '/unused', 'extraction_m': .08,
                                         'measurements': {'stale': True}}, tmp_path, review)
    assert events == ['lift', 'lifted', 'seat', 'seated', 'check', 'checked',
                      'seat', 'seated', 'check_measured', 'checked', 'release', 'released']
    assert r['rise_mm'] == 80
    assert len(r['rounds']) == 2
    assert r['rounds'][1]['check']['measurements'] is measured
