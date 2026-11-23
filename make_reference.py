"""Writes demo/reference.json from the Python package, for check_physics.mjs."""
import json
from pathlib import Path

import numpy as np

from angstrom_lab.analysis import FrequencyPoint, fit_sweep, model_g
from angstrom_lab.physics import RodGeometry, profile

rng = np.random.default_rng(5)
ref = {"model_g": [], "temperature": [], "fits": []}
for alpha in (1.1e-4, 6.9e-5, 1.36e-5):
    for m in (3.0, 8.0):
        for L in (None, 0.09, 0.238):
            for P in (60, 360):
                geo = RodGeometry(0.02, 0.06, L)
                g = complex(model_g(2 * np.pi / P, alpha, m, geo, 0.03))
                ref["model_g"].append({"omega": 2 * np.pi / P, "alpha": alpha, "m": m,
                                       "geo": {"x1": 0.02, "x2": 0.06, "rodLength": L},
                                       "log_gain": 0.03, "re": g.real, "im": g.imag})
rod = {"alpha": 6.9e-5, "m": 3.0, "rodLength": 0.238, "drive": 8.0}
geo = RodGeometry(0.02, 0.06, 0.238)
for x in (0.0, 0.02, 0.06, 0.15):
    for t in (0.0, 37.0, 101.5):
        P, H = 120.0, 25
        w0 = 2 * np.pi / P
        T = 0.5 * rod["drive"] * float(np.real(profile(x, 0.0, rod["alpha"], rod["m"], geo)))
        for n in range(1, H + 1, 2):
            th = complex(profile(x, n * w0, rod["alpha"], rod["m"], geo))
            T += rod["drive"] * 2 / (n * np.pi) * np.real(-1j * th * np.exp(1j * n * w0 * t))
        ref["temperature"].append({"x": x, "t": t, "period": P, "rod": rod, "harmonics": H, "T": T})

cases = [("ideal", None, None, 1.0, False), ("short rod, finite model", 0.09, 0.09, 1.0, False),
         ("short rod, wrong model", 0.09, None, 1.0, False), ("gain, fitted", None, None, 1.05, True)]
for name, true_L, fit_L, gain, fit_gain in cases:
    pts_py, pts_js = [], []
    for P in (60, 90, 120, 180, 240, 360):
        w = 2 * np.pi / P
        g = complex(model_g(w, 6.9e-5, 3.0, RodGeometry(0.02, 0.06, true_L), np.log(gain)))
        s = 2e-4
        g += complex(*rng.normal(0, s, 2))
        pts_py.append(FrequencyPoint(1 / P, g, np.eye(2) * s * s))
        pts_js.append({"f": 1 / P, "re": g.real, "im": g.imag, "sigma": s})
    fit = fit_sweep(pts_py, RodGeometry(0.02, 0.06, fit_L), fit_gain=fit_gain)
    ref["fits"].append({"name": name, "points": pts_js,
                        "geo": {"x1": 0.02, "x2": 0.06, "rodLength": fit_L},
                        "fit_gain": fit_gain, "alpha": fit.alpha,
                        "alpha_std": fit.alpha_std if np.isfinite(fit.alpha_std) else None,
                        "chi2": fit.chi2,
                        "model_ok": bool(fit.model_ok)})
Path(__file__).with_name("reference.json").write_text(json.dumps(ref))
print("wrote reference.json")
