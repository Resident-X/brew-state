#!/usr/bin/env python3
"""In-stream probe front end (sheet "In-stream temperature converters"): every probe, wiring and cap setting of one channel, and every
broken, shorted or touched probe lead on the settings that are right.

Run: python3 -I E_pt_combinations.py > E_pt_combinations.log     (a few seconds; exit 0 when nothing fails)
The two channels are identical; the reference designators are channel 1's (channel 2: R645 R648 R650 R653 R654 C645 R691, J626 to J629, U621).

Circuit solved (direct current, nodal equations): BIAS (2.00 V behind 30 ohm, the maker's load regulation of 30 mV/mA) feeds R640 to REFIN- and
ISENSOR; the element cap J621 puts R643 across R640; a switch in the converter joins ISENSOR to FORCE+; FORCE- goes to ground through a
switch that the fault test opens; R649 and R651 (10 Mohm) pull RTDIN+ and RTDIN- to BIAS and R652 pulls FORCE2 to ground; J624 ties FORCE2 to
ground (pins 1-2) or to FORCE+ (pins 2-3); J622 ties FORCE+ to RTDIN+ and J623 ties FORCE- to RTDIN-; the probe is on header J620 pins
1 FORCE+, 2 RTDIN+, 3 RTDIN-, 4 FORCE-. C640 joins RTDIN+ and RTDIN-.

Source of the converter's behaviour and limits: MAX31865, Analog Devices (Maxim) 19-6478 Rev 3 (7/15): absolute maximum ratings (page 2), VBIAS
1.95 to 2.06 V, IOUT 0.2 to 5.75 mA, RTDIN leakage 14 nA to 100 degC, protection switches (page 11), fault detection cycle and its timing
(pages 11 to 14), 3-wire correction (FORCE+ minus RTDIN+, sampled at FORCE2). IEC 751 constants for the platinum elements.
The switches' resistance is not in the maker's sheet: 50 ohm is taken, and 5 and 200 ohm are run on the right settings.
"""
import collections
import math
import sys

A, B = 3.9083e-3, -5.775e-7
R640, R643, R10M = 4220.0, 470.0, 10e6
RREF = {100: R640 * R643 / (R640 + R643), 1000: R640}
C640 = 100e-9
R_CAP, R_LEAD = 0.02, 0.3                 # a jumper cap's contact; one probe lead
T_LOW, T_HIGH = -10.0, 220.0              # the reading thresholds the software sets in the converter (bits D6 and D7)
LIMIT = 2.5                               # degC: a reading further out than this is wrong
TEMPS = (0.0, 25.0, 60.0, 93.0, 130.0, 160.0, 205.0)
LEAK = 14e-9                              # largest input leakage the maker gives, either sign

NODES = ["BIAS", "X", "REFN", "FP", "F2", "RP", "RN", "FN", "P1", "P2", "P3", "P4", "a", "b"]
WIRING = {"2-wire, pins 1 and 4": ((1, "a"), (4, "b")), "2-wire, pins 2 and 3": ((2, "a"), (3, "b")),
          "3-wire, single on 4": ((1, "a"), (2, "a"), (4, "b")), "3-wire, single on 3": ((1, "a"), (2, "a"), (3, "b")),
          "4-wire": ((1, "a"), (2, "a"), (3, "b"), (4, "b"))}
RIGHT = {"2": ("1-2", 1, 1), "3": ("2-3", 0, 1), "4": ("1-2", 0, 0)}   # J624, J622, J623


def element(t, r0):
    return r0 * (1 + A * t + B * t * t)


def slope(t, r0):
    return r0 * (A + 2 * B * t)


def temperature(r, r0):
    x = A * A - 4 * B * (1 - r / r0)
    return (-A + math.sqrt(x)) / (2 * B) if x > 0 else 999.0


def solve(g, i):
    n = len(i)
    for k in range(n):
        p = max(range(k, n), key=lambda r: abs(g[r][k]))
        g[k], g[p], i[k], i[p] = g[p], g[k], i[p], i[k]
        for r in range(k + 1, n):
            f = g[r][k] / g[k][k]
            if f:
                for c in range(k, n):
                    g[r][c] -= f * g[k][c]
                i[r] -= f * i[k]
    for k in range(n - 1, -1, -1):
        i[k] = (i[k] - sum(g[k][c] * i[c] for c in range(k + 1, n))) / g[k][k]
    return i


def network(j624, j622, j623, j621, r0, wiring, t, leak=0.0, rsw=50.0, vbias=2.0, fn_open=False, broken=None, short=None, touch=None,
            v5=5.25, open_pins=(), inject=0.0):
    """Node voltages of one state. `inject` is a current into RTDIN+ and out of RTDIN-, to read the resistance C640 sees."""
    r = [("VB", "BIAS", 30.0), ("BIAS", "REFN", R640), ("BIAS", "X", R643), ("BIAS", "RP", R10M), ("BIAS", "RN", R10M), ("F2", "GND", R10M),
         ("FP", "P1", 0.03), ("RP", "P2", 0.03), ("RN", "P3", 0.03), ("FN", "P4", 0.03), ("a", "b", element(t, r0))]
    if j621:
        r.append(("X", "REFN", R_CAP))
    if "FP" not in open_pins:
        r.append(("REFN", "FP", rsw))
    if not fn_open and "FN" not in open_pins:
        r.append(("FN", "GND", rsw))
    if j624 == "1-2":
        r.append(("F2", "GND", R_CAP))
    if j624 == "2-3":
        r.append(("F2", "FP", R_CAP))
    if j622:
        r.append(("FP", "RP", R_CAP))
    if j623:
        r.append(("RN", "FN", R_CAP))
    r += [("P%d" % pin, end, R_LEAD) for k, (pin, end) in enumerate(wiring) if k != broken]
    if short:
        r.append((short[0], short[1], 0.05))
    if touch:
        r.append((touch[0], "V5" if touch[1] == "5 V" else "GND", 0.05))
    r += [(n, "GND", 1e13) for n in NODES]      # keeps a node with no path solvable; 1e6 times the 10 Mohm resistors
    fixed = {"VB": vbias, "GND": 0.0, "V5": v5}
    ix = {n: k for k, n in enumerate(NODES)}
    g = [[0.0] * len(NODES) for _ in NODES]
    i = [0.0] * len(NODES)
    for x, y, ohm in r:
        for p, q in ((x, y), (y, x)):
            if p in ix:
                g[ix[p]][ix[p]] += 1 / ohm
                if q in ix:
                    g[ix[p]][ix[q]] -= 1 / ohm
                else:
                    i[ix[p]] += fixed[q] / ohm
    i[ix["RP"]] += inject - leak
    i[ix["RN"]] += -inject - leak
    v = dict(zip(NODES, solve(g, i)))
    v["I"] = (vbias - v["BIAS"]) / 30.0
    return v


def difference(v, three):
    return v["RP"] - v["RN"] - ((v["F2"] - v["RP"]) if three else 0.0)


def reading(v, r0, three):
    """The temperature the software works out, knowing which element and wire count it was told."""
    q = difference(v, three) / max(v["BIAS"] - v["REFN"], 1e-9)
    return -273.0 if q <= 0 else 999.0 if q >= 0.99997 else temperature(q * RREF[r0], r0)


def threshold_bits(t):
    return {"D7"} if t >= T_HIGH else {"D6"} if t <= T_LOW else set()


def fault_test(cfg):
    closed, opened, bits = network(**cfg), network(**dict(cfg, fn_open=True)), set()
    if closed["REFN"] > 0.85 * closed["BIAS"]:
        bits.add("D5")
    if opened["REFN"] < 0.85 * opened["BIAS"]:
        bits.add("D4")
    if opened["RN"] < 0.85 * opened["BIAS"]:
        bits.add("D3")
    return bits


def show(t):
    return "low" if t <= -270 else "full" if t >= 998 else "%.0f" % t


failed = []


def combinations(leaks):
    count, rows, peak, current = collections.Counter(), [], {"ref": 0.0, "probe": 0.0, "low": 9.0}, 0.0
    for r0 in (100, 1000):
        for name, wiring in WIRING.items():
            three = name[0] == "3"
            for j621 in (1, 0):
                for j624 in ("off", "1-2", "2-3"):
                    for j622 in (0, 1):
                        for j623 in (0, 1):
                            right = (j624, j622, j623) == RIGHT[name[0]] and j621 == (r0 == 100)
                            worst, shown, blind, hidden, bits = 0.0, [], False, False, set()
                            for t in TEMPS:
                                for leak in leaks:
                                    cfg = dict(j624=j624, j622=j622, j623=j623, j621=j621, r0=r0, wiring=wiring, t=t, leak=leak)
                                    v = network(**cfg)
                                    probe = [v[n] for n in ("FP", "F2", "RP", "RN", "FN")]
                                    peak["ref"] = max(peak["ref"], v["BIAS"], v["REFN"])
                                    peak["probe"], peak["low"] = max(peak["probe"], *probe), min(peak["low"], v["REFN"], *probe)
                                    current = max(current, v["I"])
                                    got = reading(v, r0, three)
                                    if leak == 0.0:
                                        shown.append(show(got))
                                    if abs(got - t) <= LIMIT:
                                        worst = max(worst, abs(got - t))
                                    elif not threshold_bits(got):
                                        found = fault_test(cfg)
                                        bits |= found
                                        blind, hidden = blind or not found, True
                                    else:
                                        bits |= threshold_bits(got)
                            state = ("RIGHT SETTING" if right else "WRONG AND NOT SHOWN" if blind else "shown by the fault test only" if hidden
                                     else "shown on every reading" if bits else "another setting that reads right")
                            if right and (bits or worst > LIMIT):
                                failed.append("the right setting for PT%d %s does not read right" % (r0, name))
                            count[state] += 1
                            rows.append("PT%-4d | %-20s | J621 %-3s | J624 %-3s | J622 %-3s | J623 %-3s | %-32s | %-34s | %s" % (
                                r0, name, "on" if j621 else "off", j624, "on" if j622 else "off", "on" if j623 else "off", state,
                                " ".join(shown), "worst error %.2f degC" % worst if not bits else "+".join(sorted(bits))))
    return count, rows, peak, current


print("== 1. every combination of one channel: 2 elements x 5 wirings x 24 cap states, 0 to 205 degC, leakage 0 and +/-14 nA")
print("reading thresholds %.0f and %.0f degC; a reading is wrong when it is more than %.1f degC out; the readings are at %s degC" % (
    T_LOW, T_HIGH, LIMIT, ", ".join("%.0f" % t for t in TEMPS)))
count, rows, peak, current = combinations((0.0, LEAK, -LEAK))
for row in rows:
    print(row)
print("TOTAL %d combinations: %s" % (sum(count.values()), "; ".join("%d %s" % (n, s) for s, n in count.most_common())))
print("  the same with no leakage: %s" % "; ".join("%d %s" % (n, s) for s, n in combinations((0.0,))[0].most_common()))
scale = 2.06 / 2.0
print("highest voltages, VBIAS at its 2.06 V maximum: BIAS, REFIN- and ISENSOR %.2f V (rated to VDD + 0.3 V); FORCE+, FORCE2, FORCE-, RTDIN+ and RTDIN- %.2f V (rated to +/-50 V; an input left on its 10 Mohm resistor sits up to 0.14 V over the bias at the largest leakage); lowest pin %.2f V" % (
    peak["ref"] * scale, peak["probe"] * scale, peak["low"] * scale))
print("highest bias current %.2f mA (the maker allows up to 5.75 mA)" % (current * scale * 1e3))
if count["WRONG AND NOT SHOWN"] or count["RIGHT SETTING"] != 10 or current * scale > 5.75e-3 or peak["ref"] * scale > 3.0 or peak["low"] < -0.3:
    failed.append("section 1")

print()
print("== 2. the ten right settings: error of the circuit, degC (0.3 ohm leads, leakage +/-14 nA, switches 5 to 200 ohm), and the accuracy of the parts")
for r0 in (100, 1000):
    for name, wiring in WIRING.items():
        j624, j622, j623 = RIGHT[name[0]]
        cells = []
        for t in (0.0, 93.0, 160.0, 205.0):
            err = [reading(network(j624=j624, j622=j622, j623=j623, j621=r0 == 100, r0=r0, wiring=wiring, t=t, leak=lk, rsw=rs), r0, name[0] == "3") - t
                   for lk in (0.0, LEAK, -LEAK) for rs in (5.0, 50.0, 200.0)]
            cells.append("%.0f degC: %+.2f to %+.2f" % (t, min(err), max(err)))
        print("PT%-4d %-20s J624 %s, J622 %-3s, J623 %-3s | %s" % (r0, name, j624, "on" if j622 else "off", "on" if j623 else "off", "; ".join(cells)))
print("parts: R640 and R643 0.1 % and 10 ppm/K over 45 K, converter offset 3 LSB, full scale 1 LSB, non-linearity 1 LSB, cap contact 20 mohm in R643:")
for r0 in (100, 1000):
    for t in (0.0, 93.0, 205.0):
        r, s, lsb = element(t, r0), slope(t, r0), RREF[r0] / 32768
        e = (1e-3 * r / s, 10e-6 * 45 * r / s, 3 * lsb / s, lsb * (r / RREF[r0] + 1) / s, (R_CAP / R643) * RREF[r0] / R643 * r / s if r0 == 100 else 0.0)
        print("  PT%-4d %3.0f degC: tolerance %.2f, drift %.2f, offset %.2f, scale and linearity %.2f, contact %.2f; sum %.2f degC; ratio to the reference %.3f; one code %.3f degC" % (
            r0, t, *e, sum(e), r / RREF[r0], lsb / s))

print()
print("== 3. broken, shorted and touched leads on the ten right settings, 0 to 205 degC")
print("time: after the fault, until the reading passes a threshold, with C640 at 100 nF, worst temperature; D2 stops conversions at once; 'fault test' waits for the next one")


def faults_of(wiring):
    pins = [p for p, _ in wiring]
    out = [("lead on pin %d broken" % p, dict(broken=k)) for k, (p, _) in enumerate(wiring)]
    out += [("leads on pins %d and %d shorted" % (x, y), dict(short=("P%d" % x, "P%d" % y))) for x, y in zip(pins, pins[1:])]
    out += [("header pins %d and %d shorted" % (x, x + 1), dict(short=("P%d" % x, "P%d" % (x + 1)))) for x in (1, 2, 3) if not (x in pins and x + 1 in pins)]
    out += [("pin %d touches %s" % (p, what), dict(touch=("P%d" % p, what))) for p in (1, 2, 3, 4) for what in ("5 V", "ground")]
    return out


def with_protection(cfg):
    """A pin above VDD + 0.1 V opens its own switch (maker, page 11). Returns the state, whether any pin is over, and the opened pins."""
    opened = set()
    while True:
        v = network(**dict(cfg, open_pins=tuple(opened)))
        more = {n for n in ("FP", "FN") if v[n] > 3.4} - opened
        if not more:
            return v, any(v[n] > 3.4 for n in ("FP", "F2", "RP", "RN", "FN")), opened
        opened |= more


def crossing(cfg, healthy, r0, three):
    """Seconds until the reading passes a threshold, C640 starting at the healthy voltage. None when it never does."""
    v, unit = network(**cfg), 1e-6
    w = network(**dict(cfg, inject=unit))
    zc = ((w["RP"] - w["RN"]) - (v["RP"] - v["RN"])) / unit
    i0 = ((healthy["RP"] - healthy["RN"]) - (v["RP"] - v["RN"])) / zc
    zd, zr = (difference(w, three) - difference(v, three)) / unit, ((w["BIAS"] - w["REFN"]) - (v["BIAS"] - v["REFN"])) / unit
    tau, t = zc * C640, 0.0

    def tripped(time):
        k = i0 * math.exp(-time / tau)
        q = (difference(v, three) + zd * k) / max(v["BIAS"] - v["REFN"] + zr * k, 1e-9)
        return bool(threshold_bits(-273.0 if q <= 0 else 999.0 if q >= 0.99997 else temperature(q * RREF[r0], r0)))

    if tripped(0.0):
        return 0.0
    if not tripped(40 * tau):
        return None
    low, high = 0.0, 40 * tau
    for _ in range(60):
        t = (low + high) / 2
        low, high = (low, t) if tripped(t) else (t, high)
    return high


total, worst_ref, worst_fn, slowest = collections.Counter(), 0.0, 0.0, 0.0
for r0 in (100, 1000):
    for name, wiring in WIRING.items():
        j624, j622, j623 = RIGHT[name[0]]
        three = name[0] == "3"
        for what, change in faults_of(wiring):
            shown, bits, tests, right, times = [], set(), set(), True, []
            always = True
            for t in TEMPS:
                for leak in (0.0, LEAK, -LEAK):
                    base = dict(j624=j624, j622=j622, j623=j623, j621=r0 == 100, r0=r0, wiring=wiring, t=t, leak=leak)
                    cfg = dict(base, **change)
                    v, over, opened = with_protection(cfg)
                    got = reading(v, r0, three)
                    if leak == 0.0:
                        shown.append("-" if over else show(got))
                    worst_ref = max(worst_ref, v["REFN"])
                    if "FN" not in opened and change.get("touch", ("", ""))[1] == "5 V":
                        worst_fn = max(worst_fn, v["FN"] / 50.0)
                    if over:
                        bits.add("D2")
                        right = False
                        continue
                    if abs(got - t) > LIMIT:
                        right = False
                    now = threshold_bits(got)
                    bits |= now
                    if now:
                        times.append(crossing(cfg, network(**base), r0, three))
                    else:
                        always = False
                        found = fault_test(cfg)
                        tests |= found
                        if not found and abs(got - t) > LIMIT:
                            failed.append("PT%d %s, %s: wrong and not shown" % (r0, name, what))
            if always:
                state = "every reading"
            elif tests:
                state = "fault test only"
            else:
                state = "reads right"
                if not right:
                    failed.append("PT%d %s, %s" % (r0, name, what))
            total[state] += 1
            slow = max([x for x in times if x is not None], default=None) if state == "every reading" else None
            if slow:
                slowest = max(slowest, slow)
            late = "at once" if state == "every reading" and slow is None else "" if slow is None else "%.0f ms" % (slow * 1e3) if slow >= 5e-4 else "under 1 ms"
            print("PT%-4d | %-20s | %-28s | %-15s | %-34s | %-9s | %s" % (r0, name, what, state, " ".join(shown), "+".join(sorted(bits | tests)), late))
print("TOTAL %d faults: %s" % (sum(total.values()), "; ".join("%d %s" % (n, s) for s, n in total.most_common())))
print("slowest to show on a reading: %.0f ms with C640 at 100 nF, %.0f ms at 126.5 nF (+10 %%, +15 %% over temperature), plus one conversion of 21 ms" % (slowest * 1e3, slowest * 1e3 * 1.265))

print()
print("== 4. 5 V on a probe wire")
r_max = {100: RREF[100], 1000: RREF[1000]}
print("REFIN- and ISENSOR: FORCE+ is a pin of its own behind a switch that opens above VDD + 0.1 V, so they rise to VBIAS, 2.06 V at most (solved: %.2f V at VBIAS 2.00 V)" % worst_ref)
for r0 in (100, 1000):
    print("  with the maker's 350 uA of protection leakage all through the reference: PT%d setting 2.06 V + 350 uA x %.1f ohm = %.2f V" % (r0, r_max[r0], 2.06 + 350e-6 * r_max[r0]))
for rail in (3.3, 3.2):
    print("  limit VDD + 0.3 V = %.2f V at a rail of %.1f V: margin %+.2f V" % (rail + 0.3, rail, rail + 0.3 - (2.06 + 350e-6 * r_max[1000])))
print("FORCE-: 5.25 V through a PT100 at 0 degC into the closed switch: %.0f mA with a 50 ohm switch (solved %.0f mA), %.0f mA with 10 ohm, %.0f mA with none; the maker gives no limit" % (
    5.25 / 150 * 1e3, worst_fn * 1e3, 5.25 / 110 * 1e3, 52.5))

print()
print("== 5. waiting times (maker: 10.5 time constants plus 1 ms after the bias comes on; 5 time constants before each step of the manual fault test)")
for r0 in (100, 1000):
    for cap, label in ((C640, "100 nF"), (C640 * 1.265, "126.5 nF")):
        r = element(205.0, r0)
        ref = RREF[r0] + 30.0
        on, off = r * ref / (r + ref) * cap, r * cap
        print("  PT%-4d at 205 degC, C640 %-8s: time constant %.0f us with FORCE- closed, %.0f us with it open; bias wait %.2f ms; manual step wait %.2f ms; automatic test (100 us) %s" % (
            r0, label, on * 1e6, off * 1e6, 10.5 * on * 1e3 + 1.0, 5 * max(on, off) * 1e3, "allowed" if max(on, off) < 100e-6 else "NOT allowed: use the manual timing"))
v0 = network(j624="1-2", j622=0, j623=0, j621=0, r0=1000, wiring=WIRING["4-wire"], t=205.0)
o = network(j624="1-2", j622=0, j623=0, j621=0, r0=1000, wiring=WIRING["4-wire"], t=205.0, fn_open=True)
need = math.log((v0["RP"] - v0["RN"]) / (o["BIAS"] * 0.15))
print("  why: with FORCE- open a healthy PT1000 at 205 degC brings RTDIN- over 0.85 x VBIAS only after %.0f us (100 nF) to %.0f us (126.5 nF), so the automatic test's 100 us reports a fault that is not there" % (
    need * element(205.0, 1000) * C640 * 1e6, need * element(205.0, 1000) * C640 * 1.265e6))

print()
print("== 6. currents and heat at VBIAS 2.06 V, switches at 0 ohm (the most current)")
for r0 in (100, 1000):
    cells = []
    for t in (0.0, 93.0, 205.0):
        r = element(t, r0)
        i = 2.06 / (30.0 + RREF[r0] + r)
        cells.append("%.0f degC %.2f mA, probe %.2f mW" % (t, i * 1e3, i * i * r * 1e3))
    short = 2.06 / (30.0 + RREF[r0])
    print("  PT%-4d: %s; probe shorted %.2f mA" % (r0, "; ".join(cells), short * 1e3))
print("  R640 at most %.1f mW and R643 at most %.1f mW (all of VBIAS across them) against 100 mW at 70 degC; the 10 Mohm resistors 0.4 uW, with 5.25 V on a lead 2.8 uW" % (2.06 ** 2 / R640 * 1e3, 2.06 ** 2 / R643 * 1e3))
for r0 in (100, 1000):
    i = 2.06 / (30.0 + RREF[r0] + r0)
    print("  converter from +3V3, PT%d: 3.5 mA supply + 0.4 mA logic + %.2f mA bias = %.1f mA; probe shorted %.1f mA" % (r0, i * 1e3, 3.9 + i * 1e3, 3.9 + 2.06 / (30.0 + RREF[r0]) * 1e3))

print()
print("SUMMARY: %d failing %s" % (len(failed), sorted(set(failed))))
sys.exit(1 if failed else 0)
