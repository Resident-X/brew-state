"""Crystal load capacitors and start-up gain for the controller's HSE and LSE oscillators.

Every input is a datasheet figure, named beside it. Run: python3 -I b_oscillators.py
"""
import math

# ---- HSE: YXC YSX530GA 8 MHz, JLCPCB C115962 (maker datasheet "YSX530GA Glass Sealed", read 2026-10-29,
#      https://datasheet.lcsc.com/datasheet/pdf/ebcc38d6e2fe9beef0d4f07c78c8d1d4.pdf)
f_hse = 8e6
cl_hse = 20e-12            # catalogue listing C115962: "8MHZ ... 20PF" (load capacitance, 20 pF option of the datasheet's CL row)
esr_hse_max = 80.0         # datasheet ESR table, 8-16 MHz: 80 ohm max
c0_hse_max = 7e-12         # datasheet: shunt capacitance C0 7 pF max (YXC X50328MSB2GI, read 2026-10-29)
# DS12110 Rev 11 Table 131 (rev V section): Gmcritmax 1.5 mA/V
gm_max_hse = 1.5e-3
# ST AN4938 Rev 7 s4.1.2: PCB + MCU pin capacitance "10 pF can be used as a rough estimate" (a lump added to the series capacitance, the AN's form)
c_stray = 10e-12
c1 = c2 = 30e-12           # C414, C415: FH 0603CG300J500NT, C0G, +/-5 %, C1658 (20 pF, Samsung CL10C200JB8NNNC, before the review: it loaded the crystal to 14.6 pF)
tol = 0.05

def cl_eff(c1, c2, cs):
    return c1 * c2 / (c1 + c2) + cs

# Each node's own stray to ground adds to its capacitor: CL = (C1 + Cs1) (C2 + Cs2) / (C1 + Cs1 + C2 + Cs2).
# Pin: DS12110 Rev 11 Table 50 (rev Y) / Table 172 (rev V), CIO I/O pin capacitance 5 pF (typical), on each of the two pins.
# Board: signal-study.md section 3 (commit cdb3629e), field solve of the routed tracks, pads and vias over the plane (0.10 mm; 0.07 to 0.20 mm in the range):
#   HSE_IN 5.5 pF (3.8 to 6.9), HSE_OUT 4.1 pF (2.4 to 5.6); LSE_IN 2.7 pF (1.6 to 3.6), LSE_OUT 2.1 pF (1.2 to 2.9).
CIO = 5e-12

def cl_nodes(c1, c2, s1, s2):
    return (c1 + s1) * (c2 + s2) / (c1 + s1 + c2 + s2)

print("HSE")
s_in, s_out = CIO + 5.5e-12, CIO + 4.1e-12
print("  node strays: pin 5 pF + board 5.5 pF = %.1f pF on HSE_IN, 5 + 4.1 = %.1f pF on HSE_OUT (the AN's lumped 10 pF stands for about half the per-node figure)" % (s_in * 1e12, s_out * 1e12))
s_mean = (s_in + s_out) / 2
print("  C1=C2 needed for CL=20 pF: C = 2 CL - mean stray = %.1f pF (mean stray %.1f pF); 20 pF fitted before the review gave CL %.2f pF, 30 pF gives %.2f pF"
      % ((2 * cl_hse - s_mean) * 1e12, s_mean * 1e12, cl_nodes(20e-12, 20e-12, s_in, s_out) * 1e12, cl_nodes(c1, c2, s_in, s_out) * 1e12))
nom = cl_nodes(c1, c2, s_in, s_out)
lo = cl_nodes(c1 * (1 - tol), c2 * (1 - tol), CIO + 3.8e-12, CIO + 2.4e-12)
hi = cl_nodes(c1 * (1 + tol), c2 * (1 + tol), CIO + 6.9e-12, CIO + 5.6e-12)
print("  CL nominal %.2f pF; caps -5%% with the board strays at their low end %.2f pF; +5%% at the high end %.2f pF (crystal CL 20 pF)" % (nom * 1e12, lo * 1e12, hi * 1e12))
assert abs(nom - cl_hse) < 0.5e-12 and abs(lo - cl_hse) < 2.5e-12 and abs(hi - cl_hse) < 2.5e-12
w = 2 * math.pi * f_hse
gm_crit = 4 * esr_hse_max * w ** 2 * (c0_hse_max + cl_hse) ** 2
print("  gm_crit (crystal) = 4*ESRmax*(2*pi*f)^2*(C0max+CL)^2 = %.3f mA/V" % (gm_crit * 1e3))
print("  limit Gmcritmax = %.1f mA/V, ratio limit/gm_crit = %.2f, pass=%s" % (gm_max_hse * 1e3, gm_max_hse / gm_crit, gm_crit <= gm_max_hse))
# largest total load (C0max + CL) the MCU can start for this ESR
cmax = math.sqrt(gm_max_hse / (4 * esr_hse_max * w ** 2))
print("  largest (C0+CL) the MCU can start at ESRmax: %.1f pF -> CL may rise to %.1f pF" % (cmax * 1e12, (cmax - c0_hse_max) * 1e12))
print("  CL at the high corner (%.2f pF) gives gm_crit %.3f mA/V" % (hi * 1e12, 4 * esr_hse_max * w ** 2 * (c0_hse_max + hi) ** 2 * 1e3))

# ---- LSE: Seiko Epson FC-135 12.5 pF, JLCPCB C32346 (Q13FC13500004, maker sheet read 2026-10-29,
#      https://datasheet.lcsc.com/datasheet/pdf/d4d1bd2e87b2e72a8e8e7fe7d590f4c0.pdf)
f_lse = 32768.0
cl_lse = 12.5e-12
esr_lse_max = 70e3         # R1 max 70 kohm
c0_lse_typ = 1.0e-12       # C0 typ 1 pF -- the sheet gives no maximum
# DS12110 Rev 11 Table 132: Gmcritmax by LSEDRV[1:0]
gm_lse = {"00 low": 0.5e-6, "01 medium low": 0.75e-6, "10 medium high": 1.7e-6, "11 high": 2.7e-6}
c1l = c2l = 18e-12         # C416, C417: Samsung CL10C180JB8NNNC, C0G, +/-5 %, C1647 (4.7 pF before the review: CL 9.5 pF). Y402, C416, C417 are NOT FITTED (do not populate)
print("LSE (Y402, C416 and C417 are not fitted: no function of the machine uses the 32.768 kHz clock and the start-up margin below cannot be shown; the figures are for a crystal fitted by hand)")
sl_in, sl_out = CIO + 2.7e-12, CIO + 2.1e-12
print("  node strays: pin 5 pF + board 2.7 pF = %.1f pF on LSE_IN, 5 + 2.1 = %.1f pF on LSE_OUT" % (sl_in * 1e12, sl_out * 1e12))
sl_mean = (sl_in + sl_out) / 2
print("  C1=C2 needed for CL=12.5 pF: C = 2 CL - mean stray = %.1f pF; 4.7 pF gave CL %.2f pF; 18 pF gives %.2f pF" % ((2 * cl_lse - sl_mean) * 1e12, cl_nodes(4.7e-12, 4.7e-12, sl_in, sl_out) * 1e12, cl_nodes(c1l, c2l, sl_in, sl_out) * 1e12))
print("  CL with 18 pF: nominal %.2f pF; at -5 %% with the low board strays %.2f pF; at +5 %% with the high %.2f pF" % (cl_nodes(c1l, c2l, sl_in, sl_out) * 1e12, cl_nodes(c1l * .95, c2l * .95, CIO + 1.6e-12, CIO + 1.2e-12) * 1e12, cl_nodes(c1l * 1.05, c2l * 1.05, CIO + 3.6e-12, CIO + 2.9e-12) * 1e12))
assert abs(cl_nodes(c1l, c2l, sl_in, sl_out) - cl_lse) < 0.5e-12
wl = 2 * math.pi * f_lse
gmc = 4 * esr_lse_max * wl ** 2 * (c0_lse_typ + cl_lse) ** 2
print("  gm_crit at C0 typ 1.0 pF, CL 12.5 pF, ESR 70 kohm = %.3f uA/V" % (gmc * 1e6))
for k, v in gm_lse.items():
    cmx = math.sqrt(v / (4 * esr_lse_max * wl ** 2))
    print("  LSEDRV %-15s Gmcritmax %.2f uA/V: ok=%s ; largest (C0+CL) %.2f pF -> C0 may be up to %.2f pF at CL 12.5" % (
        k, v * 1e6, gmc <= v, cmx * 1e12, (cmx - cl_lse) * 1e12))
print("  drive level: crystal maximum 0.5 uW (sheet); oscillator amplitude not stated in DS12110 -> not computable")
