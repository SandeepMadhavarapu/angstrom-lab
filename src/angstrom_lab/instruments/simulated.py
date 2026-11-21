"""A physics-based stand-in for the real rod.

It is not a sine wave plus noise. It reproduces the things that make real
Angstrom measurements hard:

* square-wave heater drive, so every odd harmonic reaches the sensors
* the oscillation building up from rest when the heater starts
* the slow warm-up of the rod's mean temperature, plus room drift
* finite rod length (reflections from the far end) when rod_length is set
* white noise and ADC quantisation on each sensor
* an optional gain mismatch between the two sensors (a calibration error)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from ..physics import RodGeometry, profile
from .base import Trace


@dataclass
class RodParameters:
    alpha: float = 6.9e-5          # m^2/s, close to 6061 aluminium
    m: float = 3.0                 # 1/m, side-loss coefficient
    x1: float = 0.02               # m, first sensor from the heater
    x2: float = 0.06               # m, second sensor
    rod_length: float | None = None  # m; None means effectively semi-infinite
    drive_scale: float = 8.0       # K, peak-to-peak swing at x = 0 per unit drive
    warmup_time: float = 600.0     # s, time constant of the mean warm-up
    drift_rate: float = 2e-4       # K/s, slow room drift
    noise: float = 0.02            # K rms per sample
    adc_step: float = 0.01         # K per ADC count; 0 disables quantisation
    gain2: float = 1.0             # sensor 2 gain relative to sensor 1
    harmonics: int = 51            # highest odd harmonic of the square wave

    def geometry(self) -> RodGeometry:
        return RodGeometry(self.x1, self.x2, self.rod_length)


class SimulatedRod:
    """Implements the Instrument protocol without hardware."""

    name = "simulated-rod"

    def __init__(self, params: RodParameters | None = None, seed: int | None = 0):
        self.params = params or RodParameters()
        self.rng = np.random.default_rng(seed)
        self._geometry = self.params.geometry()

    def describe(self) -> dict:
        return {"instrument": self.name, **asdict(self.params)}

    def _channel(self, x: float, t: np.ndarray, period: float) -> np.ndarray:
        p = self.params
        omega0 = 2 * np.pi / period
        ac = np.zeros_like(t)
        # Square wave between 0 and 1: 1/2 + sum over odd n of (2 / (n pi)) sin(n w t)
        for n in range(1, p.harmonics + 1, 2):
            theta = profile(x, n * omega0, p.alpha, p.m, self._geometry)
            amp = p.drive_scale * 2.0 / (n * np.pi)
            # sin(nwt) = Re{-i e^{i n w t}}
            ac += amp * np.real(-1j * theta * np.exp(1j * n * omega0 * t))
        # The oscillation builds up from rest instead of appearing fully formed at
        # t = 0. This envelope is the same at both sensors, so it cannot bias the
        # sensor ratio; the analysis also discards the first cycles.
        signal = ac * (1.0 - np.exp(-t / (0.25 * period)))
        # Mean temperature: steady value scales like the DC profile.
        dc = 0.5 * p.drive_scale * float(np.real(profile(x, 0.0, p.alpha, p.m, self._geometry)))
        signal += dc * (1.0 - np.exp(-t / p.warmup_time))
        signal += p.drift_rate * t
        return signal

    def acquire(self, heater_period: float, n_cycles: int,
                sample_rate: float) -> Trace:
        if heater_period <= 0 or n_cycles < 1 or sample_rate <= 0:
            raise ValueError("period, cycles and sample rate must be positive")
        p = self.params
        n = int(round(heater_period * n_cycles * sample_rate))
        t = np.arange(n) / sample_rate
        clean1 = self._channel(p.x1, t, heater_period)
        clean2 = p.gain2 * self._channel(p.x2, t, heater_period)
        temp1 = clean1 + self.rng.normal(0, p.noise, n)
        temp2 = clean2 + self.rng.normal(0, p.noise, n)
        if p.adc_step > 0:
            temp1 = np.round(temp1 / p.adc_step) * p.adc_step
            temp2 = np.round(temp2 / p.adc_step) * p.adc_step
        return Trace(t=t, temp1=temp1, temp2=temp2, heater_period=heater_period,
                     sample_rate=sample_rate, meta=self.describe())
