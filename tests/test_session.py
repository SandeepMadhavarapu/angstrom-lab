import json

import numpy as np
import pytest

from angstrom_lab.cli import main
from angstrom_lab.instruments import RodParameters, SimulatedRod, Trace
from angstrom_lab.session import analyze_session, run_sweep

PERIODS = [60.0, 120.0, 240.0]


def test_simulator_is_reproducible_and_quantised():
    a = SimulatedRod(seed=7).acquire(60, 4, 10)
    b = SimulatedRod(seed=7).acquire(60, 4, 10)
    np.testing.assert_array_equal(a.temp1, b.temp1)
    steps = a.temp1 / 0.01
    np.testing.assert_allclose(steps, np.round(steps), atol=1e-9)


def test_trace_validates_its_inputs():
    with pytest.raises(ValueError):
        Trace(t=np.array([0.0, 0.0]), temp1=np.zeros(2), temp2=np.zeros(2),
              heater_period=60, sample_rate=10)


def test_sweep_round_trip(tmp_path):
    out = run_sweep(SimulatedRod(seed=1), PERIODS, 6, 10, tmp_path / "s")
    meta = json.loads((out / "metadata.json").read_text())
    assert [t["period_s"] for t in meta["traces"]] == PERIODS
    analysis = analyze_session(out, 0.02, 0.06)
    results = json.loads((out / "results.json").read_text())
    assert results["fit"]["model_consistent_with_data"]
    assert analysis.fit.alpha == pytest.approx(6.9e-5, rel=2e-3)
    assert results["warnings"] == []


def test_short_rod_session_warns_when_analysed_with_the_wrong_model(tmp_path):
    rod = SimulatedRod(RodParameters(rod_length=0.09), seed=1)
    out = run_sweep(rod, PERIODS, 6, 10, tmp_path / "s")
    wrong = analyze_session(out, 0.02, 0.06)
    assert wrong.results["warnings"]
    right = analyze_session(out, 0.02, 0.06, rod_length=0.09)
    assert right.fit.model_ok
    assert right.fit.alpha == pytest.approx(6.9e-5, rel=2e-3)


def test_cli_simulate_writes_results_and_figures(tmp_path, capsys):
    out = tmp_path / "cli"
    assert main(["simulate", "--periods", "60,120,240", "--cycles", "6",
                 "--out", str(out)]) == 0
    assert (out / "results.json").exists()
    assert sorted(p.name for p in (out / "figures").iterdir()) == [
        "alpha_estimates.png", "frequency_response.png", "raw_trace.png"]
    assert "alpha =" in capsys.readouterr().out
