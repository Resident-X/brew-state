#!/usr/bin/env python3
"""Arithmetic of the sensing front ends of blocks 500-599 (thermistor, analogue 5 V scaling, flow,
I2C pull-ups, PTC feeds).  Prints every result; exits non-zero if a row's own check fails.

Values come from C_gen_sheets.py (the parts table that also writes the sheets), so the numbers here
are the schematic's.  Every constant states the document it is read from.

Run:  python3 hardware/sunbeam-em7000/main-board/circuit-proof/C_front_ends.py
"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("G", os.path.join(HERE, "C_gen_sheets.py"))
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)
S1, S2, S3 = G.S1, G.S2, G.S3
spec_k = importlib.util.spec_from_file_location("K", os.path.join(HERE, "C_front_end_constants.py"))
K = importlib.util.module_from_spec(spec_k)
spec_k.loader.exec_module(K)
from_constants = ("CADC", "NBITS", "TS_CYC", "FADC", "VDDA_MAX", "RAIN_REVY", "RAIN_REVV", "STEP_S",
                  "TOL_R", "TCR", "T_REF", "T_HOT", "DT", "R_HI", "R_LO", "C_HI", "C_LO", "val")
globals().update({name: getattr(K, name) for name in from_constants})

fails = []


def check(name, ok):
    print("  CHECK %-62s %s" % (name, "ok" if ok else "FAILS"))
    if not ok:
        fails.append(name)


# ---------------------------------------------------------------- derived (constants: C_front_end_constants.py)
TCONV = (TS_CYC + 0.5 + NBITS / 2) / FADC   # Table 77: tCONV = tS + 0.5 + N/2 cycles
F_NYQ = 1.0 / (2 * STEP_S)
LN_LSB = math.log(2 ** NBITS)
LN_HALF = math.log(2 ** (NBITS + 1))

print("== common inputs")
print("  converter settings and the sampling-window verdicts: docs/sunbeam-em7000/converter-resolution-and-settling.md")
print("  tCONV = (%.1f + 0.5 + %d/2) / %.0f MHz = %.2f us" % (TS_CYC, NBITS, FADC / 1e6, TCONV * 1e6))
TACQ = STEP_S - TCONV
print("  signal settling interval between conversions = %g ms - tCONV = %.4f ms" % (STEP_S * 1e3, TACQ * 1e3))
TAU_MAX = TACQ / LN_LSB
TAU_MAX_HALF = TACQ / LN_HALF
print("  tau allowed = interval / ln(2^16) = %.4f ms ; with the half-LSB reading ln(2^17) = %.4f ms" % (TAU_MAX * 1e3, TAU_MAX_HALF * 1e3))
print("  highest frequency of interest = Nyquist of the %g ms update = %.0f Hz" % (STEP_S * 1e3, F_NYQ))
print("  resistor extremes over 25..70 degC: x%.4f .. x%.4f ; capacitor extremes x%.4f .. x%.4f" % (R_LO, R_HI, C_LO, C_HI))

# ================================================================= RCFL-1 rows
print("\n== RCFL-1: settling, reservoir and corner, every converter input")
cells = []
for cell in K.converter_cells(G):
    if cell["kind"] == "thermistor":
        cells.append((cell["net"], ",".join(cell["refs"]), cell["top"] * R_HI + cell["series"] * R_HI,
                      cell["top"] * R_LO + cell["series"] * R_LO, cell["cap"],
                      "sensor open (R_NTC -> infinity) gives the largest source"))
    else:
        a, b, s, cc = cell["top"], cell["bottom"], cell["series"], cell["cap"]
        note = ("burden position unpopulated; sensor output impedance not sourced" if cell["net"].startswith("CURR")
                else "divider output impedance plus series resistor; sensor output impedance not sourced")
        cells.append((cell["net"], ",".join(cell["refs"]), (a * b / (a + b) + s) * R_HI, (a * b / (a + b) + s) * R_LO, cc, note))
for tag, refs, rth_max, rth_min, cnom, note in cells:
    cmax, cmin = cnom * C_HI, cnom * C_LO
    rc_max = rth_max * cmax
    fc_min = 1 / (2 * math.pi * rc_max)
    zout_allow = TAU_MAX_HALF / cmax - rth_max
    print(" %s (%s): Rth,max = %.3f kOhm, C range %.1f..%.1f nF" % (tag, refs, rth_max / 1e3, cmin * 1e9, cmax * 1e9))
    print("   R*C worst = %.4f ms ; allowed %.4f ms (ln 2^16) / %.4f ms (ln 2^17) ; margin %.1f %%" %
          (rc_max * 1e3, TAU_MAX * 1e3, TAU_MAX_HALF * 1e3, 100 * (1 - rc_max / TAU_MAX_HALF)))
    print("   C min = %.1f nF vs 20*CADC = %.0f pF  (x%.0f) ; corner (R,C highest) = %.0f Hz vs %.0f Hz (x%.1f)" %
          (cmin * 1e9, 20 * CADC * 1e12, cmin / (20 * CADC), fc_min, F_NYQ, fc_min / F_NYQ))
    print("   largest extra source resistance (sensor output impedance) before the half-LSB reading fails = %.2f kOhm" % (zout_allow / 1e3))
    kick = VDDA_MAX * CADC / (CADC + cmin)
    lsb = 3.3 / 2 ** NBITS
    print("   memory of the previous conversion (charge sharing, CADC typ): %.0f uV = %.1f LSB (ideal LSB = %.1f uV; judged in the converter record)" % (kick * 1e6, kick / lsb, lsb * 1e6))
    check("%s R*C <= interval/ln(2^16)" % tag, rc_max <= TAU_MAX)
    check("%s R*C <= interval/ln(2^17)" % tag, rc_max <= TAU_MAX_HALF)
    check("%s C >= 20 CADC" % tag, cmin >= 20 * CADC)
    check("%s corner above Nyquist of the update rate" % tag, fc_min > F_NYQ)
print("  RAIN: rev Y %.0f kOhm max; rev V %.0f Ohm max at 16 bit. The reservoir capacitor stands at the converter pin, with the series resistor on the "
      "sensor side of it, so the impedance the converter sees through the pin during the sampling window is the capacitor's." % (RAIN_REVY / 1e3, RAIN_REVV))
check("every Rth,max below the rev Y RAIN 50 kOhm", all(c[2] < RAIN_REVY for c in cells))

# ================================================================= pin voltages of the analogue scaling cells
print("\n== PINV-1: converter pin voltage, scaling cells (sensor 5 V class)")
a, b = val(S2, "R531"), val(S2, "R532")
r_nom = b / (a + b)
r_max = b * R_HI / (b * R_HI + a * R_LO)
r_min = b * R_LO / (b * R_LO + a * R_HI)
print("  ratio nominal %.4f, over tolerance and 25..70 degC: %.4f .. %.4f (%.2f %% .. %+.2f %%)" % (r_nom, r_min, r_max, 100 * (r_min / r_nom - 1), 100 * (r_max / r_nom - 1)))
for lab, v in (("5 V rail high, IRM-20-5 +2.5 %", 5.125), ("5.25 V (rail-high case of the brief)", 5.25),
               ("5.5 V (S1 transducer supply limit 5.0 +- 0.5 V, function-forms record, S11)", 5.5)):
    vn = v * r_max
    print("  sensor output / supply fault at %.3f V (%s): pin node %.3f V ; limit 4.000 V (Table 11: TT_xx 4.0 V; FT_a with analogue peripheral 4 V, note 5) margin %.3f V" % (v, lab, vn, 4.0 - vn))
    check("pin node below 4.0 V at %.3f V" % v, vn < 4.0)
vfs = 0.9 * 5.125 * r_max
print("  full-scale reading of a 0.5-4.5 V ratiometric sensor on the 5 V rail high: %.3f V (VREF+ = VDDA <= 3.3 V nominal)" % vfs)
check("full scale below 3.3 V on a 5.125 V rail", vfs < 3.3)
# gain error as a share of a 0.5..4.5 V span
err_hi = (r_max / r_nom - 1) * 4.5 / 4.0
err_lo = (1 - r_min / r_nom) * 4.5 / 4.0
print("  gain error of the front end at 4.5 V reading, as a share of the 4.0 V span: +%.2f %% / -%.2f %%" % (100 * err_hi, 100 * err_lo))
fe = max(err_hi, err_lo)
for fs in (7.0, 10.0, 25.0):
    tot = (0.01 + fe) * fs
    print("   full scale %.1f bar: transducer 1 %% FS + front end %.2f %% FS = %.3f bar vs binding 0.25 bar : %s" % (fs, 100 * fe, tot, "within" if tot <= 0.25 else "outside"))
print("   largest full scale the 1 %% divider supports with a 1 %% transducer: %.1f bar" % (0.25 / (0.01 + fe)))
# 0.1 % option, C95204 10k 0.1 % 25 ppm ; the 20 k bottom resistor in 0.1 % is not read in the records
tol01, tcr01 = 0.001, 25e-6
hi01, lo01 = 1 + tol01 + tcr01 * DT, 1 - tol01 - tcr01 * DT
fe01 = ((b * hi01 / (b * hi01 + a * lo01)) / r_nom - 1) * 4.5 / 4.0
print("   with 0.1 %% / 25 ppm resistors the front end is +%.3f %% FS, supporting %.1f bar" % (100 * fe01, 0.25 / (0.01 + fe01)))

# ================================================================= analogue divider clamps (D532 D533 D534)
print("\n== PINV-1 / clamp leakage: steering clamp of each analogue divider node to GND and +3V3A")
# Typical reverse current read off the maker's curves (the sheets print one maximum only, at 25 V and 25 degC), values +/- a factor of two from reading a log plot:
#  BAT54W series, Nexperia Rev. 3 (20 Nov 2012) Fig. 2: 25 degC 0.25 uA at 0.5 V and 0.45 uA at 3 V; 85 degC 19 uA at 0.5 V and 26 uA at 3 V (maximum: 2 uA at 25 V, 25 degC)
#  BAS70-04L, onsemi Rev. 15 (September 2026) Fig. 2: 25 degC 0.0015 uA at 0.5 V and 0.0022 uA at 3 V; 85 degC 0.22 uA at 0.5 V and 0.30 uA at 3 V (maximum: 0.1 uA at 50 V, 25 degC)
#  BAS70W-04, Jiangsu Changjing (JCET) E, Oct 2015 (the part fitted at D502 D504 D506 D532 D533 D534, SOT-323, C77309), Typical Characteristics, Reverse Characteristics (page 2; the curves start at 1 V, so the 1 V reading stands for 0.5 V, which is higher than the true value): 25 degC 0.010 uA at 0.5 V and 0.013 uA at 3 V; 100 degC 1.5 uA at 0.5 V and 1.7 uA at 3 V (maximum: 100 nA at 50 V, 25 degC; VF 410 mV maximum at 1 mA)
CURVES = {"BAT54SW": {0.5: (0.25e-6, 19e-6), 3.0: (0.45e-6, 26e-6)}, "BAS70-04LT1G": {0.5: (0.0015e-6, 0.22e-6), 3.0: (0.0022e-6, 0.30e-6)},
          "BAS70W-04-CJ": {0.5: (0.010e-6, 1.5e-6), 3.0: (0.013e-6, 1.7e-6)}}
T_HOT = {"BAT54SW": 85.0, "BAS70-04LT1G": 85.0, "BAS70W-04-CJ": 100.0}   # the temperature of each maker's upper curve


def i_rev(part, vr, tc):
    pts = CURVES[part]
    v = min(max(vr, 0.5), 3.0)
    lo, hi = pts[0.5], pts[3.0]
    f = (v - 0.5) / 2.5
    i25 = lo[0] + f * (hi[0] - lo[0])
    i85 = lo[1] + f * (hi[1] - lo[1])
    return i25 * (i85 / i25) ** ((tc - 25.0) / (T_HOT[part] - 25.0))


R_TH = a * b / (a + b)                   # R531 || R532, the source resistance the leakage flows through (the 1 kOhm series resistor carries no current)
VNODE_LO, VNODE_HI = 0.5 * r_nom, 4.5 * r_nom   # divider node at the 0.5 V and the 4.5 V sensor outputs
span = VNODE_HI - VNODE_LO


def node_current(part, v, tc):
    """net current out of the node: the GND-side diode drains it, the +3V3A-side diode feeds it"""
    return i_rev(part, v, tc) - i_rev(part, 3.3 - v, tc)


for part in ("BAT54SW", "BAS70-04LT1G", "BAS70W-04-CJ"):
    for tc in (25.0, 70.0):
        e_lo = -node_current(part, VNODE_LO, tc) * R_TH
        e_hi = -node_current(part, VNODE_HI, tc) * R_TH
        print("  %-12s %2.0f degC: node error %+.2f mV at the 0.5 V reading (%.2f V node), %+.2f mV at the 4.5 V reading (%.2f V node); gain %+.3f %% of span (R = %.2f kOhm)"
              % (part, tc, e_lo * 1e3, VNODE_LO, e_hi * 1e3, VNODE_HI, 100 * (e_hi - e_lo) / span, R_TH / 1e3))
    gain70 = abs(node_current(part, VNODE_HI, 70.0) - node_current(part, VNODE_LO, 70.0)) * R_TH / span
    zero70 = abs(node_current(part, VNODE_LO, 70.0)) * R_TH
    print("    at 70 degC the clamp's leakage tilts the span by %.3f %% = %.3f bar on a 7 bar sensor and moves the zero by %.1f mV; with the typical read five times too low: %.3f bar" % (100 * gain70, gain70 * 7.0, zero70 * 1e3, 5 * gain70 * 7.0))
    if part == "BAS70W-04-CJ":
        check("BAS70-04W clamp leakage under 0.02 bar at 70 degC, five times the typical", 5 * gain70 * 7.0 <= 0.02)
    elif part == "BAS70-04LT1G":
        print("    (the SOT-23 BAS70-04LT1G the board carried before; kept for comparison, no longer fitted: no SOT-23 site lies near the divider nodes)")
    else:
        check("BAT54SW clamp leakage over 0.1 bar at 70 degC (the reason it is not used here)", gain70 * 7.0 > 0.1)
print("  clamp level: +3V3A plus BAS70-04W VF at most 0.41 V at 1 mA (Jiangsu Changjing E, Oct 2015, page 1; the onsemi BAS70-04L figure is the same) (the surge current through the 10 kOhm top resistor is under 1.1 mA: TVS 15 V at 2.5 A less 3.7 V over 10 kOhm): %.2f V with +3V3A at the regulator's 3.4 V maximum (LT1963A-3.3), %.2f V at 3.3 V, %.2f V at the controller's 3.6 V datasheet maximum, against 4.0 V" % (3.4 + 0.41, 3.3 + 0.41, 3.6 + 0.41))
check("clamp holds the converter pin under 4.0 V with +3V3A at 3.4 V", 3.4 + 0.41 < 4.0)

# ================================================================= thermistor accuracy
print("\n== thermistor front end: temperature error of the front end alone")
RD = val(S1, "R501")
RSER = val(S1, "R502")
I_CLAMP_70 = 2 * i_rev("BAS70W-04-CJ", 3.0, 70.0)   # D502 D504 D506: twice the maker's typical curve at 70 degC, one diode of the pair, nothing taken off for the other
ILEAK = I_CLAMP_70 + 0.1e-6 + 0.25e-6   # clamp, TVS IRM max 100 nA (VRWM 5 V), pad leakage 250 nA (DS12110 Table 50)
VDD = 3.3
R25 = 100e3   # consistent with the three measured values 95.8..98.3 kOhm at 25.4 degC (connector-pinouts.md)
T25 = 298.15


def rn_of(tc, beta):
    return R25 * math.exp(beta * (1 / (tc + 273.15) - 1 / T25))


def t_of(rn, beta):
    return 1 / (1 / T25 + math.log(rn / R25) / beta) - 273.15


# beta implied by the record statement that the 10 kOhm divider's sensitivity peaks near 85-90 degC (controller-io.md):
for t in (85.0, 90.0):
    print("  beta implied by R_NTC(%.0f degC) = 10 kOhm and R25 = 100 kOhm: %.0f K" % (t, math.log(10) / (1 / (t + 273.15) - 1 / T25) * -1))
worst = {}
print("  leakage taken: clamp %.2f uA (twice the BAS70W-04 curve at 70 degC), TVS 0.10 uA, pad 0.25 uA: %.2f uA" % (I_CLAMP_70 * 1e6, ILEAK * 1e6))


def front_error(tc, beta, rd_factor, ileak):
    rn = rn_of(tc, beta)
    rd_act = RD * rd_factor
    # node with the leakage current i drawn out of the sense node through the Thevenin resistance (divider || NTC) + series resistor
    vth = VDD * rn / (rn + rd_act)
    rth = rn * rd_act / (rn + rd_act) + RSER * rd_factor
    v = vth + ileak * rth
    v = min(max(v, 1e-6), VDD - 1e-6)
    rn_est = RD * v / (VDD - v)       # firmware takes the nominal divider
    return t_of(rn_est, beta) - tc


for lab, hi, lo in (("1 % 100 ppm/K divider (C25804)", R_HI, R_LO), ("0.1 % 25 ppm/K divider (C95204)", 1 + 0.001 + 25e-6 * DT, 1 - 0.001 - 25e-6 * DT)):
    print(" %s" % lab)
    for beta in (3000.0, 3838.0, 3950.0, 4097.0, 4500.0):
        row = []
        for tc in (25.0, 60.0, 88.0, 100.0, 150.0):
            e = max(abs(front_error(tc, beta, f, i)) for f in (lo, hi) for i in (-ILEAK, 0.0, ILEAK))
            row.append("%5.2f" % e)
            worst[(lab, beta, tc)] = e
        print("   beta %5.0f K : worst front-end error (degC) at 25/60/88/100/150 degC = %s" % (beta, " ".join(row)))
print("  ADC offset and gain error are typical only in Table 78 / Table 176 (rev V: EO +-10 LSB, EG +-15 LSB); not a bound, so not in the sum:")
dvdt = VDD / 4 * 3950 / (88 + 273.15) ** 2
print("   25 LSB typ = %.2f mV = %.3f degC at 88 degC, beta 3950 K" % (25 * 3.3 / 65536 * 1e3, 25 * 3.3 / 65536 / dvdt))
print("  a broken sensor wire: the node rises to +3V3A less the leakage through R501 and R502 (11 kOhm), and the firmware takes a reading under -10 degC as a broken wire")
I_MAX_25 = 0.1e-6     # the maker's one maximum: 100 nA at 50 V and 25 degC
for part, tc in (("BAS70W-04-CJ", 70.0), ("BAS70W-04-CJ", 85.0), ("BAT54SW", 85.0)):
    ratio = i_rev(part, 3.0, tc) / i_rev(part, 3.0, 25.0)
    for how, leak in (("maker's typical curve", i_rev(part, 3.0, tc)), ("twice the curve", 2 * i_rev(part, 3.0, tc)),
                      ("the 25 degC maximum scaled by the curve", I_MAX_25 * ratio if part == "BAS70W-04-CJ" else 2e-6 * ratio)):
        v = max(VDD - (leak + 0.35e-6) * (RD + RSER) * R_HI, 0.05)
        reads = max(t_of(RD * v / (VDD - v), beta) for beta in (3838.0, 3950.0, 4097.0, 4300.0))
        print("   %-12s at %.0f degC, %-41s %6.2f uA, reads %5.0f degC or colder (beta 3838 to 4300 K)" % (part, tc, how + ":", leak * 1e6, reads))
        if part == "BAS70W-04-CJ" and "25 degC" not in how:
            check("broken wire reads under -10 degC at %.0f degC, %s" % (tc, how), reads < -10.0)
print("  This row does not close: beta and the element tolerance are pending in the records; the ADC accuracy is typical only.")

# ================================================================= flow input
print("\n== flow input level (U520 input; PB10, FT_f, sees U520's output)")
# SN74LVC1G17 SCES351Y (TI, October 2025): recommended input VI 0 to 5.5 V (section 5.3), absolute maximum VI 6.5 V (section 5.1),
# II +-5 uA at VI = 5.5 V or GND (Table 5-1), output VOH at least VCC - 0.1 V at 100 uA.
U520_VI_REC, U520_VI_ABS, U520_II = 5.5, 6.5, 5e-6
for lab, v in (("push-pull meter output at 5 V rail high (+2.5 %)", 5.125), ("push-pull at 5.25 V", 5.25), ("open-drain with the 3.3 V pull-up", 3.6)):
    print("  %s: U520 input %.3f V ; recommended limit 5.5 V margin %.3f V ; absolute maximum 6.5 V margin %.3f V" % (lab, v, U520_VI_REC - v, U520_VI_ABS - v))
    check("flow buffer input below 5.5 V: %s" % lab, v < U520_VI_REC)
print("  PB10 sees the buffer's output, at most the +3V3 rail (3.6 V) against its 5.5 V limit (Table 14): margin %.3f V" % (5.5 - 3.6))
check("flow pin PB10 below 5.5 V with the buffer's output at 3.6 V", 3.6 < 5.5)
print("  buffer input leakage %.0f uA through R521 (%.4g Ohm at +1.45 %%) shifts the filter node by %.1f mV" % (U520_II * 1e6, val(S2, "R521") * R_HI, U520_II * val(S2, "R521") * R_HI * 1e3))
RP, RS_, CF = val(S2, "R520"), val(S2, "R521"), val(S2, "C520")
tau = (RP * R_HI + RS_ * R_HI) * CF * C_HI
fc = 1 / (2 * math.pi * tau)
print("  open-drain rising edge: tau = (R520 + R521) * C520 = %.0f us ; 10-90 %% rise %.0f us ; corner %.0f Hz" % (tau * 1e6, 2.2 * tau * 1e6, fc))
print("  pulse rate passed at the corner, per millilitre per second of the pump's 7.0 mL/s full scale (estimate in the record): K up to %.0f pulses/L" % (fc / 7.0 * 1000))
print("  open-drain sink current when the meter output is low: %.3f mA at 3.6 V ; the meter's low level at that current is not read." % (3.6 / (RP * R_LO) * 1e3))

# ================================================================= I2C pull-ups
print("\n== BUSL-1: pull-ups of the two I2C buses, Standard-mode")
TR_MAX = 1000e-9       # UM10204 Rev 7.0 Table 11: Standard-mode rise time max 1000 ns
CB_MAX = 400e-12       # UM10204 Table 11: Cb max 400 pF Standard-mode
VOL_SPEC, IOL_SPEC = 0.4, 3e-3   # UM10204 Table 10: VOL1 max 0.4 V at 3 mA sink, Standard-mode
rp, rsr = val(S2, "R525"), val(S2, "R523")
for vdd in (3.0, 3.3, 3.6):
    pass
rp_min = (VDDA_MAX - VOL_SPEC) / IOL_SPEC
print("  Rp(min) = (3.6 - 0.4) / 3 mA = %.0f Ohm (UM10204 equation 2 at VDD = 3.6 V, the rail's datasheet-maximum)" % rp_min)
rp_hi = rp * R_HI
rs_hi = rsr * R_HI
cb_allowed = TR_MAX / (0.8473 * (rp_hi + rs_hi))
print("  fitted Rp = %.0f Ohm (up to %.0f Ohm with tolerance and 25..70 degC), Rs = %.0f Ohm (up to %.0f Ohm)" % (rp, rp_hi, rsr, rs_hi))
print("  Rp(max) at Cb = 400 pF = 1000 ns / (0.8473 * 400 pF) = %.0f Ohm" % (TR_MAX / (0.8473 * CB_MAX)))
print("  bus capacitance the rise time allows with Rp+Rs at their highest: %.0f pF (>= 400 pF bus limit)" % (cb_allowed * 1e12))
check("Rp(min) <= Rp at its lowest", rp_min <= rp * R_LO)
check("Cb allowed by tr >= 400 pF", cb_allowed >= CB_MAX)
check("Rp at its highest <= Rp(max) at 400 pF", (rp_hi + rs_hi) <= TR_MAX / (0.8473 * CB_MAX))
# bus capacitance budget the cable may use
c_pins = 10e-12 + 10e-12 + 2 * 0.55e-12 + 10e-12    # sensor Ci (UM10204 Table 10, 10 pF max), controller pin (10 pF, UM10204 limit; DS12110 CIO 5 pF typ),
                                                    # TVS Cd 0.55 pF max, BAT54SW Cd 10 pF max (VR 1 V)
print("  pins on the line: sensor 10 pF + controller pin 10 pF + TVS 0.55 pF + BAT54SW 10 pF = %.1f pF ; left for pads, header and cable within 400 pF = %.1f pF" % (c_pins * 1e12, (CB_MAX - c_pins) * 1e12))
# low-level margin through Rs
for vdd in (3.0, 3.3, 3.6):
    il = (vdd - VOL_SPEC) / (rp * R_LO)
    vlow_ctrl = VOL_SPEC + il * rs_hi
    margin = 0.3 * vdd - vlow_ctrl
    need = 0.1 * vdd
    print("  VDD %.1f V: sensor pulls low (0.4 V) through Rs: controller pin sees %.3f V; VIL(max) 0.3 VDD = %.3f V; margin %.3f V vs noise margin 0.1 VDD = %.3f V" % (vdd, vlow_ctrl, 0.3 * vdd, margin, need))
    check("low-level noise margin at VDD %.1f V" % vdd, margin >= need)

# ================================================================= display port
print("\n== display port J522: R527 in the controller's send line, R528 in its receive line (3.3 V serial, PB6 and PB7)")
RAIL_TOP = 3.4                                  # LT1963A-3.3 output maximum
rtx, rrx = val(S2, "R527"), val(S2, "R528")
i_short = RAIL_TOP / (rtx * R_LO)
print("  send lead shorted to ground, %.1f V rail, R527 at %.1f Ohm, the pin's own resistance taken as none: %.1f mA against the pin's 20 mA, %.0f mW in R527 against 100 mW" % (RAIL_TOP, rtx * R_LO, i_short * 1e3, i_short * RAIL_TOP * 1e3))
check("display send lead shorted to ground: pin under 20 mA", i_short < 20e-3)
check("display send lead shorted to ground: R527 inside 100 mW", i_short * RAIL_TOP < 100e-3)
for vdd in (3.2, 3.4):
    il = (vdd - 0.4) / (rp * R_LO)
    low = 0.4 + il * rtx * R_HI                  # DS12110 Table 61: VOL 0.4 V at most at 8 mA; the 2.2 k pull-up is on the controller side, so the display's end carries only its input leakage
    print("  %.1f V rail: controller sends low at %.2f V at most, with %.1f mA from the pull-up it stands beside; at the display, 1 uA of input leakage through R527 adds %.1f mV: %.2f V against 0.8 V (TTL) and %.2f V (0.3 VDD); high at least %.2f V against 2.0 V (TTL) and %.2f V (0.7 VDD)"
          % (vdd, 0.4, il * 1e3, 1e-6 * rtx * R_HI * 1e3, 0.4 + 1e-6 * rtx * R_HI, 0.3 * vdd, vdd - 0.4 - 1e-6 * rtx * R_HI, 0.7 * vdd))
    rx_low = 0.4 + (vdd - 0.4) / (rp * R_LO) * rrx * R_HI
    print("  %.1f V rail: display sends low (0.4 V) through R528 against its 2.2 k pull-up: pin at %.2f V against %.2f V (0.3 VDD), margin %.2f V" % (vdd, rx_low, 0.3 * vdd, 0.3 * vdd - rx_low))
    check("display receive low level at %.1f V" % vdd, rx_low < 0.3 * vdd)
tau_tx = rtx * R_HI * 400e-12
print("  edge at the display with 400 pF of lead: time constant %.0f ns, settled to 1 %% in %.2f us against the 8.7 us bit of 115200 baud" % (tau_tx * 1e9, 4.6 * tau_tx * 1e6))
check("display edge settles inside a tenth of a 115200 baud bit", 4.6 * tau_tx < 0.87e-6)

# ================================================================= PTC feeds
print("\n== short-safe 3.3 V feeds: Bourns MF-NSMF012-2 (Rev. V 07/17)")
IHOLD_70, IHOLD_23, ITRIP_23, RMIN, R1MAX, VMAX, IMAX, T_TRIP = 0.08, 0.12, 0.29, 1.35, 8.5, 30.0, 10.0, 0.20
ISENSOR = 3e-3    # XDB401 family, maker's page (xdbsensor.com), operating current <= 3 mA, read 2026-10-29
print("  sensor %.1f mA vs hold current at 70 degC %.0f mA: %.0fx ; drop across the PTC at R1max %.1f Ohm = %.1f mV" % (ISENSOR * 1e3, IHOLD_70 * 1e3, IHOLD_70 / ISENSOR, R1MAX, ISENSOR * R1MAX * 1e3))
ishort = VDDA_MAX / RMIN
print("  hard short at a header: %.2f A (3.6 V / %.2f Ohm) until it trips (<= %.2f s at 1.0 A or more, 23 degC) ; Imax %.0f A, Vmax %.0f V" % (ishort, RMIN, T_TRIP, IMAX, VMAX))
check("short current within Imax", ishort <= IMAX)
# isolating link in the same path (R540..R544): UNI-ROYAL Thick Film Chip Resistors data sheet Feb.12 2019 V.3, section 7 Ratings:
# 1206 jumper (value below 50 mOhm) rated current 2 A, maximum overload current 10 A (the 0603 jumper: 1 A and 2 A)
J1206_OVERLOAD, J0603_OVERLOAD = 10.0, 2.0
print("  link in the short-circuit path, 1206 jumper: overload rating %.0f A against %.2f A (a 0603 jumper's %.0f A would not do)" % (J1206_OVERLOAD, ishort, J0603_OVERLOAD))
check("1206 link overload rating covers the short current", J1206_OVERLOAD >= ishort)
check("a 0603 link would not (reason for the 1206)", J0603_OVERLOAD < ishort)
check("sensor current below the 70 degC hold current", ISENSOR < IHOLD_70)

print("\nSUMMARY: %d checks failed" % len(fails))
for f in fails:
    print("  FAILED:", f)
sys.exit(1 if fails else 0)
