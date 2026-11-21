"""Figures for a session: raw signals, the frequency response, and the estimates."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, NullFormatter

from .analysis import model_g

BLUE, ORANGE, GREY = "#1f5fa8", "#d9822b", "#6b6b6b"


def _style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(alpha=0.25)


def _freq_axis(ax, freqs_mhz):
    """Log frequency axis labelled only at the measured frequencies."""
    ax.set_xscale("log")
    ax.set_xticks(freqs_mhz)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.3g}"))
    ax.xaxis.set_minor_formatter(NullFormatter())


def plot_trace(trace, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.plot(trace.t, trace.temp1, color=BLUE, lw=0.8, label="Sensor 1 (near heater)")
    ax.plot(trace.t, trace.temp2, color=ORANGE, lw=0.8, label="Sensor 2 (far)")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Temperature rise (K)")
    ax.set_title(f"Raw signals, heater period {trace.heater_period:g} s", loc="left")
    ax.legend(frameon=False, loc="upper left")
    _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_response(analysis, path: Path) -> None:
    pts, fit, geo = analysis.points, analysis.fit, analysis.geometry
    f = np.array([p.frequency for p in pts])
    a = np.array([p.log_amp_ratio for p in pts])
    b = np.array([p.phase_lag for p in pts])
    sa = np.array([np.sqrt(p.cov[0, 0]) for p in pts])
    sb = np.array([np.sqrt(p.cov[1, 1]) for p in pts])
    fs = np.geomspace(f.min() * 0.8, f.max() * 1.25, 200)
    g = model_g(2 * np.pi * fs, fit.alpha, fit.m, geo, fit.log_gain)

    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharex=True)
    for ax, y, s, gm, label in [(axes[0], a, sa, g.real, "ln(A1 / A2)"),
                                (axes[1], b, sb, g.imag, "Phase lag (rad)")]:
        ax.errorbar(f * 1000, y, yerr=1.96 * s, fmt="o", color=BLUE, ms=5,
                    capsize=3, label="Measured (95% CI)")
        ax.plot(fs * 1000, gm, color=ORANGE, lw=1.6, label=f"{fit.model} model fit")
        _freq_axis(ax, f * 1000)
        ax.set_xlabel("Heater frequency (mHz)")
        ax.set_ylabel(label)
        _style(ax)
    axes[0].legend(frameon=False)
    fig.suptitle(
        f"alpha = {fit.alpha:.4e} ± {1.96 * fit.alpha_std:.1e} m²/s (95%),  "
        f"reduced chi² = {fit.reduced_chi2:.2f}", x=0.01, ha="left", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_estimates(analysis, path: Path, true_alpha: float | None = None) -> None:
    est, fit = analysis.point_estimates, analysis.fit
    f = np.array([e.frequency for e in est]) * 1000
    al = np.array([e.alpha for e in est])
    sd = np.array([e.alpha_std for e in est])
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ax.errorbar(f, al * 1e5, yerr=1.96 * sd * 1e5, fmt="o", color=GREY, capsize=3,
                label="Angstrom closed form, per frequency")
    lo, hi = (fit.alpha - 1.96 * fit.alpha_std) * 1e5, (fit.alpha + 1.96 * fit.alpha_std) * 1e5
    ax.axhspan(lo, hi, color=ORANGE, alpha=0.25, lw=0)
    ax.axhline(fit.alpha * 1e5, color=ORANGE, lw=1.6, label="Sweep fit (95% band)")
    if true_alpha is not None:
        ax.axhline(true_alpha * 1e5, color="black", ls="--", lw=1, label="True value")
    _freq_axis(ax, f)
    ax.set_xlabel("Heater frequency (mHz)")
    ax.set_ylabel("Diffusivity (×10⁻⁵ m²/s)")
    ax.legend(frameon=False, fontsize=8)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_session(analysis, out_dir: Path, true_alpha: float | None = None) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / "raw_trace.png", out_dir / "frequency_response.png",
             out_dir / "alpha_estimates.png"]
    longest = max(analysis.traces, key=lambda t: t.heater_period)
    plot_trace(longest, paths[0])
    plot_response(analysis, paths[1])
    plot_estimates(analysis, paths[2], true_alpha)
    return paths
