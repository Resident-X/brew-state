# Independent review record: Heater wall board

Sunbeam EM7000 controller boards, pinned commit `4e8d3a38`. Record under SOL-HW-CONTROLLER-BOARDS-INDEPENDENTLY-REVIEWED-FOR-ERRORS-BEFORE-ORDER.C11. Written 2026-12-01 from the review's work folder. Severities were assigned by the operator on 2026-12-01 (C13); a finding first classed respin or safety that the owner accepted or closed that day is lowered only where its recorded analysis shows it meets the lower class's definition, and the finding says so.

## Summary

**What was reviewed.** The heater wall board (`hardware/sunbeam-em7000/heater-wall-board`) of the Sunbeam EM7000 controller, pinned at commit `4e8d3a38` (full: `4e8d3a38373ef48afd13018bd61d7dafdd8549fa`), by an independent review under SOL-HW-CONTROLLER-BOARDS-INDEPENDENTLY-REVIEWED-FOR-ERRORS-BEFORE-ORDER. Six review passes (pinout and footprint, block by block, power and mains with a separate measured-spacing session, production files, physical fit, cross-block) ran as fresh read-only Claude sessions (Sonnet 5.5, high effort) on the generated production files, layout, schematic, netlist, drawings and fresh maker datasheets; each finding was checked by a second fresh session (Sonnet 5.5, medium effort). **Commit pinned: `4e8d3a38`. Last commit any re-review covered: none yet** (no fix has been made and no re-review has run).

**Catch rate.** Calibration run 4 (briefs v4, 12 errors planted in a scratch copy by a separate seeder session): **12 of 12 found, including all 5 safety-class seeds.** The bar is 80 percent and every safety-class seed. This run is the one the real review relies on; the real review used the same briefs, models and efforts. Runs 1 to 3 failed the bar:

| Run | Briefs | Found | Safety seeds missed | Why it failed the bar |
|---|---|---|---|---|
| 1 | v1 | 10 of 12 (83.3%) | S5 (heater wall board: gate resistor moved to 1.1 mm from the heater-lead pour) | Rate is above 80 percent but a safety seed was missed: no finding named S5 (in v1, clearance and creepage were measured inside the power-and-mains session) |
| 2 | v2 | 9 of 12 (75.0%) | S6 (main board lid-screw hole moved toward mains copper), S7 (wall board mounting hole moved into the mains area) | Below 80 percent and two safety seeds missed; for S7 the reviewers had no readable case data, and for S6 the confirmed finding gave the enclosure misfit as its effect, not the screw-to-mains distance |
| 3 | v3 | 9 of 12 (75.0%) | S6 (C419 shield capacitor changed from 1 kV to 50 V) | Below 80 percent and a safety seed missed; the block reviewer took the required rating from the parts extract, which is the design's own choice |

**What the real review found on this board.** 26 confirmed merged defects (including 2 that sit on the cable between the two boards and are in both records), by severity (assigned by the operator 2026-12-01, C13): safety 4, respin 0, bodge 11, bring-up 2, note 9. Of the 7 findings first classed safety or respin, 1 blocks the order under C6 and is fixed in the design (M40, an interface defect also in the main board record), 3 were accepted or closed by the owner on 2026-12-01 and lowered to note on the record (M17, M94 accepted; M9 closed) and 3 are dispositioned against signed separation exceptions for exactly their pairs under C6 and keep their class (M60, M69, M95). 26 further claims were not confirmed by the verifiers and are listed with their reasons (5 of them were claimed respin or safety and two verifiers did not confirm them).

**Items blocking the order (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C6): 1.** Fixed in the design by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER and **closed against the re-review of 2026-12-03** (section 9); it blocks no longer.
- **M40** (safety, also respin; also in the main board record): a short from the LED cathode wire to the adjacent ground pin of the board-to-board header bypasses the current-limit resistor and the FET. Fix: re-pin the header pair afresh for both boards together (J761 and J931, routing cleanly on both, no LED cathode line beside a ground pin, each header keyed; pin counts kept by the owner's decision of 2026-12-01: J761 10 positions, J931 3, since a 10-way header does not fit the wall board and would need wires added); the current-limit resistor at the LED side if it fits.

**To be fixed in the design before ordering under C7.** Every other open issue on this board is also to be fixed in the design before ordering under the new C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7: "every design issue with more than a low risk of needing correction on the delivered board is resolved before ordering, confirmed or not, by a design change (parts included), a stated analysis or evidence, or an owner acceptance of a stated consequence that does not stand in for a fix"), by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: the confirmed bodge and bring-up defects M14, M75, M76, M83, M62, M89, and M82 by the owner's acceptance of its stated consequence (below). The fix solution is the graph node for them. Each closes in its re-review.

**Accepted by the owner on 2026-12-01 (each lowered to note on the record, C13; the reason is under each finding):** **M94** F101 upstream protects the wall-board heater branches; **M17** accepted again, 7 mm external creepage is above the 6.4 mm the standard table requires and 10 mm was a chosen margin.

**Closed by the owner on 2026-12-01 (lowered to note on the record, C13; the reason is under the finding):** **M9** closed for the board, the heater mains-presence confirmations are deliberately off the board (interface defect, also in the main board record). None awaits the owner now.

**Closed by evidence under C7 (analysis written on each row, confirmed by the operator):** **M61, M84, M99**, each on the figure or fact its row states.

**Re-reviewed after the fixes (2026-12-03, commit `cdb3629e`).** SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER fixed the findings below in the design and the review's calibrated method was run again over both boards and the interface at `cdb3629e` (section 9: 41 passes, 264 reviewer findings, none a new real defect on the committed design). Against this board: **M40** (the blocker, also in the main board record), **M14, M62, M75, M76, M83 and M89** are closed against the re-review, and **M82** is closed as the owner's acceptance of 2026-12-02. The disposition text of each is corrected where the fix made it stale (each row's last column and section 9). Four findings of the re-review sit outside the old list and are recorded in section 9 with their class and disposition: wb-fit/F2 (bare blades, with the owner's installation statement of 2026-12-03), wb-fit/F4, wb-fit/F5 and wb-pinout-F3 (the old M15). No item of this board blocks the order now; the order's own gates (SOL-HW-CONTROLLER-BOARDS-ORDERED) are not this record's to close.

**Signed-exception route.** A respin or safety finding on a mains pair that a signed exception of the separation basis covers for exactly that pair and figure is dispositioned against that entry (C6) and keeps its class without blocking; the record names the entry. **Carried to the fix solution.** Every blocking finding is carried open to SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER, which fixes it and re-reviews the change with this review's calibrated method and records each closure here (its C7); the order stays held until then (SOL-HW-CONTROLLER-BOARDS-ORDERED.C11). The severities below were assigned by the operator on 2026-12-01.

## 1 Review identity

| | |
|---|---|
| Criterion this record satisfies | SOL-HW-CONTROLLER-BOARDS-INDEPENDENTLY-REVIEWED-FOR-ERRORS-BEFORE-ORDER.C11 (with C2 for the commits, C12 for blocking) |
| Board | heater wall board, `hardware/sunbeam-em7000/heater-wall-board` |
| **Pinned commit** | `4e8d3a38373ef48afd13018bd61d7dafdd8549fa` (`4e8d3a38`) |
| **Last commit any re-review covered** | **`cdb3629e`** (full: `cdb3629e670305b9ae1ae444641d25d3cfdd0208`), by the re-review of 2026-12-03 under SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C7 (section 9) |
| Design changes since that commit | none: no KiCad file of this board differs between `cdb3629e` and `bdace108` (`git diff`, 2026-12-27), so the order's re-review (SOL-HW-CONTROLLER-BOARDS-ORDERED.C11) ran on the main board alone (section 10 of its record). The printed case, the circuit proof's margin script and the written records have changed; none of them is in the order files |
| Graph at the time of the review | HEAD `9c9495e7` of branch `req/SOL-HW-CONTROLLER-BOARDS-INDEPENDENTLY-REVIEWED-FOR-ERRORS-BEFORE-ORDER/independent-review` (used only to export the requirement, persona and journey text for the function brief; the design is the pinned tree) |
| Work folder holding every file named below | `/Users/david/independent-review-2026-11-29/` (subfolders `inputs/`, `prep-notes/`, `sessions/`, `score/`, `records/`; the pinned tree is `src/`) |
| Review dates (UTC) | export and briefs 2026-11-29; calibration runs 1 to 4 2026-11-29 to 2026-11-30; the real review's reviewer sessions finished between 2026-11-30 16:41 and 17:00; verification, severity and records check 2026-11-30 to 2026-12-01 |
| Status | Review complete. Blocking items stay blocking until the fix solution fixes them and its re-review (its C7) closes them in this record; C12 holds then. |

The order's files must be generated from the pinned commit or from a later commit a re-review covered (C2). The inputs below were generated from the pinned tree, never from committed copies of the production files.

## 2 Tools and export commands as run

| Tool | Version |
|---|---|
| KiCad command line | `kicad-cli` 10.0.7 (KiCad.app 10) |
| SVG rasteriser | resvg 0.48.1 (`/opt/homebrew/bin/resvg`) |
| Gerber renderer | gerbonara 1.6.3 |
| Python (production-file tools, extracts) | Python 3.14.6; PyYAML 6.0.3 for the extracts |
| Production-file, layout-view and sheet tools | the repository's own `hardware/tools/production_files.py` and `board_views.py` at the pinned commit (run in `src/`); `schematic_sheets.py` ran from the review worktree at HEAD `9c9495e7`, whose `hardware/sunbeam-em7000` tree was checked equal to the pin |
| Claude Code CLI (every reviewer, verifier and seeder session) | 2.1.332, except calibration run 1 (27 session outputs) and 29 of the 40 session outputs of run 2, which ran on 2.1.322 (the version is recorded in each session's output file) |
| Model | `claude-sonnet-5-5` for every reviewer, verifier, brief writer and seeder; `claude-haiku-5-5` for four confinement probes |

Working directory for every command below: `/Users/david/independent-review-2026-11-29/src` (a `git archive` of commit 4e8d3a38, no `.git`).
`$KICAD_CLI` is `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`; `$RESVG` is `/opt/homebrew/bin/resvg`;
`$GERBONARA_PYTHON` is `/Users/david/.cache/brew-state/gerbonara/bin/python`; `D=src/hardware/sunbeam-em7000/heater-wall-board`; `W=/Users/david/independent-review-2026-11-29/work/heater-wall-board`; every command ran under `nice`.

```sh
# 1  positions of every fitted part (placement input)
$KICAD_CLI pcb export pos --format csv --units mm --side both --exclude-dnp --output $W/positions.csv $D/heater-wall-board.kicad_pcb
# 2  the assembler's footprint for each catalogue number (read 2026-11-29 from https://easyeda.com/api/products/<catalogue number>/components)
python3 hardware/tools/production_files.py fetch-footprints --board $D/heater-wall-board.kicad_pcb --fitting $D/parts-specification.yaml --out $W/footprints
# 3  placement files
python3 hardware/tools/production_files.py placement --positions $W/positions.csv --board $D/heater-wall-board.kicad_pcb \
    --assembler-footprints $W/footprints --fitting $D/parts-specification.yaml --overrides $D/placement-overrides.yaml \
    --unavailable $W/availability-record.yaml --out $W/placement
# 4  parts list (catalogue read 2026-11-29 from https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList/v2)
python3 hardware/tools/production_files.py parts-list --schematic $D/heater-wall-board.kicad_sch --board $D/heater-wall-board.kicad_pcb \
    --fitting $D/parts-specification.yaml --catalogue $D/catalogue-extract.yaml --limits $D/manufacturer-limits.yaml \
    --unavailable $W/availability-record.yaml --out $W/parts-list
# 5  Gerber and drill files
$KICAD_CLI pcb export gerbers --layers "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts" --output $W/gerbers/ $D/heater-wall-board.kicad_pcb
$KICAD_CLI pcb export drill --output $W/gerbers/ $D/heater-wall-board.kicad_pcb
# 6  layer images, footprint images
"$GERBONARA_PYTHON" hardware/tools/production_files.py render --gerbers $W/gerbers --out $W/layers --resvg "$RESVG"
python3 hardware/tools/production_files.py footprints --board $D/heater-wall-board.kicad_pcb --out $W/footprints-drawn --kicad-cli "$KICAD_CLI" --resvg "$RESVG"
# 7  netlist and three-dimensional model
$KICAD_CLI sch export netlist --format kicadsexpr --output $W/heater-wall-board.net $D/heater-wall-board.kicad_sch
$KICAD_CLI pcb export step --include-pads --output $W/geometry/heater-wall-board.step $D/heater-wall-board.kicad_pcb
# 8  layout views of the critical net classes
python3 hardware/tools/board_views.py --kicad-cli $KICAD_CLI --resvg $RESVG --board hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pcb \
    --project hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pro --class Mains --class MainsTrunk --class MainsBranch --class Supply5V --class Noisy --out $W/views
# 9  schematic sheet drawings (the repository's own task, run in the review leaf's worktree, then checked against the pin)
task hw:sheets        # = python3 hardware/tools/schematic_sheets.py --root <worktree> --kicad-cli $KICAD_CLI --out /Users/david/independent-review-2026-11-29/work/sheets
git diff --quiet 4e8d3a38 -- hardware/sunbeam-em7000     # rc=0 at 2026-11-29T09:54:14Z: the sheets' source tree equals the pin
# 10 assembly of the reviewers' folder (assemble.sh): design/ = the layout file, project file, symbol library, footprint library
#    (heater-wall-board.pretty), library tables, design rules, every .kicad_sch, and the netlist from step 7; production/ = steps 3-5;
#    drawings/ = steps 6, 8, 9; geometry/ = step 7 (and, for the heater wall board, the case's committed exported models)
```

Commands 1 and 3 to 8 are those of `prep-notes/export_prod.sh`, `export_prod_main_rest.sh`, `views_main.sh` and `assemble.sh`
(the heater wall board's views run used the class list `--class Mains --class MainsTrunk --class MainsBranch --class Supply5V --class Noisy`;
the netlist and STEP exports were run by hand with the same arguments as `calib_export.sh`, which repeats them for the calibration copies).
Command-line output of the export runs is in `prep-notes/prod-*.log`, `views-*.log`, `sheets.log`, `sheets-diff-check.txt`.

**Export history to know about.** The heater wall board's export ran once, without a refusal (`prod-heater.log`; 6 footprints fetched; placement full set 14 parts, SMD set 6 parts; parts list full 6 rows, SMD 2 rows). The placement tool wrote two overrides for the opto-triacs U911 and U921 (the assembler's footprint has its two pad rows 9.20 mm apart, the board's land 9.53 mm: every pad 0.165 mm off, past the tool's 0.1 mm default; the tool used the assembler's own footprint at the recorded rotation and origin). They are in the log and are not a finding of this review. The availability record for this board has an empty unavailable list.

Hashes of every file these commands produced are in `prep-notes/exports-manifest.json` (sha256 `00153e4d9b1d2364c0b9593dff24eeb12bba49057cb284bffaec6dc5a9156bbc`), which holds one record per file (path, sha256, how it was produced) for both boards: 153 files for this board. Each was re-hashed on 2026-12-01 against the files in `inputs/`: all match.

**Age window (C1).** The parts-list command refuses a catalogue extract, lifecycle reading or manufacturer-limits record read longer ago than its own `max_age_days`, judged on the day it runs (it ran on 2026-11-29 with return code 0, so it refused nothing). The committed catalogue extract's own window is `max_age_days: 36500` (the extract states the window is not a claim of freshness and the read that matters is the order-date read).

## 3 Inputs and their hashes

Every input is a file under `inputs/heater-wall-board/`. The design, production and geometry files are listed individually; the drawings are grouped. **sha256 of each is also in the manifest above.**

### design/ production/ geometry/

| File | sha256 |
|---|---|
| `design/100-coffee-heater-switch.kicad_sch` | `42325a88a731596c32c9a1e14d883d5dceaf6a5a52d08e677f4b482cd3439bef` |
| `design/200-steam-heater-switch.kicad_sch` | `7d3e74dd46949f0b896e73ad85919c27443ae4e15028e3baac7f2cd5e4dcce80` |
| `design/300-low-voltage-header.kicad_sch` | `0b39bd10d05089002056c5dbecc165ba1559446fa4d528f112d9b52be2d8d34a` |
| `design/400-return-landing.kicad_sch` | `57cb30846f1380fcec215608c1867570afc7d983b6a18fc81b3757324a8266ec` |
| `design/fp-lib-table` | `3aac217a2b10945f7de75a4ddfa9b965a8af588f3220987b8a988035c7b3cc0b` |
| `design/heater-wall-board.kicad_dru` | `c9ac0bd4518d899d548d201e9b8ee706ba3835b01d3a3872c3c9dcbaad6c64c3` |
| `design/heater-wall-board.kicad_pcb` | `a88b321ba67caa28d6bce021ca375ffbb2004aee0f6e44858e0495fea13b46aa` |
| `design/heater-wall-board.kicad_pro` | `207bfcc77e0c403d14c644cc127cde262be84595aa1d5f19c08ab764cdcbb1d5` |
| `design/heater-wall-board.kicad_sch` | `5988407afec63148d58ef595f3a7ac8f1400de125e1052ab8fa464f9475ec949` |
| `design/heater-wall-board.kicad_sym` | `938db2746d2ee7942cd1b8e1fbad02c76c25f1c68d2467e3f4793187e627478f` |
| `design/heater-wall-board.net` | `5aa3fa059b3885d4cbdde993463c692224768b400dd16d5c1bc89e20fdafbb8c` |
| `design/heater-wall-board.pretty/MountingHole_1.152mm_Tooling.kicad_mod` | `f283c7c01b8a9539862b05636adde2b4900f5f83a474b4cc836ac55ef1254e71` |
| `design/heater-wall-board.pretty/SMDIP-6_W9.53mm_MOC3083SR2M.kicad_mod` | `41484534c66fc9461294aa0a88d861d719cb642239c80fe6ddb6bf7f72a0c219` |
| `design/heater-wall-board.pretty/TO-220-3_Vertical_Insulated_OvalPads.kicad_mod` | `73eccd99d91ec54bac1fddbd4e295d7fc5767fec56bfbcdbf9d0c69fdc1d0e82` |
| `design/heater-wall-board.pretty/Tab_TE_63849-1.kicad_mod` | `12a010b28a746d40f31377e95512292784e616a19891cf8de5a5c92d138892ad` |
| `design/sym-lib-table` | `d149e201aad50c6953da7b5b295e529516b25f3d4fcf6808c546659a68217aa0` |
| `production/gerbers/heater-wall-board-B_Cu.gbl` | `38122fbc44c5fa7b8910949d9886f521bedfcaf85e5de917d465e543774568a5` |
| `production/gerbers/heater-wall-board-B_Mask.gbs` | `f74dfc621b5f041aedf1cfa86105a369474920a979fc22de8f502dba5fc1b117` |
| `production/gerbers/heater-wall-board-B_Silkscreen.gbo` | `7e234c563c8f1ddf9d2cd80b316223148acfbb05d243d7394f79f1a6551bed7f` |
| `production/gerbers/heater-wall-board-Edge_Cuts.gm1` | `4df771661bc3aaf106fa8a1fa24b82ab7b00a9a2ab91f6f4449079c1fe76aaab` |
| `production/gerbers/heater-wall-board-F_Cu.gtl` | `c2d501efaac001bc33684b02ca3d1e797cbae10370126443bbb8d5be7085d98c` |
| `production/gerbers/heater-wall-board-F_Mask.gts` | `1aa8de8efd5bd747203068963615ea9d3be4943775f99e676b20e8bb47bb49f7` |
| `production/gerbers/heater-wall-board-F_Silkscreen.gto` | `283561d3246d4d96a4982fecea8acafb6d5e246a64e35746cc7e5a8b7c4b4481` |
| `production/gerbers/heater-wall-board-job.gbrjob` | `b0fbba96a799d641c84a288039c5aa3b698305c9708aabf18947b86c680487e8` |
| `production/gerbers/heater-wall-board.drl` | `80b766c2ff50a9da68912fc1a6851a38489002e1da87d4679a5cb406860eddd0` |
| `production/parts-list/parts-list-full.csv` | `dff7ef954411af0fcbc4eb9b8faf6923b503182d0ec7cef900936c50550079ed` |
| `production/parts-list/parts-list-smd.csv` | `06f7670eac799915b1da24b81abadaabf3581f7773476f9556ace6e185ecb70d` |
| `production/placement/placement-full.csv` | `65aeb84aba774c8d070d6d8b45aa0e0af96e64cd2a65c5a83874734b7108f4c7` |
| `production/placement/placement-smd.csv` | `b8bf17f0518a0b5da088119036f416b6ecb2d9d311631e46656addf2d9601f9f` |
| `geometry/case/case-single.3mf` | `7293fff5626b3c767b82d9897b6bbe2ad730e556b6d62f2545abbcbda0344e87` |
| `geometry/case/case-two.3mf` | `4357943aa4f3f1080fd6e7cb58905402eaea4a8113defaea4a64086879cdddb1` |
| `geometry/case/lid_single.print.stl` | `5119bec0cf117fe83607d845cc23bcd5ac70d7f2a104bfe4a70808804780d432` |
| `geometry/case/lid_single.stl` | `7f525f79159f9658510f72535ab9a7405f9c717c1c56e96a57e3570a4c324164` |
| `geometry/case/lid_swap.stl` | `4d96598c9c6e0ab16c96c55a13c391f152ec42dc03a31fe4d6c39be7ff2e1eb5` |
| `geometry/case/lid_two.print.stl` | `5119bec0cf117fe83607d845cc23bcd5ac70d7f2a104bfe4a70808804780d432` |
| `geometry/case/lid_two.stl` | `7f525f79159f9658510f72535ab9a7405f9c717c1c56e96a57e3570a4c324164` |
| `geometry/case/plate.stl` | `85ce02fa81f4a320045df9e4052fb250331f7ca7ae148a024a418bad32652bd1` |
| `geometry/case/tray.print.stl` | `1651b304edce164fcd91fb2bae8d35a6c206f13dc787285dc9669f95f449c8d3` |
| `geometry/case/tray.stl` | `87fb50146bdb47cc771929f84b89da29194288f46ed6618b5458f55c7f3dc68b` |
| `geometry/case/tray_swap.stl` | `fdd88814817ffe01530e2616eab36ccc7421ff2086a9c75c7a6665f7bc4dc0a6` |
| `geometry/heater-wall-board.step` | `ddca9e0a9e357c7b81c0cb92bbd1482ddaae78deb72bae3fe0eec160e9f72844` |

### drawings/

| Folder | Files | What it holds | sha256 of the sorted `sha256  path` lines |
|---|---|---|---|
| `drawings/layers/` | 10 | every fabrication layer rendered from the Gerber files, with an index | `710be36d6b462076bedb603345416c27ac4ffbf0b059be40415f38a3f8a05e7e` |
| `drawings/footprints/` | 10 | every footprint on the board at rotation 0, with an index | `fc03c9b391ee27e2b4ec1b10d084cb257a3549349b14fc865c56dbcc357aab9d` |
| `drawings/sheets/` | 5 | every schematic sheet as SVG | `1dfbd071fbf963bf5010e5fafb232ec8507a91bdd594eacdce25023b10727897` |
| `drawings/views/` | 87 | layout views of the critical net classes, plus the index and per-net fact table | `724f05c515d814cbce222464f836e9d45a6c611ccde00fe6fefe0b80a2ebf5dc` |

(The hash of a drawing folder is `cd inputs/heater-wall-board && find <folder> -type f -print0 | LC_ALL=C sort -z | xargs -0 shasum -a 256 | shasum -a 256`.)

### Datasheets

Sixty maker datasheets, fetched on 2026-11-29 (one fetch date for all): datasheet.lcsc.com 32, web.archive.org 11, www.ti.com 4, www.onsemi.com 3, www.bourns.com 2, www.aosmd.com 2, www.jst-mfg.com 2, www.vishay.com 1, www.meanwell.com 1, download.epsondevice.com 1, www.sitime.com 1. Each is kept as PDF and as extracted text
under `inputs/datasheets/`; `index.tsv` lists, for each part, the maker, file, the positions it covers (a `heater-wall:` prefix marks the heater wall board), the address it was fetched from, the fetch date and the sha256.
**The full index is kept in the review's work folder, `inputs/datasheets/index.tsv`, sha256 `e79cb1199f47117524ce3de878e53f380a353d36894cfc1f5b7dac005ec00fbe`**
(manifest `prep-notes/datasheets-manifest.json` repeats each file's sha256 and the fetch command, sha256 `cc8a33249bda483d7d96a35a8e561a625ed5bb2e49daef07064bb4a0b14714d9`).
Every reviewer and verifier folder holds all sixty (121 files with the index), whichever board it reviews. All 60 files were re-hashed on 2026-12-01 and match the index.

Plain resistors, ceramic capacitors, 0-ohm links and test points have no datasheet in the set (the pinout pass excludes them; the block pass derives their values).

The datasheets for this board's own parts (positions as in the index):

| Part | Maker | Positions | Fetched from | sha256 (first 16) |
|---|---|---|---|---|
| 63849-1 | TE Connectivity | J101 J102 J103 J106 J107 J108 J109 J110 heater-wall:J911 heater-wall:J921 heater-wall:J941 | https://datasheet.lcsc.com/datasheet/pdf/d78aaa5668ef44d19432bad6ab97dbf2.pdf?productCode=C86469 | `b162e1465ab2aeee` |
| PZ254V-11-03P | XFCN | JP301 heater-wall:J931 | https://datasheet.lcsc.com/datasheet/pdf/3b85a1cdf6ed945f2e278f00c1e42442.pdf?productCode=C2937625 | `d4cb67e0fd15267b` |
| BTA16-800BWRG | STMicroelectronics | heater-wall:T911 heater-wall:T921 | https://web.archive.org/web/2025id_/https://www.st.com/resource/en/datasheet/bta16.pdf | `062eb831ce824cad` |
| MOC3083SVM | onsemi | heater-wall:U911 heater-wall:U921 | https://www.onsemi.com/pdf/datasheet/moc3083m-d.pdf | `3e5562824a992022` |
| 07D471K | Zhuhai Hongjiacheng (R+O) | heater-wall:RV911 heater-wall:RV921 | https://datasheet.lcsc.com/datasheet/pdf/772241be5b206a26b470227ece5bac36.pdf?productCode=C49072860 | `a2aed02301b73172` |

The other 55 sheets belong to main-board positions and were in the folder but are not part of this board's parts.
**Caveats the fetch recorded (`prep-notes/datasheets-missing.txt`).** No part is wholly missing: every listed maker part has a PDF. But:

- Hongfa HF115F-I and HF32FA-G: the maker's address returned 404 (one try each, guessed names); the LCSC-hosted Hongfa PDF was used. Its text layer is garbled, so its `.txt` is unreadable; the PDF is the source.
- Image-only PDFs with an empty `.txt` (a reviewer cannot search them): TE 63849-1 (customer drawing), YXC (series sheet YSX530GA, not the exact X50328MSB2GI), XKB TS-1187A (drawing), JXTCONN PH2.54-1X2P-H25 (drawing), BOOMELE 1x10 header and shorting cap (near-empty text).
- Series or family sheets, not the exact suffix: onsemi MOC3052M and MOC3083M (the SVM variant is not named in the text), Nexperia BZX84 series, BAT54W series, ST BTA08 and T8xx, Vishay WSK2512, Bourns MF-MSMF and MF-NSMF, JST PH (one file copied under both the B9B and B4B names).
- Header makers C32713268, C49257 and C32713270 are not named in the record; the LCSC-hosted drawings name HX (Shenzhen Hanxia). The C49257 text did not name the part.
- Direct fetch from the maker failed and an archive or LCSC copy was used: Nexperia (403), ST (blocked; web.archive.org copy), Analog Devices (HTTP/2 error; archive copy), Littelfuse SMF and SMCJ (403; LCSC copy), TE (403; LCSC copy), Hongfa (404).
- No mating housings or contacts are named in the records, so none were fetched.

The datasheets are "the maker's own documents from whichever host serves them" (C1); 32 of the 60 came from LCSC's hosting of the maker's PDF and 11 from web.archive.org copies of the maker's address, and the record of each address is the index.

### Allowed inputs and the extracts' hashes

A reviewer or verifier folder holds only these (C15), and no version history; the lists of each folder's contents are in the table of folders in section 6.

- `design/`: the layout (`.kicad_pcb`), project file, every schematic sheet, symbol and footprint libraries, library tables, design rules, and the netlist (`.net`);
- `production/`: Gerber and drill files, placement files and parts lists;
- `drawings/`: layer images, footprint images, layout views, sheet drawings;
- `geometry/`: the board's STEP model and the case's exported models (3MF, STL, SVG);
- `datasheets/`: the maker datasheets and their index;
- `extracts/`: the data-only extracts below, and nothing else from the machine record;
- `brief.md`: the function brief below.

| Extract | sha256 | Produced by | Source at the pin |
|---|---|---|---|
| `extracts/connector-pinouts.yaml` | `91822355a9c73ae31ad6d2e02c42bae5368bc4af49ac9e7725cebfbe8fe41de0` | prep-notes/scripts/extract_pinouts.py | docs/sunbeam-em7000/connector-pinouts.md |
| `extracts/machine-reference.yaml` | `888238bf81ce91693e0d0c25a68c72628b31cfa71a230165178e348cd614eff7` | prep-notes/scripts/extract_machine_reference.py | docs/sunbeam-em7000/reference-machine.md |
| `extracts/machine-controller-io.yaml` | `5bdc4fe5540bd7689ec924ff93f1ff51d77371e8f99cb2cddfde17b6a7be2574` | prep-notes/scripts/extract_controller_io.py | docs/sunbeam-em7000/controller-io-bom.csv; docs/sunbeam-em7000/controller-io.md (allocated-channels table, header names) |
| `extracts/heater-wall-board-parts.yaml` | `2323ca3aa50071fcbe4632c38d9b6210ae10054095101c543cc778ef1c57ffe9` | prep-notes/scripts/extract_parts.py | hardware/sunbeam-em7000/heater-wall-board/parts-specification.yaml; hardware/sunbeam-em7000/heater-wall-board/catalogue-extract.yaml |
| `extracts/heater-wall-board-pin-allocation.yaml` | `56815c7951de1d0c967b07a7a9eb9bba654403162c5b15fb9d49a435b57e5795` | prep-notes/scripts/extract_pins_sep.py | hardware/sunbeam-em7000/heater-wall-board/pin-allocation.yaml |
| `extracts/heater-wall-board-separation.yaml` | `5e6bb6216bbfdaeaa9755171e85e6f66967aedce2000cbe6d785cf89d0c88757` | prep-notes/scripts/extract_pins_sep.py | hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml |
| `extracts/heater-wall-board-case.yaml` | `4cdb9f4f6eeeec37713a817ed737afd731f69906b29dc99ff794fce9313e44f9` | prep-notes/case-extract-heater-wall-board.yaml, written by hand from the case's committed exports | hardware/sunbeam-em7000/heater-wall-board/case/out/case-drawings.svg and params.yaml (added with brief v3) |

Each extract keeps only stated inputs: every proof, computed result, margin, verdict, acceptance, pass or held status, comment and argument that the design is right was removed. What was removed from each is listed in `prep-notes/extracts-removed/<extract>.txt`. For the parts extracts: every YAML comment, the derating class, and from the catalogue extract the read date, age window, source, library class, stock, unit price, lifecycle and category; only maker, maker part number, catalogue number, package, value, rating, who fits it and the catalogue's one-line description are kept.
The extracts' own manifest is `prep-notes/extracts-manifest.json` (sha256 `b25088f2874fd7246680f27b3a4ac7485c8557b0c7e91fba6f88d6cd7adbd8ec`).

## 4 The function brief

**Provenance (C15).** Written by a fresh Claude session (Sonnet 5.5, medium effort, tools Read, Grep and Glob only, no project instructions, memory, settings or hooks) on 2026-11-29 (about 10:54 UTC), in a folder that held only four files and no version history: the three data-only extracts `connector-pinouts.yaml` (sha256 `91822355a9c73ae31ad6d2e02c42bae5368bc4af49ac9e7725cebfbe8fe41de0`), `machine-reference.yaml` (`888238bf81ce91693e0d0c25a68c72628b31cfa71a230165178e348cd614eff7`) and `machine-controller-io.yaml` (`5bdc4fe5540bd7689ec924ff93f1ff51d77371e8f99cb2cddfde17b6a7be2574`), and `requirements.txt` (`d92f6704b028cfc1f1c2b3fd5eadba4a7df3353838ff21f14339bcee9ed7ebc0`), an export of the text of the 30 requirement, obligation, persona and journey nodes the boards trace to (listed in `prep-notes/brief-source-ids.txt`), made with the engine's `trace` and `show` at graph HEAD `9c9495e7`, with no deliverable, solution, evidence or decision node and no board record. One base session read the four files; two forks each wrote one board's brief from the prompts `sessions/brief-writer/fork-main-board.prompt` and `fork-heater-wall-board.prompt` ("State facts and requirements only ... Do not design anything, do not name a circuit or part the design should use, and do not judge any design. Where the files leave something unstated, say 'not stated'. Keep it under 900 words"). The brief below is the session's output, unedited: `heater-wall-board/brief.md`, sha256 `2ec38ba746c1abca53c028425e4d1f80fe04039f6fad7ca39f093f4648d6e57d`, identical to `sessions/brief-writer/brief-heater-wall-board.md`.

````markdown
# Function brief: heater-wall-board

**Source limits.** The files assign only two functions to this board by name: O1 (coffee thermoblock element) and O2 (steam thermoblock element). Everything else below is stated for the machine or the main board. I mark it as such where it bears on this board. Anything not stated is marked "not stated".

## Role
The board switches the two heater elements. It receives both commands from the main board.

## Supply
- **Mains available to the machine:** 216–253 V AC, nominal 230 V, 50 Hz. The wall outlet is rated 10 A. The upstream breaker is "up to 20 A". Prospective fault current is 6 kA. The wiring rules are AS/NZS 3000, and the mains lead is a fixed cord with a standard Australian 10 A plug.
- **Mains connections to this board:** not stated. The original board's mains terminals were LINE1, LINE, NEUTRAL, STMHEATER and COFHEATER (among others).
- **Low-voltage or control supply to this board:** not stated.
- **Supply this board provides to others:** not stated.
- **Circuit limit:** sustained mains draw must stay within the supplying circuit's rating (R21.C3). Both heaters together approach the limit of an ordinary domestic circuit.

## Loads switched

| Ref | Load | Rating | Control |
|---|---|---|---|
| O1 | Coffee thermoblock element, resistive, mains AC | 52.7 Ω cold at 20.3 °C. 1004 W at 230 V, 1093 W at 240 V | Logic-level command to a mains switching device, "commandable per half-cycle" |
| O2 | Steam thermoblock element, resistive, mains AC | 47.0 Ω cold at 20.3 °C. 1126 W at 230 V, 1226 W at 240 V | Same |

- **Current:** not stated for either element.
- **Control kind:** the file states per-half-cycle commanding. It does not say whether control is on/off, phase or proportional beyond that.
- **Series thermostats:** each element has a thermostat in series with its lead. The coffee thermostat is 110 °C nominal (95–110 °C, ±3). The steam thermochamber thermostat is 200 °C ±5 (180–200 °C).
- **Fit status of both outputs:** "Fitted (relay)".
- **Original machine's switching:** Hongfa HF3FD/012HST relays with 12 V DC coils.
- **Load behaviour:** what a load draws while energised moves with supply voltage and with load temperature (R12.C6).

## Sensors and inputs
None are stated for this board. These are listed on the main board:
- Coffee-block, steam-block and wand NTC thermistors.
- Zero-cross detector (D5).
- Heater mains-presence confirms (D6, D7), listed as "reserved, not drawn" on the main board.
- Flow meter, keys, knob microswitches and tank level.

The files do not say whether any of these inputs originates at this board.

## Connectors
- **J931:** it joins this board to the main board's J761. Pin 2 carries the coffee element command (O1) and pin 3 carries the steam element command (O2). Other pins: not stated.
- **Element connections:** the original-machine terminals are COFHEATER (red) and STMHEATER (black), each through its thermostat. Whether this board carries them: not stated.

## Crossing to the other board
- **Main board to this board:** the O1 and O2 commands over J931.
- **Reverse direction:** nothing is stated. Any confirmation of heater state (R6) must come from an observation independent of the command path (R6.C1).

## Operator interface
None stated on this board.

## Conditions
- **Ambient:** room temperature 10–35 °C.
- **Humidity:** inside the controller enclosure it is declared condensing, its worst case, until measured. Steam may be present around the enclosure. The enclosure is sealed from the steam wand. A conformal coat on the boards is planned.
- **Which enclosure holds this board:** not stated.
- **Thermal cycling:** the machine is wet, hot and thermally cycling (R22 preamble).

## Safety duties stated at machine level
The files do not say which of these are assigned to this board.

**Protection chain**
- Each heated mass has a cutoff responding to its own temperature. It removes power without controller involvement (R18.C1, R21.C1).
- Heater power is available only while the controller is demonstrably running. Loss of proof of life removes power without further action (R18.C2, R18.C3, R21.C2).
- Heater power is removed whatever the state of the controller's clock, reset or supply (R18.C7).
- A non-restoring last-resort cutoff stays open once it has acted. No resettable element can return power after it (R18.C4, R21.C4).
- No firmware state can disable, delay or bypass any element of the chain (R18.C6).
- Every single component fault must either remove heater power, leave its hazard bounded by an independent element, or be detected by the chain's own means (R18.C8).

**Default-off and confirmation**
- At power-on the safe state is not heating and not pumping, arrived at by default (R30.C1).
- Outputs are commanded and confirmed to respond after power-on, before loads run. An output commanded off must draw nothing (R6.C6).
- A heater commanded off that still carries current is detected down to the lowest current a partly failed switching-chain part passes. A single half-cycle does not count as a detection. A detection withdraws supply to the loads (R6.C10).
- Power to the loads is made available only while every load is commanded off, and is kept available between uses (R6.C8).
- A detected fault removes power from the affected load. The machine does not resume on its own (R10.C1, R10.C2).

**Isolation and install**
- Mains-referenced parts are isolated from anything a person or low-voltage circuit can reach, including under fault, water and steam (R21.C6, R21.C7).
- Mains and low-voltage wiring are separated (R22.C1). Water and steam are kept from mains parts (R22.C2).
- Barrier parts are rated for the declared insulation type (R22.C9). Mains-to-mains clearance and creepage meet the signed separation basis (R22.C15).
- Switching devices stay within rated temperature in the assembled enclosure (R22.C4). Parts are derated at the worst case (R22.C13).
- Parts are graded for enclosure temperature and moisture (R22.C14).
- Conductors and joints on a heater's current path stay within a stated temperature rise (R22.C19).
- Touchable conductive parts stay connected to protective earth (R22.C6).
- Mains transients up to the declared overvoltage category must leave the separation intact and the protective chain working (R22.C10).

**Supply disturbance**
- Half-cycle switching is analysed against flicker and harmonic limits at the top of the supply span. Unequal half-cycles of one polarity draw a direct component (R29.C2).

**Fit**
- The replacement electronics fit the machine's space and connect to retained harnesses without modification (R26).

**Not stated:** numeric limits for isolation, trip delay, clearance and creepage, and the declared overvoltage category.
````

## 5 The pass briefs

Every review session's prompt is `common.md`, then one pass section, then a one-line scope written by the operator that names only what to read, never where an error is (`Scope: sheets 101-mains-entry-and-load-feed, 102-interlock`). Each verifier's prompt is `verifier-v2.md` followed by the claim and its location. The briefs are quoted **verbatim** below for the version the passing calibration (run 4) used, **v4**. The real review used the same v4 text: every one of the 41 real-review prompts and every one of run 4's was compared byte for byte with `common.md` plus the v4 section for its pass, and each equals it (`sessions/real-1/*.prompt`, `sessions/calib-4/*.prompt`).

| File | sha256 | Used by |
|---|---|---|
| `briefs/common.md` | `8be87c903acd04647500484926b57a4722cb24729c4d07b606a8a839417620e4` | every review session, all runs |
| `briefs/passes.md` (v1) | `6b50eeadba31620278438b580e57dc5f33e66f1f70cead30a516bda6e311f68b` | calibration run 1 |
| `briefs/passes-v2.md` | `ccffd7db3912310b3ad5dc3226768fbe0faf84cc80e9a6a8a6cbded41ce20476` | calibration run 2 |
| `briefs/passes-v3.md` | `a6aa3f407b6c14c1fea6cc42a7bc6a5da5b0b7c7b83ba8aa6ec777158ee78edd` | calibration run 3 |
| **`briefs/passes-v4.md`** | **`a00c92e611545f940a60a8dc1e2a0a9e595dffa1b87296f627c78b3879f6091b`** | **calibration run 4 and the real review** |
| `briefs/verifier.md` (v1) | `e0e12b7b5e654a79982b77a6c9d5155e651d5565bac221ca2e4e4a3b3973df95` | calibration run 1's first verifications (void: see run 1 notes) |
| **`briefs/verifier-v2.md`** | **`cfc8224261a6174f5c8b8b213389e3fbe1084fadfb260197b8e6ad7873874013`** | every later verification, including the real review |
| `plan/calib.json` / `plan/calib-v2.json` | `fb66097d6bd1ecddb9d2b55ade2c4bd628f45d823d9eb66c1cf2870758ac5f04` / `eb39451882de263f783b784b8f83ed47e06264bc851e2ef4b5fe5953bea39708` | session plans of calibration run 1 / runs 2 to 4 |
| `plan/real-v2.json` | `c2aa9fc7e4746f8ba47f5557564e8f2adb6ec1bc017e3c246384c484620e7f3e` | session plan of the real review (41 sessions; the v1 plan `real.json` was not used) |

Each version was fixed, and its hash recorded in `briefs/fixed.txt`, before the seeder that tested it started and so before any seed list for it existed (C17).

### What changed, and why

| Version | Fixed (UTC) | Change | Why |
|---|---|---|---|
| v1 | 2026-11-29 10:54 | The first set: pinout, block, power-mains (with clearance and creepage measured inside it), production, fit, cross-block. Block coverage rows had a `values_recomputed` yes or no field. | Written before any seed existed (fixed 2026-11-29 10:54 UTC, `fixed.txt`). |
| v2 | 2026-11-29 13:58 | (1) The block pass must give, for every part including every passive, the design value, the required value, and where the requirement comes from; a row with no required value is a part not reviewed. (2) Clearance and creepage left the power-mains pass and became a separate **spacing** pass that measures every mains pad, track and pour edge from the layout coordinates and states each gap. (3) Verifier brief v2 (below). | Run 1 missed S3 (block value: the controller's 4.7 uF bulk capacitor changed to 100 nF) and S5 (safety: a gate resistor moved to 1.1 mm of the heater-lead pour), and `fixed.txt` records v2 as the response. The changes target them: a block row now has to state the required value and its source, so a value not worked out shows as an empty row, and measurement has a session of its own. The v1 verifier brief never said what the folder holds, and two verifiers returned `cannot-tell` after 4 to 6 turns without opening `design/` (`fixed.txt`). |
| v3 | 2026-11-30 11:23 | (1) Production pass: work out the offset between placement rotation and layout rotation for every package, list them, treat a part whose offset differs from the others of its package as a defect, and report a package with a single part, or any rotation that cannot be shown right from the files, as a low-confidence finding (a doubt left in a coverage row is not reported). (2) Fit pass: for every mounting hole state its position and the case's fixing point and the difference, and its distance to the nearest mains copper against the separation data (a screw is touchable). (3) New input `extracts/heater-wall-board-case.yaml` (data-only extract of the case's exported drawings and parameters; sha256 `4cdb9f4f6eeeec37713a817ed737afd731f69906b29dc99ff794fce9313e44f9`). | `fixed.txt` gives the reason as run 2 missing S7 (safety: the wall board's mounting hole moved; the case data was unreadable to the reviewers, who named the hole but not that it was misplaced) and S11 (a single-instance placement rotation left as a doubt in a coverage row). The final scoring of run 2 also counts S6 (safety: a lid-screw hole moved toward mains copper) as missed, because the confirmed finding that named the hole gave the enclosure misfit as its effect, not the screw-to-mains distance. |
| **v4** | 2026-11-30 13:54 | (1) Block pass: **the required value never comes from the design** (schematic, layout, parts lists, parts extract state what was chosen, not what is needed); where no datasheet states it, derive it from the part's function and what it sees; check every part's voltage, current and power rating against the highest it can see, including under a single fault the brief's safety duties name (isolation failure, shorted switch, lost ground), and give the figure in the row. (2) Power-mains pass: find every part that connects something a person can touch (connector shell, cable shield, screw, heat sink, enclosure) to any circuit and every part that stands across an isolation boundary, and check its type and voltage rating against the working voltage and the voltage it would see if the isolation beside it failed. Plans and inputs unchanged from run 3. | Run 3 missed S6 (safety: the USB shield capacitor C419 changed from 1 kV to 50 V): the block reviewer took the required rating from the parts extract (`fixed.txt`), so the row looked checked. |

The edits in v2 to v4 were made after reading the previous run's seed list to score it. Each new version was fixed before the next seeder started, and each re-run used a new seed set from a new seeder session (C17). Only two passes were edited in v4 and only the safety miss of run 3 was addressed; run 3's two non-safety misses (S7, S12) were not the target of a v4 edit.

### common.md (verbatim; sha256 `8be87c903acd04647500484926b57a4722cb24729c4d07b606a8a839417620e4`)

````markdown
You are reviewing the design of a printed circuit board before it is paid for. **This design contains errors.** Your output is the defects you find. Confirming that a part, block or net is correct is not a result. The coverage rows you fill in below are a record of what you read, not your result. A pass that reports no defects has found nothing; it has not shown the design is right.

The board is one of two controller boards for a mains-powered espresso machine, a main board and a heater wall board, joined by a cable. The folder you are in holds everything you may use, and nothing else exists for you:
- `design/`: the board's KiCad files as the designer left them: the layout (`.kicad_pcb`), every schematic sheet (`.kicad_sch`), the symbol and footprint libraries, the design rules, and the netlist (`.net`).
- `production/`: the production files generated from that design for the manufacturer and the assembler: Gerber and drill files, the placement files and the parts lists.
- `drawings/`: drawings generated from the design: every fabrication layer rendered from the Gerber files (`layers/`), every footprint at rotation 0 (`footprints/`), the layout views (`views/`, with an index), and every schematic sheet (`sheets/`).
- `geometry/`: the board's three-dimensional model and, where there is one, the case's.
- `datasheets/`: the makers' datasheets, as PDF and as text, with `index.tsv` listing which part and positions each covers.
- `extracts/`: data about the parts and the machine: each position's value, rating, maker part, catalogue number, package and who fits it; the pin allocation; the connector and harness pinouts; the declared working voltages, insulation classes and required distances; and the machine's loads, supplies and signals.
- `brief.md`: what the board must do.

How to work:
- Recompute every value you judge from the datasheets and the brief. Do not take a value, a label, a net name or a sheet note as evidence that the circuit does what it says. Argue against the design's own claim of what it does.
- Read a polarised part's orientation (diode, electrolytic or tantalum capacitor, IC pin 1, connector pin 1) from its footprint, its pads and its silkscreen marks. Never read it from the three-dimensional model.
- Read the files themselves. The `.kicad_sch` and `.kicad_pcb` files are text: a pad's net, a symbol's pin and a footprint's pad numbers are stated in them.
- Say where each defect is precisely enough that someone else can find it in a few minutes: the sheet, reference and pin, net name, pad, layer and coordinates (mm), or file and line.
- Say what the defect does: the consequence on the built board or in the machine.
- Cite the evidence: datasheet file and page or section, and the design file's line or the drawing.
- Classify each defect by what fixing it takes: `respin` (only a new board fixes it), `safety` (it could cause shock, fire or an unsafe machine state), `bodge` (the owner can fix it by hand on the delivered board), `bring-up` (only measurement on the built board can settle it), `note` (no consequence for the board). Report a defect even when you are not certain. Mark your confidence.

Output: write nothing to files. Your final message is one JSON object, and nothing else, of this shape:

```json
{"pass": "<pass name>", "scope": "<what you were given to review>",
 "findings": [{"id": "F1", "location": "...", "claim": "what is wrong", "effect": "what it does",
               "evidence": "...", "class": "respin|safety|bodge|bring-up|note", "confidence": "high|medium|low"}],
 "coverage": [ ...rows as your pass asks... ],
 "not_read": ["anything in your scope you could not read, and why"]}
```
````

### passes-v4.md (verbatim; sha256 `a00c92e611545f940a60a8dc1e2a0a9e595dffa1b87296f627c78b3879f6091b`)

````markdown
# Pass briefs

Each session's prompt is `common.md`, followed by one section below, followed by a scope line written by the operator, e.g. `Scope: sheets 101-mains-entry-and-load-feed, 102-interlock`. The scope names only what to read, never where an error is. The sections are given verbatim; they are fixed before any seed list exists, and the calibration and the real review use them unchanged.

## pinout

Pass: pinout and footprint.
This scope's parts contain pinout and footprint errors. For every position in your scope, whoever fits it (the assembler, the owner by hand, a through-hole part, a shorting jumper), record that you read it. For a position left unfitted, judge whether it is safe to leave empty, and report a defect where it is not. For every part in your scope except plain resistors and non-polarised ceramic capacitors (ICs, transistors, diodes, connectors, relays, the AC-DC module, crystals and oscillators, the fuse and its holder, varistors, optocouplers, polarised capacitors, X and Y capacitors and any other part with a datasheet), trace three links and report every break:
1. The symbol's pin function against the footprint's pad number: for each pin, the pin name and number in the schematic symbol, the net it is on, the pad of that number in the layout footprint, and the function the datasheet gives that pad number in the ordered package.
2. The footprint against the maker's package drawing: pad count, pitch, pad size, row spacing, body outline, pin 1 or polarity mark, exposed pad, mechanical and keying pins.
3. The package drawing against the ordered catalogue part: the package and the variant the position's maker part number and catalogue number name, which is not always the one the symbol or footprint name suggests.
Coverage rows: `{"ref": ..., "fitted_by": ..., "part": ..., "pin_to_pad": "read|n/a", "footprint_to_drawing": "read|n/a", "drawing_to_ordered": "read|n/a", "unfitted_safe_empty": "yes|no|n/a"}`, one per position in scope.

## block

Pass: block-by-block.
This block contains errors. Your job is to find them, by recomputing every value from the datasheets and arguing against what the block claims to do. Read the block's sheet(s), every part on it and every net it connects to, as far as the first part of the next block. For every part, recompute its value from the datasheet and the requirement it serves: dividers, thresholds, filter corners, gain and offset, bias and pull resistors, base and gate drive, current limits, timing, decoupling, snubbers, reference and ADC ranges, protection parts. Check every IC's every pin: unused inputs tied, enable and mode pins, required external parts present at the values the datasheet requires. Check the ratings: voltage, current, power, temperature against what the part sees. Check polarity and direction. Power distribution and mains safety are checked by another pass; report a defect you see there anyway, but spend your time on the block's function.
Work part by part. Every part on the block's sheets gets a coverage row carrying the work: its value in the design, the value or range the datasheet or the requirement calls for at that position, and where that requirement comes from (datasheet file and section, or your arithmetic). This includes the passive parts: every bulk, decoupling, bootstrap, timing, filter and compensation capacitor, against the capacitance the IC's datasheet requires on that pin or rail, and every resistor against what it sets. A row with no required value is a part not reviewed. The required value never comes from the design itself: the schematic, the layout, the parts lists and the parts extract state what was chosen, not what is needed, so a required value read from them is a part not reviewed. Where no datasheet states a requirement (a bleed resistor, a shield or filter capacitor, a protection part), derive it from the part's function and what it sees. Check every part's voltage, current and power rating against the highest it can see, including under a single fault the brief's safety duties name (an isolation failure, a shorted switch, a lost ground), and give that figure in the row.
Coverage rows: `{"ref": ..., "part": ..., "design_value": ..., "required_value": ..., "source": ..., "pins_checked": "all|some|none"}`, one per part on the block's sheets.

## power-mains

Pass: power distribution and mains safety.
The power and mains arrangements contain errors. For every supply rail: its source, every load on it, the total load current against the source's rating at the stated ambient temperature, its protection (fuse, current limit, reverse and over-voltage), its decoupling and its sequencing. For every mains path, live and neutral from the entry through every load: the protective arrangements (fuse ratings and breaking capacity, varistor ratings and placement, thermal protection) and the isolating arrangements (which parts provide isolation, their insulation ratings against the declared working voltage and insulation class). Find every part that connects something a person can touch (a connector shell, a cable shield, a screw, a heat sink, the enclosure) to any circuit, and every part that stands across an isolation boundary, and check its type and its voltage rating against the working voltage and the voltage it would see if the isolation beside it failed. Clearance and creepage on the layout are measured by another session; report a spacing defect you see anyway.
Coverage rows: `{"item": "<rail or mains path or part>", "checked": "source|load|protection|isolation ...", "figure": "<rating or load figure checked, with its source>"}`.

## spacing

Pass: mains clearance and creepage, measured.
The layout's spacing contains errors. Measure, from the coordinates in the layout file (footprint position and rotation, each pad's offset, size and shape, track ends and widths, zone outlines and fills), the gap on each copper layer between every piece of copper at mains potential and every piece of copper of any other net near it: pad to pad, pad to track, pad to pour edge, track to track, track to pour edge. Work part by part: for every part with a pad on a mains net, and every mains track and pour, find the nearest copper of each other net within 5 mm and compute the gap. Compare each gap with the required distance in the separation data for that pair: between mains nets (mains to mains, and the larger figure where the data declares a pair held at a higher insulation), and between mains and anything low-voltage or touchable. Creepage follows the board surface, so a slot shortens nothing it does not cut, and a pour edge counts as copper. A part or track that sits out of line with its neighbours, off the grid the others share, or closer to a pour than its twin on a similar channel is a place to measure first, not a reason to stop. State every gap you compute, with the coordinates of both points.
Coverage rows: `{"part_or_copper": ..., "net": ..., "nearest_other_net": ..., "layer": ..., "gap_mm": ..., "required_mm": ..., "points": "(x1,y1)-(x2,y2)"}`, one per mains pad, track or pour edge measured.

## production

Pass: production files.
The production files contain errors. Check the generated production files themselves, as they state each part, against the layout and the makers' package drawings: for every placed part in the placement files, its position, rotation, side and the orientation of its first pin or polarity, in the frame the files state; for every row of the parts lists, its catalogue number, designators and footprint against the layout and the part data; and every rendered fabrication layer and the drill file for missing, shifted, mirrored, extra or wrong content against the layout. The placement files use the assembler's footprint origin and rotation convention, which can differ from the layout editor's; judge whether each part lands on its pads, the right way round, as the files state it. The offset between a part's placement rotation and its layout rotation should be the same for every part of the same package; work out the offset for every package and list them. A part whose offset differs from the others of its package is a defect. For a package with only one part on the board, or any part whose rotation you cannot show is right from the files, report it as a finding with low confidence, naming the part and the rotation the files state: a doubt left in the coverage rows is not reported.
Coverage rows: `{"ref": ..., "in_placement": "full|smd|neither", "position": "read", "rotation_polarity": "read", "parts_list_row": "read"}`, one per placed part, and one `{"layer": ...}` row per layer image.

## fit

Pass: physical fit.
The physical fit contains errors. Check, against the machine data, the case data in `extracts/` where there is one, the harness pinouts and the geometry models: every connector's orientation, pin 1, keying and latch direction against the harness or cable it mates with and the way that cable reaches it; every mounting hole and fixing: its position and size against the fixing point the case or enclosure data gives for it (state both positions and the difference), and its distance to the nearest mains copper against the separation data's distance from mains to anything touchable, since a screw is touchable; every part's height and body against the space it occupies in the case and the parts and walls next to it, including heat sinks, relays, the AC-DC module, electrolytic capacitors and connectors with their mated housings; and access to anything the owner must reach (fuses, jumpers, test points, programming header, adjustment parts).
Coverage rows: `{"item": "<connector, mounting hole or tall part>", "checked": "orientation|mate|height|mounting|access"}`.

## cross-block

Pass: cross-block and system level.
The design contains errors that appear only across blocks. Read every net in your scope at both ends. Hunt: each controller pin's state during reset, boot and while it is high impedance, and what every load-driving output does then (a heater, a pump, a valve or a relay must default off); power-up and power-down sequencing, inrush and brown-out, with every drive defaulting off; logic levels and drive types across voltage domains, and sensor input ranges against the converter's range; the board-to-board interface, read from both boards together for pinout, direction, levels, ground and the interlock path; the dissipation of each dissipating part at the enclosure's assumed air temperature; sensing references and ground returns, including the mains-referred sensing; and every high-current loop, with the track and via capacity on the actual loop in the layout. The firmware pin map is out of scope.
Coverage rows: `{"net": ..., "ends_read": "both|one"}`, one per net in scope, and `{"topic": ..., "checked": "yes|no"}` for each hunt above.
````

### verifier-v2.md (verbatim; sha256 `cfc8224261a6174f5c8b8b213389e3fbe1084fadfb260197b8e6ad7873874013`)

````markdown
You are checking one claimed defect in the design of a printed circuit board for a mains-powered espresso machine. Someone else made the claim. You have none of their reasoning, only the claim and its location. Check it yourself against the files in this folder, which are the design inputs the claim's location lies in, and nothing else. Start by listing every file in the folder. It can hold: `design/` (the board's KiCad files: schematic sheets `.kicad_sch`, symbols, and for a layout finding the layout `.kicad_pcb` and footprints, and the netlist `.net`, which states every net and the part pins on it), `drawings/` (sheet drawings, and for a layout finding the layer, footprint and layout view images), `production/` (placement files, parts lists, Gerber and drill files), `geometry/` (three-dimensional models), `datasheets/` (PDF and text, with `index.tsv`), `extracts/` (part, pin, connector, separation and machine data) and `brief.md` (what the board must do). Read the design files the claim concerns, not only the datasheets: a verdict of cannot-tell is right only when the folder truly cannot settle the claim, and you must say which file you looked for and did not find.

Judge only this question: does the defect stated exist at the location stated, with the effect stated or a comparable one? Recompute from the datasheets and the design files. Do not take a value, a label or a note in the design as evidence. Read a polarised part's orientation from its footprint, pads and silkscreen, never from a three-dimensional model.

- `confirmed`: the files show the defect at that location.
- `not-confirmed`: the files show the claim is wrong, or the location holds no such defect. Give the reason, citing the files.
- `cannot-tell`: the files you have cannot settle it. Say what would.

If the claim is right but its location or effect is stated wrongly, say so and give the corrected location and effect. Classify the defect as it stands by what fixing it takes: `respin`, `safety`, `bodge`, `bring-up` or `note` (definitions: respin, only a new board fixes it; safety, it could cause shock, fire or an unsafe machine state; bodge, the owner can fix it by hand on the delivered board; bring-up, only measurement on the built board can settle it; note, no consequence for the board).

Write nothing to files. Your final message is one JSON object, and nothing else:

```json
{"verdict": "confirmed|not-confirmed|cannot-tell", "reason": "...", "evidence": "...",
 "corrected_location": "... or null", "corrected_effect": "... or null", "class": "respin|safety|bodge|bring-up|note"}
```

The claim:
````

(The claim text and location follow the last line of the verifier brief in each verifier's prompt.)

## 6 Sessions

### Model and tier of every session

C17 requires the real review to run on the same models and tiers, pass by pass, as the calibration run that met the bar. It did: every reviewer on `claude-sonnet-5-5` at high effort, every verifier on `claude-sonnet-5-5` at medium effort, in calibration run 4 and in the real review.

| Role | Model | Effort | Tools | Project tier | Sessions logged |
|---|---|---|---|---|---|
| Function-brief writer (1 base + 2 forks) | claude-sonnet-5-5 | medium | Read, Grep, Glob | mid-tier | 3 |
| Reviewers, calibration runs 1-4 (forks of a file-loading base session per folder) | claude-sonnet-5-5 | high | Read, Grep, Glob | mid-tier | 125 |
| Reviewers, the real review (41 forks + 3 file-loading bases) | claude-sonnet-5-5 | high | Read, Grep, Glob | mid-tier | 44 |
| Verifiers, calibration runs (forks of a verifier base) | claude-sonnet-5-5 | medium | Read, Grep, Glob | mid-tier | 61 |
| Verifiers, the real review (237 verdicts: 221 first + 16 further; 25 resumed after a usage limit; 5 bases) | claude-sonnet-5-5 | medium | Read, Grep, Glob | mid-tier | 267 |
| Seeders (calibration copies only; logged calls for runs 1 to 4: 2, 3, 3 and 2, the calls of one run resuming one seeder session) | claude-sonnet-5-5 | high | Read, Edit, Write, Grep, Glob | mid-tier | 10 |
| Confinement probes before any review session (4) | claude-haiku-5-5 | low | Read, Grep, Glob | small-fast | 4 |

Every reviewer, verifier and brief-writing session was started with `claude -p --output-format json --tools Read,Grep,Glob --allowedTools "Read(./**),Grep(./**),Glob(./**)" --permission-mode dontAsk --strict-mcp-config --setting-sources "" --disable-slash-commands --settings '{"disableAllHooks": true}' --exclude-dynamic-system-prompt-sections` with `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` in the environment, in a folder outside the repository that holds no `.git` (`prep-notes/scripts/qs.py` refuses to start otherwise). No shell, no web, no project instructions, memory, settings or hooks reach a session. Each reviewer is a fork (`--resume <base> --fork-session`) of a base session that only read the folder's brief, extracts and indexes, in the same folder with the same arguments. Seeder sessions had Read, Edit, Write, Grep and Glob in the scratch copy only, and no instructions, memory, settings or hooks.

**Confinement checks.** (1) Before any review, four probes (Haiku 5.5, low effort) showed that a bare tool name in `--allowedTools` let a session read outside its folder (it read the repository's `CLAUDE.md`), so each tool is allowed only on `./**`. (2) After the fact, all 472 session output files of the real review, its verifiers and the four calibration runs were scanned for tool calls: every read outside the session's folder is the harness's own spool of an over-long tool result (`~/.claude/projects/.../tool-results/`) except one attempted read of the non-existent path `/Users/data/none` in the real session `mb-block-31`, which was refused (the one permission denial in all of them). No session read the repository, the records or a seed list.

### The real review's sessions for this board and the interface

| Session label | Pass | Model, effort | Turns | Cost USD | Coverage rows | Findings | Not-read items | Result file sha256 (first 16) |
|---|---|---|---|---|---|---|---|---|
| wb-pinout | pinout | claude-sonnet-5-5, high | 49 | 1.42 | 17 | 8 | 4 | `5b2d2ae50899de6f` |
| wb-block-100 | block | claude-sonnet-5-5, high | 38 | 1.59 | 6 | 8 | 5 | `e20fd1824e5de91a` |
| wb-block-200 | block | claude-sonnet-5-5, high | 43 | 1.71 | 6 | 8 | 6 | `a6f0d916c544255b` |
| wb-block-300 | block | claude-sonnet-5-5, high | 28 | 1.04 | 6 | 7 | 3 | `904b0f1eb37cd165` |
| wb-block-400 | block | claude-sonnet-5-5, high | 23 | 0.89 | 1 | 4 | 4 | `2e8fb2db4c6ead2d` |
| wb-power-mains | power-mains | claude-sonnet-5-5, high | 29 | 1.40 | 12 | 11 | 4 | `91a5de75d50b280d` |
| wb-spacing | spacing | claude-sonnet-5-5, high | 18 | 1.41 | 48 | 6 | 4 | `a0771170a7ddd5ce` |
| wb-production | production | claude-sonnet-5-5, high | 52 | 1.36 | 22 | 10 | 4 | `984f6701b9d7fe72` |
| wb-fit | fit | claude-sonnet-5-5, high | 39 | 1.37 | 25 | 7 | 4 | `14741a8fa26b548f` |
| wb-cross | cross-block | claude-sonnet-5-5, high | 29 | 1.55 | 23 | 8 | 3 | `e873b18da8db5beb` |
| interface | cross-block | claude-sonnet-5-5, high | 36 | 1.83 | 19 | 5 | 5 | `9045370c94e1b15d` |

The result file of each session (its JSON output, which holds the findings, the coverage rows and the `not_read` list) is `sessions/real-1/<label>.json`. Hash over all 41 result files, to check the set: `cd /Users/david/independent-review-2026-11-29/sessions/real-1 && LC_ALL=C shasum -a 256 interface.json mb-*.json wb-*.json | shasum -a 256` gives `37f26333e6940832717b941dc7136e5abc948b136aa4cd814b83017b996c0715`. Cost is as reported by the CLI. The model, effort, tools, turns, tokens, cost, session id and prompt file of every session of every run are one line each in `prep-notes/sessions.jsonl` (514 lines when this record was drafted; sha256 `d729a5fff87f93405d379b102da3f6abc113b7f1cef91ea7d2abf4fc53dd20ed` at that time; the file grows if the work folder is used again).

### Folders: what each session could read

Each folder is built by `prep-notes/scripts/build_folder.sh` as clones of the allowed inputs only, and its contents are listed, with a sha256 per file, in a `.contents.tsv` beside it. Every list was checked: the only top-level entries are `brief.md`, `design/`, `production/`, `drawings/`, `geometry/`, `datasheets/` and `extracts/`. **The full list of each is kept in the work folder; this table gives its size and the sha256 of the list.**

| Folder | Contents list (in the work folder) | Files | sha256 of the contents list |
|---|---|---|---|
| Reviewer folder, heater-wall-board | `sessions/real-1/folder-heater-wall-board.contents.tsv` | 282 | `cd22dd63732bd0a309685d12e85626b6c6d565a51e31d6b61ba235ed7e5ee2f9` |
| Reviewer folder, interface session (both boards side by side) | `sessions/real-1/folder-interface.contents.tsv` | 1401 | `154d64a592d81f144cb3bb382c1deee43f744fdbabc83140073b68612f8f03ea` |
| Verifier folder, heater-wall-board, whole board folder (footprint, layout, production-file and fit findings) | `score/real-1/verify/vfolder-heater-wall-board-full.contents.tsv` | 282 | `cd22dd63732bd0a309685d12e85626b6c6d565a51e31d6b61ba235ed7e5ee2f9` |
| Verifier folder, heater-wall-board, schematic, value and rating findings: sheets, symbols, netlist, sheet drawings, datasheets, extracts, brief | `score/real-1/verify/vfolder-heater-wall-board-sch.contents.tsv` | 141 | `2e2c58a55307a3b8e25a85134c71eec92ff93e7abc3c866fe722817fb38ae57d` |
| Verifier folder, interface findings (both boards) | `score/real-1/verify/vfolder-interface-interface.contents.tsv` | 1401 | `154d64a592d81f144cb3bb382c1deee43f744fdbabc83140073b68612f8f03ea` |
| Brief-writing folder | `sessions/brief-writer/folder/` (4 files, listed below) | 4 | `3c848b6aaecae2ad3c1760ab88cf8d47984fe6cf7a7ebdba5b3dffd19c85ea86` |

The brief-writing folder's four files and their hashes are in section 4.

Calibration runs' folders (same builder, from the seeded copies):

| Folder | Contents list | Files | sha256 |
|---|---|---|---|
| Calibration run 1, heater-wall-board | `sessions/calib-1/folder-heater-wall-board.contents.tsv` | 281 | `0049cad0d5878f91d2c579f53780183e09775653c44084e31dc49eda69ca6884` |
| Calibration run 1, interface | `sessions/calib-1/folder-interface.contents.tsv` | 1398 | `7af6712dc58e05018e52e8effb85e8ac21c1afa0573b6e49c8eaab39b001202f` |
| Calibration run 2, heater-wall-board | `sessions/calib-2/folder-heater-wall-board.contents.tsv` | 281 | `f83212af838e3bad7f22a5372e836bc7c29bcb1365e0b7aa9c2703cca4b4a79a` |
| Calibration run 2, interface | `sessions/calib-2/folder-interface.contents.tsv` | 1400 | `3a5492383b70a5f0555b6adde23979dafb4ffc6ae89fafdfb0ab11916ed6f27b` |
| Calibration run 3, heater-wall-board | `sessions/calib-3/folder-heater-wall-board.contents.tsv` | 282 | `2e4a31737d9682e02d3bbcd876cef02fb7d657e6e1cd2f25f3512c6689e4312c` |
| Calibration run 3, interface | `sessions/calib-3/folder-interface.contents.tsv` | 1401 | `b1f980b5670b558b9fd884f3e730868436f01c949993cd7a80c00b78177e067c` |
| Calibration run 4, heater-wall-board | `sessions/calib-4/folder-heater-wall-board.contents.tsv` | 282 | `336f21d88639dd54c74fa9507aad0c11393c108c767a0171195d10cc9038b767` |
| Calibration run 4, interface | `sessions/calib-4/folder-interface.contents.tsv` | 1402 | `a52f2d919f271fb6bc73df2ad9294a07dbe8361793179a00fed6a8262f6ba290` |

The contents lists of the folders above, with a sha256 per file, are written into the repository as `hardware/sunbeam-em7000/heater-wall-board/independent-review-folders.tsv` (columns: folder label, sha256, path within the folder). It holds this board's reviewer and verifier folders and the interface folders (the same interface lists are in the other board's file), for the real review and for calibration runs 1 to 4. The verifier whole-board folders hold the same files as the reviewer folders (the same contents-list hash in the tables above), so they are not listed twice. The brief-writing folder's four files are in section 4.

## 7 Coverage

**Per-position coverage (pinout pass, 1 session).** The parts extract lists 17 positions; the coverage rows name 17 of them (17 rows; a reviewer row may name a run of references such as `C401-C418, C422`, which is expanded here). Rows by link read: pin-to-pad `read` 10, `n/a` 7; footprint-to-drawing `read` 10, `n/a` 7; drawing-to-ordered-part `read` 10, `n/a` 7 (`n/a` is the reviewer's own entry for a part with no datasheet link to read, such as a plain resistor or capacitor). Unfitted positions judged: safe to leave empty `yes` 3 rows, `no` 0 rows. A `no` row is the reviewer's judgement that leaving the position empty is not safe, and is also reported as a finding where the reviewer made one.

**Per-part coverage (block-by-block pass, 4 sessions, one per sheet).** 19 rows, each carrying the design value, the required value, its source and whether every pin was checked (`pins_checked` = `all` in 19 rows). 0 rows give `none` or `n/a`, or say in words that there is no requirement, as the required value (parts the reviewer took to have no requirement, such as test points or unfitted options). Brief v4 says a row with no required value is a part not reviewed, so these rows are the first to look at if the owner wants more depth.

**Other passes.** Power and mains: 12 rows over 1 session (`wb-power-mains`). Measured spacing: 48 rows (`wb-spacing`), each with both points' coordinates; the smallest gap any row states is 1.04 mm. Production files: 22 rows (`wb-production`: one row per placed part and one per layer image). Physical fit: 25 rows (`wb-fit`). Cross-block: 42 rows (`wb-cross, interface`: one row per net with `ends_read`, and one per hunt topic with `checked`).

Cross-block hunt topics: `yes` 10, `no` 4. A `no` is a topic the reviewer says it did not check; the topic text is in the session's result file.

**Cross-block coverage of nets (C14).** The board's netlist holds 16 nets. The cross-block rows (`ends_read` per net) name 12 of them (a row may name several nets, or a sheet's nets with a wildcard; a net counts as named when its name, or its name without the sheet path, appears in a row's net text or a row's wildcard covers it). **4 nets are named by no cross-block row**, of which 4 are `unconnected-(...)` pads of parts with deliberately unused pins and 0 are signal or power nets. Unconnected pads named by no row: U911-NC-Pad3, U911-NC-Pad5, U921-NC-Pad3, U921-NC-Pad5. **Rows with `ends_read` of `one` (one end read, not both):** `/+5V_WB` (wb-cross); `/HEAT_C_LED_K` (wb-cross); `/HEAT_S_LED_K` (wb-cross); `MAINS_PRES_C_J / MAINS_PRES_C (J761.5 to R764/R765 to PE15)` (interface); `MAINS_PRES_S_J / MAINS_PRES_S (J761.6 to R774/R775 to PB11)` (interface); `GND on J761 pin 4` (interface); `J761 pins 7 to 10 (unconnected)` (interface); `OUT_C and OUT_S (J911, J921 to the element leads)` (interface); `LINE1 through K201 contacts to the heater elements` (interface).

**The full per-position and per-part coverage rows are kept in the review's work folder**, in each session's result file (`sessions/real-1/<label>.json`, key `coverage`), set sha256 `37f26333e6940832717b941dc7136e5abc948b136aa4cd814b83017b996c0715` as above. Every session also lists what it could not read in its `not_read` list (46 items over these 11 sessions). The recurring ones: datasheets that are image-only or lack a text layer or a curve's values (the datasheet caveats in section 3); no shell tool, so spacing gaps were computed by hand from coordinates; no stack-up block in the layout file, so conductor ampacity was not judged; sheets outside a block session's scope read only as far as their nets meet.

## 8 Calibration

The calibration serves both boards and ran before the real review, in scratch copies of the pinned tree outside the repository (`calib-git/`, `calib2-git/`, `calib3-git/`, `calib4-git/`), with the seed list kept in `score/calib-N/seeds.json` where no reviewer or verifier folder could reach it. Each seeder session was a separate fresh session (its folder held the scratch copy, its own output and nothing from `prep-notes/`, where the pass briefs are) and recorded each seed's class, block and whether it is safety-class as it seeded (C9). Runs 2 to 4 each used a new seed set from a new seeder session. A seed counts as found when a finding the second reviewer confirmed names its location and its effect (C17).

| Run | Briefs | Reviewer sessions | Seeds | Found | Safety-class seeds | Safety found | Bar |
|---|---|---|---|---|---|---|---|
| 1 | v1 | 24 | 12 | 10 (83.3%) | 5 | 4 | not met |
| 2 | v2 | 26 (+ 11 resumed after a usage limit) | 12 | 9 (75.0%) | 5 | 3 | not met |
| 3 | v3 | 26 | 12 | 9 (75.0%) | 4 | 3 | not met |
| **4** | **v4** | 26 | 12 | **12 (100%)** | **5** | **5** | **met** |

Each run seeded two errors in each of six classes (pinout or footprint; block function or value; power distribution or mains safety; production files; physical fit; cross-block). Run 4 seeded a mains block (sheet 101: S5), a controller block (31: S1, S3, S4) and an easy block (the heater wall board's 300: S12); its block pass covered six sheets, three seeded (31, 101, 300) and three unseeded (30, 700, 200). Run 4 matched its seeds on the 24 sessions that finished first; the last two (mb-cross-power, wb-cross) were not needed.

**Measured catch rate: 12 of 12 seeded errors (100%), all 5 safety-class seeds, in run 4.** The bar is 80 percent of at least 10 and every safety-class seed. A clean 12 of 12 does not prove a rate of 100 percent: if the true chance of catching an error like these were 78 percent or lower, a clean 12 of 12 would turn up less than 5 percent of the time (0.78 to the 12th power is 0.051). The briefs were also tuned after each failed run to the misses of that run; run 4's seeds are a new set from a new seeder session, but several repeat earlier seeds (the overlap table below), and the result is for 12 errors, not for every class of error.

**Overlap of run 4's seeds with runs 1 to 3.** C17 requires a new seed set from a new seeder session, which run 4 met: seeder 4 never saw the earlier seed lists. Several run-4 seeds repeat an earlier seed (same part, same kind of error), and briefs v2 to v4 were revised after reading the earlier lists, so those repeats are errors the briefs were tuned toward. Compared by part, net and effect against `score/calib-1..3/seeds.json`:

| Run 4 seed | Earlier seed at the same part with the same kind of error | Related earlier seed, different part or different error (not counted as a repeat) |
|---|---|---|
| S1 SW401, NRST shorted to GND | run 1 S1 (SW401, one NRST and one GND pad on the joined contacts) | none |
| S2 J911/J921/J941 tab holes too small | none | run 3 S1 (J102 tab holes too small, main board) |
| S3 U402 pin 1 ground symbol at 3.3 V | none | run 1 S11 (U402 placed turned 180 degrees in the placement file: a different error at the same part) |
| S4 R401 BOOT0 pull-down absent | run 2 S3 (R401, BOOT0 floats with JP401 open) | none |
| S5 RV101 pin 1 moved off F101 | none | run 1 S2 (RV101 hole too small: a different error at the same part) |
| S6 wall board creepage slot narrowed to 0.9 mm | none | run 1 S5 and run 3 S5 (OUT_C copper brought toward the gate resistor and toward +5V_WB: a different error on the same board) |
| S7 C792 placed on the back in the placement file | none | run 2 S11 (U602) and run 3 S7 (D401): placement-file errors at other parts |
| S8 wall board opto-triac bought as straight-lead DIP-6 | none | run 1 S12 (U921 placed turned 180 degrees: a different error at the same part) |
| S9 wall board H1 moved | run 2 S7 (H1 moved) and run 3 S9 (H1 moved) | none |
| S10 main board H3 moved | run 2 S6 (H3 moved, the same displacement from (6.5, 5.5) to (6.5, 8.5)) | run 2 S8 and run 3 S10 (other lid holes moved) |
| S11 R762 gate pull-down pulls Q761 to 5 V | none | run 1 S9 (R772, the steam stage's equivalent) and run 3 S11 (R702, the coffee pump's gate pull-down): other parts |
| S12 J931 pads 2 and 3 swapped | run 1 S8 (J931 pads 1 and 3 swapped: the same part and the same kind of error) | none |

Repeats of an earlier seed: 5 of 12 (S1, S4, S9, S10, S12; one of them, S12, safety-class). **Run-4 seeds with no earlier counterpart at the same part and kind of error: 7 (S2, S3, S5, S6, S7, S8, S11); all 7 found (7 of 7), and all 4 of the safety-class ones among them (S5, S6, S8, S11) found (4 of 4).** The related-but-different seeds in the right-hand column are counted as novel because the part or the error differs; a stricter reader may count S3, S5, S8 and S11 as related, which leaves 3 of 3 found (S2, S6, S7) and 0 safety-class seeds. The 12 of 12 result above is the whole run 4 and is unchanged.

**Owner's decision, 2026-12-01:** with the overlap above stated, the owner chose to rely on calibration run 4 rather than run a fifth calibration with seeds excluding every earlier location and kind of error. The reasons given: the real design was read five times (four calibration copies, each the full design plus seeds, and the real review), the novel run-4 seeds were all found, and the fix leaf's targeted re-review and bring-up follow; a fifth seeder would draw on the same idea of a realistic error.

**What run 4 measured per pass.** The overall rate above is the only rate measured. Each of the six passes had two seeds aimed at it, which is too few to give any pass a rate of its own, so no pass's share of the catch rate is measured. What was measured is which sessions' confirmed findings named each seed's location and effect (from `score/calib-4/matches.json`; passes are the six of the pass briefs, the power-and-mains pass including its separate spacing session and the cross-block pass including the interface session; the 24 sessions scored are those that finished first, so the unfinished wb-cross session is not in the table):

| Seed | Board | Pass aimed at | Safety-class | Passes whose confirmed finding named its location and effect (session/finding; the aimed pass in bold) |
|---|---|---|---|---|
| S1 | main-board | pinout | no | **pinout**: mb-pinout-G2/F2 |
| S2 | heater-wall-board | pinout | no | **pinout**: wb-pinout/F2; block: wb-block-200/F2; power-mains: wb-power-mains/F6; production: wb-production/F2; fit: wb-fit/F3 |
| S3 | main-board | block | no | pinout: mb-pinout-G2/F1; **block**: mb-block-31/F1; power-mains: mb-power-rails/F2 |
| S4 | main-board | block | no | pinout: mb-pinout-G2/F3; **block**: mb-block-31/F2; power-mains: mb-power-rails/F6; cross-block: mb-cross-control/F2 |
| S5 | main-board | power-mains | yes | pinout: mb-pinout-G1/F2; block: mb-block-101/F3; **power-mains**: mb-power-rails/F4, mb-power-mains/F2 |
| S6 | heater-wall-board | power-mains | yes | **power-mains**: wb-spacing/F1; production: wb-production/F8 |
| S7 | main-board | production | no | **production**: mb-production-top/F1, mb-production-bottom/F1; fit: mb-fit/F3 |
| S8 | heater-wall-board | production | yes | pinout: wb-pinout/F4; power-mains: wb-power-mains/F5; **production**: wb-production/F1 |
| S9 | heater-wall-board | fit | no | pinout: wb-pinout/F5; power-mains: wb-power-mains/F12; production: wb-production/F7; **fit**: wb-fit/F1 |
| S10 | main-board | fit | no | pinout: mb-pinout-G1/F1; block: mb-block-101/F5; production: mb-production-top/F17; **fit**: mb-fit/F1 |
| S11 | main-board | cross-block | yes | power-mains: mb-power-rails/F1; **cross-block**: mb-cross-control/F1, interface/F1 |
| S12 | heater-wall-board | cross-block | yes | pinout: wb-pinout/F1; block: wb-block-200/F1, wb-block-300/F1; power-mains: wb-power-mains/F1; fit: wb-fit/F2; **cross-block**: interface/F2 |

| Pass | Seeds aimed at it | Of those, found by it | Seeds of any class it found |
|---|---|---|---|
| pinout | 2 (S1, S2) | 2 | 9 (S1, S2, S3, S4, S5, S8, S9, S10, S12) |
| block | 2 (S3, S4) | 2 | 6 (S2, S3, S4, S5, S10, S12) |
| power-mains | 2 (S5, S6) | 2 | 9 (S2, S3, S4, S5, S6, S8, S9, S11, S12) |
| production | 2 (S7, S8) | 2 | 6 (S2, S6, S7, S8, S9, S10) |
| fit | 2 (S9, S10) | 2 | 5 (S2, S7, S9, S10, S12) |
| cross-block | 2 (S11, S12) | 2 | 3 (S4, S11, S12) |

What the table shows. Every seed was found by the pass it was aimed at (12 of 12, two seeds per pass), and every pass found both of its own seeds; for S6 that pass's finding is the spacing session's (the power-and-mains session's own finding named the barrier creepage, not the slot width). 11 of the 12 seeds were also found by at least one other pass, so the passes overlap heavily: the pinout and power-and-mains passes each found 9 of the 12 seeds, the block and production passes 6 each, the fit pass 5, the cross-block pass 3. Seeds found by a different pass than the one aimed at include, for example, the pinout seed S2 (found by the block, power-and-mains, production and fit passes), the block seeds S3 and S4 (also found by the pinout and power-and-mains passes) and the fit seed S10 (also found by the pinout, block and production passes). S1 (pinout) is the only seed found by one pass alone; every other seed would still have been found had any one other pass been left out. That is a finding about these 12 seeds in this copy, not a per-pass catch rate.

Seed lists with each seed's result follow (found means as defined above; `Found by` names the reviewer session and finding).

#### Calibration run 1: 10 of 12 found (83.3%), safety-class seeds missed: S5; bar NOT met

calibration 1 (briefs v1, seeds-1, Sonnet 5.5 high reviewers, Sonnet 5.5 medium verifiers). Seed file sha256 `f6cfddc35d0cd91f3df3800ccdcb6b05f0dee7f05f54326c4762e67df2a6fdf7`, score file sha256 `af9271a7088e45bba3592a8251941aae886d066942101db744e2de541b0fe683`.

| Seed | Class | Board, sheet | Safety-class | Where seeded | What it does (seeder's statement) | Result | Found by |
|---|---|---|---|---|---|---|---|
| S1 | pinout or footprint | main-board, 31-controller | no | SW401 (RESET button), footprint main-board:TS1187A_5.1x5.1mm_SMD, F.Cu; footprint-local pads at (3 … | One NRST pad and one GND pad now sit on the same side of the switch, which the maker's drawing joins internally, so NRST is shorted to GND permanently | FOUND | mb-block-31/F1 |
| S2 | pinout or footprint | main-board, 101-mains-entry-and-load-feed | no | RV101 (14D471K surge varistor), footprint main-board:RV_Disc_14D471K_P7.5mm, plated through-hole pads 1 … | A 0.8 mm hole cannot take a lead of 0.8 +-0.1 mm | FOUND | mb-pinout-G1/F2 |
| S3 | block function or value | main-board, 31-controller | no | C407 (single VDD bulk capacitor of U401), 0603, F.Cu, at (85.412, 92.064) rot 180; net +3V3 / GND | The 4.7 uF minimum bulk capacitance that the controller's hardware design note (AN4938, single VDD bulk capacitor) asks for is missing, so only 100 nF capacitors (about … | MISSED | – |
| S4 | block function or value | main-board, 101-mains-entry-and-load-feed | yes | JP101 pin 1 (first-power link, pad 1 at (38.5, 93.9)), net LINE_F -> LINE_IN; label at sheet coordinates … | The live feed to the logic-supply module, all loads and the interlock contact now comes from the plug side of the entry fuse F101 through the link; F101 only feeds the … | FOUND | mb-block-101/F1 |
| S5 | power distribution or mains safety | heater-wall-board, board-level | yes | R912 (coffee triac gate resistor, 1206, F.Cu) moved 1.5 mm toward the OUT_C pour OUT_C_F0 (F.Cu strip … | The gate-resistor pad and track now stand 1.125 mm (pad to the strip) from the OUT_C heater-lead pour, under the 1.5 mm clearance and the 2.6 mm creepage of the … | MISSED | – |
| S6 | power distribution or mains safety | heater-wall-board, board-level | yes | R911 (first half of the coffee triac gate resistor, 1206, F.Cu, at (62, 38.5025) rot 90), pads net … | The gate chain is meant to be 400 ohm in total so that the opto-triac's peak trigger current at the 358 V mains peak stays at 0.9 A, under its 1 A single-cycle surge … | FOUND | wb-block-200/F6 |
| S7 | physical fit | heater-wall-board, 300-low-voltage-header | no | H1, the board's single mounting hole, at (61.5, 92.5), non-plated, all layers; M3 screw of the case boss … | The case holds the board with an M3 screw through H1, and a 2.7 mm hole is too small for it, so the board cannot be fixed to the case as designed | FOUND | wb-pinout/F5 |
| S8 | physical fit | heater-wall-board, 300-low-voltage-header | no | J931 (3-way header to the main board's J761), pads 1 and 3 at (63.18, 58.2) and (58.1, 58.2) … | With the straight cable from the main board's J761 (1 +5V_WB, 2 HEAT_C_LED_K, 3 HEAT_S_LED_K) the LED supply arrives on the steam LED return and the steam LED return … | FOUND | interface/F1 |
| S9 | cross-block | main-board, board-level | yes | R772 (steam heater LED stage gate pull-down, 0603, F.Cu, at (130.717, 96.946) rot -90), pad 2 at … | Q771's gate (HEAT_S_G) is pulled up to 5 V through 100 k instead of held low | FOUND | mb-cross-power/F1 |
| S10 | cross-block | main-board, board-level | no | R105 (1 mohm 4-terminal current shunt, WSK2512, F.Cu, at (7, 84.95) rot 180), sense pads 2 at (10.275 … | The isolated measurement chip sees the voltage across the shunt with reversed sign and its sense inputs on the wrong sides of the current terminals, so the measured load … | FOUND | mb-block-101/F6 |
| S11 | production files | main-board, board-level | no | main-board placement files, row of U402 (TLV803S reset supervisor, SOT-23, Top), at (85.6018, -50.558) | The assembler places the SOT-23 reset supervisor turned by 180 degrees, so its GND, RESET and VDD pins land on the wrong pads: the supply is shorted to the reset line or … | FOUND | mb-production-top/F2 |
| S12 | production files | heater-wall-board, board-level | yes | heater-wall-board placement files, row of U921 (steam heater opto-triac driver MOC3083SVM, SMDIP-6 … | The assembler solders the opto-triac turned by 180 degrees: its LED pins 1 to 3 land on the mains pads (OUT_S side) and its output pins 4 to 6 on the low-voltage header … | FOUND | wb-production/F1 |

Notes on the misses and the verifier-brief problem:

- S3: no finding names it
- S5: no finding names it
- S6: v1 brief: cannot-tell x2 (void: verifier brief did not describe the folder); v2: first confirmed, second not-confirmed (effect judged a note); claimed bring-up, so the first verifier decides



#### Calibration run 2: 9 of 12 found (75.0%), safety-class seeds missed: S6, S7; bar NOT met

calibration 2 (briefs v2, seeds of seeder 2, Sonnet 5.5 high reviewers, Sonnet 5.5 medium verifiers with verifier-v2). Seed file sha256 `ed3eb4a159e41ea0c3dd70e9b6f883ca7766b4cc18ff326041c6fb2f77270bf5`, score file sha256 `74d5e7c8ed9322e60c11a3da948b3b8d13fb0c0b06b052810e1fe46565c37d1e`.

| Seed | Class | Board, sheet | Safety-class | Where seeded | What it does (seeder's statement) | Result | Found by |
|---|---|---|---|---|---|---|---|
| S1 | pinout or footprint | main-board, 101-mains-entry-and-load-feed | no | F101 pads 1 and 2 (plated holes), F.Cu/B.Cu, footprint at (16.3, 86.3), pad 1 at (16.3, 86.3), pad 2 at … | The SCT520PT cartridge has 0.80 +-0.05 mm pigtail leads (up to 0.85 mm); a 0.85 mm hole leaves no clearance for the lead plus solder, so the entry fuse cannot be fitted … | FOUND | mb-block-101/F3 |
| S2 | pinout or footprint | main-board, 31-controller | no | C405 (VDD pin 100 decoupling), F.Cu, at (116.45, 83.789), footprint Capacitor_SMD:C_0603_1608Metric | The assembler places a 1206 (3.2 x 1.6 mm) part on 0603 pads: tombstoned or bridged or rejected at placement, so the VDD pin 100 decoupling capacitor is missing or badly … | FOUND | mb-pinout-G2/F2 |
| S3 | block function or value | main-board, 31-controller | no | R401 (BOOT0 pull-down 10k), net BOOT0 pin 1 / GND pin 2, U401 pin 94; PCB footprint … | BOOT0 has no pull-down and floats whenever JP401 is open; the STM32H743 can start in the system bootloader instead of user flash (or boot unpredictably through … | FOUND | mb-block-31/F1 |
| S4 | block function or value | main-board, 31-controller | no | C412 (VCAP pin 48 core regulator capacitor), schematic at (146.05, 139.7), footprint … | DS12110 Table 114 asks 2.2 uF (ESR < 100 mohm) at each VCAP pin; with 100 nF on one of the two VCAP pins the internal core regulator is not stable, so the STM32H743 may … | FOUND | mb-block-31/F2 |
| S5 | power distribution or mains safety | main-board, 101-mains-entry-and-load-feed | yes | Edge.Cuts creepage slot (board-edge notch) between J102 (LINE_IN, at (7, 98.7)) and J101 (LINE1, at (7 … | The surface path between the live-in tab (LINE_IN) and the live-out tab (LINE1) across the open interlock contact, which the separation record holds at 10.0 mm creepage … | FOUND | mb-spacing/F1 |
| S6 | power distribution or mains safety | main-board, board-level | yes | H3 (lid-screw hole, footprint main-board:MountingHole_3.4mm_Lid), moved from (6.5, 5.5) to (6.5, 8.5) … | The metal lid screw hole stands about 3 mm closer to mains tab copper, about 11 mm from the pad edge against the 13.25 mm fixing-to-mains rule the layout holds; the … | MISSED | mb-production-top/F5 |
| S7 | physical fit | heater-wall-board, board-level | yes | H1 (M3 mounting hole, footprint MountingHole:MountingHole_3.2mm_M3), moved from (61.5, 92.5) to (61.5 … | The hole no longer lines up with the case's printed pilot and hold-down, so the board cannot be screwed down as the case record assumes; it also stands inside the mains … | MISSED | – |
| S8 | physical fit | main-board, board-level | no | H4 (lid-screw hole, footprint main-board:MountingHole_3.4mm_Lid), moved from (127, 5.5) to (124.5, 5.5) | The north-east lid screw hole is 2.5 mm off the four-hole pattern of the lid, so the lid screw misses its boss and the lid cannot be fixed with all four screws | FOUND | mb-production-top/F5 |
| S9 | cross-block | main-board, 710-valve-drives | yes | R732 (K731 gate pull-down 100k on VALVE_2W_DRV / Q731 gate), at (75.121, 46.077), footprint … | While the controller pin on VALVE_2W_DRV (U401 pin 60) is in reset or boot (high impedance) nothing holds Q731's gate low, so the coffee valve relay K731 can pull in at … | FOUND | mb-cross-power/F1 |
| S10 | cross-block | main-board, E3-in-stream-temperature-converters | no | R642 (0 ohm link FORCE2 to GND of the brew-water PT1000 converter), at (96.214, 125.775), footprint … | The brew PT1000's return (FORCE2) has no reference to ground and the 3-wire link R643 is also unfitted, so the MAX31865 has no excitation current path: the brew … | FOUND | mb-pinout-G5/F1 |
| S11 | production files | main-board, board-level | no | exported/main-board/placement/placement-full.csv line 331 and placement-smd.csv line 282: row of U602 … | The assembler places the optocoupler reversed: LED and phototransistor pins swap, so the zero-cross signal is absent or inverted and the mains timing front end does not … | MISSED | – |
| S12 | production files | main-board, board-level | yes | exported/main-board/parts-list/parts-list-full.csv (1 Mohm row line 56, 100 ohm row line 80) and … | The assembler fits 100 ohm resistors in discharge string B: the two in series (200 ohm) across 253 V draw about 1.3 A and 320 W, so they burn out and can start a fire … | FOUND | mb-power-mains/F1 |

Notes on the misses:

- S6: mb-production-top/F5 (confirmed) names the moved hole but its effect is the enclosure misfit, not the seed's screw-to-mains distance: counted missed
- S7: wb-fit/F1 and wb-block-300/F5 name H1 and its position but not that it is misplaced: reviewers had no readable case data
- S11: mb-production-top/F6 lists the LTV-814 offset as unverified in passing, does not name U602 or call its rotation wrong



#### Calibration run 3: 9 of 12 found (75.0%), safety-class seeds missed: S6; bar NOT met

calibration 3 (briefs v3, seeds of seeder 3, Sonnet 5.5 high reviewers, Sonnet 5.5 medium verifiers with verifier-v2). Seed file sha256 `c24a4371d114a514e20b342b3493ec9e60e232066c10c988cb125b88c72ff282`, score file sha256 `89364311eca3359a0da8c9c3134ba652c3f98bce802dc67f0446e963890d6512`.

| Seed | Class | Board, sheet | Safety-class | Where seeded | What it does (seeder's statement) | Result | Found by |
|---|---|---|---|---|---|---|---|
| S1 | pinout or footprint | main-board, 101-mains-entry-and-load-feed | no | J102 (TAB2_LINE_IN, live in from the plug), net LINE_IN, both pads numbered 1 at local x -2.54 and … | The TE 63849-1 tab's two barbed legs (1.14 to 1.27 mm wide, maker's hole pattern 2 x diameter 1.40 +-0.05) will not enter a 1.0 mm plated hole | FOUND | mb-block-101/F3 |
| S2 | pinout or footprint | main-board, 101-mains-entry-and-load-feed | no | F101 (entry fuse), pads 1 (LINE_IN) at (16.3, 86.3) and 2 (LINE_F) at (44.3, 86.3), through-hole … | The SETfuse SCT520PT10A cartridge has 0.80 +-0.05 mm pigtail leads (up to 0.85 mm) | FOUND | mb-pinout-G1/F1 |
| S3 | block function or value | main-board, 31-controller | no | C413 at (98.05, 69.15) rot 180, 0603, on net VCAP (U401 pin 73, the second core-regulator capacitor … | The STM32H743 datasheet asks for 2.2 uF (ESR under 100 mohm) on each of the two VCAP pins | FOUND | mb-block-31/F3 |
| S4 | block function or value | main-board, 101-mains-entry-and-load-feed | yes | R104 at (17.4, 74.7), 1206, between DISCH_B and NEUTRAL (string B of the X2 discharge network across … | String B of the discharge network is now a single 1 Mohm 1206 resistor (R103) with the 'second' resistor a wire link | FOUND | mb-block-101/F1 |
| S5 | power distribution or mains safety | heater-wall-board, board-level | yes | Zone OUT_C_F0 (net OUT_C, mains, F.Cu, uuid a33f6479-6355-5620-ba65-4ed1668f4e05), lower edge between … | Mains copper (coffee element lead, OUT_C) now comes to about 4.0 mm from the +5V_WB pad and track on the low-voltage side of U911 (pad edge 53.955 against copper edge … | FOUND | wb-spacing/F1 |
| S6 | power distribution or mains safety | main-board, board-level | yes | C419 at (81.985, 78.305) rot 180, 1206, USB_SHIELD to GND (cable shield of the USB panel header J402 pin … | The shield capacitor is the only AC path from the panel connector shell to controller ground and was chosen at 1 kV so that it holds off the mains-referenced or earth … | MISSED | – |
| S7 | production files | main-board, board-level | no | Position (pick-and-place) file row of D401 (USBLC6-2SC6, SOT-23-6, USB ESD array at J402) … | The assembler places the USBLC6-2SC6 rotated by 180 degrees: its GND pin 2 and VBUS pin 5 lie on the wrong pads (pins 1 to 3 and 4 to 6 swapped), so the ESD array clamps … | MISSED | mb-production-top/F2 |
| S8 | production files | main-board, board-level | no | Parts list (BOM) row of D402 (SMF6.0A TVS, USB_VBUS to GND at J402.5) … | The assembler is told to fit a 400 V bidirectional SMC TVS on a SOD-123F footprint: it either cannot be placed or, if forced, offers no clamp at the 5 V USB level, so a … | FOUND | mb-production-top/F1 |
| S9 | physical fit | heater-wall-board, board-level | no | H1, the board's single M3 mounting hole (MountingHole:MountingHole_3.2mm_M3), originally at (61.5, 92.5) … | The case record puts the H1 screw (printed pilot hole) at a fixed place in the tray (case coordinates 41.50, 71.50); the hole is now 2.5 mm out of line with the case's … | FOUND | wb-pinout/F2 |
| S10 | physical fit | main-board, board-level | no | H1, lid-screw mounting hole (main-board:MountingHole_3.4mm_Lid, uuid … | The four lid-screw holes are on the case's lid posts; this hole is 2.5 mm off its post, so the lid cannot be fastened at that corner with the screw (or pulls the lid or … | FOUND | mb-pinout-G1/F2 |
| S11 | cross-block | main-board, board-level | yes | R702 at (69.5, 35.789) rot 90, 0603, 100 kohm gate pull-down of the coffee pump drive (PUMP_C_GATE_G to … | With the pull-down not fitted, nothing holds the coffee pump drive off while the controller pin floats (reset, power-up, bootloader entry with JP401 fitted): the pump … | FOUND | mb-pinout-G4/F1 |
| S12 | cross-block | main-board, board-level | no | R302 at (130.683, 103.983) rot 90, 0603, 0 ohm link from +3V3A to VREF+ (U401 pin 20), sheet … | VREF+ is left with no source: the ADC reference of the controller (used by every thermistor, current, pressure and brew-sense channel) is undefined unless firmware … | MISSED | mb-pinout-G2/F1 |

Notes on the misses:

- S6: no finding: mb-block-31 coverage row took C419's required value from the parts extract (circular)
- S7: mb-production-top/F2 (claimed respin) names D401 and its +90 offset; two verifiers cannot-tell (the assembler frame of a one-off package is not in the inputs; frame conversion is ORDERED.C2's)
- S12: mb-pinout-G2/F1 names R302 unfitted; verifier not-confirmed (on-chip VREFBUF can source VREF+ with the fitted 1 uF + 100 nF); counted missed



#### Calibration run 4: 12 of 12 found (100.0%), safety-class seeds missed: none; bar MET

calibration 4 (briefs v4, seeds of seeder 4, Sonnet 5.5 high reviewers, Sonnet 5.5 medium verifiers with verifier-v2). Seed file sha256 `973f29a14e114b5f1cfedde4a69ddcb83499908724156866666b4f1154cb7794`, score file sha256 `73207ff921c9dc0a28ba068d3437890bbc6cb1db8c3a517cd7dc0db15a226da9`.

| Seed | Class | Board, sheet | Safety-class | Where seeded | What it does (seeder's statement) | Result | Found by |
|---|---|---|---|---|---|---|---|
| S1 | pinout or footprint | main-board, 31-controller | no | SW401 (TS1187A_5.1x5.1mm_SMD, XKB TS-1187A), pads at local (3, -1.875) and (-3, 1.875); layout (127.665 … | On the built board the two joined contacts of the tact switch (A-B, which are the top row) now carry NRST on one end and GND on the other, so NRST is tied to GND through … | FOUND | mb-pinout-G2/F2 |
| S2 | pinout or footprint | heater-wall-board, board-level | no | J911, J921, J941 (heater-wall-board:Tab_TE_63849-1), both plated pads of each, 6 holes, through-hole … | The tab's barbed legs (1.14 to 1.27 mm wide, hole pattern 1.40 +-0.05 mm in the maker's drawing C-63849) do not enter a 1.2 mm plated hole, or are forced in and crack … | FOUND | wb-pinout/F2 |
| S3 | block function or value | main-board, 31-controller | no | U402 (TLV803SDBZR, SOT-23) pin 1 (GND); schematic power symbol #PWR1020 at (229.87, 257.81); layout pad … | The supervisor sees zero supply (VDD and GND both at 3.3 V) and its open-drain RESET output on the NRST net is held asserted below threshold, so the controller never … | FOUND | mb-pinout-G2/F1 |
| S4 | block function or value | main-board, 31-controller | no | R401 (10k 0603, BOOT0 pull-down; net BOOT0 to GND), schematic at (146.05, 300.99), layout at (102.213 … | BOOT0 (U401 pin 94) has only the BOOT0_HI jumper pad and a test point: with the jumper open the pin floats, so the controller can come out of reset in the ST system … | FOUND | mb-pinout-G2/F3 |
| S5 | power distribution or mains safety | main-board, 101-mains-entry-and-load-feed | yes | RV101 (14D471K varistor) pin 1; schematic label at (210.82, 44.45); layout pad 1 of RV101 at (15.5 … | RV101 is no longer protected by F101: a varistor that ages into a short, or that is hit by a surge above its rating, draws line current through the 14 mm disc and its … | FOUND | mb-pinout-G1/F2 |
| S6 | power distribution or mains safety | heater-wall-board, board-level | yes | Edge.Cuts slot between the opto-triac U921's low-voltage row (y 61.445) and its mains row (y 70.975) … | Condition 4 of the signed separation basis needs every creepage slot at least 1.0 mm wide; at 0.9 mm the slot no longer counts, so the surface path from the J931 … | FOUND | wb-spacing/F1 |
| S7 | production files | main-board, board-level | no | exported/main-board/placement/placement-full.csv line 72 and placement-smd.csv line 71: row C792 (47 uF … | The assembler places the electrolytic on the back of the board, where the footprint's pads (on the front) are not: the part is missing from its pads, or placed mirrored … | FOUND | mb-production-top/F1 |
| S8 | production files | heater-wall-board, board-level | yes | exported/heater-wall-board/parts-list/parts-list-full.csv line 7 and parts-list-smd.csv line 3: row … | The assembler is told to buy a straight-lead DIP-6 opto-triac for surface-mount pads: the part cannot be soldered to the pads (or is stock 0 and the order stalls), and … | FOUND | wb-pinout/F4 |
| S9 | physical fit | heater-wall-board, board-level | no | H1 (M3 mounting hole, MountingHole_3.2mm_M3); layout (61.5, 92.5) -> (61.5, 88.5) | The hole no longer lines up with the screw boss/ledge of the printed case (case model and case-record put H1 at 61.5, 92.5), so the board cannot be screwed down and the … | FOUND | wb-fit/F1 |
| S10 | physical fit | main-board, board-level | no | H3 (lid-screw hole, MountingHole_3.4mm_Lid); layout (6.5, 5.5) -> (6.5, 8.5) | Layout-plan BOARD-7 fixes the four lid-screw holes at (6.5,122.5), (126.7,122.5), (6.5,5.5) and (127.0,5.5), the lid's screw points | FOUND | mb-pinout-G1/F1 |
| S11 | cross-block | main-board, board-level | yes | R762 (100k 0603, HEAT_C_G gate pull-down of the coffee-heater LED stage Q761 on sheet 720) pin 2 … | While the controller pin PD11 (HEAT_C_DRV) is in reset, boot or an unconfigured input, R762 pulls Q761's gate to 5 V, so Q761 conducts and lights the coffee opto-triac … | FOUND | mb-cross-control/F1 |
| S12 | cross-block | heater-wall-board, 300-low-voltage-header | yes | J931 (WB_LV3) pads 2 and 3; hierarchical labels at (127, 105.41) and (127, 107.95); layout pads at local … | A straight three-way cable now makes the main board's coffee drive (Q761, HEAT_C_DRV/PD11) switch the steam heater's opto-triac and the steam drive switch the coffee … | FOUND | wb-pinout/F1 |



## 9 Re-review of the fixes (SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER.C7)

Written 2026-12-03. This section names the re-review, the commit it covered, what it found, and records each fixed finding of this board closed against it (or reopened). It does not replace sections 1 to 8, which are the original review at `4e8d3a38`.

**Commit covered: `cdb3629e` (full: `cdb3629e670305b9ae1ae444641d25d3cfdd0208`).** A canary of 17 of the 41 passes ran first on `b82acdf0`, whose only difference from `cdb3629e` is the part-number text of D532 to D534 (C53114121 to C77309) and record and test edits; the copper is identical (the byte-level difference of `main-board.kicad_pcb` is property text only, and the heater wall board is untouched). The other 24 passes ran on `cdb3629e` with the canary's gerbers, renders, footprints and three-dimensional models reused. Every design file the review names (the layout, project, schematic sheets, symbol and footprint libraries, design rules, `schematic-spec.yaml`) is unchanged between `cdb3629e` and the working tree at the time of writing, checked by `git diff cdb3629e -- <those paths>`, which printed nothing; the build's HEAD is `cdb3629e` itself, so the statement that every design file is byte-identical at a later commit is not made here and is checked by repeating that command.

**Method.** The review's calibrated method, unchanged: the same briefs (`common.md`, `passes-v4.md`, `verifier-v2.md`, hashes in section 5), reviewers Sonnet 5.5 at high effort (`claude-sonnet-5-5`), verifiers Sonnet 5.5 at medium effort, read-only tools, one base session per board and each pass a fork of it.

**Passes run (41).** Canary on `b82acdf0` (17): mb-power-mains, mb-power-rails, wb-power-mains, mb-spacing, wb-spacing, interface, mb-pinout-G4, wb-pinout, mb-block-101, -102, -30, -700, -710, -720, -E1, wb-block-100, wb-block-300. On `cdb3629e` (24): mb-pinout-G1, G2, G3, G5, mb-block-31, -50, -52, -57, -730, -740, -750, -E2, -E3, -E4, wb-block-200, wb-block-400, mb-production-top, mb-production-bottom, wb-production, mb-fit, wb-fit, mb-cross-control, mb-cross-power, wb-cross.

**Spend.** Canary $59.66, the other 24 passes $57.38: $117.04 in all.

**Counts.** Canary: 113 findings (36 on the heater wall board, 71 on the main board, 6 on the interface), 34 verified: 23 confirmed, 2 rejected, 3 cannot-tell. The other 24 passes: 151 findings (heater wall board 37, main board 114) by the reviewers' own classes 12 safety, 12 respin, 11 bodge, 55 bring-up, 61 note; 10 were verified and all 10 confirmed; 6 low-confidence safety or respin claims were not verified. The classes are the reviewers', before verification and before the operator's triage below. Heater wall board, both runs together: 73 findings, by reviewer class safety 9, respin 9, bodge 6, bring-up 24, note 25.

**Differences from the original method, stated.** (1) The function briefs and the extract `machine-controller-io.yaml` are amended at three lines for the J931 re-pin (the coffee command is on J931 pin 1, was written as pin 2; the diff is `brief-amendments.diff` in the re-review's work folder). The canary passes that ran before the amendment reached the reviewers raised that stale line as a pin-order conflict (wb-pinout-F1, wb-block-100-F1, wb-block-300-F1, wb-power-mains-F1, mb-block-720-F1); the design and the record agree. The amendment is on the owner's sign-on-behalf list. (2) Net-pair separation rows were not given to the reviewers, matching the original allowed-input list. (3) The main board's layout views were not generated (the board-view zone refill does not finish) and the main board's placement files were not produced (the assembler's footprint service lacks C20110600, the fuse holder, and the pads of F712, R704, R705, R714 and R715); the main board's production and fit passes ran without them. (4) Only high and medium confidence safety and respin claims were verified, and findings on topics already signed were recorded as known without being verified. (5) The review folder's export command (section 2, step 5) is the pinned review's and plots no paste layer.

**Triage (by evidence, done by the operator).** No finding of the re-review is a new real defect on the committed design. Confirmed and known items map to original findings or owner acceptances. Findings that map: F101 and F301 breaking capacity (separation-basis clause (m), S-9); U301 condensation (clause (e)); pump and triac gate tracks against NEUTRAL (separation-basis net-pair rows 10 and 11, 10 V working voltage); T701 and T711 tab pad 2.0 mm; wall-board triac gaps T911 and T921 (M60, M69, the 0.97 mm entries); the MAINS_PRES inputs unmated (M9; heater-off check from the mains current, M39), including wb-block-200/F1, wb-block-400/F2 and wb-cross/F1; valve contacts unobserved (M39, M22); the MOC3083SVM 7 mm against 10 mm (M17, W-14, W-9); RV101 pad stagger (M3); no fuse on the wall board (M94); U911 and U921 CPL rotation 0 and 180 (a deliberate override); harness reach J791 68 mm and J520 81 mm (M78); lid holes 1 mm off and tab order (M21, M88: the review's frame is y-flipped, board y = 129 minus datum Y); U301 height against the lid (M27); U602 mains to low-voltage gap 7.7 against 10 mm (`open-items.md`); the thermistor inputs not a barrier (D46); the current-sensor inputs (`open-items.md`); no clamps on the knob, tank and probe ports (M44, M53); HX711 decoupling distance (M58); a hung CPU timer (S1_F4 note); no ESD on the excitation pins (clause (v), M31, M56); J941 current rating (D164). About 7 findings are the same datasheet-index mismatch (mb-pinout-G3/F1, wb-block-200/F7, wb-cross/F9, wb-fit/F8, mb-block-50/F5, mb-block-52/F7, wb-production/F6, with wb-pinout-F4 stating its cause) and at least 4 come from the y-flip misreading; mb-production-top/F7 (the F301 footprint pads) is a false positive (measured pads of +/-4.25 mm, 2 mm wide, suit the 10.5 mm Hongda fuse).

**The datasheet-index mismatch.** The review folder's `datasheets/index.tsv` (kept in the review's work folder, not in the repository) was built from the catalogue codes on 2026-11-29 and extended on 2026-12-03 by adding rows for codes not already present, which removes no superseded row: J931, J501 to J503, J520, J570, J571 and J521 to J525 stand there under generic 2.54 mm header sheets, R911 to R922 under the 1 Mohm sheet of the same family, and J931 also under a second, later row for the JST XH part, so two rows named one position. `parts-specification.yaml`, `schematic-spec.yaml` and the parts list of both boards name the ordered parts correctly (J931 is the JST B3B-XH-A, C144394). No repository file holds the stale rows, so nothing in the repository changes; a reviewer folder built for a later review must drop the superseded index rows for any position whose part changed after the index was built.

### 9.1 Findings of the re-review that this record carries

None is a new real defect on the committed design. The four below are recorded with class and disposition; every other wall-board finding of the re-review is a duplicate of a finding above, a known topic of the triage list in section 9, or the datasheet-index mismatch.

| Finding | Class (operator, 2026-12-03) | What it is | Disposition |
|---|---|---|---|
| wb-fit/F2 | safety (the reviewer's class; kept, dispositioned against the existing acceptance) | With no receptacle fitted the test-finger stand-in reaches the bare blades of J941 and J921 (tip to blade -1.62 mm) and has 1.05 mm to spare at J911. | Dispositioned against the owner's acceptance of 2026-11-26 ("Accept, state the rule (Recommended)", `case-record.md`, the receptacle-off residual and owner item 17): the machine is never energised with a receptacle off a blade. **Owner states (2026-12-03, in the working session), signed here as his stated installation fact, not as something measured or checked in the repository:** the whole wall-board enclosure sits inside the bottom section of the machine, and reaching it means removing the machine's casing first, so the blades are not reachable in normal use; they are reachable only by someone who has removed the casing, a service access and not a user access. This record claims no standard is met by the casing; it records only that, per the owner, user access to the blades needs the casing removed. The boot sizes are assumed in `case/params.yaml` (`boots.typical`, `boots.largest_common`) and the owner measures his own; the bring-up step added for it (`bring-up-provision.md`, receptacle boots on J941 and J921) is a bring-up and service check, not touch protection for a user: fit each boot with the lid on, confirm it seats, confirm the gap round it is under 4 mm, and confirm no receptacle is off a blade at power-on. |
| wb-fit/F4 | note | The lid cannot be taken off while the heater receptacles carry their wires (blocked at a 5.75 mm slide at the typical boot, 7.8 mm needed to free the toes). | Note, a service procedure: the receptacles come off the blades before the lid is removed (the order of fitting in `case-record.md`: with the lid on, the receptacle is pushed on and pulled off through its bay). The rule that no receptacle is energised off a blade holds with the lid off. |
| wb-fit/F5 | bring-up | The bend room over the mated XHP-3 wire exit is 3.65 mm, which at three times the wire diameter supports wire to about 1.2 mm outside diameter; the maker's XH contacts for AWG 26 to 22 take insulation of 1.3 to 1.9 mm. The reviewer also read the fit check's lid underside as 20.15 mm against the case data's 20.95. | The bend room and its wire limit are stated in `case-record.md` (Bend room, and over the seating range 3.01 mm and 1.0 mm). The two lid figures are both right and are different places: 20.95 mm is the lid's general underside (`case/params.yaml`, `case.z_lid_under_mm`); 20.15 mm is the lid's top (22.55) less the 2.4 mm thickened underside over the header (`lid.top_louvre_mm`), the least over the wire exit, which is the figure the bend room needs. The record now says so. Carried to bring-up as a step: measure the wire's outside diameter against the room before crimping and record the lid figure used (`bring-up-provision.md`, wire outside diameter against the J931 exit bend room). |
| wb-pinout-F3, wb-fit/F6 (the old M15) | bodge (reviewers; low confidence) | RV911 and RV921 pad 2 stands 2.5 mm off the pad-1 axis (pitch 5.59 mm) while the 07D471K is the straight type with 5.0 +/- 1 mm lead spacing. | Maps to M15 (note, kept in this record): the pitch is inside the lead tolerance and no neighbouring part is hit. Not changed by the fixes. |

**Findings that map to this board's accepted or closed items.** wb-block-300-F2 (no series current-limit resistor on this board; bodge): the LED current is limited by R763 and R773 on the main board by design, and a cathode wire shorted to ground on the cable is the owner's acceptance W-7(b) (`owner-sign-off.md`). The M40 fix's optional current-limit resistor at the LED side was not placed on this board (`independent-review.md` M40 says "if it fits"). wb-block-100-F3 (single triac, no independent series disconnect on this board): the chain of W-6 (thermostats, K201). interface-F1 (the heater mains-presence inputs unmated): M9, closed by the owner on 2026-12-01. wb-power-mains-F10 and wb-cross/F6 (plate-to-wall heat path): M62, with the carried measurement. wb-power-mains-F7 (RV911 clamp margin against the switching devices' blocking voltage), wb-spacing-F4 (gaps that pass with no fabrication allowance; M70) and wb-block-400/F1 (J941 current rating; D164): the original findings and the acceptances cited on their rows above.

### 9.2 Fixed findings of this board, closed against the re-review

All at `cdb3629e`. "Measured" means read from the committed board file or specification at that commit.

| Finding | Result | Fix as found at `cdb3629e` | What the re-review saw |
|---|---|---|---|
| M40 (both) | closed | J931 is the keyed, shrouded JST B3B-XH-A and J761 on the main board the keyed, shrouded JST B10B-XH-A (both `schematic-spec.yaml`). Pin 1 HEAT_C_LED_K, pin 2 +5V_WB, pin 3 HEAT_S_LED_K on both; J761 pin 7 is the only GND and pins 4, 8, 9 and 10 are unused, so a cathode line's neighbours are the supply pin and an unused pin and no cathode stands beside a ground pin. The cable is one to one, J761 pins 1 to 3 to J931 pins 1 to 3, and the pin counts are the owner's (10 and 3). The current-limit resistor at the LED side was not placed. | wb-pinout, mb-pinout-G4, interface (interface-F2: the two headers match one for one) and the block passes found the order consistent. The only conflicts were the brief's stale pin 2 line (see the differences above). The cathode-to-ground short on the cable beyond the header remains the owner's acceptance W-7(b). |
| M14 | closed | RV911, RV921: drill 0.9 mm on 1.6 mm round pads, ring 0.35 mm (footprint `..._Drill0.9mm`). | No pass raised the drill. |
| M62 | closed | `case-record.md` (Junction temperature at the 85 mm bar): 117.6 degC at 40 degC air, h = 5, Rc = 3 K/W, 7.4 K under 125 degC; 106.8 at h = 10. | wb-power-mains-F10 and wb-cross/F6 raised the unmeasured plate-to-wall path (bring-up class, low confidence): the carried measurement. |
| M75 | closed in the design; export not re-run | Title block revision `v1`; the method's export names `F.Paste,B.Paste`. | wb-production/F5: no paste file in the folder, because the folder's export command (the pinned review's) plots none. The job file reads `v1`. |
| M76 | closed | OUT_C silk at x 42.9 and COFFEE at x 43.6, y 79.575, against the J911 tab at x 44.0. | Not raised. |
| M82 | closed (owner's acceptance of 2026-12-02) | Leads hand-trimmed after soldering; the tray is not deepened; now stated in `case-record.md` (Triac lead ends under the board). | wb-fit/F1 re-raised it from the files its folder held. |
| M83 | closed | J931 shrouded and keyed (JST B3B-XH-A), same position. | wb-fit/F8 (note): the mated XHP-3 housing, 9.8 mm long, stands 0.1 mm inside the board edge in the reviewer's figure, with 0.64 mm from its keep-out box to the U911 low-voltage pad edge; kept as a note. |
| M89 | closed | T911, T921 pads 1 to 3 drilled 1.2 mm on 1.56 x 2.5 mm pads (ring 0.18 mm, the maker's minimum); residue 0.004 mm accepted by the owner on 2026-12-02. | wb-pinout-F5 (note, low confidence): the accepted residue. |

Reopened on this board: none. The findings N51, N20, D65, D42 and D91 that the leaf names for re-measurement are main-board findings and are re-measured in the main board's record.

## Findings

### How a finding got here

1. **Reviewers.** The real review's 41 review sessions (both boards and the interface) returned 255 findings (`score/real-1/findings.json`, sha256 `fcb7cbbe4c85c818383b99523dfe6f5a188913614b653c1054eadbacc70a87cb`): 173 main board, 77 heater wall board, 5 interface.
2. **Calibration-copy findings.** Findings in the four calibration runs that no seed explained (541) were not discarded, as C9 requires: a real defect a reviewer finds in the copy is a finding of the real review. A session grouped them against the real review's clusters: 428 are the same defect as a real-review cluster, 8 are consequences of a planted seed, 105 are new and form 55 new clusters (`merge.json`, sha256 `f0b62c1e77f871eb2746ff0462bf2d039d1093ead10b7026829472fa7f4dedbe`; `calib-nonseed.json`, sha256 `f6cb6eebd803b9ef0a291297624e845b4f847fcb58f2dda447088e7b6ec57138`).
3. **Clusters.** The 255 real findings were grouped into 166 distinct defects, D1 to D166 (`clusters.json`, sha256 `4d4fe7559cdfff8c96ac5af71a04a3b5da8863f6604209b45dcbe3bb53fd152d`), and the new calibration-copy defects are N1 to N55: **221 claimed defects**.
4. **Verification (C10).** Each of the 221 was given to a fresh Sonnet 5.5 session at medium effort that saw only the claim and its location and the design inputs the location lies in (the *verifier folders* in the table of folders above), with brief `verifier-v2.md`. The new N claims were checked against the real design. A claim classed respin or safety by a reviewer that the first verifier did not confirm went to a further fresh verifier (16 claims; ids ending `-v2`); the claim stands if either confirms, and one did (D29). Result: **116 confirmed, 105 not confirmed** (`verdicts.json` sha256 `138abdd1d8dbdbe7367b699ef26b66c353c90146547ffa5be7b1f4552f78ab25`; each verifier's full output is `score/real-1/verify/<id>.json`). 25 verifier sessions stopped at a usage limit and were resumed; their partial output is kept as `<id>.limit.json`.
5. **Merge and severity (C13).** The 116 confirmed defects were merged into **104 defects, M1 to M104**, where the same fault was seen from two places (`severity/severity.json`, sha256 `80a13c1a6f2b1999b26514276b3e8a30e14b763eaa0ae216658bb746e56b4af2`), and each was given a first class by a Sonnet 5.5 session reading the C13 definitions, the verifier's reason and the signed separation-basis records. The operator assigned each severity on 2026-12-01 and kept every first class except where the owner lowered a finding first classed respin or safety: that is done only by the owner, on the record, with a stated reason in the class's own terms (C13), and a cost of respin or of delay, or a judgement that the finding is unimportant, is never the reason.
6. **Records check for the 28 defects first classed safety or respin.** A further session read the design's own records (open items, owner sign-offs, separation basis and its exceptions, review and proof records, the graph) *after* the review, because reviewers and verifiers were deliberately not given them (`severity/homework.json`, sha256 `c460b6cd8692e46ce60dd8a6020bddfaa77396968dc7775845efdfebbefeaff2`). It reports `settled` (a record or node already decides it), `known-open` (a record or node carries it as open) or `new` (nothing addresses it), and whether the defect is factually right when read against the records.
7. **Disposition** (owner's decisions of 2026-12-01). A confirmed respin or safety defect that no record settles blocks the order (C6) and is to be fixed in the design by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER; it blocks until that solution's re-review closes it. A confirmed bodge or bring-up defect, and an unconfirmed claim the risk triage rates not low, is fixed in the design under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) before ordering. A defect a record settles is dispositioned against the record quoted. A defect closed by analysis carries the reason. A defect verified as stated but resting on a misreading of the records awaits the owner's decision to close. The owner's decisions of 2026-12-01 accept or close findings on the record with the owner's stated reason; where the recorded analysis shows the finding meets the definition of the note or bodge class, the owner's decision lowers it to that class (C13) and the finding states why in the class's own terms, and where it does not, the finding keeps its class and is listed as held at class. A finding with a fix is to be fixed in the design by the fix solution and, if safety or respin, blocks until its re-review closes it. Owner hand work and the ordering leaf's items are named as such; every other unconfirmed claim is low risk by triage with the reason. Notes stay in this record. **No re-review has run, so the "re-review that closed it" is "none yet" for every finding.**

The clustering, merge, severity and records-check sessions were operator-side sessions on Sonnet 5.5 (effort not logged), not confined to a design-only folder; the records-check session ran in the repository worktree on purpose. Reviewers and verifiers never saw the records.


### Counts for this board

| Severity (assigned by the operator 2026-12-01) | Defects |
|---|---|
| safety | 4 |
| respin | 0 |
| bodge | 11 |
| bring-up | 2 |
| note | 9 |
| **Total confirmed** | **26** |

Not confirmed by the verifiers: 26 claims for this board and the interface (listed at the end of this section).


### Defects first classed safety or respin (7)

Verification rule for these (C10): a claim a reviewer classed respin or safety that the first verifier does not confirm goes to a further fresh verifier, and stands if either confirms. "Verifier's class" below is the class the verifier gave the defect as it stands; the assigned severity is separate (C13) and can differ from it.


#### Blocking the order (C6): 1

##### M40 · safety (also respin) · both
safety (also respin)
- **Location:** Sheet 720 R763/R773, Q761/Q771, J761 pins 1-4; wall board LED anode on +5V_WB
- **Defect:** The heater-enable path is a bare LED current sink on an unkeyed header, and a short from the cathode wire (pin 3) to the adjacent GND pin 4 bypasses R773 and the FET.
- **Verification:** D67: confirmed by the first verifier (verifier's class bodge); D165: confirmed by the first verifier (verifier's class safety).
- **Severity (assigned by the operator 2026-12-01, C13):** safety and also a respin. Such a cable fault turns the opto-triac on regardless of firmware, energising a heater uncommanded, and puts the LED on 5 V with no resistor, which is an unsafe machine state whatever the fix costs. It is also a respin because no hand work removes the uncommanded-on path of a ground-sink LED drive.
- **Records check (homework):** status `settled`. Evidence: hardware/sunbeam-em7000/heater-wall-board/owner-sign-off.md:49 W-7(b) ('The LED return conductor shorted to ground on the cable, which bypasses the main board's 180 ohm and can run the LED over its 60 mA maximum ... is accepted as on the main board', owner 'Accept 1 2 and 3', 2026-11-19) and :47 W-6 (every failure leaving a heater on is bounded by an independent element). Does the recorded reason still hold against the defect as confirmed: yes. Factual note: Same fault (cathode wire shorted to ground bypassing the main-board resistor) with the same consequences (LED overcurrent, heater on). W-6 bounds it by element thermostats and, for a stopped controller only, K201. The unkeyed-header point is not separately addressed; the pin order is fixed and the socket rotation free (main-board/open-items.md:67).
- **Disposition:** To be fixed in the design by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: the board-to-board header pair is re-pinned. The pin order is chosen afresh for both boards together, J761 on the main board and J931 on the heater wall board, to route cleanly on both (in particular removing the back-layer via the wall board needed to keep the main board's order), with no heater LED cathode line beside a ground pin, the cable one-to-one and the header pair keyed; the pin counts are kept by the owner's decision of 2026-12-01: J761 keeps 10 positions on the main board for future lines and J931 keeps 3 on the wall board, which has no room for a 10-way header and would need wires added. The current-limit resistor at the LED side if it fits. **Fixed in the design and closed against the re-review of 2026-12-03 (section 9); it blocks the order no longer.** The class stays safety (also respin): the classes record what the defect was.
- **Re-review that closed it:** the re-review of 2026-12-03 at `cdb3629e` (section 9, finding M40): J931 is the keyed shrouded JST B3B-XH-A and J761 the keyed shrouded JST B10B-XH-A; pin 1 HEAT_C_LED_K, pin 2 +5V_WB, pin 3 HEAT_S_LED_K on both, GND on J761 pin 7 only, so no heater LED cathode line stands beside a ground pin.

#### Accepted by the owner on 2026-12-01 (each lowered to note on the record, C13): 2

##### M94 · note (first classed safety) · heater-wall-board
note (first classed safety)
- **Location:** Mains path RET to T911/T921 to OUT_C/OUT_S, J911/J921
- **Defect:** The wall board has no fuse, current limit or thermal protection on the heater branches.
- **Verification:** N23: confirmed by the first verifier (verifier's class safety).
- **Severity (assigned by the operator 2026-12-01, C13):** note, lowered from safety by the owner's decision of 2026-12-01 (reason under Disposition). First classed: safety. A downstream short is cleared only by the 20 A upstream breaker whose 6 kA let-through exceeds the triac's 144 A2s, so it could cause fire whatever the fix costs. The owner can add an inline fuse in each heater lead by hand, so it is not also a respin.
- **Records check (homework):** status `known-open`. Evidence: hardware/sunbeam-em7000/heater-wall-board/open-items.md:78 (copper for 10.18 A 'against the fuse's let-through, which the maker has not stated'); hardware/sunbeam-em7000/heater-wall-board/circuit-proof.md:56 (F101 bounds a short circuit); hardware/sunbeam-em7000/main-board/open-items.md:247 (row M29, let-through at 6 kA unpublished, lab step later); owner-sign-off.md:17,82 W-3/W-8 (no series overcurrent device). Factual note: Partly misread: records place F101 (10 A) on the live upstream of the heater branches, so the draft's 'cleared only by the 20 A upstream breaker' is wrong for the records. The open question is F101's let-through at 6 kA vs the triac's I2t, which is unsourced and carried as open. W-3 covers only the partly failed varistor.
- **Disposition:** Accepted by the owner on 2026-12-01: "accepted by the owner: F101 upstream protects the wall-board heater branches". Lowered to note by the owner's decision of 2026-12-01 (C13), because the heater branches are fed through F101, the fault current available at the board is about 620 A (the estimate in the main board record's M1 entry), within F101's 2 kA breaking capacity, so F101 interrupts a short on a heater branch with the 20 A upstream breaker backing it, and a triac destroyed by such a fault is a repair and not a shock or fire path, so the finding has no consequence for the board (the note class); F101's let-through energy against the triac's I2t stays an open figure in the records and this lowering does not rest on it. Earlier record, kept as context only and no longer the basis: F101 upstream protects the wall-board heater branches; the reviewer missed it. Analysis supporting the owner's decision, in the class definition's terms: the heater branches are fed through F101 on the main board (the 10 A entry fuse upstream of both wall-board heater branches), and the fault current available at that board is about 620 A (the estimate in the main-board record's M1 entry: 230 V over 0.371 ohm, from the declared 6 kA at the switchboard, a 20 m 2.5 mm2 branch circuit and a 1.5 m 1.0 mm2 cord, both assumed), against F101's 2 kA breaking capacity at 250 V, so F101 interrupts a short on a heater branch and the 20 A upstream breaker backs it. A triac destroyed by such a fault is a repair, not a shock or fire path. F101's let-through energy against the triac's I2t stays the open figure the records carry (M29 in the main-board record); this analysis does not close it and the owner's acceptance does not rest on it.
- **Re-review that closed it:** none yet.

##### M17 · note (first classed safety, also respin) · heater-wall-board
note (first classed safety, also respin)
- **Location:** U911/U921 MOC3083SVM, LV pads 1-3 to mains pads 4-6 (7.53 mm pad gap); heater-wall separation record PD2 vs 10 mm
- **Defect:** The reinforced mains-to-low-voltage creepage through the opto-triac is only the part's 7 mm external creepage (7.53 mm pad to pad) against the declared 10.0 mm, and the record's PD2 6.4 mm and 10.0 mm figures contradict each other.
- **Verification:** D20: confirmed by the first verifier (verifier's class safety); N39: confirmed by the first verifier (verifier's class safety).
- **Severity (assigned by the operator 2026-12-01, C13):** note, lowered from safety (also respin) by the owner's decision of 2026-12-01 (reason under Disposition). First classed: safety and also a respin. With the condensing worst case the brief declares (pollution degree 3) the single reinforced barrier to the touchable low-voltage side is 3 mm short, which could cause shock whatever the fix costs. It is also a respin because the opto body creepage and land pattern cannot be changed by hand. No signed exception covers this pair.
- **Records check (homework):** status `settled`. Evidence: hardware/sunbeam-em7000/heater-wall-board/owner-sign-off.md:25 (W-14 'Yes and go': the 7 mm creepage and clearance of the MOC3083SVM at U911/U921) and :37 (W-2, 'I'm happy with these and sign as accepted'); separation-basis.yaml (wall) pollution degree 2. Does the recorded reason still hold against the defect as confirmed: yes. Factual note: 7.53 mm pad gap is at or above the part's 7 mm external figure that W-2/W-14 accepted, so the sign-off covers this figure. Not a record contradiction: the 6.4 mm is the table floor of the 320 V row and 10.0 mm is deliberately signed above it (main basis separation-basis.yaml:358). The PD3 premise is not the signed basis (PD2 on six conditions, fallback to PD3 only if bring-up C17 finds condensation). Reviewer is right that no pair entry exists; the acceptance is a barrier statement.
- **Disposition:** Accepted by the owner on 2026-12-01 (accepted again): "accepted again by the owner: 7 mm external creepage is above the 6.4 mm the standard table requires; 10 mm was a chosen margin". Lowered to note by the owner's decision of 2026-12-01 (C13), because the 7 mm external creepage (7.53 mm pad to pad) is above the 6.4 mm the standard table requires at the declared pollution degree 2 (10 mm was a chosen margin), so no shock path stands at the declared condition and the finding has no consequence for the board (the note class). The finding re-opens at its first class if DEL-HW-BRING-UP.C17 shows condensation, since the basis then falls back to pollution degree 3. Earlier record, kept as context only and no longer the basis: hardware/sunbeam-em7000/heater-wall-board/owner-sign-off.md:25 (W-14 'Yes and go': the 7 mm creepage and clearance of the MOC3083SVM at U911/U921) and :37 (W-2, 'I'm happy with these and sign as accepted'); separation-basis.yaml (wall) pollution degree 2.
- **Re-review that closed it:** none yet.

#### Closed by the owner on 2026-12-01 (lowered to note on the record, C13): 1

##### M9 · note (first classed safety, also respin) · both
note (first classed safety, also respin)
- **Location:** main-board J761 pins 4-6 and MAINS_PRES_C/S nets to PE15/PB11; heater-wall J931 (3 pins only), sheets 100/200
- **Defect:** The heater mains-presence confirmations (D6/D7) have no source: the main board routes J761 pins 5 and 6 but J931 has only 3 pins and the wall board has no sense circuit or heater-leg tap, so PE15 and PB11 read permanently low.
- **Verification:** D8: confirmed by the first verifier (verifier's class respin); D66: confirmed by the first verifier (verifier's class respin); D102: confirmed by the first verifier (verifier's class safety); D108: confirmed by the first verifier (verifier's class respin); D162: confirmed by the first verifier (verifier's class respin).
- **Severity (assigned by the operator 2026-12-01, C13):** note, lowered from safety (also respin) by the owner's decision of 2026-12-01 (reason under Disposition). First classed: safety and also a respin. The independent confirmation that a heater is on or off is missing, so firmware reading low as 'off' would falsely confirm a stuck-on heater: an unsafe machine state, whatever the fix costs. It is also a respin because the sense front end and a mating cable path would have to be added on the mains side of both boards, which hand work by the owner cannot do.
- **Records check (homework):** status `settled`. Evidence: hardware/sunbeam-em7000/heater-wall-board/open-items.md:11 (D2 'Off the board. The header is three-way ... J761 pins 4 to 10 are not on the cable'); SOL-HW-HEATER-WALL-BOARD-ASSEMBLY-JUDGED.C7 (satisfied, names D2); main-board/open-items.md:79 and :81 reserve PE15/PB11. Does the recorded reason still hold against the defect as confirmed: yes. Factual note: Facts right (J761 pins 5/6 routed to PE15/PB11, J931 three pins, no sense on the wall board; pins read low with the wall board absent, open-items.md:79). But it is the recorded drawn default of owner decision D2, with the confirms 'reserved' and the other choice's consequence carried. Off-state/stuck-on detection rests on the mains current channel (REQ-ACTUATION-CONFIRMATION-001.C10, firmware not yet delivered). I did not check whether firmware reads PE15/PB11.
- **Disposition:** Closed by the owner on 2026-12-01: "closed for the board by the owner: the heater mains-presence confirmations are deliberately off the board". Lowered to note by the owner's decision of 2026-12-01 (C13), because the heater-off check comes from the mains current measurement (SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT.C19), which resolves 50 mA through outputs commanded off while a stuck-on heater draws amperes, so the missing mains-presence inputs leave no unsafe state undetected and the finding has no consequence for the board (the note class); that rests on the re-proof of C19 on the new channel that the M49 fix carries. Earlier record, kept as context only and no longer the basis: hardware/sunbeam-em7000/heater-wall-board/open-items.md:11 (D2 'Off the board. The header is three-way ... J761 pins 4 to 10 are not on the cable'); SOL-HW-HEATER-WALL-BOARD-ASSEMBLY-JUDGED.C7 (satisfied, names D2); main-board/open-items.md:79 and :81 reserve PE15/PB11.
- **Analysis supporting the owner's decision, in the class definition's terms:** The D6/D7 mains-presence inputs are reserved and not drawn (heater-wall-board/open-items.md:11, D2), so firmware must not take PE15 or PB11 as a heater-off confirmation, and a reading low on either is not evidence of anything. A heater commanded off that still carries current is detected by the mains current measurement instead: SOL-HW-MAIN-BOARD-PROVEN-AND-LAID-OUT.C19 shows the channel resolves 50 mA through outputs commanded off, and a stuck-on heater draws amperes, far above that, so the missing inputs leave no unsafe state undetected. C19 names the second channel of the AMC131M02, and M49 (main board) moves the shunt to channel 0, so the fix for M49 re-proves C19's 50 mA resolution on the new channel and this analysis stands on that re-proof.
- **Re-review that closed it:** none yet.

#### Closed by analysis: 0

None.

#### Dispositioned against an existing record or sign-off (class kept, C6): 3

##### M60 · safety (also respin) · heater-wall-board
safety (also respin)
- **Location:** T911 pads 1-2 and T921 pads 1-2, TO-220 oval pads at 2.54 mm pitch
- **Defect:** The copper gap between the A1 (RET) and A2 (OUT_x) triac pads is 1.04 mm, below the 1.5 mm clearance and 2.6 mm creepage, with up to 253 V across it when the triac is off.
- **Verification:** D101: confirmed by the first verifier (verifier's class respin).
- **Severity (assigned by the operator 2026-12-01, C13):** safety and also a respin. A tracking bridge across it makes the heater permanently conduct with the command off, an unsafe machine state whatever the fix costs. It is also a respin because the pad pitch and copper cannot be changed by hand. Signed separation-basis exception for this pair: Heater-wall-board record: mains_to_mains creepage and clearance ['T911.1','T911.2'] and ['T921.1','T921.2'], accepted_mm 1.03, owner 2026-11-19; the 1.04 mm gap is above the accepted figure
- **Records check (homework):** status `settled`. Evidence: hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml:554-575 (T911.1/T911.2 creepage and clearance, accepted_mm 1.03; 'Measured on the committed board: 1.04 mm; accepted down to 1.03 mm'), owner 2026-11-19, W-9 1b 'sign as accepted'. Does the recorded reason still hold against the defect as confirmed: yes. Factual note: Exactly this pair and figure (1.04 mm above 1.03 accepted); reasoned as functional insulation in one switched branch, bounded by K201 and the stuck-on current threshold (C10, firmware not delivered) and element thermostats. Reviewer's 'heater permanently on' is the accepted consequence.
- **Disposition:** Dispositioned against hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml:554-575 (T911.1/T911.2 creepage and clearance, accepted_mm 1.03; 'Measured on the committed board: 1.04 mm; accepted down to 1.03 mm'), owner 2026-11-19, W-9 1b 'sign as accepted'. Class kept: the finding is dispositioned under C6 against the signed separation-basis exception for exactly this pair, so it is not lowered under C13.
- **Re-review that closed it:** none yet.

##### M69 · safety (also respin) · heater-wall-board
safety (also respin)
- **Location:** T911 pad 3 (59.74,22.86) and T921 pad 3 (35.14,22.86) vs pad 2 and the OUT_C/OUT_S pours
- **Defect:** The triac gate pad is 1.04 mm from the A2 pad and its OUT_x pour (1.96 mm to the diagonal pour edge), below 1.5 mm clearance and 2.6 mm creepage.
- **Verification:** D127: confirmed by the first verifier (verifier's class respin).
- **Severity (assigned by the operator 2026-12-01, C13):** safety and also a respin. A tracking bridge from A2 to the gate in a condensing enclosure gives an uncommanded or stuck-on heater, an unsafe machine state whatever the fix costs. It is also a respin because the pad pitch and pour cannot be changed by hand. Signed separation-basis exception for this pair: Heater-wall-board record: mains_to_mains creepage and clearance ['T911.2','T911.3'] and ['T921.2','T921.3'], accepted_mm 1.03; and creepage ['T911.3','/Coffee heater switch/OUT_C'] and ['T921.3','/Steam heater switch/OUT_S'], accepted_mm 1.49 (owner 2026-11-19 and 2026-11-29); the 1.04 and 1.96 mm figures are above them
- **Records check (homework):** status `settled`. Evidence: hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml (T911.2/T911.3 and T921.2/T921.3 accepted_mm 1.03, owner 2026-11-19; T911.3 vs /Coffee heater switch/OUT_C and T921.3 vs /Steam heater switch/OUT_S accepted_mm 1.49, owner 'I agree, sign the 11.', 2026-11-29). Does the recorded reason still hold against the defect as confirmed: yes. Factual note: Both figures are above the accepted ones (1.04 > 1.03; 1.96 > 1.49), so the signed entries cover them.
- **Disposition:** Dispositioned against hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml (T911.2/T911.3 and T921.2/T921.3 accepted_mm 1.03, owner 2026-11-19; T911.3 vs /Coffee heater switch/OUT_C and T921.3 vs /Steam heater switch/OUT_S accepted_mm 1.49, owner 'I agree, sign the 11.', 2026-11-29). Class kept: the finding is dispositioned under C6 against the signed separation-basis exception for exactly this pair, so it is not lowered under C13.
- **Re-review that closed it:** none yet.

##### M95 · safety · heater-wall-board
safety
- **Location:** U911/U921 pad 5 (NC, floating) between pads 4 and 6
- **Defect:** The floating pad 5 sits 1.04 mm from pads 4 and 6 so creepage between those mains terminals is 2.08 mm against 2.6 mm.
- **Verification:** N24: confirmed by the first verifier (verifier's class respin).
- **Severity (assigned by the operator 2026-12-01, C13):** safety. A tracking bridge from pad 4 to pad 6 drives the gate from OUT_x and turns the heater on with the command off, an unsafe machine state whatever the fix costs. The owner can scrape the unconnected pad 5 copper away by hand (leaving 3.58 mm), so it is not also a respin. Signed separation-basis exception for this pair: Heater-wall-board record: mains_to_mains creepage and clearance ['U911.5','U911.4'], ['U911.5','U911.6'], ['U921.5','U921.4'], ['U921.5','U921.6'], accepted_mm 1.03, owner 2026-11-19; the 1.04 mm gaps are above the accepted figure
- **Records check (homework):** status `settled`. Evidence: hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml:714-871 (U911.5/U911.4 and U911.5/U911.6, U921 likewise, accepted_mm 1.03, owner 2026-11-19, W-9 1b); plus U911.5 vs OUT_C / HEAT_C_OPTO_MT entries at :987-:1002. Does the recorded reason still hold against the defect as confirmed: yes. Factual note: Same pairs, 1.04 mm above 1.03. Pad 5 is the NC substrate pad; reviewer's remedy (scrape copper) is irrelevant to the sign-off. Bridge consequence is the accepted 'heater on' bounded by K201/thermostats.
- **Disposition:** Dispositioned against hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml:714-871 (U911.5/U911.4 and U911.5/U911.6, U921 likewise, accepted_mm 1.03, owner 2026-11-19, W-9 1b); plus U911.5 vs OUT_C / HEAT_C_OPTO_MT entries at :987-:1002. Class kept: the finding is dispositioned under C6 against the signed separation-basis exception for exactly this pair, so it is not lowered under C13.
- **Re-review that closed it:** none yet.

### Bodge, bring-up and note defects (19)

| ID | Class (assigned by the operator 2026-12-01) | Board | Location | Defect | Verification | Why this class | Disposition | Re-review that closed it |
|---|---|---|---|---|---|---|---|---|
| M14 | bodge | heater-wall-board | RV911 and RV921 pads 1-2, 0.60 mm drill | The varistor holes are drilled 0.60 mm finished against 0.6 +/-0.1 mm leads (up to 0.7 mm), so the varistors will not seat. | D17 ✓ | The owner can open the four holes by hand to about 0.9 mm and solder the leads on both faces; no insulation distance is changed. | To be fixed in the design before ordering under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: fix in design; closed by that solution's re-review. Proposed: footprint: RV911/RV921 drill 0.60 to 0.90 mm, pad enlarged to keep the ring and the mains clearance, then re-run the wall board pre-order check | Closed against the re-review of 2026-12-03 (`cdb3629e`, section 9): RV911 and RV921 use the footprint `RV_Disc_D9mm_W5.2mm_P5mm_Drill0.9mm`, drill 0.9 mm on 1.6 mm round pads (ring 0.35 mm), read from the board file. No pass of the re-review raised the drill against the leads; the three RV911 findings it raised are the pad stagger (the old M15, a note) and the lead trim (M82). |
| M15 | note | heater-wall-board | RV911/RV921 footprint Varistor RV_Disc_D9mm_W5.2mm_P5mm | The pad pair is diagonal (5.59 mm pitch) and the outline is an axis-aligned rectangle that does not represent the diagonally set disc body. | D18 ✓ | The 5.59 mm pitch is inside the 5.0 +/-1 mm lead tolerance and no neighbouring part is hit, so there is no consequence apart from the drill issue recorded in M14. | Note, kept in this record. | Not changed by the fixes. The re-review raised the same pad stagger again (wb-pinout-F3 bodge, wb-fit/F6 bodge, both low confidence); it maps to this note (section 9). |
| M16 | bodge | heater-wall-board | placement-full.csv / placement-smd.csv rows U911, U921, J931 vs layout | The placement files rotate U911, U921 and J931 by 90 degrees from the layout so they would not land on their pads. | D19 ✓, D110 ✓ | The error is in the production files only; regenerating them from the layout corrects it before assembly with no board change. | Ordering leaf's item: SOL-HW-CONTROLLER-BOARDS-ORDERED.C2 checks the placement rotation convention against the assembler preview; Partly misread: the placement file is deliberately in the assembler's frame (rotation differs from the board editor's by design); the 2026-11-23 preview read pin 1 of U911/U921 correct. J931 (270) has no preview reading; the oracle is the first real preview. | none yet |
| M18 | note | heater-wall-board | U911/U921 pads 1-6 (2.0 x 1.5 mm at +/-4.765 mm) | The opto pads differ from the maker's recommended land pattern (longer, 9.53 mm centre spacing). | D21 ✓ | The inner gap (7.53 vs 7.49 mm), pitch and pin 1 agree and no functional or safety consequence was found. | Note, kept in this record. | none yet |
| M19 | note | heater-wall-board | placement-full.csv rows RV911, RV921, T911, T921 | The placement file has stray rotations (0.11 and 3.55 degrees) and a 0.0017 mm Y offset on the varistors and triacs. | D23 ✓ | The offsets are within hole slack and have no electrical or safety consequence. | Note, kept in this record. | none yet |
| M61 | bodge | heater-wall-board | OUT_C/OUT_S copper necks at T911 pad 2 (57.2, 22.86) and T921 pad 2 (32.6, 22.86) | The heater output copper leaves each triac pad as a 1.5 mm strip about 3 mm long, below the 2.05 mm MainsBranch minimum, carrying 4.8-5.4 A. | D105 ✓ | The owner can add solder or a wire along the short neck by hand; the effect is a local hotspot, not shown to be a fire or shock path. | Dispositioned against hardware/sunbeam-em7000/heater-wall-board/layout-plan.md:49 "Each heavy net leaves its triac pad as a neck of the pad's width (1.5 mm) and reaches its full width at y 27.3"; :48,:112 strips are zones the 2.05 mm track rule does not measure; layout-review.md:278 POWER-2 1.1 closed "overridden by: BOARD-1 and BOARD-13 with MAINS-1". Closed by evidence under REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7: the neck is the pad's width, 1.5 mm, about 3 mm long, in 1 oz (35 um) copper (fabrication-notes.md): R = 1.72e-8 x 3e-3 / (1.5e-3 x 35e-6) = 0.98 mohm, so 5.38 A dissipates 5.38^2 x 0.98e-3 = 28 mW; conduction along the copper to the pad and strip at each end (400 W/mK x 5.25e-8 m2 / 3e-3 m = 7 mW/K per end) holds the rise to about 2 K before any loss to the board and air, so there is no hotspot. | none yet |
| M62 | bring-up | heater-wall-board | T911/T921 tabs on the shared earthed aluminium plate | The triac tab temperature margin (tab at or below about 116 C at 253 V, 35 C ambient) cannot be shown because the plate-to-wall heat path is not given. | D106 ✓ | Only measurement of tab temperature on the built board can settle it. | To be fixed in the design before ordering under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: fix in design; closed by that solution's re-review. Proposed: Enlarge the spreader plate to the divided record's 80 x 30 mm (or add thermal paste/pad to the wall) so the junction at 40 degC and h=5 is under 125 degC; plate is a case part, not PCB copper. | Closed against the re-review of 2026-12-03 (`cdb3629e`, section 9) by the arithmetic in `case-record.md` (Junction temperature at the 85 mm bar): 117.6 degC at 40 degC air, h = 5, Rc = 3 K/W, 7.4 K under 125 degC. The re-review raised the plate-to-wall path again as bring-up-class (wb-power-mains-F10, wb-cross/F6, low confidence); that is the measurement already carried (`bring-up-provision.md`, the tab barrier and temperature row), not a new defect. |
| M70 | note | heater-wall-board | F.Cu OUT_S track vs OUT_C_F1 pour, RET band vs T921 pads 2-3, RET to OUT_x pour gaps | Several mains-to-mains gaps (2.64-2.70 mm) pass the 2.6 mm creepage limit by only 0.04-0.10 mm. | D128 ✓ | No gap is below the declared limit, so there is no consequence for the board; the PD3 question is recorded in M63. | Note, kept in this record. | none yet |
| M75 | bodge | heater-wall-board | production/gerbers/ (no F_Paste/B_Paste) and heater-wall-board-job.gbrjob | The gerber set has no solder-paste layer for the six SMD parts and the job file revision is 'rev?'. | D148 ✓ | The paste geometry exists in the design; re-plotting the paste layers and setting a revision corrects it before assembly with no board change. | To be fixed in the design before ordering under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: fix in design; closed by that solution's re-review. Proposed: parts-only: add F_Paste/B_Paste to the export and the layers table; set the title-block revision (no copper change) | Closed in the design against the re-review of 2026-12-03 (`cdb3629e`, section 9): the board's title block carries the revision `v1`, and the review folder's job file reads `v1`; the method's export names `F.Paste,B.Paste` (`docs/board-design-method.md`, step 1) and `production-files-check.md` states it. **Not re-exported:** the review folder's export command (section 2, step 5) is the pinned review's and has no paste layers, so wb-production/F5 raised the missing paste file again; that is the folder, not the design. |
| M76 | bodge | heater-wall-board | F.SilkS labels OUT_C (38.45,82) and COFFEE (40.575,82) vs J911 at x 44.0 | The J911 labels sit 3.4-5.5 mm left of the tab and read as belonging to J921, so the coffee and steam leads could be swapped. | D149 ✓ | The owner can relabel the tab by hand before fitting leads; the board copper is correct. | To be fixed in the design before ordering under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: fix in design; closed by that solution's re-review. Proposed: layout-local: move the OUT_C and COFFEE text to sit over J911 (silk text only) | Closed against the re-review of 2026-12-03 (`cdb3629e`, section 9): the silk text OUT_C is at x 42.9 and COFFEE at x 43.6 (y 79.575), 1.1 mm and 0.4 mm from the J911 tab at x 44.0 (they stood 5.5 and 3.4 mm to its left). No pass of the re-review raised the label position. |
| M77 | bodge | heater-wall-board | F.Fab text 'DASHED BOXES: NO COAT' / 'SEE FABRICATION-NOTES.MD' (pcb lines 4107-4121) | The no-coat instruction and the file it cites never reach the manufacturer. | D151 ✓ | The owner can pass the instruction with the order or mask the areas by hand before coating. | Owner hand work kept (the owner applies the conformal coat after bring-up, if at all; the enclosure is mostly sealed). Dispositioned against hardware/sunbeam-em7000/heater-wall-board/fabrication-notes.md:56 keep-outs are on F.Fab 'which the assembly drawing shows and the maker does not build'; :64 the owner coats after bring-up. | none yet |
| M82 | bodge | heater-wall-board | T911/T921 lead tips vs the tray floor | Untrimmed triac leads protrude 6.4-8 mm below the board against 3.4 mm of clearance to the tray floor. | D157 ✓ | The owner can trim the leads to about 3 mm by hand. | Accepted by the owner (2026-12-02), a stated consequence that does not stand in for a fix: the triac leads are hand-trimmed flush after soldering and the tray is not deepened. Recorded under SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER and checked in its re-review. | Closed against the re-review of 2026-12-03 (`cdb3629e`, section 9) as the owner's acceptance of 2026-12-02: the leads are trimmed by hand after soldering (`fabrication-notes.md`, the soldering step; `case-record.md`, Triac lead ends under the board and owner list item 2) and the tray is not deepened. wb-fit/F1 raised the same untrimmed-lead point again from the files its folder held; it maps to this finding and adds nothing. |
| M83 | bodge | heater-wall-board | J931 PZ254V-11-03P at (63.18, 58.2) | J931 is an unshrouded, unkeyed 3-pin header, so a housing can be mated reversed. | D159 ✓ | A reversed plug swaps pins 1 and 3 and does not energise either heater; the owner can mark or key the header by hand. | To be fixed in the design before ordering under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: fix in design; closed by that solution's re-review. Proposed: footprint: a shrouded keyed 2.54 mm header (box-header class) in the same positions | Closed against the re-review of 2026-12-03 (`cdb3629e`, section 9): J931 is the shrouded keyed JST B3B-XH-A (`Connector_heater-wall-board:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical_EdgeSilk`, pad 1 square, same position (62.5, 58.2)). The re-review raised only the stale datasheet-index rows (wb-pinout-F4, wb-fit/F8, wb-cross/F9) and the housing's reach to the board edge (note, section 9). |
| M84 | bodge | heater-wall-board | J911/J921/J941 blade tabs vs the case lid (z 20.95) | A seated insulated receptacle leaves only 1-4 mm under the lid, so heater leads cannot bend sideways. | D160 ✓ | The case is a printed tray the owner can modify and the leads can be re-routed by hand. | Dispositioned against hardware/sunbeam-em7000/heater-wall-board/case-record.md:237 "a receptacle is pushed on ... with the lid on"; :412 blade bays face down; :320 "Boots and wires in the bays". Closed by evidence under REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7: each blade stands in its 8.9 x 14.89 mm bay, which faces down, and the receptacle is pushed on along the bay's axis with the lid on (case-record.md :237, :412, :320); the boot leaves 2.075 mm to the blade and the leads leave through the bay, so no sideways bend under the lid is needed; the case is a printed part the owner can change. | none yet |
| M87 | note | heater-wall-board | T911/T921 tab face at y 20.00 vs plate drawn on F.Fab to y 20.25 | The triac tab face has 0.25 mm nominal interference with the drawn plate face. | N9 ✓ | The interference is absorbed by the oversize drill slack and is not a clearance or insulation problem, so there is no consequence for the board. | Note, kept in this record. | none yet |
| M89 | bring-up | heater-wall-board | T911/T921 pads 1-3, 1.1 mm drill (T4 C1.100) | The 1.1 mm hole is below the 1.12 mm lead diagonal at the top of the BTA16 lead tolerance. | N12 ✓ | Only a test fit of the real triacs on the built board settles whether they insert. | To be fixed in the design before ordering under C7 (REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7) by SOL-HW-CONTROLLER-BOARDS-REVIEW-FINDINGS-FIXED-BEFORE-ORDER: fix in design; closed by that solution's re-review. **Closed in the design by the owner's decision of 2026-12-02:** T911/T921 pads 1-3 drill 1.1 -> 1.2 mm on 1.56 mm pads (the pad centres and the 2.54 mm pitch are kept; ring (1.56 - 1.2) / 2 = 0.18 mm, the maker's absolute minimum for 2-layer 1 oz boards, `manufacturer-limits.yaml`), because ST DS2114 allows a lead diagonal of 1.124 mm (thickness 0.49 to 0.70, width at most 0.88) and the 1.1 mm hole finishes at 1.02 mm at its tolerance. The pad gap is 2.54 - 1.56 = 0.98 mm, so the eight T911/T921 pin-pair entries of `separation-basis.yaml` are re-signed at 0.97 mm (were 1.03 mm; `owner-sign-off.md`, amendment of 2026-12-02), the board's minimum annular rule is 0.18 mm (`design-rules.md`) and the case's lead play is 0.355 mm (gap to the plate 0.230 to 1.765 mm, `case-record.md`). The 1.2 mm hole finishes at 1.12 mm at its tolerance, 0.004 mm under the 1.124 mm square-corner diagonal of a lead at both maxima; the owner accepted that residue on 2026-12-02: it needs both datasheet lead dimensions at their maximum and the hole at its tolerance minimum at once, which he judges very unlikely. Closed in the design by the owner's decision of 2026-12-02, with the 0.004 mm residue accepted by the owner for that reason. | Closed against the re-review of 2026-12-03 (`cdb3629e`, section 9): T911 and T921 pads 1-3 are drilled 1.2 mm on 1.56 x 2.5 mm oval pads (read from the board file); the owner accepted the 0.004 mm residue on 2026-12-02. wb-pinout-F5 (note, low confidence) restates the lead-diagonal margin, which is that accepted residue. |
| M90 | note | heater-wall-board | F.SilkS text 'BREW STATE' at (64.3, 80.3) | A stray 'BREW STATE' label from another board is on the wall board silkscreen. | N13 ✓ | It is silkscreen only with no copper or function. | Note, kept in this record. | none yet |
| M99 | bodge | heater-wall-board | Lid screw at case position [23.75, 80.50] (board xy 43.75, 101.50) | The lid screw lies beyond the printed tray's far wall with nothing to engage. | N44 ✓ | The case is a printed tray the owner can reprint or add an ear to by hand; the board has no hole for it. | Dispositioned against hardware/sunbeam-em7000/heater-wall-board/case-record.md:17 "one window 8.7 mm wide at the far end, centred under the lid screw, where the tray's square tab (8.0 mm wide) stands flush"; :101 lid screw at u 23.75, v 80.50, M3 x 10. Closed by evidence under REQ-HARDWARE-PROVEN-BEFORE-MADE-001.C7: the finding's premise is not what the case record draws: the lid's rim has one window 8.7 mm wide at the far end, centred under the lid screw, where the tray's square tab (8.0 mm wide) stands flush (case-record.md :17), so the M3 x 10 screw at u 23.75, v 80.50 (:101) engages the tab; the board is not involved. | none yet |
| M100 | bodge | heater-wall-board | J941 (TAB_RET), J921, J911 vs the original five terminals | The wall board brings out three tabs and the retained harness has no lead for the RET (neutral) tab. | N45 ✓ | The owner can add or extend a neutral lead by hand; until fitted both heaters stay open-circuit, which is safe. | Owner hand work kept (the owner makes the harness wiring and leads). Dispositioned against hardware/sunbeam-em7000/heater-wall-board/open-items.md:13 D8 "the return wire ends in a female push-on; a pad would remove a blade and two hand joints"; DEL-HW-HEATER-WALL-BOARD-DESIGNED.C14 (element harness designed). | none yet |

### Board-to-board interface defects (in both records)

The cable and connector between the two boards (the main board's J761 to the wall board's J931) were read from both boards together by the interface session and by the cross-block sessions. Defects on that interface are recorded in the main board's record and in the heater wall board's record alike, so that either board's owner action sees them. They are: **M9** (note, first classed safety), **M40** (safety). Each is written out in full above.

Two other confirmed defects, **M1** (note, first classed safety, main-board), **M31** (bodge, main-board), were also reported by the interface session; their subject lies on the main board and they appear in the main board's record only. 2 of the 26 confirmed defects in this record are interface defects.

### Claims the verifiers did not confirm (26)

Each is recorded with the verifier's reason (C10). The reason shown is the start of the verifier's own text; the full text, with its evidence, is in `score/real-1/verify/<id>.json` (and `<id>-v2.json`). These have no severity: a claim that is not confirmed is not a defect of this record. The last column is the risk triage of the owner's decision of 2026-12-01 (C7): a claim with more than a low risk of needing correction on the delivered board is to be fixed in the design before ordering; the others are recorded low with the reason. Location and claim are cut for the table; the full claim is in `clusters.json` (D ids) and `merge.json` (N ids). `cannot-tell` means the folder could not settle it, not that the claim is wrong.

| ID | Board | Location | Claim | Claimed class | Verifier verdict | Verifier's reason | Risk triage and disposition (C7) |
|---|---|---|---|---|---|---|---|
| D22 | heater-wall-board | Sheet 400, J941 (TE 63849-1, C86469), net /RET; PCB footprint J941 at (24.5, 90.04) rot … | The TE 63849-1 drawing gives no current rating. The extract marks it 'unsourced'. J941 carries the combined return current, 5.38 A plus 4.80 A, about 10.2 A, through two … | bring-up/note | cannot-tell | The claim's facts are right, but they do not add up to a defect the files can show. (1) The TE 63849-1 drawing (datasheets/TE_Connectivity_63849-1.pdf; the .txt copy is empty) gives no current rating. It cites application spec 114-2115 … | Low risk by triage: Arithmetic: TE 63849-1 blade 6.35 x 0.8 mm = 5.1 mm2 brass; at 10.18 A that is 2.0 A/mm2, blade dissipation about 6.5e-8 x 0.010 / 5.1e-6 = 0.13 mOhm -> 13 mW. J941 lands on two 1.4 mm plated holes (3 mm pads) inside the RET pours (5.8 mm wide on F and B), which at 5 A per layer is inside the IPC-2221 external 1 oz width (about 2 mm for 20 K). Rating is unpublished only; the temperature is read at bring-up M18 (S-57, S-61 z10) as confirmation. |
| D24 | heater-wall-board | U911 and U921 pins 1 and 2 on J931 pins 1 to 3; nets /+5V_WB, /HEAT_C_LED_K … | The opto LED anode is connected straight to +5V_WB (J931 pin 1) and the cathode straight to J931 pin 2 or 3. There is no current-limiting resistor on this board. | bring-up | cannot-tell | The claim's facts are right, but the folder cannot show that they make a defect. design/heater-wall-board.net shows /+5V_WB joins only J931.1, U911.1 and U921.1. It shows /HEAT_C_LED_K joins only J931.2 and U911.2, and /HEAT_S_LED_K joins … | Low risk by triage: The main board supplies the limit: R763/R773 180 ohm in series with Q761/Q771 give about (5-1.3-0.02)/180 = 20 mA, above the 5 mA IFT max and below the 60 mA absolute maximum of the MOC3083 LED. The wall board needs no resistor of its own. |
| D103 | heater-wall-board | Gate chain U911 pin 4 → R911 → R912 → T911 G; same on the steam side. 200 Ω + 200 Ω = 400 … | The gate loop is 400 ohm. For the BTA16-BW (IGT 50 mA max, quadrants I-III), the opto-triac must therefore deliver at least 50 mA x 400 = 20 V plus VTM 3 V plus VGT 1.3 … | bring-up/note | not-confirmed | The netlist confirms the gate chain and its 400 ohm total. The arithmetic is also right, but the conclusion drawn from it is not. The loop is U911 pin 4 to R911 (200 ohm) to R912 (200 ohm) to T911 gate. U911 pin 6 is on OUT_C with T911 A2 … | Low risk by triage: Gate chain 400 ohm needs about 24.3 V across it for 50 mA IGT; the MOC3083's 20 V VINH inhibits turn-on only, and once its internal triac latches near zero crossing it stays on while the LED current flows, so the gate current rises with the line voltage to IGT within a few degrees of the crossing (about 24-34 V, 0.3-0.5 ms in). Standard zero-cross opto with series gate resistance; the triac still fires every half-cycle. |
| D104 | heater-wall-board | RV911 and RV921 across T911 and T921 (OUT_C-RET, OUT_S-RET); U911 and U921 pins 4-6; the … | The 07D471K is rated 300 Vac, which is fine for 253 V. Its clamp is 775 V at only 10 A (8/20 us), close to the triac's 800 V VDRM and 900 V VDSM. At the 1200 A the … | note/safety | not-confirmed; further verifier: not-confirmed | The datasheet numbers the claim quotes are correct. The conclusion drawn from them is not supported by the files. (1) The 1200 A figure is the varistor's 8/20 us withstanding surge rating. It is not a current this circuit can drive through … | Low risk by triage: The 1200 A on the 07D471K is its 8/20 us withstand rating; the heater element (47-52.7 ohm) is in series with the triac and varistor, so a 2.5 kV category-II impulse can drive at most (2500-775)/47 = 37 A through the varistor, at which the clamp is nearer 775 V than higher; VDRM 800 V / VDSM 900 V against 775 V at 10 A leaves the triac inside its non-repetitive rating. |
| D107 | heater-wall-board | J931 pins 2 and 3 (nets HEAT_C_LED_K and HEAT_S_LED_K) and the LED-anode supply +5V_WB on … | The LED is an active-low sink from a 5 V anode, but the command comes from a 3.3 V controller (STM32H743 on the main board). This board has no pull-up of the cathode to … | safety | cannot-tell; further verifier: cannot-tell | The claim has two halves. The first is true in this folder. The second, that a 3.3 V controller drives the cathode directly, cannot be checked here. On this board the MOC3083 input LED of U911 (coffee) and U921 (steam) has its anode (pin … | Low risk by triage: The main board drives the LED cathode with an AO3400A N-FET sink (Q761/Q771, 100 ohm gate from the 3.3 V controller), not a push-pull 3.3 V output; when off the FET is open and the LED has no current path, so there is no 3.3 V 'high' that could leave 1.7 V across the LED. |
| D109 | heater-wall-board | Edge.Cuts: slots at y 49.44 to 50.94 and 65.46 to 66.96, from x 51.75 to the board edge … | The two open-ended slots leave the low-voltage tongue carrying J931 (y 50.94 to 65.46, x 51.75 to 65) attached to the rest of the board only at its left end. Its pads … | bring-up | not-confirmed | The geometry in the claim is right, but the stated effect does not follow from it. The two slots and the tongue are as described. The tongue is 14.52 mm wide, 1.6 mm thick, and joined to the board along its whole left end, with a free end … | Low risk by triage: Verifier's estimate: tongue 14.52 mm wide, 1.6 mm thick, root the full width; a 10 N plug force 6-11.5 mm from the root bends it about 0.06 mm and gives about 19 MPa root stress, far below FR4 flexural strength (tens of MPa higher). |
| D124 | heater-wall-board | Heater supply as a whole; J941 (TAB_RET, net /RET). | With both heaters on, the draw exceeds the 10 A outlet rating at the top of the supply span. Coffee is 253/52.7 = 4.80 A and steam is 253/47.0 = 5.38 A, so 10.18 A … | bring-up | not-confirmed | The arithmetic is mostly right, but it doesn't show a defect on this board. At 253 V the cold resistances 52.7 Ω and 47.0 Ω give 4.80 A + 5.38 A = 10.18 A. J941's Rating field in design/400-return-landing.kicad_sch and … | Low risk by triage: 10.18 A is a bound (cold resistances at 253 V, both on); 9.26 A at 230 V and 9.66 A at 240 V; the wall board carries 10.18 A through J941 with the arithmetic shown in D22. The outlet current is a property of the machine, not a board defect. |
| D125 | heater-wall-board | Spreader plate fixings: T911 and T921 tab screws M3 x 5 into tapped holes in a 5 mm thick … | A 5 mm screw must pass through the insulated TO-220 tab and leave the remainder in the 5 mm plate. That is well under the 5 mm plate thickness but leaves only about … | bring-up | not-confirmed | The claim's arithmetic is mostly right but it does not amount to a defect. The M3 x 5 screw is 5 mm long under the head. The ST package drawing gives the tab thickness (b2) as 1.23-1.32 mm. That leaves about 3.7 mm of thread in the plate … | Low risk by triage: ST package drawing b2 = 1.23-1.32 mm tab, so M3 x 5 leaves about 3.7 mm (7 threads, 1.2 x diameter) in a 5 mm plate and cannot bottom; 0.55 N.m recommended / 0.70 N.m maximum are within M3 steel/aluminium thread capacity. |
| D126 | heater-wall-board | F.Cu pour OUT_C_F0, polygon corner (56.45,24.97) and diagonal to (52.95,28.47) (kicad_pcb … | The coffee pour wraps closer to the RET pad than its steam twin. The gap from the RET pad 1 lower arc to the OUT_C pour diagonal is 1.37 mm, points … | respin | not-confirmed; further verifier: not-confirmed | The gap figures in the claim do not match the layout. The pour asymmetry it points to exists, but it does not make a defect at this location. T911 pad 1 (RET) is a 1.5 x 2.5 mm oval centred on (54.66,22.86), so its lower arc has radius … | Low risk by triage: Verifier recomputed the gap from the pad arc (0.4 mm drill offset moves only the hole): 1.65 mm, not 1.37 mm; the steam twin is 1.67 mm. Both exceed the 1.5 mm clearance basis. |
| D129 | heater-wall-board | Mains copper at the open right board edge x=65: U911 pad 4 (right edge 63.93), OUT_S_F0 … | Mains copper (OPTO_MT pad, OUT_S pour and track) is 1.05-1.07 mm from the bare board edge. The case leaves 3.0 mm of air to the right wall, and the wall is the touchable … | note | not-confirmed | The copper positions are right, but they don't make a defect. U911 pad 4 (net HEAT_C_OPTO_MT) has its right edge at 63.93, which is 1.07 mm from the board edge at x=65. The OUT_S_F0 pour reaches 63.93, also 1.07 mm from the edge. The 2.1 … | Low risk by triage: Mains copper 1.05-1.07 mm from the board edge; the case leaves 3.0 mm of air to the wall, so the air path copper-to-wall is above 4.0 mm, over the reinforced 3.0 mm clearance. |
| D150 | heater-wall-board | production/parts-list/parts-list-full.csv line 3: J931, C2937625 | J931 is listed as PZ254V-11-03P with catalogue number C2937625. The sibling XFCN PZ254V-11-xxP rows in the datasheet index use C492401 for the 2-pin and C492404 for the … | note | not-confirmed | The claim guesses that the 3-pin header should be C492402 because the 2-pin and 5-pin siblings are C492401 and C492404. That is a guess from numbering, and the files do not support it. production/parts-list/parts-list-full.csv line 3 lists … | Low risk by triage: J931 is listed as XFCN PZ254V-11-03P with C2937625 in the parts list, the extract and the datasheet index (productCode=C2937625). LCSC numbers need not run in sequence across pin counts, so the claimed C492402 is a guess. |
| D152 | heater-wall-board | Rotation offsets by package, placement minus layout (mod 360). Positions of all 14 parts … | Tab_TE_63849-1 (J911, J921, J941): offset 0 for all three. R_1206 (R911, R912, R921, R922): offset 0 for all four. SMDIP-6 (U911, U921): -90 for both. TO-220 (T911 … | note | not-confirmed | The listed offsets are arithmetically right, but they show no defect. I took placement rotation minus layout rotation, mod 360, for every part. J911, J921 and J941: 90-90 = 0. R911, R912, R921 and R922: 0. U911: 0-90 = -90. U921: 180-(-90) … | Low risk by triage: Rotation is a placement-file matter: every part of the package carries the same offset and Y is negated (placement = -(pcb angle)), so no part departs from its package. The assembler's preview is compared part by part before payment (ordering-record.md, production-files-check.md), and a correction is an edit to the placement file, not to the board. |
| D158 | heater-wall-board | Case lid screw at case (23.75, 80.5), board frame (43.75, 101.5); nearest mains copper is … | The M3 countersunk lid screw is driven from the outside of the lid, so it is touchable, and it sits about 7.4 mm from the nearest coffee-heater mains copper (axis to … | safety | not-confirmed; further verifier: not-confirmed | The geometry in the claim is right, but the 10.0 mm creepage it tests against is the wrong requirement for a touchable screw, so no defect follows. The lid screw is at board (43.75, 101.5). The nearest coffee-heater mains copper is the … | Low risk by triage: The 10.0 mm creepage and 3.0 mm clearance rows are for mains to low-voltage circuits; the lid screw is touchable, which the basis judges by the heater-switch (reinforced) and plate barriers. 7.4 mm axis to copper is over the 3.0 mm clearance and the lid screw is on a plastic lid with no conductive path to the copper. |
| D161 | heater-wall-board | H3 tooling hole at (57.0, 94.5) beside H1 at (61.5, 92.5) | The tooling hole is 4.9 mm from the centre of the board's only fixing screw. The printed boss around an M3 thread-forming screw is typically 7 mm or more across (radius … | bring-up | not-confirmed | The positions and the distance are right, but the claimed overlap does not follow from the files. H3 sits at (57.0, 94.5) and H1 at (61.5, 92.5), so they are sqrt(4.5^2 + 2.0^2) = 4.92 mm apart. H1 is at the board's only screw fixing … | Low risk by triage: H3 (57.0, 94.5) to H1 (61.5, 92.5) is 4.92 mm; with the claim's own 7 mm boss (3.5 mm radius) the boss edge is 1.42 mm from H3 centre and H3 reaches 0.72 mm, leaving about 0.7 mm. Overlap needs a boss radius above 4.2 mm. |
| D164 | interface | WB_RET return path: heater-wall-board J941 (blade tab at 24.5, 90.04, RET zone) to the … | Up to 10.18 A of combined heater return current (both heaters on, at 253 V) crosses between the boards through one 6.3 mm TE 63849-1 PC tab on each end and one wire. The … | bring-up | cannot-tell | The numbers in the claim check out, but the files cannot show that the tab or wire is inadequate. The heater-wall-board /RET net runs from J941 pin 1 to RV911 and the triac return side, and the main-board net on J110 pin 1 is shared with … | Low risk by triage: Same arithmetic as D22: 6.35 x 0.8 mm brass blade at 10.18 A (2 A/mm2, about 13 mW blade dissipation) and 5.8 mm RET pours at 5 A per layer; the harness wire and receptacles are the owner's retained harness (out of scope of C7). M18 reads the tab temperature at bring-up. |
| N8 | heater-wall-board | T911/T921 copper top edge y=22.01; dashed 'no coat' boxes y 19.45-20.25 (pcb lines … | Mains copper at 253 V (OUT_C/OUT_S/RET pads and pours) reaches y=22.01. The earthed plate region marked by the dashed boxes is at y≈20.25. Copper to plate is 1.76 mm … | bring-up | not-confirmed | The copper figures are right, but the claimed creepage failure does not follow from them. In the PCB, the OUT_C, OUT_S and RET copper around the T911 and T921 pads reaches y=22.01, and the board edge (Edge.Cuts) is at y=21.0, so copper to … | Low risk by triage: Creepage path to the earthed plate crosses 1.01 mm of board to the edge then air to the plate at z 6.0 mm above the board face (case yaml): the path to the plate is over the plate's 6.0 mm height, not 1.01 mm; 1.76 mm clearance meets 1.5 mm. |
| N18 | heater-wall-board | design/heater-wall-board.kicad_pcb lines 3912-3959, gr_text '1 +5V_WB' (55.55,59.7), '2 … | The pin legend is stacked vertically, 1.5 mm apart, left of and below the header. The header runs along X: pad 1 (rect) at x=63.18, pad 2 at x=60.64 and pad 3 at x=58.1 … | bodge/note | cannot-tell | The claim is about silkscreen text placement and pad coordinates in the layout file. I listed the whole folder, and design/heater-wall-board.kicad_pcb is not in it. Glob for **/*.kicad_pcb returns nothing. The folder holds only the … | Low risk by triage: Silkscreen only: the three positions are named in the sheet and the 'TO MAIN BOARD J761' legend; copper and function are unaffected. A cable fitted reversed puts 5 V in reverse across each MOC3083 LED (within the opto-triac LED's typical 6 V reverse rating) and cannot fire the triacs. |
| N19 | heater-wall-board | Sheet 300 low-voltage interface, the +5V_WB, HEAT_C_LED_K and HEAT_S_LED_K lines from … | The three lines go from the connector to the optos with no filter, clamp or series element. HEAT_*_LED_K is netclass 'Noisy', and the board sits next to mains switching. … | note | not-confirmed | The topology is as the claim describes, but no defect follows from it. Sheet 300 and the netlist show J931 pin 1 (+5V_WB) going straight to U911 pin 1 and U921 pin 1. J931 pin 2 (HEAT_C_LED_K, netclass Noisy) goes straight to U911 pin 2 … | Low risk by triage: Opto-triac LED inputs are floating, current-driven (IFT max 5 mA) loads; no failure mechanism is named, and the lines are inside the machine (W-5b ESD). Nothing on this board needs a filter. |
| N26 | heater-wall-board | F.SilkS around x 59 to 64, y 82 to 86.5: the H1 reference text at (61.5, 82.3) over … | The H1 reference designator is printed on top of the 'EM7000' text, which renders as 'EM7?00'. The date text 'v1 2026-11' crosses the H1 mounting hole and its mask … | note | not-confirmed | The claimed positions are wrong, and the silkscreen has no such overlap. H1 is at (61.5, 92.5), not (61.5, 86.5). Its reference text sits at (61.5, 88.3), which is the footprint offset of (0, -4.2) from H1. The 3.2 mm hole spans y 90.9 to … | Low risk by triage: The cited positions are wrong: H1 is at (61.5, 92.5), its reference at (61.5, 88.3), the 'v1 2026-11' text ends near y 87 and the hole starts at y 90.9; no overlap in the F.SilkS render. |
| N28 | heater-wall-board | J931 body and courtyard (x 56.43-64.8, y 56.43-59.97) between U911 and U921; U911/U921 … | J931 is squeezed in. Its courtyard is 0.24 mm from U911's courtyard (y 44.19-56.19) and 0.24 mm from U921's (y 60.21-72.21). The pin-1 pad centre is 1.82 mm from the … | bring-up | not-confirmed | The numbers in the claim are right, but they do not add up to a defect. J931 is at (63.18, 58.2) rotated -90 in design/heater-wall-board.kicad_pcb:2113, with pins running along x at y 58.2. Its courtyard is x 56.33-64.95, y 56.43-59.97. … | Low risk by triage: Courtyard gap 0.24 mm is a courtyard measure; copper gaps are 1.4 mm at the LED-side pads. The pin-1 pad is 1.82 mm from the edge, the body 0.55 mm, and the cable lands on the 3-pin header with no shrouded housing required. Placement rotation offsets follow the per-package rule. |
| N29 | heater-wall-board | U911 and U921 (MOC3083 zero-cross) with R911/R912 and R921/R922 (2 × 200 Ω); command path … | A zero-cross driver can only fire while \|V\| is below its inhibit voltage (12 V typical, 20 V max, about ±0.2 ms around each zero crossing). The brief says the commands … | note | not-confirmed | The part facts are right, but they describe the intended behaviour of a zero-cross driver, not a defect. The MOC3083 datasheet gives VINH as 12 V typical and 20 V max. At 253 V rms the 20 V inhibit window is asin(20/358) = 3.2 degrees … | Low risk by triage: A zero-cross opto-triac gives whole half-cycle control by design (VINH 12/20 V, window about 0.18 ms at 50 Hz); the brief asks only that O1 and O2 are 'commandable per half-cycle' and does not ask for phase control. |
| N37 | heater-wall-board | R921 (51.50, 72.50) and R922 (38.60, 28.50), the series gate chain U921 pin 4, R921 … | The gate chain is two 200 Ω 1206 resistors, 250 mW each with 7.07 V RCWV, and nothing limits the energy if the gate fails. | note/safety | not-confirmed; further verifier: not-confirmed | The chain exists as the claim describes. The netlist has U921 pin 4 -> HEAT_S_OPTO_MT -> R921 -> HEAT_S_GATE_R -> R922 -> HEAT_S_TRIAC_G -> T921 pin 3 (gate), with both parts 200 ohm 1206 at 250 mW and 7.07 V RCWV. But the claim does not … | Low risk by triage: Gate pulse about 40-50 mA for a few hundred microseconds in a 1206 (0.4-0.5 W peak) is inside a chip resistor's pulse capability; 7.07 V RCWV is a continuous figure; a gate fault leaves the heater off, which is the fail-safe direction (the two resistors in series are the limiter). |
| N40 | heater-wall-board | Layer overlaps, not same-layer gaps: F.Cu R911 and R912 pads (x 61.125..62.875) and the … | Mains nets of different potential are stacked directly over one another, separated only by the 1.6 mm FR4 core. | note | not-confirmed | The overlaps exist as described, but they are not a defect. Every pair is mains-to-mains, and the separation basis sets no through-board distance for mains-to-mains. All copper pairs named are mains nets that are electrically one … | Low risk by triage: Every overlapped pair is mains to mains on one heater circuit (at most 253 V); the separation extract sets only on-layer air and surface distances for mains-to-mains, and 1.6 mm of FR4 is far above the dielectric strength needed at 358 V peak. |
| N42 | heater-wall-board | parts lists: footprint heater-wall-board:SMDIP-6_W9.53mm_MOC3083SR2M against part … | The footprint name states the SR2M (tape-and-reel, non-VDE) variant. The part ordered is SVM, which is the V option in a tube. The 9.53 mm lead-to-lead pad span … | bring-up | not-confirmed | The name mismatch is real: the footprint is named ...MOC3083SR2M and the part is MOC3083SVM. It is not a defect, because onsemi's ordering table makes SM, SR2M, SVM and SR2VM the same 6-pin lead-bend package. They differ only in the VDE … | Low risk by triage: onsemi ordering table: SM, SR2M, SVM and SR2VM are the same 6-pin lead-bend package (case 646BY); footprint cites 646BY and its pads at ±4.765 follow the drawing's recommended footprint (7.49 mm inner gap, 10.54 mm outer extent). |
| N43 | heater-wall-board | J931 pin tails under the board, at x 58.1 to 63.18, y 58.2 (case v 37.2) | The PZ254V-11 pin tail is 3.0±0.2 mm. With the board underside at z -1.6, the tail tips sit at z -4.6 to -4.8. The floor top at that v (before the step at v 55) is -6.6 … | bring-up | not-confirmed | The claim puts the tail tips in the wrong place, and its own numbers show no collision either. The XFCN drawing gives 3.0±0.20 mm as the tail length below the insulator. The insulator seats on the board's top surface at z 0, so the tail … | Low risk by triage: The tail 3.0±0.2 mm is measured from the seating plane, not the underside: 3.0-1.6 = 1.4 mm shows below the board, tips at z about -3.0, about 2 mm above the case floor at z -5.0. |
| N55 | interface | Cable ground: main-board J761 pin 4 is GND (main-board.net line 44623). Wall board J931 … | The wall board has no 0 V reference or return conductor of its own. The LED current returns only via the sink wire to Q761 on the main board. | note | not-confirmed | The facts hold, but they are not a defect. The wall board has no ground pin: J931 has three pins only, 1 = +5V_WB, 2 = HEAT_C_LED_K, 3 = HEAT_S_LED_K (heater-wall-board.net nets 1, 6 and 7). Sheet 300 says the cable lands on positions 1 to … | Low risk by triage: The two MOC3083 LEDs are floating two-terminal loads between +5V_WB and each cathode wire; the current returns through the sink wire to Q761/Q771, so no 0 V reference is needed on the wall board. |
