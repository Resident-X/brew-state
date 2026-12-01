# Varistor footprint correction: inspection record

Records the checks behind `SOL-MAIN-BOARD-VARISTOR-FOOTPRINT-MATCHES-ITS-STAGGERED-LEADS.C2` and `.C3`. The change is commit `0cc89e51` with the follow-ups `bcb756c2` and `3c1ed988`, judged against `54e5ba51` (the main it branched from).

## What changed

- Footprint `RV_Disc_14D471K_P7.5mm`: pad 1 at (0, 0), pad 2 moved from (7.5, 0) to (7.5, 3.0); drill 1.1 mm and pad 2.1 mm kept; body, courtyard and silk redrawn around the pair (17.0 by 6.2 mm).
- RV101: pad 1 (LINE) from (15.5, 62.6) to (15.5, 64.1), pad 2 (NEUTRAL) from (8.0, 62.6) to (8.0, 61.1), rotation 180 degrees as before. The body and courtyard stand where they stood, so no other part moved.
- The locked In2 `NEUTRAL pour In2 north` outline: its west strip reaches y 59.5 where it reached y 61.0, four vertices, so pad 2 stays inside the pour. The chain sources (`layout-chain/neutral_pour.py`, `chamfer_corners.json`) draw the same outline.
- The reference text of RV101 is centred over the body, and the library footprint carries the same text position.

## C2: the layout rule check and the courtyards

- The layout rule check run with `kicad-cli` on the board with refilled zones and the full creepage rules: 294 violations before the change and 294 after, 0 unconnected items both times, an identical set matched on type and items, none naming RV101.
- A second, independent run on the committed fills: 412 violations before and 412 after, 0 unconnected items, an identical set.
- Courtyard gaps of RV101: C101 0.50 mm, R630 0.94 mm, R631 1.14 mm, J106 7.6 mm; unchanged from before. No courtyard overlap.
- Renders of F.Cu with silk, F.Fab and courtyard, B.Cu and In2 over x 0 to 45 mm, y 50 to 100 mm, before and after, read by a reviewer: the body stands square to the board edges, the pads sit at the midpoint of the body, the silk clears both pads by 0.49 mm, only the RV101 block and the pour edge differ.

## C3: separation and creepage (millimetres, edge to edge)

The basis is `separation-basis.yaml`: 1.5 straight, 2.0 pad to pad, 2.6 creepage between mains nets; 3 and 10 to low-voltage copper.

| Pair | Before | After |
|---|---|---|
| RV101 pad 1 to pad 2, every layer | 5.400 | 5.978 |
| Pad 1 to the ZC_N1 track, F.Cu | 3.252 | 4.313 |
| Pad 1 to the In2 NEUTRAL pour | 2.75 | 2.75 |
| Pad 1 to the ENTRY NEUTRAL F.Cu zone | 10.55 | 9.10 |
| Pad 2 to the LINE B.Cu strip and F.Cu zone | 6.95 and 8.45 | 6.95 and 9.92 |
| The two pads to the nearest low-voltage copper | 36.96 | 38.08 |
| The added pour strip (x 1.5 to 11.5, y 59.5 to 61.0) to other-net copper on any layer | not applicable | nothing within 4 |
| F101 pad 2 to RV101 pad 1 (centres) | 37.3 | 36.4 |

- The mains-copper comparison of `locked_copper.py` from the before commit to the after commit reports three changed items (the pour zone and the two pads), none added, missing or unlocked; every mains item stays locked (169 segments, 73 vias, 25 zones).
- `task hw:verify` passes on all seven designs, and the board tests (`task hw:test:round`) pass: 125 modules, 3728 tests.
- The signed record of the entry-filter distance (`owner-sign-off.md`, S-75) is annotated with the move and the pour extension.

## Not changed

The lead offset is 3.0 mm, the assembler's footprint for the part. The Bourns drawing of the like 14 mm disc gives 3.2 mm typical and the fitted maker's drawing gives no figure; the 0.2 mm difference sits inside the clearance of a 1.1 mm hole for a 0.8 mm lead. The owner should check the part sits square on the first hand fit.

## Maker's package drawing read against the finding that the leads are straight (finding M3, read 2026-12-01)

Source: Ruilon 14D series datasheet, version A3, revised 2023-10-27 (`datasheet.lcsc.com/datasheet/pdf/305ba13b482fd415d345c9b9446eb189.pdf`, the document of LCSC C8852), page 4, Dimensions, Table 1 and Table 2; the drawing was rendered at 400 dpi and read.

- **Lead form (front view).** Two straight, parallel leads leave the lower edge of the disc and run down without a kink or a bend; they are not kinked or splayed. The distance between them is D1 = 7.5 mm +-1.0 mm, taken between the lead centres in the plane of the disc. Lead diameter d = 0.8 mm +-0.1 mm; free lead length L at least 15.0 mm; the shoulder of the lead where it leaves the body K at most 2.0 mm; disc D at most 17.0 mm and thickness T at most 6.2 mm for the 14D471K (the 430 to 560 V row of Table 2); overall height H at most 20.0 mm.
- **Lead form (side view).** The two leads leave the two faces of the disc, so they stand in two parallel planes across the thickness: the side view draws them at the two edges of T, not on one line. The sheet does not dimension that stagger. The assembler's footprint for the same part draws 3.0 mm and the Bourns drawing of the like 14 mm disc gives 3.2 mm typical; the sheet's drawing shows the leads flush with the faces of the coating, which at the 6.2 mm maximum thickness would be up to about 5.4 mm (T less d), so the figure is between about 3 and 5 mm on the drawing and is not a maker's number.
- **What the finding is right and wrong about.** Right: the leads are straight, and the pitch is 7.5 mm +-1.0 mm, so a part at the ends of its tolerance (6.5 or 8.5 mm) does not drop into holes 7.5 mm apart without bending a lead. Wrong, or at least incomplete: the leads are not in one plane, so the stagger across the thickness is physical and the footprint was right to carry it; what it lacked was the tolerance in both directions.
- **The footprint the board must carry.** `RV_Disc_14D471K_P7.5mm` keeps pad 1 at (0, 0) and pad 2 at (7.5, 3.0) (the nominal pitch and the assembler's stagger), and changes the holes to take the tolerance: each hole is a plated slot 1.1 mm wide by 2.1 mm long with its long axis along X, so each lead has 0.5 mm of travel along the pitch (+-0.5 mm in each slot gives the +-1.0 mm of the pitch); the pads become ovals 3.1 mm along X by 2.1 mm across (0.5 mm of ring at the ends of the slot, 0.5 mm along its sides). The stagger tolerance is not taken in the holes: a part whose stagger differs from 3.0 mm by more than the 0.15 mm of radial play takes a lead bend 3 mm or more clear of the body, as the maker's 15 mm minimum free length allows and its handling note asks (do not bend near the resin). Body 17.0 x 6.2 mm, courtyard the body plus 0.25 mm, silk and the reference text as now.
- **What the layout job checks again.** The pads grow 1.0 mm along X (3.1 against 2.1 mm), 0.5 mm each side. Pad 1 to pad 2 stays far above the 2.0 mm pad-to-pad rule: centres 8.08 mm apart, so the edge gap along the line between them is about 5.2 mm (5.978 mm before); the edge gaps of pad 1 to the In2 NEUTRAL pour (2.75 mm) and to the ZC_N1 track (4.313 mm) can fall by up to 0.5 mm where the pad grows toward them, and the layout rule check is run again on the board. The manufacturer's capability for a plated slot of 1.1 x 2.1 mm is not in `manufacturer-limits.yaml` and is checked by the layout job; the fallback if the board house will not make the slot is the round 1.1 mm holes at the nominal pitch of this record's earlier footprint, with the lead spread by hand.
- **Hand fitting.** The part is hand-fitted; a lead that has to be spread is spread by hand, on the straight part of the lead at least 3 mm from the body, and the disc is seated square before the joint is made.

