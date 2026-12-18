"""Offline regressions from the upright flask trial; no robot connection."""
import json
import sys
from types import ModuleType, SimpleNamespace
from pathlib import Path
import numpy as np
import flask_pipette as api


class FlatTable:
    """A table frame for the arithmetic: up is +z, a point's height is its z."""

    def __init__(self, arm):
        self.up = np.array([0., 0., 1.])
        self.origin = np.zeros(3)

    def table(self, point):
        return np.asarray(point, float)


def test_upright_default_and_explicit_neck_lean():
    assert api.phase_config({}, {'phase': 'cap_hover'})['lean_deg'] == 0.
    assert api.phase_config({'lean_deg': 12.}, {'phase': 'cap_hover'})['lean_deg'] == 12.
    assert api.phase_config({'lean_deg': 12.}, {
        'phase': 'cap_hover', 'config': {'lean_deg': 3.}})['lean_deg'] == 3.


def test_aim_uses_same_fresh_report_as_hover(tmp_path):
    report = tmp_path/'point.json'
    report.write_text(json.dumps({'points': {'cap': {'point_m': [.2, .1, .4]}}}))
    config = {'cap_m': [9., 9., 9.], 'cap_report': str(report)}
    for phase in ('cap_hover', 'cap_close', 'aim_by_eye'):
        assert api.phase_config(config, {'phase': phase})['cap_m'] == [.2, .1, .4]
    assert config['cap_m'] == [9., 9., 9.]


def fake_dependencies(monkeypatch):
    calls = []
    micro = ModuleType('microtube_transfer')
    micro.run = lambda cfg, phase, output, dry: calls.append((phase, cfg, dry)) or {'returned': phase}
    routes = ModuleType('hub.routes')
    routes.MARKS = Path('/original/marks')
    routes.back = lambda arm, name: calls.append(('back', name, routes.MARKS)) or {'returned': name}
    hub = ModuleType('hub'); hub.routes = routes
    motion = ModuleType('hub.motion')
    motion.Arm = lambda name, token: SimpleNamespace(name=name)
    table = ModuleType('hub.calibrate_tip'); table.TableFrame = object
    modules = {'microtube_transfer': micro, 'right_capped_tube': ModuleType('right_capped_tube'),
               'native_cap_phases': ModuleType('native_cap_phases'), 'hub': hub,
               'hub.routes': routes, 'hub.motion': motion, 'hub.calibrate_tip': table}
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, 'path', list(sys.path))
    return calls, routes


def test_cap_phase_needs_no_route_store_and_preserves_it(monkeypatch, tmp_path):
    calls, routes = fake_dependencies(monkeypatch)
    config = {'hub_root': str(tmp_path), 'arm': 'test', 'steps': [{'phase': 'cap_hover'}]}
    result = api.run(config, tmp_path/'hover')
    assert calls[0][1]['lean_deg'] == 0.
    assert routes.MARKS == Path('/original/marks')
    assert result['steps'][0]['dispatch'] == 'returned'


def turn_receipt(angle, kind='turn', requested=-60):
    """A native receipt shaped like the 2026-12-11 opening stroke."""
    return {'actions': [{'request': {'kind': kind, 'angle_deg': requested},
                         'result': {'ok': True, 'achieved_angle_deg': angle}}]}


def test_ledger_is_the_shared_one_beside_the_task(tmp_path):
    # The accounting itself is cap/cap_rotation/cap_rotation_ledger.py and its
    # own tests; this runner only has to reach the task's single record.
    config = {'arm': 'arm2', 'total_open_deg': 360.}
    ledger = api.ledger_path(config, tmp_path/'task'/'open_stroke01')
    assert ledger == tmp_path/'task'/'cap_rotation.json'
    summary = api.record_rotation(ledger, turn_receipt(-59.051), config, 'open_stroke01')
    assert summary['turned_deg'] == 59.051 and summary['remaining_deg'] == 300.949
    assert json.loads(ledger.read_text())['opening_direction'] == -1


def test_lift_phase_carries_the_rotation_so_far(monkeypatch, tmp_path):
    calls, _ = fake_dependencies(monkeypatch)
    native = sys.modules['native_cap_phases']
    passed = []
    native.run = (lambda cfg, actions, folder, dry:
                  passed.append(cfg) or turn_receipt(-59.051))
    task = tmp_path/'task'
    config = {'hub_root': str(tmp_path), 'arm': 'arm2', 'total_open_deg': 360.}
    api.run(dict(config, steps=[{'phase': 'native', 'actions': [{'kind': 'turn'}]}]),
            task/'open_stroke01')
    # The native phases record into the same task ledger, not their own folder.
    assert passed[0]['cap_rotation_ledger'] == str(task/'cap_rotation.json')
    lift = api.run(dict(config, steps=[{'phase': 'lift'}]), task/'cap_off_lift01')
    assert lift['steps'][0]['cap_rotation']['remaining_deg'] == 300.949
    assert (task/'cap_rotation.json').exists()


def standing_flask(monkeypatch, tmp_path):
    """The 2026-12-11 scene: a cap top measured 85.1 mm above the table."""
    calls, _ = fake_dependencies(monkeypatch)
    cap = tmp_path/'cap.json'
    cap.write_text(json.dumps({'points': {'cap': {'point_m': [.2, .1, .0851]}}}))
    goals = []
    sys.modules['right_capped_tube'].run = (
        lambda cfg, phase, folder, dry: goals.append(cfg['goal_m']) or {'returned': phase})
    clearance = ModuleType('hub.clearance')
    clearance.jaw_point = lambda arm: {'jaw_point_m': [0., 0., 0.], 'jaw_tip_m': [0., 0., 0.]}
    monkeypatch.setitem(sys.modules, 'hub.clearance', clearance)
    sys.modules['hub'].clearance = clearance
    sys.modules['hub.calibrate_tip'].TableFrame = FlatTable
    sys.modules['hub.motion'].Arm = (
        lambda name, token=None: SimpleNamespace(name=name, ee=lambda: np.zeros(3)))
    return goals, {'hub_root': str(tmp_path), 'arm': 'arm1', 'token': 'fake',
                   'cap_report': str(cap), 'steps': [{'phase': 'jaw_target'}]}


def test_jaw_target_takes_the_standing_body_low_on_it(monkeypatch, tmp_path):
    # 「胴体を持つ位置がちょっと上すぎる」: the hold is a share of the body's own
    # measured height now, not a drop below the cap.
    goals, config = standing_flask(monkeypatch, tmp_path)
    report = api.run(config, tmp_path/'low')
    assert round(goals[-1][2], 4) == .0255          # 0.3 of the measured 85.1 mm
    hold = report['steps'][0]['body_hold']
    assert hold['fraction_of_body'] == .3 and hold['source'] == 'fraction'
    assert '25.5 mm above the support' in hold['says']


def test_an_explicit_drop_or_height_still_works_and_says_where_it_lands(monkeypatch, tmp_path):
    goals, config = standing_flask(monkeypatch, tmp_path)
    video = api.run(dict(config, body_below_cap_m=.04), tmp_path/'as_in_the_video')
    assert round(goals[-1][2], 4) == .0451          # what that run actually did
    assert video['steps'][0]['body_hold']['fraction_of_body'] == .53
    api.run(dict(config, body_grip_height_m=.022), tmp_path/'measured_height')
    assert round(goals[-1][2], 4) == .022
    api.run(dict(config, body_grip_fraction=.4), tmp_path/'own_share')
    assert round(goals[-1][2], 4) == .034


def test_lying_pickup_says_how_far_up_the_body_it_grips(monkeypatch, tmp_path):
    # The lying flask's own grip height is still used as given, but the receipt
    # now measures it against the object: 18 mm of a 25 mm body is 72% up.
    fake_dependencies(monkeypatch)
    sys.modules['hub.calibrate_tip'].TableFrame = FlatTable
    sys.modules['hub.motion'].Arm = lambda name, token=None: SimpleNamespace(name=name)
    right = sys.modules['right_capped_tube']
    right.save = lambda path, value: None
    right.run = lambda cfg, phase, folder, dry: {'returned': phase}
    points = tmp_path/'points.json'
    points.write_text(json.dumps({'points': {'cap': {'point_m': [.2, .1, .0214]},
                                             'bottom': {'point_m': [.28, .06, .025]}}}))
    config = {'hub_root': str(tmp_path), 'arm': 'arm1', 'token': 'fake',
              'points_report': str(points), 'body_fraction': .58, 'hover_height_m': .07,
              'retrieval_tilt_deg': 0, 'tilt_along_body': True,
              'steps': [{'phase': 'prepare_retrieval'}]}
    report = api.run(dict(config, jaw_height_m=.018), tmp_path/'as_in_the_video')
    hold = report['steps'][0]['body_hold']
    assert hold['height_above_support_m'] == .018 and hold['fraction_of_body'] == .72
    assert round(report['steps'][0]['result']['source_body_jaw_m'][2], 4) == .018
    low = api.run(config, tmp_path/'default_share')          # no explicit height
    assert low['steps'][0]['body_hold']['height_above_support_m'] == .0075
    assert round(low['steps'][0]['result']['source_body_jaw_m'][2], 4) == .0075


def test_return_uses_step_specific_mark_store(monkeypatch, tmp_path):
    calls, routes = fake_dependencies(monkeypatch)
    mark_store = tmp_path/'marks'
    api.run({'hub_root': str(tmp_path), 'arm': 'test', 'token': 'fake',
             'steps': [{'phase': 'back', 'config': {'marks_dir': str(mark_store)}}]}, tmp_path/'return')
    assert calls == [('back', 'pipette_pick', mark_store)]
