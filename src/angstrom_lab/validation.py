"""Monte Carlo validation: does the software report the truth, and know its error?

For each scenario the simulated rod is measured many times with fresh noise.
Two numbers matter:

* bias: does the average estimate land on the true diffusivity?
* coverage: does the reported 95% interval contain the truth about 95% of the
  time? If it is much lower the error bars are lying; much higher means they
  are too cautious.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from .analysis import angstrom_point, fit_sweep, frequency_point, lock_in
from .instruments.simulated import RodParameters, SimulatedRod
from .physics import RodGeometry

DEFAULT_PERIODS = (60.0, 90.0, 120.0, 180.0, 240.0, 360.0)


@dataclass
class Scenario:
    name: str
    truth: RodParameters
    assumed_rod_length: float | None   # what the analysis is told about the rod
    fit_gain: bool


def standard_scenarios() -> list[Scenario]:
    base = RodParameters()
    return [
        Scenario("Ideal long rod", base, None, False),
        Scenario("Short rod (9 cm), finite-rod model", replace(base, rod_length=0.09), 0.09, False),
        Scenario("Sensor 2 reads 5% high, gain fitted", replace(base, gain2=1.05), None, True),
        Scenario("Noisy sensors (0.1 K rms)", replace(base, noise=0.10), None, False),
    ]


@dataclass
class ScenarioResult:
    name: str
    true_alpha: float
    fit_alpha: np.ndarray
    fit_std: np.ndarray
    closed_form_alpha: np.ndarray      # median of single-frequency Angstrom values
    model_ok: np.ndarray

    def _rel(self, x: np.ndarray) -> np.ndarray:
        return x / self.true_alpha - 1.0

    def summary(self) -> dict:
        z = (self.fit_alpha - self.true_alpha) / self.fit_std
        return {
            "scenario": self.name,
            "trials": int(len(self.fit_alpha)),
            "fit_bias_pct": float(100 * np.mean(self._rel(self.fit_alpha))),
            "fit_rmse_pct": float(100 * np.sqrt(np.mean(self._rel(self.fit_alpha) ** 2))),
            "fit_coverage_95_pct": float(100 * np.mean(np.abs(z) <= 1.96)),
            "fit_model_ok_pct": float(100 * np.mean(self.model_ok)),
            "closed_form_bias_pct": float(100 * np.mean(self._rel(self.closed_form_alpha))),
        }


def run_scenario(scenario: Scenario, trials: int = 100, periods=DEFAULT_PERIODS,
                 n_cycles: int = 8, sample_rate: float = 10.0,
                 seed: int = 0) -> ScenarioResult:
    truth = scenario.truth
    geometry = RodGeometry(truth.x1, truth.x2, scenario.assumed_rod_length)
    fit_alpha, fit_std, closed, ok = [], [], [], []
    for i in range(trials):
        rod = SimulatedRod(truth, seed=seed + i)
        points = []
        for period in periods:
            tr = rod.acquire(period, n_cycles, sample_rate)
            z1 = lock_in(tr.t, tr.temp1, tr.frequency)
            z2 = lock_in(tr.t, tr.temp2, tr.frequency)
            points.append(frequency_point(tr.frequency, z1, z2))
        fit = fit_sweep(points, geometry, fit_gain=scenario.fit_gain)
        fit_alpha.append(fit.alpha)
        fit_std.append(fit.alpha_std)
        ok.append(fit.model_ok)
        closed.append(np.median([angstrom_point(p, geometry.spacing).alpha for p in points]))
    return ScenarioResult(scenario.name, truth.alpha, np.array(fit_alpha),
                          np.array(fit_std), np.array(closed), np.array(ok))
