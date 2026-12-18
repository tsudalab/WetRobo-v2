"""Shared hardware and geometry helpers for native LeRobot SO-101 control.

Preserves EEPROM calibration, gains and hardware protection. A process lock,
raw encoder bounds, hardware health, current/load, finite values and
STOP-file checks gate every segment. Camera-to-robot calibration is separate.
Relative command clipping is configured separately in control_policy.json.
"""
import argparse
import fcntl
import json
import math
import signal
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from lerobot.model.kinematics import RobotKinematics
from lerobot.robots.so_follower.config_so_follower import SOFollowerRobotConfig
from lerobot.robots.so_follower.so_follower import SOFollower
from strict_telemetry import install_strict_reads
from coherent_telemetry import read_feedback

ROOT = Path.home() / '.local/state/so101-control'
ROOT.mkdir(parents=True, exist_ok=True)
PORT = '/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B7B008337-if00'
# the arm model ships with this copy (hub vendor/so_arm100); the old absolute path is the fallback
_URDF_HERE = Path(__file__).resolve().parent.parent / 'so_arm100' / 'SO101' / 'so101_new_calib.urdf'
URDF = str(_URDF_HERE) if _URDF_HERE.is_file() else '/home/labowner/src/google/SO-ARM100/Simulation/SO101/so101_new_calib.urdf'
NAMES = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper']
HARDWARE = ['Operating_Mode', 'Protection_Current', 'Overload_Torque', 'Torque_Limit',
            'Max_Temperature_Limit', 'Min_Voltage_Limit', 'Max_Voltage_Limit']
stopping = False

def stop_signal(*_):
    global stopping
    stopping = True

class GuardStop(RuntimeError):
    def __init__(self, message, diagnostic=None):
        super().__init__(message)
        self.diagnostic = diagnostic

class TemperatureGuardStop(GuardStop):
    """A temperature threshold was crossed; no new motion may be commanded."""
    pass

def check_stop():
    if stopping or (ROOT / 'STOP').exists():
        raise GuardStop('STOP requested')

def read_many(bus, register):
    return bus.sync_read(register, normalize=False)

def check_ranges(raw, calibration):
    for name, value in raw.items():
        c = calibration[name]
        if not math.isfinite(value) or not c.range_min <= value <= c.range_max:
            raise GuardStop(f'{name} encoder {value} outside [{c.range_min}, {c.range_max}]')

def health(bus, hardware, calibration, *, thermal_monitor='temperature'):
    check_stop()
    data = read_feedback(bus)
    return validate_feedback(data, hardware, calibration, thermal_monitor=thermal_monitor)


def validate_feedback(data, hardware, calibration, *, thermal_monitor='temperature'):
    """Read-only validation, also usable while STOP is latched; never clears STOP."""
    if thermal_monitor not in ('temperature', 'firmware'):
        raise GuardStop('Unknown thermal monitor')
    if thermal_monitor == 'firmware':
        for n in NAMES:
            if (not hardware.get('Unloading_Condition', {}).get(n, 0) & 4
                    or not 0 < hardware['Max_Temperature_Limit'][n] <= 70):
                raise GuardStop(f'{n}: verified hardware thermal protection required')
    check_ranges(data['Present_Position'], calibration)
    for n in NAMES:
        if data['Status'][n] != 0:
            raise GuardStop(f'hardware fault on {n}: {data["Status"][n]}')
        if hardware['Operating_Mode'][n] != 0:
            raise GuardStop(f'{n} is not in position mode')
        current_limit = hardware['Protection_Current'][n]
        load_limit = min(hardware['Torque_Limit'][n], hardware['Overload_Torque'][n] * 10)
        if current_limit <= 0 or load_limit <= 0:
            raise GuardStop(f'{n} protection is not configured')
        if abs(data['Present_Current'][n]) >= current_limit * 0.8:
            raise GuardStop(f'{n} current guard: {data["Present_Current"][n]}')
        if abs(data['Present_Load'][n]) >= load_limit * 0.8:
            raise GuardStop(f'{n} load guard: {data["Present_Load"][n]}')
        if (thermal_monitor == 'temperature'
                and data['Present_Temperature'][n] >= hardware['Max_Temperature_Limit'][n] - 10):
            raise TemperatureGuardStop(f'{n} temperature guard: {data["Present_Temperature"][n]} C; '
                            f'stop threshold {hardware["Max_Temperature_Limit"][n] - 10} C',
                            diagnostic=data)
        if not hardware['Min_Voltage_Limit'][n] < data['Present_Voltage'][n] < hardware['Max_Voltage_Limit'][n]:
            raise GuardStop(f'{n} voltage guard')
    return data

def prime_and_enable(bus, raw):
    # Never enable against the stale (initially all-zero) motor goal registers.
    for n in NAMES:
        if bus.read('Status', n, normalize=False) != 0:
            raise GuardStop(f'hardware fault before writing hold goal for {n}')
    bus.sync_write('Goal_Position', raw, normalize=False)
    actual = read_many(bus, 'Goal_Position')
    if actual != raw:
        raise GuardStop(f'hold goal readback mismatch: {actual} vs {raw}')
    for n in NAMES:
        if bus.read('Status', n, normalize=False) != 0:
            raise GuardStop(f'hardware fault before enabling {n}')
    bus.enable_torque()
    if any(v != 1 for v in read_many(bus, 'Torque_Enable').values()):
        raise GuardStop('torque enable readback failed')

def trajectory_fraction(progress, name, elbow_lead=False):
    if elbow_lead and name == 'shoulder_lift':
        progress = 2 * progress - 1
    t = min(1.0, max(0.0, progress))
    return 10*t**3 - 15*t**4 + 6*t**5

