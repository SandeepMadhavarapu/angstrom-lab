import numpy as np
import pytest

from angstrom_lab.analysis import lock_in


def _signal(t, f, amp, phase, drift=0.0, offset=0.0):
    return offset + drift * t + amp * np.cos(2 * np.pi * f * t + phase)


def test_recovers_amplitude_and_phase_despite_drift_and_warmup():
    f, fs = 1 / 90, 10.0
    t = np.arange(0, 90 * 8, 1 / fs)
    y = _signal(t, f, 1.7, 0.6, drift=3e-3, offset=2.0) + 1.5 * (1 - np.exp(-t / 400))
    z = lock_in(t, y, f, harmonics=())
    assert z.amplitude == pytest.approx(1.7, rel=2e-3)
    assert z.phase == pytest.approx(0.6, abs=2e-3)


def test_square_wave_harmonics_do_not_leak_into_the_fundamental():
    f, fs = 1 / 120, 10.0
    t = np.arange(0, 120 * 6, 1 / fs)
    square = np.sign(np.sin(2 * np.pi * f * t))
    z = lock_in(t, square, f)
    # Fundamental of a +-1 square wave is 4/pi with sin phase (-pi/2 in cos terms).
    assert z.amplitude == pytest.approx(4 / np.pi, rel=1e-2)
    assert z.phase == pytest.approx(-np.pi / 2, abs=1e-2)


def test_reported_standard_error_matches_actual_scatter():
    rng = np.random.default_rng(3)
    f, fs, noise = 1 / 60, 10.0, 0.05
    t = np.arange(0, 60 * 6, 1 / fs)
    clean = _signal(t, f, 0.8, -1.1)
    values, reported = [], []
    for _ in range(300):
        z = lock_in(t, clean + rng.normal(0, noise, t.size), f, harmonics=())
        values.append(z.value.real)
        reported.append(np.sqrt(z.cov[0, 0]))
    assert np.std(values) == pytest.approx(np.mean(reported), rel=0.12)


def test_short_record_is_rejected():
    t = np.arange(0, 100, 0.1)
    with pytest.raises(ValueError, match="too short"):
        lock_in(t, np.sin(t), frequency=1 / 60, settle_cycles=2)
