# Closed-Loop Temperature Control System (ESP32 PID Water Bath)

*Work in progress, started November 2026.*

A small water bath that holds a set temperature (35–45 °C) using a PID controller running on an ESP32. A DS18B20 probe measures the water, and the ESP32 switches a 12 V silicone heater pad (~31 W measured) through a MOSFET module using slow PWM. A Python script logs every reading to CSV for analysis.

The goal is to model the bath with an energy balance, fit the model to step-test data, and compare tuned PID control against simple on/off control.

## Hardware
- ESP32-WROOM-32 dev board (CP2102 USB)
- DS18B20 waterproof temperature probe with adapter board
- MOSFET trigger module (3.3 V logic)
- 12 V 5 A UL-listed power supply
- 12 V 30 W silicone heater pad under a small stainless pot
- Safety: 5 A inline fuse, 73 °C thermal fuse on the pot wall, spill tray

## Repository layout
| Folder | Contents |
| --- | --- |
| `firmware/` | Arduino sketches for the ESP32 |
| `firmware/bath_controller/` | Main controller: OFF / manual / on-off / PID modes, slow PWM, safety cutoffs |
| `python/` | `logger.py` (serial → CSV), `plot_run.py` (plot a run), `fit_model.py` (fit the energy-balance model), `simulate.py` (virtual bath for testing and tuning controllers), `sim_study.py` (full simulation study) |
| `data/` | CSV files from experiment runs |
| `docs/` | Photos, wiring diagrams, notes |

## Controller commands
Type these into the logger (or the Serial Monitor):

| Command | What it does |
| --- | --- |
| `OFF` | Heater off |
| `MAN <0-100>` | Fixed heater power in % (used for step tests) |
| `ONOFF <setpoint>` | On/off control with ±0.5 °C hysteresis |
| `PID <setpoint>` | PID control (derivative on measurement, filtered; anti-windup) |
| `GAINS [kp ki kd]` | Show or change the PID gains live |
| `RESET` | Clear a safety fault |

The firmware latches a fault and turns the heater off if the probe fails or the water passes 60 °C.

## Running the logger
1. Upload `firmware/bath_controller`.
2. Close the Arduino Serial Monitor (only one program can use the port).
3. From the `python` folder: `python logger.py` (Ctrl+C to stop). Runs are saved to `data/`.
4. Plot the newest run: `python plot_run.py`

## Modelling and tuning
The bath is modelled as one thermal mass heated by the pad and losing heat to the room:

$$C\,\frac{dT}{dt} = P\,u(t-\theta) - hA\,(T - T_{room})$$

- `python fit_model.py <run.csv>` fits $C$, $hA$ and the dead time $\theta$ to a step test and saves `data/model.json`.
  For a test without the MOSFET (heater plugged in by hand), add `--on <time_s> --off <time_s>`.
- `python simulate.py` runs on/off and PID side by side on a virtual bath that copies the firmware
  (1 s samples, 2 s PWM window, 0.0625 °C probe steps). It uses `data/model.json` when it exists.
  `--tune` searches for good gains, `--disturb <s>` adds a cold-water disturbance.

- `python sim_study.py` runs the full study (on/off vs P vs PI vs PID, a cold-water disturbance,
  robustness across 24 bath variations, setpoints 35-45 C) and writes `docs/sim/results.md` with plots.

### Simulated results (estimated model, before hardware tests)

Setpoint 40 C, starting at room temperature:

| Controller | Overshoot | Settling (±0.5 °C) | Steady-state swing |
| --- | --- | --- | --- |
| On/off (±0.5 °C band) | 0.6 °C | never settles | 1.2 °C |
| P only (kp 30) | 0 °C | never: settles 1.5 °C low | 0 °C |
| PI (kp 30, ki 0.04) | < 0.1 °C | 39 min | < 0.1 °C |
| PID (kd 300) | < 0.1 °C | 39 min | < 0.1 °C |

- P-only leaves a steady-state offset, as theory predicts: holding 40 °C needs about 49% power, and 49 / 30 ≈ 1.6 °C.
- Derivative adds almost nothing here (slow bath, short dead time), so the firmware runs PI with `kd = 0`.
- The PI gains settled in **24 of 24** bath variations (heat loss ×0.5–×1, heat capacity ±30%, dead time 15–120 s), worst overshoot 0.3 °C.
- Real results will be noisier: the model treats the water as one temperature and has no sensor noise.

![Controller comparison](docs/sim/controller_comparison.png)

Full numbers: [docs/sim/results.md](docs/sim/results.md)

## Progress
- [x] Sensor reading and data logging
- [x] Non-blocking timing (`millis()`)
- [x] Slow PWM heater output (tested on the onboard LED)
- [x] On/off control (tested on the LED)
- [x] PID firmware, model-fitting script and simulator
- [x] Simulation study: controller comparison, disturbance, robustness
- [ ] Solder MOSFET signal wires, switching test
- [ ] Heater assembly and first step test
- [ ] Fit model to real data, re-tune
- [ ] On/off vs P vs PI/PID comparison and disturbance test on hardware
