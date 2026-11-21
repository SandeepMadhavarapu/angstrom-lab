# ESP32 rig

Status: designed and coded against the driver's protocol tests; not yet built.

## Parts

| Part | Purpose |
|---|---|
| ESP32 dev board | heater control and data streaming over USB |
| Aluminium or brass rod, 6–10 mm diameter, at least 25 cm long | sample; long enough to treat as semi-infinite at the default periods |
| 10 Ω, 5 W power resistor | heater, clamped to one end of the rod with thermal paste |
| Logic-level N-MOSFET (e.g. IRLZ44N) and flyback diode | switches the heater from a 5 V supply |
| Two 10 kΩ NTC thermistors (B = 3950) and two 10 kΩ resistors | temperature sensors as voltage dividers |
| Pipe insulation | reduces side loss and room-air noise |

## Wiring

```
5 V ── resistor heater ── MOSFET drain;  MOSFET source ── GND;  gate ── GPIO 25 (100 Ω)
3.3 V ── 10 kΩ ── GPIO 34 ── NTC 1 ── GND      (NTC 1 at x1 = 2 cm from the heater)
3.3 V ── 10 kΩ ── GPIO 35 ── NTC 2 ── GND      (NTC 2 at x2 = 6 cm from the heater)
```

Measure x1 and x2 from the heater edge to the centre of each sensor to within 0.5 mm. The diffusivity scales with spacing squared, so a 1% spacing error becomes a 2% diffusivity error.

## First run

1. Flash `firmware/esp32_angstrom/esp32_angstrom.ino` with the Arduino IDE (ESP32 board package).
2. Check the sensors in the Serial Monitor at 115200 baud: send `RATE 2`, then `START`. Both should read room temperature. Send `STOP`.
3. Swap the two thermistors and repeat one sweep. If the diffusivity changes, the sensors are mismatched: use `--fit-gain`.
4. Run `angstrom measure --port COM5 --x1 0.02 --x2 0.06`. The default sweep (six periods, eight cycles each) takes about 2.3 hours.
