"""Least-squares digital lock-in.

A hardware lock-in multiplies the signal by a reference and low-pass filters it.
Here the same idea is done as a regression, which also returns standard errors:

    y(t) = c0 + c1 t + ... + cP t^P + a cos(w t) + b sin(w t) + noise

over a whole number of heater cycles. The polynomial soaks up warm-up and drift,
and the fitted phasor is Z = a - i b, so that y contains Re{Z exp(i w t)}.
Using whole cycles keeps the sine and cosine nearly orthogonal to each other.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Phasor:
    value: complex          # Z, with the channel containing Re{Z e^{iwt}}
    cov: np.ndarray         # 2x2 covariance of (Re Z, Im Z)
    residual_rms: float     # rms of the regression residuals, K
    n_samples: int

    @property
    def amplitude(self) -> float:
        return abs(self.value)

    @property
    def phase(self) -> float:
        return float(np.angle(self.value))


def lock_in(t: np.ndarray, y: np.ndarray, frequency: float,
            settle_cycles: float = 2.0, poly_order: int = 3,
            harmonics: tuple[int, ...] | str = "auto") -> Phasor:
    """Extract the phasor of y at `frequency`.

    The first `settle_cycles` cycles are discarded, then the analysis window is
    trimmed to a whole number of cycles from the end of the record. Odd
    harmonics of a square-wave drive are fitted as nuisance terms so they do
    not inflate the residual and the reported uncertainty. With harmonics="auto"
    every odd harmonic up to a quarter of the sample rate (at most the 51st) is
    included; pass () for a pure sinusoidal drive.
    """
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    period = 1.0 / frequency
    usable = t[-1] - t[0] - settle_cycles * period
    whole = np.floor(usable / period + 1e-9)
    if whole < 1:
        raise ValueError("record too short: need at least one cycle after settling")
    start = t[-1] - whole * period
    mask = t >= start - 1e-9
    tw, yw = t[mask], y[mask]

    if harmonics == "auto":
        fs = (len(tw) - 1) / (tw[-1] - tw[0])
        harmonics = tuple(n for n in range(3, 52, 2) if n * frequency < 0.25 * fs)
    w = 2 * np.pi * frequency
    tc = (tw - tw.mean()) / (tw.max() - tw.min())   # scaled time for a stable polynomial
    columns = [tc**p for p in range(poly_order + 1)]
    for n in harmonics:
        columns += [np.cos(n * w * tw), np.sin(n * w * tw)]
    columns += [np.cos(w * tw), np.sin(w * tw)]
    X = np.column_stack(columns)

    coef, *_ = np.linalg.lstsq(X, yw, rcond=None)
    resid = yw - X @ coef
    dof = len(yw) - X.shape[1]
    if dof <= 0:
        raise ValueError("not enough samples for the regression")
    sigma2 = float(resid @ resid) / dof
    cov_full = sigma2 * np.linalg.inv(X.T @ X)

    a, b = coef[-2], coef[-1]
    # Z = a - i b; covariance of (Re Z, Im Z) = (a, -b)
    J = np.array([[1.0, 0.0], [0.0, -1.0]])
    cov = J @ cov_full[-2:, -2:] @ J.T
    return Phasor(value=complex(a, -b), cov=cov,
                  residual_rms=float(np.sqrt(sigma2)), n_samples=len(yw))
