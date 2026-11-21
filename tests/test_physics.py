import numpy as np
import pytest

from angstrom_lab.physics import (RodGeometry, angstrom_alpha, sensor_ratio,
                                  wavenumber)


@pytest.mark.parametrize("m", [0.0, 1.0, 5.0, 12.0])
@pytest.mark.parametrize("period", [30.0, 120.0, 600.0])
def test_angstrom_formula_is_exact_and_ignores_side_loss(m, period):
    """The closed form recovers alpha from the semi-infinite model for any loss."""
    alpha = 4.2e-5
    geo = RodGeometry(0.01, 0.05)
    omega = 2 * np.pi / period
    g = -np.log(sensor_ratio(omega, alpha, m, geo))
    assert angstrom_alpha(omega, geo.spacing, g.real, g.imag) == pytest.approx(alpha, rel=1e-12)


def test_wavenumber_has_positive_real_part():
    k = wavenumber(np.geomspace(1e-4, 10, 50), 1e-5, 3.0)
    assert np.all(k.real > 0) and np.all(k.imag > 0)


def test_long_finite_rod_matches_semi_infinite():
    omega, alpha, m = 2 * np.pi / 120, 6.9e-5, 3.0
    semi = sensor_ratio(omega, alpha, m, RodGeometry(0.02, 0.06))
    finite = sensor_ratio(omega, alpha, m, RodGeometry(0.02, 0.06, rod_length=2.0))
    assert finite == pytest.approx(semi, rel=1e-9)


def test_short_rod_breaks_the_closed_form():
    """Reflections from a nearby rod end bias Angstrom's formula."""
    omega, alpha, m = 2 * np.pi / 360, 6.9e-5, 3.0
    geo = RodGeometry(0.02, 0.06, rod_length=0.09)
    g = -np.log(sensor_ratio(omega, alpha, m, geo))
    assert angstrom_alpha(omega, geo.spacing, g.real, g.imag) > 1.5 * alpha


@pytest.mark.parametrize("args", [(0.05, 0.02, None), (-0.01, 0.02, None), (0.0, 0.05, 0.04)])
def test_geometry_rejects_impossible_layouts(args):
    with pytest.raises(ValueError):
        RodGeometry(*args)


def test_angstrom_rejects_unphysical_inputs():
    with pytest.raises(ValueError):
        angstrom_alpha(1.0, 0.04, -0.1, 0.5)


def test_finite_rod_model_is_stable_for_extreme_parameters():
    """Long rods and high frequencies must not overflow cosh."""
    geo = RodGeometry(0.02, 0.06, rod_length=3.0)
    r = sensor_ratio(2 * np.pi / 5, 1e-6, 50.0, geo)
    assert np.isfinite(r)
