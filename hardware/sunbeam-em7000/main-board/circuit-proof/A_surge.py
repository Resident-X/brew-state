#!/usr/bin/env python3
"""Surge at RV101 (Littelfuse TMOV14RP300E): the voltage it holds, what reaches the parts behind it, and its own cut-off.

Run: python3 -I A_surge.py > A_surge.out      (exit 0 when no check fails)

Sources: Littelfuse TMOV/iTMOV series sheet revised 10/01/19 (C1527424): 300 VAC, 385 VDC to 85 degC ambient, 423 to 517 V at 1 mA, 775 V at 50 A (8/20 us),
6000 A once and 4500 A twice (8/20 us), 125 J (2 ms); maximum clamping curve (page 3, read from the drawing's own vector lines); Figure 1, typical time
to open. The curve of the 300 V part reads 787 V at 50 A where the table says 775 V, so every point is scaled by 775 / 787.
Generator: IEC 61000-4-5 combination wave, 2 ohm (circuit-proof.md F4). Parts behind: circuit-proof.md F4.
"""
import math
import sys

fails = []


def check(name, ok, text):
    print(("PASS  " if ok else "FAIL  ") + name + ": " + text)
    if not ok:
        fails.append(name)


CURVE = [(1.1e-3, 510), (1, 629), (10, 708), (50, 787), (100, 829), (200, 879), (566, 976), (1000, 1044), (3000, 1229)]
SCALE = 775.0 / 787.0
ALT = [(1.1e-3, 559), (1, 685), (10, 775), (50, 867), (100, 916), (200, 972), (566, 1083), (1000, 1163), (3000, 1381)]   # 320 V part, 840 V at 50 A


def clamp(i, curve, scale):
    pts = [(math.log(a), math.log(v * scale)) for a, v in curve]
    x = math.log(i)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            break
    return math.exp(y0 + (y1 - y0) * (x - x0) / (x1 - x0))


def meet(v_open, curve=CURVE, scale=SCALE, z=2.0):
    lo, hi = 1e-2, 3000.0
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if clamp(mid, curve, scale) + z * mid < v_open else (lo, mid)
    return lo, clamp(lo, curve, scale)


CREST = 253 * math.sqrt(2)
VBR, VC, I_VC, HOT = 494.0, 648.0, 2.3, 1.06      # SMCJ400CA D701, D711: as b_supply_protection.py (6)
I_COIL, V_COIL = 0.45, 887.0                       # current through the pump coil's stray capacitance taken there, at the clamp voltage it was taken at
R_GATE = 554.0                                     # gate string at its least (D_margins.py section 2)


def node(i):
    return (VBR + (VC - VBR) * i / I_VC) * HOT


print("== 1. the clamp: largest voltage across RV101")
worst = 0.0
cases = []
for name, v in (("1 kV surge alone", 1000.0), ("2 kV surge alone", 2000.0), ("1 kV on the 358 V crest of the mains", 1000.0 + CREST), ("2 kV on the 358 V crest", 2000.0 + CREST)):
    i, u = meet(v)
    ia, ua = meet(v, ALT, 840.0 / 867.0)
    cases.append((name, i, u))
    worst = max(worst, u)
    print("  %-38s: %4.0f A into RV101, %4.0f V; energy at most %.1f J (V x I x 20 us); 6000 A rating is %.0f times the current; the alternate TMOV14RP320E holds %.0f V" % (name, i, u, u * i * 20e-6, 6000 / i, ua))
check("surge current and energy", max(i for _, i, _ in cases) < 4500 and max(i * u * 20e-6 for _, i, u in cases) < 125, "at most %.0f A against 4500 A (twice) and %.0f J against 125 J (2 ms pulse)" % (
    max(i for _, i, _ in cases), max(i * u * 20e-6 for _, i, u in cases)))
check("continuous", 300 > 253 and 385 > CREST and 423 > CREST, "300 VAC against 253 V (x%.2f), 385 VDC and 423 V at 1 mA against the %.0f V crest (x%.2f, x%.2f); full rating to 85 degC ambient against 70 degC" % (300 / 253, CREST, 385 / CREST, 423 / CREST))

print("== 2. the pump switches: node of T701 and U701 (T711 and U711), behind the pump coil, with D701 (D711) across it")
for name, _, u in cases:
    i = I_COIL * u / V_COIL
    print("  %-38s: %.0f V at the coil's line end drives %.2f A through its stray capacitance; node %.0f V (interpolated, hot): opto-triac 600 V x%.2f, triac 800 V x%.2f" % (name, u, i, node(i), 600 / node(i), 800 / node(i)))
i_600 = (600 / HOT - VBR) * I_VC / (VC - VBR)
check("node under the opto-triacs' 600 V", node(I_COIL * worst / V_COIL) < 600, "worst %.0f V; the node reaches 600 V only at %.2f A, %.1f times the current taken" % (node(I_COIL * worst / V_COIL), i_600, i_600 / (I_COIL * worst / V_COIL)))
print("  without the coil between (a coil shorted turn to turn), the node would follow RV101: over the opto-triac's 600 V by %.0f to %.0f V and over the triac's 800 V by %.0f to %.0f V; the opto-triac then turns on, held to %.2f to %.2f A by the gate string" % (
    cases[0][2] - 600, worst - 600, cases[0][2] - 800, worst - 800, cases[0][2] / R_GATE, worst / R_GATE))

print("== 3. the other parts across the mains, at %.0f V" % worst)
check("divider R601 to R603", worst / 3 < 400, "%.0f V each against the 400 V overload figure (5 s); over the 200 V working figure for the microseconds of the surge" % (worst / 3))
check("zero-crossing pair R630, R631", worst / 2 < 500, "%.0f V each against the 500 V overload figure (5 s)" % (worst / 2))
check("K201 open contact", 1000 * math.sqrt(2) > worst, "1000 VAC, %.0f V peak, x%.2f" % (1000 * math.sqrt(2), 1000 * math.sqrt(2) / worst))
for name, v in (("U701 U711 insulation, 6000 V peak", 6000), ("K201 coil to contact, 10 kV", 10000), ("U601 insulation, 7700 V peak", 7700), ("U301, 2 kV line to neutral immunity", 2000)):
    print("  %-38s: %.1f to %.1f times the clamp" % (name, v / worst, v / cases[0][2]))

print("== 4. a worn RV101 that draws a steady current")
print("  F101 carries about 17.5 A for 15 minutes at 70 degC (SETfuse curve, x0.92), so it does not open on any current below that; K201 stands after RV101 and cannot disconnect it")
for amp, sec in ((0.125, 800), (0.5, 48), (2.5, 32), (5.0, 30)):
    print("  %.3f A: %4.0f W at 253 V; the part's own cut-off opens in about %d s, typical" % (amp, amp * 253, sec))
print("  no figure from the maker below 0.125 A, above 5 A, for the cut-off's breaking capacity, or as a maximum")
print("  after the cut-off opens the machine runs on with no surge clamp and nothing shows it: C101 (100 nF) hides the part's 0.4 nF from a meter")

print("\nSUMMARY: %d failing %s" % (len(fails), fails))
sys.exit(1 if fails else 0)
