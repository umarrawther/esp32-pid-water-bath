"""
simulate.py - virtual water bath for testing controllers before using the real heater.

It copies the firmware: 1 s samples, 2 s slow-PWM window, on/off with +/-0.5 C hysteresis,
and the same PID (derivative on measurement, filtered, anti-windup). The probe is modelled
with a few seconds of lag and 0.0625 C steps, like the real DS18B20.

Plant: a heater node (pad + pot base) feeding the water, so heat arrives with a delay:
    C_h dT_h/dt = P*u - k (T_h - T_w)
    C_w dT_w/dt = k (T_h - T_w) - hA (T_w - T_room)
If data/model.json exists (from fit_model.py), its C, hA and dead time are used.

Usage:
    python simulate.py                            on/off vs PID at 40 C with the firmware's gains
    python simulate.py --sp 38 --kp 15 --ki 0.008 --kd 0
    python simulate.py --disturb 3600             also drop the water 2 C at t = 3600 s (cold water added)
    python simulate.py --tune                     search for good kp / ki and print the best ones
    add --show to open the plot window
"""
import argparse
import json
from pathlib import Path

import numpy as np
import matplotlib

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DT = 0.2            # simulation step, s
SAMPLE = 1.0        # controller update, s (SAMPLE_MS)
WINDOW = 2.0        # slow PWM window, s (WINDOW_MS)
HYST = 0.5          # on/off hysteresis, C
D_FILTER = 0.2      # same derivative filter as the firmware


def load_plant():
    plant = {"P": 31.0, "C_w": 2300.0, "hA": 0.8, "theta": 30.0, "C_h": 150.0,
             "T_room": 21.0, "tau_sensor": 5.0, "source": "estimates (no model.json yet)"}
    f = DATA_DIR / "model.json"
    if f.exists():
        m = json.loads(f.read_text())
        plant.update(P=m["P_W"], C_w=m["C_J_per_C"], hA=m["hA_W_per_C"],
                     theta=max(m["theta_s"], 5.0), T_room=m["T_room_C"],
                     source=f"data/model.json (from {m['source_run']})")
    plant["k"] = plant["C_h"] / plant["theta"]     # heater-to-water coupling that gives that delay
    return plant


def run(plant, controller, sp, gains=(30, 0.04, 0), minutes=150, disturb=None):
    kp, ki, kd = gains
    n = int(minutes * 60 / DT)
    Tw = Th = Ts = plant["T_room"]
    reading = prev = Ts
    integral = dfilt = 0.0
    power = 0.0
    t_log, T_log, P_log = [], [], []
    for i in range(n):
        t = i * DT
        # controller, once per second
        if i % int(SAMPLE / DT) == 0:
            reading = round(Ts / 0.0625) * 0.0625          # probe resolution
            if controller == "onoff":
                if reading < sp - HYST:
                    power = 100.0
                elif reading > sp + HYST:
                    power = 0.0
            else:
                e = sp - reading
                p = kp * e
                rate = (reading - prev) / SAMPLE
                dfilt += D_FILTER * (rate - dfilt)
                d = -kd * dfilt
                prev = reading
                trial = integral + ki * e * SAMPLE
                raw = p + trial + d
                if not ((raw > 100 and e > 0) or (raw < 0 and e < 0)):
                    integral = min(max(trial, 0.0), 100.0)
                power = min(max(p + integral + d, 0.0), 100.0)
            t_log.append(t); T_log.append(Tw); P_log.append(power)
        # slow PWM: fraction of this step that falls inside the window's on-time
        # (the real ESP32 checks thousands of times a second, so it delivers the exact %)
        phase = t % WINDOW
        on_time = power / 100.0 * WINDOW
        u = min(max((on_time - phase) / DT, 0.0), 1.0)
        # plant
        q = plant["k"] * (Th - Tw)
        Th += DT * (plant["P"] * u - q) / plant["C_h"]
        Tw += DT * (q - plant["hA"] * (Tw - plant["T_room"])) / plant["C_w"]
        Ts += DT * (Tw - Ts) / plant["tau_sensor"]
        if disturb is not None and abs(t - disturb) < DT / 2:
            Tw -= 2.0                                     # pour in some cold water
    return np.array(t_log), np.array(T_log), np.array(P_log)


def metrics(t, T, sp, start=0.0, end=None):
    """Overshoot, settling time (stays within +/-0.5 C) and steady-state band."""
    m = (t >= start) & (t < (end if end is not None else np.inf))
    t, T = t[m], T[m]
    overshoot = max(0.0, T.max() - sp)
    outside = np.where(np.abs(T - sp) > 0.5)[0]
    if len(outside) == 0:
        settle = 0.0
    elif outside[-1] == len(T) - 1:
        settle = float("nan")                            # never settles
    else:
        settle = t[outside[-1] + 1] - start
        if t[-1] - t[outside[-1] + 1] < 10 * 60:
            settle = float("nan")                        # only just entered the band - not settled
    last = T[t >= t[-1] - 20 * 60]                       # final 20 min
    return {"overshoot": overshoot, "settle_min": settle / 60,
            "band": last.max() - last.min(), "sse": abs(last.mean() - sp)}


def tune(plant, sp, minutes):
    """Grid search: fastest settling with < 0.3 C overshoot."""
    best = None
    for kp in [5, 10, 15, 20, 30, 40, 60]:
        for ki in [0.002, 0.005, 0.01, 0.02, 0.04]:
            t, T, _ = run(plant, "pid", sp, (kp, ki, 0), minutes)
            m = metrics(t, T, sp)
            if np.isnan(m["settle_min"]) or m["overshoot"] > 0.3:
                continue
            score = m["settle_min"] + 10 * m["band"]
            if best is None or score < best[0]:
                best = (score, kp, ki, m)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sp", type=float, default=40.0)
    ap.add_argument("--kp", type=float, default=30.0)
    ap.add_argument("--ki", type=float, default=0.04)
    ap.add_argument("--kd", type=float, default=0.0)
    ap.add_argument("--minutes", type=float, default=150)
    ap.add_argument("--disturb", type=float, help="time (s) to drop the water 2 C")
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()

    if not a.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plant = load_plant()
    print(f"Plant: {plant['source']}")
    print(f"  C = {plant['C_w']:.0f} J/C, hA = {plant['hA']:.2f} W/C, dead time ~{plant['theta']:.0f} s, "
          f"tau = {plant['C_w']/plant['hA']/60:.0f} min, max temp ~{plant['T_room'] + plant['P']/plant['hA']:.0f} C")

    gains = (a.kp, a.ki, a.kd)
    if a.tune:
        print("Tuning (this takes a minute)...")
        best = tune(plant, a.sp, a.minutes)
        if best is None:
            print("  No gains met the targets - try a lower setpoint or longer --minutes")
        else:
            _, kp, ki, m = best
            gains = (kp, ki, 0.0)
            print(f"  Best: kp = {kp}, ki = {ki}  ->  settles in {m['settle_min']:.0f} min, "
                  f"overshoot {m['overshoot']:.2f} C")
            print(f"  On the ESP32 type:  GAINS {kp} {ki} 0")

    results = {}
    for name in ["onoff", "pid"]:
        t, T, P = run(plant, name, a.sp, gains, a.minutes, a.disturb)
        results[name] = (t, T, P, metrics(t, T, a.sp, end=a.disturb))

    print(f"\nSetpoint {a.sp} C, PID gains kp={gains[0]} ki={gains[1]} kd={gains[2]}")
    print(f"{'':8}{'overshoot':>11}{'settle':>10}{'band':>9}{'offset':>9}")
    for name, (_, _, _, m) in results.items():
        settle = "never" if np.isnan(m["settle_min"]) else f"{m['settle_min']:.0f} min"
        print(f"{name:8}{m['overshoot']:>9.2f} C{settle:>10}{m['band']:>7.2f} C{m['sse']:>7.2f} C")
    if a.disturb is not None:
        print(f"\nCold-water disturbance at {a.disturb/60:.0f} min (water drops 2 C):")
        for name, (t, T, _, _) in results.items():
            after = t > a.disturb + 1
            dip = T[after].min() - a.sp
            back = np.where(after & (T >= a.sp - 0.5))[0]
            rec = f"{(t[back[0]] - a.disturb)/60:.1f} min" if len(back) else "never"
            print(f"  {name:6} dips to {dip:+.2f} C, back within 0.5 C in {rec}")

    fig, (ax1, ax2) = plt.subplots(2, 1, sharex=True, figsize=(9, 6),
                                   gridspec_kw={"height_ratios": [3, 1]})
    for name, (t, T, P, _) in results.items():
        ax1.plot(t / 60, T, label="on/off" if name == "onoff" else f"PID {gains}")
        ax2.plot(t / 60, P, lw=0.8)
    ax1.axhline(a.sp, color="k", ls="--", lw=1, label="setpoint")
    ax1.set_ylabel("Water temperature (C)")
    ax1.legend()
    ax1.grid(alpha=0.3)
    ax2.set_ylabel("Heater (%)")
    ax2.set_xlabel("Time (min)")
    ax2.grid(alpha=0.3)
    fig.suptitle("Simulated bath: on/off vs PID")
    fig.tight_layout()
    out = DATA_DIR / "simulation.png"
    fig.savefig(out, dpi=150)
    print(f"\nSaved data/simulation.png")
    if a.show:
        plt.show()


if __name__ == "__main__":
    main()
