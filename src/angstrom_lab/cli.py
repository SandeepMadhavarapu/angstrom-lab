"""Command line: angstrom simulate | measure | analyze | validate | plan | materials"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from .instruments.simulated import RodParameters, SimulatedRod
from .materials import MATERIALS
from .physics import RodGeometry
from .planner import forecast, recommend
from .plots import plot_session
from .session import analyze_session, run_sweep
from .validation import DEFAULT_PERIODS, run_scenario, standard_scenarios


def _periods(text: str) -> list[float]:
    return [float(x) for x in text.split(",") if x.strip()]


def _print_result(analysis) -> None:
    fit = analysis.results["fit"]
    rel = fit["alpha_rel_uncertainty"]
    spread = f"± {100 * 1.96 * rel:.2f}% at 95%" if rel is not None else "uncertainty undefined"
    print(f"\n  alpha = {fit['alpha_m2_per_s']:.4e} m^2/s  ({spread})")
    print(f"  model = {fit['model']}, reduced chi^2 = {fit['reduced_chi2']:.2f}, "
          f"consistent with data: {fit['model_consistent_with_data']}")
    for w in analysis.results["warnings"]:
        print(f"  WARNING: {w}")


def _alpha(args) -> float:
    return MATERIALS[args.material].diffusivity if args.material else args.alpha


def cmd_simulate(args) -> int:
    args.alpha = _alpha(args)
    params = RodParameters(alpha=args.alpha, m=args.loss, x1=args.x1, x2=args.x2,
                           rod_length=args.rod_length, noise=args.noise,
                           gain2=args.gain2)
    out = run_sweep(SimulatedRod(params, seed=args.seed), _periods(args.periods),
                    args.cycles, args.rate, args.out)
    print(f"Saved simulated sweep to {out}")
    analysis = analyze_session(out, args.x1, args.x2, args.rod_length, args.fit_gain)
    plot_session(analysis, out / "figures", true_alpha=args.alpha)
    _print_result(analysis)
    print(f"  true alpha = {args.alpha:.4e} m^2/s")
    return 0


def cmd_measure(args) -> int:
    from .instruments.esp32 import ESP32Rod, SerialTransport

    transport = SerialTransport(args.port)
    try:
        rod = ESP32Rod(transport, args.x1, args.x2)
        out = run_sweep(rod, _periods(args.periods), args.cycles, args.rate, args.out)
    finally:
        transport.close()
    print(f"Saved measured sweep to {out}")
    analysis = analyze_session(out, args.x1, args.x2, args.rod_length, args.fit_gain)
    plot_session(analysis, out / "figures")
    _print_result(analysis)
    return 0


def cmd_analyze(args) -> int:
    analysis = analyze_session(args.session, args.x1, args.x2, args.rod_length,
                               args.fit_gain)
    plot_session(analysis, Path(args.session) / "figures")
    _print_result(analysis)
    return 0


def cmd_validate(args) -> int:
    rows = []
    for scenario in standard_scenarios():
        print(f"Running: {scenario.name} ...", flush=True)
        rows.append(run_scenario(scenario, trials=args.trials).summary())
    print("\n| Scenario | Fit bias | Fit RMSE | 95% CI coverage | Model check passed "
          "| Closed-form bias |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['scenario']} | {r['fit_bias_pct']:+.3f}% | {r['fit_rmse_pct']:.3f}% "
              f"| {r['fit_coverage_95_pct']:.0f}% | {r['fit_model_ok_pct']:.0f}% "
              f"| {r['closed_form_bias_pct']:+.2f}% |")
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=2))
        print(f"\nSaved {args.out}")
    return 0


def cmd_plan(args) -> int:
    alpha = args.alpha if args.alpha else MATERIALS[args.material].diffusivity
    geometry = RodGeometry(args.x1, args.x2, args.rod_length)
    fs = forecast(alpha, args.loss, geometry, np.geomspace(args.min_period, args.max_period, 40),
                  noise=args.noise)
    print(f"alpha = {alpha:.4e} m^2/s, sensors at {1000*args.x1:g} and {1000*args.x2:g} mm\n")
    print("  period   amp S1   amp S2   sigma_alpha   minutes")
    for f in fs[::3]:
        rel = f"{100 * f.rel_sigma:9.3f}%" if np.isfinite(f.rel_sigma) else "   no lag "
        print(f"  {f.period:6.0f}s  {f.amp1:5.2f} K  {f.amp2:5.2f} K   {rel}   {f.minutes:6.1f}")
    picks = recommend(fs)
    print("\nRecommended periods: " + ",".join(f"{p:g}" for p in picks))
    print("Use them with: angstrom measure --periods " + ",".join(f"{p:g}" for p in picks))
    return 0


def cmd_materials(args) -> int:
    for m in MATERIALS.values():
        print(f"{m.key:16s} {m.name:28s} k={m.conductivity:6.1f} W/mK  rho={m.density:6.0f} kg/m3"
              f"  c={m.specific_heat:5.0f} J/kgK  alpha={m.diffusivity:.3e} m2/s")
    return 0


def _geometry_args(p) -> None:
    p.add_argument("--x1", type=float, default=0.02, help="sensor 1 distance from heater (m)")
    p.add_argument("--x2", type=float, default=0.06, help="sensor 2 distance from heater (m)")
    p.add_argument("--rod-length", type=float, default=None,
                   help="rod length (m) to use the finite-rod model")
    p.add_argument("--fit-gain", action="store_true",
                   help="also fit a gain mismatch between the two sensors")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="angstrom", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    periods = ",".join(f"{p:g}" for p in DEFAULT_PERIODS)

    s = sub.add_parser("simulate", help="run a sweep on the simulated rod and analyse it")
    _geometry_args(s)
    s.add_argument("--alpha", type=float, default=6.9e-5, help="true diffusivity (m^2/s)")
    s.add_argument("--material", choices=sorted(MATERIALS), default=None,
                   help="take alpha from a sourced material instead")
    s.add_argument("--loss", type=float, default=3.0, help="side-loss coefficient m (1/m)")
    s.add_argument("--noise", type=float, default=0.02, help="sensor noise (K rms)")
    s.add_argument("--gain2", type=float, default=1.0, help="sensor 2 gain error")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--periods", default=periods)
    s.add_argument("--cycles", type=int, default=8)
    s.add_argument("--rate", type=float, default=10.0)
    s.add_argument("--out", default="sessions/simulated")
    s.set_defaults(func=cmd_simulate)

    m = sub.add_parser("measure", help="run a sweep on the ESP32 rig")
    _geometry_args(m)
    m.add_argument("--port", required=True, help="serial port, e.g. COM5 or /dev/ttyUSB0")
    m.add_argument("--periods", default=periods)
    m.add_argument("--cycles", type=int, default=8)
    m.add_argument("--rate", type=float, default=10.0)
    m.add_argument("--out", default="sessions/measured")
    m.set_defaults(func=cmd_measure)

    a = sub.add_parser("analyze", help="re-analyse a saved session")
    a.add_argument("session")
    _geometry_args(a)
    a.set_defaults(func=cmd_analyze)

    v = sub.add_parser("validate", help="Monte Carlo check of bias and error bars")
    v.add_argument("--trials", type=int, default=100)
    v.add_argument("--out", default=None, help="save the summary as JSON")
    v.set_defaults(func=cmd_validate)

    pl = sub.add_parser("plan", help="choose heater periods before running the rig")
    pl.add_argument("--x1", type=float, default=0.02)
    pl.add_argument("--x2", type=float, default=0.06)
    pl.add_argument("--rod-length", type=float, default=0.238)
    pl.add_argument("--material", choices=sorted(MATERIALS), default="aluminium-6061")
    pl.add_argument("--alpha", type=float, default=None)
    pl.add_argument("--loss", type=float, default=3.0)
    pl.add_argument("--noise", type=float, default=0.02)
    pl.add_argument("--min-period", type=float, default=20.0)
    pl.add_argument("--max-period", type=float, default=1200.0)
    pl.set_defaults(func=cmd_plan)

    mt = sub.add_parser("materials", help="list the sourced reference materials")
    mt.set_defaults(func=cmd_materials)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
