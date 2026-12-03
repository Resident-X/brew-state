# Production-files check, main board

**Status of this file:** a pending record. Production files were exported for this board on 2026-12-03 (commit and counts below), but no preview has been obtained and no row below has been judged; nothing here was made up. It is completed by the method's ordering step (`docs/board-design-method.md`, steps 1 to 5) and read by whoever approves payment. The board is not ready to pay for until every row holds a verdict.

**Board judged:** exported 2026-12-03 from commit e5f45dc9 (design files unchanged since cdb3629e); no row is judged yet.
**Tools:** kicad-cli 10.0.7, gerbonara and resvg (homebrew) as installed on the order date.
**Commands:** `kicad-cli pcb export pos`, `production_files.py fetch-footprints`, `placement` (with `--fitting` a scratch specification marking F701, F711 and F731 owner-fitted, because the assembler's footprint service has no data for their catalogue number C20110600), `parts-list`, then `kicad-cli pcb export gerbers` (15 files) and `drill`. Counts: placement-full 380 rows (the tool's 377 and three hand-appended rows for F701, F711, F731, see `ordering-record.md`), placement-smd 331 rows, parts list 104 rows for 390 designators.
**Preview:** pending: the assembler's preview as saved, with its date. The owner uploads the files and saves the preview (see `ordering-record.md`, the OWNER ACT rows). The rotation direction and origin convention the first real preview shows are recorded here.

### Parts
One row for every placed part, written from the placement file once it exists. None yet.

| Part | Position (file / preview) | Rotation (file / preview) | Polarity or first pin (file / preview) | Catalogue part (record / parts list) | Verdict | Why |
|---|---|---|---|---|---|---|
| every placed part | pending | pending | pending | pending | pending | pending |

### Layers
| Layer | File | Compared with | Verdict | Why |
|---|---|---|---|---|
| F.Cu | pending | pending | pending | pending |
| In1.Cu to In4.Cu | pending | pending | pending | pending |
| B.Cu | pending | pending | pending | pending |
| F.Mask | pending | pending | pending | pending |
| B.Mask | pending | pending | pending | pending |
| F.SilkS | pending | pending | pending | pending |
| B.SilkS | pending | pending | pending | pending |
| Edge.Cuts | pending | pending | pending | pending |
| drill | pending | pending | pending | pending |
