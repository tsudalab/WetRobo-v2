"""Audit saved segment-start rejection and propose unapplied patches, 2026-10-12.

Reads a workspace action report and only hub motion logs in that action's time
window. No Arm imports, hardware or registry writes. The rejected kit preflight
currently occurs before its first record, so the exact offending start/target
may be unavailable. Last-hold to report-state reconstruction is explicitly an
inference, never substituted for that missing measurement.

Writes separate hub and kit patches beside the audit; does NOT apply either.
The hub proposal re-clips the pending target AFTER settling from the fresh start,
and reports that actual segment. The kit proposal records preflight inputs before
existing checks. Neither changes limit, tracking, torque, gain or workspace guards.
"""
import argparse
import ast
import difflib
import json
from pathlib import Path

import numpy as np


def numeric_constant(source, name):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return float(ast.literal_eval(node.value))
    raise ValueError(f'Missing numeric constant {name}')


def reclip_pending_target(pending_target, settled_start, limit):
    start = np.asarray(settled_start, float)
    return start+np.clip(np.asarray(pending_target, float)-start, -limit, limit)


def proposed_sources(hub, kit):
    replacements = [
        ('            start = self.q()\n            try:\n',
         '            start = self.q()\n'
         '            # Settling can move the arm after move_joints_to planned this\n'
         '            # segment. Re-clip from this fresh start on every attempt.\n'
         '            segment_target = start + np.clip(np.asarray(target_q, float) - start,\n'
         '                                             -MAX_SEGMENT_RAD, MAX_SEGMENT_RAD)\n'
         '            try:\n'),
        ('                        start, target_q, duration_s=duration_s, rate_hz=30.0,\n',
         '                        start, segment_target, duration_s=duration_s, rate_hz=30.0,\n'),
        ('                return {"log": str(log), "settled_first": settled, "attempt": attempt}\n',
         '                return {"log": str(log), "settled_first": settled, "attempt": attempt,\n'
         '                        "start_q_rad": start.tolist(), "target_q_rad": segment_target.tolist(),\n'
         '                        "planned_target_q_rad": np.asarray(target_q).tolist()}\n'),
        ('            self._stream(q + step, duration_s)\n            achieved = self.q() - q\n',
         '            streamed = self._stream(q + step, duration_s)\n'
         '            settled_start = np.asarray(streamed["start_q_rad"])\n'
         '            step = np.asarray(streamed["target_q_rad"]) - settled_start\n'
         '            achieved = self.q() - settled_start\n'),
    ]
    for old, new in replacements:
        if hub.count(old) != 1:
            raise RuntimeError('Hub source changed; review patch generation before proceeding')
        hub = hub.replace(old, new)
    old = '        start = vector(self.rpc.get_right_joint_positions())\n        if np.max(np.abs(start-expected_start)) > START_ERROR_RAD:\n'
    new = ('        start = vector(self.rpc.get_right_joint_positions())\n'
           '        self.record(phase="segment_preflight", expected_start=expected_start.tolist(),\n'
           '                    measured_start=start.tolist(), target=target.tolist(),\n'
           '                    max_segment_rad=float(np.max(np.abs(target-start))),\n'
           '                    segment_limit_rad=MAX_JOINT_SEGMENT_RAD,\n'
           '                    start_error_rad=float(np.max(np.abs(start-expected_start))))\n'
           '        if np.max(np.abs(start-expected_start)) > START_ERROR_RAD:\n')
    if kit.count(old) != 1:
        raise RuntimeError('Kit source changed; review evidence patch generation')
    kit = kit.replace(old, new)
    compile(hub, 'proposed_hub_motion.py', 'exec')
    compile(kit, 'proposed_right_joint_motion.py', 'exec')
    return hub, kit


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--kit-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    report = json.loads(args.report.read_text())
    begin = float(report['pose']['created_unix_s'])
    end = args.report.stat().st_mtime
    arm_name = report['before']['arm']
    logs = []
    for path in (args.hub_root/'state/motion').glob(arm_name+'-*'):
        try:
            timestamp = float(path.name[len(arm_name)+1:])
        except ValueError:
            continue
        if not begin <= timestamp <= end+.001:
            continue
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        plan = next((row for row in rows if row.get('phase')=='plan'), None)
        hold = next((row for row in reversed(rows) if row.get('phase')=='hold_measured'), None)
        logs.append({'path': str(path), 'timestamp': timestamp, 'plan': plan, 'hold_measured': hold,
                     'complete': next((row for row in rows if row.get('phase')=='complete'), None),
                     'fault': next((row for row in rows if row.get('phase')=='fault'), None),
                     'preflight': [row for row in rows if row.get('phase')=='segment_preflight']})
    logs.sort(key=lambda item: item['timestamp'])
    hub_source = (args.hub_root/'hub/motion.py').read_text()
    kit_source = (args.kit_root/'rollout/right_joint_motion.py').read_text()
    hub_limit = numeric_constant(hub_source, 'MAX_SEGMENT_RAD')
    kit_limit = numeric_constant(kit_source, 'MAX_JOINT_SEGMENT_RAD')
    audit = {'action_report': str(args.report.resolve()), 'recorded_error': report.get('error'),
             'log_window_unix_s': [begin, end], 'completed_segments': sum(bool(item['complete']) for item in logs),
             'segments': logs, 'hub_segment_limit_rad': hub_limit, 'kit_segment_limit_rad': kit_limit,
             'contact_load_fault': report.get('contact_load', {}).get('fault'),
             'exact_rejected_preflight_record_available': any(item['preflight'] for item in logs),
             'hardware_commands': False, 'patches_applied': False}
    if logs and logs[-1]['hold_measured']:
        held = np.asarray(logs[-1]['hold_measured']['q'])
        after = np.asarray(report['after']['q_rad'])
        pending = reclip_pending_target(report['pose']['predicted_q'], held, hub_limit)
        fixed = reclip_pending_target(pending, after, hub_limit)
        audit['reconstruction_not_exact_failed_preflight'] = {
            'last_recorded_hold_q_rad': held.tolist(), 'later_report_q_rad_rounded': after.tolist(),
            'later_minus_hold_rad': (after-held).tolist(), 'inferred_pending_target_from_last_hold_rad': pending.tolist(),
            'inferred_segment_from_later_state_rad': (pending-after).tolist(),
            'inferred_max_segment_rad': float(np.max(abs(pending-after))),
            'inferred_over_limit_rad': float(np.max(abs(pending-after))-kit_limit),
            'proposed_reclipped_target_from_later_state_rad': fixed.tolist(),
            'proposed_max_segment_rad': float(np.max(abs(fixed-after))),
            'limitations': ['outer-loop planning read and rejected executor start/target were not logged',
                            'last hold and rounded later state bracket settling but are not the exact rejected inputs']}
    audit['diagnosis'] = 'Code confirms segment clipping precedes _stream settling. Saved joint-5 settling is consistent with consuming the 10mrad headroom and causing the unchanged segment guard to reject before dispatch. Exact rejected input pair is unavailable; no evidence here of a torque/collision/tracking fault.'
    proposed_hub, proposed_kit = proposed_sources(hub_source, kit_source)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, old, new, relative in [('hub_segment_reclip.patch', hub_source, proposed_hub, 'hub/motion.py'),
                                     ('kit_preflight_evidence.patch', kit_source, proposed_kit, 'rollout/right_joint_motion.py')]:
        patch = ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), fromfile='a/'+relative, tofile='b/'+relative))
        (args.output/name).write_text(patch)
    audit['proposed_patch_roots'] = {'hub_segment_reclip.patch': str(args.hub_root), 'kit_preflight_evidence.patch': str(args.kit_root)}
    (args.output/'audit.json').write_text(json.dumps(audit, indent=2)+'\n')
    print(json.dumps({'audit': str(args.output/'audit.json'), 'completed_segments': audit['completed_segments'],
                      'reconstruction': audit.get('reconstruction_not_exact_failed_preflight'),
                      'patches_applied': False}, indent=2))


if __name__ == '__main__':
    main()
