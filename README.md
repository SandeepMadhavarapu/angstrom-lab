# Angstrom Lab

Python software that runs a frequency-domain thermal measurement end to end: it drives a heater, records two temperature sensors, extracts their response with a digital lock-in, and fits a heat-conduction model to measure a material's **thermal diffusivity**, with error bars that have been checked to be honest.

It implements Ångström's method, the classic way to measure how fast heat spreads through a rod: heat one end periodically, and compare how much the temperature wave shrinks and lags between two sensors. The same software runs on a physics-based simulated rod today and on an ESP32 rig ([firmware](firmware/esp32_angstrom/esp32_angstrom.ino), [wiring](docs/HARDWARE.md), [parametric CAD](cad/rig.py)).

**[Live demo](https://sandeepmadhavarapu.github.io/angstrom-lab/)**: the CAD rig in 3D with the heat wave travelling down the rod, live sensor traces, and the full sweep and fit running in your browser. Try the short rod or the miscalibrated sensor and watch the textbook formula fail while the fit stays on the true value.

![The rig in the live demo, coloured by temperature](docs/figures/rig_3d.png)

![Raw signals from the two sensors](docs/figures/raw_trace.png)

## Results

On a simulated 6061-aluminium rod (true diffusivity 6.90 × 10⁻⁵ m²/s), one six-frequency sweep measures it to within 0.02%, and the model fits the data at the noise level (reduced χ² ≈ 1):

![Amplitude decay and phase lag versus frequency, with the model fit](docs/figures/frequency_response.png)

### Where the textbook formula fails, and what this software does instead

Ångström's closed-form formula assumes an infinitely long rod and perfectly matched sensors. Real rigs break both assumptions. Here a 9 cm rod sends heat reflecting back from its far end, and the formula's answer (grey) swings from −14% to +250% depending on the heater frequency. The full sweep fit with a finite-rod model (orange) lands on the true value (dashed):

![Per-frequency closed-form estimates versus the sweep fit on a short rod](docs/figures/short_rod_estimates.png)

### Validation: 200 simulated measurements per scenario

`angstrom validate --trials 200`. Bias and RMSE are relative to the true diffusivity. Coverage is how often the reported 95% interval contains the truth; it should be close to 95%.

| Scenario | Fit bias | Fit RMSE | 95% CI coverage | Model check passed | Closed-form bias |
|---|---|---|---|---|---|
| Ideal long rod | +0.005% | 0.018% | 94% | 100% | +0.00% |
| Short rod (9 cm), finite-rod model | +0.006% | 0.011% | 91% | 100% | +26.67% |
| Sensor 2 reads 5% high, gain fitted | −0.002% | 0.055% | 97% | 99% | +7.43% |
| Noisy sensors (0.1 K rms) | −0.004% | 0.087% | 95% | 100% | −0.01% |

Three things to take from it:

1. **The error bars mean what they say.** Coverage sits at 91–97%. On the short rod it is slightly under 95%, so those intervals are a little optimistic.
2. **A wrong model is caught, not hidden.** Analysing the short rod with the infinite-rod model, or mismatched sensors without the gain term, fails the χ² check, and the software prints a warning naming the likely causes.
3. **A 5% sensor calibration error is absorbed.** Gain error changes the amplitude ratio but not the phase lag, so with several frequencies the fit can separate it from the diffusivity.

## How it works

```
heater square wave ──► rod ──► sensor 1, sensor 2
                                   │
             least-squares lock-in │ fundamental + odd harmonics + drift polynomial
                                   ▼
        g(ω) = ln(A1/A2) + i·(phase lag), with a covariance per frequency
                                   │
     weighted fit of rod model     │ semi-infinite or finite rod, optional sensor gain
                                   ▼
             diffusivity α ± σ,  side loss m,  χ² model check
```

* **Physics** ([physics.py](src/angstrom_lab/physics.py)). Each frequency travels down the rod as a damped wave with wavenumber k = √(m² + iω/α). Because Im(k²) = 2·Re(k)·Im(k), side heat loss cancels out of Ångström's formula. That cancellation is why the method works in an ordinary room.
* **Lock-in** ([lockin.py](src/angstrom_lab/analysis/lockin.py)). A regression over whole heater cycles. A polynomial removes warm-up and drift, the square wave's odd harmonics are fitted as nuisance terms, and the standard error of the phasor comes from the residuals.
* **Fit** ([angstrom.py](src/angstrom_lab/analysis/angstrom.py)). Residuals are whitened by each frequency's covariance. Parameters are fitted in log space so they stay positive. The fit starts from 15 points spread around the closed-form estimate and keeps the best, because on a short rod that estimate can be off by 2.6× and a single start can settle in the wrong minimum. Phase wraps beyond 2π are resolved using the physical constraint that lag ≤ ln(A1/A2).
* **Sessions** ([session.py](src/angstrom_lab/session.py)). Raw traces and full metadata (settings, software versions, time) are saved before any analysis, so a session can be re-analysed later with a different model.

## The rig (parametric CAD)

[`cad/rig.py`](cad/rig.py) builds the whole rig in CadQuery. Every dimension is a parameter, and the sensor positions are the same 20 mm and 60 mm the software assumes. Running it writes STL files for the five printed parts and a STEP assembly to `cad/out/`.

| Part | Make it | Why it is shaped that way |
|---|---|---|
| Rod support ×2 | PETG print | 90° V with a 1.2 mm knife edge: the rod touches plastic on two short lines, so little heat leaks into the supports. Placed beyond the second sensor. |
| Sensor clip ×2 | PETG print | Snaps onto the 8 mm rod. A radial channel presses the thermistor bead onto the metal at a fixed, repeatable position. |
| Heater block | Aluminium, machined | 22 mm cube with a 12 mm deep rod bore and a face for a TO-220 power resistor. |
| Heater stand | PETG print | Holds the block on two 2.4 mm ribs, so the heat goes into the rod, not the base. |
| Electronics tray | PETG print | ESP32 DevKit standoffs, cable and USB slots. |
| Base plate | Print or laser-cut | 310 × 135 mm with M4 mounting holes. |

## The live demo

[`demo/`](demo) is a static page built with three.js and published to GitHub Pages by CI. Its physics and fitting ([`demo/physics.js`](demo/physics.js)) are a port of the Python package. A CI job regenerates reference values in Python and checks that the browser matches them to within 10⁻⁵ on every case, including the χ² model check, so the demo cannot drift from the real analysis.

## Quick start

```
pip install -e .[dev]
angstrom simulate
angstrom simulate --rod-length 0.09
angstrom analyze sessions/simulated --rod-length 0.09
angstrom validate --trials 50
python -m pytest
```

With the ESP32 rig connected (after `pip install -e .[hardware]`):

```
angstrom measure --port COM5 --x1 0.02 --x2 0.06
```

## Status and limits

* **Analysis and simulation:** complete, with 39 tests in CI.
* **ESP32 driver:** tested against a fake device that speaks the same protocol, including corrupt lines, repeated samples, rejected commands and a stalled stream. The heater is always switched off afterwards.
* **Firmware and physical rig: written but not yet run on hardware.** The first real sweep is the next step. Expect real sensors to add effects the simulator leaves out, such as thermistor lag and contact resistance. That is what the χ² check is there to catch.
* The simulator generates data from the same model family the fit uses. Validation therefore shows that the software is correct and its errors are calibrated. It does not show that the physical model describes a given real rod.

## Project layout

```
src/angstrom_lab/
  physics.py               rod heat-conduction model, Ångström's formula
  instruments/base.py      Instrument protocol shared by simulation and hardware
  instruments/simulated.py physics-based rod: harmonics, warm-up, drift, noise, ADC
  instruments/esp32.py     serial driver for the ESP32 rig
  analysis/lockin.py       least-squares digital lock-in
  analysis/angstrom.py     closed form, sweep fit, uncertainty, χ² check
  session.py               acquisition, storage, analysis, warnings
  validation.py            Monte Carlo bias and coverage study
  plots.py, cli.py
firmware/esp32_angstrom/   Arduino sketch: heater drive and thermistor streaming
cad/rig.py                 parametric CadQuery model of the rig, STL and STEP export
demo/                      live 3D demo (three.js), physics port and its parity check
tests/                     39 tests
```

MIT License. Built by Sandeep Madhavarapu.
