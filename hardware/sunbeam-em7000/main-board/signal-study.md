# Signal study of the routed main board (commit cdb3629e)

A model of the board file as it stands at commit cdb3629e670305b9ae1ae444641d25d3cfdd0208, the commit the independent review pinned (the production files were exported from e5f45dc9, which changes no design file since it): `hardware/sunbeam-em7000/main-board/main-board.kicad_pcb` and `main-board.kicad_pro`. It is a model and not a measurement: no board of this design exists yet and nothing here was measured on a bench. The study edits no board file.

## Provenance

The study is redone whole on the board as ordered (SOL-HW-MAIN-BOARD-SIGNAL-STUDY-REDONE-ON-THE-BOARD-AS-ORDERED). An earlier study modelled commit c25f3af6, when the shared bus was SPI2 on other controller pins; its scripts were not kept, so this one rebuilds every model from the method that study stated and keeps them. Everything is in `signal-study/` beside this file:

| File | What it is |
|---|---|
| `board_model.py` | reads the board and project files with `hardware/tools/sexpr.py`: tracks, vias, pads, copper fills, net classes; builds each net's electrical tree and tests for a ground plane under a run |
| `fd/cap2d.c`, `stackup.py` | a two-dimensional finite-difference solver (C) for the capacitance of traces over a plane or between two planes, and the lines (Z0, delay) it gives for the assumed stackup |
| `netstats.py`, `lines.py`, `section2.py`, `analysis.py`, `report.py` | the net table, the transmission-line decks and their reading, and the crystal, sense-chain, shunt-pickup, skew and supply-impedance models |
| `ibis-low-speed.yaml` | the controller's SPI3 driver at GPIO speed Low from the maker's IBIS model: the source, its hashes, the figures read from it and the driver corner worked out from them (the maker's file is not committed) |
| `run_study.py` | runs all of it and writes `figures.json` (every figure, one number each), `nets.json`, `results.md` (the tables below, generated) and `decks/` (the ngspice decks and their trimmed logs) |
| `manifest.yaml`, `conditions.yaml` | the commit the study models and the sha256 of every board file it reads; the tolerances a re-run is held to |

`task sim:signal-study` (`hardware/tools/signal_study_check.py`) holds the manifest's hashes and re-runs the study against the committed `figures.json`. The re-run runs in a scratch tree built from an allow-list (the study's scripts and source files that `conditions.yaml` lists under `inputs`, the two record files, the tooling and the pinned board files), so it cannot read a committed output or an unpinned board file; the check catches accidental drift and stale or unpinned relative reads by the project's own scripts, and is not a sandbox against a script that deliberately escapes the tree by an absolute path or an environment variable. It is part of the nightly complete verification, beside the circuit proof; the build round holds only the hashes (`test_signal_study_manifest_current.py` in the board tooling's round tests), so a change to the main board's copper fails the round until that change's leaf runs `python3 run_study.py --out .` in the folder, records the new hashes in the manifest and brings every figure restated elsewhere into agreement with it. The places that restate a figure of the study were found by searching every tracked file for each figure the earlier study stated, not for the study's name; `signal-study/citers.md` lists each, amended, left as a dated record or left as a coincidence, and `test_signal_study_citers.py` in the board tooling's round tests fails when an amended figure reappears outside the dated records and the requirement graph, whose nodes are checked by inspection. The re-run takes about four minutes and needs ngspice 47, a C compiler and Python 3.9 or newer with PyYAML; no numpy. The figures below are the committed ones; where a number is rounded here, the committed figure is the one in `figures.json` and the table in `signal-study/results.md`.

The main board's design files at the head of `main` are byte for byte those of cdb3629e (`git diff cdb3629e HEAD` on the layout and the project file is empty). A later change to the board is not covered until its leaf re-runs the study. The firmware settings the study asks for (SPI3 SCK and MOSI at pin speed Low, and a clock of 4 MHz or lower) are carried by DEL-HW-MAIN-BOARD-DESIGNED.C30, and the readings it asks of bring-up (section 6) by DEL-HW-BRING-UP.C21, except that the SPI3 overshoot is closed by analysis (section 2) and C21's scope reading of it is no longer what closes it. The load-cell supply capacitors' distance is finding M58 of `independent-review.md`, closed by the owner on 2026-12-01.

## Bottom line (plain words)

- **No net has to change copper before ordering** on the evidence of this study. Nothing fails; of the three things that could be marginal, the first below is closed by analysis with the firmware's pin speed, and the other two are *marginal* and closed by a firmware setting or a bring-up reading, not by moving copper (section 7).
- The three: (1) the SPI3 clock and data lines to the two MAX31865 chips (U620, U621) have no series resistor. At the pin speed the firmware sets (Low), driven as the controller maker's IBIS model gives it, they ring by 0.22 V at most against the 0.3 V limit: **resolved by analysis**. They would ring by 0.2 to 0.85 V at the fastest edge with a 15 ohm driver, so the pin speed has to stay Low; (2) the MAX31865 read-back (MISO) has about 3 ns left of a 100 ns half period at 5 MHz in the worst datasheet corner, about 28 ns at 4 MHz and 153 ns at the 2 MHz the firmware runs; (3) the 32.768 kHz crystal's start-up margin is thin on paper (inherited from the pre-layout proof, and the crystal is not fitted).
- Against the earlier study (this file at commit 6c548cd3) the SPI3 routing is shorter (88 mm of SCK against 149 mm) with 93 percent of it over ground, and the modelled ringing is lower; the read-back margin is tighter. This study counts the 8 pF of each device pin on the shared MISO net, which the earlier prose does not say it did; the earlier scripts were not kept, so what causes each difference is not established.
- Crosstalk into the thermistor, pressure, current-sensor and temperature-probe inputs is under a third of one converter step: the worst case is 15.5 microvolts on NTC_COF, 0.31 of one 16-bit step and, on an assumed thermistor swing (section 4), about 2000 times below the 30 mV that 2 degC makes. Each of those inputs has a filter capacitor that absorbs the coupled charge, and a 0.2 mm trace 0.3 to 0.8 mm from another over a plane couples a few thousandths of a picofarad per millimetre or less.
- The load-cell amplifiers' supply capacitors stand far from the pins they serve, which is finding M58 of `independent-review.md`, closed by the owner on 2026-12-01 (the amplifier reads slow, averaged load-cell signals, so no board correction). By this study's figures C671, C673 and C676 stand 17 to 21 mm from the pins they serve and C678 is outside the model's 12 mm radius of U631's digital supply pin, so those pins rely on the 3.3 V pour and the capacitors across the board. The model finds the +3V3 pins of U630 and U631 under the study's 1.4 ohm yardstick to 300 MHz or more, and the +5V pins above it from 28 to 84 MHz; the amplifier's supply rejection is not in the repository, so the model does not turn that into a weight error (section 5).
- What I could not do: the stackup heights, the controller's minimum output edge time (the maker publishes none; its IBIS model stands for it at speed Low), the controller's pin capacitance beyond a typical figure, the MAX31865 pin overshoot rating and the HX711 noise are not in the repository. Each is stated as an assumption, modelled, swept, or carried to bring-up.

## Method and tools

| Tool | Used for |
|---|---|
| `board_model.py` (pure Python, reuses `hardware/tools/sexpr.py`) | per-net extraction, reduced electrical tree, plane coverage, neighbours; the tree joins a track that crosses a pad of its net to the pad, and a via to the layers whose tracks meet it |
| ngspice 47 (`lines.py`, `section2.py`, `analysis.py`) | lossless transmission-line transients (lumped pi sections below 40 ps of delay); supply impedance, AC sweep at 40 points a decade |
| `fd/cap2d.c` | capacitance of a 0.2 mm trace over a plane and of two traces, on a graded grid, and from it Z0 and delay (from the capacitances with and without the dielectric); calibrates the crosstalk figures |
| `analysis.py` | closed-form crosstalk, crystal load and start-up, Neumann sum for the shunt pickup, path delays |

Not used: kicad-cli, numpy or scipy, any field solver beyond the two-dimensional one above.

**Stackup caveat.** The board file has no stackup block and the repository gives none (on controlled impedance "the board asks for none", `manufacturer-limits.yaml` header). The study assumes: 1.6 mm, 35 um outer and 15.2 um inner copper, FR-4 er 4.3, outer prepreg (F.Cu to In1.Cu, In4.Cu to B.Cu) 0.10 mm, three inner dielectrics of 0.423 mm. Everything outer-layer is also run at 0.07 and 0.20 mm. A 0.2 mm track then has Z0 of 36, 45 or 66 ohm and 5.98, 5.88 or 5.73 ps/mm delay on F.Cu or B.Cu; an In3.Cu stripline between In2.Cu and In4.Cu has Z0 of 65 ohm and 6.92 ps/mm (the field solver, `stackup.*` figures). The order form should state or the maker confirm the real heights; if the maker's stackup becomes known, the constants of `stackup.py` change and the study is re-run. The board's copper layers carry: In1.Cu and In4.Cu solid ground, In2.Cu a ground fill with the +3V3 pour of DEC-MAIN-BOARD-3V3-RAIL-IS-A-POUR-ON-IN2, In3.Cu signal runs.

## 1. Net extraction (what the board actually has)

`nets.json` holds, for every Fast and Sense net (78 nets), the length per layer, vias, route length, plane coverage, longest run without plane, spur ("stub") length and driver-to-pad paths with their delay; `results.md` prints the key ones. A plane is "under" a sample point (every 0.2 mm) when ground copper of the adjacent inner layer covers it (In1.Cu for F.Cu, In4.Cu for B.Cu, In2.Cu or In4.Cu for In3.Cu). Every Fast net is one connected tree with no spur.

| Net | Length mm | Layers (mm) | Vias | Plane under | Longest run with no plane mm | Driver to pad, delay |
|---|---|---|---|---|---|---|
| SPI3_SCK | 88.0 | F 23.1, B 29.4, In3 35.5 | 4 | 93 % | 0.8 | U620.12 0.20 ns (34.4 mm), U621.12 0.28 ns (45.9 mm), R610.1 0.28 ns (41.8 mm) |
| AMC_SCLK (after R610) | 10.1 | F | 0 | 80 % | 2.0 | U601.18 0.06 ns |
| SPI3_MOSI | 88.5 | F 22.0, B 29.6, In3 37.0 | 4 | 93 % | 1.0 | U620.11 0.20 ns, U621.11 0.28 ns, R611.1 0.30 ns |
| AMC_DIN (after R611) | 8.2 | F 5.6, In3 2.6 | 2 | 59 % | 1.1 | U601.20 0.05 ns |
| SPI3_MISO | 82.9 | F 15.5, B 39.4, In3 28.0 | 5 | 91 % | 1.0 | U620.14 0.21 ns, U621.14 0.28 ns, R613.2 0.24 ns, TP610 0.19 ns |
| AMC_DOUT_PIN | 7.2 | F | 0 | 73 % | 2.0 | R613.1 0.04 ns |
| AMC_CLKIN / CLK_OUT | 14.6 / 2.4 | F, B | 2 / 0 | 58 % / 100 % | 2.0 / 0 | U601.17 0.09 ns, TP602 0.02 ns; Y601.3 0.01 ns |
| USB_DP / USB_DM | 32.5 / 29.3 | F 25.0 / 21.3, B 7.4 / 8.0 | 2 / 2 | 90 % / 88 % | 1.2 / 1.2 | J402 0.19 / 0.17 ns, TP411 / TP412 0.08 ns |
| HSE_IN / HSE_OUT | 16.8 / 13.7 | F, In3, B | 2 / 0 | 66 % / 100 % | 1.3 / 0 | Y401 0.09 / 0.06 ns |
| LSE_IN / LSE_OUT | 11.6 / 7.0 | F | 0 | 100 % | 0 | Y402 0.07 / 0.04 ns |

Reading the table: the SPI3 paths from the controller to the converter pins are 34 to 46 mm on three layers, and the 88 mm of net length counts every branch. Driver-to-pad paths on the fast nets run 1.0 to 2.0 times the straight distance. Delay differences between the sibling signals of one device are under 0.01 ns.

## 2. Fast digital: transmission-line runs

**Model.** Each net's routed tree (every run, layer, via) becomes lossless lines (Z0 and delay from the field solver for the layer, width and height; track resistance is not modelled), 0.8 nH plus 0.4 pF per via, joined through the 33 ohm parts R610, R611 and R613 (the values the board file gives). Driver: a ramp behind Rout (15 or 50 ohm) with edge time 1, 2.5, 5 and 10 ns. Receivers: 8 pF at every device pin plus the controller's 5 pF pin at the driver; without a clamp (worst) and with clamp diodes to the rails. One deck per signal and dielectric height holds the sixteen corners as separate copies. The two controller-driven signals are run again at the maker's driver corner (below), in decks of their own. Fifteen line decks in `signal-study/decks/`, nine swept and six `ibis_*`, beside the supply deck. The pads R610.1 and R611.1, before the 33 ohm parts, are measured as well as the receiving pins.

**Figures from the repository, and what is unknown.**
- Clock 5 MHz, mode 1: the MAX31865 limit (`circuit-proof/E_spi_bus.py`). The AMC131M02 allows 25 MHz; the shared bus is held to 5 MHz by the MAX31865.
- Receiver thresholds: AMC SCLK/DIN VIH 0.8 DVDD, VIL 0.2 DVDD (SBASA56 6.8); MAX31865 and controller VIH 0.7, VIL 0.3.
- Controller output impedance: only an upper bound, 50 ohm (VOL 0.4 V at 8 mA, VOH VDD-0.4 V at 8 mA, DS12110 Table 61). **A lower bound is not in the repository, and for the edge time only maxima are**: DS12110 gives at most 10 ns at speed Low and 2.8 ns at Medium (`firmware/emulation/tools/serial_bus_settings.py`) and no minimum; edge time 1 to 10 ns and Rout 15 to 50 ohm are swept. The firmware sets the port's pins to the lowest output speed (`firmware/src/hw/stm32/hw_stm32.c`).
- **The driver at speed Low, from the maker's IBIS model** (`signal-study/ibis-low-speed.yaml`; STMicroelectronics `stm32h7_ibis.zip` V5.0 of 06-March-2024 by way of the Internet Archive, file `stm32h742_743_750_753_lqfp100.ibs` rev 2.3, model `io8_ft_ls_3v3`). The LQFP100 file lists no 3.3 V model for these two pins; the same device's LQFP176 and TFBGA240 files give them this one, whose text is the same in the LQFP100 file. Fast corner (3.6 V, -40 degC): the faster ramp is 6.70 ns from 20 to 80 percent into 50 ohm, 8.94 ns as a 10 to 90 percent edge, which the study takes as its whole source ramp (steeper than the model's steepest instant); the output resistance near the rail is 7.0 ohm, **below the 15 ohm the sweep starts at**; each pin's package resistance and inductance (6.6 nH SCK, 6.1 nH MOSI) are in series. The sweep's figures are therefore no bound for this driver; this corner is the one that grades it. The maker's file is a simulation of its own design, for modelling and not guaranteed.
- MAX31865 pin overshoot rating: **not in the repository** (only the 4 V absolute maximum of VDD/DVDD, `parts-specification.yaml`). The study holds the pins to 0.3 V above the supply or below ground, the limit DEL-HW-BRING-UP.C21 states. The chips' pins (TQFN) cannot be probed, and a reading at the pads that can does not bound them (below), so the limit is shown by analysis.

**Which nets need a line model.** A line is electrically long when its delay exceeds a sixth of the edge time: 0.17 ns (28 mm of track) at 1 ns edges, 0.42 ns (71 mm) at 2.5 ns and 1.7 ns (about 280 mm) at 10 ns. The SPI3 paths (0.2 to 0.3 ns) are long at 1 ns edges and short from 2.5 ns. USB (edges 4 to 20 ns, the USB 2.0 full-speed limits, not a repository figure), HSE/LSE (0.1 ns or less) and AMC_CLKIN (0.09 ns) are electrically short: lumped, no line model.

**Results (controller drives; worst over both signals, the three heights and every receiver of its group; volts of overshoot or undershoot).**

| Receiver | Clamp | 15 ohm 1 ns | 15 ohm 2.5 ns | 15 ohm 5 ns | 15 ohm 10 ns | 50 ohm 1 ns | 50 ohm 2.5 ns | 50 ohm 5 ns | 50 ohm 10 ns |
|---|---|---|---|---|---|---|---|---|---|
| MAX31865 pins (U620, U621), no series R | none | 0.85 | 0.31 | 0.18 | 0.07 | 0.01 | 0.01 | 0.00 | 0.00 |
| the same | diodes | 0.71 | 0.31 | 0.18 | 0.07 | 0.01 | 0.01 | 0.00 | 0.00 |
| AMC pins (U601 behind R610 or R611) | none | 0.41 | 0.20 | 0.09 | 0.03 | 0.00 | 0.00 | 0.00 | 0.00 |
| the same | diodes | 0.37 | 0.20 | 0.09 | 0.03 | 0.00 | 0.00 | 0.00 | 0.00 |
| Pads R610.1, R611.1 (before the 33 ohm) | none | 0.43 | 0.22 | 0.09 | 0.04 | 0.01 | 0.00 | 0.00 | 0.00 |
| the same | diodes | 0.39 | 0.22 | 0.09 | 0.04 | 0.01 | 0.00 | 0.00 | 0.00 |

At the fastest edge (1 ns, 15 ohm) the MAX31865 pins ring by 0.2 to 0.85 V across the heights and both signals (0.22 V at the lowest pin at 0.07 mm to 0.85 V at the highest at 0.20 mm); the converter's pins, behind their 33 ohm parts, by 0.3 to 0.4 V. No run crosses a threshold again after its first crossing (zero re-crossings in every corner), and the branch behind the 33 ohm parts at R610 and R611 rings less than the branches without. Undershoot is within 0.01 V of overshoot. Delay driver to receiver is 0.5 to 1.1 ns at the 15 ohm drive corners and 1.3 to 2.5 ns at 50 ohm. At the fastest setting the MAX31865 inputs would see up to 4.2 V against an unknown pin rating (the 1 ns, 15 ohm corner; a driver below 15 ohm at that setting is not modelled). With edge time of 5 ns or more and Rout of 15 ohm or more, overshoot is 0.2 V or less (0.18 V). Only GPIO speed Low gives an edge that slow: Medium does not qualify (published at 2.8 ns at most, and at 2.5 ns the MAX31865 pins ring to 0.31 V). These sweep figures are not an edge-time limit for the controller, whose driver at speed Low is below the sweep's 15 ohm: the limit is the setting itself, graded at the maker's driver corner below.

**Results at the maker's driver corner for speed Low** (8.94 ns, 7.0 ohm and the package pin; worst over the three heights; overshoot and undershoot agree within 0.0001 V, and clamp diodes change nothing):

| Node | SCK | MOSI |
|---|---|---|
| MAX31865 pin U620 | 0.20 V | 0.20 V |
| MAX31865 pin U621 | 0.22 V | 0.22 V |
| AMC pin U601 | 0.15 V | 0.16 V |
| Pad R610.1 (SCK), R611.1 (MOSI) | 0.16 V | 0.16 V |

Across the heights the MAX31865 pins ring by 0.17 to 0.22 V (worst 0.2245 V, U621.12 at 0.20 mm), peaking about 3.5 V on a 3.3 V supply; no threshold is crossed again. **Verdict: resolved by analysis.** The worst pin is inside 0.3 V at the speed the firmware sets, so no copper change is needed before ordering (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7, by stated analysis), and the SPI3 scope reading of DEL-HW-BRING-UP.C21 is no longer what closes the question. The verdict holds while the pins stay at speed Low (DEL-HW-MAIN-BOARD-DESIGNED.C30 holds the firmware to it, and the firmware's configuration check fails every other setting) and rests on the maker's model of its own driver. The worst pad reads under the worst pin (0.16 V against 0.22 V here, 0.43 V against 0.85 V at the sweep's fastest corner), so a pad reading does not bound the pins.

**Return path (MISO).** Drivers: AMC DOUT through R613 (Rout up to 660 ohm, the 1 mA VOH limit), MAX31865 SDO (up to 250 ohm, 1.6 mA VOH limit), each with a 2 ns output edge (assumed; neither sheet states one). The added delay at the controller pin's 0.7 VDD, counted from the source ramp's own 70 percent instant:

| Driver and output impedance | 0.07 mm | 0.10 mm | 0.20 mm |
|---|---|---|---|
| AMC, 100 / 330 / 660 ohm | 6.4 / 18.9 / 36.8 ns | 6.1 / 17.9 / 34.9 ns | 5.6 / 16.8 / 32.7 ns |
| MAX31865 (U620 or U621), 50 / 250 ohm | 2.4 / 13.2 ns | 2.2 / 12.5 ns | 2.0 / 11.7 ns |

No threshold re-crossing. The MISO net, its vias and its device pins load a MAX31865 output with 32 to 37 pF (35 pF at 0.10 mm), under the 50 pF the maker measured tCDD with. Budget, taking the worst corner (0.07 mm, 250 ohm, SCK arriving 2.0 ns late at 5 ns edges and 50 ohm):
- AMC: tp(SCDO) 20 ns + 36.8 ns + 2.0 ns arrival + 2 ns setup = 60.7 ns; margin 39 ns at 5 MHz (half period 100 ns), 64 ns at 4 MHz, 189 ns at 2 MHz. Pass.
- MAX31865: tCDD 80 ns + 13.2 ns line and load + 2.0 ns SCK arrival + 2 ns controller setup = 97.1 ns, **margin about 3 ns at 5 MHz** (2.9 ns), about 28 ns at 4 MHz (27.9 ns) and 153 ns at the firmware's 2 MHz. Verdict: **marginal**, closed by the firmware clock and a bring-up read.

**Skew.** SCLK to DIN at the AMC 0.01 ns; SCK to MOSI at the MAX31865 0.001 ns; SCK to MISO round trip 0.42 ns (U620) and 0.56 ns (U621). Against a 100 ns half period it is under 1 percent. **No skew problem.** (Mode 1 launches on one edge and samples on the other, so skew is not the budget; the line delay and driver impedance above are.)

**Other fast nets.** AMC_CLKIN 8 MHz from Y601 through R609 (33 ohm) over 14.6 mm of net, 0.09 ns, with TP602 3.5 mm along it: lumped, not simulated; the 7.2 ns by which the clock's shortest half clears the 49 ns minimum is the circuit proof's figure (E1.9). USB: 29 to 32 mm, skew 0.01 ns against an 83 ns bit, electrically short. Both OK.

## 3. Crystals

Figures: Y401 YSX530GA, CL 20 pF, ESR 80 ohm max, C0 7 pF max (`parts-specification.yaml`, circuit-proof B row); C414 = C415 = 30 pF C0G. Y402 FC-135, CL 12.5 pF, R1 70 kohm max, C0 1 pF typical only; C416 = C417 = 18 pF; Y402, C416 and C417 are not fitted (do not populate), a crystal fitted by hand has them. MCU: Gm_crit max 1.5 mA/V for HSE (DS12110 Table 131), LSE 0.5, 0.75, 1.7 and 2.7 uA/V by drive setting (Table 132). The controller's pin capacitance (5 pF typical on each pin, Table 50) is added to each node's board stray, as in the circuit proof's crystal rows.

**Board stray per node (tracks, the pads of the net over the plane and vias), pF:**

| Node | Track mm | At 0.10 mm | Range 0.07 to 0.20 mm |
|---|---|---|---|
| HSE_IN (2 vias, the TP406 stub) | 16.8 | 5.5 | 3.8 to 6.9 |
| HSE_OUT | 13.7 | 4.1 | 2.4 to 5.6 |
| LSE_IN | 11.6 | 2.7 | 1.6 to 3.6 |
| LSE_OUT | 7.0 | 2.1 | 1.2 to 2.9 |

These strays include the pads of the crystal, its load capacitor and the controller's pin. At 0.10 mm a node's board stray plus the 5 pF pin comes to 10.5 and 9.1 pF (HSE in and out) and 7.7 and 7.1 pF (LSE); these per-node figures supersede the 10 pF lump of AN4938 section 4.1.2 (`circuit-proof.md`, HSE crystal row).
- **HSE:** CL = (C414 + Cs1)(C415 + Cs2) / (C414 + Cs1 + C415 + Cs2) with Cs the pin and board stray: 19.9 pF at nominal (crystal CL 20 pF), 18.3 pF with the capacitors 5 percent low and the strays at their low end and 21.4 pF at the high end. Start-up margin (1.5 mA/V over gm_crit = 4 ESR (2 pi f)^2 (C0 + CL)^2): **2.57x at nominal, 2.30x to 2.90x over the corners**. Frequency pulling is not computed: the crystal's motional capacitance is not in the repository. **OK, margin 2x or more (the study's yardstick), confidence high.**
- **LSE:** CL 12.7 pF at nominal (11.7 to 13.6 pF), against the crystal's 12.5 pF. Margin against LSEDRV 11 (2.7 uA/V) at C0 1 pF typical: **1.21x at nominal, 1.07x to 1.40x over the corners.** The repository already marks this row FAILS (C0 maximum not stated) and leaves Y402 unfitted; LSE has no requirement. **Marginal on paper (inherited), not layout-driven; confidence medium.** Closed at bring-up by start-up time and frequency with LSEDRV = 11.
- **Aggressors and keep-clear facts.** HSE_IN and HSE_OUT run 2.7 mm side by side at 0.3 mm and LSE_IN and LSE_OUT 6.8 mm at 0.25 mm; the coupling across the crystal is 0.008 pF (HSE) and 0.013 pF (LSE), against C0 of 7 pF and 1 pF: negligible. All neighbours within 2 mm of an oscillator node, its partner node included, add at most 0.021 pF per node in total (HSE_IN 0.019, HSE_OUT 0.019, LSE_IN 0.021, LSE_OUT 0.016, at 0.10 mm). The keep-clear of the crystals from other parts is the board's `Crystal keep-clear` rule (10 mm, `layout-plan.md` CLOCK-4), not recomputed here. Verdict: **OK, confidence medium.**

## 4. Sense chains

**Method.** The charge a neighbour's edge can inject is Cm x dV (Cm from the field solver, log-log interpolated on the edge gap: 0.0053, 0.0027, 0.0011, 0.00046 and 0.00013 pF/mm at gaps of 0.2, 0.3, 0.5, 0.8 and 1.5 mm at 0.10 mm; about double at 0.20 mm; 0.0197, 0.0142, 0.0083, 0.0041 and 0.0010 pF/mm with **no plane** under the pair). A filter capacitor C at the pin absorbs it: step = sum(Cm dV) / (C + sum Cm), which is an upper bound whatever the source resistance upstream. Every other-net track within 2 mm on the same layer is summed as if it stepped together (worst case). Swings: Fast and Default nets 3.3 V; Noisy nets 5 V (the 5 V stages and FET gates); +5V rail 0.2 Vpp; +3V3 0.1 V (assumed); mains copper is given no swing, and none lies within 2 mm of any sense track. The filter capacitor is the largest capacitor on the net (for a load-cell input behind its 100 ohm resistor, the capacitor of the amplifier node the resistor feeds).

| Victim (filter) | Worst-case sum, h 0.07 / 0.10 / 0.20 mm, uV | One step of the converter | Worst over a step |
|---|---|---|---|
| NTC_COF (C501 47 nF) | 10.3 / 11.1 / 15.5 | 50.4 uV (16-bit of 3.3 V) | 0.31 |
| NTC_STM (47 nF) | 3.8 / 4.2 / 6.4 | 50.4 uV | 0.13 |
| NTC_WAND, STMP_AN, BREW_AN, SPARE_AN2, CURR1_AN, CURR2_AN (47 nF) | 0.5 to 2.1 (0.20 mm) | 50.4 uV | 0.01 to 0.04 |
| VREF+ (1 uF) | 0.05 | 50.4 uV | 0.001 |
| PT1_RTDINP, PT2_RTDINP (10 nF) | 1.2 / 1.4 / 2.3 and 2.1 / 2.5 / 4.3 | about 62.6 uV (15-bit, 2.05 V reference, E3.1) | 0.04 and 0.07 |
| WT1_SN_RAW, WT1_SP_RAW (100 nF) | 0.13 and 0.11 (0.20 mm) | HX711 +-20 mV full scale, 24-bit step 2.4 nV | 55 and 48 steps |
| WT2_INA_P, WT2_INA_N (100 nF; TP673 on WT2_INA_P) | 0.25 / 0.25 / 0.27 and 0.01 / 0.01 / 0.02 | same | 113 and 8 steps; worst 6.7 ppm of 40 mV |
| WT2_SN_RAW, WT2_SP_RAW, WT1_INA_N, WT1_INA_P | 0.0 | same | under 1 step |
| AMC_AIN0P, AMC_AIN1P (4.7 nF, no plane) | 0.0 | AMC gain 32, +-37.5 mV, step 4.5 nV | 0 |

- **Thermistor and pressure channels (the ones with a requirement):** thermoblock temperature +-2 degC and steam-path pressure +-0.775 bar (`controller-board-design-constraints.md`, Sensing accuracy). Worst case is 15.5 uV, 0.31 of a 16-bit step. With a 3.3 V divider and any ordinary thermistor near its working point the signal moves at least about 15 mV per kelvin (**assumed**: beta 3000 to 4000, divider matched to the thermistor; the thermistor values are not in the repository), so 2 degC is 30 mV or more, about 2000 times the crosstalk. **OK, margin x10^3 or more, confidence medium** (swing assumptions; the dominant uncertainties are the ADC charge-sharing kick already in the circuit proof, 17 to 66 uV, and clamp leakage, not crosstalk). That margin is for the thermoblock temperature; nothing here converts the pressure requirement to volts, so the pressure and current inputs are graded in converter steps only (0.04 of a step or less). The largest contributor to NTC_COF and NTC_STM, by capacitance times swing, is the heater drive HEAT_S_DRV (8.9 and 17.5 mm at about 0.5 mm, `nets.json`).
- **Filter corners with the measured strays:** the track capacitance at a filter node moves its corner by 0.0005 to 0.06 percent (NTC_COF 0.02 percent; the PT RTD inputs 0.04 to 0.06 percent; AMC_AIN1P 0.015 percent). The corners of circuit-proof F1 stand.
- **HX711 channels (WT1/WT2).** There is **no weight requirement** (the load cell is "anticipated, not fitted", `controller-io.md`; circuit-proof E4.1 FAILS for lack of any figure). The worst modelled step is 0.27 uV on WT2_INA_P (the amplifier node of channel 2), **6.7 ppm of the 40 mV span**, and 0.13 uV (3.3 ppm) on WT1_SN_RAW. The HX711's effective noise and its response to 5 MHz bursts are not in the repository, so the ratio to the 2.4 nV step is not a meaningful limit (**unknown**). The bring-up reading is held to 100 ppm of full scale (0.01 percent), 15 times the worst modelled step, the study's own judgement of where pickup would begin to matter to a weight accuracy, no requirement stating one. **OK for any requirement that exists; marginal only if a future weight accuracy is tighter than about 100 ppm of full scale.**
- **SENSE-4 as built.** 54 sense nets total 443 mm of track within 0.8 mm of another net's track on the same layer, of which 115 mm are within 0.8 mm of Noisy, Fast, +5V or Mains copper (136 mm counting +3V3 neighbours), and 569 mm more between 0.8 and 2 mm. The step each can inject is the table above (microvolts); the field solver's ratio of mutual to self capacitance is 0.4 to 4 percent over 0.2 to 0.8 mm gaps at 0.10 mm (0.2 to 12 percent over the height sweep). **OK.**
- **Current sense (AMC131M02, ch0 gain 32, shunt R105 1 mohm, 21.2 mV peak at 15 A rms).** The Kelvin pair (SHUNT_SENSE_IN, 45.5 mm of track mostly on In2.Cu, and SHUNT_SENSE_NEUTRAL beside it; loop area 33 mm2) picks up the load current's field. Neumann sum over every MainsTrunk copper fill (each fill spread over its own mean width, the whole 11 A in every fill: an overestimate): upper bound 2.48 nH, i.e. 8.6 uV rms at 11 A and 50 Hz (the study's load and frequency), in quadrature with the current: 0.078 percent of the 11 mV that 11 A makes (the committed `shunt.pickup_pct_of_signal`, 0.057 percent, divides the same pickup by the 15 A signal). Against channel 0's own +-0.2 % gain error (SBASA56 via circuit-proof E1.5) and the absence of any declared accuracy (E1.5 FAILS for lack of a figure), **OK, confidence medium**. Capacitive pickup into AMC_AIN0P is nil: no switching track lies within 2 mm. Bring-up: DEL-HW-BRING-UP.C22 calibrates the channel against a reference and holds it to 1.6 %; no criterion isolates this pickup.

## 5. Power

Model: for each supply pin, the capacitors of its net within 12 mm (the three nearest when fewer than two stand that close) and every capacitor of 1 uF or more on the net or on the regulator behind it, each branch a series ESR, loop inductance and capacitance. A capacitor on the same island of track as the pin is joined by its track (0.28 nH per mm and 0.8 nH per via); any other is joined through the +3V3 pour on In2.Cu: a via at each end (0.5 nH per millimetre of barrel) and the spreading inductance of the plane pair, mu0 h / pi x ln(d / r) with h the 0.423 mm gap to In1.Cu and r 0.15 mm. Each branch adds the capacitor's ESL 0.5 nH, its mount 0.5 nH, its real ground leg to the nearest ground via and the via to the plane. Capacitance derated 0.8 for 100 nF X7R, 0.6 for 1 to 10 uF X5R and 0.5 for 22 uF (**assumed**), ESR 10 mohm; the pessimistic corner ESL 0.8 nH, mount 1.0 nH, ESR 50 mohm and every capacitor derated 0.6. 1 A is injected at each pin; the regulator's output capacitors (C304, C305) are the largest branches, and the model is not valid below about 100 kHz. The pour is the board's actual +3V3 distribution (tracks and the pour); the earlier study had tracks only.

Target impedance: 5 percent of 3.3 V (0.165 V) over the transient. The transient current is **not in the repository**; the circuit proof budgets 240 mA at 200 MHz, so half of it is a step (0.12 A, target 1.4 ohm).

| Pin | Capacitors within 12 mm, or the three nearest | 1 MHz | 10 MHz | 100 MHz | First above 1.4 ohm (base / pessimistic) |
|---|---|---|---|---|---|
| U401.6, .11, .27 (+3V3) | C404, C405, C401, or C403, C404, C405 (2 to 14 mm) | 0.007 | 0.015 to 0.017 | 0.25 to 0.26 | 562 to 596 / 447 MHz |
| U401.50, .75 | C406 and C403; C402, C407 and C401 | 0.007 | 0.025 | 0.30 | 473 / 376 MHz |
| U401.100 | C401, C404, C405 | 0.007 | 0.022 | 0.25 | 596 / 447 MHz |
| U601.13 (AMC DVDD) | C609 1 nF, C610 1 uF (4 and 6 mm) | 0.007 | 0.046 | **2.47** (anti-resonance of the two) | 94 / 94 MHz |
| U620.19, .20, U621.19, .20 | C641 (2 mm); C647, C641, C646 (6 to 10 mm) | 0.007 | 0.014 to 0.016 | 0.25 to 0.26 | 562 to 596 / 422 to 447 MHz |
| U630.16, U631.16 (HX711 DVDD) | **none within 12 mm of U630 (C673 20.8 mm, C401 18 mm)**; U631: C407 5.9 mm, C402 6.9 mm | 0.007 | 0.009 and 0.134 | 0.27 and 0.36 | 531 and 398 / 422 and 316 MHz |
| U630.1, .3 (+5V_WT1) | **C671 10 uF 20.8 and 18.3 mm** | 0.014 | 0.17 | 1.7 | 84 / 63 MHz |
| U631.1, .3 (+5V_WT2) | **C676 10 uF 17.6 and 20.1 mm** | 0.014 to 0.026 | 0.17 to 0.50 | 1.7 and **5.0** | 84 and **28** / 63 and 27 MHz |

Numbers in ohms. Every controller pin stays under the 1.4 ohm target to 470 MHz and under the 0.33 ohm bound (a 0.5 A step) to 112 MHz or more; U601's pair of capacitors is the weakest of the digital side (first above 1.4 ohm at 94 MHz, against 71 MHz in the earlier study, this file at 6c548cd3, and above 0.33 ohm from 60 MHz). Reading the DECOUPLE items that failed in round 2 (`layout-review.md`):
- **C401** is now 2.2 mm from U401.100 and 9.1 mm from U401.11; the pour joins the rest. With six or seven capacitors in the model every controller pin is within a factor of 1.3 of the others at 100 MHz, so no single capacitor distance shows in the numbers. A scope reading of +3V3 at the C401 pad (no test point sits on +3V3 itself; TP302 is +3V3_REG at the regulator) with firmware running flat out, alarm if over 50 mV peak to peak, closes it (DEL-HW-BRING-UP.C21). The model gives an impedance and not a voltage, so it cannot grade the 50 mV itself. **Closed by the reading; confidence low-medium.**
- **The HX711 supply capacitors** (finding M58 of `independent-review.md`, closed by the owner on 2026-12-01: the amplifier reads slow, averaged load-cell signals, 10 to 80 samples a second, so decoupling this far away needs no board correction). C673 (U630 DVDD) is 20.8 mm from U630.16; C678 (U631 DVDD) stands outside the model's 12 mm radius of U631.16; C671 (U630 AVDD) is 18.3 to 20.8 mm from U630.1 and .3; C676 (U631 AVDD) 17.6 to 20.1 mm from U631.1 and .3. The +3V3 pins find other capacitors through the pour (0.27 and 0.36 ohm at 100 MHz); the +5V pins stand above the 1.4 ohm yardstick from 84 MHz (U630) and 28 MHz (U631.1). The yardstick is the controller's transient, not the amplifier's: against the amplifier's supply current (under 1.5 mA analogue, 100 uA digital, `bring-up/E.yaml`) 0.165 V would allow over 100 ohm, but its transient current and its supply rejection are **not in the repository**, so the model can neither pass nor fail the placement, and does not reopen M58. The load-cell reading of DEL-HW-BRING-UP.C25 is where an effect would show: the channel read with the cells connected and unloaded over repeated windows, a noise that matters to the channel's use failing. That reading is of the channel and not of the supply pins: it states no number, cannot by itself tell supply noise from other noise, and its own remedy is the common-mode pads. No criterion reads noise at the supply pins. **Closed (M58); the model's own grade is on a yardstick that does not apply, confidence low.**
- **C605/C606, C301/C302 and the logic supply module; C409 and FB301 (VDDA); C612:** the converter's internal regulator figures, the IRM-20's switching frequency and the bead's impedance below 100 MHz are **not in the repository**, so the effect cannot be computed; the circuit proof budgets 200 mVpp of module noise. Not assessed. No criterion requires a reading of these nodes; C603 pad 1 (DCDC_OUT), C607 pad 1 (HLDO_OUT), TP206 (+5V), and TP403 (+3V3A) against TP302 (+3V3_REG) are where to look.
Snubber distance (DECOUPLE-5) is a mains switching item, out of scope of this study.

## 6. Result table

Confidence = how well the method plus the assumptions bound the truth. "TP" = a test point on the board as it stands at cdb3629e; a signal with none is read at the pad named. The six mains-referenced pads TP603 to TP608 of the earlier study are removed (commit b82acdf0); their readings are taken at part pads on the top side (`bring-up-provision.md`). The last column names the DEL-HW-BRING-UP criterion that requires the reading; where it says none, the point is only where to look and the row's result rests on the model. DEL-HW-BRING-UP.C21 still asks a scope reading of the SPI3 edges; the two SPI3 clock and data rows no longer depend on it.

| Net or signal | Requirement | Result | Confidence | Bring-up measurement that closes it, and where |
|---|---|---|---|---|
| SPI3_SCK, SPI3_MOSI to U620/U621 | clean edge, no false clock, pin stays in rating | **OK by analysis**: 0.22 V at most at the pins at speed Low (maker's driver model) against 0.3 V; 0.2 to 0.85 V at the fastest edge; no threshold re-crossing | medium (the maker's model of its driver; stackup swept) | none; C21's scope reading at R610.1 and R611.1 no longer closes this (0.16 V modelled at those pads) |
| AMC_SCLK, AMC_DIN (after 33 ohm) | AMC VIH 0.8 DVDD clean | OK, 0.16 V at most at speed Low (maker's driver model); 0.41 V in the sweep's 1 ns corner | medium | none; C21's scope at the pads R610.2 and R611.2 (no TP) no longer closes this |
| SPI3_MISO, AMC DOUT | tp + setup inside half period | AMC OK (39 ns margin at 5 MHz); **MAX31865 marginal**, about 3 ns at 5 MHz worst corner (28 ns at 4 MHz) | medium | C21: TP610 (MISO) with SCK; read RTD at 5 and 4 MHz |
| SCLK/MOSI skew at AMC and MAX31865 | no figure; plan 0.3 ns | OK, 0.01 ns | high | none |
| AMC_CLKIN 8 MHz | clock range, duty, level (E1.9) | OK, electrically short, not simulated | high | none; TP602 (`bring-up-provision.md`) |
| USB_DP / USB_DM | full-speed eye | OK, 29 to 32 mm, skew 0.01 ns | medium | none; TP411/TP412 eye, or enumeration |
| HSE (Y401) | start with margin, CL 20 pF | OK, margin 2.3x to 2.9x over the corners | high | none for the start-up margin; TP406 (HSE_IN), where the drive level is read (`bring-up-provision.md`) |
| LSE (Y402) | start-up on LSEDRV 11 | marginal on paper (1.07x to 1.40x), inherited, not layout-driven | medium | C21: no TP, probe at the pads of C416 and C417; time to start, LSE on MCO |
| NTC_COF / NTC_STM / NTC_WAND | +-2 degC thermoblock | OK, margin 10^3 or more on an assumed swing | medium | C5 for each channel the graph claims an accuracy figure for (TP501, TP502, TP503 with pumps and heaters switching); a channel with no claimed figure has no bring-up reading |
| STMP_AN, BREW_AN, SPARE_AN2, CURR1/2_AN | +-0.775 bar steam pressure | OK, 0.04 of a converter step or less | medium | C5 for each channel the graph claims an accuracy figure for (TP527, TP529, TP531, TP570, TP571); a channel with no claimed figure has no bring-up reading |
| VREF+ | quiet reference | OK | medium | none; TP402 |
| PT1/PT2_RTDINP | none declared (E3.1) | OK, 0.07 of a code worst case | medium | none (no accuracy declared); TP621, TP623 |
| WT1/WT2 (HX711) | none (anticipated) | OK for any existing requirement; worst 6.7 ppm of full scale on WT2_INA_P | low (HX711 noise unknown) | C21: TP671, TP673 and TP670 (WT1_DATA); read with SPI3 and PT2_CS active; limit 100 ppm of full scale |
| AMC_AIN1 / shunt Kelvin pair | none declared (E1.5) | OK, pickup 0.078 percent of the same-current signal, quadrature | medium | C22 (calibration, 1.6 %), none for the pickup alone; R607 pad 2 |
| +3V3 at U401 | within 5 percent, transient | every U401 pin under 1.4 ohm to 470 MHz; voltage not modelled | low-medium (ESL, di/dt assumed) | C21: pad of C401 (no TP on +3V3) with firmware running; limit 50 mV peak to peak |
| AMC DVDD, HLDO, DCDC | converter supply | DVDD 2.5 ohm at the 100 MHz anti-resonance, not graded (transient current not in the repository); internal nodes not assessed | low | none; C603 pad 1, C607 pad 1, TP206 |
| HX711 AVDD / DVDD | 2.6 to 5.5 V, low noise | under 0.03 ohm at 1 MHz; capacitors 17 to 21 mm away; supply rejection unknown | low | none needed (M58, closed by the owner); C25 reads the load-cell channel's noise and offset, not the supply pins |

**The limits the figures are held to, and the redone figure against each.** The firmware's pin speed, SCK and MOSI at Low (DEL-HW-MAIN-BOARD-DESIGNED.C30): 0.22 V at most as the maker's model drives it at its fast corner (7.0 ohm, 8.94 ns), against 0.3 V; no edge-time figure is a limit, since the sweep's edge columns assume 15 ohm or more and are no bound for this driver. The clock of 4 MHz or lower: read-back margin 28 ns (the MAX31865's 5 MHz leaves 3 ns). The overshoot limit of 0.3 V at the speed set (the figure of C21): met by analysis, 0.22 V at the MAX31865 pins and 0.16 V at the pads R610.1 and R611.1 at the maker's driver corner; C21's scope reading is no longer what closes it. The +3V3 reading of 50 mV peak to peak: the model gives an impedance, not a voltage, and cannot grade it. The weight-channel reading of 100 ppm of full scale (6.7 ppm modelled, from copper coupling only). The 32.768 kHz crystal's start-up at LSEDRV 11 (1.07x to 1.40x). The change of limit, from DEL-HW-MAIN-BOARD-DESIGNED.C27 to C30, needs no change of firmware behaviour, because the firmware already runs SPI3 at pin speed Low and 2 MHz, so nothing is carried to the firmware or the board that would hold the order; the grading of the firmware's configuration check follows in SOL-FW-SPI3-CHECK-GRADES-THE-LOW-SPEED-SETTING-NOT-AN-EDGE-TIME, which changes no board.

## 7. What could force a copper or placement change before ordering

Nothing here is a must. Smallest changes, in order of how likely they are to be wanted:

1. **SPI3_SCK and SPI3_MOSI branches to U620/U621** (driver-to-pin paths of 34 to 46 mm): no change on the analysis of section 2 (0.22 V against 0.3 V). Wanted only if a built board is ever read over 0.3 V with the pins at speed Low, or a faster setting is wanted. Change: put 33 ohm in the branch (SOL-HW-MAIN-BOARD-TEMPERATURE-CONVERTER-SPI-BRANCHES-SERIES-DAMPED; needs a footprint; none drawn). Today: the firmware's pin speed only.
2. **SPI3 clock rate**: set SPI3 at 4 MHz or lower in firmware (limit stays the MAX31865's 5 MHz); no copper. The firmware runs 2 MHz.
3. **The HX711 supply capacitors** (C671, C673, C676, C678): closed as it stands (M58). Wanted only if DEL-HW-BRING-UP.C25's load-cell reading shows a noise that matters and its own remedy, the common-mode pads, does not cure it. Change: move the capacitors to the pins. This is the study's suggestion; no criterion asks it.
4. **C401 at 9.1 mm from U401.11**: only if the +3V3 scope reading is over 50 mV peak to peak. Change: one more 100 nF at U401.11.
5. **Y402 and C416/C417**: if LSE is wanted and fails to start, leave unfitted (the repository's own alternative) or change C416/C417 downward; no copper.
Everything else is fine or accepted with the bring-up check named in section 6.

## 8. What this study cannot show

- It assumes ideal ground planes below the tracks except where it measured them absent; it does not model the plane cuts, slot edges and via fences as 3-D structures (return-path discontinuity radiation, EMI), so it says nothing about emissions or susceptibility to ESD. Runs with no plane under them (at most 2.0 mm on a Fast net) use the line parameters of a track over a plane.
- The maker's IBIS model is its simulation of its own driver, not a guarantee or a measurement, and the study takes from it a straight ramp behind a fixed resistance, not the model's switching tables. Stackup heights, MCU pin capacitance and output slew away from that model, MAX31865 pin rating, HX711 noise and PSRR, IRM-20 switching frequency, ferrite impedance below 100 MHz, capacitor ESL and DC-bias loss, and the slaves' output edges are not in the repository; each was assumed and swept as stated, or reported "unknown".
- Crosstalk is closed form plus a 2-D solver (two traces over a plane, no solder mask, no 3-D end effects); its accuracy against a three-dimensional solution or a measurement is not established, and it does not replace a scope reading. Pads and vias of other nets are not aggressors in the sums.
- The power model's capacitors are the nearest few and the bulk ones, joined through a plane-pair inductance; it does not solve the pour as a plane (no resonances of the pour), and the regulator is an ideal source below 100 kHz; load-step behaviour of the LT1963A, brown-out and start-up are in the circuit proof, not here.
- Mains-side nets (the AMC inputs) have no plane by design; mains-frequency capacitive pickup from Mains-class copper was checked only within 2 mm (none found).
- The Kelvin pair's pickup is an upper bound from a uniform-strip model of each mains fill, not a solution of the current distribution.
- No physical measurement: every number is a model of the file at cdb3629e, reproduced from the repository by `task sim:signal-study`.
