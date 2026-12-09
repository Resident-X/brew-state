# Steam-path assembly and pressure transducers

The condensate leg that brings the steam path to its pressure transducer, and the two pressure transducers selected for the machine. Neither is fitted. Nothing here changes the board or the firmware.

What the parts must meet is held elsewhere and cited here: the pressures, temperatures and range in `controller-board-design-constraints.md` § Steam-path transducer pressure (below, *the basis*), and the choice of form in `controller-board-function-forms.md` § The steam-path transducer. Grades are those of the basis record's § Evidence grades. Every maker figure below is **published unverified, read at source**, read on 2026-12-09 unless another day is shown; the documents are listed in § Documents read.

## What is bought

| Item | Part | Count | Where bought, price and stock |
|---|---|---|---|
| Steam-path transducer | Ashcroft S1, order code `S1 7 L 0 MGA RM FB 100#` | 1 | By quotation from Ashcroft or an Ashcroft distributor. **No price and no stock found** for this configuration |
| Brew-path transducer | Ashcroft S1, order code `S1 5 L 0 MGA RM FB 250#` | 1 | As above. **No price and no stock found** |
| Tee, two joined in place of a cross | Parker Legris `0104 04 00`, brass equal tee, 4 mm tube, M8×1 ports | 2 | RS Components, stock no. 439-824: pack of 5, £34.63 excluding VAT, 25 in stock and 10 more at another location (A1) |
| Nut | Parker Legris `0110 04 00`, brass, M8×1 | 7 fitted (6 tee ports, 1 leg adaptor), plus 1 for the brew adaptor | A Parker Legris distributor (RS Components, ERIKS, J&J Air Systems). Price and stock not read |
| Olive | Parker Legris `0124 04 00`, brass | 6 fitted, plus 1 for the brew adaptor | As for the nut. Price and stock not read |
| Tube insert | Parker Legris `0127 04 00`, brass, for 4 mm tube of 2 mm bore | 6 fitted, plus 1 for the brew adaptor | As for the nut. Price and stock not read |
| Plug for the reserved port | Parker Legris `0126 04 00`, brass | 1 | As for the nut. Price and stock not read |
| Transducer adaptor | Parker Legris `0114 04 13`, brass female stud, 4 mm tube to G1/4 | 2 (one a transducer) | J&J Air Systems: £4.66 excluding VAT, sold in tens; ERIKS: €7.65 excluding VAT, sold in tens (A2). Stock not read |
| Thread seal | Swagelok `SS-4-RS-2V`, bonded gasket for a male G1/4 parallel thread | 2 | A Swagelok authorised sales and service centre. Price and stock not read |
| Tube | Bohlender BOLA `S 1810-32`, PTFE, 2 mm bore, 4 mm outside | the leg, the stub between the tees and the brew run | Labfriend (New Zealand): 10 m pack, NZ$121.75, delivery 2 to 4 weeks; Fisher Scientific, code 15243179: 10 m pack, €138.00 (A3). Stock not read |

The tees come as two because Parker Legris's four-way cross for 4 mm tube, `0107 04 00`, is not in the maker's current distribution catalogue, whose equal crosses start at 6 mm (T1).

## The condensate leg

### Geometry

The existing steam line between the steam block and the manual steam knob valve is PTFE tube of 4 mm outside and 2 mm inside diameter (owner, 2026-12-09). It is cut once and the two ends joined through two tees, joined to each other by a short stub of the same tube. No water path is re-routed.

| Port | Takes |
|---|---|
| First tee, in | The steam line from the steam block |
| First tee, down | The condensate leg |
| First tee, to the second | The stub |
| Second tee, from the first | The stub |
| Second tee, out | The steam line on to the knob valve |
| Second tee, spare | **Reserved** for the steam-outlet PT1000 probe (`DEC-IN-STREAM-PROBES-ANTICIPATED`). Closed with the plug `0126 04 00`, which takes the olive's place under the nut, until the probe is fitted. The probe is not selected or sited here |

| Leg | Value |
|---|---|
| Tube | BOLA `S 1810-32`, PTFE, 4 mm outside, 2 mm bore |
| Orientation and fall | Vertical, straight down from the first tee, with no rise anywhere along it. Fall 150 mm |
| Length | 150 mm of tube between the two nuts, which is also the fall, plus what each fitting takes in |
| Fittings, top | Tee port: nut `0110 04 00`, olive `0124 04 00`, insert `0127 04 00` |
| Fittings, bottom | Adaptor `0114 04 13` (nut, olive and insert as above), gasket `SS-4-RS-2V`, transducer thread G1/4 A male. The transducer hangs below with its pressure port upward |
| Condensate held in front of the transducer port | π × (1 mm)² × 150 mm = 471 mm³, about 0.47 mL, in the tube bore, plus the bores of the adaptor and the transducer port, which no maker states |
| Filling | Fill the transducer port, the adaptor and the tube with water before closing the top joint, leaving **no more than 0.25 mL of gas** in the leg (the calculation below) |

The sensor body hangs on PTFE tube and is bonded to nothing, as `hardware/sunbeam-em7000/separation-basis.yaml` declares for the pressure-sensor barrier. A leg that bonds the body to the block, or replaces the PTFE, needs the owner's re-declaration of that basis. Mount the transducer low and away from both castings, and do not clamp its body to metal.

### Temperature delivered to the transducer port

The leg hangs below the steam, so the water in it is warmest at the top and does not circulate. Heat reaches the port only by conduction down the water and the tube wall, and the leg loses it through its side. That is a fin with an insulated tip:

delivered = air + (inlet − air) / cosh(m·L), with m = √(G ⁄ kA)

| Input | Value | Source |
|---|---|---|
| Inlet temperatures | The three the basis states: its media temperature figure 158.8 °C, the casting peak under the control as shipped 196.3 °C, the thermostat's upper trip bound 205 °C | The basis |
| Air round the leg | 70 °C | `controller-board-design-constraints.md` § Enclosure air temperature, a project assumption stated for the controller's enclosure and **applied here to the leg's position, which nothing has measured**. The result moves one for one with it |
| Bore area, wall area | 3.14 mm², 9.42 mm² | π × 1², π × (2² − 1²) |
| Water conductivity | 0.68 W/m·K, the highest liquid water reaches | IAPWS R15-11 (a property of water) |
| PTFE conductivity | 0.25 W/m·K | Teflon PTFE Properties Handbook, typical value, as relayed by a web search of 2026-12-09 (a secondary copy) |
| Heat-transfer coefficient to the air, radiation neglected | 2 W/m²·K | Project assumption, taken low so that the leg cools less than it will |
| kA | 0.68 × 3.14×10⁻⁶ + 0.25 × 9.42×10⁻⁶ = 4.49×10⁻⁶ W·m/K | Computed |
| G, per metre of leg | 1 ⁄ (ln 2 ⁄ (2π × 0.25) + 1 ⁄ (2 × π × 0.004)) = 1 ⁄ (0.44 + 39.8) = 0.0249 W/m·K | Computed |
| m, m·L, 1/cosh | √(0.0249 ⁄ 4.49×10⁻⁶) = 74.4 per metre; 74.4 × 0.150 = 11.2; 2.9×10⁻⁵ | Computed |

| Steam at the tees | Delivered at the port | Transducer's media rating | Verdict |
|---|---|---|---|
| 158.8 °C | 70 + 88.8 × 2.9×10⁻⁵ = **70.0 °C** | 125 °C (T4) | At or below the rating |
| 196.3 °C | 70 + 126.3 × 2.9×10⁻⁵ = **70.0 °C** | 125 °C | At or below the rating |
| 205 °C (fault bound) | 70 + 135 × 2.9×10⁻⁵ = **70.0 °C** | 125 °C | No exceedance. Recorded, and would not fail |

Halving the heat-transfer coefficient raises the delivered temperature by about 0.1 K. The transducer's own limits hold while the air round the leg stays at or under 105 °C, its ambient limit with the cable.

**Water pushed down the leg.** A rise in pressure compresses any gas left in the leg and carries hot water down. The port stays within 1 K of the air while the hot front stops 75 mm above it (cosh(74.4 × 0.075) is above 135, the largest inlet excess), so the front may travel 75 mm, which is 3.14 mm² × 75 mm = 236 mm³. Going from 1.013 bar absolute to the in-service pressure shrinks a gas to 1.013 ⁄ 6.013 of its volume, and to the fault pressure to between 1/15 and 1/17, so it gives up 83 % to 94 % of itself: 236 mm³ ⁄ 0.94 = 251 mm³. Hence at most 0.25 mL of gas. The give of the tube wall and of the diaphragm is not published and is covered by nothing but this margin.

### Ratings of the parts that hold steam

Required: pressure rating at or above the basis proof pressure, 7.5 bar gauge, and temperature rating at or above 205 °C. Fault pressure with liquid trapped, from the basis: 14.5 bar gauge at the thermostat's nominal trip, about 16 bar gauge at its tolerance. The comparison with it does not fail.

| Part | Temperature rating | Pressure rating | Required | Beside 14.5 to 16 bar |
|---|---|---|---|---|
| Tees `0104 04 00` | −60 to +250 °C (T1, p4) | Vacuum to 550 bar (T1, p4), the range's figure | Met | Above |
| Nut `0110 04 00`, olive `0124 04 00`, insert `0127 04 00` | As the tees (T1, p4; parts p12 and p15) | As the tees | Met | Above |
| Plug `0126 04 00` | As the tees (T1, p4; part p14) | As the tees | Met | Above |
| Adaptor `0114 04 13` | As the tees (T1, p4; part p8) | As the tees | Met | Above |
| Tube `S 1810-32`, leg and stub | −200 to +260 °C (T2) | Burst 140 bar at 23 °C (T3, p12); working pressure 25 % of burst, 35 bar (T2); reduction factor 0.28 at 250 °C, the tabulated factor next above 205 °C (T2a): 35 × 0.28 = **9.8 bar** | Met | **Below. The tube is the weakest of the added parts** |
| Gasket `SS-4-RS-2V` | FKM, at most 204 °C (T5, *Gasket, O-Ring Materials*) | The maker's parallel-thread ratings for a 1/4 connection are tested with this gasket kind, 400 bar stainless, 200 bar brass, at ambient (T6, p13) | See below | Above |

- **The gasket is not a part that holds steam.** It seals the transducer thread at the dead end of the water-filled leg, where the temperature is the delivered one above, beside a transducer rated 125 °C. Its 204 °C is recorded and is under 205 °C by 1 K.
- **The fittings' temperature figure is conditional.** The catalogue states −60 to +250 °C without a sealing washer and with metal tubing. With a polymer tube the tube's own rating governs, which is the row above; the tee and adaptor joints on the tube carry no washer.
- **The tube's two figures disagree.** The maker's graph of working pressure against bore (T2a) reads about 20 bar at 20 °C for a 2 mm bore with a 1 mm wall, against 35 bar from the burst figure of the part. The table takes the part's own figure. On the graph's figure the tube would hold about 7.5 bar at 205 °C, at the required proof pressure with no margin.
- **No maker states what pressure the olive holds on a PTFE tube.** The fitting figures are the metal parts'.
- The existing line is PTFE of the same size, from an unknown maker, so the added tube does not make the path weaker by its form; whether it is weaker than the factory tube is not known.

## Steam-path transducer

Selected: **Ashcroft S1**, 316L fitting, G1/4 A male process thread (`MGA`), ratiometric output (`RM`), shielded 1 m cable (`FB`), range code `100#`. It is analogue, on the spare analogue header **J523** (conversion input PC5). The I²C header J521 stays on the board, unused.

| Figure | Part | Required | Verdict | Source |
|---|---|---|---|---|
| Full scale | 100 psi, 6.895 bar | 2.0 to 25 bar, above 5 bar | Met | T4, p5 |
| Proof | 2 × full scale, 13.8 bar | At least 7.5 bar | Met | T4, p5 |
| Burst | 5 × full scale, 34.5 bar | At least 10 bar | Met | T4, p5 |
| Media temperature | −40 to +125 °C | At least the delivered 70.0 °C | Met | T4, p1 |
| Ambient temperature | −40 to +105 °C with the cable | The air, 70 °C | Met | T4, p1 |
| Accuracy at reference temperature | ±1.0 % of span, ±0.069 bar | ±0.25 bar | Met | T4, p1 |
| Total error band, with thermal error | ±1.0 % of span from 0 to 85 °C: ±0.069 bar at the delivered temperature. ±2.0 % from 85 to 125 °C: ±0.138 bar | ±0.25 bar | Met | T4, p1 |
| Supply and signal | 5 V ± 10 %, 5 mA; ratiometric, 10 % to 90 % of supply | Header J523: 5 V on pin 1, ground on pin 3, signal on pin 4 through a 10 kΩ over 20 kΩ divider | Met: the signal reaches at most 3.3 V at the converter with the supply at the top of its tolerance | T4, p2; `hardware/sunbeam-em7000/main-board/sheets/52-flow-pressure-and-spare-analogue-inputs.yaml` |
| Process thread | G1/4 A male | The adaptor | Met | T4, p3 |

- Wire supply to J523 pin 1, common to pin 3 and output to pin 4. Pin 2 is not used. **Connect no shield or case lead**: it would join the wetted body to the board and bypass the insulation. The ratiometric output has no reverse-polarity protection (T4, p1).
- The part's accuracy is not the channel's. The board's own terms (divider, 5 V feed and rail) are in `hardware/sunbeam-em7000/main-board/error-budget.md` § 3.4: 0.228 bar uncalibrated at the full scale of a sensor of this size and 1 % class, with the 5 V rail's tolerance a further term that grows with the reading.
- A substitute takes the same leg if it has a G1/4 male thread; another thread needs another adaptor.

### Candidates judged

| Candidate | Interface | Outcome |
|---|---|---|
| XIDIBEI XDB401, the owner's preference (T7) | I²C | Not selected: **no withstand published** (an insulation resistance only) and **no media temperature rating** (an operating range only) |
| Honeywell MIP, digital (T8) | I²C | Not selected: **no media temperature rating**; its −40 to +125 °C is an operating range, which the basis does not accept in its place. Withstand 1000 Vac, 60 s |
| TE M3200, digital (T9, 08/2018 copy; the maker's later revision could not be fetched) | I²C | Not selected: **no media temperature rating** (operating −20 to +85 °C) |
| Sensata PTE7300, 10 bar (T10) | I²C | Not selected: meets full scale, proof, burst, media temperature (−40 to +125 °C) and accuracy (±1.5 % of full scale, ±0.15 bar), but **publishes no withstand** |
| Ashcroft S1 (T4) | Analogue | **Selected** |

A part whose maker publishes a withstand is taken before one that publishes none, and an unpublished rating of a safety barrier is never carried to bring-up (`DEC-UNPUBLISHED-MAKER-FIGURES-CARRIED-TO-BRING-UP`), so no I²C candidate qualifies and the part is analogue.

### Insulation between circuit and wetted body

| Figure | As published | Source |
|---|---|---|
| Withstand, test voltage | 500 Vac, *Insulation Withstand Voltage* | T4, p1 |
| Duration | Not published | T4 |
| Test points | Not published | T4 |
| Rated working isolation voltage | Not published | T4 |
| Insulation resistance (not a withstand) | Over 100 MΩ at 100 Vdc | T4, p1 |

## Brew-path transducer

Selected: **Ashcroft S1**, accuracy class `5`, 316L fitting, G1/4 A male process thread, ratiometric output, shielded 1 m cable, range code `250#`. Analogue, on header **J524** (conversion input PA6).

| Figure | Part | Required | Verdict | Source |
|---|---|---|---|---|
| Full scale | 250 psi, 17.2 bar | Covers the brew pump's maximum, 15 bar: the Ulka EP5's nameplate figure, not read from a maker's datasheet (`reference-machine.md` § Already fitted, *Other figures*) | Met | T4, p5 |
| Proof | 2 × full scale, 34.5 bar | At least 15 bar | Met | T4, p5 |
| Burst | 5 × full scale, 86.2 bar | Recorded beside the pump's 15 bar | Recorded | T4, p5 |
| Media temperature | −40 to +125 °C | At least 113 °C, the coffee thermostat's upper trip bound, 110 + 3 (`reference-machine.md` § Protection) | Met, by 12 K | T4, p1 |
| Margin to the coffee casting peak as shipped, 158.8 °C (`docs/casting-peak.md`) | −33.8 K: the rating is below it | Recorded, does not fail | Recorded | Computed |
| Accuracy at reference temperature | ±0.5 % of span, ±0.086 bar | Recorded | Recorded | T4, p1 |
| Total error band, with thermal error | ±1.0 % of span from 0 to 85 °C, ±0.17 bar; ±2.0 % from 85 to 125 °C, ±0.34 bar, which is the figure at a 113 °C tap | Recorded | Recorded | T4, p1 |
| Resolution through J524 and the converter | A span of 80 % of the 5 V supply over 17.2 bar, times the divider's 2/3, is 155 mV/bar at the pin; one 16-bit code of 3.3 V, 50.4 µV, is **0.33 mbar**; the converter's noise, 232.8 µV RMS on PA6, is **1.5 mbar RMS** | Recorded | Recorded | Computed; `converter-resolution-and-settling.md` |
| Supply and signal | 5 V ± 10 %; ratiometric 0.5 V to 4.5 V at 5 V | Header J524: 5 V on pin 1, ground on pin 3, signal on pin 4 | Met | T4, p2 |
| Process thread | G1/4 A male | The adaptor | Met | T4, p3 |

No brew pressure accuracy is declared yet. These accuracy and resolution figures are what `DEL-DELIVERY-PROFILE-SEGMENTS.C20` reads when it declares one and checks the part against it. Among the candidates that meet every other figure this is the best published accuracy, being the only one.

**Condition on fitting.** At whichever tap position the brew-path inspection gives (`DEL-BENCH-SAFETY-CHAIN-INSPECTION.C2`), the sensor connects to the water path through PTFE tube, as the signed separation basis declares: tube `S 1810-32` into the adaptor `0114 04 13` with nut, olive and insert, and the gasket `SS-4-RS-2V` on the thread. A connection that bonds the body to the block or replaces the PTFE needs the owner's re-declaration. Connect no shield or case lead. The tap itself is not designed here. At up to 113 °C the tube's part figure is 35 × 0.53 (the factor at 150 °C) = 18.6 bar against the pump's 15 bar; the maker's graph figure would give about 10 bar, below it, so the tap's design settles which holds before the tube is pressurised by the brew pump.

### Candidates judged

| Candidate | Outcome |
|---|---|
| Ashcroft S1 (T4) | **Selected** |
| Honeywell MIP, ratiometric (T11) | Not selected: **no media temperature rating** (operating −40 to +125 °C only). It publishes the better total error, ±0.75 % of span, and a 500 Vac, 60 s withstand |
| TE M3200, analogue (T9) | Not selected: **no media temperature rating** (operating range only) |
| XIDIBEI XDB401 (T7) | Not selected: **no media temperature rating, no withstand published** |
| WIKA A-10 (function-forms record, S13, read 2026-10-23) | Not selected: **media limit 100 °C**, under 113 °C |
| Danfoss MBS 3000 (function-forms record, S14, read 2026-10-23) | Not selected: **media limit 85 °C** |

### Insulation between circuit and wetted body

| Figure | As published | Source |
|---|---|---|
| Withstand, test voltage | 500 Vac, *Insulation Withstand Voltage* | T4, p1 |
| Duration | Not published | T4 |
| Test points | Not published | T4 |
| Rated working isolation voltage | Not published | T4 |
| Insulation resistance (not a withstand) | Over 100 MΩ at 100 Vdc | T4, p1 |

## Documents read

All on 2026-12-09. Page numbers are the PDF's.

| No. | Document | Address |
|---|---|---|
| T1 | Parker Legris Rectus Distribution Catalogue, compression fittings, a distributor's copy dated 2023. The maker's own address refused the download | http://lefort.be/wp-content/uploads/LEGRIS-COMPRESSION-FITTINGS.pdf |
| T2 | Bohlender BOLA, PTFE tubing `S 1810`, product page | https://www.bola.de/en/Tubing-BOLA/S-1810-00 |
| T2a | Bohlender BOLA, Pressure Resistance (graph and reduction factors, images on the page) | https://www.bola.de/en/Technical-information/Tubing-Films-Tiles/Pressure-Resistance/ |
| T3 | BOLA catalogue extract, a distributor's copy of 2017 | https://www.verre-equipements.fr/wp-content/uploads/2017/05/BOLA_eng.pdf |
| T4 | Ashcroft S1 pressure transducer, `S1_transducer_ds_RevI_19-May-26` | https://www.ashcroft.com/wp-content/uploads/2026/05/datasheet-s1-pressure-transducer-oem-ashcroft.pdf |
| T5 | Swagelok, Pipe Fittings, MS-01-147 | https://www.swagelok.com/downloads/webcatalogs/en/ms-01-147.pdf |
| T6 | Swagelok, Gaugeable Tube Fittings and Adapter Fittings, MS-01-140, Rev AJ, February 2026 | https://www.swagelok.com/downloads/webcatalogs/en/ms-01-140.pdf |
| T7 | XIDIBEI XDB401 product pages | https://xdbsensor.com/product/xdb401-pro-ss316l-pressure-transducer-for-coffee-machine/ and https://xdbsensor.com/product/xdb401-economical-pressure-transducer/ |
| T8 | Honeywell MIP Series, digital output, 3012-0317-A, 02/23 | https://prod-edam.honeywell.com/content/dam/honeywell-edam/sps/siot/en-us/products/sensors/pressure-sensors/industrial-pressure-sensors/mip-series/documents/sps-sst-mip-series-digital-datasheet.pdf |
| T9 | TE Connectivity M3200, 08/2018 | https://www.farnell.com/datasheets/3007269.pdf |
| T10 | Sensata PTE7300 Series, Rev. 02/14/23 | https://www.farnell.com/datasheets/3936426.pdf |
| T11 | Honeywell MIP Series, 32354483 Issue D, 11/22 | https://prod-edam.honeywell.com/content/dam/honeywell-edam/sps/siot/en-us/products/sensors/pressure-sensors/industrial-pressure-sensors/mip-series/documents/sps-sst-mip-series-pressure-datasheet-32354483-en.pdf |
| A1 to A3 | Distributor listings, as returned by a web search | A1 https://uk.rs-online.com/web/p/compression-fittings/0439824; A2 https://jjairsystems.co.uk/product-category/pneumatics/compression-fittings/legris-0114-stud-fitting/ and https://shop.eriks.be/en/pneumatic-components-fittings-tubings-compression-fittings/0114-series-brass-female-stud-coupling-bsp-parallel-thread-pr-ec010331-0027/; A3 https://www.labfriend.co.nz/ptfe-tubing-200-x-400mm-100-mm-wall-pack-of-10-m and https://fishersci.ie/shop/products/bola-ptfe-tubing-32/15243179 |
