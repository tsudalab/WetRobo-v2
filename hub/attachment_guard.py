"""Aperture-change warning for carried payloads, 2026-10-22. Warns only (operator, 2026-10-24).

Aperture stability cannot prove attachment; images remain necessary. This adds
feedback checks to the existing executor and preserves its commands and cleanup.
"""
import math

class ApertureGuard:
    def __init__(self, reference, empty, tolerance=.10):
        if not all(map(math.isfinite,(reference,empty,tolerance))):
            raise ValueError('Finite aperture and tolerance required')
        self.reference=reference;self.empty=empty;self.tolerance=tolerance
        self.samples=0;self.strikes=0;self.fault=None;self.max_change=0.
    def observe(self, value):
        self.samples+=1
        if not math.isfinite(value):self.fault='Missing payload aperture feedback'
        else:
            change=abs(value-self.reference);self.max_change=max(self.max_change,change)
            self.strikes=self.strikes+1 if change>self.tolerance else 0
            if value<=self.empty+.03 or self.strikes>=3:
                self.fault='Payload aperture changed; attachment uncertain (warning only)'
        if self.fault and not getattr(self,'_said',False):
            self._said=True;print(f'[warning] {self.fault}',flush=True)
    def report(self):
        return dict(reference_ratio=self.reference,tolerance_ratio=self.tolerance,
            samples=self.samples,max_change_ratio=self.max_change,fault=self.fault,
            limitation='Detects aperture changes, not all slip or attachment loss')

def monitored_executor(base_class,guard,read_aperture):
    class AttachmentMonitoredExecutor(base_class):
        def record(self,**data):
            # Normal fault/hold cleanup must not be interrupted by latched faults.
            if data.get('phase') in ('baseline','pre_step','final_settle'):
                value=float(read_aperture())
                super().record(**data,payload_aperture_ratio=value)
                guard.observe(value)
            else:super().record(**data)
    return AttachmentMonitoredExecutor
