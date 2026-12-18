"""Read-only preview orientation intent tests, 2026-10-13; no hardware."""
import unittest
from preview_carry import command


class PreviewCarryTests(unittest.TestCase):
    def setUp(self):
        self.inputs = {'observation': 'observation.json', 'lift_report': 'lift.json',
            'object_size_prior': 'prior.json', 'raw_box': [.1,.1,.2,.2],
            'object_height_bound_m': .04, 'direction': [1,0,0], 'distance_m': .05}

    def build(self, **extra):
        return command({'hub_root': 'hub'}, dict(self.inputs, **extra),
                       {'native_views': 'views.json', 'shape': 'shape.json'}, 'out')

    def test_explicit_axis_reaches_native_preview_without_execute(self):
        cmd = self.build(tool_axis=[.2, -.3, -.9])
        self.assertEqual(cmd[cmd.index('--tool-axis')+1:cmd.index('--tool-axis')+4], ['0.2','-0.3','-0.9'])
        self.assertNotIn('--execute', cmd)

    def test_preserved_axis_forwarded(self):
        self.assertIn('--preserve-tool-axis', self.build(preserve_tool_axis=True))

    def test_bad_or_conflicting_axis_refused(self):
        for axis in ([0,0,0], [float('nan'),0,1], [1,2]):
            with self.assertRaises(ValueError):
                self.build(tool_axis=axis)
        with self.assertRaises(ValueError):
            self.build(tool_axis=[0,0,1], preserve_tool_axis=True)
