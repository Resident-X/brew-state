# In-stream probe jumpers, series resistors and the corrections made with them: change record

Written for whoever runs the order's re-review of changes since the independently reviewed commit (`SOL-HW-CONTROLLER-BOARDS-ORDERED.C11`). It says what changed on the main board on 2026-12-24 and where each change stands; it does not run that re-review.

The change is the branch `req/SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS/one-board-change`, judged against `17380963`, the commit it branched from. It carries `SOL-HW-MAIN-BOARD-IN-STREAM-PROBE-TYPE-AND-WIRE-COUNT-SET-BY-JUMPERS` and `SOL-HW-MAIN-BOARD-TEMPERATURE-CONVERTER-SPI-BRANCHES-SERIES-DAMPED` in one board file. The finished board file has sha256 `9c8bd7985b2501d3e07a213cb3bad7b9b88f0b98b6594683de9fa923b456c759`. Positions are board millimetres, x right and y down.

**To re-review.** The schematic sheets E3 (probe converters), 102 (interlock), 30 (logic supply), 31 (controller), E4 (load cells), 50 and 52 (sensor inputs), 101 (mains entry) and 710 (valve drives, where the fuse F731 is now 0.5 A); the pump drives, whose sheet 700 is drawn as before but whose U701 and U711 have a changed footprint; the parts below; the mains copper; the opto-triac barrier, where U602, U701 and U711 changed; and the back print. The heater wall board's drawing and its interface to this board are unchanged.

## Parts

Read by comparing every footprint of the two board files.

| Part | Before | Now |
|---|---|---|
| R640, R645 | 4.02 kohm (C491130) | 4.22 kohm (C860418) |
| R643, R648 | 0 ohm, not fitted | 470 ohm (C860404), fitted |
| C640, C645 | 10 nF (C1589) | 100 nF (C14663) |
| R642, R647 | 0 ohm | removed |
| J621, J626 | none | 2-pin element headers (C492401) |
| J624, J629 | none | 3-pin FORCE2 headers (C2937625) |
| R651 to R654 | none | 10 Mohm (C7250) |
| R655, R656 | none | 68 ohm (C27592), in SCK and MOSI to the two converters |
| C674, C679 | none | 100 nF (C307331, C14663), at the load-cell amplifiers' 5 V pins |
| TP207 | none | ground test pad on the front |
| D502, D504, D506 | BAT54SW (C78606) | BAS70W-04 (C77309) |
| R202 | 100 kohm (C25803) | 10 nF (C1589), a capacitor |
| R402 | 1 kohm (C21190) | 220 ohm (C22962) |
| R527 | 100 ohm (C22775) | 220 ohm (C22962) |
| RV101 | 14D471K (C8852) | TMOV14RP300E (C1527424) |
| C302 | C165623 | C4747959 |
| F731 link | 0.4 A | 0.5 A, slow-blow, in the same holder |
| RT301, Y402, C416, C417 | not fitted | fitted |
| R542, R543, R544 | fitted | not fitted |
| JP303 | fitted | not fitted, left open |
| U701, U711 | | same part; pads 4, 5 and 6 narrowed |

## Nets

Every numbered pad's net was compared. On the parts present in both files, only these pads changed net:

| Pad | Before | Now |
|---|---|---|
| U620 and U621 pins 3 and 4 | `PTn_FORCEP` | `PTn_REFN` |
| U620 and U621 pin 11 | `SPI3_MOSI` | `RTD_MOSI` |
| U620 and U621 pin 12 | `SPI3_SCK` | `RTD_SCK` |
| R640 and R645 pad 2 | `PTn_FORCEP` | `PTn_REFN` |
| R643 and R648 pad 1 | `PTn_FORCE2` | `PTn_REFN` |
| R643 and R648 pad 2 | `PTn_FORCEP` | `PTn_REFX` |

`PTn` is `PT1` for U620 and `PT2` for U621. The six new nets are `RTD_SCK`, `RTD_MOSI`, `PT1_REFN`, `PT1_REFX`, `PT2_REFN` and `PT2_REFX`. Both items call for each of these, and no other pad's net changed.

## Places

| Part | Before (x, y, turn) | Now |
|---|---|---|
| U602 | (56.2, 24.398, 90) | (59.75, 24.398, 90) |
| U701 | (59.75, 31.446, 270) | (59.75, 32.546, 270) |
| D527 | (125.75, 117.75, 180) | (125.55, 116.75, 180) |
| C642 | (122.7, 117.85, 0) | (122.6, 117.85, 0) |
| R772 | (130.717, 96.946, 270) | (130.617, 96.946, 270) |
| TP630 | (63.15, 25.4) | (73.2, 28.6) |
| C640 | (88.259, 111.174, 0) | (98.3, 118.3, 180) |
| C645 | (82.829, 114.961, 180) | (87.43, 120.02, 90) |
| C647 | (74.909, 124.244, 270) | (74.76, 124.244, 270) |
| J628 | (80.333, 112.071, 90) | (80.08, 112.071, 90) |
| R640 | (89.496, 125.775, 180) | (91.86, 123.1, 0) |
| R641 | (86.523, 113.084, 0) | (86.2, 114.965, 0) |
| R643 | (92.862, 125.775, 180) | (94.84, 123.1, 0) |
| R645 | (82.925, 125.05, 0) | (87.35, 123.1, 0) |
| R648 | (85.44, 125.385, 270) | (77.3, 126.35, 180) |
| R650 | (87.429, 122.27, 0) | (79.6, 114.6, 0) |
| R690 | (90.865, 111.873, 90) | (91.265, 111.873, 90) |
| R691 | (86.192, 114.962, 0) | (82.6, 114.57, 180) |
| TP622 | (80.35, 124.4) | (81.3, 123.7) |

No other part of both files moved. Where the new parts stand: C674 (109.2, 113.4), C679 (95.063, 101.45), J621 (88.77, 111.67), J624 (89.475, 125.81), J626 (77.3, 120.68), J629 (80.85, 125.81), R651 (99.62, 112.4), R652 (99.62, 109.4), R653 (80.5, 116.12), R654 (89.6, 122.52), R655 (97.025, 89.6), R656 (97.55, 91.4), TP207 (69.5, 113.5).

## Copper

- **Locked critical copper.** Compared item by item with the board before the Sherlock header change: 48 changed, 288 added and 257 taken away, each named in `sherlock-header-locked-copper.tsv`.
- **Mains.** The varistor feed on `LINE` and `NEUTRAL`, the `LINE` and `LINE_IN` pours at F101 and the `NEUTRAL_IN` pour under R105 pad 1 are wider; `HOTVALVE` is 0.6 mm wide; the figures are in `owner-sign-off.md` S-119 and `circuit-proof/A_copper_melt.out`. The shortest surface paths with part bodies counted are in `surface-paths.md`.
- **Ground plane.** The cut-outs left on In2.Cu and In4.Cu from the older layout are gone. R575's ground pad has a track of its own to a via at (109.12, 60.2). Controller pin 11 has its own supply via at (108.9, 78.4).

### Planned ground vias

36 of the 37 planned vias are in, 0.6 mm with a 0.3 mm hole, each at its planned place. The figure beside each is its distance in plan to the nearest mains copper on any layer, in mm. The least is 11.6, against the 10.0 asked.

| Via | mm | Via | mm | Via | mm |
|---|---|---|---|---|---|
| (113.9, 36.2) | 57.6 | (113, 42.7) | 57.1 | (101.5, 58.8) | 46.3 |
| (87.9, 96.6) | 29.8 | (118.1, 33.7) | 61.8 | (44.8, 119.3) | 18.0 |
| (85.1, 8.5) | 29.4 | (73.9, 111.4) | 26.6 | (77.2, 22.1) | 21.0 |
| (15.2, 125.7) | 16.7 | (58.6, 121) | 29.8 | (115.1, 21.1) | 58.8 |
| (96.8, 2.9) | 42.1 | (121.2, 5.8) | 65.5 | (33.4, 124.9) | 19.1 |
| (119.9, 27.5) | 63.6 | (89.3, 83.2) | 30.3 | (120.2, 38.3) | 64.0 |
| (96.5, 40.2) | 40.5 | (100.2, 46.4) | 45.2 | (88, 88.2) | 29.0 |
| (119.1, 46.1) | 63.7 | (110.4, 64.7) | 52.9 | (89.1, 72.5) | 30.5 |
| (91.2, 77.2) | 32.2 | (104.8, 82.4) | 45.8 | (60.7, 100.9) | 11.6 |
| (65.4, 113.8) | 25.2 | (118, 116.8) | 65.1 | (71.8, 117.4) | 30.8 |
| (90, 116.5) | 41.2 | (86.1, 119.3) | 40.4 | (79.4, 120) | 36.8 |
| (87.6, 125.8) | 46.3 | (100.7, 106.6) | 45.2 | (107.95, 113.4) | 54.6 |

The 37th, planned at (2.4, 120.0), is not on the board. The obstacle is mounting hole H1 at (6.5, 122.5): the ground copper on every layer is drawn back there, about x 1.5 to 10.2 and y 119.6 to 126.5, so that no ground copper lies under the screw's head (layout review finding 10.32). A via at that place would join nothing. The nearest ground via is at (15.2, 125.7) (`owner-sign-off.md` S-159).

### Clearances asked for by figure

| What | Measured |
|---|---|
| D527 to the lid's screw boss at H2 (126.7, 122.5) | the edge of its courtyard is 4.67 mm from the hole's centre: 0.82 mm clear of a boss of 3.85 mm radius and 1.07 mm clear of one of 3.6 mm, the range read from photographs |
| C642 to D527 and to R527, courtyard to courtyard | 0.03 mm and 0.04 mm |
| `+3V3A_FB` to the board's edge | 0.400 mm |
| `+3V3A_FB` to R772's pads | 0.308 mm |
| Y402 | no via and no front pour under it; C417's ground via is at (118.032, 80.25) |
| Ground test point for a front probe | TP207 at (69.5, 113.5), 1.0 mm, printed GND |

## Print

Six names on the back beside the mains measurement chip were taken off because the test pads they named are not on the board and the names pointed at mains-referenced copper (layout review finding 10.31): `VMEAS_DIV`, `AMC_DCDC_OUT`, `AMC_AIN0P`, `AMC_DCDC_HGND`, `AMC_HLDO_OUT` and `AMC_HLDO_IN`. Every other test point, connector and jumper name printed before is still printed, or has its function name in its place (J620 `PT1 H`, J821 `CON2`), and F731's rating reads `T500mA 250V`. The reference designators of 22 other parts no longer fit beside them and stand on the fabrication drawing only: C402, C570, C641, C645, C647, C675, C677, D632, D633, F526, R525, R534, R540, R541, R573, R645, R646, R675, R677, R690, R691 and U620. The pre-order check counts 156 such parts in all, the count `severity-policy.yaml` signs. `silkscreen.yaml` holds the table of names.

## Words in the design files left as they are

The hidden part-number and Rating fields of JP303 on sheet 30 still describe an owner-fitted wire of 1.5 mm2. The position stays open and no wire goes in it. JP303 is marked not fitted, so nothing is bought or placed for it. The generator of the schematic specification, `spec-tools/build_spec.py`, likewise still holds the clock crystal as fitted or not by an open item and the probes as two PT1000; the specification itself is corrected, and a test refuses one built with the earlier texts. The SPI bus proof, `circuit-proof/E_spi_bus.py`, and its log say on two lines that R655 and R656 stand after the bus's 33 ohm parts, 101 ohm in all; the path to the two converters holds 68 ohm alone, `circuit-proof.md` row E1.8 states the correction, and no margin changes. Comments in `layout-chain/route_north.py` still give F731's link as 0.4 A and pin 5 of U701 and U711 its distances before the pads were reshaped, and one in `signal-study/analysis.py` calls C416 and C417 not fitted; nothing reads them, and the separation basis and the parts records have the present facts. The generator of the bring-up provision, `spec-tools/build_bring_up.py`, gives AMC_DRDY at U401 pin 57 and WT2_DATA at U401 pin 79; they are on pins 63 and 83, as `bring-up-provision.md` now says, so do not build the provision again before the generator is corrected. All of these are corrected with the next change to the board's design files (`SOL-MAIN-BOARD-UNFITTED-LINK-FIELDS-AND-SPECIFICATION-GENERATOR-TEXTS-CORRECTED-WITH-THE-NEXT-DESIGN-CHANGE`), because an edit for these words alone would reopen two closed reviews.
