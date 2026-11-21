import numpy as np
import pytest

from angstrom_lab.cli import main
from angstrom_lab.materials import MATERIALS
from angstrom_lab.physics import RodGeometry
from angstrom_lab.planner import forecast, recommend


def test_material_diffusivities_match_handbook():
    # alpha = k / (rho c) from the cited data sheets
    expected = {"aluminium-6061": 6.90e-5, "copper-c110": 1.14e-4,
                "brass-c360": 3.56e-5, "steel-1018": 1.36e-5}
    for key, alpha in expected.items():
        assert MATERIALS[key].diffusivity == pytest.approx(alpha, rel=5e-3)
        assert MATERIALS[key].sources


def test_planner_prediction_matches_monte_carlo():
    """The predicted single-frequency error bar should match a simulated spread."""
    from angstrom_lab.analysis.angstrom import angstrom_point, frequency_point
    from angstrom_lab.analysis.lockin import lock_in
    from angstrom_lab.instruments.simulated import RodParameters, SimulatedRod

    geometry = RodGeometry(0.02, 0.06, None)
    period = 120.0
    [pred] = forecast(6.9e-5, 3.0, geometry, [period], noise=0.1, cycles=8, settle_cycles=2)
    estimates = []
    for seed in range(40):
        rod = SimulatedRod(RodParameters(noise=0.1), seed=seed)
        trace = rod.acquire(period, 8, 10.0)
        z1 = lock_in(trace.t, trace.temp1, trace.frequency)
        z2 = lock_in(trace.t, trace.temp2, trace.frequency)
        estimates.append(angstrom_point(frequency_point(trace.frequency, z1, z2),
                                        geometry.spacing).alpha)
    spread = np.std(estimates) / 6.9e-5
    assert spread == pytest.approx(pred.rel_sigma, rel=0.25)


def test_slow_materials_need_slow_periods():
    g = RodGeometry(0.02, 0.06, 0.238)
    grid = np.geomspace(20, 1200, 40)
    copper = recommend(forecast(MATERIALS["copper-c110"].diffusivity, 3.0, g, grid))
    steel = recommend(forecast(MATERIALS["steel-1018"].diffusivity, 3.0, g, grid))
    assert np.median(steel) > 2 * np.median(copper)


def test_plan_command_runs(capsys):
    assert main(["plan", "--material", "brass-c360"]) == 0
    assert "Recommended periods" in capsys.readouterr().out
