# Production-files check, main board

**Status of this file:** a pending record. Production files were exported for this board on 2026-12-26 (commit and counts below), but no preview has been obtained and no row below has been judged; nothing here was made up. It is completed by the method's ordering step (`docs/board-design-method.md`, steps 1 to 5) and read by whoever approves payment. The board is not ready to pay for until every row holds a verdict.

**Board judged:** exported 2026-12-26 from commit 22e628e1 (the finished board of 2026-12-24); no row is judged yet.
**Tools:** kicad-cli 10.0.7, gerbonara and resvg (homebrew) as installed on the order date.
**Commands:** `kicad-cli pcb export pos`, `production_files.py fetch-footprints`, `placement` (with `--overrides placement-overrides.yaml`), `parts-list`, then `kicad-cli pcb export gerbers` (15 files with the drill and job files) and `drill`, and `production_files.py render`. Counts: placement-full 391 rows, placement-smd 339 rows, parts list 109 rows for 405 designators.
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
