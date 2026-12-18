"""The readiness declaration names the monitor's actual missing profile field."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / 'hub/readiness.py').exists())
sys.path.insert(0, str(ROOT))
from hub.readiness import missing_for

def test_timed_close_missing_load_variation_is_described():
    need = {'unit': 'grasp/timed_gripper_close', **json.loads((HERE / 'needs.json').read_text())}
    profile = {'limits': {'torque_Nm': [4, 4, 4, 3, 3, 5]}}
    missing = missing_for(need, 'example', profile)
    assert len(missing) == 1
    assert 'torque_headroom.rise_above_hold_Nm_p99' in missing[0]['missing']
    assert 'ordinary Arm.grip' in missing[0]['get']
    profile['torque_headroom'] = {'rise_above_hold_Nm_p99': [.1] * 6}
    assert missing_for(need, 'example', profile) == []
