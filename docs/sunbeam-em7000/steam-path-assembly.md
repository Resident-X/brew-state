# Steam-path assembly and pressure transducers

The condensate leg that brings the steam path to its pressure transducer, and the two pressure transducers selected for the machine. Neither is fitted. Nothing here changes the board or the firmware.

What the parts must meet is held elsewhere and cited here: the pressures, temperatures and range in `controller-board-design-constraints.md` § Steam-path transducer pressure (below, *the basis*), and the choice of form in `controller-board-function-forms.md` § The steam-path transducer. Grades are those of the basis record's § Evidence grades. Every maker figure below is **published unverified, read at source**, read on 2026-12-09 unless another day is shown; the documents are listed in § Documents read.

## What is bought

Distributor prices exclude VAT. Duncan Rogers rows (A4) are priced from one piece, with no pack size stated.

| Item | Part | Count | Where bought, price and stock |
|---|---|---|---|
| Steam-path transducer | Ashcroft S1, order code `S1 7 L 0 MGA RM FB 100#` | 1 | **Quotation only**: Ashcroft, Collins or Kodiak Controls (A5). No public price or stock |
| Brew-path transducer | Ashcroft S1, order code `S1 5 L 0 MGA RM FB 250#` | 1 | As above |
| Tee, two joined in place of a cross | Parker Legris `0104 04 00`, brass equal tee, 4 mm tube, M8×1 ports | 2 | RS Components, stock no. 439-824: pack of 5, £34.63, 25 in stock and 10 more at another location (A1). Duncan Rogers: £9.87 each, none in stock (A4) |
| Union, stainless section to PTFE section | Parker Legris `0106 04 00`, brass equal connector | 1 | Duncan Rogers: £4.81; stock not shown (A4) |
| Brass nut | Parker Legris `0110 04 00`, M8×1 | 5 on the leg and tees, 1 on the brew adaptor | Duncan Rogers: £1.00, 43 in stock (A4) |
| Brass olive | Parker Legris `0124 04 00` | 4 on the leg and tees, 1 on the brew adaptor | Duncan Rogers: £0.39, 100 in stock (A4) |
| Tube insert, PTFE joints | Parker Legris `0127 04 00`, brass, for 4 mm tube of 2 mm bore | 4 on the leg and tees, 1 on the brew adaptor | Duncan Rogers: £0.56; stock not shown (A4) |
| Steel nut, stainless joints | Parker Legris `0110 04 00 40` | 4 | Duncan Rogers: £3.07, **none in stock** (A4) |
| Steel olive, stainless joints | Parker Legris `0124 04 00 40` | 4 | Duncan Rogers: £1.60, 41 in stock (A4) |
| Plug for the reserved port | Parker Legris `0126 04 00`, brass | 1 | Duncan Rogers: £2.15, 6 in stock (A4) |
| Transducer adaptor | Parker Legris `0114 04 13`, brass female stud, 4 mm tube to G1/4 | 2 (one a transducer) | Duncan Rogers: £6.74, 1 in stock (A4). J&J Air Systems: £4.66, sold in tens; ERIKS: €7.65, sold in tens (A2), stock not read |
| Thread seal | SND Seals `WASTC131815COP`, annealed copper washer, DIN 7603 form A, 13.5 × 18 × 1.5 mm | 2 | SND Seals: pack of 100; price shown only to a signed-in buyer, stock not shown (T7) |
| Stainless tube | Seamless fully annealed 316/316L, EN ISO 1127, 4 mm outside, 1.0 mm wall, to the tube maker's ordering instruction (T5) | the leg's upper section and the stub between the tees | A Swagelok authorised sales and service centre. Price and stock not read |
| PTFE tube | Bohlender BOLA `S 1810-32`, 2 mm bore, 4 mm outside | the leg's lower section | Labfriend (New Zealand): 10 m pack, NZ$121.75, delivery 2 to 4 weeks; Fisher Scientific, code 15243179: 10 m pack, €138.00 (A3). Stock not read |

**No tube is listed for the brew run**: none found meets its rating (§ Brew run).

The tees come as two because Parker Legris's four-way cross for 4 mm tube, `0107 04 00`, is not in the maker's current distribution catalogue, whose equal crosses start at 6 mm (T1).

## The condensate leg

### Geometry

The existing steam line between the steam block and the manual steam knob valve is PTFE tube of 4 mm outside and 2 mm inside diameter (owner, 2026-12-09). It is cut once and the two ends joined through two tees, joined to each other by a short stub of the stainless tube. No water path is re-routed. The existing line is the owner's tube, not a part selected or rated here.

The leg has two sections. The upper one is stainless tube, because no PTFE tube of this size holds the proof pressure at the highest steam temperature (§ Ratings). It cools the water enough that the PTFE section below it, which keeps the transducer insulated from the water path's metal, stays inside its rating.

| Port | Takes |
|---|---|
| First tee, in | The steam line from the steam block (brass nut, brass olive, insert) |
| First tee, down | The leg's stainless section (steel nut, steel olive) |
| First tee, to the second | The stainless stub (steel nut, steel olive) |
| Second tee, from the first | The stainless stub (steel nut, steel olive) |
| Second tee, out | The steam line on to the knob valve (brass nut, brass olive, insert) |
| Second tee, spare | **Reserved** for the steam-outlet PT1000 probe (`DEC-IN-STREAM-PROBES-ANTICIPATED`). Closed with the plug `0126 04 00`, which takes the olive's place under a brass nut, until the probe is fitted. The probe is not selected or sited here |

| Leg | Value |
|---|---|
| Upper section | Stainless tube, 4 mm outside, 2 mm bore, **150 mm** between the first tee's nut and the union's |
| Lower section | BOLA `S 1810-32`, PTFE, 4 mm outside, 2 mm bore, **100 mm** between the union's nut and the adaptor's |
| Orientation and fall | Vertical, straight down from the first tee, with no rise anywhere along it. Fall 250 mm, which is also the tube length, plus what each fitting takes in. That the machine has this room has not been measured |
| Union | `0106 04 00`: steel nut and olive on the stainless, brass nut, olive and insert on the PTFE |
| Fittings, bottom | Adaptor `0114 04 13` (brass nut, olive and insert), copper washer `WASTC131815COP`, transducer thread G1/4 A male. The transducer hangs below with its pressure port upward |
| Condensate held in front of the transducer port | π × (1 mm)² × 250 mm = 785 mm³, about 0.79 mL, in the tube bore, plus the bores of the union, adaptor and transducer port, which no maker states |
| Filling | Fill the transducer port, the adaptor and both sections with water before closing the top joint, leaving **no more than 0.25 mL of gas** in the leg (the calculation below) |

The fittings' maker recommends its brass fittings on "steel" tube with its steel nut and olive, and does not name stainless steel (T1, p5). **Condition:** pressure-check the stainless joints before the leg is used.

The sensor body hangs on PTFE tube and is bonded to nothing, as `hardware/sunbeam-em7000/separation-basis.yaml` declares for the pressure-sensor barrier. A leg that bonds the body to the block, or replaces the PTFE section, needs the owner's re-declaration of that basis. Mount the transducer low and away from both castings, do not clamp its body to metal, and keep the union and the stainless tube clear of it.

### Temperature delivered to the transducer port

The leg hangs below the steam, so the water in it is warmest at the top and does not circulate. Heat travels down only by conduction along the water and the tube wall, and each section loses it through its side. Each section is a fin; the lower one ends insulated and is the upper one's load.

union = air + (inlet − air) / (cosh(m₁L₁) + β·sinh(m₁L₁)); port = air + (union − air) / cosh(m₂L₂), with m = √(G ⁄ kA) and β = (kA₂·m₂) ⁄ (kA₁·m₁)

| Input | Value | Source |
|---|---|---|
| Inlet temperatures | The three the basis states: its media temperature figure 158.8 °C, the casting peak under the control as shipped 196.3 °C, the thermostat's upper trip bound 205 °C | The basis |
| Air round the leg | 70 °C | `controller-board-design-constraints.md` § Enclosure air temperature, a project assumption stated for the controller's enclosure and **applied here to the leg's position, which nothing has measured**. The result moves with it |
| Bore area, wall area | 3.14 mm², 9.42 mm² | π × 1², π × (2² − 1²) |
| Water conductivity | 0.68 W/m·K, the highest liquid water reaches | IAPWS R15-11 (a property of water) |
| Stainless conductivity | 18 W/m·K, the 200 °C figure, the highest in the range | T6 |
| PTFE conductivity | 0.25 W/m·K | Teflon PTFE Properties Handbook, typical value, as relayed by a web search of 2026-12-09 (a secondary copy) |
| Heat-transfer coefficient to the air, radiation neglected | 2 W/m²·K | Project assumption, taken low so that the leg cools less than it will |
| Upper section: kA₁, G₁, m₁, m₁L₁ | 18 × 9.42×10⁻⁶ + 0.68 × 3.14×10⁻⁶ = 1.72×10⁻⁴ W·m/K; 2 × π × 0.004 = 0.0251 W/m·K; 12.1 per metre; 1.81 | Computed |
| Lower section: kA₂, G₂, m₂, m₂L₂ | 0.25 × 9.42×10⁻⁶ + 0.68 × 3.14×10⁻⁶ = 4.49×10⁻⁶ W·m/K; 1 ⁄ (ln 2 ⁄ (2π × 0.25) + 1 ⁄ (2 × π × 0.004)) = 0.0249 W/m·K; 74.4 per metre; 7.44 | Computed |
| β; the two attenuations | 3.34×10⁻⁴ ⁄ 2.08×10⁻³ = 0.161; 1 ⁄ (3.15 + 0.161 × 2.99) = 0.275; 1 ⁄ cosh 7.44 = 0.0012 | Computed |

| Steam at the tees | At the union | Delivered at the port | Transducer's media rating | Verdict |
|---|---|---|---|---|
| 158.8 °C | 70 + 88.8 × 0.275 = 94.5 °C | 70 + 24.5 × 0.0012 = **70.0 °C** | 125 °C (T4) | At or below the rating |
| 196.3 °C | 70 + 126.3 × 0.275 = 104.8 °C | **70.0 °C** | 125 °C | At or below the rating |
| 205 °C (fault bound) | 70 + 135 × 0.275 = 107.2 °C | **70.0 °C** | 125 °C | No exceedance. Recorded, and would not fail |

Halving the heat-transfer coefficient puts the union at 131 °C at the fault bound and raises the port by about 0.6 K. The transducer's own limits hold while the air round the leg stays at or under 105 °C, its ambient limit with the cable.

**Water pushed down the leg.** A rise in pressure compresses any gas left in the leg and carries hot water down. Going from 1.013 bar absolute to the in-service pressure shrinks a gas to 1.013 ⁄ 6.013 of its volume, and to the fault pressure to between 1/15 and 1/17, so it gives up 83 % to 94 % of itself: at most 0.94 × 250 = 235 mm³ from 0.25 mL of gas, or 75 mm of bore. So the hot front stops half way down the stainless section. With steam temperature carried to that point, the 75 mm left gives 1 ⁄ (1.44 + 0.161 × 1.04) = 0.622, and the union reaches at most 70 + 135 × 0.622 = **154 °C** (172 °C with the coefficient halved), the port still 70 °C. The give of the tube walls and of the diaphragm is not published and is covered by nothing but this margin.

### Ratings

Required of every part that holds steam: pressure rating at or above the basis proof pressure, 7.5 bar gauge, and temperature rating at or above 205 °C. Fault pressure with liquid trapped, from the basis: 14.5 bar gauge at the thermostat's nominal trip, about 16 bar gauge at its tolerance. The comparison with it does not fail. A temperature between two tabulated reduction factors takes the factor of the next one above, and where a maker's figures disagree the lower governs.

| Part | Temperature rating | Pressure rating | Required | Beside 14.5 to 16 bar |
|---|---|---|---|---|
| Tees `0104 04 00` | −60 to +250 °C (T1, p4) | Vacuum to 550 bar (T1, p4), the range's figure | Met | Above |
| Union `0106 04 00`; brass and steel nuts and olives; insert `0127 04 00` | As the tees (T1, p4; parts p11 to p13 and p15) | As the tees; the maker's assembly figure for steel tube of 2 mm bore, 4 mm outside, with steel nut and olive is 550 bar (T1, p5) | Met | Above |
| Plug `0126 04 00` | As the tees (T1, p4; part p14) | As the tees | Met | Above |
| Adaptor `0114 04 13` | As the tees (T1, p4; part p8) | As the tees | Met | Above |
| Stainless tube, upper section and stub | Factor tabulated at 315 °C, the next above 205 °C (T5, Table 26) | 670 bar for 4 mm × 1.0 mm (T5, Table 4) × 0.85 (316/316L, Table 26) = **569 bar** | Met | Above |
| Copper washer `WASTC131815COP` | At most 300 °C (T7) | At most 200 bar (T7), both figures stated for the maker's copper washers as a class | Met | Above |

**The PTFE section holds condensate, not steam**: the filling limit keeps the hot front in the stainless section. It is rated at the temperatures the calculation above puts at its top.

| PTFE section, `S 1810-32` | Value |
|---|---|
| Temperature rating | −200 to +260 °C (T2), above 205 °C |
| Maker's two room-temperature figures | Burst 140 bar, working at 25 % of it, 35 bar (T2, T3); graph of working pressure, 2 mm bore and 1 mm wall, about 20 bar (T2a). **The lower governs: 20 bar** |
| Union at 94.5 to 107.2 °C (water at rest) | 20 × 0.53 (factor at 150 °C) = **10.6 bar**, above the 7.5 bar required, below the fault pressure |
| Union at 154 °C, or 172 °C with the coefficient halved (water pushed down) | 20 × 0.39 (factor at 200 °C) = **7.8 bar**, above 7.5 bar |
| At 205 °C, which it reaches only if the leg is filled with more gas than allowed | 20 × 0.28 (factor at 250 °C) = 5.6 bar, **below** the proof pressure |

- **The PTFE section is the weakest added part**, and below the 14.5 to 16 bar fault pressure.
- **The fittings' temperature figure is conditional.** The catalogue states −60 to +250 °C without a sealing washer and with metal tubing. On the PTFE joints the tube's own rating governs; no fitting joint on a tube carries a washer.
- **No maker states what pressure the olive holds on a PTFE tube.** The fitting figures are the metal parts'.
- **The washer needs a flat seating face on the transducer.** The washer goes between the transducer's shoulder and the adaptor's end face, 13.5 mm inside against the thread's 13.2 mm (T4, p5). The S1 datasheet draws one general threaded end, shows no seating face for `MGA`, and says to consult Ashcroft for dimensional drawings (T4, p5). **Condition, not yet confirmed:** get Ashcroft's drawing with the quotation and confirm a flat face; if there is none, the seal is selected again. The adaptor's end face is not drawn by its maker either.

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
- The part's accuracy is not the channel's. The firmware reads a draw between 0.25 and 1.8 bar and ready at 2.0 bar (`firmware/params/steam_control.declaration`). With the board's terms (`hardware/sunbeam-em7000/main-board/error-budget.md` § 3.4: divider ratio 0.97 %, 5 V rail 2.5 %, feed fuse drop at most 1.04 %, together 4.51 % of the signal) this part's worst case is 0.069 + (p + 0.862) × 0.0451 bar at a reading p, 0.862 bar being the signal's offset (0.125 × 6.895): **0.12 bar at 0.25 bar, 0.19 bar at 1.8 bar, 0.20 bar at 2.0 bar**, inside ±0.25 bar. It passes ±0.25 bar at about 3.1 bar, and **near full scale it is 0.42 bar, outside it**. The converter's own errors have typical figures only and are not in the sum.
- A substitute takes the same leg if it has a G1/4 male thread; another thread needs another adaptor.

### Candidates judged

Judged against this channel's own figures: media temperature at or above the delivered 70.0 °C.

| Candidate | Interface | Outcome |
|---|---|---|
| XIDIBEI XDB401, the owner's preference (T7a) | I²C | Not selected: **no withstand published** (an insulation resistance only) and **no media temperature rating** (an operating range only) |
| Honeywell MIP, digital (T8) | I²C | Not selected: **no media temperature rating**; its −40 to +125 °C is an operating range, which the basis does not accept in its place. Withstand 1000 Vac, 60 s |
| TE M3200, digital (T9, 08/2018 copy; the maker's later revision could not be fetched) | I²C | Not selected: **no media temperature rating** (operating −20 to +85 °C) |
| Sensata PTE7300, 10 bar (T10) | I²C | Not selected: meets full scale, proof, burst, media temperature (−40 to +125 °C) and accuracy (±1.5 % of full scale, ±0.15 bar), but **publishes no withstand** |
| WIKA A-10, ratiometric (T12) | Analogue | Not selected: **no burst pressure published**. Media to 80 °C, insulation voltage 500 V DC |
| WIKA S-20, ratiometric (T13) | Analogue | Not selected: **no burst pressure published** |
| Danfoss MBS 3000 and 3050 (function-forms record, S14, read 2026-10-23) | Analogue | Not selected: **no withstand published** (insulation resistance only). Media to 85 °C |
| Danfoss MBS 3200 (T14) | Analogue | Not selected: **no withstand voltage published** (insulation resistance, and a mains-frequency test with no voltage stated) |
| Core Sensors CS10 (T15) | Analogue | Not selected: **no withstand published**; thermal error stated only to 60 °C |
| Honeywell MLH (T16) | Analogue | Not selected: **no media temperature rating, no withstand published** |
| Honeywell PX3 (function-forms record, S12) | Analogue | Not selected: the maker does not recommend it for water or steam |
| Nidec P-7100 (function-forms record, S15, read 2026-10-23) | Analogue | Not selected: **no media temperature rating** (operating −20 to 70 °C) |
| Ashcroft G2 (T17) | Analogue | Not selected: **no media temperature rating** (operating range only) |
| Gems 3100 (T18) | Analogue | Not selected: **no media temperature rating, no withstand published** |
| Ashcroft S1 (T4) | Analogue | **Selected**, quotation only |

A part whose maker publishes a withstand is taken before one that publishes none, and an unpublished rating of a safety barrier is never carried to bring-up (`DEC-UNPUBLISHED-MAKER-FIGURES-CARRIED-TO-BRING-UP`). So no I²C candidate qualifies, the part is analogue, and the parts sold with public prices that lack a withstand do not come ahead of it. **No candidate with a published price and stock meets every figure**; the selected part's price and stock are absent until quoted.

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

**Condition on fitting.** At whichever tap position the brew-path inspection gives (`DEL-BENCH-SAFETY-CHAIN-INSPECTION.C2`), the sensor connects to the water path through PTFE tube, as the signed separation basis declares. A connection that bonds the body to the block or replaces the PTFE needs the owner's re-declaration. Connect no shield or case lead. The tap itself is not designed here. **No PTFE tube is selected (§ Brew run), so this sensor is not to be connected and pressurised yet.**

### Brew run

Required of each part: at or above the pump's 15 bar, at 113 °C. Reduction factors and disagreeing figures are read as in § Ratings.

| Part | At 113 °C | Verdict |
|---|---|---|
| Nut `0110 04 00`, olive `0124 04 00`, insert `0127 04 00` | −60 to +250 °C, vacuum to 550 bar, the range's figures (T1, p4; parts p12 and p15), with the two conditions of § Ratings on a PTFE joint | Met |
| Adaptor `0114 04 13` | As above (T1, p4; part p8) | Met |
| Copper washer `WASTC131815COP` | At most 300 °C and 200 bar (T7), with the flat-face condition of § Ratings | Met |
| PTFE tube | **None selected.** Each tube judged fails below | **Not met** |

| PTFE tube, 2 mm bore, 4 mm outside | Rating at 113 °C | Outcome |
|---|---|---|
| BOLA `S 1810-32` (T2, T2a) | Lower figure 20 bar × 0.53 = 10.6 bar (the part's burst figure alone would give 35 × 0.53 = 18.6 bar) | Fails |
| Adtech (T19) | Its 2026 table: 25 bar at 20 °C, **13.2 bar at 150 °C**. Its 2022 chart reads higher; the lower governs | Fails |
| Parker Parflex `201-0400100` (T20) | 20 bar at 23 °C, and about half of that by its derating curve: about 10 bar | Fails |
| Nexo Air (T21) | 20 bar × 45 % (at 150 °C) = 9 bar | Fails |
| Tubes International `WT-CLPTFE-02X04` (T22) | 20 bar × 0.53 = 10.6 bar | Fails |
| SERTO `431.0100.000` (T23) | 46 bar at 23 °C; **no reduction for temperature published** for the tube | Not sourced |

A thicker wall would hold more, but no maker was found stating a figure for a 4 mm tube of smaller bore with a temperature reduction. For 6 mm outside and 2 mm bore, Adtech's 2026 graph reads about 114 bar burst, 28.5 bar working, 15.1 bar at 150 °C: 0.1 bar over on a graph reading, needing 6 mm fittings and an insert not found, so it is not selected.

### Candidates judged

Judged against this channel's own figures: media temperature at or above 113 °C.

| Candidate | Outcome |
|---|---|
| Ashcroft S1 (T4) | **Selected**, quotation only |
| Honeywell MIP, ratiometric (T11) | Not selected: **no media temperature rating** (operating −40 to +125 °C only). It publishes the better total error, ±0.75 % of span, and a 500 Vac, 60 s withstand |
| TE M3200, analogue (T9) | Not selected: **no media temperature rating** (operating range only) |
| XIDIBEI XDB401 (T7a) | Not selected: **no media temperature rating, no withstand published** |
| WIKA A-10 (T12) | Not selected: ratiometric **media limit 80 °C**, under 113 °C |
| WIKA S-20 (T13) | Not selected: **no burst pressure published** |
| Danfoss MBS 3000 (function-forms record, S14, read 2026-10-23) | Not selected: **media limit 85 °C** |
| Danfoss MBS 3200 (T14) | Not selected: media to 125 °C, but **no withstand voltage published** |
| Core Sensors CS10 (T15) | Not selected: **no withstand published** |
| Honeywell MLH (T16), Ashcroft G2 (T17), Gems 3100 (T18) | Not selected: **no media temperature rating** |
| Honeywell PX3 (function-forms record, S12) | Not selected: not recommended for water |
| Nidec P-7100 (function-forms record, S15) | Not selected: operating to 70 °C |

As on the steam path, no candidate with a published price and stock meets every figure, and the selected part is by quotation.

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
| T5 | Swagelok, Tubing Data, MS-01-107, Rev W, October 2023 | https://www.swagelok.com/downloads/webcatalogs/en/MS-01-107.pdf |
| T6 | Fagersta (Marcegaglia), 316L bar data sheet R425.10, 2025 Edition 2 | https://www.fagersta.marcegaglia.com/wp-content/uploads/2023/07/316L-R425.10-ENG-2025-Edition-2.pdf |
| T7 | SND Seals, copper washers | https://www.sndseals.com/en/products/15/copper-washers |
| T7a | XIDIBEI XDB401 product pages | https://xdbsensor.com/product/xdb401-pro-ss316l-pressure-transducer-for-coffee-machine/ and https://xdbsensor.com/product/xdb401-economical-pressure-transducer/ |
| T8 | Honeywell MIP Series, digital output, 3012-0317-A, 02/23 | https://prod-edam.honeywell.com/content/dam/honeywell-edam/sps/siot/en-us/products/sensors/pressure-sensors/industrial-pressure-sensors/mip-series/documents/sps-sst-mip-series-digital-datasheet.pdf |
| T9 | TE Connectivity M3200, 08/2018 | https://www.farnell.com/datasheets/3007269.pdf |
| T10 | Sensata PTE7300 Series, Rev. 02/14/23 | https://www.farnell.com/datasheets/3936426.pdf |
| T11 | Honeywell MIP Series, 32354483 Issue D, 11/22 | https://prod-edam.honeywell.com/content/dam/honeywell-edam/sps/siot/en-us/products/sensors/pressure-sensors/industrial-pressure-sensors/mip-series/documents/sps-sst-mip-series-pressure-datasheet-32354483-en.pdf |
| T12 | WIKA A-10, PE 81.60, 02/2026 | https://www.wika.com/media/Data-sheets/Pressure/Pressure-sensors/ds_pe8160_en_co.pdf |
| T13 | WIKA S-20, PE 81.61, 02/2026 | https://www.wika.com/media/Data-sheets/Pressure/Pressure-sensors/ds_pe8161_en_co.pdf |
| T14 | Danfoss MBS 3200 and 3250, AI308940989199en-000203 | https://assets.danfoss.com/documents/latest/184627/AI308940989199en-000203.pdf |
| T15 | Core Sensors CS10, 09/18 | https://www.rhopointcomponents.com/image/catalog/manufacturers/core_sensors/cs10_datasheet.pdf |
| T16 | Honeywell MLH Series | https://www.farnell.com/datasheets/2331966.pdf |
| T17 | Ashcroft G2, `G2_transducer_ds_RevE_19-Nov-25` | https://www.ashcroft.com/wp-content/uploads/2020/09/datasheet-ashcroft-g2-pressure-transducer.pdf |
| T18 | Gems 3100 Series, a hosted copy | https://static.datasheets.com/doc/6756191-gems-sensors-3100b0010g05g000-ds.pdf |
| T19 | Adtech, Pressure Data for PTFE Tube, December 2026; Theoretical Working Pressures, Issue 2, November 2022 | https://adtech.co.uk/wp-content/uploads/2026/12/Pressure-chart_PTFE_2026.pdf and https://adtech.co.uk/wp-content/uploads/2025/09/Adtech_Tubing_Pressure_Chart_Iss_2_2022.pdf |
| T20 | Parker Parflex PTFE tubing, series 101 and 201 | https://www.industrialhose.com/products/PDF/Parker/00_4660Pages/PTFE-101-201_Series.pdf |
| T21 | Nexo Air, PTFE tube | https://nexoair.com/ptfe-tube/ |
| T22 | Tubes International, PTFE hose catalogue card | https://tubes-international.com/catalogue-card/WT-CLPTFE-02X04Y.pdf |
| T23 | SERTO catalogue, Tubes, Hoses | https://www.serto.com/out/media/19_RohreSchl_d-f-e.pdf |
| A1 to A3 | Distributor listings, as returned by a web search | A1 https://uk.rs-online.com/web/p/compression-fittings/0439824; A2 https://jjairsystems.co.uk/product-category/pneumatics/compression-fittings/legris-0114-stud-fitting/ and https://shop.eriks.be/en/pneumatic-components-fittings-tubings-compression-fittings/0114-series-brass-female-stud-coupling-bsp-parallel-thread-pr-ec010331-0027/; A3 https://www.labfriend.co.nz/ptfe-tubing-200-x-400mm-100-mm-wall-pack-of-10-m and https://fishersci.ie/shop/products/bola-ptfe-tubing-32/15243179 |
| A4 | Duncan Rogers, Parker Legris product pages and price list, read directly | https://www.duncanrogers.com/pneumatics/fittings/legris%2Dcompression%2Dmetric%2Dfittings%2D4mm%2D28mm/220 and https://www.duncanrogers.com/brands/Legris/72 |
| A5 | Ashcroft S1 quotation sources | https://www.ashcroft.com/products/pressure/pressure-sensors/s1-pressure-transducer/ ; https://www.collinspipe.com/product-series/ashcroft-s1-oem-pressure-transducer ; https://kodiakcontrols.com/pressure-instruments/pressure-transducers/oem-transducers/ashcroft-s1-oem-pressure-transducer/ |
