#!/usr/bin/env python3
"""Series resistor R207 between the controller's proof-of-life output (POL_OUT, PC7) and the interlock buffer U201 input
(POL_IN): the current it leaves in U201's input when +5V is absent and +3V3 present, the logic levels it leaves
at U201's input with the 10 nF capacitor R202 and the pull-down R201, the levels the first gate U201 leaves at the second gate U203's input (POL_INV, with R208), and the delay it adds
against the interlock's timing.

Run:  python3 -I A_pol_series.py > A_pol_series.log     (from this folder; exit 0 when no check fails)

Every constant names its source on its line. Datasheets: Texas Instruments SN74AHCT1G14 SCLS322P (June 2013), read 2026-11-09; STM32H743 DS12110 Rev 11, read 2026-10-29.
"""
import math
import sys

fails = []


def check(name, ok, text):
    print(("PASS  " if ok else "FAIL  ") + name + ": " + text)
    if not ok:
        fails.append(name)


# ---------------------------------------------------------------- values (sheets/102-interlock.yaml)
R207 = 1000.0                        # 1 kohm, 1 % UNI-ROYAL 0603WAF1001T5E (C21190)
R_LO, R_HI = R207 * 0.99, R207 * 1.01
RPD = 100e3 * 1.01                   # R201, 100 kohm 1 %, the only pull-down, upper end
RPD_LO = 100e3 * 0.99
C_IN_HI = 10e-9 * 1.10 * 1.15        # R202, 10 nF X7R (Samsung CL10B103KB8NNNC, C1589): +10 % tolerance, +15 % over temperature
C_STRAY = 50e-12                     # buffer pin (10 pF assumed), track, test pad: a generous bound, not a read figure
I_LEAK = 1e-6 + 250e-9               # SN74AHCT1G14 II 1 uA (SCLS322P) plus the controller pin's leakage 250 nA (DS12110 Table 50)
HIGH_MIN, LOW_MIN = 50e-6, 150e-6    # the shortest phases the firmware gives the proof-of-life output
# ---------------------------------------------------------------- supplies (as A_calcs.py / D_holdoff.py take them)
VDD_MIN, VDD_MAX = 3.135, 3.6        # +3V3 -5 % (owner B's regulator tolerance replaces it); DS12110 Rev 11 range upper end
# DS12110 Rev 11 Table 51: CMOS port at 8 mA: VOH min VDD - 0.4 V, VOL max 0.4 V. The load here is microamperes, so these are bounds.
VOH_MIN = lambda vdd: vdd - 0.4
VOL_MAX = 0.4
# Texas Instruments SN74AHCT1G14 SCLS322P, electrical characteristics: VT+ <= 2.0 V and VT- >= 0.5 V at VCC 4.5 V (-40..85 C).
VT_PLUS_MAX, VT_MINUS_MIN = 2.0, 0.5
# Clamp current: the nearest rating the maker states for the input protection is IIK 20 mA (stated for VI < 0);
# the sheet states II +-1 uA at VI = 5.5 V with VCC = 0 V to 5.5 V and no clamp to an unpowered VCC, so 20 mA is the comparison, not a read limit for this case.
IIK = 20e-3
VF_CLAMP = 0.7                       # silicon input clamp diode forward drop taken, as D_holdoff.py takes it (unsourced)

# ---------------------------------------------------------------- 1. +5V absent, +3V3 present (F2b)
print("== +5V absent, +3V3 present: the buffer's input clamp to its unpowered VCC")
for vcc in (0.0, 1.0):
    i = (VDD_MAX - VF_CLAMP - vcc) / R_LO
    print("   VDD %.1f V, VCC rail held at %.1f V by its loads, R207 %.0f ohm (-1 %%): clamp current %.2f mA" % (VDD_MAX, vcc, R_LO, i * 1e3))
i_max = (VDD_MAX - VF_CLAMP) / R_LO
i_bound = VDD_MAX / R_LO             # no forward drop at all, output resistance zero: an upper bound whatever the diode
check("clamp current, +5V absent", i_max < IIK, "worst %.2f mA vs 20 mA: x%.1f under (without the %.1f V diode drop, bounded at %.2f mA: x%.1f under)"
      % (i_max * 1e3, IIK / i_max, VF_CLAMP, i_bound * 1e3, IIK / i_bound))
print("   without R207 the current is limited by the controller's output resistance alone (unsourced), so nothing here bounds it")

# ---------------------------------------------------------------- 2. logic levels at the buffer input
print("== levels at U201 pin 2 (POL_IN)")
vin_high = VOH_MIN(VDD_MIN) * RPD_LO / (RPD_LO + R_HI)
check("input high clears VT+", vin_high > VT_PLUS_MAX, "%.3f V (VOH min %.3f V x 99 kohm / (99 kohm + %.0f ohm)) vs VT+ max %.1f V: margin %.2f V"
      % (vin_high, VOH_MIN(VDD_MIN), R_HI, VT_PLUS_MAX, vin_high - VT_PLUS_MAX))
check("input low under VT-", VOL_MAX < VT_MINUS_MIN, "at most %.1f V (VOL max, the divider only lowers it) vs VT- min %.1f V" % (VOL_MAX, VT_MINUS_MIN))
print("   reset strap: controller pin floating or low, input held by R201 alone (%.1f kohm); output high drives at most %.1f V / %.2f kohm = %.0f uA"
      % (RPD_LO / 1e3, VDD_MAX, (RPD_LO + R_LO) / 1e3, VDD_MAX / (RPD_LO + R_LO) * 1e6))

v_float = I_LEAK * RPD
check("input low with the controller undriven", v_float < VT_MINUS_MIN, "%.3f V (%.2f uA of leakage through %.0f kohm) vs VT- min %.1f V: x%.1f under" % (v_float, I_LEAK * 1e6, RPD / 1e3, VT_MINUS_MIN, VT_MINUS_MIN / v_float))

# ---------------------------------------------------------------- 3. delay against the interlock's timing
print("== delay of R207 with R202")
C = C_IN_HI + C_STRAY
rth = R_HI * RPD / (R_HI + RPD)
tau = rth * C
vf = VOH_MIN(VDD_MIN) * RPD / (RPD + R_HI)       # settled input level for the lowest high
t_rise = tau * math.log(vf / (vf - VT_PLUS_MAX))
vf_hi = VDD_MAX * RPD / (RPD + R_HI)             # settled input level for the highest high
t_fall = tau * math.log(vf_hi / VT_MINUS_MIN)    # output low at 0 V: the pin sinks at most the capacitor's 3.6 mA, which falls to nothing within microseconds
print("   Thevenin %.0f ohm x %.2f nF: tau %.1f us; rising edge reaches VT+ max after %.1f us (VDD %.3f V); falling edge reaches VT- min after %.1f us (VDD %.1f V)"
      % (rth, C * 1e9, tau * 1e6, t_rise * 1e6, VDD_MIN, t_fall * 1e6, VDD_MAX))
check("high phase passes U201", HIGH_MIN > t_rise, "%.0f us against %.1f us to reach VT+: the gate sees a high of at least %.1f us" % (HIGH_MIN * 1e6, t_rise * 1e6, (HIGH_MIN - t_rise) * 1e6))
check("low phase passes U201", LOW_MIN > t_fall, "%.0f us against %.1f us to reach VT-: the gate sees a low of at least %.1f us (what the pump makes of it: A_pulse_fix_*)" % (LOW_MIN * 1e6, t_fall * 1e6, (LOW_MIN - t_fall) * 1e6))
check("delay against the removal budget", max(t_rise, t_fall) < 100e-3 / 1e3, "%.1f us against the 100 ms removal budget (it delays the first and every edge alike)" % (max(t_rise, t_fall) * 1e6))
t_float = RPD * C * math.log(vf_hi / VT_MINUS_MIN)
print("   output let go while high: R201 alone discharges R202 and POL_IN falls under VT- min after at most %.2f ms; that is a falling edge, which pumps nothing" % (t_float * 1e3))
print("   a 500 ns pulse of 3.6 V through R207 lifts POL_IN by at most %.2f V with R202 at its smallest (7.27 nF)" % (VDD_MAX * (1 - math.exp(-500e-9 / (R_LO * 7.27e-9)))))
i_cap = VDD_MAX / R_LO
check("controller pin current into R207 and R202 at an edge", i_cap < 20e-3, "at most %.2f mA (3.6 V / 990 ohm) vs the pin's 20 mA (DS12110 Table 110)" % (i_cap * 1e3))

# ---------------------------------------------------------------- 4. the interstage net POL_INV between U201 and U203
print("== POL_INV (U201 output, U203 input, R208 100 kohm to ground)")
RO_HI, RO_LO = 87.5, 55.0           # output resistances of A_models.inc (VOH 3.88 V and VOL 0.44 V at 8 mA, SCLS322P, -40..85 C, the high one kept at 87.5 ohm)
R208_LO = 100e3 * 0.99                # 1 % part
I_IN = 1e-6                          # II +-1 uA, SCLS322P
v_inv_hi = 5.25 - RO_HI * (5.25 / R208_LO + I_IN)
v_inv_hi_min = 4.75 - RO_HI * (4.75 / R208_LO + I_IN)
v_inv_lo = RO_LO * I_IN
check("stage 1 output high at stage 2's input", v_inv_hi_min > VT_PLUS_MAX, "at least %.3f V (rail 4.75 V less 87.5 ohm x (%.0f uA through R208 + 1 uA)) vs VT+ max %.1f V: margin %.2f V" % (v_inv_hi_min, 4.75 / R208_LO * 1e6, VT_PLUS_MAX, v_inv_hi_min - VT_PLUS_MAX))
check("stage 1 output low at stage 2's input", v_inv_lo < VT_MINUS_MIN, "at most %.4f V (55 ohm x 1 uA; R208 pulls toward ground only) vs VT- min %.1f V" % (v_inv_lo, VT_MINUS_MIN))
check("R208 does not load U201", 5.25 / R208_LO < 1e-3, "%.0f uA at 5.25 V against the output's 8 mA (dissipation %.2f mW against 100 mW)" % (5.25 / R208_LO * 1e6, 5.25 ** 2 / R208_LO * 1e3))

print("\nSUMMARY: %d failing %s" % (len(fails), fails))
sys.exit(1 if fails else 0)
