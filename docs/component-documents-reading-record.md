# C6 reading record: SOL-COMPONENT-SPEC-REGENERATES-FROM-SOURCES

Reader: claude-sonnet-5-5 (the same model family chose the earlier sentences, so only partly independent). This is the reading at the final tree of this branch. It replaces the per-round notes.

## Method

- **Bare integers and number words.** Every integer and number word (two upward, plus lone digits) outside a marker in each template, with markers, backticked names, URLs, dates and section or table numbers blanked and numbers followed by a unit left to the figure check. Each was read against the candidate sentences of the prose sources (the enumeration for the other three documents). Those that restate a source are listed per document.
- **Anchors.** The generator confirms each anchored sentence stands once and holds its figure. Every anchor group of each template was also read for states-versus-contains, by judging each marker's cell claim against its sentence (the per-anchor read): component specification 244 markers in 81 sentence groups, controller I/O 167 in 56, purchase list 161 in 61, electrical requirements 136 in 56; 708 markers in all. The entries not clean are under each document below. Whether a sentence is current is the separate *Currency* sweep.
- **Coincidences.** Each declared coincidence is listed with its named sentences and a verdict, and re-tested for a same-matter source.
- **Figures of the controller part.** The part record holds only `part`, `lcsc` and `pins`; other part facts are anchored to a governing sentence where the figure is stated or was added for it.
- **Source files changed by this reading.** `controller-board-function-forms.md` (§ Controller: the ambient sentence and the clock and memory sentence), `connector-pinouts.md` (the "104 (100 nF)" gloss), `main-board/controller-pin-table.md` (free-list prose corrected to its rows: 18 free 5 V-rated pins; no sha256 of it is recorded in the tree). The per-anchor read added `controller-board-function-forms.md` (§ Controller: converter resolution and the *FT_xxx* stress limit, carrying the specification's existing datasheet citations; the datasheet was not re-read for them), `controller-board-design-constraints.md` (§ Rail budgets: the 5 V rail's 5.125 V worst case) and `connector-pinouts.md` (§ What the driver's control lines ask for: two step clocks and two direction lines; § Main-board sheet 3-3: the 2.5 V closed key for an equal pull-up). `_carry-forward/reconciliation.md` still says "20 free FT pins": a dated change record, left.

## component-specification.md

Counts: anchors (quote markers) 244; coincidence markers 18 on 11 distinct figures, naming 45 sentences; bare integers and number words outside a marker 296, of which 47 restate a source (listed below) and 249 restate none (the document's own tallies and arithmetic, ordinary counting words, datasheet readings no prose source states, package pin numbers, identifiers). Line numbers are the template's.

### Bare integers and number words that restate a source

- L34 "100", L34 "120": **agrees**. `controller-io.md`: In absolute terms that is 100 edges per second on a 50 Hz supply and 120 on a 60 Hz one, which is why this row states the rate in half-cycles and leaves the frequency to the declaration.
- L84 "two": **agrees (count of what the source lists) (two valve channels)**. `controller-io.md`: On/off coil drive into a **mains AC** coil, on the same reading and from the same sheet as the two-way valve above, and switched by the same relay part on the OEM board; its board terminal is `HOTVALVE`, and its coil's figures are recorded in [`connector-pinouts.md`](connector-pinouts.md) as for the two-way valve.
- L85 "two", L96 "two", L109 "two": **agrees (count of what the source lists) (two heater channels)**. `controller-io.md`: The two heater rows, the two pump rows and the mains zero-cross row
- L141 "two", L154 "two": **agrees**. `reference-machine.md`: `DEC-U8-BOARD-RETENTION-UNVERIFIED` once held that open, asking whether a replacement could speak the two-wire link between the OEM parts and keep a board carrying the buttons, indicators and gauge steppers; it records that the question does not arise, both parts being on the one board and the panel passive.
- L142 "two", L143 "two": **agrees**. `reference-machine.md`: The consequence is that `CMDTX` and `SLVOK` are not an inter-board link at all but a connection between two chips on the same board, both of which this project replaces.
- L159 "100", L163 "100", L163 "100", L163 "100": **agrees**. `controller-board-function-forms.md`: The part is the STM32H743 that `DEC-CONTROLLER-BASELINE-STM32H743` baselines, the STM32H743VIT6 in the 100-lead LQFP package with 2 Mbyte of flash (STMicroelectronics, DS12110 Rev 11), selected in `component-specification.md` § The part selected.
- L159 "14", L167 "14", L167 "14": **agrees**. `controller-board-design-constraints.md`: LQFP-100 (14 × 14)
- L185 "7", L200 "7", L266 "Nine", L266 "seven": **differs by basis, and the document says so**: the allocation is made before routing (nine conversion pins placed, seven remain); the routed board has eight placed and eight free. L266 gives the routed counts. `controller-board-division.md`: Reserved capacity on the interfaces in use: 8 of the 16 conversion pins are placed (PC0, PC1, PC4, PC5, PA0, PA2, PA3, PA6) and 8 are free (PA1, PA4, PA5, PA7, PB0, PB1, PC2_C and PC3_C);
- L185 "16", L200 "sixteen", L266 "sixteen": **agrees (count of what the source lists)** (sixteen conversion pins on the package). `controller-board-division.md`: the same sentence as the line above.
- L198 "0": **agrees**. `controller-board-division.md`: … capacitors are counted in the `MCU` block's allowance (they are optional parts of P5 Table 9) | PC14 and PC15 (OSC32); no further pin | 0 beyond `MCU` |…
- L200 "2", L233 "two", L234 "two": **agrees (count of what the source lists)**. `controller-board-division.md`: Direct group-head instrumentation, two channels
- L200 "28", L200 "26", L269 "26", L269 "18", L269 "8": **agrees with the allocation it describes, which the document states is the figure before routing** (checked by the pin sweep below: 18 free pins rated for 5 V, 8 not). L269 adds the routed board's 22 unconnected pins (two analogue-only pads, 20 port pins), matching `controller-pin-table.md` and anchored to the division record.
- L269 "two" (the routed counts' "two analogue-only pads"): **agrees**. `controller-board-division.md`: the committed pin table lists 22 unconnected pins, the analogue-only pads PC2_C and PC3_C and 20 port pins.
- L223 "two", L223 "three", L245 "two": **agrees (count of what the source lists) (the enumeration holds a two-way and a three-way valve)**. `controller-io.md`: **On the schematic tags.** `reference-machine.md`'s parts list places the three-way valve (`3T0618W`) near the hot water arm and the two-way valve (`2T0607W`) on the thermoblock, while the circuit schematic drives two channels labelled `COF VALVE` and `HOT VALVE`.
- L293 "Two", L293 "two": **agrees**. `controller-design/temperature-sensing-front-end.md`: **Sensors.** Two XDB401 3.3 V I2C units (D12): 1.2 MPa brew, 0.5 MPa steam, G1/4 BSP, on two separate I2C buses (I2C1 PB8/PB9, I2C2 PB10/PB11), both at the fixed 0x7F address, no multiplexer.
- L295 "Three": **agrees**. `controller-design/temperature-sensing-front-end.md`: Six channels: 3 PT1000 (outlet probe PA4, puck-inlet chip PA1, steam-output monitor PA6) and 3 NTC.
- L296 "four", L296 "two": **agrees**. `controller-design/system-design.md`: …| Valve relays | PD7 (2-way vent), PD10 (3-way) plus PD14, PD15 spare | 4-channel module, 2 snubbers |…
- L319 "three": **agrees**. `reference-machine.md`: **What the parts list settles about the three sensors, and what it does not.** It settles the class: all three are NTC thermistors on two-wire leads, which is what the firmware's conversion path and the controller's analogue front end have to suit, and it replaces a type that until now was assumed rather than read.
- L365 "two": **agrees**. `controller-board-cost-estimate.md`: The microcontroller's cost at the build count is 2 × 10.6814 = 21.36 USD plus its feeder loading, 3.07 USD, in the assembly table: 24.43 USD, against the 13.75 USD for one machine's part in `component-specification.md`'s *Controller* row (10.6814 + 3.07).
- L380 "seven": **agrees**. `connector-pinouts.md`: **Seven pins for the whole panel**, plus a ground.
- L393 "250": **agrees**. `controller-board-division.md`: …| Declared spend | 250 USD, covering what the retrofit adds | `component-specification.md` § The component list |…
- L405 "Two": **agrees (count of what the source lists)**. `reference-machine.md`: What it does establish is a capability split worth knowing before anything is chosen: the two pumps are driven through opto-triacs into triacs, which is phase-control capable, while the two elements are switched by plain mechanical relays, which can be on or off and nothing between.

### Coincidences judged

**2.3 A**, document line(s) 40. Verdict: The figure is the elements' current on a 120 V supply (an example); the named sentences give a surge clamp's test current. Coincidence.

- `controller-board-design-constraints.md`: Bounded by the clamp D701 or D711 (Littelfuse SMCJ series sheet, revised 11/20/15: VBR 447 to 494 V at 1 mA, VC 648 V at 2.3 A)
- `controller-board-division.md`: The Littelfuse SMCJ series sheet (revised 11/20/15) gives a stand-off VR of 400 V, a breakdown VBR of 447 to 494 V at 1 mA, a clamping voltage VC of 648 V at 2.3 A, a leakage of 1 uA at the stand-off, 1500 W at 10/1000 us and a breakdown temperature coefficient of 0.1 percent per °C typical.

**0.8 mm**, document line(s) 163. Verdict: The figure is the BGA ball pitch; the sentences give a fuse blade thickness, fuse leads and a hole radius. Coincidence.

- `controller-board-cost-estimate.md`: The replacement is C20626104 (BZXC BTC-3-PCB634908T), whose maker's drawing gives a blade 6.3 ±0.2 mm wide and 0.8 mm thick (+0, −0.03), Extended, stock 14 453, `leastPatchNumber` 2 and `lossNumber` 4 as the part it replaces, read from the library service on 2026-10-26 and from the drawing the part's page links the same day.
- `controller-board-design-constraints.md`: **10 A** slow-blow, the fuse's own rating; the soldered 0.8 mm leads replace the pressed clip contacts
- `controller-board-division.md`: The contact copper is drawn 8.0 mm along X, the legs 1.0 mm in from its left edge and 2.0 mm from its right, and its two halves stand 3.0 mm apart; each leg stands at least 1.0 mm (the hole's 0.8 mm radius and the 0.20 mm annulus the maker recommends) inside its copper

**32-bit**, document line(s) 177, 216, 265, 303. Verdict: The figure is a timer or core width; the sentence estimates the characters a 32-bit integer spells. Coincidence.

- `../../firmware/params/control.declaration`: DELIVERY_FIGURE_TEXT_MAX @estimated Estimated as the number of characters a 32-bit integer spells, with room well beyond it, so that a token this long is a declaration that needs looking at rather than a number to read.

**0.4 V**, document line(s) 183. Verdict: The figure is VOL at 8 mA sink; the sentences give a generic VOH shortfall, a transducer's analogue output and the VOH root. No source sentence states the sink figure. Coincidence.

- `connector-pinouts.md`: Many do not: a common specification is `VOH ≥ VDD − 0.4 V` at rated sink current, about 2.9 V on a 3.3 V rail, which is *below* the threshold.
- `controller-board-function-forms.md`: The sensor is also made with a 3.3 V supply and a 0.4–2.5 V analogue output, which the fallback input reads. § The steam-path transducer holds the targets and the candidate that proves the form
- `controller-design/_carry-forward/reconciliation.md`: Root: VOH VDD-0.4 V against 3.15 V VIH, closed by a TTL-input 5 V-output buffer per `controller-board-function-forms.md` § Gauge drive.

**8 mA**, document line(s) 183. Verdict: The figure is the VOL test current (sink); the sentence gives the current a pin may SOURCE. No source sentence states a sink 8 mA for this table (searched the function forms, pinouts, constraints and division). Coincidence.

- `controller-board-function-forms.md`: A 3.3 V controller pin guarantees an output-high voltage of `VDD` − 0.4 V, about 2.9 V (`component-specification.md` § What the selected part provides, *Output logic level*), and the current a pin may source is the selected part's, 8 mA at that level and 20 mA at a relaxed one (STM32H743, DS12110 § 6.3.15 and Table 51).

**3.6 V**, document line(s) 250. Verdict: The figure is the offset in the pin-voltage rating; the sentences give supply ranges. Coincidence.

- `controller-board-design-constraints.md`: Low level at most 0.3 VDD and high level at least 0.7 VDD, for every I/O except BOOT0, at 1.62–3.6 V.
- `converter-resolution-and-settling.md`: The capacitor may have been left anywhere in the supply by any earlier conversion, so at the highest supply, 3.6 V, the pin is disturbed by at most

**5.5 V**, document line(s) 250, 250, 250, 250, 261. Verdict: The figure is the controller pin's operating limit; the sentences give the gauge driver's VDD range, a DC-DC converter's input range, the HX711 supply range, a transducer's supply tolerance and the earlier module's DC-DC input. Coincidence.

- `connector-pinouts.md`: **The logic thresholds are the one figure that constrains board choice.** `VIH` is a minimum of **3.15 V** and `VIL` a maximum of **1.35 V**, both stated as absolute volts across the whole `VDD` = 4.5–5.5 V range rather than as a fraction that relaxes with supply.
- `controller-board-design-constraints.md`: An onboard DC-DC converter making the 3.3 V rail, 1 A at most, from 3.3–5.5 V in.
- `controller-board-division.md`: AVIA Semiconductor HX711, 24-bit ADC for weigh scales: SOP-16L package (body 9.9 × 3.9 mm, lead span 6.0 mm), supply 2.6 to 5.5 V, under 1.5 mA in normal operation, the typical application of its Figure 1
- `controller-board-function-forms.md`: Its output is ratiometric to its supply, 0.5–4.5 V at 5.0 V and 0.55–4.95 V at 5.5 V, the top of its supply tolerance, above the fallback input's range of 0 to 3.3 V (the 3V3 rail the conversion channel is referenced to).
- `controller-design/_carry-forward/reconciliation.md`: Compute: control law and estimator (WeAct MiniSTM32H743, DC-DC 3.3-5.5 V)

**4 V**, document line(s) 250. Verdict: The figure is the limit of an FT_a pin used by an analogue peripheral; the sentences give PA11/PA12 with VDD absent (another condition) and an SSR's input voltage. Coincidence.

- `controller-board-division.md`: The residual of 17 V that reaches the controller's PA11 and PA12 is not bounded by the controller datasheet (a DC limit of 6 V, 4 V with VDD absent, and no pulse figure): that stays an open item.
- `controller-design/heater-drive-and-supply-timing.md`: The Darlington drops about 1 V, so each SSR sees about 4 V, above its 3 V minimum.

**0.65 ms**, document line(s) 267. Verdict: The figure is this document's own working for the steam-path transducer's I²C exchange (65 bit-times at the assumed 100 kbit/s). The sentence charges the same time to the brew-path bus and withdraws that charge with the bus: another bus. Coincidence.

- `controller-board-division.md`: The bus time earlier charged to this kind (0.65 ms at 100 kbit/s) is withdrawn with the bus.

**100 kbit/s**, document line(s) 267. Verdict: The figure is the clock this document assumes for the steam-path bus; the sentence names it for the withdrawn brew-path bus. Coincidence.

- `controller-board-division.md`: The bus time earlier charged to this kind (0.65 ms at 100 kbit/s) is withdrawn with the bus.

**1.6 %**, document line(s) 267. Verdict: The figure is a bus transfer as a share of the control step; the sentence gives a current-sensing error band. Coincidence.

- `controller-board-division.md`: *Which heater:* the two currents differ by 0.58 A at 253 V and 0.49 A at 216 V, so naming the heater from the total needs the sensing error and the model of the pumps and valves under ±0.24 A, 1.6 % of the band; the response, cutting both, does not need the name.

### Disagreements and anchor faults corrected by this reading

- Timer count: "eight untouched general-purpose timers" is "TIM8 and the seven untouched general-purpose timers".
- Controller lower ambient anchored to a sentence added to `controller-board-function-forms.md` § Controller.
- Controller maximum clock, flash per bank and RAM (document lines 159-174 and 312): `controller-part.yaml` holds only `part`, `lcsc` and `pins`, and the `part` marker reads no other field, so one sentence was added to `controller-board-function-forms.md` § Controller ("The datasheet gives it up to 480 MHz on revision V devices, 2 × 1 Mbyte of flash and up to 1 Mbyte of RAM (STMicroelectronics, DS12110 Rev 11, front page and Table 2).") and checked against the Internet Archive copy of DS12110 Rev 11 (front page; Table 2 and its note 3). The three 480 MHz anchors moved off the division record's Table 119 test condition; the three "1 Mbyte" coincidences (the same controller's memory) became anchors.
- LQFP100 body (line 159): the "14 mm" coincidence (named sentences about the mains varistor) is now anchored to the controller's own catalogue row in `controller-board-design-constraints.md`, "LQFP-100 (14 × 14)", the unit standing outside the marker. Rendered text unchanged.
- Range coincidences name a sentence per end per file; 16-bit anchors moved off a rejected-options bullet, then off a sentence with a superseded 4.7 kOhm divider, to `converter-resolution-and-settling.md` § Settings every verdict depends on.
- Pin allocation: one sentence under *Where each function lands* labels the allocation (pins, timers, resource table, counts) as before routing; routed counts added.
- PE10 and PE11 (3.3 V-tolerant only) removed from the 5 V-rated free pins: 18 rated, 8 not, in the resource table, the simultaneity and five-volt paragraphs and the *Pins* bullet.
- Heater rows: the SSR-estimate dissipation and device-class drop replaced by the sourced 4.25 W and 4.84 W; heater wall mounting and wall-path ambient follow the 2026-11-19 amendments.
- Catalogue re-pin statement follows the owner decision in `main-board/ordering-record.md` (2026-11-22); "uses no USB" corrected (USB on PA11 and PA12); IRM-20-5 tolerance and rail over-voltage statements follow the circuit proof and open items.
- 0.65 ms and 100 kbit/s moved off the sentence withdrawing the brew-path bus to named coincidences.

### Anchors and coincidences changed against origin/main (merge base f1f54afd)

Removed:

- 1 x anchor `file | controller-design/_carry-forward/heater-mains-wiring.md | Post-review fixes | 4.36 A`: At 230 V they are 4.36 A and 4.89 A (230/52.7, 230/47.0; 253/52.7 = 4.80, 253/47.0 = 5.38, checked against `component-specification.md`). Corrected in `wiring-and-connectors.csv` (header and heater-branch row) and `heater-drive-and-supply-timing.md`.
- 1 x anchor `file | controller-design/heater-drive-and-supply-timing.md | Heater drive electrics | 6 W`: The junction drop, not the current rating, sets dissipation: about 5-6 W per channel for the 40 A part (BOM estimate, not confirmed for EARU's package), against about 0.1 W for the OEM relays' coarse on/off.
- 1 x anchor `file | controller-design/heater-drive-and-supply-timing.md | BL0942 energy metering: a separate, stronger case | 1.2`: The tempting argument is to put the meter after the SSR so the triac's on-state drop is excluded and only element energy is counted. `component-specification.md` puts that drop at 1.2-1.4 V, "of the order of 6 W" per channel, against 230 V and ~1100 W, **0.57 %** of delivered energy, which is about the BL0942's own energy accuracy.
- 1 x anchor `file | controller-design/heater-drive-and-supply-timing.md | BL0942 energy metering: a separate, stronger case | 1.4 V`: The tempting argument is to put the meter after the SSR so the triac's on-state drop is excluded and only element energy is counted. `component-specification.md` puts that drop at 1.2-1.4 V, "of the order of 6 W" per channel, against 230 V and ~1100 W, **0.57 %** of delivered energy, which is about the BL0942's own energy accuracy.
- 1 x coincidence marker `7 W` (derived)
- 3 x anchor `machine | Already fitted | two`: This corrects a claim previously made here, that the buttons, indicator elements and gauge steppers all sat on `U8`'s own board which reached `U3`'s board over two wires.
- 1 x anchor `file | controller-board-division.md | Assumptions | 14 mm`: The entry varistor is the 14D471K of the cost record (C8852), a disc of 14 mm drawn 14.0 mm along X by 5.0 mm thick and 21 mm high, with its pads 7.5 mm apart along X and staggered 3.0 mm along Y, 2.0 mm each (the catalogue's pad records, `controller-board-cost-estimate.md` § Mains entry); the maker's sheet is not read, so the thickness, the height and the lead length are assumptions the design task replaces from it. The entry fuse's own resistance is not in the link's copper
- 1 x anchor `file | controller-board-function-forms.md | Parts off the boards | 40`: −40 °C to +85 °C; junction −40 °C to +100 °C. Margin of the range's top against the owner's 45 °C working figure for the air at the wall board: 40 K (stated, not measured); against the assumed 70 °C: 15 K, a margin on an assumption
- 3 x coincidence marker `1 Mbyte` (datasheet)
- 3 x anchor `file | controller-board-division.md | Sources read | 480 MHz`: STMicroelectronics DS12110, STM32H742xI/G and STM32H743xI/G, *Electrical characteristics (rev V)*, Table 119: supply current in Run mode, 480 MHz, VOS0, all peripherals enabled, code in ITCM
- 3 x anchor `file | controller-design/temperature-sensing-front-end.md | 3. The read chain | 16`: **16-bit buys resolution, not accuracy.**
- 1 x coincidence marker `3.6 V` (datasheet)
- 1 x anchor `file | controller-board-function-forms.md | Heater gate drive, both channels | 0.4 V`: A 3.3 V controller pin guarantees an output-high voltage of `VDD` − 0.4 V, about 2.9 V (`component-specification.md` § What the selected part provides, *Output logic level*), and the current a pin may source is the selected part's, 8 mA at that level and 20 mA at a relaxed one (STM32H743, DS12110 § 6.3.15 and Table 51).
- 1 x anchor `file | controller-board-function-forms.md | Heater gate drive, both channels | 8 mA`: A 3.3 V controller pin guarantees an output-high voltage of `VDD` − 0.4 V, about 2.9 V (`component-specification.md` § What the selected part provides, *Output logic level*), and the current a pin may source is the selected part's, 8 mA at that level and 20 mA at a relaxed one (STM32H743, DS12110 § 6.3.15 and Table 51).
- 2 x anchor `file | connector-pinouts.md | Gauge driver: input thresholds | 5.5 V`: **The constraint is the datasheet's figure: `VIH` at least 3.15 V and `VIL` at most 1.35 V**, absolute across a `VDD` of 4.5–5.5 V, on all five control lines (`RST`, `FA`, `DIRA`, `FB`, `DIRB`) (published unverified, read at source: *VID6608* datasheet, Hong Kong VID Company, revision 1, 2022, as § The gauge driver's control lines above sets out in full).
- 2 x anchor `file | controller-board-function-forms.md | The steam-path transducer | 5.5 V`: The Ashcroft S1 (S11) proves the pressure, burst and range figures of the form on the analogue fallback path; its insulation figure is a test voltage only (§ The candidates against the declared basis). Its output is ratiometric to its supply, 0.5–4.5 V at 5.0 V and 0.55–4.95 V at 5.5 V, the top of its supply tolerance, above the fallback input's range of 0 to 3.3 V (the 3V3 rail the conversion channel is referenced to).
- 1 x anchor `file | controller-board-design-constraints.md | Controller module | 5.5 V`: | Output behaviour: the 3.3 V rail | An onboard DC-DC converter making the 3.3 V rail, 1 A at most, from 3.3–5.5 V in. The schematic lists three converter options and marks the 1 A SY8088AAC as the default | published unverified, read at source | The board's README, https://github.com/WeActStudio/MiniSTM32H7xx (*Power supply and Board Shape*); schematic sheet 2 | **Set aside:** no requirement or decision fixes this converter's capacity.
- 1 x anchor `file | controller-board-division.md | The anticipated channel kinds | 0.65 ms`: The bus time earlier charged to this kind (0.65 ms at 100 kbit/s) is withdrawn with the bus.
- 1 x anchor `file | controller-board-division.md | The anticipated channel kinds | 100 kbit/s`: The bus time earlier charged to this kind (0.65 ms at 100 kbit/s) is withdrawn with the bus.

Added:

- 1 x anchor `file | controller-design/heater-drive-and-supply-timing.md | Heater drive electrics | 4.36 A`: **EARU SSR-40DA**, 40 A part against element currents of 4.36 A (coffee, 52.7 Ω) and 4.89 A (steam, 47.0 Ω) at 230 V, rising to 4.80 A and 5.38 A at 253 V (`component-specification.md`; 230/52.7 = 4.36, 253/52.7 = 4.80, 230/47.0 = 4.89, 253/47.0 = 5.38).
- 1 x anchor `file | controller-board-function-forms.md | Parts off the boards | 4.25 W`: Coffee, 4.80 A rms, 4.32 A mean: 0.85 × 4.32 + 0.025 × 4.80² = 3.672 + 0.576 = **4.25 W**. Steam, 5.38 A rms, 4.84 A mean: 0.85 × 4.84 + 0.025 × 5.38² = 4.114 + 0.724 = **4.84 W**. Overload band, 15 A rms, 13.5 A mean: 0.85 × 13.5 + 0.025 × 15² = 11.475 + 5.625 = **17.1 W**.
- 1 x anchor `file | controller-board-function-forms.md | Parts off the boards | 4.84 W`: Coffee, 4.80 A rms, 4.32 A mean: 0.85 × 4.32 + 0.025 × 4.80² = 3.672 + 0.576 = **4.25 W**. Steam, 5.38 A rms, 4.84 A mean: 0.85 × 4.84 + 0.025 × 5.38² = 4.114 + 0.724 = **4.84 W**. Overload band, 15 A rms, 13.5 A mean: 0.85 × 13.5 + 0.025 × 15² = 11.475 + 5.625 = **17.1 W**.
- 1 x anchor `file | controller-board-design-constraints.md | Controller | 14`: C114409, STM32H743VIT6, STMicroelectronics | LQFP-100 (14 × 14) | Extended | 3 287 (read 2026-10-23) | 10.6814 USD (1–9)
- 1 x anchor `file | controller-board-function-forms.md | Controller | −40`: It is rated for −40 to 85 °C ambient (STMicroelectronics ordering code, DS12110 Rev 11, section 9, as `hardware/sunbeam-em7000/controller-part.yaml` records it).
- 3 x anchor `file | controller-board-function-forms.md | Controller | 1 Mbyte`: The datasheet gives it up to 480 MHz on revision V devices, 2 × 1 Mbyte of flash and up to 1 Mbyte of RAM (STMicroelectronics, DS12110 Rev 11, front page and Table 2).
- 3 x anchor `file | controller-board-function-forms.md | Controller | 480 MHz`: The datasheet gives it up to 480 MHz on revision V devices, 2 × 1 Mbyte of flash and up to 1 Mbyte of RAM (STMicroelectronics, DS12110 Rev 11, front page and Table 2).
- 3 x anchor `file | converter-resolution-and-settling.md | Settings every verdict depends on | 16`: single-ended, 16 bit
- 1 x anchor `file | converter-resolution-and-settling.md | Settling arithmetic | 3.6 V`: The capacitor may have been left anywhere in the supply by any earlier conversion, so at the highest supply, 3.6 V, the pin is disturbed by at most
- 1 x coincidence marker `0.4 V` (datasheet)
- 1 x coincidence marker `8 mA` (datasheet)
- 5 x coincidence marker `5.5 V` (datasheet)
- 2 x anchor `file | controller-board-division.md | The anticipated channel kinds | 8`: Reserved capacity on the interfaces in use: 8 of the 16 conversion pins are placed (PC0, PC1, PC4, PC5, PA0, PA2, PA3, PA6) and 8 are free (PA1, PA4, PA5, PA7, PB0, PB1, PC2_C and PC3_C); SPI3 carries three slaves, U601 and the converters U620 and U621, with selects on PA15, PD0 and PD1, and U601's two channels are both used (voltage and current), so a further measurement through U601 has no channel left.
- 1 x anchor `file | controller-board-division.md | The anticipated channel kinds | 16`: Reserved capacity on the interfaces in use: 8 of the 16 conversion pins are placed (PC0, PC1, PC4, PC5, PA0, PA2, PA3, PA6) and 8 are free (PA1, PA4, PA5, PA7, PB0, PB1, PC2_C and PC3_C); SPI3 carries three slaves, U601 and the converters U620 and U621, with selects on PA15, PD0 and PD1, and U601's two channels are both used (voltage and current), so a further measurement through U601 has no channel left.
- 1 x coincidence marker `0.65 ms` (derived)
- 1 x coincidence marker `100 kbit/s` (assumption)
- 1 x anchor `file | controller-board-division.md | The anticipated channel kinds | 22`: Two digital pins each, data and clock: PD2 (WT2_DATA), PD3 (WT2_CLK), PD5 (WT1_DATA), PD6 (WT1_CLK), which `component-specification.md` already places (its weight row); PD4 is unconnected (`controller-pin-table.md`, `pin-allocation.yaml`), so none is taken from the pins that remain free: the committed pin table lists 22 unconnected pins, the analogue-only pads PC2_C and PC3_C and 20 port pins, 14 digital-only (PB4, PC13, PB13 to PB15, PC9, PD4, PD7, PE1, PE7 to PE11) and 6 that can also read an analogue level (PA1, PA4, PA5, PA7, PB0, PB1); 11 of the 20 are 5 V-tolerant (FT) and 9 are 3.3 V-tolerant only (TT: PE7 to PE11, PA4, PA5, PA7, PB1) (`controller-pin-table.md`, read at the routed board; the 26 digital pins of `component-specification.md` is its figure before routing); no shared bus; each channel adds 14.3 mA of bridge excitation and 1.5 mA of amplifier to the 5 V rail
- 1 x anchor `file | controller-board-division.md | The anticipated channel kinds | 20`: Two digital pins each, data and clock: PD2 (WT2_DATA), PD3 (WT2_CLK), PD5 (WT1_DATA), PD6 (WT1_CLK), which `component-specification.md` already places (its weight row); PD4 is unconnected (`controller-pin-table.md`, `pin-allocation.yaml`), so none is taken from the pins that remain free: the committed pin table lists 22 unconnected pins, the analogue-only pads PC2_C and PC3_C and 20 port pins, 14 digital-only (PB4, PC13, PB13 to PB15, PC9, PD4, PD7, PE1, PE7 to PE11) and 6 that can also read an analogue level (PA1, PA4, PA5, PA7, PB0, PB1); 11 of the 20 are 5 V-tolerant (FT) and 9 are 3.3 V-tolerant only (TT: PE7 to PE11, PA4, PA5, PA7, PB1) (`controller-pin-table.md`, read at the routed board; the 26 digital pins of `component-specification.md` is its figure before routing); no shared bus; each channel adds 14.3 mA of bridge excitation and 1.5 mA of amplifier to the 5 V rail
- 1 x anchor `file | controller-board-division.md | The heater wall assembly, judged | 25 °C`: The owner accepted ('Yes sure') planning with **25 °C nominal and 40 °C as the stated hot-kitchen bound** for it (stated figures, unmeasured).
- 1 x anchor `file | controller-board-division.md | The heater wall assembly, judged | 40 °C`: The owner accepted ('Yes sure') planning with **25 °C nominal and 40 °C as the stated hot-kitchen bound** for it (stated figures, unmeasured).

### Every anchor read

244 markers in 81 groups read; 6 entries not clean.

- Brew-path I²C pins, "two" (L193, L282): the steam-path bus sentence does not state them; the figure is dropped from both cells. The other uses of that anchor stand.
- "16-bit" converters (three markers): from the settling analysis's configured setting to a sentence added to § Controller.
- "four load-cell data lines" and "four load-cell lines": reworded to "load-cell digital pins", as the anchored sentence states.
- "6 V" stress limit (four markers): from the PA11/PA12 residual note to a sentence added to § Controller; the authored "4.0 V" beside it is anchored to the same sentence.
- "5.125 V" rail worst case: from the D520 clamp row to a sentence added to constraints § Rail budgets (5 V × 1.025).
- "24.43" controller cost: from the hand-fitted set's sentence (a coincident sum) to the cost estimate's § Parts sentence on the microcontroller's cost at the build count.

243 markers now.

The counts and the *changed against origin/main* list of this section predate these changes and are read with this paragraph.

## controller-io.md

Counts: anchors (quote markers) 167; coincidence markers 2 on 1 distinct figures, naming 12 sentences; bare integers and number words outside a marker 166, of which 73 restate a source (listed below) and 93 restate none (the document's own tallies and arithmetic, ordinary counting words, datasheet readings no prose source states, package pin numbers, identifiers). Line numbers are the template's.

### Bare integers and number words that restate a source

- L107 "two": **agrees**. `controller-board-division.md`: …| Drop the two mains-presence confirms from the populated board on the condition that the sensing design (the supply current, and each heater's resistance mod…
- L154 "three": **agrees**. `reference-machine.md`: *(Provenance: owner's direct account of the physical wand, not yet bench-verified.)* **NTC type** — of the three this is the one the parts list labels `NTC` in as many letters.
- L154 "two", L154 "two", L154 "1", L154 "two": **agrees**. `reference-machine.md`: `NIC` is read as `NTC`: an artefact of the scanned document rather than a part class, and the reading the two sibling sensors below corroborate — the wand sensor's line names `NTC` outright, the steam block's names a thermistor, which is the family rather than that specific class.)*
- L154 "two": **agrees**. `reference-machine.md`: Steam wand temperature sensor, in the wand itself -- a metal conduction disc on the wand's exterior, isolated from the wand body by an O-ring, wired today to drive the milk-temperature gauge below directly rather than read digitally.
- L155 "3", L160 "3", L161 "3": **agrees**. `connector-pinouts.md`: It passes to the replaced side with the board, and a replacement provides the level channel at that position (`DEC-DEVICE-RETENTION-BOUNDARY`, version 3).
- L155 "two", L157 "two", L158 "two", L192 "two": **agrees**. `controller-board-design-constraints.md`: …| Contact closures: tank level, knob microswitches, panel keys | Not applicable — two states, no continuous value | — | — |…
- L159 "100", L159 "120": **agrees**. `controller-board-design-constraints.md`: At this nominal, heater devices are commanded once per half-cycle, 100 times a second (`component-specification.md` § What the supply is, and what changes off it)
- L162 "two": **agrees**. `controller-design/decisions.md`: Cold-side reading adds an unmeasured flow-dependent two-phase block drop and cannot give the in-block pressure the saturation-temperature check needs
- L162 "two", L162 "two": **agrees**. `controller-board-function-forms.md`: …terconnect.csv`, *XDB401 3.3V I2C #1* and *#2*). **UART is kept possible**: the target for the board's design task is a 4-pin digital sensor header (3V3, GND, two signal lines) whose two signal lines sit on controller pins that carry both an I²C and a UART function; the pins are chosen with the …
- L172 "2", L172 "3": **agrees**. `reference-machine.md`: …loser reading of sheet 3-3 settles what an earlier reading of the same scan left open: the meter reaches the board on a three-pin connector (`CZ1`), its signal line is held up by `R51`, a 2 kΩ resistor to the 5 V rail, and it lands on a general-purpose port pin rathe…
- L193 "two", L193 "two", L193 "1", L193 "two", L193 "two", L193 "two", L202 "three", L203 "two", L204 "two", L205 "two", L205 "three", L207 "two", L209 "three", L210 "two", L230 "two": **agrees**. `reference-machine.md`: Which tag drives which valve is now inspected (`COFVALVE` the two-way, `HOTVALVE` the three-way: `connector-pinouts.md` § Mains terminals); which is the brew-and-vent valve, and whether either vents at all, is still not established by the documents.
- L193 "two": **agrees**. `reference-machine.md`: …**What the OEM boards switch each mains load with.** The machine carries six mains loads — the two elements of the heating section above, the two pumps, and the two valve coils — and the OEM design drives every one of them the …
- L196 "five", L196 "four", L196 "1": **agrees**. `controller-board-function-forms.md`: **Designed**: a buffer with TTL-level inputs and 5 V outputs between the controller and the five lines to the retained `VID66-08` driver
- L198 "7": **agrees**. `connector-pinouts.md`: The gated anode rail reaches this assembly too, on contact 7, but it is the same timer output already counted for the button panel — a second connector pin, not a second controller pin.
- L199 "1", L199 "2": **agrees**. `connector-pinouts.md`: **The buzzer's terminal order, previously unestablished, is now read:** pin 1 is on the transistor side and pin 2 on the ground-return side.
- L199 "two": **agrees**. `reference-machine.md`: … is read when the board carrying the device is designed, and does not block the division of the circuitry into boards), and the two ask different things of a controller. Its two terminals are on the panel harness at pins 1 and 2 (`connector-pinouts.md`). It was absent from this list unti…
- L200 "6": **agrees**. `connector-pinouts.md`: **What the water indicator's line carries.** The owner measured **150 Ω from contact 6 to the main board's `R46` pad and about 0 Ω to its `R36` pad**, which the owner notes does not match the circuit diagram (item `B2.map`).
- L231 "7000": **agrees**. `controller-design/decisions.md`: Owner statement; a forum post says "no OPV in the 7000" (low confidence)
- L234 "1": **agrees**. `controller-design/system-design.md`: …Two thermoblocks (coffee and steam, each about 1 kW), a Ulka EP5 coffee pump that also feeds hot water, a JYPC-4 steam pump, a three-way solenoid valve (b…
- L237 "2", L237 "3": **agrees**. `controller-design/mains-inlet-protection.md`: …) is that no appliance inlet and no bought inlet filter is fitted: the lead's conductors land on the main board's mains tabs 2 and 3, where the 10 A slow-blow fuse and a varistor sit, the varistor hard against the fuse and downstream of it, as the orig…
- L287 "two", L294 "two", L295 "two": **agrees; the source records the link as a question since closed, as the document does**. `reference-machine.md`: `DEC-U8-BOARD-RETENTION-UNVERIFIED` once held that open, asking whether a replacement could speak the two-wire link between the OEM parts and keep a board carrying the buttons, indicators and gauge steppers; it records that the question does not arise, both parts being on the one board and the panel passive.
- L292 "two": **agrees (count of what the source lists) (button panel and gauge assembly, one nine-way harness each)**. `reference-machine.md`: The **button and indicator panel** is passive: ten switches in five parallel pairs, eight indicator elements, the buzzer, and no active parts, reached by a nine-way harness.
- L297 "two", L297 "two": **agrees**. `reference-machine.md`: The consequence is that `CMDTX` and `SLVOK` are not an inter-board link at all but a connection between two chips on the same board, both of which this project replaces.
- L298 "seven": **agrees**. `connector-pinouts.md`: **Seven pins for the whole panel**, plus a ground.
- L308 "Three": **agrees**. `connector-pinouts.md`: **Channels.** The three headers serve, in the table's order, the rows "Coffee thermoblock temperature sensor", "Steam thermoblock temperature sensor" and "Steam wand temperature sensor (conduction disc, wand exterior)" in `controller-io.md`; each sensor is one channel across its two pins.
- L312 "1", L312 "3", L312 "4", L312 "7": **agrees**. `controller-board-division.md`: …brew-path transducer: PB6 and PB7, which this record once reserved as a second I²C bus (I2C4), carry the display unit's serial link on J522 pins 3 and 4 (USART1 transmit and receive, alternate function 7), and the I2C1 pair on PB8 and PB9 on J521 is the steam-path sensor'…
- L313 "1", L313 "3", L313 "4": **agrees**. `controller-board-division.md`: … carry the display unit's serial link on J522 pins 3 and 4 (USART1 transmit and receive, alternate function 7), and the I2C1 pair on PB8 and PB9 on J521 is the steam-path sensor's (`controller-io.md` § Allocated display and pressure channels; `controller-pin-table.md` row…
- L314 "4": **agrees**. `controller-board-division.md`: **Analogue conversion only**, PA6 (ADC12_INP3, net BREW_AN) from J524 pin 4.
- L330 "two": **agrees**. `controller-board-division.md`: In-stream temperature, two PT1000 probes
- L330 "five", L330 "three", L330 "two": **agrees**. `controller-board-division.md`: … `PT2_H` (X 115.9 to 123.4, Y 57.4 to 70.0), four ways each, first pin at the lower end; circuits `PT1_C` and `PT2_C` | SPI3 on PC10, PC11, PC12, chip selects PD0 (PT1_CS) and PD1 (PT2_CS); the converters U620 and U621 are drawn on the board and the bus also carries U601 (select PA…
- L331 "two", L331 "two", L331 "two": **agrees**. `controller-board-division.md`: Weight channel 2: HX711-class amplifier and its passives
- L331 "two": **agrees (count of what the source lists) (two amplifiers at two pins each)**. `controller-board-division.md`: Two digital pins each, data and clock: PD2 (WT2_DATA), PD3 (WT2_CLK), PD5 (WT1_DATA), PD6 (WT1_CLK), which `component-specification.md` already places (its weight row);

### Coincidences judged

**1.2**, document line(s) 49, 188. Verdict: The figure is half-cycles per control step at 60 Hz (this document's arithmetic); the sentences give a footprint dimension, a rating shortfall ratio, an outline clearance, a voltage drop and a thermal loss coefficient. Coincidence.

- `controller-board-cost-estimate.md`: | C8852 | Varistor 14D471K | 2, ellipse | 7.5 along x, staggered 3.0 along y | 2.0 | 1.2 |
- `controller-board-design-constraints.md`: 6 / 5 = **1.2 times short**; at 300 VAC 6 / 3 = 2.0 times short
- `controller-board-division.md`: Corner at (58, 0); 47.5 mm along X; 20 mm of straight edge along Y, then a half circle of the 47.5 mm width, so it reaches Y = 43.75 (centre (81.75, 20), radius 23.75); 3.5 mm ±0.2 high, which leaves 0.5 mm nominal (−0.2 to 1.2) under a board on 4 mm standoffs
- `controller-board-function-forms.md`: Its node then stands at the leakage times 52.7 Ω, far below the confirm's threshold at any snubber capacitance a board would fit: a 0.1 µF snubber passes 7.9 mA, a node voltage of 0.42 V, and the confirm's branch then carries 0.42 V / 120 kΩ = 3.5 µA, against (216 − about 1.2) V / 120 kΩ = 1.8 mA rms at the bottom of the span with mains present, a ratio over five hundred: leakage does not read as mains.
- `../../firmware/params/thermoblock-variant.params`: brew.thermal_mass_j_per_k = 320.0 brew.heater_power_w = 1600.0 brew.loss_w_per_k = 1.2 brew.outlet_held_volume_ml = 4.0 brew.outlet_conduction_time_constant_s = 20.0
- `../../firmware/params/thermoblock.params`: Both effects are spelled out in thermoblock.md. brew.loss_w_per_k = 1.2 ~ 0.6 @estimated From the casting's exposed area under still-air convection, with no allowance for conduction into the chassis.

### Disagreements and anchor faults corrected by this reading

- Gauge driver reset "1 ms" (change record) is "a millisecond", anchored to `connector-pinouts.md`.
- "Two elements share the one cathode" anchored to the connector record.
- The "two-wire link" counts were taken off a corrected claim of the reference machine; they are bare words, listed above.
- Zero-cross row: 50 Hz moved off the not-kept dimmer's acceptance test to `reference-machine.md` § Supply (rendered text unchanged).

### Anchors and coincidences changed against origin/main (merge base f1f54afd)

Removed:

- 1 x anchor `file | controller-board-division.md | What the division is weighed against | 1.2`: | Intrusion 1, on the floor | Corner at (58, 0); 47.5 mm along X; 20 mm of straight edge along Y, then a half circle of the 47.5 mm width, so it reaches Y = 43.75 (centre (81.75, 20), radius 23.75); 3.5 mm ±0.2 high, which leaves 0.5 mm nominal (−0.2 to 1.2) under a board on 4 mm standoffs | `reference-machine.md` § Intrusions into the cavity (item `A3.1`; measured) |
- 1 x anchor `file | controller-design/heater-drive-and-supply-timing.md | The cancellation argument: no, not for phase | 50 Hz`: Z-C is believed full-wave (an edge every half-cycle) by inference from the vendor library; the acceptance test on arrival is about 100 edges/s on a 50 Hz supply, not 50.
- 1 x anchor `file | controller-board-function-forms.md | The heater switch's leakage against the mains-presence confirm | 1.2`: Its node then stands at the leakage times 52.7 Ω, far below the confirm's threshold at any snubber capacitance a board would fit: a 0.1 µF snubber passes 7.9 mA, a node voltage of 0.42 V, and the confirm's branch then carries 0.42 V / 120 kΩ = 3.5 µA, against (216 − about 1.2) V / 120 kΩ = 1.8 mA rms at the bottom of the span with mains present, a ratio over five hundred: leakage does not read as mains.
- 1 x anchor `file | controller-design/_carry-forward/reconciliation.md | 1. controller-io.md | 1 ms`: | controller-io.md | Actuation: gauge driver reset (`RST`) | a+b | Marked in part. Carried to root as a new row (the root had none; connector-pinouts says so): active low, shared, resets phase counter not needle position, hold low while supply rises and release about 1 ms after, external pull-down, homing at power-on, steps-per-sweep.
- 1 x anchor `machine | Already fitted | Two`: The circuit diagram draws a sixth function, `WATER`, with two more elements; that indicator is real but is **not on this board** — it is on the gauge assembly, listed separately below.
- 2 x anchor `machine | Already fitted | two`: This corrects a claim previously made here, that the buttons, indicator elements and gauge steppers all sat on `U8`'s own board which reached `U3`'s board over two wires.

Added:

- 2 x coincidence marker `1.2` (derived)
- 1 x anchor `machine | Supply | 50 Hz`: Mains frequency | 50 Hz nominal
- 1 x anchor `file | connector-pinouts.md | What the driver's control lines ask for | millisecond`: The datasheet asks that it be held low while `VDD` rises and released about a millisecond after the supply settles, which a replacement owes at power-on.
- 1 x anchor `file | connector-pinouts.md | Gauge and water-indicator board — 9-way harness | Two`: **The two `WATER` elements share a cathode.**

### Every anchor read

167 markers in 56 groups read; 2 entries not clean.

- "two step clocks, two direction lines": from the two-gauges sentence of *Already fitted* to a sentence added to `connector-pinouts.md` § What the driver's control lines ask for.
- "2.5" V closed key: from the sentence resting on the superseded main-board pull-up reading to a sentence added to § Main-board sheet 3-3.

The counts and the *changed against origin/main* list of this section predate these changes and are read with this paragraph.

## controller-io-bom.csv

Counts: anchors (quote markers) 161; coincidence markers 1 on 1 distinct figures, naming 7 sentences; bare integers and number words outside a marker 23, of which 22 restate a source (listed below) and 1 restate none (the document's own tallies and arithmetic, ordinary counting words, datasheet readings no prose source states, package pin numbers, identifiers). Line numbers are the template's.

### Bare integers and number words that restate a source

- L5 "1", L6 "1", L7 "2": **agrees**. `controller-io.md`: …erature probes (in-stream) | Anticipated, not fitted, not selected and not placed (`DEC-IN-STREAM-PROBES-ANTICIPATED`): two PT1000 probes, one in the delivered brew water at the brew outlet and one in the steam at the steam outlet, each read by an RTD-to-di…
- L5 "3": **agrees**. `controller-io.md`: Cost to the controller: no conversion input, and about five digital pins (three shared bus lines and two chip selects).
- L9 "two", L9 "1": **agrees**. `controller-io.md`: A tap on the cold feed side was considered and rejected: it adds an unmeasured, flow-dependent two-phase drop and cannot give the in-block pressure that a comparison with the block's saturation temperature needs
- L13 "3", L16 "3", L17 "3": **agrees**. `connector-pinouts.md`: It passes to the replaced side with the board, and a replacement provides the level channel at that position (`DEC-DEVICE-RETENTION-BOUNDARY`, version 3).
- L14 "1", L14 "2", L14 "3": **agrees**. `controller-io.md`: A closer reading retires it: the meter reaches the board on a three-pin connector (`CZ1`: pin 1 `VCC5`, pin 2 ground, pin 3 signal), its signal line is held up by a 2 kΩ resistor to the 5 V rail, and it lands on a general-purpose port pin, the three analogue inputs being occupied by the thermistors.
- L19 "two": **agrees**. `controller-io.md`: …d element draws 5.38 A at 253 V, the declared span's top and the worst case (1126 W and about 4.9 A at 230 V nominal) — the larger of the two, and a lower bound on the true resistance because a parallel path could not be removed (`reference-machine.md` § Heating and load) — so th…
- L27 "TWO": **agrees (count of what the source lists) (`TWO` is a key name)**. `controller-io.md`: 8 elements across 5 functions on the panel board (`PWR` ×1, `MAN` ×2, `ONE` ×1, `TWO` ×2, `PRG` ×2).
- L28 "7", L30 "7": **agrees**. `controller-io.md`: **One** gate covers the button panel and the gauge assembly's low-water indicator, the rail reaching the latter on the gauge harness's contact 7 — a second connector pin, not a second controller pin.
- L29 "1", L29 "2": **agrees**. `reference-machine.md`: Its two terminals are on the panel harness at pins 1 and 2 (`connector-pinouts.md`).
- L29 "1": **agrees**. `connector-pinouts.md`: **The buzzer's terminal order, previously unestablished, is now read:** pin 1 is on the transistor side and pin 2 on the ground-return side.
- L30 "6": **agrees**. `controller-io.md`: The cathode line was measured at 150 Ω from contact 6 to the main board's `R46` pad and about 0 Ω to its `R36` pad; what the 150 Ω is, is pending (`connector-pinouts.md` § Gauge and water-indicator board)
- L31 "2", L31 "two": **agrees**. `controller-io.md`: …bly is not, carrying the stepper driver and the low-water indicator. A third future was once costed here — speaking the two-wire link between the OEM parts for two pins and keeping the panel board — and it does not exist: `DEC-U8-BOARD-RETENTION-UNVERIFIED` records that both microcontrol…

### Coincidences judged

**4 A**, document line(s) 20. Verdict: The figure is the OEM Z0409NF triac's rating; the sentences give module, supply and dimmer-triac ratings. Coincidence.

- `controller-board-design-constraints.md`: 4 A and 400 V AC for the module (vendor's page).
- `controller-board-division.md`: 52.4 × 27.2 × 24 mm, 4 A rated; the sheet's chart for the 5 V model holds 100 % to 45 °C and 50 % at 70 °C (P1), so 90 % at 50 °C by the straight line between; 79 % efficient typically
- `controller-board-function-forms.md`: Proving candidate: Mean Well IRM-20-5 (S1), 5 V 4 A
- `controller-design/_carry-forward/reconciliation.md`: Selected-part table, Coffee pump row (RBdimmer, MOC3021 random-phase, BT136S 4 A vs 0.46 A, DIM active-high and 10 k pull-down, Z-C unknown, BT136 live tab, no isolation figure on vendor page)
- `controller-design/decisions.md`: Pumps are two RBdimmer 4A Standard (Z-C/DIM) modules, one shared Z-C on PA10, DIM on PA9 (coffee) and PD8 (steam), 10k DIM pull-downs, a 1-2 A slow-blow branch fuse
- `controller-design/heater-drive-and-supply-timing.md`: Two RBdimmer 4A Standard (Z-C/DIM) modules, one shared Z-C on PA10, DIM on PA9 (coffee) and PD8 (steam), 10k DIM pull-downs, 1-2 A slow-blow branch fuse per module
- `controller-design/mains-inlet-protection.md`: Downstream branch protection that the T10A does not provide: a 1-2 A slow-blow fuse in each pump dimmer's AC-L in feed (protects the 4 A triac and the thin pump leads), and a single shared TR5 slow-blow (e.g. T500mA) on the valves' common switched-active feed, and a T2A slow-blow in the live feed to the 5 V supply (below; recommended, not required). The trunk conductor from the entry fuse onward is at least 1.5 mm² and rated well above 10 A (see `wiring-and-connectors.csv`).

### Disagreements and anchor faults corrected by this reading

- O1: bought-SSR alternative replaced by the designed wall-board switch; MOC3083M replaced by the surface-mount MOC3083SVM (amendment of 2026-11-19); BTA16-800BWRG anchored to a sentence naming the triac.
- P2: the brew-path transducer was shown on a second I²C bus; the enumeration gives an analogue 0.5 V to 4.5 V input, J524 pin 4 on PA6.
- Second data-ready count moved off a change record.
- T-A1 OEM filter capacitor: it was declared a coincidence although the connector record states the same capacitor as its marking "104". `connector-pinouts.md` now reads "a 104 (100 nF) capacitor to ground" and the figure is anchored there; rendered "100nF" is now "100 nF".

### Anchors and coincidences changed against origin/main (merge base f1f54afd)

Removed:

- 1 x anchor `file | connector-pinouts.md | What the driver's control lines ask for | 100`: The datasheet also asks for an external pull-down on `RST` to hold it low through start-up, and for 100 nF decoupling with 22 µF against latch-up — board-level parts a replacement owes if it re-supplies this assembly, not just firmware ordering.
- 1 x anchor `row | Brew-outlet and steam-outlet | Status | 2`: Cost to the controller: no conversion input, and about five digital pins (three shared bus lines and two chip selects).
- 1 x anchor `row | Steam thermoblock element switching | Signal | 5.38`: Load: the measured 47.0 Ω cold element draws 5.38 A at 253 V, the declared span's top and the worst case (1126 W and about 4.9 A at 230 V nominal) — the larger of the two, and a lower bound on the true resistance because a parallel path could not be removed (`reference-machine.md` § Heating and load) — so this is the load that sizes the switching part for both channels.
- 1 x anchor `row | Steam thermoblock element switching | Signal | 253`: Load: the measured 47.0 Ω cold element draws 5.38 A at 253 V, the declared span's top and the worst case (1126 W and about 4.9 A at 230 V nominal) — the larger of the two, and a lower bound on the true resistance because a parallel path could not be removed (`reference-machine.md` § Heating and load) — so this is the load that sizes the switching part for both channels.
- 1 x anchor `file | controller-design/_carry-forward/controller-io.md | controller-io-bom.csv | 25 A`: | O1, O2 heaters | UPDATED | EARU SSR-40DA via ULN2003A (D2); measured element figures kept; "prefer a zero-crossing optotriac or a 25 A SSR" recommendation dropped as superseded |
- 1 x anchor `file | controller-board-design-constraints.md | Two-way and three-way valve switching | 4 A`: The random-phase opto-triac, 4 A triac and snubberless triac candidates of § Coffee and steam pump switching, the same parts read the same day
- 1 x anchor `row | Gauge driver reset | Signal | 1`: The datasheet asks that it be held low while the supply rises and released about 1 ms after the supply settles, and for an external pull-down to hold the line low through start-up — a part on the board, not just firmware ordering.
- 1 x anchor `machine | Already fitted | two`: This corrects a claim previously made here, that the buttons, indicator elements and gauge steppers all sat on `U8`'s own board which reached `U3`'s board over two wires.

Added:

- 1 x anchor `file | connector-pinouts.md | Main-board sheet 3-3 read from the page images (2026-10-12) | 100 nF`: **Thermistors.** `RT1` to `RT3` are 100 kΩ, each with a 10 kΩ 1% resistor (`R54` to `R56`) up to `MVCC` and a 104 (100 nF) capacitor to ground.
- 1 x anchor `row | Brew-outlet and steam-outlet | Status | 2`: Anticipated, not fitted, not selected and not placed (`DEC-IN-STREAM-PROBES-ANTICIPATED`): two PT1000 probes, one in the delivered brew water at the brew outlet and one in the steam at the steam outlet, each read by an RTD-to-digital converter of the MAX31865 class on a shared serial bus with its own chip select, the converter's front end able to take a 2-wire or 3-wire probe per channel so the probe bought decides.
- 1 x anchor `row | Brew-path pressure sensor | Signal kind | 0.5 V`: Analogue, 0.5 V to 4.5 V transducer output
- 1 x anchor `row | Brew-path pressure sensor | Signal kind | 4.5 V`: Analogue, 0.5 V to 4.5 V transducer output
- 1 x anchor `row | Brew-path pressure sensor | Header and controller pins | J524`: J524 pin 4 on PA6
- 1 x anchor `row | Brew-path pressure sensor | Header and controller pins | 4`: J524 pin 4 on PA6
- 1 x anchor `row | Brew-path pressure sensor | Header and controller pins | PA6`: J524 pin 4 on PA6
- 1 x anchor `file | controller-board-function-forms.md | Coffee element switching and steam element switching | wall board`: **Designed**, on one small all-through-hole **wall board** for the two heaters only (§ Parts off the boards).
- 1 x anchor `file | controller-board-function-forms.md | Availability and price | MOC3083SVM`: *Amended 2026-11-19:* the opto-triacs are now the surface-mount onsemi MOC3083SVM (C899868, the V option; first the plain MOC3083SR2M, C111561), pins 4 and 6 swapped, hand-fitted (fitted by the assembler since the owner's decision of 2026-11-23), and the data in this paragraph is the DIP form, kept for history.
- 1 x anchor `file | controller-board-function-forms.md | The heater switch against the carried-forward properties | BTA16-800BWRG`: *Amended 2026-11-18:* the fitted triac is the BTA16-800BWRG: VDRM/VRRM 800 V, 800 / 358 = 2.2 times the peak
- 1 x anchor `file | controller-board-function-forms.md | Coffee element switching and steam element switching | relay`: The earlier design's bought solid-state relay is **not kept**, and no relay is bought.
- 1 x coincidence marker `4 A` (datasheet)
- 1 x anchor `row | Gauge driver reset | Signal | millisecond`: The datasheet asks that it be held low while the supply rises and released about a millisecond after the supply settles, and for an external pull-down to hold the line low through start-up — a part on the board, not just firmware ordering.

### Every anchor read

161 markers in 61 groups read; 4 entries not clean.

- D3 "Y 17.5 mm": the cell now says it is the lower lead's position, as the sentence does.
- T-B3 "two pins if wired": reworded to "a pin for each converter if wired"; the marker is dropped.
- D7 steam "120" and "1": from the coffee element's row to the steam element mains-presence row.
- O4 "0.5" floor: from the coffee-pump-only sentence to the § Pumps: running current sizing sentence, which states it for both pumps.

160 markers now.

The counts and the *changed against origin/main* list of this section predate these changes and are read with this paragraph.

## control-board-electrical-requirements.csv

Counts: anchors (quote markers) 136; coincidence markers 4 on 4 distinct figures, naming 16 sentences; bare integers and number words outside a marker 14, of which 12 restate a source (listed below) and 2 restate none (the document's own tallies and arithmetic, ordinary counting words, datasheet readings no prose source states, package pin numbers, identifiers). Line numbers are the template's.

### Bare integers and number words that restate a source

- L3 "TWO": **agrees (count of what the source lists) (`TWO` is a key name)**. `controller-io.md`: 8 elements across 5 functions on the panel board (`PWR` ×1, `MAN` ×2, `ONE` ×1, `TWO` ×2, `PRG` ×2).
- L7 "1", L7 "1": **agrees (count of what the source lists); the single-converter alternative (one bus, one chip select) is the view's own**. `controller-io.md`: …erature probes (in-stream) | Anticipated, not fitted, not selected and not placed (`DEC-IN-STREAM-PROBES-ANTICIPATED`): two PT1000 probes, one in the delivered brew water at the brew outlet and one in the steam at the steam outlet, each read by an RTD-to-di…
- L8 "1": **agrees**. `controller-io.md`: I²C bus as the baseline, UART possible on the same two signal lines; the analogue fallback is the board's separate spare analogue input, one conversion input
- L13 "two", L13 "three": **agrees**. `controller-design/hydraulic-lines.md`: Three-way solenoid valve, JLT `3T0618W`: de-energised connects the block outlet to the group (brew), energised diverts to the hot water outlet; never closed. [PL][OWN] Coil voltage, power and port thread not established (sibling JLT listing: G1/8 [WEB]).
- L13 "Two", L13 "three": **agrees**. `connector-pinouts.md`: … rows: terminal 4 "Steam thermoblock element switching", terminal 5 "Coffee thermoblock element switching", terminal 6 "Two-way solenoid valve, on the coffee thermoblock (`2T0607W`)", terminal 7 "Coffee pump", terminal 8 "Steam pump", terminal 9 "Three-way diverter solenoid valve, near th…
- L15 "2": **agrees**. `controller-io.md`: A separate display board reached over a serial link, which spends two pins (the serial interface) and pushes the panel's own cost onto a second part instead of the controller.
- L16 "7": **agrees**. `controller-io.md`: **One** gate covers the button panel and the gauge assembly's low-water indicator, the rail reaching the latter on the gauge harness's contact 7 — a second connector pin, not a second controller pin.
- L18 "three" (E16, "all three analogue headers"): **agrees**. `controller-board-design-constraints.md` § Rail budgets: 0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current.
- L18 "twice" (E16, "guide of twice the load"): **agrees**. `controller-board-division.md` § the supply budget: the check fails if the chosen module has under 2.0 times; `circuit-proof.md` § Rail budget calls it a guide and not a requirement.

### Coincidences judged

**3.0-3.6V**, document line(s) 7. Verdict: The figure is the RTD converter class's supply; the sentences give a vendor module's trigger range, controller I/O supply range and a settling bound. Coincidence.

- `controller-board-design-constraints.md`: The working design's trigger range of 3.0–5.0 V and its "active-low typical" are stated on neither vendor page read
- `controller-board-design-constraints.md`: Low level at most 0.3 VDD and high level at least 0.7 VDD, for every I/O except BOOT0, at 1.62–3.6 V.
- `converter-resolution-and-settling.md`: The capacitor may have been left anywhere in the supply by any earlier conversion, so at the highest supply, 3.6 V, the pin is disturbed by at most

**0.1%**, document line(s) 7. Verdict: The figure is the RTD reference resistor's tolerance; the sentences give an NTC divider resistor, a clamp's temperature coefficient and the superseded divider recommendation. Coincidence.

- `controller-board-design-constraints.md`: Divider resistor, 0.1 %.
- `controller-board-division.md`: The Littelfuse SMCJ series sheet (revised 11/20/15) gives a stand-off VR of 400 V, a breakdown VBR of 447 to 494 V at 1 mA, a clamping voltage VC of 648 V at 2.3 A, a leakage of 1 uA at the stand-off, 1500 W at 10/1000 us and a breakdown temperature coefficient of 0.1 percent per °C typical.
- `controller-design/_carry-forward/temperature-sensing-front-end.md`: Earlier recommendation of 0.1% divider resistors (replaced by TCR specification).
- `controller-design/temperature-sensing-front-end.md`: This supersedes the earlier recommendation of 0.1% parts.

**2.6**, document line(s) 7. Verdict: The figure is the lead-error comparison for PT100; the sentences give a block pressure at 140 C and a thermal resistance. Coincidence.

- `reference-machine.md`: With the knob shut and liquid left in the block, block pressure is the saturation pressure at the casting temperature, about 1.3 bar gauge at 125 C, 2.6 at 140 C, 3.8 at 150 C, 5.2 at 160 C and 14.5 at 200 C.
- `controller-board-division.md`: The record's own equations are used unchanged, T_j = T_a + P × (R_wall + R_bracket + R_film + R_c) + P_steam × (0.50 + 2.1) with P_steam = 0.5325 × P for the pair, and T_j = T_a + 4.84 × (R_path + R_c + 2.6) for the steam triac alone (the coffee triac off, so the wall carries 4.84 W).

**4 A**, document line(s) 11. Verdict: The figure is the OEM Z0409NF triac's rating; the sentences give module, supply and dimmer-triac ratings. Coincidence.

- `controller-board-design-constraints.md`: 4 A and 400 V AC for the module (vendor's page).
- `controller-board-division.md`: 52.4 × 27.2 × 24 mm, 4 A rated; the sheet's chart for the 5 V model holds 100 % to 45 °C and 50 % at 70 °C (P1), so 90 % at 50 °C by the straight line between; 79 % efficient typically
- `controller-board-function-forms.md`: Proving candidate: Mean Well IRM-20-5 (S1), 5 V 4 A
- `controller-design/_carry-forward/reconciliation.md`: Selected-part table, Coffee pump row (RBdimmer, MOC3021 random-phase, BT136S 4 A vs 0.46 A, DIM active-high and 10 k pull-down, Z-C unknown, BT136 live tab, no isolation figure on vendor page)
- `controller-design/decisions.md`: Pumps are two RBdimmer 4A Standard (Z-C/DIM) modules, one shared Z-C on PA10, DIM on PA9 (coffee) and PD8 (steam), 10k DIM pull-downs, a 1-2 A slow-blow branch fuse
- `controller-design/heater-drive-and-supply-timing.md`: Two RBdimmer 4A Standard (Z-C/DIM) modules, one shared Z-C on PA10, DIM on PA9 (coffee) and PD8 (steam), 10k DIM pull-downs, 1-2 A slow-blow branch fuse per module
- `controller-design/mains-inlet-protection.md`: Downstream branch protection that the T10A does not provide: a 1-2 A slow-blow fuse in each pump dimmer's AC-L in feed (protects the 4 A triac and the thin pump leads), and a single shared TR5 slow-blow (e.g. T500mA) on the valves' common switched-active feed, and a T2A slow-blow in the live feed to the 5 V supply (below; recommended, not required). The trunk conductor from the entry fuse onward is at least 1.5 mm² and rated well above 10 A (see `wiring-and-connectors.csv`).

### Disagreements and anchor faults corrected by this reading

- E16: the stale supply budget replaced by the as-built one: 1.070 A against 2.0 A (the IRM-20-5's 4 A at 50 % at 70 °C), ratio 1.87, under the two-times guide that `circuit-proof.md` § Rail budget calls a guide and not a requirement; controller at 200 MHz (240 mA) because 480 MHz has no stable junction temperature at 70 °C air; +3V3 0.293 A against 0.450 A, the 0.533 A header-feed case open; the J522 display's 3 mA allowance (declared an assumption: its source `bring-up/C.yaml` is not prose) and real draw open. Anchored to the constraints row *Rail budget, every rail*. The division record's 939 mA and 2.13 times (and the function forms' 2.3 times against 0.86 A) are the pre-schematic budget on other bases; no one-line correction settles it, so neither is edited.
- E2 and E16: the 10-15 mA per element, the 72 mA and the 60 mA allowances withdrawn; the sums are stated as bounds, not measurements, to be re-checked against the supply margin when the element current is read.
- E5: "0.1 % divider with ~100 nF" was the earlier design; as built 10 k 1 % and 47 nF.
- E7 and P2: brew-path transducer analogue on J524 pin 4 / PA6; E7 states the J524 5 V supply with the signal judged up to 5.5 V in the fault bound.
- E10: bought-SSR alternative and MOC3063-class sizing replaced by the designed wall-board switch; MOC3083SVM; 0.5 power-factor floor anchored to the connector record.
- Gauge driver supply range (5-5.5 V in the sheet): it restated the connector record, so both ends are anchored to that record's sentence instead of standing as a coincidence.

### Anchors and coincidences changed against origin/main (merge base f1f54afd)

Removed:

- 1 x anchor `file | controller-design/_carry-forward/controller-io.md | controller-io.md | 10`: Series resistors 330 / 300 Ω; sink current now estimated at about 8 mA (was 10-15 mA in the CSV, "not established" in the md); pin-sink check
- 2 x anchor `file | controller-design/_carry-forward/controller-io.md | controller-io.md | 15 mA`: Series resistors 330 / 300 Ω; sink current now estimated at about 8 mA (was 10-15 mA in the CSV, "not established" in the md); pin-sink check
- 1 x anchor `file | controller-board-design-constraints.md | Coffee, steam and wand temperature sensing | 10`: Searched "10kΩ 0.1% 0603": no Basic or Preferred part among the 0.1 % results
- 1 x anchor `file | controller-board-design-constraints.md | Coffee, steam and wand temperature sensing | 0.1%`: Divider resistor, 0.1 %. Searched "10kΩ 0.1% 0603": no Basic or Preferred part among the 0.1 % results
- 1 x anchor `file | controller-board-design-constraints.md | Coffee and steam pump switching | 100nF`: Whether a snubber is fitted is weighed against the same row's outcome, that a pump does not stay energised once its drive is off, since a snubber is a path around the off triac. Searched "RC snubber" (no result), "104K275VAC" (no result), "X2 capacitor 100nF", "MKP X2", "safety capacitor X2 100nF": no Basic or Preferred X2 part in the results
- 2 x anchor `row | Brew-outlet and steam-outlet | Status | two`: Cost to the controller: no conversion input, and about five digital pins (three shared bus lines and two chip selects).
- 1 x anchor `file | controller-design/_carry-forward/reconciliation.md | controller-io-bom.csv | 2`: | T-B3 (was T-B4) | Ref, Option, Pins, Qty, Items | DRDY lines: two converters, so two pins |
- 1 x anchor `file | controller-board-design-constraints.md | Coffee, steam and wand temperature sensing | 0.1%`: Searched "10kΩ 0.1% 0603": no Basic or Preferred part among the 0.1 % results
- 1 x anchor `row | Steam thermoblock element switching | Signal | 5.38`: Load: the measured 47.0 Ω cold element draws 5.38 A at 253 V, the declared span's top and the worst case (1126 W and about 4.9 A at 230 V nominal) — the larger of the two, and a lower bound on the true resistance because a parallel path could not be removed (`reference-machine.md` § Heating and load) — so this is the load that sizes the switching part for both channels.
- 1 x anchor `file | controller-board-design-constraints.md | Enclosure air temperature | 4 A`: The record of forms' proving candidate for the logic supply, the Mean Well IRM-20-5, carries 2 A of its 4 A at 70 °C on the same chart reading (`controller-board-function-forms.md` § Low-voltage supply (the logic supply)). The derating analysis grades every part chosen for any function against this figure, the earlier design's mains inlet filter, not fitted, is no longer among them.
- 1 x anchor `file | controller-board-design-constraints.md | Pump drive modules and their shared zero-cross output | 0.5`: Nothing in the earlier design removed pump power on that failure: each module's 1–2 A slow-blow branch fuse sits well above the pump's current, 0.19 A (steam) and 0.46 A (coffee) at 253 V, the sizing values under an assumed 0.5 power-factor floor (`connector-pinouts.md` § Pumps: running current), which a shorted triac passes unchanged, and the master relay and watchdog were deferred.
- 1 x anchor `row | Two-way solenoid | Signal | 12`: The OEM switching device is a mechanical relay (Hongfa `HF32FA/012HSL`, 12 V DC coil); the coil class is a property of the valve and survives that board's replacement, the relay is only evidence of what the board did.
- 1 x anchor `file | controller-design/_carry-forward/controller-io.md | control-board-electrical-requirements.csv | 10 W`: | E16 logic power supply | UPDATED | Mean Well IRM-10-5 and its 5 V budget replace the old at-least-10 W budget; the old per-load watt figures and the "12 V if relay coils retained" line are dropped |
- 1 x anchor `machine | Already fitted | eight`: The **button and indicator panel** is passive: ten switches in five parallel pairs, eight indicator elements, the buzzer, and no active parts, reached by a nine-way harness.
- 1 x anchor `machine | Already fitted | two`: The circuit diagram draws a sixth function, `WATER`, with two more elements; that indicator is real but is **not on this board** — it is on the gauge assembly, listed separately below.
- 1 x anchor `file | controller-design/_carry-forward/controller-io.md | controller-io.md | 10`: | Actuation: panel LED indicators | UPDATED | Series resistors 330 / 300 Ω; sink current now estimated at about 8 mA (was 10-15 mA in the CSV, "not established" in the md); pin-sink check |
- 1 x anchor `file | controller-design/mains-inlet-protection.md | 5 V supply: Mean Well IRM-10-5 (chosen) | 76 mA`: The 75 mA gauge-board figure matches the VID6608 datasheet's 76 mA typical (the BOM current column has no gauge-board row, so this mapping is inferred); the datasheet maximum is 200 mA, and it does not say whether the figures are per driver channel or per device.
- 1 x anchor `file | controller-design/mains-inlet-protection.md | 5 V supply: Mean Well IRM-10-5 (chosen) | 200 mA`: The 75 mA gauge-board figure matches the VID6608 datasheet's 76 mA typical (the BOM current column has no gauge-board row, so this mapping is inferred); the datasheet maximum is 200 mA, and it does not say whether the figures are per driver channel or per device.
- 1 x anchor `file | connector-pinouts.md | What the driver's control lines ask for | 5`: The datasheet's **7.2 kHz** (600°/s) ceiling is a property of the movements rather than the driver, and it is quoted there against the `VID29` motors the part is sold to drive — **that `MOT1` and `MOT2` are `VID29` movements is not established**, so treat 7.2 kHz as the companion motors' figure and not yet as this machine's. The same caveat carries the load characteristics: at the `VID29` family's ~280 Ω coil and a 5 V rail, phase current lands near 18 mA, which the driver's ±35 mA absolute maximum independently bounds.
- 1 x anchor `file | connector-pinouts.md | Gauge driver: input thresholds | 5.5 V`: **The constraint is the datasheet's figure: `VIH` at least 3.15 V and `VIL` at most 1.35 V**, absolute across a `VDD` of 4.5–5.5 V, on all five control lines (`RST`, `FA`, `DIRA`, `FB`, `DIRB`) (published unverified, read at source: *VID6608* datasheet, Hong Kong VID Company, revision 1, 2022, as § The gauge driver's control lines above sets out in full).
- 1 x coincidence marker `0.5 W` (assumption)
- 1 x coincidence marker `0.1 W` (assumption)

Added:

- 2 x anchor `row | Operator-panel LED | Update rate | pending`: Forward voltage and current per element are pending (not yet read; it is read when the board carrying the device is designed, and does not block the division of the circuitry into boards) — the schematic gives the series resistors without a rail this reading could pin them against
- 1 x anchor `file | converter-resolution-and-settling.md | Front ends and their worst source | 10 kohm`: | PC0 | ntc_cof (NTC_COF, ADC_CHANNEL_10) | R501, R502, C501 | 10 kohm / sensor / 1 kohm, 47 nF | 11.159 | 10.145 | 35.95 to 59.45 |
- 1 x anchor `file | controller-board-design-constraints.md | Coffee, steam and wand temperature sensing | 1 %`: Divider resistor, 1 % (as a baseline). Searched by part number
- 1 x anchor `file | converter-resolution-and-settling.md | Front ends and their worst source | 47 nF`: | PC0 | ntc_cof (NTC_COF, ADC_CHANNEL_10) | R501, R502, C501 | 10 kohm / sensor / 1 kohm, 47 nF | 11.159 | 10.145 | 35.95 to 59.45 |
- 2 x anchor `row | Brew-outlet and steam-outlet | Status | two`: Anticipated, not fitted, not selected and not placed (`DEC-IN-STREAM-PROBES-ANTICIPATED`): two PT1000 probes, one in the delivered brew water at the brew outlet and one in the steam at the steam outlet, each read by an RTD-to-digital converter of the MAX31865 class on a shared serial bus with its own chip select, the converter's front end able to take a 2-wire or 3-wire probe per channel so the probe bought decides.
- 1 x anchor `row | Brew-outlet and steam-outlet | Status | 2`: Anticipated, not fitted, not selected and not placed (`DEC-IN-STREAM-PROBES-ANTICIPATED`): two PT1000 probes, one in the delivered brew water at the brew outlet and one in the steam at the steam outlet, each read by an RTD-to-digital converter of the MAX31865 class on a shared serial bus with its own chip select, the converter's front end able to take a 2-wire or 3-wire probe per channel so the probe bought decides.
- 1 x coincidence marker `0.1%` (datasheet)
- 1 x anchor `file | controller-board-design-constraints.md | Revisits of graded figures | 5.5 V`: A 5 V-referenced sensor line: 5.125 V in service, 93 % of VRWM (`circuit-verdicts.md` row D530); 5.25 V at the rail's top, 95 %; 5.5 V in the fault bound, 100 % (finding 7.55)
- 1 x anchor `row | Brew-path pressure sensor | Signal kind | 0.5 V`: Analogue, 0.5 V to 4.5 V transducer output
- 1 x anchor `row | Brew-path pressure sensor | Signal kind | 4.5 V`: Analogue, 0.5 V to 4.5 V transducer output
- 1 x anchor `row | Brew-path pressure sensor | Header and controller pins | J524`: J524 pin 4 on PA6
- 1 x anchor `row | Brew-path pressure sensor | Header and controller pins | 4`: J524 pin 4 on PA6
- 1 x anchor `row | Brew-path pressure sensor | Header and controller pins | PA6`: J524 pin 4 on PA6
- 1 x anchor `file | controller-board-function-forms.md | Coffee element switching and steam element switching | wall board`: **Designed**, on one small all-through-hole **wall board** for the two heaters only (§ Parts off the boards).
- 1 x anchor `file | controller-board-function-forms.md | Availability and price | MOC3083SVM`: *Amended 2026-11-19:* the opto-triacs are now the surface-mount onsemi MOC3083SVM (C899868, the V option; first the plain MOC3083SR2M, C111561), pins 4 and 6 swapped, hand-fitted (fitted by the assembler since the owner's decision of 2026-11-23), and the data in this paragraph is the DIP form, kept for history.
- 1 x anchor `file | controller-board-function-forms.md | The heater switch against the carried-forward properties | BTA16-800BWRG`: *Amended 2026-11-18:* the fitted triac is the BTA16-800BWRG: VDRM/VRRM 800 V, 800 / 358 = 2.2 times the peak
- 1 x anchor `file | controller-board-function-forms.md | Coffee element switching and steam element switching | relay`: The earlier design's bought solid-state relay is **not kept**, and no relay is bought.
- 1 x coincidence marker `4 A` (datasheet)
- 1 x anchor `file | connector-pinouts.md | Pumps: running current | 0.5`: **Estimate under an assumed 0.5 power-factor floor**, taking the nameplate power at 253 V as the criterion for it directs: current = nameplate power ÷ (253 V × 0.5).
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 1.070 A`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 2.0 A`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 4 A`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 50 %`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 2 x anchor `file | controller-board-design-constraints.md | Rail budgets | 70 °C`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 1.87`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 200 MHz`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 240 mA`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 480 MHz`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 0.293 A`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 0.450 A`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | 0.533 A`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.
- 1 x anchor `file | controller-board-design-constraints.md | Rail budgets | IRM-20-5`: **Ended** — summed over the parts the main board carries, from the datasheet maxima each sheet group states, with the controller at 200 MHz, lowest power scale and all peripherals (240 mA; the 480 MHz configuration has no stable junction temperature at 70 °C air and is an open item): **+3V3**, 0.293 A of loads against the regulator U302 (LT1963A-3.3) limit of 0.450 A at 70 °C air, a ratio of 1.54 (0.533 A if all three analogue headers' 3.3 V feeds were loaded to their positive-temperature-coefficient fuses' hold current, which exceeds the limit and is an open item); **+5V**, 1.070 A of loads against 2.0 A, the IRM-20-5's 4 A rating at the 50 % its derating curve gives at 70 °C air (read off the chart, approximate), a ratio of 1.87.

### Every anchor read

136 markers in 56 groups read; 3 entries not clean.

- E5 "1 %" divider: from a catalogue search row to the converter record's resistor tolerance sentence (§ Front ends and their worst source).
- E6 "poll instead to save 2 pins": reworded to "save its pin"; the marker is dropped.
- E12 "12 V coil rail": reworded to "a rail for their 12 V DC coils" of the OEM relays, the matter the sentence states.

135 markers now.

The counts and the *changed against origin/main* list of this section predate these changes and are read with this paragraph.

## Anchors that remain weak: none available

Test applied to each: is there a field of the controller part record (`controller-part.yaml` holds `part`, `lcsc`, `pins` only, so none for any of these), or a governing sentence in a prose source or parameter declaration that states the figure? Searched with the command under *Search commands*.

| Figure | Anchor lines (template) | Rests on | Why weak | Search result | What would replace it |
|---|---|---|---|---|---|
| 4.36 A, 4.89 A | component-specification.md L66, L67 | `controller-design/heater-drive-and-supply-timing.md` § Heater drive electrics | restates the component specification and cites it (circular), against the not-kept EARU SSR | `4\.36\|4\.89`: only that sentence and the change record `_carry-forward/heater-mains-wiring.md` (and reconciliation rows) | a current-at-nominal sentence in the connector record |
| 0.21 A, 0.096 A | component-specification.md L68, L69 | `_carry-forward/reconciliation.md` | change record | `0\.21 ?A\|0\.096`: reconciliation rows only | a real-power floor current in `connector-pinouts.md` § Pumps: running current |
| 13.74 USD | component-specification.md L400 | `_carry-forward/reconciliation.md` | change record; the document names it as the figure carried before (13.75 USD is the current one) | `13\.74`: that row only | a price-history line in `controller-board-cost-estimate.md` |
| 85-90 °C | controller-io.md L152 | `_carry-forward/reconciliation.md` | change record | `85 ?(-\|–\|to) ?90`: reconciliation rows and the enumeration itself | a sensitivity-peak sentence in `controller-design/temperature-sensing-front-end.md` |
| 4.4 A, 4.9 A | controller-io.md L188, L189 | `_carry-forward/reconciliation.md` | change record | `\b4\.4 ?A\b\|\b4\.9 ?A\b`: reconciliation rows and the enumeration itself | current at 230 V in `reference-machine.md` § Heating and load |
| 1.7 V | controller-io.md L200 | `_carry-forward/reconciliation.md` | change record | `\b1\.7 ?V\b`: that row and the enumeration itself | the bias arithmetic in `connector-pinouts.md` § Gauge and water-indicator board |
| 15 bar probe rating floor | controller-io.md L330 | `_carry-forward/reconciliation.md` | change record | `15 ?bar`: pump ratings, a transducer burst/proof figure, the compression gland (`temperature-sensing-front-end.md`, another part) and carry-forward rows; none rates the probe | a probe pressure rating in `controller-design/decisions.md` |

## Coincidences re-tested: same matter or another

The same test was applied to every coincidence. Moved to anchors because a part fact or governing sentence states the same matter: "1 Mbyte" (three markers), "14 mm" (LQFP100 body), "100nF" (OEM filter capacitor); the 480 MHz anchors moved to the new governing sentence. The remaining coincidences, each with no part-record field and no sentence stating the same matter:

| Figure | Same-matter search | Result |
|---|---|---|
| 2.3 A (120 V example current) | `\b2\.3 ?A\b` | surge clamp test current only |
| 0.8 mm (TFBGA100 ball pitch) | `\b0\.8 ?mm`, `TFBGA`, `ball pitch` | blades, leads, holes, margins; the constraints row gives the TFBGA-100 body (8 × 8), no pitch |
| 32-bit (timer and core width) | `32-bit` | parameter declarations' integer width only |
| 0.4 V (`VOL` at 8 mA sunk) | `\bVOL\b\|sink` | no sentence states `VOL`; the others are `VOH` or a transducer output |
| 8 mA (`VOL` test current, sunk) | as above | the nearest is the function forms' current a pin may SOURCE; no sentence states a sunk 8 mA. Related matter, another direction |
| 3.6 V (offset in the pin rating) | `(VDD\|lowest).{0,40}3\.6 ?V` | supply ranges only |
| 5.5 V (pin operating limit) | `(FT\|tolerant\|operating limit).{0,90}5\.5` and its reverse | no hit |
| 4 V (FT_a pin used by an analogue peripheral) | `FT_a\|analogue peripheral` | no hit; the division's 4 V is the limit with VDD absent, another condition (`pin-limits.yaml` holds 4.0 V but is a table, not a prose source) |
| 0.65 ms, 100 kbit/s (steam-path bus) | `0\.65 ?ms\|100 ?kbit\|100 ?kHz` | only the sentence withdrawing the brew-path bus's charge |
| 1.6 % (bus share of the step) | `\b1\.6 ?%` | a current-sensing error band only |
| 1.2 (half-cycles per step at 60 Hz) | `1\.2 (half\|fall\|cross)` | no hit |
| 3.0-3.6V (RTD converter class supply) | `MAX31865.{0,150}(3\.0\|3\.6)\|3\.0 ?(V )?(-\|–\|to) ?3\.6` | no hit |
| 0.1% (RTD reference resistor) | `4\.3 ?k\|Rref\|reference resistor` | the division names the reference resistor with no value or tolerance |
| 2.6 (PT100 lead error comparison) | `2\.6 ?(deg\|°)\|per ohm` | no hit |
| 4 A (OEM `Z0409NF` rating) | `Z0409` over the sources, and the enumeration | no prose source states the OEM triac's rating |

Limit noted: the specification's "each pin may sink or source 8 mA" is anchored to the function forms' sentence, which states the sourced direction; the sinking half rests on the datasheet section both cite.

## Search commands

Run from the worktree root. The file set is every Markdown file of `docs/sunbeam-em7000`, its `controller-design` and `_carry-forward` folders (the generated specification and enumeration and their history copies left out, the enumeration searched separately), the `.declaration` and `.params` files of `firmware/params/`, and the controller part record; `PATTERN` is the one named in the table row.

```sh
cd docs/sunbeam-em7000
python3 - 'PATTERN' <<'EOF'
import glob, os, re, sys
files = [f for f in glob.glob("*.md") + glob.glob("controller-design/*.md") + glob.glob("controller-design/_carry-forward/*.md")
         if os.path.basename(f) not in {"component-specification.md", "controller-io.md"}]
files += glob.glob("../../firmware/params/*.declaration") + glob.glob("../../firmware/params/*.params")
files += ["../../hardware/sunbeam-em7000/controller-part.yaml"]
for f in sorted(files):
    for i, line in enumerate(open(f), 1):
        for m in re.finditer(sys.argv[1], line):
            print(f"{f}:{i}: {line[max(0, m.start() - 140):m.end() + 140].strip()}")
EOF
grep -nE 'PATTERN' controller-io.md
```

## Currency of the anchored statements

Currency order for the supply budget and any as-built figure: `main-board/circuit-proof.md`, the sheets and `bring-up/*` rail loads, and the rows of `controller-board-design-constraints.md` marked Ended or dated after the division record, over `controller-board-division.md` (2026-10-25) and the `controller-design/` working folder.

Mechanical sweep, run at the final tree:

1. Extract: every `quote` marker of the four templates with its source file and section: 708 anchors on 213 distinct source sentences (the per-anchor changes above came after it and leave 705 markers; their new sentences were read as they were chosen or written).
2. Candidates: corpus of the machine folder's Markdown (generated documents, templates, `_carry-forward` and the controller-design copies aside) and `hardware/sunbeam-em7000/**` Markdown, `sheets/*.yaml`, `bring-up/*.yaml`. A sentence is a candidate when it holds amended, ended, supersed-, replaced, dropped, was, old, in place of, no longer, withdrawn, not kept or earlier, carries a date later than the anchor sentence's latest (any date when it has none), and shares a part number with it, or a figure with unit plus the same file and a common long word, or three common long words: 155 candidates against 40 anchor sentences.
3. Sections: every dated amendment, superseded or Ended note in a section an anchor draws on: 22 sections.
4. Parts: every part number and catalogue id visible in the templates searched in `hardware/sunbeam-em7000/**` and the `controller-board-*.md` records, newest value read against the sheets (run in round 4; this round added no part number).
5. Wording filters: anchors whose source is under `_carry-forward` (9) or whose sentence holds withdrawal wording: 116; a second filter (reject-, not chosen, history, previous, void, deleted, not fitted and the like) over the rest: 22.

The candidates and filter hits were read in the rounds that introduced each anchor; round 6's new anchors draw candidates only about the datasheet revision read for pin ratings and the C5271084 order swap (which the specification states), none superseding the figure. All 9 carry-forward anchors are in the weak table. Verdicts for the cells reworded or re-anchored: superseded and fixed as listed under each document; current: wall board and no bought relay, BTA16-800BWRG, brew-path rows, the two PT1000 probes and converters, 3.6 V settling supply, -40 °C, element current pending, 0.5 power-factor floor, Rail budgets row, converter record PC0 row and resistor tolerance sentence, constraints D530 rows, routed-pin sentences, the new § Controller sentence (480 MHz is capability; the operating point at 200 MHz is stated by the Rail budgets row). No later statement: the gauge reset "millisecond", the shared water cathode, 4.36 A and 4.89 A, and the heater timing figures of `controller-design/decisions.md` D4 (0.3 s, 0.5 s, 0.43 g/s, 26 ml/min, 60 s; the 60 s sentence also names the not-kept dimmer). OEM and earlier-design parts are named as such: MOC3021, Z0409NF, HF3FD/012HST, HF32FA/012HSL, PC817, 1N4007, 2N5401, 2T0607W, 3T0618W, EM70020/24/25, VID66-08, VID29, JYPC-4, LTV814, SR6000; candidate classes MAX31865, HX711, ADS1232, ADS124S06/S08, XDB401, BTA16-class; E12's "MOC3021 class" states random-phase capability, which the designed MOC3052 has.

Limits: a supersession written without any filter word, in a section no anchor draws on and sharing no part number, would escape.

## Pin sweep

Script (given whole below) `pins.py`, run from the worktree root (`python3 pins.py`, `--lines` for the per-line listing). Re-run at the final tree with the same results. It (1) checks each of the 82 I/O rows of controller-pin-table.md against the controller's entry in main-board/pin-limits.yaml (TT, and FT_a pins on an analogue net, 4 V; other FT 6 V): 0 disagreements; (2) checks the pin number and I/O structure of 67 cells of the specification's allocation and five-volt tables against the rows: 0 mismatches; (3) recomputes the pre-routing free set (76 digital port pins less the 50 the allocation table places): 18 rated, 8 not, and compares both listed sets: before the fix the rated list had PE10 and PE11 extra and the not-rated list missed them, after it both match; (4) lists the 325 pin mentions (85 distinct names) in the four templates with each pin's class and routed net. PC2 and PC3 are named as pins the package lacks and PC817 is a part; PA1 and PA2 in the purchase list's mains-presence rows are the OEM microcontroller's pins.

Reading of the listing: every tolerance-class statement agrees with the rows after the fix. Placed or free: 'free' statements that differ from the routed board (PA0, PA11, PA12, PA15, PB3, PC6, PC7, PC8, PC14, PC15 as unplaced or left free or otherwise used before routing; PA7 and PB0 placed there and unconnected on the board; PC14 and PC15 are the crystal in both) are pre-routing statements under the label; statements that say they are of the routed board agree with the rows (PB10, PB11, PD12, PD13, 8 of 16 conversion pins, 22 unconnected). Not checked by the script: sentences that name no pin.

Left as found: controller-design/_carry-forward/reconciliation.md (the timers, serial and 5 V-tolerance row) says '20 free FT pins' are in the specification; it is a dated change record and was not edited.

```python
"""Round 5 mechanical pin sweep. Run from the worktree root: python3 pins.py [--lines]"""
import glob, re, sys, yaml
sys.path.insert(0, "firmware/tools")
import generate_component_docs as g
B = "hardware/sunbeam-em7000/main-board"
rows = {}
for l in open(B + "/controller-pin-table.md"):
    c = [x.strip() for x in l.split("|")]
    if len(c) > 7 and c[1].isdigit() and re.fullmatch(r"P[A-K]\d+(_C)?", c[2]):
        rows[c[2]] = dict(num=c[1], net=c[3], cls=c[5].replace("ANA ", ""))
lim = {}
def walk(o):
    if isinstance(o, dict):
        if "pin" in o and "absolute_max_v" in o: lim.setdefault(str(o["pin"]), []).append(o["absolute_max_v"])
        for k, v in o.items(): walk(v)
        if o.get("lcsc") == "C114409" or "C114409" in str(o.get("lcsc_numbers", "")): lim["_ctl"] = o
    elif isinstance(o, list):
        for v in o: walk(v)
doc = yaml.safe_load(open(B + "/pin-limits.yaml"))
def find(o):
    if isinstance(o, dict):
        if "C114409" in [str(v) for v in o.values() if not isinstance(v, (dict, list))] or any(isinstance(v, list) and "C114409" in v for v in o.values()): return o
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = find(v)
            if r: return r
ctl = find(doc); lim = {}; walk(ctl)
bad = []
for p, r in rows.items():
    a = lim.get(r["num"], [None])[0]
    want = 4 if r["cls"].startswith("TT") or (r["cls"].endswith("a") and "_AN" in r["net"] or r["net"].startswith("NTC")) else 6
    if a is None or float(a) != want: bad.append((p, r["cls"], a))
print("rows", len(rows), "pin-limits compared", len(rows), "disagreeing", bad)
def tol(p): return r"TT" if rows[p]["cls"].startswith("TT") else "FT"
def expand(s):
    out = []
    s = re.sub(r"P([A-K])(\d+) to P\1(\d+)", lambda m: " ".join("P%s%d" % (m[1], i) for i in range(int(m[2]), int(m[3]) + 1)), s)
    return re.findall(r"\bP[A-K]\d+(?:_C)?\b", s)
T = sorted(glob.glob("docs/sunbeam-em7000/templates/*.tmpl"))
mentions = 0; allpins = set()
for t in T:
    for n, l in enumerate(open(t), 1):
        s = g.MARKER.sub(lambda m: m[1].split("|")[-2] if m[1].startswith("quote|") else "", l)
        ps = expand(s)
        if not ps: continue
        mentions += len(ps); allpins.update(ps)
        if "--lines" in sys.argv:
            print(t.split("/")[-1], n, " ".join("%s=%s/%s" % (p, rows[p]["cls"], "nc" if rows[p]["net"] == "no connect" else rows[p]["net"]) for p in ps if p in rows))
unknown = sorted(p for p in allpins if p not in rows)
print("mentions", mentions, "distinct", len(allpins), "unknown", unknown)
# tables are read from the generated document, whose cells hold no marker separators
spec = open("docs/sunbeam-em7000/component-specification.md").read().split("\n")
# allocation table: pin numbers and I/O structure per row
alloc = []; n_checked = 0; mism = []
on = False
for i, l in enumerate(spec, 1):
    if l.startswith("| Function | Pin (LQFP100 number)"): on = True; continue
    if on and not l.startswith("|"): on = False
    if not on: continue
    c = [x.strip() for x in l.strip().strip("|").split(" | ")]
    if len(c) < 4: continue
    pins = re.findall(r"(P[A-K]\d+) \((\d+)\)", c[1]); st = c[-1]
    m = re.fullmatch(r"(\S+) ×(\d+)", st)
    sts = [m[1]] * int(m[2]) if m else [x.strip() for x in st.split(",")]
    if len(sts) == 1: sts = sts * len(pins)
    for (p, num), s in zip(pins, sts):
        n_checked += 1; alloc.append(p)
        if rows[p]["num"] != num or rows[p]["cls"] != s or len(sts) != len(pins): mism.append((i, p, num, s, rows[p]["num"], rows[p]["cls"]))
# five-volt table
for i, l in enumerate(spec, 1):
    if l.startswith("| Pin | Why it can meet"): start = i
for l in spec[start+1:]:
    if not l.startswith("|"): break
    c = l.strip().strip("|").split(" | "); s = c[-1].split(" ")[0]
    for p in expand(c[0]):
        n_checked += 1
        if rows[p]["cls"] != s: mism.append(("5V table", p, s, rows[p]["cls"]))
print("pin number/structure cells checked", n_checked, "mismatches", mism)
digital = [p for p in rows if "_C" not in p and p not in ("PA13", "PA14", "PH0", "PH1")]
free = [p for p in digital if p not in alloc]
key = lambda p: (p[1], int(p[2:]))
ft = sorted([p for p in free if tol(p) == "FT"], key=key); tt = sorted([p for p in free if tol(p) == "TT"], key=key)
print("digital", len(digital), "allocated(pre-routing, excl board)", len([p for p in alloc if p in digital]), "free", len(free))
print("free FT", len(ft), ft); print("free TT", len(tt), tt)
for i, l in enumerate(spec, 1):
    for m in re.finditer(r"rating are free \(([^)]*)\)|rated for 5 V and [^(]*\(([^)]*)\)", l):
        lst = expand(m[1] or m[2]); want = ft if m[1] else tt
        print("line", i, "FT list" if m[1] else "not-rated list", "listed", len(lst), "extra", sorted(set(lst)-set(want)), "missing", sorted(set(want)-set(lst), key=key))
nc = [p for p in rows if rows[p]["net"] == "no connect"]
print("routed unconnected", len(nc), "FT port", sorted([p for p in nc if "_C" not in p and tol(p) == "FT"], key=key), "TT port", sorted([p for p in nc if "_C" not in p and tol(p) == "TT"], key=key))
print("pre-routing-free but placed on board", sorted([(p, rows[p]["net"]) for p in free if rows[p]["net"] != "no connect"]))
print("pre-routing-placed but not on board", sorted([p for p in alloc if rows[p]["net"] == "no connect"], key=key))
```
