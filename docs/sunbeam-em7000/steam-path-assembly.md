# Steam-path assembly and pressure transducers

The condensate leg that brings the steam path to its pressure transducer, and, for each of the two pressure transducers, the class a part must meet and the candidates judged against it, for the owner's choice. None is chosen, bought or fitted. Nothing here changes the board or the firmware.

What the parts must meet is held elsewhere and cited here: the pressures, temperatures and range in `controller-board-design-constraints.md` § Steam-path transducer pressure (below, *the basis*), and the choice of form in `controller-board-function-forms.md` § The steam-path transducer. Grades are those of the basis record's § Evidence grades. Every maker figure below is **published unverified, read at source**, read on 2026-12-09 unless another day is shown; the documents are listed in § Documents read.

## What is bought

Distributor prices exclude VAT. Duncan Rogers rows (A4) are priced from one piece, with no pack size stated.

| Item | Part | Count | Where bought, price and stock |
|---|---|---|---|
| Steam-path transducer | One of the candidates of § Steam-path transducer, **owner's choice pending** | 1 | Price and stock per candidate in that section |
| Brew-path transducer | One of the candidates of § Brew-path transducer, **owner's choice pending** | 1 | Price and stock per candidate in that section |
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
| Second tee, spare | **Reserved** for the steam-outlet PT100 probe (`DEC-IN-STREAM-PROBES-PT100-JUMPER-SELECTED`). Closed with the plug `0126 04 00`, which takes the olive's place under a brass nut, until the probe is fitted. The probe is not selected or sited here |

| Leg | Value |
|---|---|
| Tube | BOLA `S 1810-32`, PTFE, 4 mm outside, 2 mm bore, **150 mm** between the first tee's nut and the adaptor's |
| Orientation and fall | Vertical, straight down from the first tee, with no rise anywhere along it. Fall 150 mm, which is also the tube length, plus what each fitting takes in. That the machine has this room has not been measured |
| Fittings, bottom | Adaptor `0114 04 13` (brass nut, olive and insert), copper washer `WASTC131815COP`, transducer thread G1/4 A male. The transducer hangs below with its pressure port upward |
| Condensate held in front of the transducer port | π × (1 mm)² × 150 mm = 471 mm³, about 0.47 mL, in the tube bore, plus the bores of the adaptor and transducer port, which no maker states |
| Filling | Fill the transducer port, the adaptor and the tube with water before closing the top joint, leaving **no more than 0.25 mL of gas** in the leg (the calculation below) |

The sensor body hangs on PTFE tube and is bonded to nothing. The sensors' insulation is functional and the separation basis declares no barrier for it (`DEC-PRESSURE-SENSOR-INSULATION-IS-FUNCTIONAL`); the PTFE connection adds creepage and is kept, and a leg that bonds the body to the block or replaces the PTFE tube changes what that decision rests on. Mount the transducer low and away from both castings and do not clamp its body to metal.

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
- **The washer needs a flat seating face on the transducer.** The washer goes between the transducer's shoulder and the adaptor's end face, 13.5 mm inside against the thread's 13.2 mm (T4, p5). The S1 datasheet draws one general threaded end, shows no seating face for `MGA`, and says to consult Ashcroft for dimensional drawings (T4, p5). **Condition, not yet confirmed:** get the maker's drawing for the transducer chosen and confirm a flat face; if there is none, the seal is selected again. The adaptor's end face is not drawn by its maker either.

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

**Not selected.** This section specifies the class a steam-path transducer must meet and lists the candidates judged against it. The owner chooses one at ordering, by availability and price; the choice, its order code and the bring-up limit on its insulation are recorded by `SOL-HW-PRESSURE-TRANSDUCER-INSULATION-JUDGED`. Nothing on the board, in the firmware or under `firmware/params/` changes to suit a part.

### The class

| Figure | A part of the class | Basis |
|---|---|---|
| Interface and header | Either **digital on J521** (first option): 3.3 V on pin 1 through a PTC, ground on pin 2, clock on pin 3 (PB8, I2C1 or UART4 receive) and data on pin 4 (PB9, I2C1 or UART4 transmit); or **ratiometric analogue on J523** (fallback): 5 V on pin 1, ground on pin 3, signal on pin 4 through a 10 kΩ over 20 kΩ divider | `hardware/sunbeam-em7000/main-board/controller-pin-table.md` (rows PB8 and PB9), `bring-up-provision.md` (J521), `sheets/52-flow-pressure-and-spare-analogue-inputs.yaml` |
| Supply | 3.3 V for the digital route; 5 V ± 10 % for the analogue route | The headers |
| Output | I²C (or a serial port on the same two pins), or ratiometric 0.5 V to 4.5 V at 5 V, which the divider brings to at most 3.3 V at the converter | The headers |
| Full scale | Above 5 bar and no more than 25 bar gauge (2.0 bar gauge at least is covered) | The basis |
| Proof pressure | At least 7.5 bar | The basis |
| Burst pressure | At least 16.2 bar, the saturation pressure at 205 °C (F2, § Situations), the steam heater left on with the knob shut; the basis alone asks 10 bar | § Situations |
| Temperature rating | The maker's media temperature rating or, where the parts the media wets are a stainless port, a stainless diaphragm or a ceramic sensing element, and seals whose material the maker names with a temperature rating of its own (any fill fluid sealed behind the diaphragm and unwetted), the lower of the maker's operating temperature range and each wetted seal's rating; a wetted seal whose material or rating is not published leaves the part without a temperature rating. At or above the **71.0 °C** the leg delivers (§ Temperature delivered to the transducer port) | § Temperature delivered |
| Accuracy | Published accuracy with any thermal error at 71.0 °C within ±0.25 bar, from the maker's document; a part that does not publish it does not qualify. A temperature coefficient published as zero and sensitivity (or span) is counted as two terms; the reference temperature is as the maker publishes it, and where none is published the end of the compensated range farthest from 71.0 °C is used | The basis, `controller-io.md` § Sensing channels |
| Process thread and adaptor | Recorded from the maker's document with the adaptor that joins it to the leg's tube. The leg ends in adaptor `0114 04 13`, G1/4 female; a G1/4 A male thread fits it directly and another thread needs another adaptor | § The condensate leg |
| PTFE condition | The body hangs on the PTFE leg and is bonded to nothing; no shield or case lead is connected | Functional insulation, below |
| Insulation | Recorded as the maker publishes it. It is functional insulation and not a barrier (`DEC-PRESSURE-SENSOR-INSULATION-IS-FUNCTIONAL`), so a published withstand is not a class figure | The decision |

J521 carries I2C1 or UART4 (`controller-pin-table.md` rows PB8 and PB9); the firmware reads whichever interface the chosen part uses at bring-up (`DEL-HW-BRING-UP.C8`). The analogue route's board terms (divider ratio, 5 V rail, feed fuse drop, together 4.51 % of the signal, `hardware/sunbeam-em7000/main-board/error-budget.md` § 3.4) add to a ratiometric candidate's published accuracy on J523; the figures below are the parts' own. The second tee's reserved port is an option for the steam-outlet PT100 probe (`DEC-IN-STREAM-PROBES-PT100-JUMPER-SELECTED`), not a decision on its placement.

### The candidates

Each judged against the class. Every figure is as its maker publishes it in the document cited, read on 2026-12-09 unless a day is shown. Accuracy is worked at 71.0 °C from the maker's reference-temperature accuracy and its thermal error, on a full scale of 10 bar unless another is stated. A coefficient published for zero and sensitivity is counted as two terms for every candidate; the reference temperature is the published one, and where none is published the end of the compensated range farthest from 71.0 °C. A temperature rating is judged as the class states it: the lower of the operating range and each wetted seal's rating, a wetted seal with no published material or rating leaving the part without one.

| Candidate | Interface | Full scale, proof, burst | Temperature rating | Accuracy at 71.0 °C | Verdict |
|---|---|---|---|---|---|
| XIDIBEI XDB401 Pro, 10 bar, 3.3 V, I²C (T7a) | I²C on J521 | 10 bar; overload 150 % = 15 bar; burst 300 % = 30 bar | Operating −40 to +105 °C; no media rating stated; wetted parts SS316L port and 96 % Al2O3 ceramic sensing element, per the Pro product page (T7a); **seal material and its rating not published**, so the part has no temperature rating | ±1 % FS = ±0.10 bar, plus drift published as zero and sensitivity, ≤ ±0.03 % FS per °C, two terms; reference temperature not published, compensated −20 to +80 °C, so the end farthest from 71.0 °C, −20 °C, 91 K: 2 × 0.03 × 91 = 5.46 % FS; total 6.46 % FS = **0.646 bar** | Does not qualify: **accuracy 0.646 bar over ±0.25 bar, and no temperature rating (seal material and rating not published)** |
| XIDIBEI XDB401 Pro, 6 bar (0.6 MPa), 3.3 V, I²C (T7a) | I²C on J521 | 6 bar; overload 150 % = 9 bar, at or above 7.5 bar; burst 300 % = 18 bar, at or above 16.2 bar | As the 10 bar row; seal material and its rating not published | ±1 % FS = ±0.06 bar plus 5.46 % FS drift from the farthest end of the compensated range: 6.46 % FS = **0.388 bar**. Were the reference 25 °C (46 K): 1 % + 0.06 %-per-K × 46 K = 3.76 % FS = 0.226 bar | Does not qualify as listed: **accuracy 0.388 bar over ±0.25 bar and no temperature rating**. **Qualifies if the seller confirms** the items listed under the tables |
| Sensata PTE7300, 10 bar (T10) | I²C on J521 | 10 bar; proof 60 bar; burst 200 bar | Media −40 to +125 °C; wetted 17-4PH stainless steel ("compatible with 17-4PH") and, by the ordered code 1, an external FKM (Viton) sealing ring whose temperature rating the sheet does not publish (T10) | TEB ±1.5 % FS (−20 to +85 °C) = ±0.15 bar, which includes the thermal error | Does not qualify as listed: **the wetted FKM ring has no published temperature rating**. Qualifies if Sensata publishes that rating at or above 71.0 °C |
| Honeywell MIP, digital, 10 bar (T8) | I²C on J521 | 10 bar; overpressure 24 bar; burst 207 bar | Operating −40 to +125 °C; wetted parts 304L stainless port, 316L stainless diaphragm ring and diaphragm, nitrile external port seal rated to 100 °C (T8), so the rating is 100 °C, the lower of the two | TEB ±1.0 % FSS (−20 to +85 °C) = **±0.10 bar** | **Qualifies** at 100 °C, above 71.0 °C. Sealed gauge exists only at 8 bar or above; **the priced listing is the absolute variant, a different part from the sealed-gauge part judged here**, so its price is not the price of this part |
| Honeywell MIP, ratiometric, 10 bar (T11) | Analogue on J523 | 10 bar; overpressure 24 bar; burst 207 bar | Operating −40 to +125 °C; wetted parts 304L stainless port, 316L stainless diaphragm, nitrile external port seal rated to 100 °C (T11), so the rating is 100 °C, the lower of the two | TEB ±1.0 % FSS (the sheet gives 1.0 % below and 0.75 % above 10 bar; the larger taken) = **±0.10 bar** | **Qualifies** at 100 °C, above 71.0 °C |
| TE M3200, digital, 7 bar (T9) | I²C on J521 | 7 bar; proof 2×; burst 5× = 35 bar | Operating −20 to +85 °C; the listed code's G1/4 JIS thread carries an NBR O-ring whose temperature rating the sheet does not publish (T9) | TEB ±1.5 % FS is stated over a **compensated 0 to 55 °C** only; nothing is published at 71.0 °C | Does not qualify: **accuracy at 71.0 °C not published**, and **no temperature rating (the wetted NBR O-ring's rating is not published)** |
| Danfoss MBS 3000 / 3050, ratiometric, 10 bar (S14) | Analogue on J523 | 10 bar; overload and burst 6× = 60 bar | Media −40 to +85 °C; wetted 316L stainless; gasket or O-ring code 0 none, 2 or 4 NBR rated −40 to +85 °C, so 85 °C at most (S14) | ±1 % FS max plus ±0.2 % FS per 10 K on zero and on span, two terms; reference not published, compensated 0 to 80 °C, so the end farthest from 71.0 °C, 0 °C, 71 K: 1 + 1.42 + 1.42 = 3.84 % = **0.384 bar** | Does not qualify at 10 bar: **accuracy 0.384 bar over ±0.25 bar**. A 6 bar range gives 0.230 bar and would qualify (85 °C rating); no 6 bar listing was found |
| Danfoss MBS 3200, ratiometric, 10 bar (T14) | Analogue on J523 | 10 bar; overload and burst 6× = 60 bar | Media −40 to +125 °C; wetted 316L stainless; gasket or O-ring code 1 or 3 Viton rated −20 to +125 °C, or code 0 none (T14), so 125 °C | ±1.0 % FS max plus thermal error band ±1.0 % FS (compensated 0 to 100 °C) = **±0.20 bar** | **Qualifies** on figures, ordered with gasket code 0, 1 or 3; no price found |
| Gems 3100, ratiometric, 10 bar (T18) | Analogue on J523 | 7 to 20 bar ranges; proof 3×; burst 40× | Operating and compensated −40 to +120 °C; wetted parts 17-4PH stainless steel; the G1/4 fittings (code 01 with O-ring, 05 soft seal) carry a seal whose material and rating are not published (T18) | 0.25 % + thermal error ±1.5 % max per 100 °C, one term as published, over 111 K from the farthest end of the compensated range (−40 °C; reference not published) = 1.665 % + zero and span tolerance 0.5 % + 0.5 %: 2.915 % = **0.292 bar** (0.204 bar on a 7 bar range) | Does not qualify as listed: **no temperature rating (G1/4 seal material and rating not published)**, and accuracy 0.292 bar over ±0.25 bar at 10 bar |
| Honeywell MLH, ratiometric, 6 bar (T16) | Analogue on J523 | 6 bar; proof 18 bar; burst 60 bar | Compensated and operating −40 to +125 °C; wetted parts 304L stainless port and Haynes 214 alloy diaphragm; no media rating stated (T16) | TEB ±3 % FSS = **±0.18 bar** (±0.30 bar at 10 bar) | Does not qualify: **the diaphragm is a nickel alloy, not stainless or ceramic, so the operating range does not stand for a rating and no media rating is stated**; no price found |
| Ashcroft S1, 100 psi, ratiometric (T4) | Analogue on J523 | 6.895 bar; proof 2× = 13.8 bar; burst 5× = 34.5 bar | The maker's media rating −40 to +125 °C; wetted 17-4PH or 316L diaphragm and 304 or 316 stainless connection, no wetted seal listed on code `MGA` (T4) | ±1.0 % of span to 85 °C = **±0.069 bar**; the total error band includes temperature, reference 22 °C ±1 as published, so no drift term is added | **Qualifies**; quotation only |
| Core Sensors CS10 (T15) | Analogue on J523 | Burst 5×, overpressure 2× | Media −40 to +120 °C | Thermal errors stated over a compensated 0 to 60 °C only | Does not qualify: **accuracy at 71.0 °C not published** |
| Ashcroft G2 (T17) | Analogue on J523 | Burst 10× range up to 750 psi | Operating −40 to +125 °C | TEB ±1 % of span | Does not qualify: **excitation 9 to 36 V**, no 5 V output, so neither header serves it |
| WIKA A-10 (T12), S-20 (T13) | Analogue | | A-10 medium 80 °C | | Do not qualify: **no burst pressure published** |
| Honeywell PX3 (S12) | Analogue | | | | Does not qualify: the maker does not recommend it for water or steam |
| Nidec P-7100 (S15) | Analogue | Break-down 3.0 MPa on the 1.0 MPa range | Operating −20 to +70 °C | | Does not qualify: **rating 70 °C under 71.0 °C** |

| Candidate | Insulation circuit to body, as published | Process thread and adaptor | Order code | Price, pack, stock, where bought, URL, day |
|---|---|---|---|---|
| XDB401 Pro | **No withstand and no insulation resistance published** on the Pro page; the economical page, the same family, gives insulation resistance over 100 MΩ at 500 V, not a withstand (T7a) | G1/4 (code G1): G1/4 male, fits adaptor `0114 04 13` | Pattern `XDB401-10B-01-3-G-G1-W4-c-03-Water` (10 bar, gauge, 3.3 V, I²C, G1/4, M12 4-pin, ±1.0 %, 1 m cable); the range field `10B` is read from the page's example `30B` | The Pro page asks for an email and shows no price and no stock; the I²C output is listed under "others" in its order table. A reseller, reach.dog, listed the Pro at US$23.10 (a search snippet, the page not retrievable, quantity and tax not stated, configuration not verified). Not found on Digi-Key, AliExpress or Alibaba. https://xdbsensor.com/product/xdb401-pro-ss316l-pressure-transducer-for-coffee-machine/ |
| PTE7300 | Not published (the sheet gives no insulation figure) | G1/4A DIN 3852-E with FKM ring (code A); 7/16-20 UNF, 1/4 NPT or 1/4-19 PT otherwise: G1/4 A male fits `0114 04 13` | `PTE7300-14AM-1B010SN` | Digi-Key Canada: CAD 103.81 for 1, 95.944 for 5, 93.012 for 10; 23 in stock; tax not stated. https://www.digikey.ca/en/products/detail/sensata-technologies/PTE7300-14AM-1B010SN/22971358 |
| MIP digital | Insulation resistance over 100 MΩ at 1000 Vdc (60 s, dry non-ionized air); dielectric strength under 1 mA at 1000 Vac (60 s); test points and working isolation voltage not published (T8) | G1/4 A-G (code G1) | `MIPDG1XX010BSDAX` (sealed gauge) was not found for sale; `MIPDG1XX010BADAX` (10 bar absolute) is listed | Digi-Key marketplace: US$230.615 (Honeywell) or US$1,144.31 (Powell), unit and tax not stated; stock not shown. https://www.digikey.com/en/products/result?keywords=MIPDG1XX010BADAX |
| MIP ratiometric | Insulation resistance over 100 MΩ at 1 kVdc (60 s); dielectric strength under 1 mA at 500 Vac (60 s); test points and working isolation voltage not published (T11) | G1/4 A-G (code G1) | `MIPAG1XX010BSAAX` | Digi-Key India: INR 7,352.95 for 1, 6,797.13 for 5; 266 in stock, factory lead 12 weeks; tax not stated. https://www.digikey.in/en/products/detail/honeywell-sensing-and-productivity-solutions/MIPAG1XX010BSAAX/21713169 |
| TE M3200 digital | Isolation body to any lead 50 MΩ at 250 Vdc, a resistance; no withstand (T9) | G1/4 (code B) | `M32JM-00010B-007BG` (7 bar) | Digi-Key: US$94.0785 at 40, not stocked, 22 weeks. Not selected for sale on accuracy |
| MBS 3000 / 3050 | Insulation resistance over 100 MΩ at 500 Vdc; no withstand (S14) | G1/4 male DIN 3852 | `060G1684` (MBS 3050, 10 bar, ratiometric) | Danfoss store: no price shown. https://store.danfoss.com/en/p/060G1684 |
| MBS 3200 | Insulation resistance over 100 MΩ at 500 Vdc; a mains-frequency test with no voltage stated (T14) | G1/4 male (family) | Not decoded | No price found |
| Gems 3100, MLH, CS10 | Not published (the sheets give no insulation figure) (T18, T16, T15) | Gems 3100 G1/4-19 A integral port; MLH and CS10 per sheet | Not decoded | No price found |
| Ashcroft S1 | Withstand 500 Vac, duration, test points and working isolation voltage not published; insulation resistance over 100 MΩ at 100 Vdc (T4, p1) | G 1/4 A male (code `MGA`); also 7/16-20 UNF (`MEK`) and 1/4 NPT (`M02`) | `S1 7 L 0 MGA RM FB 100#` | Quotation only: Ashcroft, Collins or Kodiak Controls (A5). No public price or stock |

**For the owner's choice** (qualifying candidates with a price and stock read, cheapest first, the currencies differing and no conversion made): the Honeywell MIP ratiometric `MIPAG1XX010BSAAX` at INR 7,352.95, 266 in stock, factory lead 12 weeks, is the one qualifying candidate with a price and stock read. The MIP digital qualifies but its priced listing, US$230.615, is the absolute variant and not the sealed-gauge part judged, and no stock is shown. Qualifying on figures with no price found: the Danfoss MBS 3200 (ordered with gasket code 0, 1 or 3) and the Ashcroft S1 by quotation. **Conditional, not qualifying as listed:** the XDB401 Pro 6 bar and the PTE7300 (CAD 103.81, 23 in stock) qualify if their makers confirm what is listed below; the XDB401 Pro at 10 bar cannot, on accuracy. No selection is made here.

**What the seller must confirm for the XDB401 Pro to qualify** (it qualifies at 6 bar only, never at 10 bar, whose accuracy needs a reference temperature of 46 °C or more): (1) the seal material at the process port and its temperature rating, at or above 71.0 °C; (2) the reference temperature of the 1 % accuracy and the drift coefficient, at 18.2 °C or more (1 % + 0.06 %-per-K × 52.8 K = 4.17 % FS on 6 bar; 0.226 bar at 25 °C); (3) the 3.3 V I²C variant's output rate and its address, which the page lists only under "others"; (4) the G1/4 thread for the I²C variant at 6 bar, order pattern `XDB401-06B-01-3-G-G1-W4-c-03-Water` (the range field `06B` read from the page's example `30B`); and (5) a published price and stock. With 1 to 4 confirmed in writing the part qualifies for the steam path at 6 bar: proof 9 bar and burst 18 bar meet 7.5 bar and 16.2 bar.

### Insulation between circuit and wetted body

Recorded as each maker publishes it in the table above. None is a class figure. The part chosen has its insulation resistance between circuit and body measured at the 500 V range of an insulation tester, and its signal ground shown isolated from its body, before it is fitted (`DEL-HW-BRING-UP.C27`); the limit is stated by `SOL-HW-PRESSURE-TRANSDUCER-INSULATION-JUDGED`.

- Wire the J523 candidates to pin 1, common to pin 3 and output to pin 4, and the J521 candidates to pins 1 to 4. **Connect no shield or case lead**: it would join the wetted body to the board and bypass the PTFE.
- It sits in the shut volume: the knob-shut pressure as shipped, F1, 13.4 bar, and F2, 16.2 bar, are against each candidate's proof and burst above; a candidate whose proof is under 16.2 bar is to have its calibration checked after the F2 fault.

## Brew-path transducer

**Not selected.** This section specifies the class a brew-path transducer must meet and lists the candidates judged against it, for the owner's choice, which `SOL-HW-PRESSURE-TRANSDUCER-INSULATION-JUDGED` records. The board is not changed to suit a part.

### The class

| Figure | A part of the class | Basis |
|---|---|---|
| Interface and header | Ratiometric analogue on **J524** (conversion input PA6): 5 V on pin 1, ground on pin 3, signal on pin 4 | `controller-io.md`, the header's allocation |
| Supply and output | 5 V ± 10 %; 0.5 V to 4.5 V at 5 V | The header |
| Full scale | Covers the brew pump's maximum, 15 bar: the Ulka EP5's nameplate figure, not read from a maker's datasheet (`reference-machine.md` § Already fitted, *Other figures*) | B1 |
| Proof pressure | At least 15 bar | B1 |
| Burst pressure | Recorded beside the pump's maximum, with its source | B1 |
| Temperature rating | The maker's media temperature rating or, where the parts the media wets are a stainless port, a stainless diaphragm or a ceramic sensing element, and seals whose material the maker names with a temperature rating of its own (any fill fluid sealed behind the diaphragm and unwetted), the lower of the maker's operating temperature range and each wetted seal's rating; a wetted seal whose material or rating is not published leaves the part without a temperature rating. At or above 113 °C, the coffee thermostat's upper trip bound, 110 + 3 (`reference-machine.md` § Protection). The margin against the coffee casting peak as shipped, 158.8 °C (`docs/casting-peak.md`), is stated, and does not fail | B1 |
| Accuracy and resolution | The published accuracy with any thermal error at the tap's media temperature, and the resolution J524's divider and the converter give, are recorded with their sources. No brew pressure accuracy is declared yet; `DEL-DELIVERY-PROFILE-SEGMENTS.C20` reads these figures when it declares one | |
| Process thread and adaptor | Recorded from the maker's document with the adaptor that joins it to the run's tube; a G1/4 male thread fits adaptor `0114 04 13` directly | § Brew run |
| PTFE condition | At whichever tap position the brew-path inspection gives (`DEL-BENCH-SAFETY-CHAIN-INSPECTION.C2`) the sensor connects to the water path through PTFE tube; no shield or case lead is connected | Functional insulation |
| Insulation | Recorded as the maker publishes it; functional, not a class figure (`DEC-PRESSURE-SENSOR-INSULATION-IS-FUNCTIONAL`) | The decision |

Resolution through J524: a span of 80 % of the 5 V supply over a 17.2 bar range, times the divider's 66.67 %, is 155 mV/bar at the pin; one 65536-code step of 3.3 V, 50.4 µV, is **0.33 mbar** and the converter's noise, 232.8 µV RMS on PA6, **1.5 mbar RMS** (`converter-resolution-and-settling.md`); other ranges scale it. The tap is not designed here and the sensor is not fitted until the fitting that opens the brew path for it is selected (`DEL-HW-STEAM-PATH-ASSEMBLY-DESIGNED.C7`).

### The candidates

Judged against the class, every figure as its maker publishes it, read on 2026-12-09 unless a day is shown.

| Candidate | Full scale, proof, burst | Temperature rating, margin to 158.8 °C | Accuracy and thermal error | Verdict |
|---|---|---|---|---|
| Honeywell MIP, ratiometric, 16 bar (T11) | 16 bar; overpressure 120 bar; burst 207 bar | Operating −40 to +125 °C; wetted parts 304L stainless port, 316L stainless diaphragm, nitrile external port seal rated to 100 °C (T11), so the rating is 100 °C, the lower of the two; −58.8 K | TEB ±0.75 % FSS over −40 to +125 °C = ±0.12 bar at 113 °C | Does not qualify: **the wetted nitrile seal is rated 100 °C, under 113 °C**; the order code offers no seal choice and "other materials" are not named. Qualifies if Honeywell names an alternative seal material (for example FKM) rated at or above 113 °C for the ordered code |
| Ashcroft S1, 250 psi, class 5, ratiometric (T4) | 17.2 bar; proof 34.5 bar; burst 86.2 bar | The maker's media rating −40 to +125 °C; wetted stainless, no wetted seal listed on code `MGA` (T4); −33.8 K | ±0.5 % of span = ±0.086 bar at reference; ±1.0 % to 85 °C, ±2.0 % from 85 to 125 °C = ±0.34 bar at 113 °C | **Qualifies** |
| TE M3200, ratiometric, 17 bar (T9) | 17 bar; proof 2× = 34 bar; burst 5× = 85 bar | Operating −40 to +125 °C; wetted material 17-4PH stainless steel except the elastomer seal, which is the maker's NBR O-ring on the G1/4 JIS thread, its temperature rating not published (T9) | TEB ±1.5 % FS over a compensated −20 to +85 °C = ±0.26 bar; not published at 113 °C | Does not qualify: **no temperature rating (the wetted NBR O-ring's rating is not published)**; accuracy at 113 °C not published. Qualifies if TE states the O-ring's rating at or above 113 °C, or confirms the ordered code is an all-metal pipe thread (the sheet calls its pipe-thread versions all-metal sealed) |
| Danfoss MBS 3200, ratiometric, 16 bar (T14) | 16 bar; overload and burst 6× = 96 bar | Media −40 to +125 °C; wetted 316L stainless; gasket or O-ring code 1 or 3 Viton rated −20 to +125 °C, or code 0 none (T14), so 125 °C; −33.8 K | ±1.0 % FS max plus thermal error band ±1.0 % FS (compensated 0 to 100 °C) = ±0.32 bar; not published at 113 °C | **Qualifies**, ordered with gasket code 0, 1 or 3 |
| Gems 3100, ratiometric, 20 bar (T18) | 20 bar; proof 3×; burst 40× | Operating and compensated −40 to +120 °C; wetted parts 17-4PH stainless steel; the G1/4 fittings carry a seal whose material and rating are not published (T18) | 0.25 % FS; thermal ±1.5 % max per 100 °C | Does not qualify as listed: **no temperature rating (G1/4 seal material and rating not published)** |
| Honeywell MLH, ratiometric (T16) | Proof 3×, burst 10× the range | Operating −40 to +125 °C; wetted parts 304L stainless port and Haynes 214 alloy diaphragm; no media rating stated (T16) | TEB ±3 % FSS below 300 psig = ±0.48 bar at 16 bar | Does not qualify: **the diaphragm is a nickel alloy, not stainless or ceramic, so the operating range does not stand for a rating and no media rating is stated** |
| Core Sensors CS10 (T15) | Overpressure 2×, burst 5× | Media −40 to +120 °C; −38.8 K | ±0.25 % BFSL; thermal errors stated over a compensated 0 to 60 °C only | **Qualifies** where a ratiometric 0.5 V to 4.5 V part of 16 bar or more is sold; none was found |
| XIDIBEI XDB401 (T7a) | 20 bar range available; burst 300 % | Operating −40 to +105 °C | ±1 % FS | Does not qualify: **rating 105 °C under 113 °C**, and its seal material and rating are not published |
| Danfoss MBS 3000 (S14) | | Media −40 to +85 °C | | Does not qualify: **media limit 85 °C under 113 °C** |
| WIKA A-10 (T12) | | Ratiometric medium limit 80 °C | | Does not qualify: **80 °C under 113 °C** |
| WIKA S-20 (T13) | | | | Does not qualify: **no burst pressure published** |
| Ashcroft G2 (T17) | | Operating −40 to +125 °C | | Does not qualify: **excitation 9 to 36 V, no 5 V output** |
| Honeywell PX3 (S12), Nidec P-7100 (S15) | | Nidec operating −20 to +70 °C | | Do not qualify: PX3 not recommended for water; Nidec **70 °C under 113 °C** |

| Candidate | Insulation circuit to body, as published | Process thread and adaptor | Order code | Price, pack, stock, where bought, URL, day |
|---|---|---|---|---|
| MIP ratiometric | Insulation resistance over 100 MΩ at 1 kVdc (60 s); dielectric strength under 1 mA at 500 Vac (60 s); test points and working isolation voltage not published (T11) | G1/4 A-G (code G1) | `MIPAG1XX016BSAAX` (16 bar, sealed gauge, ratiometric); the 20 bar `MIPAG1XX020BSAAX` is listed at Farnell (search snippet, page not read) | Novapart: EUR 29.47 "reference price", quantity and tax not stated, **the seller says it cannot currently supply it** and prices on quotation (https://novapart.co/products/MIPAG1XX016BSAAX/pressure-sensor-16-bar-voltage-sealed-gauge-5-vdc). The 10 bar code is stocked at Digi-Key India (§ Steam-path transducer) |
| Ashcroft S1 | Withstand 500 Vac, duration, test points and working isolation voltage not published; insulation resistance over 100 MΩ at 100 Vdc (T4, p1) | G 1/4 A male (`MGA`) | `S1 5 L 0 MGA RM FB 250#` | Quotation only: Ashcroft, Collins or Kodiak Controls (A5). No public price or stock |
| TE M3200 | Isolation body to any lead 50 MΩ at 250 Vdc, a resistance; no withstand (T9) | The sheet lists 1/4-18 NPT, 1/4-19 BSPT, G1/4 JIS B2351 with NBR O-ring and 7/16-20 UNF; the code-to-thread mapping was not read | `M3234-000002-250PG` (250 psi gauge, 0.5 V to 4.5 V; not confirmed as the 17 bar part of the sheet) | Digi-Key UK: £67.88 ex VAT for 1 (£81.456 inc VAT); 4 in stock; factory lead 15 weeks. https://www.digikey.co.uk/en/products/detail/te-connectivity-measurement-specialties/M3234-000002-250PG/12619630 |
| MBS 3200 | Insulation resistance over 100 MΩ at 500 Vdc; a mains-frequency test with no voltage stated (T14) | G1/4 A EN 837 (`AB04`) or DIN 3852-E (`GB04`) | Key `MBS 3200-2211-6AB04-xx` (16 bar, gauge, ratiometric); no orderable `060G` code of that kind was found | No price found |
| Gems 3100, MLH, CS10 | Not published | CS10: 1/8, 1/4 and 1/2 NPT or 7/16-20 UNF, **no G1/4**, so an adaptor for another thread; the others per their sheets | Not decoded | No price found; CS10 on quotation from Rhopoint |

**For the owner's choice** (qualifying candidates with a price and stock read, cheapest first): **none was found**. Qualifying on figures with no price or no orderable code: the Danfoss MBS 3200 (ordered with gasket code 0, 1 or 3) and the Ashcroft S1 by quotation, whose 2026-05 sheet's scope for the ratiometric output is to be confirmed with Ashcroft. **Conditional, not qualifying as listed:** the TE M3200 `M3234-000002-250PG` at £67.88 ex VAT, 4 in stock, qualifies if TE confirms the O-ring's rating at or above 113 °C or an all-metal thread code (its thread to be confirmed with TE); the Honeywell MIP, at a reference price of EUR 29.47 that its seller cannot currently supply, qualifies if Honeywell names a seal material rated at or above 113 °C for the ordered code. No selection is made here.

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
| S12, S14, S15 | Honeywell PX3, Danfoss MBS 3000 and 3050 (2020.12, AI308930736185en-000201), Nidec P-7100: as listed in `controller-board-function-forms.md` § Documents read, read 2026-10-23 | The addresses there |
| A6 | Steam-path candidate listings: Digi-Key Canada, `PTE7300-14AM-1B010SN`; Digi-Key India, `MIPAG1XX010BSAAX`; Digi-Key, `MIPDG1XX010BADAX`; Digi-Key, `M32JM-00010B-007BG`; Danfoss store, `060G1684`; reach.dog, XDB401 Pro (a search snippet) | https://www.digikey.ca/en/products/detail/sensata-technologies/PTE7300-14AM-1B010SN/22971358 ; https://www.digikey.in/en/products/detail/honeywell-sensing-and-productivity-solutions/MIPAG1XX010BSAAX/21713169 ; https://store.danfoss.com/en/p/060G1684 ; https://reach.dog/shop/xidibei/products/xdb401-pro-coffee-machine-ss316l-pressure-transducers |
| A1 to A3 | Distributor listings, as returned by a web search | A1 https://uk.rs-online.com/web/p/compression-fittings/0439824; A2 https://jjairsystems.co.uk/product-category/pneumatics/compression-fittings/legris-0114-stud-fitting/ and https://shop.eriks.be/en/pneumatic-components-fittings-tubings-compression-fittings/0114-series-brass-female-stud-coupling-bsp-parallel-thread-pr-ec010331-0027/; A3 https://www.labfriend.co.nz/ptfe-tubing-200-x-400mm-100-mm-wall-pack-of-10-m and https://fishersci.ie/shop/products/bola-ptfe-tubing-32/15243179 |
| A4 | Duncan Rogers, Parker Legris product pages and price list, read directly | https://www.duncanrogers.com/pneumatics/fittings/legris%2Dcompression%2Dmetric%2Dfittings%2D4mm%2D28mm/220 and https://www.duncanrogers.com/brands/Legris/72 |
| A5 | Ashcroft S1 quotation sources | https://www.ashcroft.com/products/pressure/pressure-sensors/s1-pressure-transducer/ ; https://www.collinspipe.com/product-series/ashcroft-s1-oem-pressure-transducer ; https://kodiakcontrols.com/pressure-instruments/pressure-transducers/oem-transducers/ashcroft-s1-oem-pressure-transducer/ |
