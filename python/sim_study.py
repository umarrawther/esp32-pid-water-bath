"""
sim_study.py - full simulation study of the water bath, run before the hardware tests.

Uses the virtual bath in simulate.py (which copies the firmware: 1 s samples, 2 s PWM window,
0.0625 C probe steps, same PID code) and answers four questions:

  1. Controller comparison: how do on/off, P, PI and PID compare at a 40 C setpoint?
  2. Disturbance: how fast does each recover when cold water drops the bath 2 C?
  3. Robustness: do the PI gains still work if the real bath differs from my estimates
     (heat loss x0.5-x2, heat capacity +/-30%, dead time 15-120 s)?
  4. Setpoint range: does it work at 35, 40 and 45 C?

Results go to docs/sim/ (results.md + plots). Plant values come from data/model.json if it
exists (after a real step test), otherwise from estimates - so rerun this after the step test.

Usage:  python sim_study.py
"""
import copy
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import simulate as sim

OUT = Path(__file__).resolve().parent.parent / "docs" / "sim"
SP = 40.0
MINUTES = 150
DISTURB_S = 100 * 60          # cold water added at 100 min
KP, KI = 30.0, 0.04           # current firmware gains


def fmt_settle(m):
    return "never" if np.isnan(m["settle_min"]) else f"{m['settle_min']:.0f} min"


def recovery(t, T, sp, at):
    after = t > at + 1
    dip = T[after].min() - sp
    back = np.where(after & (T >= sp - 0.5))[0]
    rec = (t[back[0]] - at) / 60 if len(back) else float("nan")
    return dip, rec


def with_changes(plant, hA=1.0, C=1.0, theta=None):
    p = copy.deepcopy(plant)
    p["hA"] *= hA
    p["C_w"] *= C
    if theta is not None:
        p["theta"] = theta
        p["k"] = p["C_h"] / theta
    return p


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plant = sim.load_plant()
    lines = ["# Simulation study", "",
             f"Plant: {plant['source']}  ",
             f"C = {plant['C_w']:.0f} J/C, hA = {plant['hA']:.2f} W/C, dead time ~{plant['theta']:.0f} s, "
             f"heater {plant['P']:.0f} W, room {plant['T_room']:.0f} C, "
             f"time constant {plant['C_w']/plant['hA']/60:.0f} min", "",
             "Loop timing (same as firmware): 1 s sampling, 2 s slow-PWM window, logging at 1 Hz, "
             "0.0625 C probe resolution.", ""]

    # ---- pick kd: does derivative help? ----
    kd_rows = []
    for kd in [0, 100, 300, 1000, 3000]:
        t, T, _ = sim.run(plant, "pid", SP, (KP, KI, kd), MINUTES)
        kd_rows.append((kd, sim.metrics(t, T, SP)))
    ok = [r for r in kd_rows if not np.isnan(r[1]["settle_min"])]
    best_kd = min(ok, key=lambda r: r[1]["overshoot"] + r[1]["settle_min"] / 100)[0]

    # ---- 1 + 2. controller comparison with disturbance ----
    ctrls = [("On/off (+/-0.5 C)", "onoff", (0, 0, 0)),
             (f"P (kp={KP:g})", "pid", (KP, 0, 0)),
             (f"PI (kp={KP:g}, ki={KI:g})", "pid", (KP, KI, 0)),
             (f"PID (kp={KP:g}, ki={KI:g}, kd={best_kd:g})", "pid", (KP, KI, best_kd))]
    res = []
    for label, kind, g in ctrls:
        t, T, P = sim.run(plant, kind, SP, g, MINUTES, disturb=DISTURB_S)
        m = sim.metrics(t, T, SP, end=DISTURB_S)
        dip, rec = recovery(t, T, SP, DISTURB_S)
        res.append((label, t, T, P, m, dip, rec))

    lines += ["## 1. Controller comparison (setpoint 40 C, starting at room temperature)", "",
              "| Controller | Overshoot | Settling (+/-0.5 C) | Steady-state swing | Steady-state offset |",
              "| --- | --- | --- | --- | --- |"]
    for label, t, T, P, m, dip, rec in res:
        lines.append(f"| {label} | {m['overshoot']:.2f} C | {fmt_settle(m)} | {m['band']:.2f} C | {m['sse']:.2f} C |")
    lines += ["", "Settling = time until the water stays within 0.5 C of the setpoint. "
              "Swing and offset are measured over the 20 min before the disturbance.", ""]

    lines += ["Does derivative (D) help? Same kp and ki, different kd:", "",
              "| kd | Overshoot | Settling |", "| --- | --- | --- |"]
    for kd, m in kd_rows:
        lines.append(f"| {kd} | {m['overshoot']:.2f} C | {fmt_settle(m)} |")
    lines.append("")

    lines += ["## 2. Disturbance: cold water drops the bath 2 C at 100 min", "",
              "| Controller | Lowest point | Back within 0.5 C after |", "| --- | --- | --- |"]
    for label, t, T, P, m, dip, rec in res:
        r = "never" if np.isnan(rec) else f"{rec:.1f} min"
        lines.append(f"| {label} | {dip:+.2f} C | {r} |")
    lines.append("")

    fig, (a1, a2) = plt.subplots(2, 1, sharex=True, figsize=(10, 6.5), gridspec_kw={"height_ratios": [3, 1]})
    for label, t, T, P, *_ in res:
        a1.plot(t / 60, T, lw=1.3, label=label)
        a2.plot(t / 60, P, lw=0.7)
    a1.axhline(SP, color="k", ls="--", lw=1)
    a1.axvline(DISTURB_S / 60, color="grey", ls=":", lw=1)
    a1.text(DISTURB_S / 60 + 1, SP - 1.6, "cold water\nadded", fontsize=8, color="grey")
    a1.set_ylabel("Water temperature (C)"); a1.legend(fontsize=8); a1.grid(alpha=0.3)
    a1.set_ylim(SP - 6, SP + 2)
    a2.set_ylabel("Heater (%)"); a2.set_xlabel("Time (min)"); a2.grid(alpha=0.3)
    fig.suptitle("Simulated bath: on/off vs P vs PI vs PID (setpoint 40 C)")
    fig.tight_layout(); fig.savefig(OUT / "controller_comparison.png", dpi=150); plt.close(fig)

    # ---- 3. robustness ----
    rob = []
    for hA in [0.5, 1.0, 2.0]:
        for C in [0.7, 1.0, 1.3]:
            for th in [15, 30, 60, 120]:
                p = with_changes(plant, hA, C, th)
                if p["T_room"] + p["P"] / p["hA"] < SP + 2:
                    continue        # heater physically can't reach the setpoint with this much loss
                t, T, _ = sim.run(p, "pid", SP, (KP, KI, 0), 200)
                rob.append((hA, C, th, sim.metrics(t, T, SP)))
    settled = [r for r in rob if not np.isnan(r[3]["settle_min"])]
    worst_os = max(rob, key=lambda r: r[3]["overshoot"])
    worst_settle = max(settled, key=lambda r: r[3]["settle_min"]) if settled else None
    lines += ["## 3. Robustness: PI gains on baths that differ from my estimates", "",
              f"{len(rob)} variations: heat loss x0.5 / x1 / x2, heat capacity x0.7 / x1 / x1.3, "
              "dead time 15 / 30 / 60 / 120 s (cases where the heater can't reach 40 C are skipped).", "",
              f"- Settled within +/-0.5 C in **{len(settled)} of {len(rob)}** cases",
              f"- Worst overshoot: **{worst_os[3]['overshoot']:.2f} C** (heat loss x{worst_os[0]}, "
              f"capacity x{worst_os[1]}, dead time {worst_os[2]} s)"]
    if worst_settle:
        lines.append(f"- Slowest settling: **{worst_settle[3]['settle_min']:.0f} min** (heat loss x{worst_settle[0]}, "
                     f"capacity x{worst_settle[1]}, dead time {worst_settle[2]} s)")
    lines += ["", "| Heat loss | Capacity | Dead time | Overshoot | Settling |", "| --- | --- | --- | --- | --- |"]
    for hA, C, th, m in rob:
        lines.append(f"| x{hA} | x{C} | {th} s | {m['overshoot']:.2f} C | {fmt_settle(m)} |")
    lines.append("")

    fig, ax = plt.subplots(figsize=(8, 4.5))
    for th, mk in zip([15, 30, 60, 120], "osD^"):
        pts = [r for r in rob if r[2] == th]
        ax.scatter([r[3]["settle_min"] for r in pts], [r[3]["overshoot"] for r in pts], marker=mk, label=f"dead time {th} s")
    ax.axhline(0.5, color="r", ls="--", lw=1, label="0.5 C")
    ax.set_xlabel("Settling time (min)"); ax.set_ylabel("Overshoot (C)"); ax.grid(alpha=0.3); ax.legend(fontsize=8)
    ax.set_title(f"Robustness of PI gains (kp={KP:g}, ki={KI:g}) across {len(rob)} bath variations")
    fig.tight_layout(); fig.savefig(OUT / "robustness.png", dpi=150); plt.close(fig)

    # ---- 4. setpoint range ----
    lines += ["## 4. Setpoint range (PI)", "", "| Setpoint | Overshoot | Settling | Steady heater power |",
              "| --- | --- | --- | --- |"]
    for sp in [35.0, 40.0, 45.0]:
        t, T, P = sim.run(plant, "pid", sp, (KP, KI, 0), 200)
        m = sim.metrics(t, T, sp)
        lines.append(f"| {sp:.0f} C | {m['overshoot']:.2f} C | {fmt_settle(m)} | {P[t >= t[-1] - 1200].mean():.0f} % |")
    lines += ["", "_All numbers are simulated on an estimated model. Re-run after the real step test "
              "(`python fit_model.py` then `python sim_study.py`) to update them._", ""]

    (OUT / "results.md").write_text("\n".join(lines))
    print("\n".join(lines))
    print(f"Saved docs/sim/results.md, controller_comparison.png, robustness.png")


if __name__ == "__main__":
    main()
