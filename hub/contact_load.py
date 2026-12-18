"""Arm-load monitoring; warning-only by default (operator, 2026-10-24).

Explicit stop_on_contact supports operator-requested stop-on-resistance recovery
(2026-11-10), using the same detector and native exception/hold path.

Joint torque is a contact proxy, not finger pressure. Never classifies a torque
rise as a successful grasp. Uses measured quiet load plus site-recorded normal
motion variation; the executor's absolute torque/tracking stops stay active.
"""
import numpy as np


class LoadRiseGuard:
    def __init__(self, profile, phase, *, stop_on_contact=False):
        self.phase = phase
        self.stop_on_contact = stop_on_contact
        self.normal = np.asarray(profile.get('torque_headroom', {}).get('rise_above_hold_Nm_p99', []), float)
        self.absolute = np.asarray(profile.get('limits', {}).get('torque_Nm', []), float)
        if self.normal.shape != (6,) or self.absolute.shape != (6,) or not np.isfinite(self.normal).all() or not np.isfinite(self.absolute).all() or np.any(self.normal <= 0) or np.any(self.absolute <= 0):
            raise RuntimeError('Contact mode requires measured normal-load variation and torque limits')
        self.baseline = []
        self.reference = None
        self.threshold = None
        self.strikes = 0
        self.absolute_strikes = 0
        self.peak_rise = np.zeros(6)
        self.samples = 0
        self.fault = None

    @staticmethod
    def vector(torque):
        value = np.asarray(torque, float)
        if value.shape != (6,) or not np.isfinite(value).all():
            raise RuntimeError('Missing or invalid arm-load feedback')
        return np.abs(value)

    def add_baseline(self, torque):
        if self.reference is not None:
            return
        value = self.vector(torque)
        self.baseline.append(value)
        if len(self.baseline) >= 30:
            values = np.asarray(self.baseline)
            self.reference = np.median(values, axis=0)
            noise = 1.4826 * np.median(np.abs(values - self.reference), axis=0)
            # Twice the recorded normal-motion rise, or six baseline noise MADs.
            # This detects sustained excess load, not a calibrated contact force.
            self.threshold = np.maximum(2 * self.normal, 6 * noise)

    def observe(self, torque):
        if self.reference is None:
            return
        value = self.vector(torque)
        rise = np.maximum(value - self.reference, 0.)
        self.peak_rise = np.maximum(self.peak_rise, rise)
        self.samples += 1
        self.strikes = self.strikes + 1 if np.any(rise > self.threshold) else 0
        self.absolute_strikes = self.absolute_strikes + 1 if np.any(value > self.absolute) else 0
        if (self.strikes >= 3 or self.absolute_strikes >= 3) and self.fault is None:
            # Recorded, not raised: a load rise no longer stops the arm.
            self.fault = f'Contact-load warning during {self.phase}: arm torque rise {rise.tolist()} Nm; not evidence of a grasp'
            print(f'[warning] {self.fault}', flush=True)
        if self.fault is not None and self.stop_on_contact:
            raise RuntimeError(self.fault)

    def report(self):
        return {'phase': self.phase, 'sensor': 'arm_joint_torque',
                'stop_on_contact': self.stop_on_contact,
                'finger_pressure_available': False, 'baseline_samples': len(self.baseline),
                'baseline_abs_Nm': None if self.reference is None else self.reference.tolist(),
                'rise_threshold_Nm': None if self.threshold is None else self.threshold.tolist(),
                'peak_rise_Nm': self.peak_rise.tolist(), 'observations': self.samples,
                'fault': self.fault}


def monitored_executor(base_class, load_guard):
    """Add monitoring to the existing executor's measured torque records.

No extra RPC reads or replacement command loop; original cleanup and all original
guards still run. Exceptions from observe are handled by execute's normal hold.
"""
    class ContactMonitoredExecutor(base_class):
        def record(self, **data):
            super().record(**data)
            if 'torque_Nm' not in data:
                return
            if data.get('phase') == 'baseline':
                load_guard.add_baseline(data['torque_Nm'])
            else:
                load_guard.observe(data['torque_Nm'])
    return ContactMonitoredExecutor
