"""Measured endpoint convergence, independent of the command transport."""
from dataclasses import dataclass


@dataclass
class EndpointSettle:
    epsilon: float
    consecutive: int = 4
    sample_period_s: float = .25
    minimum_s: float = 1.5
    timeout_s: float = 12.
    previous: float | None = None
    previous_t: float = -1.
    stable: int = 0

    def update(self, elapsed, residual):
        if elapsed >= self.timeout_s:
            return 'timeout'
        if self.previous is None or elapsed-self.previous_t >= self.sample_period_s:
            change = None if self.previous is None else abs(residual-self.previous)
            self.stable = self.stable+1 if change is not None and change < self.epsilon else 0
            self.previous, self.previous_t = residual, elapsed
            if elapsed >= self.minimum_s and self.stable >= self.consecutive:
                return 'plateau'
        return None
