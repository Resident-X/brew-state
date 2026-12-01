#!/usr/bin/env python3
"""Branch fuse F301 of the logic supply module's mains feed, and the module's moisture figures.

Run:  python3 -I b_branch_fuse.py      (prints every figure the circuit-proof.md rows quote; exit 0 when no check fails)

Sources: Mean Well IRM-20 specification (IRM-20-SPEC 2025-11-21): AC current 0.4 A typical at 230 Vac and 0.6 A at 115 Vac,
cold-start inrush 40 A typical at 230 Vac, efficiency 79 % typical at 5 V, working humidity 20 to 90 % RH non-condensing.
SETfuse SCT520(P) datasheet V1.0 (2024-2026): 1 A melting I2t 2.2 A2s; 2.1 In opens within 30 min; 4 In in 0.095 to 5 s;
10 In in 10 to 150 ms; breaking capacity UL 10 kA at 250 VAC, CQC/TUV 5 kA at 250 VAC (0.4 to 8 A); temperature factor 0.92 at 70 degC.
IEC 60949 Table 1 as `circuit-proof.md` states it: K = 226, beta = 234.5 for copper.
"""
import math
import sys

fails = []


def check(name, ok, text):
    print(("PASS  " if ok else "FAIL  ") + name + ": " + text)
    if not ok:
        fails.append(name)


V_TOP, V_LOW = 253.0, 216.0
I_IN_230, I_IN_115 = 0.4, 0.6
EFF = 0.79
IN_FUSE, K70, I2T_MELT = 1.0, 0.92, 2.2

# ---- steady state
i_full_load_216 = I_IN_230 * 230.0 / V_LOW           # the sheet's 230 Vac figure scaled to the span bottom: an upper bound (power input constant)
cap70 = IN_FUSE * K70
check("F301 carries the module at full load", cap70 >= i_full_load_216,
      "module input at 20 W and 216 V <= %.3f A (0.4 A at 230 Vac scaled by 230/216; the sheet's 0.6 A at 115 Vac is the low-line figure outside the span) against %.2f A x %.2f = %.2f A at 70 degC: %.0f %% of capacity"
      % (i_full_load_216, IN_FUSE, K70, cap70, 100 * i_full_load_216 / cap70))
p_out = 5.0 * 1.07
p_in = p_out / EFF
print("   actual 5 V load 1.07 A (the controller board's budget row): %.2f W out, %.2f W in at 79 %%, module loss %.2f W" % (p_out, p_in, p_in - p_out))

# ---- inrush integral against the fuse
VPK = V_TOP * math.sqrt(2)
R_SRC = 325.0 / 40.0                                  # 8.1 ohm: 40 A typical at 230 Vac (325 V crest), the record's reading
i_pk = VPK / R_SRC
print("   cold-start peak at 253 V: %.1f A with %.2f ohm of source resistance (40 A typical at 230 Vac)" % (i_pk, R_SRC))
for tag, r in (("no thermistor", R_SRC), ("RT301 fitted (10 ohm)", R_SRC + 10.0)):
    c_quarter = 2 * r * 0.25 * I2T_MELT / VPK ** 2
    c_all = 2 * r * I2T_MELT / VPK ** 2
    print("   %s: charging I2t = V^2 C / (2 R); a quarter of the fuse's 2.2 A2s allows C = %.0f uF, all of it %.0f uF" % (tag, c_quarter * 1e6, c_all * 1e6))
for c_uf in (22, 47, 100):
    i2t = VPK ** 2 * c_uf * 1e-6 / (2 * R_SRC)
    print("   assumed module input capacitance %3d uF: inrush I2t %.2f A2s = %.0f %% of the 2.2 A2s" % (c_uf, i2t, 100 * i2t / I2T_MELT))
print("   the module's input capacitance is not published: bring-up row M11 reads the integral and holds it to 0.55 A2s (a quarter of 2.2 A2s)")

# ---- clearing against F101 and the track
print("   clearing: 2.1 In = %.2f A within 30 min; 4 In = %.1f A in 0.095 to 5 s; 10 In = %.0f A in 10 to 150 ms; F101 (10 A, 500 A2s) carries 10 A without opening" % (2.1 * IN_FUSE, 4 * IN_FUSE, 10 * IN_FUSE))
print("   breaking capacity: UL 10 kA, CQC/TUV 5 kA at 250 VAC, against the 6 kA declared and about 680 A estimated at the board (independent-review.md, finding M1)")
KK, BETA = 226.0, 234.5
for tag, area in (("0.6 mm on 1 oz outer copper (35 um)", 0.6 * 0.035), ("0.6 mm on 0.5 oz inner copper (17.5 um)", 0.6 * 0.0175), ("1.0 mm on 1 oz outer copper", 1.0 * 0.035), ("1.5 mm on 1 oz outer copper", 1.5 * 0.035)):
    for tf in (135.0, 250.0):
        allow = KK ** 2 * area ** 2 * math.log((tf + BETA) / (70.0 + BETA))
        print("   track %-40s start 70 degC to %3.0f degC: withstands %.2f A2s" % (tag, tf, allow))
CLEAR_LOW, CLEAR_HIGH = I2T_MELT, 3 * I2T_MELT         # total clearing I2t not stated by the sheet: between the melting figure and an assumed 3 times it
allow_1mm = KK ** 2 * (1.0 * 0.035) ** 2 * math.log((135.0 + BETA) / (70.0 + BETA))
check("track withstands the clearing I2t at 1.0 mm", allow_1mm >= CLEAR_HIGH,
      "1.0 mm of 1 oz outer copper withstands %.1f A2s (70 to 135 degC, the laminate's lowest stated Tg) against %.1f to %.1f A2s clearing (the sheet gives the melting figure only; up to 3 times it is assumed for the arcing)" % (allow_1mm, CLEAR_LOW, CLEAR_HIGH))
allow_06 = KK ** 2 * (0.6 * 0.035) ** 2 * math.log((135.0 + BETA) / (70.0 + BETA))
print("   at 0.6 mm: %.2f A2s against %.1f to %.1f A2s: not met at the 135 degC end; the layout holds LINE_BR and LINE_MOD at 1.0 mm or wider on a 1 oz layer" % (allow_06, CLEAR_LOW, CLEAR_HIGH))

# ---- moisture
area_body = 2 * (52.4 * 27.2 + 52.4 * 24.0 + 27.2 * 24.0) * 1e-6     # m2, maker's 52.4 x 27.2 x 24 mm
q = (p_in - p_out) / area_body
for h in (8.0, 10.0):
    print("   module body %.4f m2, %.2f W loss: %.0f W/m2, surface rise about %.0f K above the enclosure air for h = %.0f W/m2K (natural convection with radiation, an assumed textbook range)" % (area_body, p_in - p_out, q, q / h, h))
print("   mains pin column to low-voltage pin column on the board: 45 mm (maker's Case 219A) against the declared 10 mm reinforced creepage: x4.5; AC/L to AC/N 20.8 mm")
print("\nSUMMARY: %d failing checks %s" % (len(fails), fails))
sys.exit(1 if fails else 0)
