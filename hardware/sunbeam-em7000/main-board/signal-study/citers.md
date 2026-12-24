# Citers of the signal study, found by figure

Every place in the repository that states a figure of the earlier signal study (board commit c25f3af6) or of the circuit proof's crystal script before it took the redone strays, and what was done with each. The study was redone on the board as ordered (commit cdb3629e); a statement that takes a figure from the study has to agree with the redone one. The study was run again on the board of commit c94cace5; the figures that moved and the places that restated them were found the same way and are the last rows of the table.

## How the citers were found

The search is keyed on the figures, not on the study's name: a file that restates a figure need not name `signal-study.md`, and three rounds of a name-keyed search each missed some.

1. Every number with a unit that the earlier study states was listed from `signal-study.md` at commit 6c548cd3 (sections 1 to 8: crosstalk microvolts, crystal strays and loads, margins in ns and x, ring volts, ps/mm, ohm and MHz of the supply model, distances in mm, ppm and percent), with the strays and loads of `circuit-proof/b_oscillators.py` and its log at the same commit (4.8, 3.6, 2.3, 2.1 pF; CL 19.60, 14.59, 12.60, 5.95 pF; 30.8, 17.8 pF; 17.97, 21.14, 11.70, 13.47 pF; 0.640 mA/V).
2. Each was searched in every tracked file, in the forms a writer uses: u or µ for micro, a hyphen, en dash or "to" in a range, with or without a space before the unit, x or × for a ratio. Excluded: the study's own outputs under `signal-study/` and the engine's event log `specs/.events/`.
3. Each hit was read in its line and given one disposition: **a**, a live statement that takes the figure from the study or from the crystal script's strays, amended to the redone figure as the study rounds it; **b**, a dated record (a review, a sign-off, a change list, evidence of a finished solution), left as it stood when written; **c**, a number that only coincides with a study figure (another circuit, another board, a datasheet figure), left.

## Amended (a)

The `Old` column holds the exact text that stood in the file; `test_signal_study_citers.py` fails if any of it reappears in a tracked file outside the dated records listed below and `specs/`, whose graph nodes are checked by inspection. Several literals in one cell are separated by ` ; `.

| File:line | Old | New | Amended in |
|---|---|---|---|
| `hardware/sunbeam-em7000/main-board/traceability.md:33` | `SS4: crosstalk 1.9 / 4.1 uV` | SS4: crosstalk 10.3 to 15.5 uV (NTC_COF) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:34` | `SS4: 0.02 / 0.04 uV` | SS4: 3.8 to 6.4 uV (NTC_STM) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:35` | `\| Yes \| SS4 as M2 \|` | SS4: about 0.5 uV (NTC_WAND, no longer the same as M2) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:38` | `SS4: 0.06 / 0.10 uV` | SS4: 0.5 to 1.2 uV (STMP_AN, BREW_AN, SPARE_AN2) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:39` | `\| Yes \| SS4 as M6 \|` | SS4: 0.9 to 2.1 uV (CURR1_AN, CURR2_AN, no longer the same as M6) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:46` | `Kelvin pair pickup 0.076 % of signal, 0.044 degree` | Kelvin pair pickup 0.078 % of the same-current signal (8.6 uV rms at 11 A), in quadrature (the redone study states no phase angle) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:47` | `SS4: 0.06 of a code` | SS4: 0.07 of a code | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:48` | `WT2_SP_RAW 2.9-6.3 uV from PT2_CS` | worst 0.27 uV on WT2_INA_P (6.7 ppm of full scale) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:49` | `VREF+ under 0.001 uV` ; `SS5 C409 5.4 mm` | VREF+ 0.05 uV; SS5: C409 and FB301 not assessed (the redone study states no C409 distance) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:50` | `MISO carries more than the 50 pF` | the study counts the 8 pF of each device pin; the MISO load, 32 to 37 pF, stays under the 50 pF | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:69` | `all pins under 1.4 ohm to 50 MHz; C401 pin 11 weakest` | every controller pin under 1.4 ohm to 470 MHz; U601 DVDD weakest (94 MHz); HX711 +5V pins above it from 28 MHz | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:71` | `HSE margin 1.9-3.5x; LSE 1.0-1.8x` ; `C414/C415 20p, C416/C417 4.7p` | HSE margin 2.3-2.9x; LSE 1.07-1.40x; and the row's part values, stale since the review's capacitor change, to 30p and 18p (not fitted) | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:117` | `C401 10.3 mm from U401.11` | C401 9.1 mm from U401.11; the HX711 supply capacitors 17 to 21 mm from their pins added | this change |
| `hardware/sunbeam-em7000/main-board/signal-study.md:83` | `GPIO speed Low or Medium` | GPIO speed Low; Medium (published at 2.8 ns at most, 0.31 V at 2.5 ns) does not qualify | this change |
| `hardware/sunbeam-em7000/main-board/PLAN.md:395` | `at 6.05 ps/mm` ; `about 2700 mm` | at 5.88 ps/mm, about 2400 mm (27.9 ns / (2 x 5.88 ps/mm)) | this change |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:158` | `CL 12.6 pF with the pin and board strays` ; `review gave 5.95 pF` | CL 12.7 pF; 6.05 pF | this change |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:719` | `are 30 pF (CL 19.6 pF)` | CL 19.9 pF | this change |
| `hardware/sunbeam-em7000/main-board/circuit-proof/b_oscillators.py:17` | `loaded the crystal to 14.6 pF` | 14.9 pF (the log's 14.89) | this change |
| `hardware/sunbeam-em7000/main-board/parts-specification.yaml:863` | `30 pF C0G gives CL 19.6 pF` ; `routed board's 4.8 and 3.6 pF per node` ; `20 pF gave 14.6 pF` | CL 19.9 pF; 5.5 and 4.1 pF per node; 14.9 pF (a comment; the converter resolution record that pins this file's hash is regenerated) | this change |
| `hardware/sunbeam-em7000/main-board/parts-specification.yaml:891` | `2.3 and 2.1 pF per node is 17.8 pF` ; `18 pF C0G gives CL 12.6 pF` ; `(4.7 pF gave 5.95 pF)` | 2.7 and 2.1 pF per node is 17.6 pF; CL 12.7 pF; 6.05 pF (a comment) | this change |
| `hardware/sunbeam-em7000/main-board/sheets/31-controller.yaml:261`, `:274` | `30 pF gives CL 19.6 pF` ; `routed board's 4 pF per node` | CL 19.9 pF; 5.5 and 4.1 pF per node (the `function` text, which flows only into `schematic-spec.yaml`, not into a design file) | this change |
| `hardware/sunbeam-em7000/main-board/schematic-spec.yaml:2303`, `:2316` | as the sheet above | regenerated from the sheets by `spec-tools/build_spec.py` | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md:50`, `:117` (M18 and the SS note) | `margin falls to about 8 ns` ; `ring 0.5-1.4 V` ; `(33 ns margin)` ; `read-back margin about 8 ns` | about 3 ns at 5 MHz; 0.2-0.85 V; 28 ns; about 3 ns | earlier on this branch |
| `hardware/sunbeam-em7000/main-board/PLAN.md:395` | `at most 69 mm along copper` | 71 mm in the rule statement; the dated pilot rows keep their 69 mm grading with a note | earlier on this branch |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md` HSE and LSE rows | `HSE_IN 4.8 pF, HSE_OUT 3.6 pF` ; `CL nominal 19.60 pF` ; `gave CL 14.59 pF` ; `LSE_IN 2.3 pF, LSE_OUT 2.1 pF` ; `CL nominal 12.60 pF` ; `gave CL 5.95 pF` | 5.5 and 4.1 pF; 19.89; 14.89; 2.7 and 2.1 pF; 12.70; 6.05 | earlier on this branch |
| `hardware/sunbeam-em7000/main-board/circuit-proof/b_oscillators.py`, `.log` | `board 4.8 pF` ; `30 pF gives 19.60 pF` | the strays and loads the script computes from the redone strays | earlier on this branch |
| `hardware/sunbeam-em7000/main-board/layout-plan.md` GROUND-2 | `(0.013 pF per mm, a 3.3 V` ; `0.37 pC into the 100 nF input filter C670 is 3.7 uV` ; `estimated at 70 nV (3.6 ppm` | 0.0142 pF per mm at a 0.3 mm gap; 0.40 pC, 4.0 uV; 80 nV (4.0 ppm) | earlier on this branch |
| `hardware/sunbeam-em7000/main-board/leak-detection.md` | `at 8.4 uV rms at 11 A` | 8.6 uV rms | earlier on this branch |
| `DEL-HW-BRING-UP.C21` | `about 8 ns at 5 MHz and about 33 ns at 4 MHz` | about 3 ns and about 28 ns | earlier on this branch |
| `DEL-HW-MAIN-BOARD-DESIGNED.C27` | `ring by 0.5 to 1.4 V at the fastest edge` ; `read-back with about 8 ns left` | 0.2 to 0.85 V; about 3 ns | earlier on this branch |
| `SOL-HW-MAIN-BOARD-TEMPERATURE-CONVERTER-SPI-BRANCHES-SERIES-DAMPED` | `overshoot by 0.8 to 1.1 V` ; `putting 4.1 to 4.7 V on the MAX31865` ; `stays at 0.34 V or less` | 0.2 to 0.85 V; up to 4.2 V; 0.4 V | earlier on this branch |
| `DEC-MAIN-BOARD-3V3-RAIL-IS-A-POUR-ON-IN2` | `so it is stale until re-run` | the study redone with the pour in its supply-impedance model | earlier on this branch |
| `hardware/sunbeam-em7000/main-board/signal-study.md` head, section 2 and section 6 | `SPI3 edges of 5 ns or slower` ; `The firmware edge of 5 ns or slower` ; `fails a setting published faster than 5 ns` | pin speed Low (DEL-HW-MAIN-BOARD-DESIGNED.C30); no edge-time figure is a limit | this change |
| `hardware/sunbeam-em7000/main-board/PLAN.md:395` | `The firmware's 5 ns edge limit` | the firmware's limit is pin speed Low, not an edge time | this change |
| `firmware/README.md`, `firmware/emulation/tools/serial_bus_settings.py` | `asks for edges of 5 ns or slower` ; `switch with an edge of 5 ns or slower` ; `lower bound is measured on the` ; `failing one under 5 ns` ; `SLOWEST_EDGE_LIMIT_NS` | SCK and MOSI at the Low speed setting, graded on the maker's model | this change |
| `hardware/sunbeam-em7000/main-board/traceability.md`, thermistor, pressure, current and shunt rows | `crosstalk 10.3 to 15.5 uV` ; `SS4: 3.8 to 6.4 uV` ; `SS4: about 0.5 uV` ; `SS4: 0.5 to 1.2 uV` ; `SS4: 0.9 to 2.1 uV` ; `0.078 % of the same-current signal (8.6 uV rms at 11 A)` | 7.3 to 13.1; 3.3 to 6.0; about 0.3; 0.5 to 1.1; 0.5 to 1.9; 0.072 % and 7.9 uV rms | the one-board change (commit c94cace5) |
| `hardware/sunbeam-em7000/main-board/traceability.md`, in-stream probe row | `SS4: 0.07 of a code worst case` | 0.006 of a code, behind the 100 nF filter | the one-board change (commit c94cace5) |
| `hardware/sunbeam-em7000/main-board/traceability.md`, SPI3 row and the SS note | `no series R to U620/U621` ; `margin falls to about 3 ns at 5 MHz` ; `SCK/MOSI ring 0.2-0.85 V at the fastest GPIO edge` ; `SPI3 at 4 MHz (28 ns margin)` ; `no series resistor to U620/U621` ; `read-back margin about 3 ns at 5 MHz` | 68 ohm in each branch (R655, R656), 0.09 V at the fastest corner; about 2 ns at 5 MHz and 27 ns at 4 MHz | the one-board change (commit c94cace5) |
| `hardware/sunbeam-em7000/main-board/traceability.md`, rails row | `HX711 +5V pins above it from 28 MHz` | a resonance peak at U631.1 (next row) | the one-board change (commit c94cace5) |
| `hardware/sunbeam-em7000/main-board/traceability.md`, rails row | `peak at 2.3 ohm at 5 MHz (U631.1)` | a 3.7 ohm peak at 5.5 MHz at U631.1, after C679 got its own ground via | layout review round 10's fixes |
| `hardware/sunbeam-em7000/main-board/PLAN.md`, SPI3 length rule | `would allow about 2400 mm` ; `paths (up to 46 mm) are graded` | about 2300 mm (26.6 ns / (2 x 5.88 ps/mm)); up to 49 mm | the one-board change (commit c94cace5) |
| `hardware/sunbeam-em7000/main-board/signal-study.md` | `they ring by 0.22 V at most` ; `about 3 ns left of a 100 ns half period` ; `have no series resistor. At the pin speed` | the figures above | the one-board change (commit c94cace5) |
| `DEL-HW-BRING-UP.C21`, `DEL-HW-MAIN-BOARD-DESIGNED.C30` | `a 33 ohm part is added in the branch` ; `about 3 ns at 5 MHz and about 28 ns at 4 MHz` ; `ring by 0.22 V at most at their pins against 0.3 V` | the fitted resistors; about 2 ns and 27 ns; 0.09 V at the fastest corner | the one-board change (commit c94cace5) |

## Dated records (b), left as written

These paths are the dated records; the regression test does not look in them. A finding written into one of them stood when it was written.

- `hardware/sunbeam-em7000/main-board/schematic-review.md`
- `hardware/sunbeam-em7000/main-board/layout-review.md`
- `hardware/sunbeam-em7000/main-board/independent-review.md`
- `hardware/sunbeam-em7000/main-board/owner-sign-off.md`
- `hardware/sunbeam-em7000/main-board/PHASE2-CHANGE-LIST.md`
- `specs/evidence/`

`DEC-MAIN-BOARD-RESIDUAL-RISKS-ACCEPTED-BY-OWNER` states "C401, which stands 10.3 mm from its pin" as the ground of an owner acceptance dated 2026-11-05 on the board then; it is the owner's recorded act, not a restatement of the study, and is left.

## Every hit and its disposition (b and c)

The hits of step 2 other than the amended lines above, with the figure that matched. Line numbers are those of the search, made before the amendments, which changed no line count.

| File:line | Figure found | Disposition | Note |
|---|---|---|---|
| `docs/staging-from-wall-board-session/brew-state-artifact/brew-state.html:129` | 8 ns | c | base64 image data in a staged page |
| `docs/staging-from-wall-board-session/brew-state-artifact/brew-state.html:215` | 8 ns | c | base64 image data in a staged page |
| `docs/staging-from-wall-board-session/brew-state-artifact/brew-state.html:218` | 8 ns | c | base64 image data in a staged page |
| `docs/staging-from-wall-board-session/brew-state-artifact/brew-state.html:220` | 8 ns | c | base64 image data in a staged page |
| `docs/sunbeam-em7000/controller-board-design-constraints.md:178` | 300 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-design-constraints.md:357` | 67 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-design-constraints.md:465` | 67 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:159` | 85 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:286` | 69 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:290` | 69 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:308` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:387` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:393` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:398` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:424` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:467` | 300 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:515` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:554` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:720` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:895` | 85 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:987` | 67 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:989` | 67 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:1071` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:1176` | 67 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:5771` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:5990` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-board-division.md:6015` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-design/_carry-forward/reconciliation.md:116` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-design/component-specification.md:36` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-design/control-system-bom.csv:5` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-design/control-system-bom.csv:35` | 300 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/controller-design/temperature-sensing-front-end.md:68` | 300 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `docs/sunbeam-em7000/converter-resolution-and-settling.md:108` | 0.04 uV | c | unrelated quantity of another circuit or record (not taken from the study) |
| `firmware/tools/tests/test_converter_resolution.py:644` | 50 MHz | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/proof/review-proof/layout-review.md:280` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/proof/review-proof/layout-review.md:360` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/proof/review-proof/layout-review.md:446` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/proof/review-proof/layout-review.md:531` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/proof/review-proof/layout-review.md:614` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/proof/review-proof/parts-specification.yaml:119` | 22 pF | c | another board's record |
| `hardware/proof/review-proof/parts-specification.yaml:125` | 22 pF | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:49` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:218` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:256` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:307` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:473` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:483` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case-record.md:694` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/params.yaml:113` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/params.yaml:117` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_plate.py:452` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_record.py:1043` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:313` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:315` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:324` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:397` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:403` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:404` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:405` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:421` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:436` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:455` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:457` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:472` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/case/tests/test_case_tray_fixing.py:477` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/circuit-proof.md:24` | 67 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/circuit-proof.md:208` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/constraints-figures.md:12` | 85 mm, 67 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/fabrication-notes.md:75` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/independent-review.md:756` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/heater-wall-board/independent-review.md:892` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/heater-wall-board/open-items.md:89` | 67 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/open-items.md:124` | 85 mm | c | another board's record |
| `hardware/sunbeam-em7000/heater-wall-board/owner-sign-off.md:67` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/heater-wall-board/owner-sign-off.md:127` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:247` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:307` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:330` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:369` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:372` | 1.77 x | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:378` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:385` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:445` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:557` | 8 ns | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/D_margins.py:98` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_amc_front_end.log:25` | 1.77 x | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_spi_bus.log:21` | 8 ns | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_spi_bus.py:55` | 8 ns | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_wt_hx711.log:10` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_wt_hx711.log:28` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_wt_hx711.log:29` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_wt_hx711.py:6` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_wt_hx711.py:19` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_wt_hx711.py:45` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_zc_delay_gen.py:10` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/E_zc_delay_gen.py:24` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-proof/b_oscillators.log:3` | 9.8 pF | c | redone mean stray (5.5 + 4.1 + 2 x 5 pF pin) / 2, generated by the script from the redone strays |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:88` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:250` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:596` | 1.77 x | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:624` | 1.77 x | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/circuit-verdicts.md:664` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/independent-review.md:1162` | 12.6 pF | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-plan.md:9` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/layout-review.md:2101` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:2244` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:3970` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:4095` | 24.2 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:4100` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:4103` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5297` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5298` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5422` | 10.3 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5729` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5835` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5939` | 3.7 uV | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5987` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6087` | 3.7 uV | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6135` | 85 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6321` | 24.2 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/open-items.md:193` | 1.77 x | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/open-items.md:231` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/owner-sign-off.md:79` | 300 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/owner-sign-off.md:122` | 3.7 uV | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/owner-sign-off.md:143` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/pin-limits.yaml:150` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/pin-limits.yaml:1392` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:3299` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:4417` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:5594` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:5931` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6389` | 8 ns | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6470` | 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6471` | 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6564` | 1.4 ohm, 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6565` | 1.4 ohm, 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6837` | 67 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6851` | 69 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6917` | 69 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:6921` | 67 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7229` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7230` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7234` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7235` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7650` | 1.4 ohm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7651` | 1.4 ohm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7768` | 8 ns | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7849` | 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7850` | 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7943` | 1.4 ohm, 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:7944` | 1.4 ohm, 88 % | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:8199` | 22 pF | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:8226` | 69 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:8302` | 69 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:8306` | 67 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:8308` | 69 mm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:8934` | 19.6 pF | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:9936` | 1.4 ohm | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/schematic-review.md:10264` | 0.5[-–— ]*to?[-–— ]*1.4 V, 4.1 to 4.7 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/signal-study.md:27` | 1.4 ohm | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/signal-study.md:56` | 88 % | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/signal-study.md:144` | 1.4 ohm | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/signal-study.md:146` | 1.4 ohm | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/signal-study.md:157` | 1.4 ohm, 71 MHz | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/signal-study.md:159` | 1.4 ohm | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/signal-study.md:183` | 1.4 ohm | c | the redone study itself; a redone figure or the yardstick that equals a v1 number |
| `hardware/sunbeam-em7000/main-board/traceability.md:45` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/separation-basis.yaml:695` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/separation-basis.yaml:704` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/separation-basis.yaml:724` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/separation-basis.yaml:744` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/sunbeam-em7000/separation-basis.yaml:754` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/tools/tests/fixtures/review_answers/answers.json:22` | 67 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/tools/tests/test_separation_basis_record.py:1171` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/tools/tests/test_separation_basis_record.py:1573` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `hardware/tools/tests/test_separation_basis_record.py:1574` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/decisions/DEC-MAIN-BOARD-RESIDUAL-RISKS-ACCEPTED-BY-OWNER.req.yaml:9` | 10.3 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/decisions/DEC-MAIN-BOARD-TWO-MAINS-NETS-ARE-ROUTED-ON-IN3.req.yaml:11` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/decisions/DEC-MAIN-BOARD-TWO-MAINS-NETS-ARE-ROUTED-ON-IN3.req.yaml:17` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/decisions/DEC-SCHEMATIC-REVIEW-FINDINGS-CARRIED-BY-OWNER.req.yaml:51` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/deliverables/SOL-HW-HEATER-WALL-BOARD-TRAY-FIXING-SEATS-AND-HOLDS-THE-TRAY-THROUGH-REPEATED-REMOVAL.C8.req.yaml:9` | 85 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/deliverables/SOL-HW-HEATER-WALL-BOARD-TRAY-FIXING-SEATS-AND-HOLDS-THE-TRAY-THROUGH-REPEATED-REMOVAL.req.yaml:10` | 85 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/deliverables/SOL-HW-HEATER-WALL-BOARD-TRAY-FIXING-SEATS-AND-HOLDS-THE-TRAY-THROUGH-REPEATED-REMOVAL.req.yaml:16` | 85 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/deliverables/SOL-MAIN-BOARD-NET-PAIR-EXCEPTIONS-DRAFTED.req.yaml:24` | 1.2 V | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/deliverables/SOL-TRIAC-THERMAL-JUDGEMENT-STANDS-FOR-THE-BAR-THE-CASE-TAKES.req.yaml:8` | 85 mm | c | unrelated quantity of another circuit or record (not taken from the study) |
| `specs/evidence/EV-SOL-BOARD-LAYOUT-WORKMANSHIP-ITEMS-C4-DEMONSTRATION.req.yaml:259` | 22 pF | b | dated review, sign-off or evidence record |
| `specs/evidence/EV-SOL-HW-HEATER-WALL-BOARD-PROVEN-AND-LAID-OUT-C8-ANALYSIS.req.yaml:21` | 67 mm | b | dated review, sign-off or evidence record |
| `specs/evidence/EV-SOL-MAIN-BOARD-SHORT-STOCK-FERRITE-BEADS-AND-ZERO-CROSS-RESISTORS-TAKE-STOCKED-PARTS.C3-INSPECTION.req.yaml:15` | 1.2 V | b | dated review, sign-off or evidence record |
| `hardware/sunbeam-em7000/main-board/owner-sign-off.md:122` | 0.013 pF per mm, 0.37 pC, 3.7 uV, 0.7 nV, 70 nV | b | owner sign-off entry S-90, dated; its live restatement in `layout-plan.md` GROUND-2 was amended earlier on this branch |
| `hardware/sunbeam-em7000/main-board/layout-review.md:5939` | 0.013 pF per mm, 0.55 pC, 3.7 uV, 70 nV | b | dated review record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6042` | 70 nV | b | dated review record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6087` | 3.7 uV, 70 nV | b | dated review record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6173` | 70 nV | b | dated review record |
| `hardware/sunbeam-em7000/main-board/layout-review.md:6175` | 0.013 pF per mm | b | dated review record |
| `specs/evidence/EV-SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT-C7-INSPECTION.req.yaml:24` | 70 nV | b | evidence of a finished solution |
| `hardware/sunbeam-em7000/main-board/circuit-proof.md:301` | 2.18 mm | c | a SOT-323 courtyard dimension |

## Claims added with the maker's driver corner

The claims of `signal-study.md` made when the SPI3 overshoot was graded on the controller maker's IBIS model, each with what backs it. The figures are those of the study as it stands, with 68 ohm in each branch to the converters (R655 and R656).

| Claim | Backed by |
|---|---|
| Source archive, file, model, revision, date and hashes; the LQFP100 file's missing 3.3 V entry and the sibling packages' mapping | `ibis-low-speed.yaml` (`source`, `model`) |
| Speed Low: edge 8.94 ns, 7.0 ohm, package 6.6 and 6.1 nH; fastest speed: edge 0.751 ns behind the same output resistance and package | `ibis-low-speed.yaml` and `ibis-fastest-speed.yaml` (`ramp`, `output_resistance`, `package_pins`, `driver_corner`); `test_signal_study_ibis_corner.py` holds each corner to the extracted figures and the decks to the corners |
| Pins U620, U621: worst 0.0033 V at speed Low and 0.0883 V at the fastest speed | `figures.json` `{sck,mosi}.h*.{ibis,fastest}.clamp*.U62[01].*`; `results.md`; `test_signal_study_ibis_corner.py` |
| AMC pins 0.10 V and pads 0.10 V at speed Low, 1.00 V and 1.04 V at the fastest speed; no re-crossing | `figures.json` `*.{ibis,fastest}.clamp*.U601.*`, `*.R61[01].1.*`; `results.md`; `test_signal_study_ibis_corner.py` |
| Swept pad figures: 0.23 V at the 1 ns, 15 ohm corner and 0.00 V at every slower or weaker one | `figures.json` `*.R61[01].1.*`; `results.md` section 2; `test_signal_study_ibis_corner.py` |
| Resolved by analysis; C21's scope reading no longer closes it | REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7; the figures above against the 0.3 V of DEL-HW-BRING-UP.C21 and the MAX31865 absolute maximum of DVDD + 0.3 V (that criterion's 0.3 V limit is not changed) |
| The verdict on the converters' pins holds at any pin speed; the mains measurement chip's pins need speed Low, which the firmware sets | the fastest-speed figures above; `firmware/src/hw/stm32/hw_stm32.c`; DEL-HW-MAIN-BOARD-DESIGNED.C30 |
| HX711 supply capacitors are a known, closed finding | `independent-review.md` row M58 (owner, 2026-12-01) |

### Absence claims, each searched in the repository

Every statement that something is not published, unknown, absent or required by nothing, in `signal-study.md`, this record and the graph nodes this change touches, held against `git grep` for the part, the figure and the datasheet, the board file and `query`/`show` on the graph. A claim about a maker's sheet is held only to what the repository records of that sheet.

| Claim | Searched | Result |
|---|---|---|
| MAX31865 pin overshoot rating not in the repository, or not published (study sections 2 and 8 and bottom line; the damping leaf and its C2) | `pin-limits.yaml`, `schematic-review.md` | **False, corrected**: digital pins -0.3 V to DVDD + 0.3 V (19-6478 Rev 3) |
| Thermistor values not in the repository | `connector-pinouts.md`, `open-items.md`, `circuit-proof.md` | **False in part, corrected**: R25 and the divider recorded; beta and tolerance class are not |
| No lower bound on the controller's output impedance | `ibis-low-speed.yaml` | **False, corrected**: no datasheet bound; the IBIS model gives 7.0 ohm at Low |
| DC-bias loss of capacitors not in the repository | `circuit-proof.md`, `parts-specification.yaml`, `open-items.md` | **False in part, corrected**: the 22 uF output capacitors' plot is recorded |
| There is no weight requirement (study section 4; DEL-HW-BRING-UP.C21) | `query`, REQ-GRAVIMETRIC-ENDPOINT-001, REQ-DELIVERY-FIDELITY-001 | **False, corrected**: a weight endpoint is required; no figure for its accuracy |
| No declared accuracy for the supply current | `circuit-proof.md` E1.5, REQ-MEASUREMENT-001, DEL-HW-BRING-UP.C22 | **Overstated, corrected**: no requirement figure; C22 holds the calibrated channel to 1.6 % |
| No accuracy declared for the in-stream probes | `circuit-proof.md` E3.1, REQ-MEASUREMENT-001, REQ-DELIVERY-FIDELITY-001 | **Overstated, corrected** to the board records, which give none |
| No criterion requires a reading of the supply nodes of section 5 | DEL-HW-BRING-UP criteria, `open-items.md`, `bring-up-provision.md` | **False in part, corrected**: TP206, TP302 and the 5 V ripple rows are read, not DCDC_OUT, HLDO_OUT or +3V3A noise |
| C21's limit is "not amended here" (this record) | `git diff` of DEL-HW-BRING-UP.C21 | **False, corrected**: its margins are amended, its 0.3 V is not |
| The re-run left the supply-impedance figures inside every limit (DEC-MAIN-BOARD-3V3-RAIL-IS-A-POUR-ON-IN2) | study sections 5 and 6 | **False, corrected**: the model cannot grade the 50 mV ripple limit |
| No stackup heights in the board file or the repository; controlled impedance not asked | board file, `manufacturer-limits.yaml`, `design-rules.md`, `fabrication-notes.md`, `docs/board-manufacturer-jlcpcb.md` | holds |
| No published minimum edge time for the controller; the maker's IBIS file not committed; LQFP100 lists no 3.3 V model for the two pins | `serial_bus_settings.py`, `git ls-files`, `ibis-low-speed.yaml` | holds |
| Neither slave's sheet figure for its output edge | `circuit-proof.md`, `E_spi_bus.py` | holds (none recorded) |
| HX711 noise, supply rejection and transient current not in the repository | `git grep` HX711, PSRR, noise | holds |
| Controller transient current not in the repository | `git grep`, `circuit-proof.md` budget | holds |
| IRM-20 switching frequency not in the repository | `circuit-proof.md` U301 row; the 65 kHz in `mains-inlet-protection.md` is the IRM-10-5's | holds |
| Converter internal regulator figures and ferrite impedance below 100 MHz not in the repository | `git grep` FCM1608KF (600 ohm at 100 MHz and DC resistance only) | holds |
| Capacitor ESL not in the repository | `git grep -w ESL` | holds |
| Crystal motional capacitance not in the repository; Y402 shunt capacitance maximum not stated | `git grep`, `open-items.md` M3 | holds |
| No requirement on the real-time clock (study; C21; the bring-up readings leaf) | `query` real-time clock | holds |
| No test point on SCK, MOSI, +3V3 or the 32.768 kHz crystal; TP603 to TP608 removed | board file, `bring-up-provision.md` | holds |
| The earlier study's scripts and outputs were never committed | `git ls-tree` at c25f3af6 | holds |
| C25 states no number for the load-cell noise; no criterion reads the amplifiers' supply pins or isolates the shunt pickup | `show` DEL-HW-BRING-UP.C21, C22, C25 | holds |
| No phase angle and no C409 distance in the redone study | `signal-study.md` | holds |
| No weight accuracy for the 100 ppm limit to come from ("no requirement stating one") | as the weight row above | holds |

