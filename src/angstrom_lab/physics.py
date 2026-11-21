"""Heat conduction in a thin rod under periodic heating.

A rod is heated periodically at x = 0 and loses heat from its sides to the
surroundings. Two temperature sensors sit at x1 and x2 = x1 + L. In the
quasi-steady periodic state, each frequency component of the temperature is

    theta(x, t) = Re{ Theta(x) * exp(i * omega * t) }

where Theta(x) solves the fin equation

    Theta'' - k^2 Theta = 0,   k^2 = m^2 + i * omega / alpha

alpha is the thermal diffusivity (m^2/s) and m^2 (1/m^2) is the side-loss
coefficient. This module gives the complex ratio Theta(x2) / Theta(x1) for two
rod geometries:

* semi-infinite: Theta(x) proportional to exp(-k x)
* finite, with an insulated far end at x = rod_length:
  Theta(x) proportional to cosh(k (rod_length - x))

Angstrom's classic result follows from the semi-infinite case. Writing
ln(A1/A2) = Re(k) L and dphi = Im(k) L, the identity Im(k^2) = 2 Re(k) Im(k)
gives

    alpha = omega L^2 / (2 ln(A1/A2) dphi)

which does not depend on the side loss m. That cancellation is why the method
works in an ordinary room.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def wavenumber(omega: np.ndarray | float, alpha: float, m: float) -> np.ndarray:
    """Complex thermal wavenumber k with positive real part."""
    k2 = m**2 + 1j * np.asarray(omega, dtype=float) / alpha
    k = np.sqrt(k2)
    # numpy's principal square root already has Re(k) >= 0; make that explicit.
    return np.where(k.real < 0, -k, k)


@dataclass(frozen=True)
class RodGeometry:
    """Sensor positions measured from the heater, in metres.

    rod_length = None means the rod is long enough to treat as semi-infinite.
    """

    x1: float
    x2: float
    rod_length: float | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.x1 < self.x2:
            raise ValueError("need 0 <= x1 < x2")
        if self.rod_length is not None and self.rod_length <= self.x2:
            raise ValueError("rod_length must be beyond the second sensor")

    @property
    def spacing(self) -> float:
        return self.x2 - self.x1


def cosh_ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """cosh(a) / cosh(b) for Re(a), Re(b) >= 0 without overflow.

    Uses cosh(z) = e^z (1 + e^{-2z}) / 2, so large arguments never exponentiate.
    """
    return np.exp(log_cosh_ratio(a, b))


def log_cosh_ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """ln(cosh(a) / cosh(b)) for Re(a), Re(b) >= 0, finite even when the ratio underflows."""
    return (a - b) + np.log(1 + np.exp(-2 * a)) - np.log(1 + np.exp(-2 * b))


def profile(x: float, omega: np.ndarray | float, alpha: float, m: float,
            geometry: RodGeometry) -> np.ndarray:
    """Complex amplitude Theta(x), normalised to 1 at the heater (x = 0)."""
    k = wavenumber(omega, alpha, m)
    if geometry.rod_length is None:
        return np.exp(-k * x)
    return cosh_ratio(k * (geometry.rod_length - x), k * geometry.rod_length)


def sensor_ratio(omega: np.ndarray | float, alpha: float, m: float,
                 geometry: RodGeometry) -> np.ndarray:
    """Complex ratio Theta(x2) / Theta(x1)."""
    return (profile(geometry.x2, omega, alpha, m, geometry)
            / profile(geometry.x1, omega, alpha, m, geometry))


def angstrom_alpha(omega: float, spacing: float, log_amp_ratio: float,
                   phase_lag: float) -> float:
    """Angstrom's closed-form diffusivity.

    log_amp_ratio = ln(A1 / A2), phase_lag = phase of sensor 1 minus sensor 2
    (radians, positive because the far sensor lags).
    """
    if log_amp_ratio <= 0 or phase_lag <= 0:
        raise ValueError("amplitude must decay and phase must lag along the rod")
    return omega * spacing**2 / (2.0 * log_amp_ratio * phase_lag)
