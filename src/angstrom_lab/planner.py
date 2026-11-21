"""Experiment planner: which heater periods give the best measurement?

Too fast, and the wave dies out before the far sensor, so the signal sinks into
noise. Too slow, and the two sensors see almost the same thing, so the amplitude
ratio and phase lag are too small to resolve, and each cycle takes longer.
Between the two is a band of periods that measure alpha best per hour of lab time.

For each candidate period this predicts, before any hardware runs:
  * the signal amplitude at each sensor,
  * the single-frequency uncertainty in alpha from the lock-in noise model
    (the same model the analysis uses, validated by Monte Carlo),
  * the uncertainty per square root of measurement time, which is the fair
    figure of merit when slow periods cost more time.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .physics import RodGeometry, profile


@dataclass(frozen=True)
class PeriodForecast:
    period: float
    amp1: float              # K, fundamental amplitude at sensor 1
    amp2: float              # K, at sensor 2
    snr2: float              # amp2 / noise per sample
    rel_sigma: float         # predicted sigma_alpha / alpha from this one frequency
    minutes: float           # measurement time including settling cycles
    merit: float             # rel_sigma * sqrt(minutes): lower is better


def forecast(alpha: float, m: float, geometry: RodGeometry, periods,
             noise: float = 0.02, drive: float = 8.0, cycles: int = 8,
             settle_cycles: int = 2, sample_rate: float = 10.0) -> list[PeriodForecast]:
    out = []
    for P in periods:
        w = 2 * np.pi / P
        th1 = complex(profile(geometry.x1, w, alpha, m, geometry))
        th2 = complex(profile(geometry.x2, w, alpha, m, geometry))
        amp1 = drive * 2 / np.pi * abs(th1)
        amp2 = drive * 2 / np.pi * abs(th2)
        n = (cycles - settle_cycles) * P * sample_rate
        var_z = 2 * noise**2 / n                    # per component of each phasor
        sigma_g = np.sqrt(var_z / amp1**2 + var_z / amp2**2)
        g = -np.log(th2 / th1)
        a, b = g.real, g.imag
        if a > 0 and b > 0:
            rel = sigma_g * np.sqrt(1 / a**2 + 1 / b**2)  # delta method on Angstrom's formula
        else:
            rel = np.inf                                # no decay or no lag: unusable
        minutes = cycles * P / 60
        out.append(PeriodForecast(P, amp1, amp2, amp2 / noise, rel, minutes,
                                  rel * np.sqrt(minutes)))
    return out


def recommend(forecasts: list[PeriodForecast], count: int = 6, min_snr: float = 10.0,
              min_amp2: float = 0.2, band: float = 1.5) -> list[float]:
    """Pick `count` periods spread over the efficient band.

    The band is every period whose figure of merit is within `band` times the
    best, whose far-sensor signal is at least `min_snr` times the per-sample
    noise, and at least `min_amp2` kelvin (20 ADC steps on the ESP32 rig).
    """
    usable = [f for f in forecasts
              if f.snr2 >= min_snr and f.amp2 >= min_amp2 and np.isfinite(f.merit)]
    if not usable:
        raise ValueError("no period gives a usable signal at sensor 2; move the sensors closer")
    best = min(f.merit for f in usable)
    periods = sorted(f.period for f in usable if f.merit <= band * best)
    lo, hi = periods[0], periods[-1]
    picks = np.geomspace(lo, hi, count) if hi > lo else np.full(count, lo)
    return [float(round(p / 5) * 5) for p in picks]
