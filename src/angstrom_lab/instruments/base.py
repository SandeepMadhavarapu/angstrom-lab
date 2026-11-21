"""The interface every instrument implements.

Analysis code only ever talks to this interface, so the same sweep runs
unchanged on the simulated rod and on the ESP32 hardware.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import numpy as np


@dataclass
class Trace:
    """One acquisition: two temperature channels sampled together."""

    t: np.ndarray            # seconds since the heater started
    temp1: np.ndarray        # kelvin above ambient, near sensor
    temp2: np.ndarray        # kelvin above ambient, far sensor
    heater_period: float     # seconds
    sample_rate: float       # hertz
    meta: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        n = len(self.t)
        if not (len(self.temp1) == len(self.temp2) == n):
            raise ValueError("channels must have the same length as t")
        if n < 2:
            raise ValueError("a trace needs at least two samples")
        if np.any(np.diff(self.t) <= 0):
            raise ValueError("timestamps must strictly increase")

    @property
    def frequency(self) -> float:
        return 1.0 / self.heater_period


@runtime_checkable
class Instrument(Protocol):
    """Anything that can heat a rod periodically and record two sensors."""

    name: str

    def describe(self) -> dict:
        """Settings worth saving next to the data."""
        ...

    def acquire(self, heater_period: float, n_cycles: int,
                sample_rate: float) -> Trace:
        """Drive the heater with a square wave and record both sensors."""
        ...
