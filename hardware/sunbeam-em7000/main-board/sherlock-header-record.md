# Sherlock 9-way headers at J791 and J821: inspection record

Records the checks behind `SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS` (criteria C1 to C5), made on 2026-12-20. The change is the branch `req/SOL-HW-MAIN-BOARD-NINE-WAY-HARNESS-HEADERS-MATE-THE-SHERLOCK-PLUGS/sherlock-headers`, judged against `fbc5160c`, the commit it branched from. It is a design change for the order's re-review of changes since the independently reviewed commit (`SOL-HW-CONTROLLER-BOARDS-ORDERED.C11`); this record says what changed for that re-review and does not run it.

## What changed

- **The part.** J791 (gauge harness, `SP2`) and J821 (operator panel harness, `CON2`) are the Molex Sherlock header 35362-0950 in place of the JST PH header B9B-PH-K-S (LCSC C157968), bought and fitted by the owner (*Fitting* below). The retained plugs are the Sherlock housing 35507-0900: a positive-lock latch lever with a hook at each end, which engages two bumps on the header's face; a PH header has neither (`docs/sunbeam-em7000/connector-pinouts.md`, *Family*).
- **The footprint.** `main-board.pretty/Molex_Sherlock_35362-0950_1x09_P2.00mm_Vertical.kicad_mod`, in the board's own library; the board's two footprints are that library item. A project copy of KiCad's 9-way connector symbol without the stock footprint filter (`main-board.kicad_sym`, `Conn_01x09`) carries both, as `Conn_01x05` does for J630 and J635.
- **The moves** (board millimetres, x right, y down), each rigid and each no larger than the solution's plan and in its direction:

  | Part | Move | Plan | Now |
  |---|---|---|---|
  | J791 | (-0.60, -0.20) | (-0.60, -0.20) | pin 1 at (127.537, 18.876), turned 270 degrees as before |
  | D791 to D798, with their ground stubs and the eight ground vias | (0, -0.20) | (0, -0.20) | x 131.05 |
  | C791 | 0603 C14663 to 0402 C307331 | 0402 | (123.853, 37.332), turned 270 degrees |
  | J821 | (-0.29, 0) | (-0.40, 0) | pin 1 at (111.349, 31.037), turned 270 degrees as before |
  | D822 to D826 | (+0.25, 0) | (+0.25, 0) | x 114.75 |
  | R801 to R805 | (-0.10, 0) | (-0.28, 0) | x 106.66 |
  | J523, R796 to R800 | none | (-0.14, 0), (-0.28, 0) | unchanged |
  | TP835 (back test point on KEY5), its stub end and its `KEY5` back-silk label | (-0.30, 0), the stub end re-ended on the same 45-degree line, the label (-0.30, 0) | none | (109.70, 46.30); the 0.265 mm gap to J821's ground pad 9 (the independent review's finding S1) is 0.526 mm |

  The plan's larger J821 shift is not made because two things the plan's search did not model hold J821 at 0.29 mm: R800's two pads straddle the locked Sense-class `NTC_COF` track at x 103.70 with 0.325 mm on each side, and 0.3 mm is the board's sensing clearance (`board-rules.yaml`), so R800, and with it the R796 to R800 column, cannot move west; and the back-side test point TP835 at (110.0, 46.3) stands 0.202 mm from J821's ground pad 9 at a 0.29 mm shift. At 0.29 mm the header's courtyards clear R801 to R805 after a 0.10 mm move and leave J523 0.049 mm clear without one.
- **The pads.** The header's pads are 1.2 mm along the row by 1.6 mm across it, a 0.40 mm ring across the row and 0.20 mm along it. The narrower pad leaves room under J821's west side for the `ANODE_RAIL` lane, which steps 0.24 mm west with the header, to x 110.21, so that it stands 0.31 mm from the locked +3V3A via at (109.5, 36.65) and 0.24 mm from the header's pads.
- **The copper** follows the moves by script, in KiCad's own interpreter on the closed board, with every coordinate worked in nanometres from the board's own values (no router). Each track to a moved pad has its end moved with the pad and its neighbouring 45-degree segment re-ended on the same line, so no segment or bend is added except where a corner would otherwise fall inside a pad: J791 pin 1's north run and pin 9's south run now leave their pad by the same 0.9 mm 45-degree exit as before and run 0.60 mm further west, their far 45-degree run re-ended; C791's ground pad takes a 45-degree exit onto the existing run to its via (one added segment, locked like the run); its two pad stubs, 0.25 mm (+5V) and 0.32 mm (GND), are the room the 0402 has between U791 and J791 split evenly, and the workmanship record's +5V and GND short-piece counts each rise by one for them, signed on the owner's behalf. The zones are refilled with `hardware/tools/zone_refill.py`.
- **The pin-1 marks** the silkscreen tool placed beside each header (the text `1`) and the back-side name `KEY3` beside J821's pad 5 move with the header. The header's silkscreen draws its two ends only, so no line runs along the bump face beside the clamps or along the back face through the labels placed behind it.

## C1: the connector record

Checked clause by clause in `docs/sunbeam-em7000/connector-pinouts.md` as regenerated from its template:

| Clause | Where it stands |
|---|---|
| The panel 9-way plug and its original header `CON2` are Sherlock-type | § Front panel, *Family: Molex Sherlock (identified)*: housing `35507-0900`, `CON2` the Sherlock header |
| The gauge 9-way plug and its header `SP2` are Sherlock-type | § Gauge and water-indicator board, *The connector*: the same family on the same evidence |
| The knob-switch 4-way plug is PH-type | § Knob microswitches, *Family: JST PH (identified)*, `PHR-4`; J861 already matches |
| The thermistor 2-way and flow-meter 3-way plugs are XH-type | § Temperature sensors (`XHP-2`, the header's single central lock window) and § Flow meter, *Family: JST XH (identified)* (`XHP-3`) |
| Each identification states its grade and the photograph or drawing it rests on | each reads *Grade: inspected*, citing its photograph under `photos/` and the drawing (SD-35507-001 and SD-35362-002; JST's PH and XH catalogues, page and copy named) |
| The owner's comparison is stated as an owner statement | § Front panel: *owner statement, 2026-12-18*, that the plugs match a reference image of the Sherlock family |
| The photographs are in the photographs folder, each captioned, on the README's terms, released into the public domain | `photos/harness-plug-9-way-sherlock.jpg`, `-4-way-knob-switches.jpg`, `-2-way-thermistor.jpg`, `-3-way-flow-meter.jpg`, each with a row in `photos/README.md`, whose opening states the owner releases each into the public domain and names the four |
| Each is cropped to the plug, at most 1600 px on its long side, with no metadata | 1027 x 1600, 1266 x 1266, 756 x 778 and 844 x 844 px; re-encoded JPEG quality 70 from the owner's originals (not committed) with no EXIF or other metadata block (read back: JFIF header only) |
| No sentence still gives PH as the 9-way family or leaves a named family unidentified | the PH reading appears only as the superseded earlier reading in § Front panel and in the grades note; § Knob, § Flow meter and § Temperature sensors no longer say *not identified* |

## C2: the footprint and the part-body entry against the drawing

Source: Molex sales drawing SD-35362-002 revision F3 (35362-0950, document status P1, released 2020-04-23), the owner's copy, read 2026-12-20. Rendered at 800 dots per inch; the scale was taken from the drawing's own 2.0 mm pitch and its 5.5 mm overall depth and agrees between them (78.7 pixels per millimetre).

| Figure | Drawing | How read | Footprint | Part-body entry |
|---|---|---|---|---|
| Ways, pitch | 9 circuits, 2.0 BSC | table row 9, dimension | 9 pads at 2.0 mm along x | 9 |
| Length A | 20.3 for 9 circuits | table, column (A) | fab and silk 2.15 mm beyond the end pins | x -2.15 to 18.15 |
| Pin row to datum B | 2.25 BSC | dimensioned; datum B is the inside face of the back wall | not a body face | not a body face |
| Overall depth | 5.5 | section K-K', dimensioned | 2.95 + 2.55 = 5.50 | 5.50 |
| Back outer face | 2.95 from the pin row | section K-K' scaled: pin centre to back face 232 px = 2.95 mm; top view 233 px = 2.96 mm | +y 2.95 | y1 2.95 |
| Bump face (end ears) | 2.55 from the pin row | section K-K' scaled: 201 px = 2.55 mm; top view 2.55 to 2.59 mm at the two ears | -y 2.55 | y0 -2.55 |
| Front wall between the ears | 1.65 BSC | dimensioned | fab line at -y 1.65, ears 1.8 long at each end | inside the body rectangle |
| Lock bumps | 2.25 from the pin row in the 6-way top view | scaled; the 9-way bump positions are not drawn | inside the -2.55 face | inside the body |
| Height above the board | 8.5 | front view, dimensioned | | height_mm 8.5 |
| Mated height | 8.5, W 6.4 | mated view, dimensioned | | access zone, height 8.5 |
| Hole | 0.8 +/-0.05 drilled (0.75 +/-0.05 punched) | recommended board hole | drill 0.80 | |
| Pin | 0.5 square | front view | 0.80 hole against the 0.71 mm diagonal | |
| Chirality | looking at the bump face, pin 1 on the right | front view, CKT NO. 1 | bump face on -y of the footprint, which faces +x on the board at 270 degrees | |
| Courtyard | the body plus 0.25 mm | project convention | x -2.40 to 18.40, y -2.80 to 3.20 | |

- Each header keeps its rotation (270 degrees), pin 1 at the top of the board and the pins running down it; seen from the clamps (+x), looking at the bump face towards -x, pin 1 (the top, -y) is on the viewer's right, as the drawing's chirality requires, so the bump face points +x towards the clamp column.
- Contact 1 of each retained plug meets pin 1. The plug latches one way only, so what decides it is which way the original header's bumps face. On the original board SP2's bumps are on the side that carries its name (`docs/sunbeam-em7000/photos/gauge-connector-sp2.jpg`), and that side faces +X, the right edge, with the component face towards the viewer (`photos/original-board-component-side-aligned.jpg`). CON2 is turned 180 degrees: its low, notched face, which on SP2 is the bump face, is towards -X. The maker's drawing puts pin 1 on the right of a viewer who looks at the bump face. That is the top end of SP2 and the bottom end of CON2, the ends where the machine record measures contact 1 (`connector-pinouts.md`, the supply conductor with ground beside it on SP2, the buzzer transistor Q8 with R59 beside it on CON2). The new headers follow the same drawing with bumps to +x and pin 1 at the top, so the numbering agrees at both. (Read from the photographs on 2026-12-24, for finding 9.34 of the schematic review; no plug has yet been mated with a new header.)
- Every pin keeps its net: J791 pins 1 to 9 `+5V_GAUGE`, `GND`, `GAUGE_RST_B`, `GAUGE_STEP1_B`, `GAUGE_DIR1_B`, `LOWWATER_CATHODE`, `ANODE_GAUGE`, `GAUGE_DIR2_B`, `GAUGE_STEP2_B`; J821 pins 1 to 9 `BUZZER_P`, `BUZZER_N`, `KEY1` to `KEY4`, `ANODE_RAIL`, `KEY5`, `GND` (the pad-net comparison below).
- `part-bodies.yaml` replaces the PH header's entry with `main-board:Molex_Sherlock_35362-0950_1x09_P2.00mm_Vertical`: body x -2.15 to 18.15, y -2.55 to 2.95, 8.5 mm high, and an access zone for the mated plug, the same length, reaching -3.45 on the bump side, 8.5 mm high, read from the housing drawing below.

## C3: placement, nets, clamps, locked copper and the mated plugs

**Courtyards** (the courtyard outlines' drawn lines on the changed board, every one a rectangle, least gap of each moved part, mm): J791 to J761 0.073 (the 0.17 mm overlap of the PH header with J761 is cleared, and its workmanship entry removed as used by no line), to C791 0.024, to D791 to D798 0.113; C791 to U791 0.207; J821 to D822 to D826 0.001, to R801 to R805 0.009, to J523 0.049; D822 to D826 to U791 0.136, D822 to Q823 0.092, D826 to R827 0.105; R801 to R805 edge on edge with R796 to R800 (0.000, touching, not overlapping). These replace figures first written 0.010 mm larger (0.005 mm for J523), which no measure of the committed outlines gives. No courtyard overlaps either header's. Every part but the 68 test points stands on the front, as before; no part was put on the back. `hardware/tools/tests/test_main_board_sherlock_headers.py` holds the placement: no front courtyard overlaps either header's, and the back carries only the test-point footprint `main-board:TestPoint_Pad_D1.0mm_Tight`, whatever a part is named.

**Copper clearance** of the moved pads (least, mm): J821 pad 6 to the `ANODE_RAIL` lane 0.239 and pad 9 to TP835 0.526 (back; 0.265 until TP835 was moved 0.30 mm west on 2026-12-20, the independent review's finding S1, and no back-side test point off ground stands within 0.5 mm of a ground pad of either header); D822 to D826 ground pads to the `BUZZER_G` track 0.220; C791's ground pad to `+5V` 0.275; J791 0.487. No Mains copper moved, and none stands within 15 mm of either header.

**Pad nets.** `python3 hardware/tools/pad_nets.py compare` of the board at `fbc5160c` and the changed board: every one of 1170 pads on the net it was on. `sherlock-header-pad-nets.txt` holds the 56 pads of the parts the change moved or replaced (J791, J821, C791, D791 to D798, D822 to D826, R801 to R805) with their nets on the board at `fbc5160c`, exported by the same tool (its header says how), and the test holds the committed board's pads of those parts to exactly those nets. The same command over the schematic's netlist exported by `kicad-cli sch export netlist` before and after: every one of 1170 pins on its net; and the changed schematic's netlist against the changed board: the same 1170 pins on the same nets.

**Clamps (CONN-1, findings M41 and M44).** Each of D791 to D798 and D822 to D826 is on F.Cu at its header pin: the line runs from the pin to the clamp's pad on F.Cu with no via and no other branch (J791: one straight 3.5 mm segment; J821: 2.6 mm east and one 45 into the clamp, 0.65 mm longer than before), and each clamp's ground pad stands on the F.Cu ground pour. `hardware/tools/tests/test_main_board_sherlock_headers.py` holds this.

**Locked critical copper.** `locked_copper.py record` on the board at `fbc5160c` (classes Fast, Ground, Mains, MainsBranch, MainsTrunk, Mains_Entry, Sense, Supply3V3, Supply5V; 1753 locked items on 130 nets) and `compare` on the changed board: 25 items changed and 1 added, none missing and none unlocked, no Mains-class item among them. Changed: the eight gauge clamps' ground stubs (nine segments) and their eight ground vias, each moved (0, -0.20); the six `+5V_GAUGE` segments at J791 pin 1 (F.Cu and B.Cu); C791's `+5V` 45-degree segment, re-ended on its 0402 pad; and C791's ground run, now from its pad. Added: C791's ground run's lower half, (124.08, 38.039) to (124.08, 39.25), locked. `sherlock-header-locked-copper.tsv` holds the record at `fbc5160c` in short (each item's uuid, kind, net and a digest of what it is recorded by; its header says how it was made) with the comparison's 25 changed and 1 added items, and the test reads the committed board with the locked-copper check's own reader and requires every recorded item present on its net, every item on a critical net locked, and exactly those items changed and added.

**The mated plugs.** Source: Molex sales drawing SD-35507-001 revision G2 (35507-0900 and the 4 to 15-circuit family), read 2026-12-20 at 600 dots per inch, and the header drawing's mated view. The plug is C 20.3 mm long, the header's own A, so it does not overhang the header along the row. Its body (3.2 mm) sits in the header's cavity and its 0.7 mm flange on the back puts its back flush with the header's back face; on the bump side the latch lever stands 2.4 mm beyond the body at its thumb pad, 3.45 mm from the pin row, from 7.25 to 8.5 mm above the board, and its hooks, 0.7 to 2.2 mm above the board, reach 2.80 mm from the pin row, the header's courtyard edge (W 6.4 against the header's 5.5, all of the 0.9 mm on the bump side). The neighbouring headers' plugs are JST XH housings (XHP-4 at J523, XHP-10 at J761), 12.3 by 5.7 mm and 27.3 by 5.7 mm in headers 12.4 by 5.75 mm and 27.4 by 5.75 mm (JST's XH catalogue, the copy LCSC serves for C144400), so each sits within its own header's body: J761's from its part-body entry, J523's from its footprint's fabrication outline, the same XH reading. Heights of the parts under a thumb pad are their packages' maxima: SOD-882 0.5 mm, SOD-323 1.1 mm, SOT-23 and TSSOP-20 1.2 mm, 0603 and 0402 0.55 mm.

The check, held by `hardware/tools/tests/test_main_board_sherlock_headers.py` from the part-body table's access zone and the committed board: below the thumb pad the plug (to the hooks, 2.80 mm) clears every other front part's courtyard and each neighbouring header's body; every part the thumb pad (to 3.45 mm, from 7.25 mm up) passes over has a known height below it; every part within 0.2 mm in plan of the hook zone (the courtyard gaps below are a plan-view proxy for it) stands at least 0.2 mm below the hook floor, 0.7 mm, and a front part by the plug with no courtyard is refused. Least figures (mm):

| Plug at | Neighbour | Clearance |
|---|---|---|
| J791, bump side | D791 to D798 (SOD-882, 0.5 mm high) | hooks within the header's courtyard, 0.113 mm short of the clamps' courtyards (a courtyard proxy; the real separation is height: hook floor 0.7 mm over the 0.5 mm clamps, 0.2 mm); the thumb pad passes over them, 6.75 mm above |
| J791, bump side | the board edge (x 132.0) | the thumb pad at x 130.99, 1.0 mm inside |
| J791, pin-9 end | J761 and its XH plug | no overhang along the row; J761's body, which holds its plug, 0.823 mm from J791's plug; the thumb pad 0.323 mm from J761's courtyard |
| J821, bump side | D822 to D826 (0.5 mm high), D821 (SOD-323), Q823 (SOT-23), R827 (0603), U791 (TSSOP, 1.2 mm high) | hooks within the header's courtyard, 0.001 mm short of the key clamps' courtyards (the 0.001 mm is a courtyard-to-courtyard proxy, not a collision margin, and the hook reading carries ±0.05 mm; the real separation is height: hook floor 0.7 mm over the 0.5 mm clamps, 0.2 mm); the thumb pad reaches x 114.80 at 7.25 mm and passes over D821 to D826, Q823 and R827, at least 6.05 mm above them (Q823); it stops 0.69 mm short of U791's courtyard, 6.05 mm above its body |
| J821, pin-9 end | J570 | the thumb pad 0.313 mm from J570's courtyard, the least of the parts it does not pass over |
| J821, back | J523 and its XH plug | flush with the header's back face at x 108.40; J523's body ends at x 107.60, 0.799 mm away |
| J821, back | R801 to R805 (0603, 0.55 mm high) | under neither the plug nor the header |

Every plug clears every neighbouring part and every neighbouring header's plug.

**Records that pin the board file.** The signal study is re-run with its own script (`signal-study/run_study.py`, ngspice 47) and its manifest re-pinned (below); the pre-order check result is re-recorded.

**Design rule check and the pre-order check.** See *DRC before and after* below: the layout passes, and with the headers owner-fitted the main board passes its pre-order check (`pre-order-check-result.md`, *Run of 2026-12-20, the headers owner-fitted*).

## C4: the records naming the part

| Record | Change |
|---|---|
| `parts-specification.yaml` | J791 and J821: Molex 35362-0950, fitted by the owner, no catalogue number on the position (`lcsc: none`, `fitted_by: owner`), the comment naming C563771 as the catalogue entry read; C791: Samsung CL05B104KB54PNC, C307331, 0402, assembler-fitted |
| `catalogue-extract.yaml` | C157968 removed (no position uses it); C307331 added, read 2026-12-20 through JLCPCB's parts search: basic, stock 23 275 448, 0.0085 USD at 1 to 999. C563771 was read the same day (extended, stock 0, 0.2602 USD at 1 to 49; LCSC's own listing stock 0, 0.2547 USD at 5; Molex's status not recommended for new designs) and its entry then removed when the positions became owner-fitted, since no position uses it; the dated comment keeps the reading |
| `sheets/730-gauge-drive.yaml`, `sheets/740-operator-panel-and-indicators.yaml`, `schematic-spec.yaml` (by `spec-tools/build_spec.py`), `730-gauge-drive.kicad_sch`, `740-operator-panel-and-indicators.kicad_sch`, `main-board.kicad_sym` | footprint, part number, maker, catalogue number (`none` on J791 and J821, owner-fitted: the sheets' `hand: true`, class `none`) and rating; the project symbol `Conn_01x09` |
| `part-bodies.yaml` | the Sherlock entry in place of the PH header's |
| `layout-plan.md` | the CONN-1 row's stale sentence that the key lines have no suppressor is corrected; BOARD-24 gives the new pin-1 positions |
| `main-board.kicad_pcb`, the Sherlock library footprint | J791's and J821's LCSC field `none` and the `exclude_from_pos_files` attribute, as JP303's: listed in the bill of materials with no assembler part number, left out of the position file |
| `fabrication-notes.md` | *Harness headers J791 and J821, bought and fitted by hand*, beside J862 and JP303 |
| `circuit-verdicts.md`, `open-items.md`, `owner-sign-off.md` (S-109), `workmanship-acceptance.yaml` | family, the settled open item, the choices made on the owner's behalf, the stale J791 courtyard and starved-thermal entries removed |
| `schematic-review.md`, `layout-review.md`, `independent-review.md` | annotated: their rounds reviewed the PH header |
| `docs/sunbeam-em7000/controller-board-division.md` | annotated (a dated record) |
| `docs/sunbeam-em7000/connector-pinouts.md` (from its template by `task docs:regenerate`) | the families, C1 |

`task docs:check` passes on the regenerated documents. No record gives the JST PH 9-way header or its housing as the part of J791 or J821; the review records and the review folders' file lists name it only as what their rounds saw. The header's stock read 0 at JLCPCB and LCSC on 2026-12-20 and Molex marks it not recommended for new designs; the owner buys and fits it (*Fitting*); the design is not changed to suit stock.

**Stale figures in frozen sections.** The placement candidates and critical routing passes of `layout-plan.md` are frozen (`hw:frozen-passes`) and keep their figures: the candidates' "J791 at (128.14, 19.08) and J821 at (111.64, 31.04)" (now 127.54, 18.88 and 111.35, 31.04) and Pass 1's "C791 5.6" (C791's pad 1 now stands 1.7 mm, centre to centre, from U791's supply pin 20, on the same horizontal run).

## Fitting: the owner buys and fits the two headers

The catalogue entry read for the header is LCSC C563771 (Molex 35362-0950): on 2026-12-20 JLCPCB's parts library showed library class extended, stock 0 and 0.2602 USD at its first tier (1 to 49 pieces), LCSC's own listing stock 0 and 0.2547 USD at 5 pieces, and Molex's status, as a distributor reproduces it, *not recommended for new designs*. The pre-order check refuses an assembler-fitted part with that status whatever its stock. The owner ruled on 2026-12-20 that the two headers, Molex 35362-0950, with spares, are bought from a distributor that stocks them and fitted by hand. J791 and J821 are therefore owner-fitted with no catalogue number on the position, as J862 and JP303 are: `fitted_by: owner` and `lcsc: none` in `parts-specification.yaml`, the drawn LCSC field `none`, the board footprints' LCSC field `none` and `exclude_from_pos_files`, as JP303's. The assembler's parts match leaves both empty and the order's lists carry no row for them. The mating housing 35507-0900 is not on the board and is not bought; Molex's suggested replacement 53253-0970 has no face bumps, does not mate the retained plugs and is not used. `fabrication-notes.md` lists the purchase and the hand fitting. The change alters the board file's two footprint fields and attributes and no copper or placement; the signal study re-run on it (`9b3050ee`) writes every output byte for byte as before, and its manifest and `signal-study.md` are re-pinned to that commit.

## C5: the hole spacing

The separation basis record's same-connector entries for J791 and J821 state 1.20 mm with the 0.80 mm drill of SD-35362-002 as their reason, carry the owner's re-acceptance of 2026-12-20 ("fine accept"), and the record's own acceptance carries the same day; the header note states the change from 1.25 mm, and J861 keeps 0.75 mm and 1.25 mm. The pre-order check accepts each of the eight pairs of each header at 1.20 mm measured against 1.20 mm.

## Renders

`sherlock-header-renders/` holds F.Cu (with B.Cu and In3.Cu faint), courtyards, fabrication and silkscreen of each header's neighbourhood before (`fbc5160c`) and after the change, drawn from `kicad-cli pcb export svg` of the refilled boards on a 1 mm grid: `before-j791-front.png`, `after-j791-front.png` (x 117 to 133, y 12 to 42) and `before-j821-front.png`, `after-j821-front.png` (x 100 to 124, y 25 to 52). Read against each other: each header body stands square in its place with its pins on one vertical line; the J791 fan-out keeps one horizontal and one 45-degree run per pin and the clamp stubs stay straight; the key stubs keep their horizontal and single 45 into the clamps; the ground pins keep their thermal reliefs; C791's 0402 sits between U791 and J791 with its runs at 45 degrees; nothing else in either window moved.

## DRC before and after

The layout rule check is KiCad's own, run by the pre-order check on the refilled board with the board's own rules and the signed separation basis appended (`pre-order-check-result.md`, *Run of 2026-12-20*), on `fbc5160c` and on the changed board `4fd3f7e7`:

- Copper, clearance, creepage, hole and courtyard lines: the same set both times, matched on rule and items, apart from the lines the change removes (J791's two starved-thermal lines and its courtyard overlap with J761) and the two short pad stubs of C791, signed; no line names a moved part's clearance, no unconnected item either time, and the 16 plated-hole lines of J791 and J821 are each accepted at 1.2 mm measured against the 1.2 mm entries.
- Silkscreen overlaps 27 before, 25 after; every other warning class the same count.
- On `4fd3f7e7` the check failed the changed design on four lines only, all of the header's catalogue entry: C563771 showed no stock and the maker's status *not recommended for new designs* (parts_catalogue and parts_lifecycle at J791 and J821). They were not a layout finding. The owner ruled on 2026-12-20 that the headers are bought and fitted by hand (*Fitting*), so neither position carries a catalogue number and the check judges neither against the extract; the re-run on the owner-fitted positions passes, with every other line as before (`pre-order-check-result.md`, *Run of 2026-12-20, the headers owner-fitted*).

A standalone `kicad-cli pcb drc` of each board, with KiCad's creepage test over the whole board, did not finish in 90 minutes and was stopped; the check's own run, which takes the creepage test in a pass of its own, is the evidence.
