# Steam-path assembly and pressure transducers

The condensate leg that brings the steam path to its pressure transducer, and the two pressure transducers selected for the machine. Neither is fitted. Nothing here changes the board or the firmware.

What the parts must meet is held elsewhere and cited here: the pressures, temperatures and range in `controller-board-design-constraints.md` § Steam-path transducer pressure (below, *the basis*), and the choice of form in `controller-board-function-forms.md` § The steam-path transducer. Grades are those of the basis record's § Evidence grades. Every maker figure below is **published unverified, read at source**, read on 2026-12-09 unless another day is shown; the documents are listed in § Documents read.

## What is bought

Distributor prices exclude VAT. Duncan Rogers rows (A4) are priced from one piece, with no pack size stated.

| Item | Part | Count | Where bought, price and stock |
|---|---|---|---|
| Steam-path transducer | Ashcroft S1, order code `S1 7 L 0 MGA RM FB 100#` | 1 | **Quotation only**: Ashcroft, Collins or Kodiak Controls (A5). No public price or stock |
| Brew-path transducer | Ashcroft S1, order code `S1 5 L 0 MGA RM FB 250#` | 1 | As above |
| Tee, two joined in place of a cross | Parker Legris `0104 04 00`, brass equal tee, 4 mm tube, M8×1 ports | 2, and 1 to blank the brew run for its bring-up test | RS Components, stock no. 439-824: pack of 5, £34.63, 25 in stock and 10 more at another location (A1). Duncan Rogers: £9.87 each, none in stock (A4) |
| Brass nut | Parker Legris `0110 04 00`, M8×1 | 7 on the leg and tees, 1 on the brew adaptor, 3 for the bring-up tests | Duncan Rogers: £1.00, 43 in stock (A4) |
| Brass olive | Parker Legris `0124 04 00` | 6 on the leg and tees, 1 on the brew adaptor, 1 for the brew test | Duncan Rogers: £0.39, 100 in stock (A4) |
| Tube insert | Parker Legris `0127 04 00`, brass, for 4 mm tube of 2 mm bore | 6 on the leg and tees, 1 on the brew adaptor, 1 for the brew test | Duncan Rogers: £0.56; stock not shown (A4) |
| Plug for the reserved port | Parker Legris `0126 04 00`, brass | 1, and 2 for the bring-up tests | Duncan Rogers: £2.15, 6 in stock (A4) |
| Transducer adaptor | Parker Legris `0114 04 13`, brass female stud, 4 mm tube to G1/4 | 2 (one a transducer) | Duncan Rogers: £6.74, 1 in stock (A4). J&J Air Systems: £4.66, sold in tens; ERIKS: €7.65, sold in tens (A2), stock not read |
| Thread seal | SND Seals `WASTC131815COP`, annealed copper washer, DIN 7603 form A, 13.5 × 18 × 1.5 mm | 2, and 1 for the hand pump's connection in the tests | SND Seals: pack of 100; price shown only to a signed-in buyer, stock not shown (T7) |
| PTFE tube | Bohlender BOLA `S 1810-32`, 2 mm bore, 4 mm outside | the leg, the stub between the tees and the brew run | Labfriend (New Zealand): 10 m pack, NZ$121.75, delivery 2 to 4 weeks; Fisher Scientific, code 15243179: 10 m pack, €138.00 (A3). Stock not read |

The tees come as two because Parker Legris's four-way cross for 4 mm tube, `0107 04 00`, is not in the maker's current distribution catalogue, whose equal crosses start at 6 mm (T1).

## The condensate leg

### Geometry

The existing steam line between the steam block and the manual steam knob valve is PTFE tube of 4 mm outside and 2 mm inside diameter. Like the rest of the factory steam line downstream of the block, it is joined by brass olive compression fittings; the factory brew-side lines are similar, with a circlip-style brass compression fitting at the three-way valve's input (owner, 2026-12-09). The steam line is cut once and the two ends joined through two tees, joined to each other by a short stub of PTFE tube. No water path is re-routed. The existing line and its joints are the owner's, not parts selected or rated here.

The leg is a plain PTFE drop leg (`controller-design/temperature-sensing-front-end.md`, D14): one length of tube running straight down from the first tee to the transducer.

| Port | Takes |
|---|---|
| First tee, in | The steam line from the steam block (brass nut, brass olive, insert) |
| First tee, down | The leg (brass nut, brass olive, insert) |
| First tee, to the second | The PTFE stub (brass nut, brass olive, insert) |
| Second tee, from the first | The PTFE stub (brass nut, brass olive, insert) |
| Second tee, out | The steam line on to the knob valve (brass nut, brass olive, insert) |
| Second tee, spare | **Reserved** for the steam-outlet PT1000 probe (`DEC-IN-STREAM-PROBES-ANTICIPATED`). Closed with the plug `0126 04 00`, which takes the olive's place under a brass nut, until the probe is fitted. The probe is not selected or sited here |

| Leg | Value |
|---|---|
| Tube | BOLA `S 1810-32`, PTFE, 4 mm outside, 2 mm bore, **150 mm** between the first tee's nut and the adaptor's |
| Orientation and fall | Vertical, straight down from the first tee, with no rise anywhere along it. Fall 150 mm, which is also the tube length, plus what each fitting takes in. That the machine has this room has not been measured |
| Fittings, bottom | Adaptor `0114 04 13` (brass nut, olive and insert), copper washer `WASTC131815COP`, transducer thread G1/4 A male. The transducer hangs below with its pressure port upward |
| Condensate held in front of the transducer port | π × (1 mm)² × 150 mm = 471 mm³, about 0.47 mL, in the tube bore, plus the bores of the adaptor and transducer port, which no maker states |
| Filling | Fill the transducer port, the adaptor and the tube with water before closing the top joint, leaving **no more than 0.25 mL of gas** in the leg (the calculation below) |

The sensor body hangs on PTFE tube and is bonded to nothing, as `hardware/sunbeam-em7000/separation-basis.yaml` declares for the pressure-sensor barrier. A leg that bonds the body to the block, or replaces the PTFE tube, needs the owner's re-declaration of that basis. Mount the transducer low and away from both castings and do not clamp its body to metal.

### Temperature delivered to the transducer port

The leg hangs below the steam, so the water in it is warmest at the top and does not circulate. Heat travels down only by conduction along the water and the tube wall, and the tube loses it through its side. The tube is a fin ending insulated:

port = air + (inlet − air) / cosh(mL), with m = √(G ⁄ kA)

| Input | Value | Source |
|---|---|---|
| Inlet temperatures | The three the basis states: its media temperature figure 158.8 °C, the casting peak under the control as shipped 196.3 °C, the thermostat's upper trip bound 205 °C | The basis |
| Air round the leg | 70 °C | `controller-board-design-constraints.md` § Enclosure air temperature, a project assumption stated for the controller's enclosure and **applied here to the leg's position, which nothing has measured**. The result moves with it |
| Bore area, wall area | 3.14 mm², 9.42 mm² | π × 1², π × (2² − 1²) |
| Water conductivity | 0.68 W/m·K, the highest liquid water reaches | IAPWS R15-11 (a property of water) |
| PTFE conductivity | 0.25 W/m·K | Chemours, Teflon PTFE Properties Handbook (T20), typical value, Table 1, page 6; page 27 gives the same average over 20 to 260 °C |
| Heat-transfer coefficient to the air, radiation neglected | 2 W/m²·K | Project assumption, taken low so that the leg cools less than it will |
| kA, G, m | 0.25 × 9.42×10⁻⁶ + 0.68 × 3.14×10⁻⁶ = 4.49×10⁻⁶ W·m/K; 1 ⁄ (ln 2 ⁄ (2π × 0.25) + 1 ⁄ (2 × 2π × 0.002)) = 0.0249 W/m·K; 74.4 per metre | Computed |

**Water pushed down the leg.** A rise in pressure compresses any gas left in the leg and carries hot water down. Going from 1.013 bar absolute to the stuck-heater pressure, 17.24 bar absolute (§ Situations), a gas gives up 94 % of its volume: at most 0.94 × 250 = 235 mm³ from 0.25 mL of gas, or 75 mm of bore. The delivered temperature is taken with water at the steam temperature carried that far down, leaving 75 mm of fin: mL = 74.4 × 0.075 = 5.58, cosh 5.58 = 133. At rest, over the whole 150 mm, cosh 11.16 = 3.5×10⁴ and the port is at the air temperature.

| Steam at the cross | Delivered at the port (water pushed down) | Transducer's media rating | Verdict |
|---|---|---|---|
| 158.8 °C | 70 + 88.8 ⁄ 133 = **70.7 °C** | 125 °C (T4) | At or below the rating |
| 196.3 °C | 70 + 126.3 ⁄ 133 = **71.0 °C** | 125 °C | At or below the rating |
| 205 °C (fault bound) | 70 + 135 ⁄ 133 = **71.0 °C** | 125 °C | No exceedance. Recorded, and would not fail |

Halving the heat-transfer coefficient (m = 52.8 per metre, cosh 3.96 = 26) raises the port to about 75 °C at the fault bound. The filling limit matters: with the whole leg left as gas, hot water would be carried nearly to the port, and nothing here would hold the transducer to its rating. The give of the tube wall and of the diaphragm is not published and is covered by nothing but the margin to the rating. The transducer's own limits hold while the air round the leg stays at or under 105 °C, its ambient limit with the cable.

## Situations

Each added part is judged against the situations this machine meets, each a pressure with the temperature that comes with it at the part. Saturation figures are IAPWS-IF97, as in the basis; pressures are gauge, over 1.013 bar.

The cross (the two tees) sits between the block and the knob valve, so with the knob shut it is inside the same closed volume as the block and sees the same pressure. The parts below the cross run cooler than the casting, because steam condenses in them; taking the saturation temperature at the casting as the temperature at the cross is therefore the bound. With the knob shut it takes little water to reach saturation: about 7.3 mL shut (the block's 6 mL liquid capacity, `firmware/params/thermoblock.params`, about 1 mL of line and the leg's 0.25 mL of gas, the last two estimates) holds 0.064 g of saturated steam at 205 °C, far under the residual a draw leaves. With the knob open the steam leaves through the tip (`DEC-STEAM-BLOCK-IS-A-FLASH-GENERATOR`).

| | Situation | Pressure | At | How derived |
|---|---|---|---|---|
| U1 | **Use.** Steam drawn, knob open | **4.1 bar**; **5.9 bar** at the restriction's error bound | 153 °C; 165 °C | The heater limits the steam: 1362 W at 253 V (`reference-machine.md` § Heating and load) ⁄ 2662 kJ/kg (20 °C water to steam at 150 °C) = 0.51 g/s. The declared restriction (`thermoblock.params`, `steam.restriction_bar_s2_per_ml2`; 0.2 mL/s gives 1 bar) puts the tip in choked flow, where mass flow is proportional to absolute pressure: 0.2 ⁄ 2.013 = 0.099 g/s per bar, so 0.51 ⁄ 0.099 = 5.15 bar absolute. With the restriction 1.7 times as tight (its declared error): 0.2 ⁄ 2.713 = 0.074, 6.9 bar absolute. Estimated coefficients; not measured |
| U2 | **Use.** Ready hold, knob shut | **2.3 bar** | 137 °C | Saturation at the declared ready target (`firmware/params/steam_control.declaration`, `ready-temperature-c`): 3.32 bar absolute |
| U3 | **Use.** Knob shut over held liquid, casting at its declared ceiling | **3.7 bar** | 150 °C | Saturation at the ceiling of `DEC-STEAM-BLOCK-IS-A-FLASH-GENERATOR`: 4.76 bar absolute |
| F1 | **Outside use.** Knob shut after the control has let the casting reach its peak as shipped | **13.4 bar** | 196.3 °C | The basis; `docs/casting-peak.md`. Saturation: 14.38 bar absolute |
| F2 | **Outside use.** Steam heater left on, knob shut, to the thermostat's upper trip bound | **16.2 bar** | 205 °C | The basis; `reference-machine.md` § Protection. Saturation: 17.24 bar absolute |
| B1 | **Use.** Brew path against a blind basket or a choked puck | **15 bar** | 113 °C | The brew pump's maximum (`reference-machine.md` § Already fitted, *Other figures*; nameplate); the coffee thermostat's upper trip bound, 110 + 3 (§ Protection) |

A draw below the heater's limit can carry superheat up to the casting temperature, at a pressure that falls with the rate: at half the rate, 1.6 bar (2.5 bar at the bound), under the PTFE tube's working figure even at 205 °C (§ Ratings). The restriction relation read as an incompressible orifice would give a higher pressure than U1; steam is not incompressible, and that form is not used.

`REQ-ROBUST-CONTROL-001.C8` and `.C9` require the controller to trip on a runaway in measured pressure. **No part here is rated on the strength of that trip.**

## Ratings

Required of every part that holds steam, in the situations of § Situations: in use (U1 to U3), the maker's **working** rating at that temperature at or above the pressure; outside use (F1, F2), the maker's **burst** rating at that temperature at least twice the pressure, 26.7 bar at 196.3 °C and 32.5 bar at 205 °C. A part whose maker publishes only a working rating has it at or above the pressure in every situation. A temperature between two tabulated reduction factors takes the factor of the next one above, and where a maker's figures of one kind disagree the lower governs.

| PTFE tube `S 1810-32` (leg and stub) | Value |
|---|---|
| Temperature rating | −200 to +260 °C (T2) |
| Working figures at room temperature | Two, which disagree: a graph of working pressure for 2 mm bore and 1 mm wall reads about 20 bar (T2a); the maker's rule of 25 % of burst gives a derived 35 bar (T2, T3). **The lower governs: 20 bar** |
| Burst at room temperature | 140 bar, computed by the maker at 23 °C (T2, T3) |
| Reduction factors | 0.53 at 150 °C, 0.39 at 200 °C, 0.28 at 250 °C (T2a). The maker states them for the working pressure; applied to the burst figure here, since its working rule is a fixed fraction of burst |

| Situation | PTFE tube, kind of rating | Rating at temperature | Required | Verdict |
|---|---|---|---|---|
| U1, 5.9 bar at 165 °C | Working | 20 × 0.39 (200 °C) = 7.8 bar | 5.9 bar | Met |
| U2, 2.3 bar at 137 °C | Working | 20 × 0.53 = 10.6 bar | 2.3 bar | Met |
| U3, 3.7 bar at 150 °C | Working | 20 × 0.53 = 10.6 bar | 3.7 bar | Met |
| F1, 13.4 bar at 196.3 °C | Burst | 140 × 0.39 (200 °C) = 54.6 bar | 2 × 13.37 = 26.7 bar | Met, 4.1 times the pressure |
| F2, 16.2 bar at 205 °C | Burst | 140 × 0.28 (250 °C) = 39.2 bar | 2 × 16.23 = 32.5 bar | Met, 2.4 times the pressure |

### The joints on the PTFE tube, and the brass parts

**What Parker Legris publishes.** It rates the brass fittings only as assemblies on a tube, "depending on the type of tubing used" (T1, p3), and publishes no rating of a tee body, nut, plug, adaptor or stud thread independent of the tubing. The brass parts therefore fall under the same exception as the joints.

| Published figure | On which tubing | Source |
|---|---|---|
| Vacuum to 550 bar, the range's headline figure | "Depending on the type of tubing used" | T1, pp3 and 4 |
| 550 bar | 2 × 4 mm **steel** tube with a **steel** olive and nut | T1, p5 |
| 230 bar | 2 × 4 mm copper tube with a brass olive and nut | T1, p5 |
| 40 bar | 2 × 4 mm semi-rigid polyamide tube with a brass olive and nut; its temperature factors stop at 100 °C | T1, p5 |
| None | PTFE tube | T1, p5 |
| −60 to +250 °C | "Without sealing washer, with metal tubing" | T1, p4 |
| Compatible fluids: water, machining oil, fuel, hydraulic oil, compressed air, chemical fluids, disinfectants. **Steam is not listed** | The brass range | T1, p4 |

**The exception (owner, 2026-12-09).** A compression joint on the PTFE tube, a brass olive gripping the tube over an insert in its bore, is the form the factory line uses on the same tube in the same sealed volume, and no maker publishes a rating for it on PTFE. It is accepted on that factory precedent. The precedent is service experience, not a rating.

| Added part or joint | Pressure and temperature rating | Standing |
|---|---|---|
| The five tee joints on PTFE tube: nut `0110 04 00`, olive `0124 04 00`, insert `0127 04 00`, in tees `0104 04 00` | Not published for PTFE tube | Accepted on the factory precedent (owner, 2026-12-09); not published by its maker |
| The leg's joint into adaptor `0114 04 13`: nut, olive, insert | Not published for PTFE tube | Accepted on the factory precedent (owner, 2026-12-09); not published by its maker |
| Tee and adaptor bodies, and the adaptor's female G1/4 stud thread | Rated only as assemblies on a tube | Accepted on the factory precedent (owner, 2026-12-09); not published by its maker |
| Plug `0126 04 00` and its nut on the reserved port | Rated only as part of the assemblies | Accepted on the factory precedent (owner, 2026-12-09); not published by its maker. This port holds a plug and no tube |
| Copper washer `WASTC131815COP` | At most 300 °C and 200 bar working (T7), both stated for the maker's copper washers as a class; against 16.2 bar at 205 °C and every lesser situation | Met |

- **The PTFE tube is the weakest added part with a published rating.** It is the same size as the factory line it tees into.
- **The washer needs a flat seating face on the transducer.** The washer goes between the transducer's shoulder and the adaptor's end face, 13.5 mm inside against the thread's 13.2 mm (T4, p5). The S1 datasheet draws one general threaded end, shows no seating face for `MGA`, and says to consult Ashcroft for dimensional drawings (T4, p5). **Condition, not yet confirmed:** get Ashcroft's drawing with the quotation and confirm a flat face; if there is none, the seal is selected again. The adaptor's end face is not drawn by its maker either.

### Checks at bring-up

`DEL-HW-BRING-UP.C26` requires these before the machine is first heated with the added parts fitted and relies on them. Every added joint on the PTFE tube and every brass part rated only as part of an assembly is held at pressure, on the bench, in place or both. The bench tests take each added assembly whole, blanked off where it will later join the machine's line, so they do not test the joints made onto that line: the two cut-line joints at the tees and the brew tap's fitting. The in-place tests, run once the assemblies are fitted, cover those: the steam one the two cut-line joints, the brew one the tap's fitting.

| Check | What is held and how it is closed off | What is done | Passes when |
|---|---|---|---|
| Bench cold test of the steam-path assembly | Both tees, the stub between them, the plugged reserved port, the drop leg and the transducer's adaptor. Where the steam line will later join, the first tee's in port and the second tee's out port are each closed with a plug `0126 04 00` under a brass nut. The hand pump joins the adaptor's G1/4 thread, in the transducer's place, by a G1/4 male hose end on a copper washer `WASTC131815COP`. The reserved port keeps its own plug | Filled with cold water and held with the hand pump at **11.8 bar** for five minutes: twice 5.9 bar, the highest pressure of steam drawn with the knob open (U1) | No weep, no fall in the gauge reading, no movement of the tube in any joint |
| Bench cold test of the brew run | Its tube, joints and adaptor. The tube's end that will later join the brew path is made up, with nut, olive and insert, into a spare tee `0104 04 00` whose other two ports are each closed with a plug `0126 04 00` under a brass nut. The hand pump joins the adaptor as above | Filled with cold water and held with the hand pump at **19.5 bar** for five minutes: 1.3 × the brew pump's maximum, 15 bar. That is above the pump's maximum and under the tube's governing working figure at room temperature, 20 bar (§ Ratings) | As above |
| In-place cold test of the steam line | The steam line from the block to the knob, the added cross and leg included, so the two cut-line joints at the tees as well as every joint of the assembly. Machine cold and unpowered, steam knob shut. The hand pump connects at the transducer's G1/4 port (the transducer off), using the test parts already counted | Filled with cold water and raised with the hand pump to **11.8 bar**, or, if the steam side's relief opens first, to just below the pressure it opened at, which is recorded; held for five minutes | No weep, no fall in the gauge reading, no movement of the tube in any joint |
| In-place cold test of the brew path | The brew path with every added joint, the tap's fitting included. Machine cold, a blind basket in the group | The brew pump is run to its dead-head and the path held for one minute at the pump's maximum, 15 bar, or, if a relief on the brew side opens first, at the pressure it holds, while the brew-path transducer's reading, the pressure actually reached, is recorded and every added joint is watched | No weep and no movement of the tube in any added joint |
| Hot watch | The assemblies fitted to the machine, the test blanks removed | Every added joint watched through the first hot steam sessions and the first shots | No weep |

A joint that weeps or moves is remade and its test repeated, and the readings, the test pressures and the outcome are recorded.

**An in-place test a relief limits** proves less, and its record states so:

- **Steam.** If the steam pump's over-pressure valve (about 4-5 bar; owner statement, unconfirmed, `reference-machine.md`) sees the line, the two cut-line joints are proved held only below 5.9 bar, the highest drawing pressure (U1). They are not proved at the 13.4 to 16.2 bar of the outside-use cases (F1, F2), which then rest on the factory precedent and the hot watch.
- **Brew.** If a relief opens first, the tap's fitting is proved held only at the pressure reached. It is not proved at the pump's maximum, 15 bar, which then rests on the factory precedent and the hot watch.

**Pressure pulsation.** SERTO, a maker of PTFE tube and fittings, states that its PTFE tube is "not suitable for pressure pulsation" (T19). The brew run is on a vibratory pump. This is a risk against the brew run that no rating here removes; the hot watch covers it.

## Steam-path transducer

Selected: **Ashcroft S1**, 316L fitting, G1/4 A male process thread (`MGA`), ratiometric output (`RM`), shielded 1 m cable (`FB`), range code `100#`. It is analogue, on the spare analogue header **J523** (conversion input PC5). The I²C header J521 stays on the board, unused.

| Figure | Part | Required | Verdict | Source |
|---|---|---|---|---|
| Full scale | 100 psi, 6.895 bar | 2.0 to 25 bar, above 5 bar | Met | T4, p5 |
| Proof | 2 × full scale, 13.8 bar | At least 7.5 bar | Met | T4, p5 |
| Burst | 5 × full scale, 34.5 bar | At least 10 bar (the basis), and at least the stuck-heater pressure F2, 16.2 bar | Met, 2.1 times 16.2 bar | T4, p5 |
| Media temperature | −40 to +125 °C | At least the delivered 71.0 °C | Met | T4, p1 |
| Ambient temperature | −40 to +105 °C with the cable | The air, 70 °C | Met | T4, p1 |
| Accuracy at reference temperature | ±1.0 % of span, ±0.069 bar | ±0.25 bar | Met | T4, p1 |
| Total error band, with thermal error | ±1.0 % of span from 0 to 85 °C: ±0.069 bar at the delivered temperature. ±2.0 % from 85 to 125 °C: ±0.138 bar | ±0.25 bar | Met | T4, p1 |
| Supply and signal | 5 V ± 10 %, 5 mA; ratiometric, 10 % to 90 % of supply | Header J523: 5 V on pin 1, ground on pin 3, signal on pin 4 through a 10 kΩ over 20 kΩ divider | Met: the signal reaches at most 3.3 V at the converter with the supply at the top of its tolerance | T4, p2; `hardware/sunbeam-em7000/main-board/sheets/52-flow-pressure-and-spare-analogue-inputs.yaml` |
| Process thread | G1/4 A male | The adaptor | Met | T4, p3 |

- Wire supply to J523 pin 1, common to pin 3 and output to pin 4. Pin 2 is not used. **Connect no shield or case lead**: it would join the wetted body to the board and bypass the insulation. The ratiometric output has no reverse-polarity protection (T4, p1).
- It sits in the shut volume. The knob-shut pressure as shipped, F1, 13.4 bar, is just under its 13.8 bar proof; F2, 16.2 bar, is above its proof and under its burst, so after that fault its calibration is to be checked.
- The part's accuracy is not the channel's. The firmware reads a draw between 0.25 and 1.8 bar and ready at 2.0 bar (`firmware/params/steam_control.declaration`). With the board's terms (`hardware/sunbeam-em7000/main-board/error-budget.md` § 3.4: divider ratio 0.97 %, 5 V rail 2.5 %, feed fuse drop at most 1.04 %, together 4.51 % of the signal) this part's worst case is 0.069 + (p + 0.862) × 0.0451 bar at a reading p, 0.862 bar being the signal's offset (0.125 × 6.895): **0.12 bar at 0.25 bar, 0.19 bar at 1.8 bar, 0.20 bar at 2.0 bar**, inside ±0.25 bar. It passes ±0.25 bar at about 3.1 bar, and **near full scale it is 0.42 bar, outside it**. The converter's own errors have typical figures only and are not in the sum.
- A substitute takes the same leg if it has a G1/4 male thread; another thread needs another adaptor.

### Candidates judged

Judged against this channel's own figures: media temperature at or above the delivered 71.0 °C.

| Candidate | Interface | Outcome |
|---|---|---|
| XIDIBEI XDB401, the owner's preference (T7a) | I²C | Not selected: **no withstand published** (an insulation resistance only) and **no media temperature rating** (an operating range only) |
| Honeywell MIP, digital (T8) | I²C | Not selected: **no media temperature rating**; its −40 to +125 °C is an operating range, which the basis does not accept in its place. Withstand 1000 Vac, 60 s |
| TE M3200, digital (T9, 08/2018 copy; the maker's later revision could not be fetched) | I²C | Not selected: **no media temperature rating** (operating −20 to +85 °C) |
| Sensata PTE7300, 10 bar (T10) | I²C | Not selected: meets full scale, proof, burst (200 bar, above 16.2 bar), media temperature (−40 to +125 °C) and accuracy (±1.5 % of full scale, ±0.15 bar), but **publishes no withstand** |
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

**Condition on fitting.** At whichever tap position the brew-path inspection gives (`DEL-BENCH-SAFETY-CHAIN-INSPECTION.C2`), the sensor connects to the water path through PTFE tube, as the signed separation basis declares. A connection that bonds the body to the block or replaces the PTFE needs the owner's re-declaration. Connect no shield or case lead. The tap itself is not designed here, and the sensor is not fitted until the fitting that opens the brew path for it is selected (`DEL-HW-STEAM-PATH-ASSEMBLY-DESIGNED.C7`).

### Brew run

The parts that join this sensor to the brew path, judged against B1, 15 bar at 113 °C: burst at that temperature at least four times the pressure, 60 bar; a part with only a working rating has it at or above 15 bar. The tube's length follows the tap's siting, which is not designed here. The tee or port that opens the brew path for the tap is not selected or judged here: `DEL-HW-STEAM-PATH-ASSEMBLY-DESIGNED.C7` owns it, to be selected once the siting is established, and **the brew-path transducer is not fitted until that fitting is selected**.

| Part | Rating at 113 °C | Verdict |
|---|---|---|
| PTFE tube BOLA `S 1810-32` (T2, T2a) | Burst 140 × 0.53 (factor at 150 °C, the next above) = **74.2 bar**, against 60 bar. Its working figures at that temperature, for the record: 20 × 0.53 = 10.6 bar from the graph and 35 × 0.53 = 18.6 bar by the 25 % rule; the maker publishes a burst figure, so the burst figure is the one judged | Met, 4.9 times the pressure |
| Joint on the tube into the adaptor: olive `0124 04 00` gripping the tube over insert `0127 04 00`, under nut `0110 04 00` | Not published for PTFE tube; what the maker does publish is in the rows below and § Ratings | Accepted on the factory precedent (owner, 2026-12-09); not published by its maker |
| Nut `0110 04 00` and insert `0127 04 00` of that joint | Rated only as assemblies with a named tubing: 550 bar on 2 × 4 mm steel tube with a steel olive and nut; 230 bar on copper tube with a brass olive and nut; 40 bar on semi-rigid polyamide with a brass olive and nut, its temperature factors stopping at 100 °C, below 113 °C; none on PTFE (T1, p5) | Brass parts of the joint, accepted the same way (owner, 2026-12-09), and held in the run's bring-up tests |
| Stud adaptor `0114 04 13`, body and stud thread | Rated only as assemblies with a named tubing: 550 bar on 2 × 4 mm steel tube with a steel olive and nut; 230 bar on copper tube with a brass olive and nut; 40 bar on semi-rigid polyamide with a brass olive and nut, its temperature factors stopping at 100 °C, below 113 °C; none on PTFE (T1, p5). The range's −60 to +250 °C is stated "without sealing washer, with metal tubing" (T1, p4) | As the nut and insert |
| Copper washer `WASTC131815COP` | At most 300 °C and 200 bar working (T7), with the flat-face condition of § Ratings | Met |

Before the machine relies on the run, the whole run (tube, joints and adaptor) is blanked off and tested cold on the bench at 19.5 bar, tested cold in place at the pump's dead-head with the tap's fitting, and watched hot, and SERTO's pulsation note stands against it (§ Checks at bring-up).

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
| T19 | SERTO, PTFE tube, product page | https://www.serto.com/en/online-shop/tubes-hoses/plastic/polytetrafluorethylene-tube-ptfe.html |
| T20 | Chemours, *Teflon PTFE Fluoropolymer Resins Properties Handbook*, C-11547 (3/18), read 2026-12-09 from the Internet Archive copy of 2022-05-10 of the maker's file | https://web.archive.org/web/20220510010323id_/https://www.teflon.com/en/-/media/files/teflon/teflon-ptfe-properties-handbook.pdf |
| A1 to A3 | Distributor listings, as returned by a web search | A1 https://uk.rs-online.com/web/p/compression-fittings/0439824; A2 https://jjairsystems.co.uk/product-category/pneumatics/compression-fittings/legris-0114-stud-fitting/ and https://shop.eriks.be/en/pneumatic-components-fittings-tubings-compression-fittings/0114-series-brass-female-stud-coupling-bsp-parallel-thread-pr-ec010331-0027/; A3 https://www.labfriend.co.nz/ptfe-tubing-200-x-400mm-100-mm-wall-pack-of-10-m and https://fishersci.ie/shop/products/bola-ptfe-tubing-32/15243179 |
| A4 | Duncan Rogers, Parker Legris product pages and price list, read directly | https://www.duncanrogers.com/pneumatics/fittings/legris%2Dcompression%2Dmetric%2Dfittings%2D4mm%2D28mm/220 and https://www.duncanrogers.com/brands/Legris/72 |
| A5 | Ashcroft S1 quotation sources | https://www.ashcroft.com/products/pressure/pressure-sensors/s1-pressure-transducer/ ; https://www.collinspipe.com/product-series/ashcroft-s1-oem-pressure-transducer ; https://kodiakcontrols.com/pressure-instruments/pressure-transducers/oem-transducers/ashcroft-s1-oem-pressure-transducer/ |
