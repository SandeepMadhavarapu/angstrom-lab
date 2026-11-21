import numpy as np
import pytest

from angstrom_lab.analysis import (FrequencyPoint, angstrom_point, fit_sweep,
                                   frequency_point, model_g)
from angstrom_lab.analysis.lockin import Phasor
from angstrom_lab.physics import RodGeometry

ALPHA, M = 6.9e-5, 3.0
PERIODS = [60, 90, 120, 180, 240, 360]


def _points(geometry, alpha=ALPHA, m=M, log_gain=0.0, sigma=1e-4, rng=None):
    pts = []
    for p in PERIODS:
        omega = 2 * np.pi / p
        g = model_g(omega, alpha, m, geometry, log_gain)
        if rng is not None:
            g = g + complex(*rng.normal(0, sigma, 2))
        pts.append(FrequencyPoint(1 / p, complex(g), np.eye(2) * sigma**2))
    return pts


def test_noise_free_fit_is_exact():
    geo = RodGeometry(0.02, 0.06)
    fit = fit_sweep(_points(geo), geo)
    assert fit.alpha == pytest.approx(ALPHA, rel=1e-8)
    assert fit.m == pytest.approx(M, rel=1e-6)
    assert fit.model_ok


def test_finite_rod_model_fits_a_short_rod_and_semi_infinite_is_flagged():
    true_geo = RodGeometry(0.02, 0.06, rod_length=0.09)
    pts = _points(true_geo, rng=np.random.default_rng(1))
    good = fit_sweep(pts, true_geo)
    bad = fit_sweep(pts, RodGeometry(0.02, 0.06))
    assert good.alpha == pytest.approx(ALPHA, rel=1e-3) and good.model_ok
    assert not bad.model_ok


def test_gain_mismatch_is_detected_and_absorbed():
    geo = RodGeometry(0.02, 0.06)
    pts = _points(geo, log_gain=np.log(1.05), rng=np.random.default_rng(2))
    naive = fit_sweep(pts, geo)
    robust = fit_sweep(pts, geo, fit_gain=True)
    assert not naive.model_ok
    assert robust.model_ok
    assert robust.alpha == pytest.approx(ALPHA, rel=2e-3)
    assert robust.log_gain == pytest.approx(np.log(1.05), abs=2e-3)


def test_phase_is_unwrapped_beyond_two_pi():
    """Wide sensor spacing at high frequency gives more than a full cycle of lag."""
    geo = RodGeometry(0.0, 0.25)
    omega = 2 * np.pi / 20
    g = model_g(omega, ALPHA, 0.5, geo)
    assert g.imag > 2 * np.pi
    cov = np.eye(2) * 1e-8
    z1 = Phasor(1.0 + 0j, cov, 0.0, 100)
    z2 = Phasor(complex(np.exp(-g)), cov, 0.0, 100)
    point = frequency_point(1 / 20, z1, z2)
    assert point.phase_lag == pytest.approx(g.imag, rel=1e-9)
    assert angstrom_point(point, geo.spacing).alpha == pytest.approx(ALPHA, rel=1e-9)


def test_fit_needs_two_frequencies():
    geo = RodGeometry(0.02, 0.06)
    with pytest.raises(ValueError):
        fit_sweep(_points(geo)[:1], geo)


def test_fit_escapes_a_bad_starting_guess():
    """On a short copper rod the closed-form start is about 2.6x too high."""
    geo = RodGeometry(0.02, 0.06, rod_length=0.09)
    pts = _points(geo, alpha=1.11e-4, rng=np.random.default_rng(4))
    fit = fit_sweep(pts, geo, fit_gain=True)
    assert fit.model_ok
    assert fit.alpha == pytest.approx(1.11e-4, rel=2e-3)
