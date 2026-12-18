"""Run the no-hardware workflow contract demonstration; created 2026-10-13.

All input measurements and image bytes are SYNTHETIC TEST FIXTURES. This measures
software transition behavior and counts actions, never robot speed or success.
There is no hub import, model call, physical adapter, or motion authority.
"""
import argparse
import json
from pathlib import Path

from test_workflow import PROFILE, TASK, FixtureAdapter
from workflow import atomic_json, initialize, run_loop


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    summary = {'hardware_actions': False, 'synthetic_observations': True,
               'not_physical_success_or_speed_benchmark': True, 'cases': []}
    cases = [('normal_roundtrip', {}), ('empty_grasp_recovery', {'fail_lifts': 1}),
             ('moved_target', {'move_on_descent': True}),
             ('false_encoder_hold', {'unknown_lift': True}),
             ('unknown_support', {'unknown_support': True})]
    for name, options in cases:
        folder = a.output/name
        folder.mkdir()
        state_path = folder/'state.json'
        atomic_json(state_path, initialize(PROFILE, TASK))
        adapter = FixtureAdapter(folder, **options)
        result = run_loop(state_path, adapter, clock=adapter.clock)
        final = json.loads(state_path.read_text())
        summary['cases'].append({'case': name, 'result': result['kind'],
            'reason': result.get('reason'), 'named_adapter_calls': len(adapter.actions),
            'llm_calls_in_coordinator': final['llm_calls'],
            'completed_legs_under_synthetic_contract': len(final['completed_legs']),
            'phases': [action['phase'] for action in adapter.actions]})
    atomic_json(a.output/'summary.json', summary)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__': main()
