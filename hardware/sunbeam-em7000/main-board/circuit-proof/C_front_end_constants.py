#!/usr/bin/env python3
"""Constants and cell list of the converter-input front ends, shared by the front-end arithmetic
(C_front_ends.py), the settling decks (C_gen_decks.py) and the converter resolution record
(firmware/tools/converter_resolution.py).  Importing it computes nothing, checks nothing and writes
nothing.  Every constant states the document it is read from.
"""

# ---------------------------------------------------------------- converter
# DS12110 Rev 11 (STMicroelectronics, January 2026), https://www.st.com/resource/en/datasheet/stm32h743vi.pdf
CADC = 4e-12            # Table 77 (rev Y) and Table 174 (rev V): internal sample and hold capacitor, "Typ" 4 pF; no min or max printed
NBITS = 16              # Table 77: 16-bit resolution
VDDA_MAX = 3.6          # Table 14 / Table 77: VDDA analogue supply 1.62 to 3.6 V
RAIN_REVY = 50e3        # Table 77 (rev Y): external input impedance max 50 kOhm
RAIN_REVV = 170.0       # Table 174 (rev V): external input impedance max, 16-bit, TJ = 125 degC
# The acquisition settings, chosen for the front ends below; their verdicts are in
# docs/sunbeam-em7000/converter-resolution-and-settling.md.  The clock source is not repeated here: the
# converter record reads the board's crystal from parts-specification.yaml.
TS_CYC = 810.5          # Table 77 / Table 174: sampling time, ADC clock cycles
FADC = 1.0e6            # converter (analogue) clock, nominal
FADC_MAX = 1.01e6       # the fastest the converter clock may run: nominal plus 1 % for its source
REPEAT_MIN_S = 5e-3     # the shortest interval at which one pin may be sampled again
# The settings no clock or timing figure fixes: design choices, each declared here and nowhere else.
OVERSAMPLING = "none"
AVERAGING = "none"
CONVERSION_ORDERING = "none required: any channel, internal channels included, may precede"
DISCARDED_CONVERSION = "none"
WAIT_BEFORE_SAMPLING = "none"
IO_ANALOG_SWITCH_BOOSTER = "enabled"      # BOOSTEN; DS12110 Table 78, footnote 4, states its figures with it
VOLTAGE_REFERENCE_BUFFER = "off (high impedance); the reference pin is driven by the analogue supply"
INTERNAL_CALIBRATION = "run before first use"   # DS12110 Table 78 footnote 2, Table 176 footnote 2

# The control step, for the signal-settling interval between conversions in C_front_ends.py.  Declared as
# CONTROL_STEP_INTERVAL_MS in firmware/src/control/control.h; a host test holds this copy to that figure and
# to being no shorter than REPEAT_MIN_S.  controller-io.md, sensing channels, "Update rate": every control step.
STEP_S = 10e-3

# ---------------------------------------------------------------- tolerances
# Resistor: constraints record, "Manufacturer stock and price, per channel", C25804: 10 kOhm +-1 %, +-100 ppm/degC;
# UNI-ROYAL Thick Film Chip Resistors data sheet, Feb.12 2019 V.3, section 11: 0603, R > 10 Ohm, 100 ppm/degC;
# section 6: 1/10 W at 70 degC (all values of the 0603WAF series)
TOL_R, TCR = 0.01, 100e-6
T_REF, T_HOT = 25.0, 70.0   # 25 degC datasheet reference; 70 degC enclosure air (constraints record, Enclosure air temperature)
DT = T_HOT - T_REF
R_HI = 1 + TOL_R + TCR * DT   # highest value of a resistor over the range
R_LO = 1 - TOL_R - TCR * DT
# Capacitor: CL10B473KB8NNNC, +-10 % (K), X7R +-15 % over temperature (Samsung Electro-Mechanics MLCC catalogue, Nov 2015,
# temperature characteristics of capacitance table: A(X5R)/B(X7R) 15 %)
TOL_C, TC_C = 0.10, 0.15
C_HI = (1 + TOL_C) * (1 + TC_C)
C_LO = (1 - TOL_C) * (1 - TC_C)


def val(sheet, ref):
    """A part's value in ohms or farads, from the parts table."""
    s = sheet.value(ref).replace("k", "e3").replace("n", "e-9").replace("M", "e6")
    return float(s)


def converter_cells(parts):
    """The eight converter-input filter cells of the parts table `parts` (the C_gen_sheets module), each a
    dict: net, kind ("thermistor" or "scaled"), refs, top, bottom (None for a thermistor, whose bottom leg is
    the sensor), series, cap: nominal values read from the parts table."""
    cells = []
    for ch, _hname, _what, _j, rd, rs, c, _dt, _db, _tp, _pc in parts.CH:
        cells.append(dict(net="NTC_" + ch, kind="thermistor", refs=(rd, rs, c), sheet=parts.S1,
                          top=val(parts.S1, rd), bottom=None, series=val(parts.S1, rs), cap=val(parts.S1, c)))
    for sheet, table in ((parts.S2, (("STMP_AN", "R531", "R532", "R533", "C522"),
                                     ("BREW_AN", "R534", "R535", "R536", "C523"),
                                     ("SPARE_AN2", "R537", "R538", "R539", "C524"))),
                         (parts.S3, (("CURR1_AN", "R570", "R571", "R573", "C570"),
                                     ("CURR2_AN", "R574", "R575", "R577", "C571")))):
        for net, rt, rb, rsr, cap in table:
            cells.append(dict(net=net, kind="scaled", refs=(rt, rb, rsr, cap), sheet=sheet,
                              top=val(sheet, rt), bottom=val(sheet, rb), series=val(sheet, rsr), cap=val(sheet, cap)))
    return cells
