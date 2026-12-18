"""At-most-once dispatch and honest evidence tests; no hardware, 2026-10-13."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import live_dispatch as live


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = {'hub_root': str(self.root), 'python': sys.executable,
                       'arm': 'test-arm', 'camera': 'test-camera', 'run_dir': str(self.root / 'run')}
        self.observation = self.root / 'observation.json'
        self.observation.write_text(json.dumps({'arm': 'test-arm', 'camera': 'test-camera', 'object': 'target'}))
        self.review = self.root / 'views.json'
        self.review.write_text('{}')

    def prepare(self, phase='lift', action_id='a', **extra):
        inputs = {'observation': str(self.observation), 'retreat_m': .04}
        inputs.update(extra)
        return live.prepare_action(self.config, phase, action_id, **inputs)

    def child(self, report, returncode=0):
        def create(command, **kwargs):
            class Process:
                pid = 12345
                def wait(inner):
                    episode = Path(command[command.index('--run-dir') + 1])
                    output = episode / f'{command[2]}-123'
                    output.mkdir()
                    (output / 'report.json').write_text(json.dumps(report))
                    return returncode
            return Process()
        return create

    def test_prepare_only_and_unique_output(self):
        with patch.object(live.subprocess, 'Popen') as popen:
            plan = self.prepare()
            self.assertFalse(popen.called)
        command = json.loads(plan.read_text())['command']
        self.assertEqual(command[2], 'retreat')
        self.assertIn('--execute', command)
        self.assertEqual(command[command.index('--retreat-m') + 1], '0.04')
        with self.assertRaises(FileExistsError):
            self.prepare()

    def test_close_uses_timed_guarded_native_script(self):
        plan = self.prepare('close', reviewed_views=str(self.review))
        command = json.loads(plan.read_text())['command']
        self.assertEqual(command[2], 'close')
        self.assertEqual(command[command.index('--close-duration-s') + 1], '1.0')

    def test_carry_scene_review_is_forwarded_and_hash_bound(self):
        (self.root/'frame_1.npz').write_bytes(b'bound test archive')
        lift = self.root/'lift.json'
        lift.write_text(json.dumps({'before': {'arm': 'test-arm'}}))
        scene = self.root/'scene.json'
        scene.write_text('{"source_report":"frozen-refusal.json"}')
        plan = self.prepare('carry', lift_report=str(lift), reviewed_views=str(self.review),
            reviewed_scene=str(scene), raw_box=[.1,.2,.3,.4],
            object_height_bound_m=.04, direction=[1,0,0], distance_m=.05, preserve_tool_axis=True)
        command = json.loads(plan.read_text())['command']
        self.assertIn('--preserve-tool-axis', command)
        self.assertEqual(command[command.index('--reviewed-scene')+1], str(scene))
        scene.write_text('{}')
        with patch.object(live.subprocess, 'Popen') as popen:
            with self.assertRaisesRegex(RuntimeError, 'input changed'):
                live.execute_prepared(plan)
            self.assertFalse(popen.called)

    def test_explicit_carry_axis_forwarded_and_invalid_axes_refused(self):
        (self.root/'frame_1.npz').write_bytes(b'bound synthetic archive')
        lift = self.root/'lift.json'; lift.write_text(json.dumps({'before': {'arm': 'test-arm'}}))
        inputs = dict(lift_report=str(lift), reviewed_views=str(self.review), raw_box=[.1,.2,.3,.4],
                      object_height_bound_m=.04, direction=[1,0,0], distance_m=.05)
        plan = self.prepare('carry', 'explicit', **inputs, tool_axis=[.2,-.3,-.9])
        command = json.loads(plan.read_text())['command']
        offset = command.index('--tool-axis')
        self.assertEqual(command[offset+1:offset+4], ['0.2','-0.3','-0.9'])
        for index, axis in enumerate(([0,0,0], [float('nan'),0,1], [1,2])):
            with self.assertRaises(ValueError):
                self.prepare('carry', 'invalid-'+str(index), **inputs, tool_axis=axis)
        with self.assertRaises(ValueError):
            self.prepare('carry', 'conflict', **inputs, tool_axis=[0,0,1], preserve_tool_axis=True)

    def test_exact_audit_preserved_and_never_reexecuted(self):
        plan = self.prepare()
        native = {'dispatch_attempted': True, 'path': {'ok': True, 'source': 'native'},
                  'motion': {'status': 'done'}, 'object_lift_proof': 'pending'}
        with patch.object(live.subprocess, 'Popen', side_effect=self.child(native)) as popen:
            receipt = live.execute_prepared(plan)
            repeated = live.execute_prepared(plan)
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(receipt, repeated)
        self.assertEqual(receipt['status'], 'primitive_completed')
        evidence = receipt['primitive_reports'][0]['native_evidence']
        self.assertEqual(evidence['path'], native['path'])
        self.assertNotIn('workspace_ok', evidence)
        self.assertEqual(receipt['visual_outcome'].split(';')[0], 'not_inferred')

    def test_native_refusal_is_not_promoted(self):
        plan = self.prepare()
        native = {'dispatch_attempted': False, 'error': 'path refused', 'path': {'ok': False, 'animation_url': 'predicted.gif'}}
        with patch.object(live.subprocess, 'Popen', side_effect=self.child(native, 1)):
            receipt = live.execute_prepared(plan)
        self.assertEqual(receipt['status'], 'primitive_failed')
        self.assertEqual(receipt['primitive_reports'][0]['report'], native)

    def test_interruption_never_retries(self):
        plan = self.prepare()
        with patch.object(live.subprocess, 'Popen', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                live.execute_prepared(plan)
        with patch.object(live.subprocess, 'Popen') as popen:
            with self.assertRaisesRegex(RuntimeError, 'unresolved'):
                live.execute_prepared(plan)
            self.assertFalse(popen.called)

    def test_changed_review_rejected_before_claim(self):
        plan = self.prepare('close', reviewed_views=str(self.review))
        self.review.write_text('{"changed":true}')
        with patch.object(live.subprocess, 'Popen') as popen:
            with self.assertRaisesRegex(RuntimeError, 'input changed'):
                live.execute_prepared(plan)
            self.assertFalse(popen.called)
        self.assertFalse((plan.parent / 'claim.json').exists())

    def test_wrong_arm_and_unbounded_distance_refused(self):
        self.observation.write_text('{"arm":"someone-else","camera":"test-camera"}')
        with self.assertRaises(ValueError):
            self.prepare()
        with self.assertRaises(ValueError):
            live.prepare_action(self.config, 'descend', 'b', max_descent_m=.5)

    def test_release_explicit_camera_limitation(self):
        with self.assertRaisesRegex(ValueError, 'requires side camera'):
            live.prepare_action(self.config, 'release', 'a')

    def test_descend_forwards_and_hashes_placement_parent(self):
        parent = self.root / 'place.json'
        parent.write_text(json.dumps({'before': {'arm': 'test-arm'}}))
        plan = live.prepare_action(self.config, 'descend', 'a', max_descent_m=.01,
                                   placement_parent=str(parent))
        saved = json.loads(plan.read_text())
        command = saved['command']
        self.assertEqual(command[command.index('--placement-parent')+1], str(parent))
        self.assertEqual(saved['input_sha256'][str(parent)], live._digest(parent))
        parent.write_text('{"changed":true}')
        with patch.object(live.subprocess, 'Popen') as popen:
            with self.assertRaisesRegex(RuntimeError, 'input changed'):
                live.execute_prepared(plan)
            self.assertFalse(popen.called)


if __name__ == '__main__':
    unittest.main()
