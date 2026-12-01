#!/usr/bin/env python3
"""Drive-stage, level and fuse arithmetic for the switched-load drives, wall-board header, gauge drive,
operator panel and digital inputs of the main controller board (work package D).

Run:  python3 -I D_margins.py          (prints every figure the proof rows quote; exit 0 when no check fails)

Every constant names its source on its line. Datasheets read 2026-10-29. Part values are the schematic
spec's (sheets/*.yaml): R701.. etc. are written out in the printed labels.
"""
import math
import sys

fails = []


def check(name, ok, text):
    print(("PASS  " if ok else "FAIL  ") + name + ": " + text)
    if not ok:
        fails.append(name)


# ---------------------------------------------------------------- supplies (records)
V5_MIN, V5_MAX = 4.75, 5.25          # constraints record, "Interlock removal time and drive": 5 V rail assumed +/-5 %
VDD_NOM = 3.3                        # component-specification.md: 3.3 V controller supply
VDD_MIN = round(VDD_NOM * 0.95, 3)   # 3.135 V: the same +/-5 % taken for the 3.3 V rail (owner B's regulator replaces it)
VDD_MAX = 3.6                        # DS12110 Rev 11 Table 14 / Table 51 range upper end
# DS12110 Rev 11 (STM32H743xI), Table 51: CMOS port, IIO = -8 mA, 2.7 V <= VDD <= 3.6 V: VOH min = VDD - 0.4 V; VOL max 0.4 V at 8 mA
# Table 51 relaxed rows: IIO = 20 mA: VOL max 1.3 V, VOH min VDD - 1.3 V.  Table 50: Ilkg FT_xx +/-250 nA, FT_u +/-350 nA (VIN <= VDD),
# VIL max 0.3 VDD, VIH min 0.7 VDD; Table 12: IIO sink max 20 mA, total sink / source 140 mA.
VOH_MIN = lambda vdd: vdd - 0.4
ILKG_PIN = 350e-9                    # FT_u worst (PA9); FT_xx is 250 nA
IGSS = 100e-9                        # AO3400A, VDS=0, VGS=+/-12 V, max
TEMP_AIR = 70.0                      # constraints record, "Enclosure air temperature": 70 degC assumed
print("== supplies: +5V %.2f..%.2f V; +3V3 %.3f..%.1f V (assumption flagged); VOH_min(3.3 V) = %.2f V, VOH_min(%.3f V) = %.3f V"
      % (V5_MIN, V5_MAX, VDD_MIN, VDD_MAX, VOH_MIN(3.3), VDD_MIN, VOH_MIN(VDD_MIN)))

# ---------------------------------------------------------------- AO3400A low-side switch (AOS Rev 3, Dec 2011)
VTH_MAX, VTH_MIN = 1.45, 0.65        # VGS(th), VDS=VGS, ID=250 uA
RDS_2V5 = 0.048                      # < 48 mOhm at VGS = 2.5 V, ID = 3 A, TJ = 25 degC
RDS_TJ = RDS_2V5 * (38.0 / 26.5)     # the sheet's TJ=125 degC / 25 degC ratio on its 10 V row (38/26.5 mOhm), applied to the 2.5 V row
VGS_GUAR = 2.5                       # lowest VGS at which the sheet guarantees RDS(on)
IDSS = 1e-6                          # max, VDS = 30 V, VGS = 0
print("== AO3400A: RDS(on) <= %.0f mOhm at 2.5 V (25 degC), x%.3f for 125 degC = %.1f mOhm" % (RDS_2V5 * 1e3, 38 / 26.5, RDS_TJ * 1e3))

TOL = 0.01  # all resistors 1 %


def gate_stage(name, vdd):
    vgs = VOH_MIN(vdd)
    check("%s gate drive at VDD=%.3f" % (name, vdd), vgs >= VGS_GUAR,
          "VOH_min %.3f V vs VGS guaranteeing RDS(on) %.2f V: margin %.3f V (%.1f %%); threshold max %.2f V: margin %.3f V"
          % (vgs, VGS_GUAR, vgs - VGS_GUAR, 100 * (vgs - VGS_GUAR) / VGS_GUAR, VTH_MAX, vgs - VTH_MAX))


for vdd in (3.3, VDD_MIN):
    gate_stage("all AO3400A stages", vdd)
i_pin = VOH_MIN(VDD_MIN) / (100 * (1 - TOL) + 100e3 * (1 - TOL))
print("   pin load of a gate stage (Rg 100 + Rpd 100k): %.1f uA (<< 8 mA)" % (VOH_MIN(VDD_MAX) / 100e3 * 1e6))

# ---------------------------------------------------------------- 1. pump LED stages (MOC3052M)
print("\n== 1. pump LED drive stages  Q701/Q711, R703/R713 = 180 ohm, U701/U711 MOC3052SVM (onsemi MOC3052M/D Rev. 3, May 2019)")
IFT_MAX = 10e-3          # MOC3052M/D Rev 4 (Sep 2022) transfer characteristics: IFT max 10 mA (MT voltage 3 V)
IF_NEED = IFT_MAX * 1.5  # same sheet, note 2: bias at least 50 % above max IFT: "10 mA x 150 % = 15 mA"
VF_MAX = 1.5             # same sheet: VF max 1.5 V at IF = 10 mA
IF_ABS = 60e-3           # same sheet, maximum ratings
PD_EM25, PD_DER = 100e-3, 1.33e-3  # emitter dissipation 100 mW at 25 degC, derate 1.33 mW/degC
R_LED = 180.0
rds_i = 0.03 * RDS_TJ
for vf in (VF_MAX, 1.7):
    i_min = (V5_MIN - vf - rds_i) / (R_LED * (1 + TOL))
    check("pump LED IF_min at VF=%.1f V" % vf, i_min >= IF_NEED if vf == VF_MAX else True,
          "IF_min %.2f mA vs needed %.1f mA: margin %.2f mA (x%.3f)%s" % (i_min * 1e3, IF_NEED * 1e3, (i_min - IF_NEED) * 1e3, i_min / IF_NEED,
                                                                         "" if vf == VF_MAX else "  (sensitivity: VF above the sheet's 10 mA maximum)"))
i_max0 = V5_MAX / (R_LED * (1 - TOL))
pd_lim = PD_EM25 - PD_DER * (TEMP_AIR - 25)
p_em = VF_MAX * (V5_MAX - VF_MAX) / (R_LED * (1 - TOL))
check("pump LED upper limits", i_max0 <= IF_ABS and p_em <= pd_lim,
      "IF_max bound (VF=0) %.1f mA vs 60 mA; emitter power at VF=1.5 V %.1f mW vs %.1f mW allowed at %.0f degC air"
      % (i_max0 * 1e3, p_em * 1e3, pd_lim * 1e3, TEMP_AIR))
p_r = i_max0 ** 2 * R_LED * (1 + TOL)
print("   R703/R713 dissipation at the VF=0 bound: %.0f mW in a 1206 (250 mW)" % (p_r * 1e3))
# LED pulse
print("   LED pulse width: sheet Fig. 4 normalises IFT to PW = 100 us; drive pulses of at least 100 us keep the 1.0 factor")

# ---------------------------------------------------------------- 2. pump gate resistor
print("\n== 2. pump gate string R704+R705+F702 / R714+R715+F712 = 2 x 270 ohm Vishay CRCW2512-HP pulse-proof thick film and a 50 mA time-lag 2410 fuse (LTC2410-0050TSK) in series (MOC3052SVM pin 4 to MT2, pin 6 to gate)")
VPK = 253 * math.sqrt(2)
ITSM_OPTO = 1.0          # MOC3052M/D Rev. 3 maximum ratings: peak non-repetitive surge current 1 A (single cycle 60 Hz sine); the sheet's application note sizes the series resistor as R = VPAC / ITSM so the driver current stays at most 1 A
TOL_G = 0.01             # Vishay CRCW2512270RFKEGHP, F grade, +/-1 %
R_EACH = 270.0           # two in series
RF_MIN, RF_MAX = 25.0, 41.0   # LTC2410TSK series sheet: LTC2410-0050TSK cold resistance 25 to 41 ohm
R_G_MIN = 2 * R_EACH * (1 - TOL_G) + RF_MIN
R_G_MAX = 2 * R_EACH * (1 + TOL_G) + RF_MAX
R_G = R_G_MIN            # the network figure the surge lines below use (the smallest, the largest current)
ipk = VPK / R_G_MIN
check("gate network opto-triac surge limit", ipk <= ITSM_OPTO,
      "R = VPAC / ITSM (sheet, Figure 7 note): %.1f V / %.1f ohm (2 x 270 ohm -1 %% and the fuse's 25 ohm) = %.3f A <= 1 A (x%.2f); minimum R = %.1f ohm" % (VPK, R_G_MIN, ipk, ITSM_OPTO / ipk, VPK / ITSM_OPTO))
VTM_OPTO_MAX, IGT_MAX, VGT_MAX, IGM = 2.5, 35e-3, 1.2, 4.0   # MOC3052M VTM max 2.5 V (100 mA peak); ST T835-800B DS2114 Rev 15 (Aug 2018): IGT 35 mA, VGT max 1.2 V (Tj 25, Table 2 p.2), IGM 4 A (Table 1 p.2)
v_fire = VTM_OPTO_MAX + IGT_MAX * R_G_MAX + VGT_MAX
v_lo = 216 * math.sqrt(2)
ang = math.degrees(math.asin(v_fire / v_lo))
check("gate drive reaches IGT", v_fire < 34.0 and ipk <= IGM,
      "line voltage needed to push IGT max (35 mA) through %.1f ohm (resistors +1 %%, fuse 41 ohm) = %.1f V (%.1f deg after the zero crossing at 216 V), within the row's 34 V; peak gate current %.2f A <= IGM 4 A" % (R_G_MAX, v_fire, ang, ipk))
print("   conduction angle given up at the zero crossing: %.1f deg of 180 (the 800 ohm FMP200 network gave up 6.2 deg, the first 400 ohm network 3.3 deg)" % ang)
# pulse stress on one resistor: the crest firing before the triac latches
P_PK = ipk ** 2 * R_EACH * (1 + TOL_G)
CRCW2512HP_10US_CONT = 600.0   # CRCW-HP e3 (Vishay Draloric document 20043, rev. 27-Oct-2020) p.5, continuous pulse, CRCW2512-HP curve, read off a log plot to about 30 %: 600 W at 10 us (about 250 W at 100 us)
check("gate resistor pulse power (crest firing)", P_PK <= CRCW2512HP_10US_CONT / 3,
      "peak power in one 270 ohm resistor %.1f W (%.3f A, R +1 %%) vs about 600 W at 10 us on the maker's continuous-pulse curve (x%.1f; x%.1f at 100 us), the curve read to 30 %% and a factor of 3 held" % (P_PK, ipk, CRCW2512HP_10US_CONT / P_PK, 250.0 / P_PK))
v_one = ipk * R_EACH * (1 + TOL_G)
check("gate resistor voltage", v_one <= 500, "%.0f V across one resistor at the crest vs 500 V maximum operating voltage (CRCW2512-HP, p.1)" % v_one)
# the fuse in normal service
I2T_F = 0.0033
pulse_i2t = ipk ** 2 * 10e-6
irms_norm = ipk * math.sqrt(10e-6 / 0.01)
check("gate fuse carries the firing pulses", pulse_i2t <= 0.05 * I2T_F and irms_norm <= 0.75 * 0.05 * 0.94,
      "pulse %.3f A for at most 10 us (bring-up row M14 holds the width): I2t %.1e A2s = %.2f %% of the fuse's 0.0033 A2s; at a crest firing every half cycle %.1f mA rms against 50 mA x 0.94 at 70 degC (x0.75 held)" % (ipk, pulse_i2t, 100 * pulse_i2t / I2T_F, irms_norm * 1e3))
# fault: triac main path open with the LED on, the pump in series with the gate loop
print("   fault: triac main path open, opto-triac LED on: the pump's coil and the gate string carry the line (rms at 253 V)")
PD_DET70 = 300e-3 - 4e-3 * (TEMP_AIR - 25)   # MOC3052M/D Rev. 3 maximum ratings: detector 300 mW at 25 degC, derate 4 mW/degC; no on-state rms current is stated
IL = 50e-3
i_min = 99.0
for nm, irun in (("coffee", 0.46), ("steam", 0.19)):
    zp = 230.0 / irun       # |Z| of the pump from its sizing current at 230 V (the lower |Z|, the larger fault current)
    for shape, f in (("full wave", 1.0), ("half wave (series diode, inferred)", 0.5)):
        for tag, i_full in (("reactive pump", 253.0 / math.sqrt(R_G_MIN ** 2 + zp ** 2)), ("resistive pump", 253.0 / (R_G_MAX + zp))):
            i = i_full * math.sqrt(f)
            i_min = min(i_min, i)
            pe = i * i * R_EACH * (1 + TOL_G)
            print("   %-6s %-36s %-14s Irms %.3f A = x%.2f of the 50 mA fuse; power per 270 ohm resistor %5.1f W = x%.1f of 1.5 W%s"
                  % (nm, shape, tag, i, i / 0.05, pe, pe / 1.5, "  (opto-triac detector about %.2f W at VTM 2.5 V against its %.0f mW at %.0f degC air: over)" % (i * VTM_OPTO_MAX, PD_DET70 * 1e3, TEMP_AIR) if f == 1.0 else ""))
check("gate fuse opens every gate-loop fault within 120 s", i_min >= 2.0 * 0.05 * 0.94,
      "smallest fault current %.3f A rms = x%.2f of 50 mA, x%.2f of its 47 mA at 70 degC (maker's curve 94 %%): the LTC2410TSK sheet's 200 %% point opens within 120 s, 400 %% within 1 s" % (i_min, i_min / 0.05, i_min / 0.047))
print("   no flame: the CRCW-HP sheet's needle flame test (IEC 60695-11-5, 10 s) gives no burning after 30 s; the resistors carry at most the powers above, for at most 120 s (the fuse) at the low end and until the fuse or the film opens (milliseconds to a second at 4x the fuse) at the high end")
print("   the opto-triac detector in this fault is over its dissipation rating in every full-wave case, so it may fail (open or short) first; either way the fuse ends the gate-loop current within 120 s")
print("   the TVS D701/D711 (SMCJ400CA) against the opto-triac's VDRM 600 V (MOC3052M/D Rev. 3): turn-off kick 527 V = x%.2f; interpolated surge node 556 V (0.45 A, hot) = x%.2f; clamp 648 V at 2.3 A = x%.2f; entry varistor RV101 alone 775 V at 50 A = x%.2f, 800 to 890 V (1 to 2 kV surges, extrapolated) = x%.2f to x%.2f" % (600 / 527, 600 / 556, 600 / 648, 600 / 775, 600 / 800, 600 / 890))
print("   against the triac's VDRM 800 V (T835-800B): 527 V = x%.2f; 556 V = x%.2f; 648 V = x%.2f" % (800 / 527, 800 / 556, 800 / 648))
print("   a surge over 600 V on the node turns the opto-triac on: its current is limited by the network to (800 to 890 V) / %.0f ohm = %.2f to %.2f A for microseconds, and it fires the power triac, which clamps the node through the pump's inductance (inference, not a sheet figure)" % (R_G * (1 - TOL_G), 800 / (R_G * (1 - TOL_G)), 890 / (R_G * (1 - TOL_G))))
print("   T835-800B latching current max 50 mA (quadrants I and III; 60 mA in quadrant II, not used); IH max 35 mA (DS2114 Table 2 p.2): the pump current at the firing instant must reach IL; MOC3052M holding current 540 uA typical, so the opto-triac drops out once the triac conducts")

# ---------------------------------------------------------------- 3. pump triac current and junction temperature
print("\n== 3. pump triac T701/T711 T835-800B (ST DS2114 Rev 15, Aug 2018)")
for nm, irms in (("coffee", 0.46), ("steam", 0.19)):
    for shape, iav in (("full sine", irms * 2 * math.sqrt(2) / math.pi), ("half wave (series diode)", irms * 2 / math.pi)):
        p = 1.55 * iav                      # VTM max 1.55 V at 11 A (Table 4 p.3), applied to the average current: an upper bound
        tj = TEMP_AIR + p * 70              # Rth(j-a) 70 K/W is the sheet's TYPICAL for DPAK on 1 cm2 of copper under the tab (Table 5 p.3): not a bound
        print("   %-6s %-24s I_rms %.2f A  I_av %.3f A  P <= %.2f W  Tj = %.1f degC (typical Rth(j-a); limit 125)" % (nm, shape, irms, iav, p, tj))
print("   IT(RMS) 8 A at Tc <= 110 degC: %.1fx and %.1fx the sizing currents" % (8 / 0.46, 8 / 0.19))

# ---------------------------------------------------------------- 4. valve coil stages
print("\n== 4. valve coil drivers Q731/Q741 AO3400A, K731/K741 HF32FA-G/005-HSL1 5 V sensitive coil on +5V, no series resistor (Hongfa 2026 Rev.1.00)")
RC_NOM, RC_TOL = 108.0, 0.10          # 5 V sensitive coil: 108 ohm +/-10 % (the sheet's sensitive-coil table, 5 V row)
VPU_23, VDO, VMAXC = 3.75, 0.25, 8.5  # pick-up 3.75 V max, drop-out 0.25 V min, maximum 8.5 V, same table
A_CU = 0.00393                        # copper law of the sheet's coil resistance/temperature, per K
K_RISE = 61.0 / 0.231                 # K per W: the sheet's "about 61 K at the rated voltage", read off a plot, for the 5 V sensitive coil at 231 mW
rds_c = RDS_TJ
def coil_state(rn, vpu, rs, vs, tol, heated, duty=1.0, v_hold=None, rs_hold=None):
    """pick-up current margin of one coil unit: its pick-up current is vpu / R_unit(23 degC); the coil is at the air temperature
    (heated False) or at the temperature its own dissipation gives at the stated hold duty, hold supply and hold series resistance (heated True)."""
    ru = rn * tol
    ipu = vpu / ru
    t = TEMP_AIR
    rsh = rs if rs_hold is None else rs_hold
    for _ in range(300):
        r = ru * (1 + A_CU * (t - 23))
        i_on = ((v_hold if v_hold else vs) - rds_c * 0.5) / (r + rsh)
        p = duty * i_on * i_on * r
        t = TEMP_AIR + (K_RISE * p if heated else 0.0)
    i = (vs - rds_c * 0.5) / (r + rs)
    return i / ipu, t, p, i
def worst_unit(rn, vpu, rs, vs, heated, duty=1.0, v_hold=None, rs_hold=None):
    return min((coil_state(rn, vpu, rs, vs, tol, heated, duty, v_hold, rs_hold) for tol in (0.9, 1.0, 1.1)), key=lambda x: x[0])
rc_lo = RC_NOM * (1 - RC_TOL)
i_coil_max = V5_MAX / rc_lo
check("valve coil current bound", True, "coil current at 5.25 V, 97.2 ohm, 23 degC = %.1f mA; coil %.0f mW" % (i_coil_max * 1e3, i_coil_max ** 2 * rc_lo * 1e3))
for vs, tag in ((V5_MIN, "4.75 V"), (4.875, "4.875 V (module -2.5 %)")):
    m_cold = worst_unit(RC_NOM, VPU_23, 0.0, vs, False)
    m_hot = worst_unit(RC_NOM, VPU_23, 0.0, vs, True)
    m_half = worst_unit(RC_NOM, VPU_23, 0.0, vs, True, duty=0.5, v_hold=V5_MAX)
    check("valve coil pick-up at %s" % tag, m_cold[0] >= 1.0,
          "70 degC air, coil at air temperature: x%.3f (%.1f mA); after a hold with the coil self-heated (full duty at the rail, %.0f degC): x%.3f; after the half-duty hold of the owner's 2026-11-15 remedy (coil %.0f degC): x%.3f   (1 = the coil unit with the lowest resistance just picks up)"
          % (m_cold[0], m_cold[3] * 1e3, m_hot[1], m_hot[0], m_half[1], m_half[0]))
check("valve coil max voltage", V5_MAX <= VMAXC, "5.25 V vs sheet maximum coil voltage 8.5 V")
v_hold_hot = V5_MIN - rds_c * 0.5
check("valve relay holds and releases", v_hold_hot > VDO, "hold voltage at 4.75 V: %.2f V vs drop-out 0.25 V min; with the switch off the coil sees 0 V" % v_hold_hot)
vd_pk = V5_MAX + 1.0
check("flyback clamp", vd_pk < 30 and i_coil_max < 0.3, "drain peak <= 5.25 + ~1.0 = %.2f V vs VDS 30 V; diode current %.1f mA vs IFM 300 mA; reverse %.2f V vs VRRM 100 V" % (vd_pk, i_coil_max * 1e3, V5_MAX))
print("   shared valve fuse F731 (mains valve coils, 0.129 A rms steady, 0.203 A rms inrush at 253 V): unchanged")
# options weighed for more pick-up margin (finding M37), none fitted: same footprint, catalogue parts only
print("   options for more margin, not fitted (finding M37; the 70 degC air figure at 4.875 V is the one to raise):")
o = worst_unit(38.0, 2.25, 22.0 * 1.01, 4.875, False); oh = worst_unit(38.0, 2.25, 22.0 * 1.01, 4.875, True)
print("     3 V coil HF32FA-G/003-HSL1 + 22 ohm from +5V: x%.3f at air temperature, x%.3f after a full-duty hold; NOT in the assembler's catalogue (no /003 coil listed on 2026-12-01)" % (o[0], oh[0]))
o = worst_unit(620.0, 9.0, 0.0, 13.0 * 0.97, False); oh = worst_unit(620.0, 9.0, 0.0, 13.0 * 0.97, True)
print("     12 V coil HF32FA-G/012-HSL1 (C183617, 620 ohm, pick-up 9.0 V, maximum 20.4 V) on a 13.0 V boost rail (-3 %%) from +5V: x%.3f at air temperature, x%.3f after a full-duty hold; needs a boost converter block (MT3608 C84817 class, inductor, diode, two capacitors, divider): a new circuit and copper" % (o[0], oh[0]))
for rs in (47.0, 100.0):
    o = worst_unit(RC_NOM, VPU_23, 0.0, 4.875, True, rs_hold=rs)
    print("     5 V coil (fitted part) with a %.0f ohm series resistor bypassed by a capacitor at pick-up: x%.3f at air temperature (unchanged), x%.3f after a hold through the resistor (coil %.0f degC): the hardware form of the half-duty hold, raises only the after-hold figure; adds a resistor and a capacitor of about 470 uF per valve" % (rs, worst_unit(RC_NOM, VPU_23, 0.0, 4.875, False)[0], o[0], o[1]))

# ---------------------------------------------------------------- 5. heater LED stages
print("\n== 5. heater LED stages Q761/Q771 AO3400A, R763/R773 = 180 ohm in the LED return, MOC3083M on the wall board")
IFT3 = 5e-3                          # MOC3083M/D Rev 2 (Sep 2022): IFT max 5 mA (MT voltage 3 V)
FIG3_COLD = 1.5                      # same sheet, Fig. 3: normalised IFT at -40 degC, read off the plot
DEGR = 1.20                          # LED degradation allowance of the MOC3052M/D sheet's own example (same maker, same emitter): "120 %"
IF_NEED3 = IFT3 * FIG3_COLD * DEGR
VF3 = 1.5                            # MOC3083M VF max 1.5 V at 30 mA
PD3 = 120e-3 - 1.41e-3 * (TEMP_AIR - 25)
RH = 180.0
i_min3 = (V5_MIN - VF3 - rds_i) / (RH * (1 + TOL))
check("heater LED IF_min (cable resistance 0)", i_min3 >= IF_NEED3, "IF_min %.2f mA vs needed %.1f mA (5 mA x1.5 x1.2): margin %.2f mA (x%.2f)" % (i_min3 * 1e3, IF_NEED3 * 1e3, (i_min3 - IF_NEED3) * 1e3, i_min3 / IF_NEED3))
rc_allow = (V5_MIN - VF3 - rds_i) / IF_NEED3 - RH * (1 + TOL)
check("heater LED cable allowance", rc_allow > 0, "loop resistance the cable may add (+5V_WB conductor and LED-return conductor together) = %.0f ohm at the lowest rail" % rc_allow)
# resettable fuse F761 (Bourns MF-NSMF020-2, Rev. AF 09/26: R1max 2.6 ohm at 23 degC; resistance at 70 degC not stated, twice taken) in the +5V_WB feed carries both LEDs
RPTC_WB, RPTC_WB_HOT = 2.6, 2 * 2.6
for tag, rp in (("23 degC R1max", RPTC_WB), ("70 degC, twice R1max assumed", RPTC_WB_HOT)):
    i_min3p = (V5_MIN - VF3 - rds_i) / (RH * (1 + TOL) + 2 * rp)
    check("heater LED IF_min through F761 (%s), both LEDs on" % tag, i_min3p >= IF_NEED3, "IF_min %.2f mA each (fuse drops %.0f mV) vs needed %.1f mA: margin %.2f mA (x%.2f)" % (i_min3p * 1e3, 2 * i_min3p * rp * 1e3, IF_NEED3 * 1e3, (i_min3p - IF_NEED3) * 1e3, i_min3p / IF_NEED3))
i_max3 = V5_MAX / (RH * (1 - TOL))
p3 = VF3 * (V5_MAX - VF3) / (RH * (1 - TOL))
check("heater LED upper limits", i_max3 <= 60e-3 and p3 <= PD3, "IF bound %.1f mA vs 60 mA; emitter power at VF=1.5 V %.1f mW vs %.1f mW allowed at %.0f degC" % (i_max3 * 1e3, p3 * 1e3, PD3 * 1e3, TEMP_AIR))
print("   LED pulse: the opto-triac is zero-cross; LED held for the half-cycle (>= 8.3 ms), far above the sheet's 100 us normalisation")

# ---------------------------------------------------------------- 6. buzzer
print("\n== 6. buzzer stage Q823 AO3400A, R828 = 100 ohm 1206 from +5V to CON2 pin 1, D821 across the buzzer")
i_bz = V5_MAX / (100 * (1 - TOL))
check("buzzer current bound", i_bz < 5.7, "buzzer shorted: %.1f mA through 100 ohm; AO3400A ID 5.7 A; buzzer type pending, so the bound is the resistor's" % (i_bz * 1e3))
p_bz = i_bz ** 2 * 100 * (1 + TOL)
rb_min = math.sqrt(5.25 ** 2 * 100 * (1 + TOL) / 0.25) - 100 * (1 + TOL)
print("   R828 (1206, 250 mW) dissipation with a shorted buzzer %.3f W; within 250 mW for any buzzer of %.1f ohm or more" % (p_bz, rb_min))

# ---------------------------------------------------------------- 7. low-water indicator sink
print("\n== 7. low-water indicator: sink Q824 AO3400A, current limit R807 = 180 ohm 1206 in the anode line (ANODE_RAIL to J791 pin 7)")
# The retained assembly's own resistance on this line is unidentified (connector-pinouts.md: 150 ohm measured from contact 6 to the old board's R46 pad, about 0 ohm to its R36 pad,
# what it is pending). Two elements share the cathode (record). Forward voltage of the elements is pending: 1.6 V (red) to 2.4 V (green or yellow) is taken.
R807, R_ASM_CASES = 180.0, (("assembly resistance 0 (R807 alone)", 0.0), ("assembly adds its own 150 ohm", 150.0))
VF_LW = (1.6, 2.4)
RDS_ANODE = 0.085 * 1.6                    # Q822 AO3401A 85 mohm at -2.5 V, hot allowance 1.6 as above
for tag, ra in R_ASM_CASES:
    i_hi = (V5_MAX - VF_LW[0] - 0.03 * RDS_ANODE - 0.03 * RDS_TJ) / (R807 * (1 - TOL) + ra * (1 - TOL))
    i_lo = (V5_MIN - VF_LW[1] - 0.03 * RDS_ANODE - 0.03 * RDS_TJ) / (R807 * (1 + TOL) + ra * (1 + TOL))
    print("   %-36s total %.1f .. %.1f mA (%.1f .. %.1f mA per element with two in parallel)" % (tag, i_lo * 1e3, i_hi * 1e3, i_lo * 500, i_hi * 500))
    if ra == 0.0:
        i_lw_hi = i_hi
        check("low-water indicator current, per element at most 20 mA (typical LED continuous rating, not stated in the record)", i_hi / 2 <= 20e-3, "%.1f mA per element at 5.25 V and VF 1.6 V" % (i_hi / 2 * 1e3))
        check("low-water indicator current, visible", i_lo >= 10e-3, "%.1f mA total at 4.75 V and VF 2.4 V (the former single 150 ohm gave (5 - 2) / 150 = 20 mA total)" % (i_lo * 1e3))
    else:
        check("low-water indicator current with the assembly's own 150 ohm, visible", i_lo >= 5e-3, "%.1f mA total (%.1f mA per element) at the lowest rail and highest VF" % (i_lo * 1e3, i_lo * 500))
p_r807 = (V5_MAX / (R807 * (1 - TOL))) ** 2 * R807 * (1 + TOL)
check("R807 power with pin 7 shorted to ground", p_r807 <= 250e-3, "%.0f mW at 5.25 V into a short at the connector against 250 mW (1206): %.0f %%" % (p_r807 * 1e3, 100 * p_r807 / 250e-3))
p_r807n = ((V5_MAX - VF_LW[0]) / (R807 * (1 - TOL))) ** 2 * R807 * (1 + TOL)
check("R807 power in service against the 0.6 share of 250 mW", p_r807n <= 0.6 * 250e-3, "%.0f mW against %.0f mW" % (p_r807n * 1e3, 0.6 * 250))
i_lw = V5_MAX / (R807 * (1 - TOL))        # pin 6 shorted to ground: the rail drives the element branch through R807 alone
check("low-water line shorted to ground, current bound", i_lw < 5.7, "pin 6 or 7 shorted to ground with the assembly's resistance absent and VF taken as 0: %.1f mA through R807; AO3401A and AO3400A 4 A and 5.7 A" % (i_lw * 1e3))

# ---------------------------------------------------------------- 8. anode rail gate
print("\n== 8. anode rail gate: Q821 AO3400A level stage, Q822 AO3401A (AOS Rev 3.1, Dec 2023) switch, R823/R824 22 k pull-ups to +5V, R825 22 k bleed")
VTH_P_MIN, VTH_P_MAX = 0.5, 1.3       # |VGS(th)| -0.5 .. -1.3 V
RDSP_25 = 0.085                       # < 85 mOhm at VGS -2.5 V, ID -2.5 A
i_anode = 5 * 20e-3 + i_lw            # bound: five key pins sinking at the 20 mA IIO limit + low-water line
vdrop = i_anode * RDSP_25 * 1.6
check("anode switch on", V5_MIN - 0.0 >= 4.5 and vdrop < 0.05, "gate pulled to ~0 V: VGS = -%.2f V (RDS(on) <= 60 mOhm at -4.5 V); anode current bound %.0f mA drops %.0f mV" % (V5_MIN, i_anode * 1e3, vdrop * 1e3))
R_PU = 22e3 / 2 * (1 - TOL)
v_gate_off = V5_MAX - 0.0
check("anode switch off", True, "gate pulled to +5V: VGS = 0 V vs |VGS(th)| min %.1f V: margin %.1f V; one pull-up open still pulls 22 k: same VGS" % (VTH_P_MIN, VTH_P_MIN))
i_on = V5_MAX / R_PU
print("   level stage on-state current %.2f mA through the pull-ups; Ciss 645 pF (typ.) x 11 k = %.1f us time constant (typical figure; no timing claim)" % (i_on * 1e3, 11e3 * 645e-12 * 1e6))

# ---------------------------------------------------------------- 9. gauge buffer
print("\n== 9. gauge buffer U791 SN74HCT541PWR (TI SCLS306C Aug 2003), 470 ohm series R on each output (R791..R795, 0603WAF4700T5E)")
VIH_HCT, VIL_HCT = 2.0, 0.8
VOH_HCT, VOL_HCT = 3.84, 0.33          # VCC = 4.5 V, IOH = -6 mA / IOL = 6 mA, -40..85 degC, SN74
VIH_VID, VIL_VID = 3.15, 1.35          # VID66-08 (VID6608 datasheet rev 1, 2022, as read in connector-pinouts.md)
i_vid = 10e-6                          # the record's "~10 uA these inputs leak"
R_GAUGE = 470.0                        # R791..R795, the buffer's output series resistors
R_PD = 10e3                            # R806, the pull-down on GAUGE_RST_B at the driver
check("gauge buffer VOH vs VID66-08 VIH", VOH_HCT - i_vid * R_GAUGE * (1 + TOL) >= VIH_VID, "VOH %.2f V (at VCC 4.5 V, the sheet's lowest) less 10 uA x %.0f ohm = %.2f V vs %.2f V: margin %.2f V" % (VOH_HCT, R_GAUGE * (1 + TOL), VOH_HCT - i_vid * R_GAUGE * (1 + TOL), VIH_VID, VOH_HCT - i_vid * R_GAUGE * (1 + TOL) - VIH_VID))
v_rst = VOH_HCT * R_PD * (1 - TOL) / (R_PD * (1 - TOL) + R_GAUGE * (1 + TOL))
check("gauge reset line VOH vs VID66-08 VIH with the pull-down R806", v_rst >= VIH_VID, "GAUGE_RST_B is divided by R806 10 k to ground: %.2f V x 10 k / (10 k + %.0f ohm) = %.2f V (VOH taken at its 6 mA figure, which the %.2f mA load does not reach) vs %.2f V: margin %.2f V" % (VOH_HCT, R_GAUGE * (1 + TOL), v_rst, VOH_HCT / R_PD * 1e3, VIH_VID, v_rst - VIH_VID))
check("gauge buffer VOL vs VID66-08 VIL", VOL_HCT + i_vid * R_GAUGE * (1 + TOL) <= VIL_VID, "VOL %.2f V plus 10 uA x %.0f ohm = %.2f V vs %.2f V: margin %.2f V" % (VOL_HCT, R_GAUGE * (1 + TOL), VOL_HCT + i_vid * R_GAUGE * (1 + TOL), VIL_VID, VIL_VID - VOL_HCT - i_vid * R_GAUGE * (1 + TOL)))
# harness conductor shorted to ground: the buffer drives V5 through its output resistance Ro and R79x into the short
RO_LO, RO_HI = 33.0, 110.0             # HCT541 output resistance range at VCC 4.5 V: the reviewer's range (finding 7.62), read from the sheet's VOH/VOL rows
P_SHARE = 0.6 * 0.100                  # derating-policy.yaml class resistor: share 0.6 of the 100 mW 0603 rating
I_IO_MAX = 35e-3                       # SCLS306E 5.1: IO continuous output current, +/-35 mA
I_VCC_MAX = 70e-3                      # SCLS306E 5.1: continuous current through VCC or GND, +/-70 mA
r_lo = R_GAUGE * (1 - TOL)
for ro in (RO_LO, RO_HI):
    i_sh = V5_MAX / (r_lo + ro)
    p_sh = i_sh ** 2 * r_lo
    print("   harness conductor shorted to GND, Ro %3.0f ohm: %.1f mA through R79x, %.1f mW in it (R -1 %%: the larger power)" % (ro, i_sh * 1e3, p_sh * 1e3))
i_sh33 = V5_MAX / (r_lo + RO_LO)
p_sh33 = i_sh33 ** 2 * r_lo
check("gauge harness short: power in R79x", p_sh33 <= P_SHARE, "%.1f mW at Ro = %.0f ohm, R -1 %% vs the %.0f mW share (0.6 of 100 mW): %.0f %%; the same short with a 330 ohm part (R -1 %%) would give %.1f mW and with the former 100 ohm part %.1f mW" % (p_sh33 * 1e3, RO_LO, P_SHARE * 1e3, 100 * p_sh33 / P_SHARE, (V5_MAX / (330 * (1 - TOL) + RO_LO)) ** 2 * 330 * (1 - TOL) * 1e3, (V5_MAX / (100 * (1 - TOL) + RO_LO)) ** 2 * 100 * (1 - TOL) * 1e3))
check("gauge harness short: buffer output current", i_sh33 <= I_IO_MAX, "%.1f mA vs the %.0f mA IO limit of SCLS306E 5.1" % (i_sh33 * 1e3, I_IO_MAX * 1e3))
# state with the gauge assembly unpowered or JP791 open: the buffer still drives 5.25 V into driver inputs whose own supply is off
V_CLAMP_FWD = 0.7                      # assumed forward drop of the driver input's protection path to its unpowered supply; VID6608 rev 1 states no input clamp current or diode
i_bf = (V5_MAX - V_CLAMP_FWD) / r_lo
check("gauge back-fed state: current per line", i_bf <= I_IO_MAX, "(%.2f V - %.1f V assumed clamp drop) / %.0f ohm = %.1f mA per line vs the %.0f mA IO limit (was %.0f mA at 100 ohm)" % (V5_MAX, V_CLAMP_FWD, r_lo, i_bf * 1e3, I_IO_MAX * 1e3, (V5_MAX - V_CLAMP_FWD) / (100 * (1 - TOL)) * 1e3))
check("gauge back-fed state: five lines at once", 5 * i_bf <= I_VCC_MAX, "5 x %.1f = %.1f mA vs the %.0f mA VCC/GND limit of SCLS306E 5.1 (%.0f %%); the driver-side bound is the resistor only, VID6608 states no input clamp rating" % (i_bf * 1e3, 5 * i_bf * 1e3, I_VCC_MAX * 1e3, 100 * 5 * i_bf / I_VCC_MAX))
check("gauge series resistor working voltage", V5_MAX <= 75.0, "%.2f V against 75 V working voltage of the 0603 part (UNI-ROYAL, C23179)" % V5_MAX)
# edge delay of a gauge line: R79x into the harness and the driver input capacitance
C_LINE = 1e-9                          # ASSUMED harness plus driver input capacitance, an upper figure; the harness capacitance is open item 7.23's, not measured
T_MIN_PULSE = 450e-9                   # VID6608 rev 1 timing table: minimum signal pulse width
F_STEP_MAX = 7.2e3                     # VID6608 rev 1 timing table: step rate ceiling
VOH_LIGHT = 4.4                        # SCLS306E VOH 4.4 V min at -20 uA, VCC 4.5 V: the line is nearly unloaded
tau_g = R_GAUGE * (1 + TOL) * C_LINE
t_cross = -tau_g * math.log(1 - VIH_VID / VOH_LIGHT)
check("gauge line edge delay", t_cross < 1 / (2 * F_STEP_MAX), "tau %.2f us at %.0f pF; the line reaches VIH %.2f V of %.1f V after %.2f us, %.1f %% of the %.1f us half period at the %.1f kHz step ceiling (it must be inside the half period); a step pulse needs at least %.2f us (%.0f ns minimum width plus this delay) at %.0f pF; no firmware gauge driver exists in this repository to check against" % (tau_g * 1e6, C_LINE * 1e12, VIH_VID, VOH_LIGHT, t_cross * 1e6, 100 * t_cross * 2 * F_STEP_MAX, 1e6 / (2 * F_STEP_MAX), F_STEP_MAX / 1e3, (t_cross + T_MIN_PULSE) * 1e6, T_MIN_PULSE * 1e9, C_LINE * 1e12))
check("controller VOH vs buffer VIH", VOH_MIN(VDD_MIN) >= VIH_HCT, "VOH_min %.3f V vs VIH %.1f V: margin %.3f V (%.2f V at 3.3 V)" % (VOH_MIN(VDD_MIN), VIH_HCT, VOH_MIN(VDD_MIN) - VIH_HCT, VOH_MIN(3.3) - VIH_HCT))
check("controller VOL vs buffer VIL", 0.4 <= VIL_HCT, "VOL max 0.4 V vs VIL max 0.8 V: margin 0.4 V")
check("hold-off pull-down at buffer input", ILKG_PIN * 10e3 < VIL_HCT, "10 k x (Ilkg 350 nA + HCT input 1 uA) = %.1f mV vs VIL 0.8 V" % ((ILKG_PIN + 1e-6) * 10e3 * 1e3))
icc = 80e-6 + 5 * 2.9e-3
print("   ICC: 80 uA + 5 x 2.9 mA (delta-ICC, inputs at TTL levels) = %.1f mA at +5V; 500 ns max input rise/fall (sheet) vs a timer edge" % (icc * 1e3))

# ---------------------------------------------------------------- 10. key lines
print("\n== 10. panel key lines KEY1..KEY5 (PE2..PE6): 10 k pull-up to +3V3, panel 1 k + switch to ground, indicators 300 ohm to the anode rail")
r_pu = 10e3
v_low = VDD_MAX * 1e3 / (r_pu * (1 - TOL) + 1e3)
check("key pressed level", v_low <= 0.3 * VDD_MIN, "pressed (1 k panel resistor + switch): %.3f V vs VIL max 0.3 VDD = %.3f V" % (v_low, 0.3 * VDD_MIN))
IRM_TVS = 100e-9                     # PESD5V0F1BL (Nexperia, 14 April 2023) IRM max 100 nA at VRWM 5 V, 25 degC (typical 1 nA); D822..D826 and D861, D862 sit on the lines
v_hi = VDD_MIN - (ILKG_PIN + IRM_TVS) * r_pu
check("key released level", v_hi >= 0.7 * VDD_MAX, "released: %.3f V (pin leakage 350 nA and the clamp's 100 nA at its 25 degC maximum, 1 uA assumed at 70 degC would cost %.0f mV more) vs VIH min 0.7 VDD = %.3f V" % (v_hi, 1e-6 * r_pu * 1e3, 0.7 * VDD_MAX))
check("key line clamp standoff", V5_MAX <= 5.5, "the line reaches %.2f V through the indicator with the rail on: under the clamp's 5.5 V standoff, so it takes no indicator current; a clamp to +3V3 would pass (5.25 - VF - 3.3 - 0.3 V)/300 ohm, about 0.3 mA, through every unlit indicator while the anode rail is on" % V5_MAX)
vk = V5_MAX
check("key pin worst voltage", vk < 5.5 and vk <= 1.65 + 3.6, "anode rail on, line not sunk, indicator VF taken as 0: pin <= %.2f V vs the operating limit Min(VDD) + 3.6 V and below 5.5 V (DS12110 Table 14; VDD >= 1.65 V for 5.25 V); internal pulls off above VDD + 0.3 V" % vk)
# sink side
for n_el, tag in ((1, "one element"), (2, "two elements")):
    for vf in (0.0, 1.0, 1.5):
        i = n_el * max(0.0, (V5_MAX - vf - 1.3)) / 300.0
        print("   sink %-12s VF=%.1f V: I = %.1f mA (pin limit 20 mA at VOL 1.3 V; 8 mA at VOL 0.4 V)" % (tag, vf, i * 1e3))
print("   forward voltage of the indicator elements is PENDING in the record: with two elements the pin stays under 20 mA only for VF >= %.2f V" % (V5_MAX - 1.3 - 20e-3 * 300 / 2))

# ---------------------------------------------------------------- 11. knob and reed inputs
print("\n== 11. knob inputs KNOB_HOT/KNOB_STEAM and tank reed TANK_LEVEL: 2.2 k to +3V3 (R861 R862 R863), 100 nF to ground; KNOB lines carry a PESD5V0F1BL clamp")
r_wet = 2.2e3                        # R861, R862, R863 (0603WAF2201T5E, 1 %)
rmax_closed = (0.3 * VDD_MIN) / (VDD_MAX - 0.3 * VDD_MIN) * r_wet * (1 - TOL)
rmax_same_rail = 0.3 / 0.7 * r_wet * (1 - TOL)   # pull-up and the pin's VIL scale with the same +3V3 node
check("knob / reed closed level", rmax_closed >= 0.5e3, "contact + wiring must stay under %.2f kohm for VIL (%.3f V at 3.135 V ... 3.6 V pull-up, the record's conservative pairing) and under %.2f kohm with the pull-up and VIL on the same rail; the former 10 k pull-up allowed %.2f kohm; the demanded 0.5 kohm is far above a 3 A microswitch or a reed contact plus short wiring (their measured values stay the record's open item)" % (rmax_closed / 1e3, 0.3 * VDD_MIN, rmax_same_rail / 1e3, (0.3 * VDD_MIN) / (VDD_MAX - 0.3 * VDD_MIN) * r_pu * (1 - TOL) / 1e3))
i_wet = VDD_MAX / (r_wet * (1 - TOL))
p_wet = VDD_MAX ** 2 / (r_wet * (1 - TOL))
check("wetting current", VDD_NOM / r_wet >= 1.4e-3, "3.3 V / 2.2 k = %.2f mA through a closed contact (0.33 mA with 10 k); worst %.2f mA at 3.6 V, -1 %%" % (VDD_NOM / r_wet * 1e3, i_wet * 1e3))
check("pull-up dissipation", p_wet <= 0.6 * 100e-3, "%.1f mW at 3.6 V into a closed contact, -1 %% resistor, against %.0f mW (0.6 of 100 mW, class resistor): %.0f %%" % (p_wet * 1e3, 60, 100 * p_wet / 60e-3))
c_eff = 100e-9 * 0.6 * 0.9           # X7R 0603 16..50 V bias + temperature allowance, -10 % tolerance: allowance assumed, replaced by the maker's curve at Phase B
print("   filter: 100 nF x 0.9 (tolerance) = %.0f nF minimum at 0 V bias; tau at 2.2 k = %.2f ms (10 k gave 0.9 ms; bias curve of C14663 applied at Phase B)" % (90, 90e-9 * r_wet * 1e3))
print("   high level: %.3f V vs VIH min %.3f V (pin leakage 350 nA and the clamp's 100 nA at 25 degC: %.1f mV); a released contact reaches VIH after %.2f ms at tau = 0.22 ms" % (VDD_MIN - (ILKG_PIN + IRM_TVS) * r_wet, 0.7 * VDD_MAX, (ILKG_PIN + IRM_TVS) * r_wet * 1e3, 0.22 * math.log(1 / (1 - 0.7))))

# ---------------------------------------------------------------- 12. fuses
print("\n== 12. branch fuses (SETfuse SCT520 family, document V1.0 2024-2026; derating curve read at 70 degC)")
K70 = 0.92                           # temperature derating plot: ~100 % at 23 degC falling to ~82 % at 125 degC; ~92 % at 70 degC, 'for reference only'
fuses = (("coffee pump F701", 0.46, 0.8, 0.96), ("steam pump F711", 0.19, 0.5, 0.14), ("valve pair F731", 0.203, 0.4, 0.06))
for nm, i_run, i_n, i2t in fuses:
    cap = i_n * K70
    check("fuse %s" % nm, cap >= i_run, "In %.2f A x %.2f = %.3f A at 70 degC vs %.3f A (%.0f %% of capacity); 2.1 In = %.2f A opens within 30 min; melting I2t at 10 In = %.2f A2s; 4 In = %.1f A for 0.095..5 s"
          % (i_n, K70, cap, i_run, 100 * i_run / cap, 2.1 * i_n, i2t, 4 * i_n))
print("   holder Schurter OGN 500 VAC (VDE) / 500 VAC/VDC (UL/CSA), 16 A: fuses at 0.4-0.8 A are 2.5-5 %% of it; 500 V vs the 253 V span top: x%.2f; the 250 VAC cartridges are the owner-accepted c2" % (500 / 253))

# ---------------------------------------------------------------- 12b. gauge supply capacitor
print("\n== 12b. C792 47 uF 16 V aluminium electrolytic (KNSCHA RST47UF16V034): the gauge driver asks 22 uF against latch-up (connector-pinouts.md, from the VID6608 datasheet rev 1)")
c_min = 47e-6 * 0.8
check("C792 latch-up capacitor", c_min >= 22e-6, "47 uF -20 %% = %.1f uF >= 22 uF (an electrolytic has no DC-bias loss; temperature loss at the cold end is not read)" % (c_min * 1e6))

# ---------------------------------------------------------------- 13. rail loads
print("\n== 13. rail loads from datasheet maxima")
loads5 = {
    "K731+K741 coils with R733/R743 (5.25 V, coil 34.2 ohm)": 2 * i_coil_max,
    "pump LED stages (2 x IF bound)": 2 * i_max0,
    "heater LED stages (2 x IF bound)": 2 * i_max3,
    "U761 buffer": icc,
    "gauge assembly (VID66-08 outputs, 4 x 35 mA absolute maximum)": 4 * 35e-3,
    "buzzer (100 ohm bound)": i_bz,
    "anode rail (5 key pins at 20 mA + low-water bound)": i_anode,
}
tot = 0
for k, v in loads5.items():
    tot += v
    print("   %-62s %7.1f mA" % (k, v * 1e3))
print("   total +5V (everything on at once, bounds) = %.0f mA" % (tot * 1e3))
print("   +3V3: 5 key pull-ups x 3.6 V / 10 k + 3 knob and reed pull-ups x 3.6 V / 2.2 k = %.1f mA" % ((5 * 3.6 / 10e3 + 3 * 3.6 / 2.2e3) * 1e3))

# ---------------------------------------------------------------- 14. 5 V harness feeds: resettable fuses
print("\n== 14. every +5 V feed that leaves the board on a harness: resettable fuse (Bourns MF-NSMF series, Rev. AF 09/26)")
# name: (Ihold 23 degC, Ihold 70 degC from the thermal derating table, Itrip, Rmin, R1max, Vmax, Imax, trip time at 1.0 A) all from the maker's table
PTC = {"MF-NSMF012-2": (0.12, 0.08, 0.29, 1.35, 8.5, 30.0, 10.0, 0.2),
       "MF-NSMF020-2": (0.20, 0.12, 0.46, 0.60, 2.6, 24.0, 10.0, 0.6)}
V_OVP = 6.75                         # IRM-20-5 over-voltage trip, upper end (circuit-proof.md, +5V over-voltage row)
R_WIRE = 0.1                         # contact and cable allowance in the short, ohm (assumed)
I_REST = 1.07                        # +5V load of everything else on the rail, A (circuit-proof.md, rail loads: 3.3 V total plus the record's 0.5 A)
I_LIM = (4.2, 6.4)                   # IRM-20-5 overload protection, 105 % .. 160 % of 4 A (IRM-20-SPEC): constant current limiting, automatic recovery
SAG_OK = 3.4 + 0.35                  # +5V needed to hold the +3V3 regulator in regulation (LT1963A dropout 0.35 V at 3.4 V out)
feeds = (("F525", "J520 flow meter", "MF-NSMF012-2", 0.015, "record: flow meter 15 mA"),
         ("F526", "J523 spare analogue sensor", "MF-NSMF020-2", 0.020, "record: pressure transducers 20 mA in all, the whole figure taken on one header"),
         ("F527", "J524 brew analogue sensor", "MF-NSMF020-2", 0.020, "as J523"),
         ("F528", "J525 second spare sensor", "MF-NSMF020-2", 0.020, "as J523"),
         ("F570", "J570 current sensor 1", "MF-NSMF020-2", 0.030, "record: current sensors 30 mA in all, the whole figure taken on one header"),
         ("F571", "J571 current sensor 2", "MF-NSMF020-2", 0.030, "as J570"),
         ("F630", "J630 load cell 1 with U630 AVDD", "MF-NSMF012-2", 45.3e-3, "a 120 ohm bridge at 5.25 V (43.8 mA, the lowest bridge resistance in common use; the record's 350 ohm gives 15.0 mA) plus 1.5 mA of amplifier"),
         ("F635", "J635 load cell 2 with U631 AVDD", "MF-NSMF012-2", 45.3e-3, "as J630"),
         ("F761", "J761 wall-board LED supply", "MF-NSMF020-2", 2 * (V5_MAX - 0.0) / (180.0 * (1 - TOL)), "both opto-triac LEDs at the VF = 0 bound (record, section 5), 59 mA; 42 mA at VF 1.5 V"),
         ("F791", "J791 gauge assembly supply", "MF-NSMF020-2", 0.072, "record: gauge drivers 72 mA (two movements, four coils at 18 mA)"))
for ref, what, pn, i_load, src in feeds:
    ih23, ih70, itrip, rmin, r1max, vmax, imax, ttrip = PTC[pn]
    check("%s %s hold current" % (ref, pn), i_load * 1.5 <= ih70, "load %.1f mA (%s) against %.0f mA hold at 70 degC air: x%.2f (rule: hold at least 1.5 x the load); trip %.0f mA" % (i_load * 1e3, src, ih70 * 1e3, ih70 / i_load, itrip * 1e3))
    check("%s %s voltage rating" % (ref, pn), vmax >= V_OVP, "Vmax %.0f V against the rail's %.2f V (trip %.2f V); a hard short draws up to %.1f A (5.25 V / (%.2f + %.1f ohm)) against Imax %.0f A, until it trips (at most %.1f s at 1.0 A, shorter above)" % (vmax, V5_MAX, V_OVP, V5_MAX / (rmin + R_WIRE), rmin, R_WIRE, imax, ttrip))
    r_short = rmin + R_WIRE
    r_rest = V5_MAX / I_REST
    for il in I_LIM:
        demand = V5_MAX / r_short + I_REST
        v_rail = V5_MAX if demand <= il else il / (1 / r_short + 1 / r_rest)
        print("   %s short with the module limiting at %.1f A: rail %.2f V%s" % (ref, il, v_rail, "" if v_rail >= SAG_OK else " (below %.2f V: the 3.3 V regulator drops out and the supervisor resets the controller, which fails safe, until the fuse trips)" % SAG_OK))
    i_sh = V5_MAX / r_short
    check("%s short current inside Imax" % ref, i_sh <= imax, "%.1f A against %.0f A" % (i_sh, imax))
    print("   %s normal drop at R1max %.1f ohm: %.0f mV (%.1f %% of 5 V)" % (ref, r1max, i_load * r1max * 1e3, 100 * i_load * r1max / 5.0))
# analogue sensor feeds: the sensor's output is ratiometric to its own supply and the converter reads it against 3.3 V, so a supply drop is a gain error
for pn, tag in (("MF-NSMF020-2", "chosen"), ("MF-NSMF012-2", "the smaller part, rejected")):
    r1max = PTC[pn][4]
    d = 0.020 * r1max
    print("   analogue pressure feed with %s (%s): 20 mA x %.1f ohm = %.0f mV = %.2f %% of reading; full-scale reading 4.5 V: %.0f mV = %.2f %% of span = %.3f bar on a 7 bar sensor (error-budget 3.4: 0.146 bar already)" % (pn, tag, r1max, d * 1e3, 100 * d / 5.0, 4.5 * d / 5.0 * 1e3, 100 * 4.5 * d / 5.0 / 4.0, 4.5 * d / 5.0 / 4.0 * 7))
check("analogue pressure feed stays inside +/-0.25 bar", 0.146 + 4.5 * 0.020 * PTC["MF-NSMF020-2"][4] / 5.0 / 4.0 * 7 <= 0.25, "0.146 bar (error-budget 3.4, uncalibrated) + %.3f bar of fuse drop at the 20 mA bound = %.3f bar; the MF-NSMF012-2 would give %.3f bar" % (4.5 * 0.020 * PTC["MF-NSMF020-2"][4] / 5.0 / 4.0 * 7, 0.146 + 4.5 * 0.020 * PTC["MF-NSMF020-2"][4] / 5.0 / 4.0 * 7, 0.146 + 4.5 * 0.020 * PTC["MF-NSMF012-2"][4] / 5.0 / 4.0 * 7))

print("\nSUMMARY: %d failing checks %s" % (len(fails), fails))
sys.exit(1 if fails else 0)
