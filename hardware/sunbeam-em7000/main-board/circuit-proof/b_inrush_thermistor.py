#!/usr/bin/env python3
"""Inrush thermistor RT301 (fitted; JP303 open) in the logic supply module's mains feed: cold and warm start, a short inside the module, running
temperature, and the heat it gives F301 and RV101.

Run: python3 -I b_inrush_thermistor.py > b_inrush_thermistor.log      (exit 0 when no check fails)

Sources: Ruilon NTC series sheet A6, 2023-10-16 (C3790, NTC10D-9): 10 ohm at 25 degC, B 2700 K, 2 A steady, 0.46 ohm at 2 A, about 11 mW/K, about 35 s,
150 uF at 240 V, -40 to 150 degC. The sheet's order code gives 20 % tolerance, taken here. Mean Well IRM-20-SPEC 2025-11-21: 0.4 A typical at 230 Vac and 20 W; 40 A typical cold
start at 230 Vac, no maximum. Hongda 40T (C48392807): 1000 A at 250 VAC, 200 % within 60 s, -40 to 125 degC. Littelfuse TMOV sheet: -55 to 85 degC ambient.
Places from main-board.kicad_pcb: RT301 body x 24.05 to 29.05 mm; RV101 body to x 20.25 mm; F301 body to x 13.5 mm.
"""
import math
import sys

fails = []


def check(name, ok, text):
    print(("PASS  " if ok else "FAIL  ") + name + ": " + text)
    if not ok:
        fails.append(name)


AIR, V, CREST = 70.0, 253.0, 253.0 * math.sqrt(2)
R25, B, LOW, DISS = 10.0, 2700.0, 0.8, 11e-3
R_SRC = 230 * math.sqrt(2) / 40.0


def r(t):
    return R25 * math.exp(B * (1 / (t + 273.15) - 1 / 298.15))


def running(i):
    lo, hi = AIR, 300.0
    for _ in range(80):
        t = (lo + hi) / 2
        lo, hi = (t, hi) if AIR + i * i * r(t) / DISS > t else (lo, t)
    return lo


I_FULL = 0.4 * 230 / 216
P_REAL = 5.0 * 1.08 / 0.79                       # W in at the rail budget's 1.08 A on +5V, 79 % efficiency
I_REAL = I_FULL * P_REAL / (20 / 0.79)
t_run, t_real = running(I_FULL), running(I_REAL)
print("== 1. running")
print("  module at full load, 20 W at 216 V: %.3f A; RT301 at %.0f degC, %.2f ohm, %.2f W" % (I_FULL, t_run, r(t_run), I_FULL ** 2 * r(t_run)))
print("  this board's 5 V load, 1.08 A: about %.2f A; RT301 at %.0f degC, %.1f ohm, %.2f W" % (I_REAL, t_real, r(t_real), I_REAL ** 2 * r(t_real)))
check("thermistor rating at full load", I_FULL < 2 and t_run < 150, "%.2f A against 2 A, %.0f degC against 150 degC" % (I_FULL, t_run))

print("== 2. inrush at the 358 V crest, the module's own path taken as %.1f ohm (its 40 A typical at 230 Vac)" % R_SRC)
print("  no thermistor: %.1f A" % (CREST / R_SRC))
starts = (("cold, 25 degC", r(25)), ("cold, 20 % low", r(25) * LOW), ("at 70 degC air", r(70)), ("at once after a full-load run", r(t_run)), ("the same, 20 % low", r(t_run) * LOW))
for name, ohm in starts:
    print("  %-30s: %.2f ohm, peak %.1f A" % (name, ohm, CREST / (R_SRC + ohm)))
for c in (33, 47, 100):
    print("  I2t with %3d uF in the module (its value is not published): none %.2f, cold %.2f, 70 degC %.2f, after a run %.2f A2s" % (
        c, *(CREST ** 2 * c * 1e-6 / (2 * (R_SRC + x)) for x in (0, r(25), r(70), r(t_run)))))
print("  F301's melting energy: its curve reads 2.7 A2s at 10 A; its table's Chinese text (10 ms at 1000 %) gives 1.0 A2s and the English text beside it (1 ms) 0.1 A2s; bring-up reads the charge pulse")
i_worst = CREST ** 2 * 47e-6 / (2 * (R_SRC + r(t_run)))
check("inrush against F301", i_worst < 1.0, "%.2f A2s at 47 uF straight after a run, against 1.0 A2s (x%.1f); F301's peak-current rating is its 1000 A breaking capacity" % (i_worst, 1.0 / i_worst))
print("  the thermistor's own inrush rating is a capacitance, 150 uF at 240 V; the module's is not published (22 to 47 uF is usual at 20 W), so the bring-up reading of the charge pulse settles it")

print("== 3. a short inside the module, RT301 alone limiting (peak, 358 V)")
short = [("cold, 25 degC", r(25)), ("70 degC", r(70)), ("running temperature %.0f degC" % t_run, r(t_run)), ("the same, 20 % low", r(t_run) * LOW)]
for name, ohm in short:
    print("  %-30s: %.2f ohm, %.0f A" % (name, ohm, CREST / ohm))
check("F301 breaks it", CREST / short[-1][1] < 1000, "%.0f A at most against 1000 A (x%.1f)" % (CREST / short[-1][1], 1000 * short[-1][1] / CREST))
RHO = 0.0202                                       # ohm mm2 / m, copper near 55 degC
for metres in (9, 3):
    loop = V / 6000 + 2 * metres * RHO / 2.5 + 2 * 1.5 * RHO / 1.0
    print("  without RT301, outlet %d m from a 6 kA switchboard (2.5 mm2 cable, 1.5 m of 1.0 mm2 cord, assumed): %.0f A rms" % (metres, V / loop))
print("  a short on LINE_BR between F301 and RT301 is not limited by RT301; that net is bare copper on this board")

print("== 4. heat given to its neighbours at full load (estimate)")
P = I_FULL ** 2 * r(t_run)


def k0(x):
    n, s = 4000, 0.0
    for j in range(n):
        u = 12.0 * (j + 0.5) / n
        s += math.exp(-x * math.cosh(u)) * 12.0 / n if x * math.cosh(u) < 700 else 0.0
    return s


def board(p, d):                                   # a point of heat in a sheet cooled on both faces at 10 W/m2K: worst over bare laminate to 1 oz copper all over
    worst = 0.0
    for kt in (0.0005, 0.001, 0.002, 0.004, 0.008, 0.0145):
        worst = max(worst, p / (2 * math.pi * kt) * k0(d / math.sqrt(kt / 20.0)))
    return worst


rise = t_run - AIR
FILM = 5.0                                         # mm, still-air layer round an 11 mm body (0.03 W/mK over 6 W/m2K)
for name, gap, pads, area, limit in (("RV101", 3.8, 11.3, 6.0e-4, 85.0), ("F301", 10.5, 14.2, 1.3e-4, 125.0)):
    by_board = board(P / 2, pads * 1e-3)
    by_air = rise * max(0.0, 1 - gap / FILM)
    seen = min(1.0, (11.0 / 2) ** 2 / ((11.0 / 2) ** 2 + gap ** 2))
    radiated = 7.5 * math.pi / 4 * 0.011 ** 2 * rise * seen
    by_rad = min(radiated / (12 * area), rise)
    total = by_board + by_air + by_rad
    print("  %-5s %.1f mm from the body, pads %.1f mm apart: through the board (half the heat) %.1f K, through the air %.1f K, radiated %.1f K" % (name, gap, pads, by_board, by_air, by_rad))
    check("%s in RT301's heat" % name, AIR + total < limit, "%.0f degC against %.0f degC with the module at its full 20 W; %.0f degC at this board's own load" % (AIR + total, limit, AIR + total * (t_real - AIR) / rise))
print("  not in these figures: each part's own loss and the warmth of the load-current copper (bring-up row M18)")

print("\nSUMMARY: %d failing %s" % (len(fails), fails))
sys.exit(1 if fails else 0)
