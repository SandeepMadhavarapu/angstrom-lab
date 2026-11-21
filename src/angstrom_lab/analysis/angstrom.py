"""From lock-in phasors to thermal diffusivity, with honest uncertainty.

Each heater frequency gives two phasors, Z1 and Z2. Their log ratio

    g = -ln(Z2 / Z1) = ln(A1/A2) + i * (phase lag)

is the measurement. Two estimators use it:

* angstrom_point: Angstrom's closed form, one frequency at a time.
* fit_sweep: a weighted least-squares fit of a rod model to every frequency at
  once. It also estimates the side loss, can absorb a gain mismatch between the
  sensors, can model a finite rod, and reports chi-squared so a wrong model
  shows up as a bad fit instead of a quietly wrong number.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares

from ..physics import RodGeometry, angstrom_alpha, log_cosh_ratio, wavenumber
from .lockin import Phasor


@dataclass(frozen=True)
class FrequencyPoint:
    frequency: float
    g: complex                 # ln(A1/A2) + i * phase lag (unwrapped)
    cov: np.ndarray            # 2x2 covariance of (Re g, Im g)

    @property
    def omega(self) -> float:
        return 2 * np.pi * self.frequency

    @property
    def log_amp_ratio(self) -> float:
        return self.g.real

    @property
    def phase_lag(self) -> float:
        return self.g.imag


def _log_cov(z: Phasor) -> np.ndarray:
    """Covariance of (Re ln Z, Im ln Z) by linear propagation: d ln Z = dZ / Z."""
    inv = 1.0 / z.value
    J = np.array([[inv.real, -inv.imag], [inv.imag, inv.real]])
    return J @ z.cov @ J.T


def frequency_point(frequency: float, z1: Phasor, z2: Phasor) -> FrequencyPoint:
    """Combine the two channels' phasors at one frequency."""
    raw = -np.log(z2.value / z1.value)
    amp = raw.real
    lag0 = raw.imag % (2 * np.pi)
    # The phase is only known modulo 2 pi. Physics says 0 < lag <= ln(A1/A2)
    # (equality when side loss is zero), so take the branch nearest the
    # amplitude decay.
    n = np.round((amp - lag0) / (2 * np.pi))
    lag = lag0 + 2 * np.pi * max(n, 0)
    cov = _log_cov(z1) + _log_cov(z2)
    return FrequencyPoint(frequency=frequency, g=complex(amp, lag), cov=cov)


@dataclass(frozen=True)
class PointEstimate:
    frequency: float
    alpha: float
    alpha_std: float


def angstrom_point(point: FrequencyPoint, spacing: float) -> PointEstimate:
    """Closed-form diffusivity at one frequency, with delta-method error."""
    a, b = point.log_amp_ratio, point.phase_lag
    alpha = angstrom_alpha(point.omega, spacing, a, b)
    grad = np.array([-alpha / a, -alpha / b])
    std = float(np.sqrt(grad @ point.cov @ grad))
    return PointEstimate(point.frequency, alpha, std)


def model_g(omega: np.ndarray, alpha: float, m: float, geometry: RodGeometry,
            log_gain: float = 0.0) -> np.ndarray:
    """Predicted g for each angular frequency.

    log_gain is ln(gain2 / gain1); a hotter-reading sensor 2 lowers ln(A1/A2).
    """
    k = wavenumber(omega, alpha, m)
    if geometry.rod_length is None:
        g = k * geometry.spacing
    else:
        Lr = geometry.rod_length
        g = -log_cosh_ratio(k * (Lr - geometry.x2), k * (Lr - geometry.x1))
    return g - log_gain


@dataclass
class FitResult:
    alpha: float
    alpha_std: float
    m: float
    m_std: float
    log_gain: float
    log_gain_std: float
    chi2: float
    dof: int
    model: str
    converged: bool
    frequencies: np.ndarray = field(repr=False)
    residuals: np.ndarray = field(repr=False)   # whitened, length 2N

    @property
    def reduced_chi2(self) -> float:
        return self.chi2 / self.dof if self.dof > 0 else float("nan")

    @property
    def model_ok(self) -> bool:
        """True when the fit is statistically consistent with the data.

        Uses the 99th percentile of chi-squared, so about 1 run in 100 with a
        correct model will be flagged.
        """
        from scipy.stats import chi2 as chi2_dist

        if self.dof <= 0:
            return True
        return self.chi2 <= chi2_dist.ppf(0.99, self.dof)

    def summary(self) -> dict:
        return {
            "model": self.model,
            "alpha_m2_per_s": self.alpha,
            "alpha_std": self.alpha_std,
            "alpha_rel_uncertainty": self.alpha_std / self.alpha,
            "side_loss_m_per_m": self.m,
            "side_loss_std": self.m_std,
            "sensor_log_gain": self.log_gain,
            "sensor_log_gain_std": self.log_gain_std,
            "chi2": self.chi2,
            "dof": self.dof,
            "reduced_chi2": self.reduced_chi2,
            "model_consistent_with_data": bool(self.model_ok),
            "converged": self.converged,
        }


def fit_sweep(points: list[FrequencyPoint], geometry: RodGeometry,
              fit_gain: bool = False, alpha0: float | None = None,
              m0: float = 1.0) -> FitResult:
    """Weighted least-squares fit of the rod model to all frequencies."""
    if len(points) < 2:
        raise ValueError("need at least two frequencies")
    omega = np.array([p.omega for p in points])
    obs = np.array([p.g for p in points])
    # Whitening: residual r_i -> L_i^{-1} r_i where cov_i = L_i L_i^T
    whiten = [np.linalg.inv(np.linalg.cholesky(p.cov)) for p in points]

    if alpha0 is None:
        estimates = [angstrom_point(p, geometry.spacing).alpha for p in points
                     if p.log_amp_ratio > 0 and p.phase_lag > 0]
        alpha0 = float(np.median(estimates)) if estimates else 1e-5

    def unpack(theta):
        alpha, m = np.exp(theta[0]), np.exp(theta[1])
        lg = theta[2] if fit_gain else 0.0
        return alpha, m, lg

    def residuals(theta):
        alpha, m, lg = unpack(theta)
        diff = obs - model_g(omega, alpha, m, geometry, lg)
        out = [W @ np.array([d.real, d.imag]) for W, d in zip(whiten, diff)]
        return np.concatenate(out)

    # Several starting points: the closed-form alpha0 can be far off (short rods,
    # gain errors) and a single start can settle in the wrong valley.
    sol = None
    for fa in (1.0, 0.5, 2.0, 0.25, 4.0):
        for m_start in (max(m0, 1e-3), 4.0, 12.0):
            theta0 = [np.log(alpha0 * fa), np.log(m_start)] + ([0.0] if fit_gain else [])
            try:
                run = least_squares(residuals, theta0, method="lm", x_scale="jac")
            except ValueError:
                continue
            if np.isfinite(run.cost) and (sol is None or run.cost < sol.cost):
                sol = run
    if sol is None:
        raise RuntimeError("fit failed from every starting point")

    alpha, m, lg = unpack(sol.x)
    J = sol.jac
    try:
        cov_theta = np.linalg.inv(J.T @ J)
    except np.linalg.LinAlgError:
        cov_theta = np.full((len(theta0), len(theta0)), np.nan)
    # theta holds log(alpha), log(m): convert their errors to linear scale.
    alpha_std = float(alpha * np.sqrt(cov_theta[0, 0]))
    m_std = float(m * np.sqrt(cov_theta[1, 1]))
    lg_std = float(np.sqrt(cov_theta[2, 2])) if fit_gain else 0.0
    chi2 = float(sol.fun @ sol.fun)
    dof = 2 * len(points) - len(theta0)
    model = "semi-infinite" if geometry.rod_length is None else "finite-rod"
    return FitResult(alpha=alpha, alpha_std=alpha_std, m=m, m_std=m_std,
                     log_gain=lg, log_gain_std=lg_std, chi2=chi2, dof=dof,
                     model=model, converged=bool(sol.success),
                     frequencies=np.array([p.frequency for p in points]),
                     residuals=sol.fun)
