"""Run a frequency sweep, save everything needed to redo the analysis, analyse it.

A session directory looks like:

    session/
      metadata.json        instrument settings, sweep plan, software versions, time
      trace_060.0s.npz     raw samples for each heater period
      ...
      results.json         written by analyze_session
      figures/*.png        written by the plotting module

Raw data is never overwritten by analysis, so a session can be re-analysed
later with a different model.
"""

from __future__ import annotations

import json
import math
import platform
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import __version__
from .analysis import angstrom_point, fit_sweep, frequency_point, lock_in
from .instruments.base import Instrument, Trace
from .physics import RodGeometry


def _clean(obj):
    """Make results JSON-safe: NaN and infinity become null."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        return None if not math.isfinite(obj) else float(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def _trace_name(period: float) -> str:
    return f"trace_{period:07.1f}s.npz"


def run_sweep(instrument: Instrument, periods: list[float], n_cycles: int,
              sample_rate: float, out_dir: str | Path) -> Path:
    """Acquire one trace per heater period and save the raw data."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    meta = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "software": {"angstrom_lab": __version__, "numpy": np.__version__,
                     "python": platform.python_version()},
        "instrument": instrument.describe(),
        "plan": {"periods_s": list(periods), "n_cycles": n_cycles,
                 "sample_rate_hz": sample_rate},
        "traces": [],
    }
    for period in periods:
        trace = instrument.acquire(period, n_cycles, sample_rate)
        name = _trace_name(period)
        np.savez_compressed(out / name, t=trace.t, temp1=trace.temp1, temp2=trace.temp2,
                            heater_period=trace.heater_period,
                            sample_rate=trace.sample_rate)
        meta["traces"].append({"file": name, "period_s": period,
                               "samples": len(trace.t),
                               "dropped_lines": trace.meta.get("dropped_lines", 0)})
    (out / "metadata.json").write_text(json.dumps(_clean(meta), indent=2))
    return out


def load_trace(path: str | Path) -> Trace:
    d = np.load(path)
    return Trace(t=d["t"], temp1=d["temp1"], temp2=d["temp2"],
                 heater_period=float(d["heater_period"]),
                 sample_rate=float(d["sample_rate"]))


@dataclass
class SessionAnalysis:
    traces: list[Trace]
    points: list
    point_estimates: list
    fit: object
    geometry: RodGeometry
    results: dict


def analyze_session(session_dir: str | Path, x1: float, x2: float,
                    rod_length: float | None = None, fit_gain: bool = False,
                    settle_cycles: float = 2.0) -> SessionAnalysis:
    """Lock-in every trace, fit the sweep and write results.json."""
    session = Path(session_dir)
    meta = json.loads((session / "metadata.json").read_text())
    geometry = RodGeometry(x1, x2, rod_length)
    traces, points = [], []
    for entry in meta["traces"]:
        trace = load_trace(session / entry["file"])
        z1 = lock_in(trace.t, trace.temp1, trace.frequency, settle_cycles)
        z2 = lock_in(trace.t, trace.temp2, trace.frequency, settle_cycles)
        traces.append(trace)
        points.append(frequency_point(trace.frequency, z1, z2))
    estimates = [angstrom_point(p, geometry.spacing) for p in points]
    fit = fit_sweep(points, geometry, fit_gain=fit_gain)

    results = {
        "session": str(session),
        "geometry": {"x1_m": x1, "x2_m": x2, "rod_length_m": rod_length},
        "fit": fit.summary(),
        "per_frequency": [
            {"frequency_hz": p.frequency, "period_s": 1 / p.frequency,
             "log_amp_ratio": p.log_amp_ratio, "phase_lag_rad": p.phase_lag,
             "angstrom_alpha": e.alpha, "angstrom_alpha_std": e.alpha_std}
            for p, e in zip(points, estimates)
        ],
        "warnings": [],
    }
    if not fit.model_ok:
        results["warnings"].append(
            "The rod model does not fit the data (chi-squared too high). Check for a "
            "short rod (use --rod-length), sensor calibration (use --fit-gain), or "
            "loose sensor contact before trusting alpha.")
    spread = np.ptp([e.alpha for e in estimates]) / np.median([e.alpha for e in estimates])
    if spread > 0.05:
        results["warnings"].append(
            f"Single-frequency Angstrom estimates spread by {spread:.0%} across the sweep; "
            "a frequency-independent material should agree, so the closed-form "
            "assumptions are being violated.")
    results = _clean(results)
    (session / "results.json").write_text(json.dumps(results, indent=2))
    return SessionAnalysis(traces, points, estimates, fit, geometry, results)
