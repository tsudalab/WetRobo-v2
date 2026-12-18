"""Offline native receipt tests; no RPC, lease, model or arm needed."""
import json
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('contact_run_audit', Path(__file__).with_name('analyze_run.py'))
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


def test_composed_path_preserves_signed_load_and_tracking(tmp_path):
    log = tmp_path/'native.jsonl'
    rows = [
        dict(phase='baseline', unix_s=1., torque_Nm=[-1., 2.]),
        dict(phase='gain_ramp_displacement', unix_s=2., displacement_rad=[.01, 0.]),
        dict(phase='step', unix_s=3., q=[.1, .3], command=[.2, .2], torque_Nm=[-.2, 2.1]),
        dict(phase='final_settle', unix_s=4., q=[.12, .3], command=[.2, .2], torque_Nm=[-.3, 2.]),
        dict(phase='hold_measured', unix_s=5., q=[.12, .3]),
        dict(phase='holding_gains', unix_s=6.)]
    log.write_text('\n'.join(map(json.dumps, rows)))
    state = dict(q_rad=[0., 0.], ee_xyz_m=[0., 0., 0.], gripper_ratio=.6)
    native = dict(status='needs_image_review', motion_commanded=True, plan={}, stream={'log':str(log)})
    root = {'move':dict(before=state, after=state, stages={'motion':{'result':native}})}
    path = tmp_path/'report.json'
    path.write_text(json.dumps(root))
    result = api.analyze(path, tmp_path)
    assert result['dispatch_attempted'] is True
    assert result['signed_load']['maximum_residual_Nm'][0] == .8
    assert abs(result['joint_tracking']['final_settle']['last_measured_minus_command_rad'][0]+.08) < 1e-12
    assert result['cleanup']['measured_hold_logged'] is True
    assert result['table_touch_verified'] is False
    assert 'no_signed_detector_report' in api.analyze(path, tmp_path, True)['negative_control_assessment']
    assert 'log' not in native  # reader never mutates caller data


def test_undispatched_and_legacy_shapes(tmp_path):
    path = tmp_path/'report.json'
    path.write_text(json.dumps({'operation':{'status':'refused','plan':{}}}))
    assert api.analyze(path, tmp_path)['audit_result'] == 'preflight_only_not_a_detector_trial'
    legacy = {'operation':{'log':'saved', 'dispatch_attempted':True}}
    assert api.native_operation(legacy)[1]['log'] == 'saved'
