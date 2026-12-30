# Simulation study

Plant: estimates (no model.json yet)  
C = 2300 J/C, hA = 0.80 W/C, dead time ~30 s, heater 31 W, room 21 C, time constant 48 min

Loop timing (same as firmware): 1 s sampling, 2 s slow-PWM window, logging at 1 Hz, 0.0625 C probe resolution.

## 1. Controller comparison (setpoint 40 C, starting at room temperature)

| Controller | Overshoot | Settling (+/-0.5 C) | Steady-state swing | Steady-state offset |
| --- | --- | --- | --- | --- |
| On/off (+/-0.5 C) | 0.62 C | never | 1.23 C | 0.04 C |
| P (kp=30) | 0.00 C | never | 0.00 C | 1.53 C |
| PI (kp=30, ki=0.04) | 0.03 C | 39 min | 0.01 C | 0.03 C |
| PID (kp=30, ki=0.04, kd=300) | 0.03 C | 39 min | 0.00 C | 0.03 C |

Settling = time until the water stays within 0.5 C of the setpoint. Swing and offset are measured over the 20 min before the disturbance.

Does derivative (D) help? Same kp and ki, different kd:

| kd | Overshoot | Settling |
| --- | --- | --- |
| 0 | 0.03 C | 39 min |
| 100 | 0.03 C | 39 min |
| 300 | 0.03 C | 39 min |
| 1000 | 0.04 C | 38 min |
| 3000 | 0.18 C | 39 min |

## 2. Disturbance: cold water drops the bath 2 C at 100 min

| Controller | Lowest point | Back within 0.5 C after |
| --- | --- | --- |
| On/off (+/-0.5 C) | -1.65 C | 3.4 min |
| P (kp=30) | -3.52 C | never |
| PI (kp=30, ki=0.04) | -1.96 C | 4.5 min |
| PID (kp=30, ki=0.04, kd=300) | -1.96 C | 4.6 min |

## 3. Robustness: PI gains on baths that differ from my estimates

24 variations: heat loss x0.5 / x1 / x2, heat capacity x0.7 / x1 / x1.3, dead time 15 / 30 / 60 / 120 s (cases where the heater can't reach 40 C are skipped).

- Settled within +/-0.5 C in **24 of 24** cases
- Worst overshoot: **0.30 C** (heat loss x0.5, capacity x1.3, dead time 15 s)
- Slowest settling: **48 min** (heat loss x1.0, capacity x1.3, dead time 120 s)

| Heat loss | Capacity | Dead time | Overshoot | Settling |
| --- | --- | --- | --- | --- |
| x0.5 | x0.7 | 15 s | 0.04 C | 23 min |
| x0.5 | x0.7 | 30 s | 0.03 C | 23 min |
| x0.5 | x0.7 | 60 s | 0.00 C | 23 min |
| x0.5 | x0.7 | 120 s | 0.05 C | 23 min |
| x0.5 | x1.0 | 15 s | 0.18 C | 31 min |
| x0.5 | x1.0 | 30 s | 0.17 C | 31 min |
| x0.5 | x1.0 | 60 s | 0.15 C | 31 min |
| x0.5 | x1.0 | 120 s | 0.14 C | 31 min |
| x0.5 | x1.3 | 15 s | 0.30 C | 39 min |
| x0.5 | x1.3 | 30 s | 0.29 C | 39 min |
| x0.5 | x1.3 | 60 s | 0.29 C | 39 min |
| x0.5 | x1.3 | 120 s | 0.29 C | 39 min |
| x1.0 | x0.7 | 15 s | 0.00 C | 31 min |
| x1.0 | x0.7 | 30 s | 0.00 C | 31 min |
| x1.0 | x0.7 | 60 s | 0.00 C | 32 min |
| x1.0 | x0.7 | 120 s | 0.00 C | 32 min |
| x1.0 | x1.0 | 15 s | 0.03 C | 39 min |
| x1.0 | x1.0 | 30 s | 0.03 C | 39 min |
| x1.0 | x1.0 | 60 s | 0.00 C | 39 min |
| x1.0 | x1.0 | 120 s | 0.00 C | 39 min |
| x1.0 | x1.3 | 15 s | 0.10 C | 47 min |
| x1.0 | x1.3 | 30 s | 0.10 C | 47 min |
| x1.0 | x1.3 | 60 s | 0.09 C | 47 min |
| x1.0 | x1.3 | 120 s | 0.04 C | 48 min |

## 4. Setpoint range (PI)

| Setpoint | Overshoot | Settling | Steady heater power |
| --- | --- | --- | --- |
| 35 C | 0.04 C | 26 min | 36 % |
| 40 C | 0.03 C | 39 min | 49 % |
| 45 C | 0.00 C | 54 min | 62 % |

_All numbers are simulated on an estimated model. Re-run after the real step test (`python fit_model.py` then `python sim_study.py`) to update them._
