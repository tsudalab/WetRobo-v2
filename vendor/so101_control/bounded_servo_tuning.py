"""Reversible servo tuning: PD for operation and PI for isolated diagnostics.

Does not modify torque/current/thermal/position protection or EEPROM lock.
For PI diagnostics, I is enabled last with its accumulator limited first and
disabled before
the measured hold goal is written and before all original settings are restored.
"""
import copy
import guarded_so101 as g
from control_policy import read_policy

REGISTERS = ['P_Coefficient', 'I_Coefficient', 'D_Coefficient',
             'Integral_Limit', 'Goal_Velocity', 'Acceleration']
TEST_VALUES = {'P_Coefficient': 32, 'D_Coefficient': 32, 'Integral_Limit': 16,
               'Goal_Velocity': 50, 'Acceleration': 1, 'I_Coefficient': 1}
_motion_policy = read_policy()['motion']
PD_VALUES = {'Goal_Velocity': _motion_policy['servo_goal_velocity_raw'],
             'Acceleration': _motion_policy['servo_acceleration_raw'],
             'P_Coefficient': 32, 'D_Coefficient': 32}


def add_registers(bus):
    bus.model_ctrl_table = copy.deepcopy(bus.model_ctrl_table)
    bus.model_ctrl_table['sts3215']['Integral_Limit'] = (25, 1)
    bus.model_ctrl_table['sts3215']['Minimum_Startup_Force'] = (24, 1)


def prepare(bus, name, max_hold_error_ticks=1):
    if name not in g.NAMES[:-1]:
        raise g.GuardStop('Tuning requires an arm joint')
    if bus.read('Lock', name, normalize=False) != 1:
        raise g.GuardStop('EEPROM write lock must remain enabled')
    if bus.read('Phase', name, normalize=False) != 12:
        raise g.GuardStop('Unexpected speed-unit phase configuration')
    if any(v != 0 for v in g.read_many(bus, 'Status').values()):
        raise g.GuardStop('Hardware fault before PI commissioning')
    raw = bus.read('Present_Position', name, normalize=False)
    goal = bus.read('Goal_Position', name, normalize=False)
    if max_hold_error_ticks is not None and abs(raw-goal) > max_hold_error_ticks:
        raise g.GuardStop('A measured hold is required before PI commissioning')
    original = {reg: bus.read(reg, name, normalize=False) for reg in REGISTERS}
    if original['P_Coefficient'] != 16 or original['I_Coefficient'] != 0 or original['D_Coefficient'] != 32:
        raise g.GuardStop('Unexpected baseline servo gains')
    return {'name': name, 'original': original, 'changed': []}


def capture_hold(bus, name, checked_raw):
    """Rebase a healthy, already enabled joint after minor manual displacement."""
    if any(v != 0 for v in g.read_many(bus, 'Status').values()):
        raise g.GuardStop('Hardware fault before measured hold')
    if bus.read('Torque_Enable', name, normalize=False) != 1:
        raise g.GuardStop('Measured hold requires an already enabled joint')
    raw = bus.read('Present_Position', name, normalize=False)
    goal = bus.read('Goal_Position', name, normalize=False)
    if abs(raw - checked_raw[name]) > 1 or abs(raw - goal) * 360 / 4095 > 1:
        raise g.GuardStop('Joint moved or existing goal is too far from measured hold')
    bus.write('Goal_Position', name, raw, normalize=False)
    if bus.read('Goal_Position', name, normalize=False) != raw:
        raise g.GuardStop('Measured hold readback mismatch')
    return raw


def write_verified(bus, state, register, value):
    name = state['name']
    if bus.read('Status', name, normalize=False) != 0:
        raise g.GuardStop('Hardware fault before tuning write')
    if bus.read('Lock', name, normalize=False) != 1:
        raise g.GuardStop('EEPROM write lock changed')
    state['changed'].append(register)
    bus.write(register, name, value, normalize=False)
    actual = bus.read(register, name, normalize=False)
    if actual != value:
        raise g.GuardStop(f'{register} readback mismatch: {actual} != {value}')


def apply(bus, state):
    for reg, value in TEST_VALUES.items():
        write_verified(bus, state, reg, value)


def apply_pd(bus, state):
    # Keep I=0 so prior integral state cannot cause a startup transient.
    for reg, value in PD_VALUES.items():
        write_verified(bus, state, reg, value)


def disable_integrator(bus, state):
    if 'I_Coefficient' in state['changed']:
        write_verified(bus, state, 'I_Coefficient', state['original']['I_Coefficient'])


def restore(bus, state):
    disable_integrator(bus, state)
    # Restore the limited motion profile last, once the hold goal is installed.
    for reg in ['P_Coefficient', 'D_Coefficient', 'Integral_Limit', 'Acceleration', 'Goal_Velocity']:
        if reg in state['changed']:
            write_verified(bus, state, reg, state['original'][reg])
    actual = {reg: bus.read(reg, state['name'], normalize=False) for reg in REGISTERS}
    if actual != state['original']:
        raise g.GuardStop('Final tuning restoration check failed')
    return actual
