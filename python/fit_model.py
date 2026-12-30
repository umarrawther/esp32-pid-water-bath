"""
fit_model.py - fit the energy-balance model to a logged step test.

Model (water + pot treated as one lump, heater with a short dead time):

    C dT/dt = P * u(t - theta) - hA * (T - T_room)

    C      heat capacity of water + pot     [J/C]
    hA     heat-loss coefficient            [W/C]
    theta  dead time (pad + pot warming up) [s]
    u      heater on-fraction, 0..1

Results: tau = C / hA (time constant) and P / hA (max temperature rise above room).

Usage:
    python fit_model.py                      newest run in data/, heater from the power_pct column
    python fit_model.py run_xxx.csv          a specific run
    python fit_model.py run_xxx.csv --on 30 --off 2400
                                             bypass test (no MOSFET): you plugged the heater in at
                                             time_s = 30 and unplugged it at 2400
Options: --power 31 (heater watts)   --room 21.5 (room temp, default = first reading)   --show
Writes data/model.json (used by simulate.py) and a plot next to the run.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import matplotlib
from scipy.optimize import least_squares

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_run(arg):
    if arg:
        path = Path(arg)
        if not path.exists():
            path = DATA_DIR / arg
    else:
        runs = sorted(DATA_DIR.glob("run_*.csv"))
        if not runs:
            raise SystemExit("No run_*.csv files in data/")
        path = runs[-1]
    t, temp, pwr = [], [], []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            try:
                t.append(float(row["time_s"]))
                temp.append(float(row["temp_C"]))
                pwr.append(float(row.get("power_pct") or 0))
            except (ValueError, KeyError):
                continue
    return path, np.array(t), np.array(temp), np.array(pwr)


def simulate(params, t, u, T0, T_room, P):
    """Step the model forward on the logged time points (simple Euler, 1 s steps)."""
    C, hA, theta = params
    T = np.empty_like(t)
    T[0] = T0
    for i in range(1, len(t)):
        dt = t[i] - t[i - 1]
        u_delayed = np.interp(t[i - 1] - theta, t, u, left=0.0)
        T[i] = T[i - 1] + dt * (P * u_delayed - hA * (T[i - 1] - T_room)) / C
    return T


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", nargs="?")
    ap.add_argument("--on", type=float, help="time_s when heater was plugged in (bypass test)")
    ap.add_argument("--off", type=float, help="time_s when heater was unplugged (bypass test)")
    ap.add_argument("--power", type=float, default=31.0, help="heater power in W (default 31)")
    ap.add_argument("--room", type=float, help="room temperature in C (default: first reading)")
    ap.add_argument("--show", action="store_true", help="open the plot window")
    a = ap.parse_args()

    if not a.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    path, t, T, pwr = load_run(a.run)

    # heater input u(t), 0..1  (--on / --off use the time_s values exactly as they appear in the CSV)
    if a.on is not None:
        off = a.off if a.off is not None else np.inf
        u = ((t >= a.on) & (t < off)).astype(float)
    elif pwr.max() > 0:
        u = pwr / 100.0
    else:
        raise SystemExit("power_pct is 0 for the whole run - this looks like a bypass test, "
                         "so give the times with --on and --off")

    t = t - t[0]   # start the clock at 0 for fitting and plotting
    T_room = a.room if a.room is not None else T[0]

    def residuals(p):
        return simulate(p, t, u, T[0], T_room, a.power) - T

    guess = [2500.0, 0.8, 30.0]                    # ~0.5 L water + pot, 0.8 W/C, 30 s
    fit = least_squares(residuals, guess, bounds=([200, 0.05, 0], [20000, 10, 600]))
    C, hA, theta = fit.x
    model_T = simulate(fit.x, t, u, T[0], T_room, a.power)
    rmse = float(np.sqrt(np.mean((model_T - T) ** 2)))

    tau = C / hA
    print(f"Run: {path.name}")
    print(f"  Heat capacity  C     = {C:8.0f} J/C")
    print(f"  Heat loss      hA    = {hA:8.3f} W/C")
    print(f"  Dead time      theta = {theta:8.1f} s")
    print(f"  Time constant  tau   = {tau/60:8.1f} min")
    print(f"  Max rise above room  = {a.power/hA:8.1f} C   (max bath temp ~ {T_room + a.power/hA:.1f} C)")
    print(f"  Fit error (RMSE)     = {rmse:8.3f} C")

    model = {"source_run": path.name, "P_W": a.power, "C_J_per_C": C, "hA_W_per_C": hA,
             "theta_s": theta, "tau_s": tau, "T_room_C": T_room, "rmse_C": rmse}
    (DATA_DIR / "model.json").write_text(json.dumps(model, indent=2))
    print(f"Saved data/model.json")

    fig, (ax1, ax2) = plt.subplots(2, 1, sharex=True, figsize=(9, 6),
                                   gridspec_kw={"height_ratios": [3, 1]})
    ax1.plot(t / 60, T, ".", ms=2, label="measured")
    ax1.plot(t / 60, model_T, "-", lw=2, label=f"model (tau = {tau/60:.0f} min, hA = {hA:.2f} W/C)")
    ax1.set_ylabel("Temperature (C)")
    ax1.legend()
    ax1.grid(alpha=0.3)
    ax2.plot(t / 60, u * 100, color="tab:red")
    ax2.set_ylabel("Heater (%)")
    ax2.set_xlabel("Time (min)")
    ax2.grid(alpha=0.3)
    fig.suptitle(f"Energy-balance model fit - {path.name}")
    fig.tight_layout()
    out = path.with_name(path.stem + "_fit.png")
    fig.savefig(out, dpi=150)
    print(f"Saved plot: {out}")
    if a.show:
        plt.show()


if __name__ == "__main__":
    main()
