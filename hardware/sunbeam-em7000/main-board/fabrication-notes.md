# Fabrication notes: Sunbeam EM7000 main controller board

What the board maker is asked to build, as the design records state it at the commit that adds this file, and what is still open before the board is ordered. It carries the production-side statements the graph asks of the main board (laminate, coat) and says plainly where the evidence for them is missing. Nothing here is signed or accepted by this file; the separation basis (`hardware/sunbeam-em7000/separation-basis.yaml`) is accepted by the owner: the whole record on 2026-11-18, the day each of its 42 earlier accepted exceptions carries, and seven further pairs on 2026-11-28, the day the record now carries and its 5 item-pair entries carry, when the record was re-signed (the owner's earlier acceptances, 2026-11-05, 2026-11-06, 2026-11-07 and 2026-11-14, are history, each the day that acceptance was made and each superseded on every one of those 42 entries by the acceptance of 2026-11-18; the record held 33 exceptions on 2026-11-05 and 2026-11-06, one of which, the C606 pad pair, was removed on 2026-11-07) and so are the ten exceptions of the derating policy (`derating-policy.yaml`). **Amended 2026-12-25 (the records read against the finished board):** the basis now reads `accepted_on` 2026-12-24 and holds 37 exceptions: 31 dated 2026-11-18, 4 dated 2026-11-28 and 2 dated 2026-12-20.

Maker figures are from JLCPCB's published capabilities page (https://jlcpcb.com/capabilities/pcb-capabilities), re-read on 2026-11-05 and held in `manufacturer-limits.yaml` and `docs/board-manufacturer-jlcpcb.md`. Where this file says the maker publishes nothing, that is what the pages read on 2026-11-05 held, not a statement about the maker's practice.

## Board

| Item | Statement | Source |
|---|---|---|
| Outline | 131.0 x 125.6 mm | `manufacturer-limits.yaml` header |
| Thickness | 1.6 mm (offered at six layers; 2.5 mm and over is reserved for 12 layers and more) | `design-rules.md` Stackup row; `manufacturer-limits.yaml` |
| Copper layers | six, in this order from the component side: F.Cu (components, signals); In1.Cu (solid `GND` plane, nothing routed; open in the reed box, `owner-sign-off.md` S-90); In2.Cu (`GND` fill, permitted signals, a `+3V3` pour over the low-voltage digital area, and the `Mains`-class routes inside the `mains` region); In3.Cu (signals, and two `Mains`-class runs inside the `mains` region); In4.Cu (`GND` fill, slow nets only, never `Fast`, `Sense`, supply or `Mains`); B.Cu (tracks, `GND` pour, test pads) | `design-rules.md` Stackup row |
| Copper weight | 1 oz finished outer copper (the weight a standard multilayer order carries without a surcharge); inner copper 0.5 oz, the maker's default for a multilayer board, taken as is | `board-rules.yaml` `fabrication.outer_copper_oz: 1`; `manufacturer-limits.yaml` |
| Surface finish | ENIG. The maker does not offer HASL at six layers or more; OSP is the other offered finish and is not chosen | `manufacturer-limits.yaml` header; `design-rules.md` Stackup row |
| Controlled impedance | none asked | `manufacturer-limits.yaml` header |
| Panel, tolerance and delivery options | not chosen in any record; set at the quote | none |

## Vias and drills

| Via | Count in the placed board | Annular width | Use |
|---|---|---|---|
| 0.6 mm pad, 0.3 mm drill | 564 | (0.6 - 0.3) / 2 = 0.15 mm (the maker's absolute minimum, below its 0.20 mm recommendation) | every ordinary via: signal, ground and supply nets |
| 0.7 mm pad, 0.3 mm drill | 1 | (0.7 - 0.3) / 2 = 0.20 mm (the maker's recommended figure) | one on `+5V` |
| 0.75 mm pad, 0.3 mm drill | 59 | 0.225 mm | mains-class vias (the `Mains` classes' routing default) |

The board has 624 vias, read from the board file on 2026-12-24; the counts of `design-rules.md`, "Via sizes in the layout", are the same. Every drill is 0.3 mm, over the maker's 0.15 mm minimum drill, and every via pad is 0.30 mm or more over its hole. No via is placed in a surface-mount pad on purpose, but the hole of one meets the edge of a pad at C403 pin 1 and stands in the pad at F571 pin 1, and one stands in the back test pad TP671; one more, at (55.0, 29.34), has its hole 0.016 mm from U701 pin 4. Solder can run into such a hole if the maker does not fill it, so the order asks for the vias to be filled and plated over. The board setup's minimum annular width is 0.15 mm, the ring of the 564 vias of 0.6 mm pad; the deviation from the recommended 0.20 mm is signed, on the owner's behalf under his standing instruction of 2026-11-07, as S-24 of `owner-sign-off.md` (`design-rules.md`, Minimum annular width; `layout-plan.md` MFG-1). No 0.2 mm drill is placed, so the maker's capability charge for it and its four-wire test do not arise (`design-rules.md`, Via sizes in the layout).

## Plated holes with no inner-layer copper

Six through-hole pads of the main board are set to drop the layers they do not connect to and so carry copper on the top and bottom layers only, with none on any inner layer: the two pads numbered 13 and the two numbered 14 of K201, and the two pads numbered 1 of J102 (the pads beside the board-edge notch; the setting is on the pad entries of `main-board.kicad_pcb`, made in commit e1a3baa0).

How the board maker treats a plated hole with no inner-layer copper is **unconfirmed**: the maker's help pages and both of its design-for-manufacture reports for this board say nothing about plated holes with no inner-layer copper, and no statement of the maker's treatment has been read. The owner chose not to ask the maker. **Owner's accepted assumption, approved by the owner on 2026-11-29 as part of the list he approved, in his words, verbatim: "I agreed to your list, approve and we just try and confirm exact status on power up." (working session, 2026-11-29), given to the operator's status list of the items awaiting his confirmation, of which this was one:** the order proceeds on the maker's default handling of these holes, and the plating of the six pads is confirmed on the delivered board (graph: `DEL-HW-BRING-UP.C10`, the inspection of the arrived board before it is first powered; a plating fault returns to the owner).

The owner confirmed on 2026-11-29, in answer to the operator's question whether this line stands as his own record or the criterion should be amended to accept an owner decision quoted by the operator, that the line is his own record: he chose the option worded 'You confirm the line as your own record. Your sentence is already quoted in it', answering, verbatim: "1." (working session, 2026-11-29).

## Laminate and comparative tracking index

The requirement: the notes specify a laminate whose published comparative tracking index (CTI) is at least 175 (material group IIIa or better), the figure the basis's material group rests on, and cite the laminate maker's document for that index and the revision read. A family whose maker publishes no index in the documents read is listed as such and is not specified. A family specified with no such document cited is not specified. At pollution degree 2 the material group III column covers IIIa and IIIb alike, so a published index below 175 changes no figure of the basis and is not a precondition; the order stops only for a laminate published below 100 (no material group in IEC 60664-1) or a pollution degree 3 fallback taken without an index of 175 or more recorded. The criterion was reworded once: its first text asked for the maker's current document, which the repository cannot show (the makers' sites could not be reached and the copies read are distributors'); the maker's written laminate identity and certificate, which would settle it, are asked for by a criterion of the order leaf and recorded before payment.

### What the board maker says about its laminate (read 2026-11-05)

- Capabilities page (https://jlcpcb.com/capabilities/pcb-capabilities): material "FR-4 Grade A laminates from suppliers including Nan Ya, KB, Shengyi and etc."; for HDI builds only, "Nan Ya NP-175F TG170 / Shengyi S1000-2M TG170". No laminate is named for a standard six-layer order and no CTI is stated.
- Materials page (https://jlcpcb.com/resources/pcb-material): names Rogers and Nan Ya as suppliers, offers a choice of standard multi-layer stackups and of TG value, and says nothing about choosing a laminate brand or about CTI. Its FAQ on custom material requirements answers, as far as the page reader returned it, that the customer should contact customer support.
- Certifications help page (https://jlcpcb.com/help/article/Certifications): no laminate datasheet link, no supplier name and no CTI statement in the text returned. A web-search summary said the page lists Nan Ya NP-140F and NP-155F, Shengyi S1000-2M and KB-6164 datasheets; the page reader could not confirm that, so it is not relied on.
- Help-centre pages for material datasheets (https://jlcpcb.com/help/article/PCB-Material-Datasheet) are script-rendered; fetched with curl they return only the page shell.
- The quote's default option read on 2026-10-13 (`docs/board-manufacturer-jlcpcb.md`) is "FR-4, TG 135-140", with no laminate maker or product.
- A customer question on the maker's forum (https://jlc3dp.com/help/answers/detail/961-What-material-group-according-to-UL-would-the-FR-4,-Nan-Ya-NP-140F,-PCB-boards-have) asks for the material group of "FR-4, Nan Ya NP-140F" and carries no answer.

### Laminate makers' own datasheets (read 2026-11-05)

Each figure is as printed, from the page shown, at the 1.6 mm specimen thickness the sheet states. The files were fetched with curl and read with pdftotext (and, for S1000-2, as a rendered image, since its text is outlines). These are copies hosted by distributors, not the makers' own sites; the revision is the one on the copy. The makers' sites could not be reached for current revisions, so none of these is shown to be the maker's current document; the order leaf's criterion for the maker's written identity and certificate carries that.

| Family | Document, revision as printed | Copy read | CTI as printed |
|---|---|---|---|
| Shengyi S1000-2M / S1000-2MB | "S1000-2M data sheet (20120321)" (file title), 3 pages | https://a-contract.ru/fileadmin/datasheets/base-material/S1000-2M.pdf; same text in the 2013-05 copy at https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/1023/S1000_2D00_2M-data-sheet.pdf | General Properties table, page 1: CTI, IEC60112 Method, V, Spec "PLC3(175~250)", Typical Value "PLC3(200V)". The sheet says its data are typical values and not specification values. |
| Shengyi S1000-2 / S1000-2B | no revision printed; page "-31-" of a catalogue; file created 2009 | https://a-contract.ru/fileadmin/datasheets/base-material/S1000-2.pdf | General Properties table, page 1: CTI, IEC60112 Method, V, Spec "PLC 3(175V--249V)", Typical "PLC 3". Remark 3: typical values are for reference. |
| Shengyi S1141 | no revision printed; file created 2003 | https://a-contract.ru/fileadmin/datasheets/base-material/S1141.pdf | General Properties table, page 1: CTI, IEC60112 Method, V, Spec "-", Typical Value "175". No specification limit is printed, so 175 is a typical value with no guarantee. |
| Kingboard KB-6165F (lead-free series sheet) | "KB-616XF (Lead Free Series)", Version 2.0 / 2.1 (file dated 2012-04) | https://www.intectiv.si/wp-content/uploads/2023/08/Technical-data-sheet-KB-6165F-min.pdf | Purchasing Information table, page 3: column "CTI Value", "175V", beside the yellow base colour and the thickness and sheet-size rows. No test method is printed with it, and it is not in the General Properties table. |
| Kingboard KB-6165 | "KB-6165 Technical Information", Version 1.0 | https://a-contract.ru/fileadmin/datasheets/base-material/KB-6165.pdf | No CTI, tracking or IEC 60112 entry anywhere in the text. Not found. |
| Kingboard KB-6160 / KB-6164 | combined sheet KB-6160_6165_H140_150 (https://www.rezonit.ru/upload/spetsifikatsii/KB-6160_6165_H140_150.pdf) | the downloaded file was damaged (no readable cross-reference table) | Not read. A search summary said it gives "greater than 175 V"; that is not relied on. |
| Nan Ya NP-140TL (NP-140B on the same file) | Nan Ya data sheet, no revision date printed in the text | https://www.epectec.com/downloads/NAN-YA-NP140TL-Data-Sheet.pdf and https://www.mclpcb.com/wp-content/uploads/2021/05/NP-140TL.pdf | No CTI, tracking or IEC 60112 entry in either copy. Not found. NP-140F and NP-155F (the grades the maker's forum mentions) were not found in any datasheet that could be read. |

Reading of the figures against 175 V:

- Published as a specification, class and range printed with the method named: S1000-2M (class PLC3, range 175 to 250, typical 200) and S1000-2 (PLC 3, range 175 to 249). These two are specified.
- Printed, but not a specification: S1141 (175 typical, no specification limit, and a typical value is not a minimum) and KB-6165F (175 V with no test method printed). These are listed as typical value or no method printed, and are not specified.
- Not published in the documents read: KB-6165, Nan Ya NP-140 family (NP-140TL sheet), KB-6160 and KB-6164 (sheet not readable).
- A published figure of exactly 175 V sits on the group boundary, with no margin: material group IIIa is CTI 175 to 399 (`separation-basis.yaml`). Only the S1000-2M and S1000-2 sheets print a class and a range that states 175 as the lower limit of PLC3, which is why only those two are specified.

### What the order can and cannot require

The maker's pages read give the customer a choice of stackup and TG value and nothing that selects the laminate maker or product. They name the families above as a pool ("Nan Ya, KB, Shengyi and etc."), not as an order option, and say custom material requirements go through customer support. Nothing read shows that a laminate brand can be written into the order form or a notes field and be honoured, or that the shipped brand is reported to the customer.

So: the order cannot be shown to require any laminate. The CTI of the laminate actually shipped is unverified, and could be any family in the pool, including ones whose published CTI was not found above.

Before ordering, the owner asks the maker's customer support, in writing, for: (1) the laminate maker and product that will be used for this six-layer 1.6 mm order, with that maker's datasheet; (2) confirmation that it can be fixed to one of the two specified families (S1000-2M or S1000-2) at order time, and the order-form field or note that does it (the order note to carry is: "laminate: Shengyi S1000-2M or S1000-2, comparative tracking index class PLC 3 (175 V or more) per IEC 60112; report any substitution before production"); (3) a material or conformance certificate for the shipped lot stating the CTI to IEC 60112, or the laminate maker's report. If the maker cannot fix the laminate or supply the certificate, the order is not held for it at pollution degree 2: see the next section.

### CTI research of 2026-11-05 and the order stance

Verified in the standards' text as read (IEC 60664-1:2007 Table F.4 and clauses 4.8.1.3 and 5.2.4; IEC 60335-1 Table 17 only as a test-house report form reproduces it): at pollution degree 2 the "other materials" column is one group III column covering IIIa and IIIb alike (250 V: group I 1.25, II 1.80, III 2.50 mm basic; reinforced is twice basic, 5.0 mm). A laminate CTI under 175 therefore changes none of the basis's pollution degree 2 figures, and the 10.0 mm mains-to-low-voltage creepage is well above the 5.0 mm reinforced figure. The printed-wiring column, which excludes IIIb, is not used. A CTI of 175 or more matters only for a pollution degree 3 fallback (IEC 60335-1 as reproduced allows IIIb at pollution degree 3 only to 50 V) or the printed-wiring column. A CTI under 100 falls in no group and no figure was found for it.

Verified about the maker: JLCPCB names a pool of laminate makers (Nan Ya, KB, Shengyi and others, including lesser-known Chinese laminates in its UL listing) and gives no way found to fix a laminate or to obtain a CTI certificate. Its hosted datasheets print ">175" for KB-6164 and KB-6165F and "PLC 3" as a typical value for S1000-2M TG170, S1000H and S1141; Nan Ya NP-140F, NP-155F and NP-175F print no CTI. Not verified: which laminate a six-layer 1.6 mm lot receives, any order field or note that fixes it, any lot-specific certificate, the 2020 edition of IEC 60664-1 and the 6th edition of IEC 60335-1, and the numeric range of PLC 3 from UL 746A.

The order stance: the order carries a laminate note naming Shengyi S1000-2M or S1000-2 (or Kingboard KB-6165F or KB-6164) as the preferred families, as advice and not as a requirement the maker is shown to honour. A CTI certificate is not a precondition to payment at pollution degree 2. The owner asks JLCPCB support once, in writing, for the laminate maker and product and for a conformance statement, and records the answer as evidence (`SOL-HW-CONTROLLER-BOARDS-ORDERED.C5`). An IEC 60112 test of a delivered sample is the only real verification of the shipped laminate. The statements under criterion C16 below stay as written: the specified families are those whose maker prints the class and range.

### Status

Criterion C16, as amended, is **met on paper**; the shipped laminate is **not verified**. What the notes state, clause by clause:

- Families specified, with a published CTI class and range of at least 175 (material group IIIa or better): Shengyi S1000-2M / S1000-2MB (class PLC3, specification "175~250", typical "200V") and Shengyi S1000-2 / S1000-2B (PLC 3, "175V--249V").
- Families listed and not specified, typical value or no method printed: Shengyi S1141 (typical "175", no specification limit printed) and Kingboard KB-6165F ("175V", no method printed). A typical value is not a minimum, and a figure with no method is not an IEC 60112 result.
- The maker's document and the revision read, for each specified family: the table above gives them as printed (S1000-2M "data sheet (20120321)"; S1000-2 with no revision printed), and says the copies are hosted by distributors.
- The order note that requires the families: "laminate: Shengyi S1000-2M or S1000-2, comparative tracking index class PLC 3 (175 V or more) per IEC 60112; report any substitution before production".
- The written request the owner makes of the maker's customer support: the laminate maker and product for this order with its datasheet; confirmation that it can be fixed to one of the two families and the field that does it; and a certificate of the shipped lot's CTI to IEC 60112.
- Families whose maker publishes no index in the documents read (KB-6165, Nan Ya NP-140 family, KB-6160 and KB-6164) are listed as such and are not specified.

What remains unverified, and is a pre-order action for the owner: the identity and CTI of the laminate the maker will ship, until the maker answers the request; that the maker's pages let the order fix a laminate at all (nothing read shows it); and that the distributor copies are the makers' current revisions (the makers' sites could not be reached). The maker's written laminate identity and CTI certificate, or the owner's re-declared material-group basis, are recorded before payment as a criterion of the order leaf. Choosing the laminate's supplier and receiving the certificate are out of scope of criterion C16.

## Conformal coat

The requirement: the notes name the coat that supports the basis's pollution degree 2 credit (which rests on the enclosure), with its type and the maker's current datasheet, and state that it is applied after bring-up, once the machine is deemed functional from a hardware perspective, and covers the gaps between the board's mains pads, except keep-outs for contacts listed by reference designator.

Status: criterion C17 is **met on paper** (read 2026-11-17). The coat is a supporting measure and earns no part of the pollution degree 2 credit, which stands on the enclosure (`separation-basis.yaml` conditions 1 and 2). No coating test is planned and none is claimed (`separation-basis.yaml` condition 2).

### Coat chosen

Type: one-part acrylic conformal coating in an aerosol can. It is chosen for application at home with no equipment beyond a ventilated space: spray, room-temperature cure, no oven, no vacuum, no mixing, and rework by a common solvent or by soldering through it.

- **Product: MG Chemicals 419D Acrylic Conformal Coating, aerosol, part number 419D-340G** (410 mL, 340 g net).
- **Fallback, equivalent type: Techspray Turbo-Coat Acrylic Conformal Coating, aerosol, product 2108-12S** (12 oz).
- **Australian supply (web search 2026-11-17; the retailer's page itself was not opened):** Mektronics (mektronics.com.au) lists the 419D 340 g aerosol as in stock at 82.81 AUD including GST, and lists the Techspray Turbo-Coat 12 oz acrylic at 64.22 AUD including GST. Aerosols are dangerous goods in freight, so a courier may refuse or surcharge them; the owner confirms shipping terms with the seller at purchase. Choosing the supplier is out of scope of the criterion.

### The maker's current datasheet

- **419D-340G:** "419D Aerosol, Acrylic Conformal Coating", technical data sheet, 3 pages, dated 31 July 2025, Ver. 4.0. `https://mgchemicals.com/downloads/tds/tds-419d-a.pdf`, the address the product page on mgchemicals.com links for the aerosol, fetched 2026-11-17. It is the maker's own copy and the revision on the maker's site that day. The copy is kept outside the repository and is not committed.
- **Safety data sheet read for the flammability figures:** MG Chemicals "Premium Acrylic Conformal Coating", SDS code 419D-Aerosol, a distributor-hosted copy (`https://assets.testequity.com/te1/Documents/pdf/MG-Chemicals/mg-sds-419d-a.pdf`, no revision date read); not the maker's current SDS, so the owner reads the SDS packed with the can.
- **Fallback:** "Turbo-Coat Acrylic Conformal Coating, Product# 2108", Techspray, Rev. D (3/21), 4 pages, `https://www.techspray.com/content/msds/TS-2108_ENG_TDS.pdf`, fetched 2026-11-17.

Figures relied on, as printed on the 419D sheet (the fallback's, where read, follow in brackets):

| Need | Printed figure |
|---|---|
| Dielectric strength | "Dielectric Strength 1 000 V/mil"; "Breakdown Voltage >1 500 V" (ASTM D149). [2108: "Dielectric strength 1000 volts", ASTM D-149 / IPC-TM-650 2.5.6.1] |
| Service temperature | "-65-125 C". [2108: "-65 to 125 C"] The enclosure air is assumed at 70 degC until bring-up measures it, and the joint cap in the bring-up record is 110 degC, both under 125 degC. |
| Moisture, fungus | "protects effectively against moisture, corrosion, fungus, dirt, dust, thermal shock, short circuits, high voltage arcing"; "Moisture Insulation Resistance 1 x 10^12 ohm.cm" (IPC-TM-650 2.6.3.4). [2108: IPC-CC-830B fungus resistance, moisture and insulation resistance and dielectric withstand voltage "pass"] |
| Standards | "Certified UL 94 V-0 (File# E203094)"; "Certified IPC-CC-830B". [2108: UL94/746E V-0, IPC-CC-830B qualification] |
| Cure | "Dry Time to Handle 10 min (1 coat), 20 min (2 coats)"; "Minimum Recoat Time 3 min"; "Allow to dry at room temperature for 24 hours". [2108: dry to touch 3 min, ambient cure 15 hours at 23 degC] |
| Thickness | "Recommended Film Thickness 25-75 um"; theoretical coverage 5 700 cm2 per can at that thickness. |
| Rework | "It may be removed with appropriate strippers, or soldered through for repair or rework." [2108: removal "Alkane, Acetone or Acetate, Solder iron burn through"; Techspray removal pen 2510] The sheet names no stripper for 419D; Mektronics' listing names MG 435 Thinner, 8309 and 8310A removers, which the owner confirms on the maker's pages before relying on them. |
| Preparation | "Clean the substrate with MG #824 99.9% Isopropyl Alcohol". |
| Spray | "Shake the can vigorously"; spray a test pattern; "Tilt the board at 45 degrees and spray a thin, even coat from a distance of 20-25 cm"; "Wait 3 min before applying another coat"; "Rotate the board 90 degrees and spray again". |
| Flammability (SDS) | Flammable aerosol category 2; flash point 9 degC; flammable limits 2 % to 11 % (dimethyl ether propellant); "Use only outdoors or in a well-ventilated area"; keep away from sparks and flames. The sheet prints a glass transition of 27 degC, so the film is above it, and soft, at the enclosure's 70 degC; the sheet prints no figure for that state and none is relied on. |

What the sheet does not say: it states no creepage or clearance credit and no pollution degree, so none is taken from it; the coat stays a support, as the basis states. The cured film's chemical resistance is printed "Poor", so the coat is no protection against solvent spills; the enclosure is.

### When it is applied

After bring-up, once the machine is deemed functional from a hardware perspective (owner, 2026-11-06). Until then the board is uncoated: the board's first connection to mains and the bring-up bench tests run on the uncoated board, in a clean room, and the coat is no part of the bound on any fault between mains pads until it is applied. The coat is applied by the owner at home. It covers the gaps between the board's mains pads on both faces, which the layout plan's `mains` region and the mains-referenced test pads on B.Cu define, and in practice the whole board face except the keep-outs below.

### Home application steps

1. Finish every bring-up repair first. The dim-bulb tester is out of the mains cord. Any part still to be changed is changed before coating, since a later part is soldered through the film. JP303 stays an empty pair of holes and is coated over.
2. Clean both faces with 99.9 % isopropyl alcohol and a clean brush, remove flux residue, and let the board dry. Handle by the edges.
3. Mask the keep-outs below with masking tape or a peelable mask, and plug the connector sockets and fuse holders with tape or foam. Do not let the tape lie on a pad it is to leave open without pressing it flat.
4. In a well-ventilated place away from flames, sparks and heaters (outdoors or by an open door, no pilot light or heater running), shake the can, spray a test pattern, then spray the board 20 to 25 cm away at 45 degrees in thin coats, rotating the board 90 degrees between coats, waiting 3 min between coats. Spray the bottom face the same way after the top has handled dry (10 min), propping the board on its edges. Aim for 25 to 75 um: two or three thin coats per face, never a heavy one, which traps solvent. Coverage check: one face of the board is 131.0 x 125.6 mm = 164.5 cm2 (about 330 cm2 for both faces), and the sheet gives 5 700 cm2 per can at the recommended thickness, so one can is enough for the job.
5. Peel the masking and plugs once the coat is touch dry (10 min), cutting along the tape edge with a knife first so no film lifts at the edge. Cure 24 hours at room temperature before powering or closing the enclosure.
6. Inspect under a bright light at a low angle, looking for bare gaps between mains pads, bubbles, pinholes, webs between pins, and film on a keep-out. A coat on a keep-out is removed with a swab and the removal solvent before it dries hard. A gap between mains pads is re-sprayed. The inspection is the owner's check; the sheet's UV-A fluorescence means a UV torch also shows coverage.
7. Record the day, the can's batch, and the inspection result in the bring-up record (`DEL-HW-BRING-UP`).

### Keep-out list (left uncoated, by reference designator)

Each part or area is derived from the board file and `parts-specification.yaml` read on 2026-11-17.

- **J101, J102, J103, J106, J107, J108, J109, J110** (push-on tab blades): the receptacle must grip bare metal. Mask the blade and its first 2 mm above the board; coat the board surface and the pad gaps up to the blade's base.
- **F701, F711, F731** (fuse holders, 5 x 20 mm): the clip contacts and the fuse ends must stay bare so a fuse can be changed. Mask the whole holder; coat the pads at the pins on the bottom face. F101 is a soldered pigtail fuse and is coated; F301, F702 and F712 are soldered surface-mount fuses (a 10.5 x 3.2 mm tube and two 2410 parts) and are coated the same way.
- **K201, K731, K741** (relays): film must not enter the case or its seams. The sealing type of these three is not read in the records, so treat them as vented: mask the case body above the board, coat the board and the pin bases on both faces so the gaps between their mains pins are covered.
- **J401** (SWD debug header) and **J402** (USB panel cable header): programming and the bench USB power path; mask the pins and the socket.
- **JP301, JP302, JP401, JP402, JP761, JP791, JP821** (jumper headers): the shorting jumper or the open link is moved or read in service; mask the header and its pins. JP303 is not a header but an empty pair of mains holes: it is coated.
- **J501, J502, J503, J520, J521, J522, J523, J524, J525, J570, J571, J620, J621, J622, J623, J624, J625, J626, J627, J628, J629, J630, J635, J761, J791, J821, J861** (sensor, probe, load-cell, wall-board, gauge, panel and knob headers and sockets, and the probe jumper headers J621 to J624 and J626 to J629): a plug or a shorting cap mates in them; mask the connector body, its pins and the mating cavity. The solder fillets on the other face are coated.
- **SW401** (reset switch): film under the actuator can stick the switch; mask it.
- **H1, H2, H3, H4** (M3 lid screw holes, 3.4 mm, non-plated): mask the hole and a ring 3 mm wide round it, so a screw head or washer seats on the board and not on a film that creeps; H3 stands in the `mains` region, so its gap to the neighbouring mains pad is coated outside that ring. The tooling holes H5 and H6 are not keep-outs: they serve only the assembly.
- **The tank reed element at J862** (hand fitted, glass body): mask the glass body; the pads and solder joints are coated once it is soldered and tested.

Not keep-outs, and coated: the test points on B.Cu (the sixteen bare mains-side test pads TP101 to TP108, TP603 to TP608, TP702 and TP712 of the earlier drawings are removed, so 68 of the 84 remain there, all on low-voltage nets, with a 69th, the ground pad TP207, on F.Cu, and no bare mains pad faces the enclosure floor: the mains readings they served are taken at the tab blades and the fuse leads, `bring-up/A.yaml` and `bring-up/D.yaml`, and at the top-side part pads `bring-up/E.yaml` names; the bring-up bench tests that probe the remaining pads are done before the coat goes on; a later probe is made through the film with a sharp probe tip, or the film is removed from the pad with the removal solvent); the resistor and capacitor pads; the fiducials FID1, FID2 and FID3 (an assembly aid, no function after assembly); the crystals Y401, Y402, Y601; the triacs T701 and T711 (their copper lands are the heat path and the film does not impair them; no heat sink is fitted to the board, and none is listed in the parts specification).

Applying the coat and choosing its supplier are out of scope of the criterion. The bring-up humidity step (`DEL-HW-BRING-UP`) is the only check planned for the pollution degree 2 credit, and it reads the closed machine, coated or not.

## Mask, silkscreen and assembly

No record chooses a solder mask colour or a silkscreen colour. The maker's quote defaults read on 2026-10-13 are green mask and white silkscreen; a colour other than green, red, yellow, blue or purple has a wider minimum mask bridge (black and white, 0.13 mm against 0.10 mm), so any change to a colour is a decision for the quote. The board's designators are on F.SilkS (and B.SilkS for the test pads), 324 of 480 of them on the board of 2026-12-24 (`severity-policy.yaml`, reference_off_silkscreen, counts those that are not); the mains warning stands on both sides inside the mains area, 2.0 mm text with an 8 mm triangle on the back and 1.5 mm text with a 6 mm triangle on the front, and F101's rating and the name of each tab stand beside the part. Assembly options (side, count, which parts) are in `parts-specification.yaml` and the cost estimate, not here.

### Tooling holes H5 and H6, for the assembler's economy assembly

The board is ordered with the assembler's economy assembly, for which the assembler states that tooling holes are required. Its page, JLCPCB, *How to add tooling holes for PCB assembly order*, https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order, read 2026-11-29, asks for two or three round non-plated holes of 1.152 mm with a solder-mask expansion of 0.148 mm, in opposite corners of the board and as far apart as practical, in empty space away from tracks (in a copper area only where there is no room, with isolation rings in the inner layers of a multilayer board), and says that holes that miss this are not used and that the assembler then adds its own by default. The board carries two such holes, so the assembler uses these and adds none:

| Hole | Centre (board mm) | Corner | Region |
|---|---|---|---|
| H5 | (3.0, 118.0) | south-west, beside the lid hole H1 | none: the strip between `mains` (to y 109.8) and `digital` (from y 118.9) that no region covers |
| H6 | (130.0, 10.0) | north-east, beside the lid hole H4 | `low voltage`, whose rule lets H6 in (`design-rules.md`) |

Each is the footprint `MountingHole_1.152mm_Tooling`: a non-plated hole of 1.152 mm drill with a pad of the same size (so no copper), the pad's own solder-mask expansion 0.148 mm (an opening of 1.448 mm), no paste and no silkscreen drawing (only its designator, beside it), kept out of the bill of materials and the position file. They are 166.7 mm apart, on the diagonal of a board whose corner-to-corner length is 181.5 mm. The corners themselves are taken by the lid holes H1 to H4, whose places are fixed by the machine (BOARD-7) and whose 7.0 mm courtyards come to 2.0 mm or less from both edges at every corner, so each tooling hole stands beside its lid hole, just clear of that courtyard: H5 5.7 mm from H1's centre and H6 5.4 mm from H4's, 1.42 mm from the board edge to the hole's edge. H5 stands in empty board on every copper layer. H6 stands inside the `GND` pours (F.Cu, In1.Cu, In2.Cu, In4.Cu, B.Cu; In3.Cu carries no pour there); the refill draws each pour back round the hole by the board's copper-to-hole minimum, which is the isolation ring the page asks for, and no track, via or pad stands near it.

### Shorting jumpers and the position JP301 ships in

The board ships with one shorting jumper on the 5 V source selector JP301, on pins 1 and 2 (the module position: the board takes its 5 V from the mains module U301). The assembler supplies and fits that jumper: it is the position `JP301_JUMPER` of `parts-specification.yaml` (catalogue number C100114, BOOMELE 2.54 mm shorting jumper, quantity 1, fitted by the assembler), a line of its own beside the header's line (C2937625). Every other jumpered header except JP401 has its jumper the same way, as a position named `<header>_JUMPER` with the same number and quantity 1: JP302, JP402, J621, J622, J623, J624, J626, J627, J628, J629, JP761, JP791 and JP821, 14 jumpers in all. On the 3-pin headers J624 and J629 the jumper goes on pins 1 and 2, the end printed GND on the back, and not on pins 2 and 3. JP401 (BOOT0 to +3V3) is the exception: its jumper `JP401_JUMPER` ships loose with the board, on no assembler line, because a fitted jumper ties BOOT0 high and starts the controller in the ST bootloader at every reset; the order's parts list (`parts-list-full.csv`) holds these 14 `_JUMPER` rows and none for JP401. Where a bench step moves or removes a jumper (the first-power sequence, the USB bench power position on pins 2 and 3), it starts from this shipped state.

### Headers J570 and J571, not to be used yet

The two current-sensor headers J570 and J571 are fitted and carry 5 V, but no current sensor or lead has been chosen for them. Plug nothing into either until a sensor is chosen and its lead is traced contact by contact (`open-items.md`, 'current sensor chosen'). Their pins are 1 +5V, 2 signal, 3 ground. The flow-meter header J520 takes the same plug in a different order, 1 +5V, 2 ground, 3 signal, so a lead that is right for one is wrong for the other. The flow-meter lead goes to J520 only.

### Tank reed J862, fitted by hand

The tank reed element is a glass-bodied switch that stands on the back of the board with its two leads through the holes of J862 and soldered on the front. It is in neither the placement file nor the parts list (its footprint carries `exclude_from_pos_files` and `exclude_from_bom`, its symbol `in_bom no`), so the assembler never sees it, and it has no catalogue number. Before soldering:

1. Measure the lead diameter with calipers. The footprint's holes are 1.0 mm drill with 2.0 mm round pads, 20.0 mm apart along Y (pad centre to pad centre); a lead over 0.8 mm will not leave a soldering gap in a 1.0 mm hole. The records do not give the lead diameter (`open-items.md`, reed element lead diameter); this measurement is what closes that row.
2. Form the leads to the 20.0 mm pitch and check the spacing after forming against the footprint's 20.0 mm: the leads must go in without being sprung.
3. The maker's minimum distance from the glass seal to the first bend is not stated by the records: hold the lead with pliers between the seal and the bend, and bend on the pliers' far side, so no bending force reaches the glass.
4. Do not cut the leads with a shear that shocks the glass: hold the lead with pliers between the seal and the cut, and cut on the far side of the pliers.
5. Solder pad 1, the north pad at (122, 91.5), with a fine tip held from the east side: the fitted fuse F527 stands 1.58 mm from the pad's edge on its west side. Look at both joints of F527 afterwards.

### Tab column, west edge

When the tabs and their leads are fitted by hand, support the board under the tab column near (7.0, 94.45) mm, midway between the tabs J103 (7.0, 90.2) and J102 (7.0, 98.7), with an insulating rest post, so that pushing a lead onto a tab does not flex the board at the notch beside the column.

**Tie the earth conductor clear of this edge, before any power.** The machine's mains bundle carries a green-and-yellow conductor past the board's left edge, where the enclosure's wall is open. Neutral copper runs 0.5 mm inside that edge under the solder mask only: on the front from y 73.8 to 83.3 mm, on the back from y 63.4 to 80.4 mm and on one inner layer from y 61.7 to 80.4 mm. Refit the cable ties so that this conductor stays at least 10 mm from the edge and from both faces, or sleeve it where it passes. The insulated leads cross the edge only to reach their tabs, over the front; let none lie under the board.

### Surge varistor RV101, for the assembler

Position RV101 is the thermally protected varistor Littelfuse TMOV14RP300E (LCSC C1527424), a radial part with two leads 7.5 mm apart. Its body is larger than the outline of a plain 14 mm disc: up to 17 mm wide, 11 mm thick and 22 mm tall. It has a thermal cut-off inside that too much heat opens for good, and nobody can see that this has happened. So:

1. Fit it after C101, the film capacitor beside it, and solder it last of all, by hand. It does not go through reflow or wave soldering.
2. Hold the body 3 mm above the board, and at least 1 mm from C101. Lean it away from C101, over the fuse F301 if need be; it may overhang F301.
3. Clip a heat sink on each lead, between the body and the board, while its joint is made.
4. Use an iron at 350 degC at most, for 5 s a joint at most, and let the part cool between the two joints.
5. Fit nothing else in its place. If this part cannot be supplied, leave the position empty and tell the customer.

The leads may go in either way round.

### Joints to inspect at U701, U711 and F301, for the assembler

The solder pads at pins 4, 5 and 6 of U701 and U711 are narrower than the usual land for this package: 1.0 mm wide under feet of up to 0.51 mm, with about 0.3 mm of pad behind each foot. Look at these six joints on every board under magnification and correct any with no fillet along the foot. At pin 4 of U701 look also for solder lost into the via beside the pad, at (55.0, 29.34) mm on the board; if the joint is starved, add solder by hand.

Look also at both ends of the fuse F301. Its pads end where the part's end caps do, so there is no fillet at the ends: the joint is the solder under each cap and the fillets along its two sides. Correct either end that shows no side fillet, or where the cap does not stand on its pad.

### Inrush thermistor RT301 and the empty holes JP303

RT301 (Ruilon NTC10D-9, LCSC C3790) is fitted by the assembler, in the module's mains feed between the branch fuse F301 and the module. It has no polarity.

JP303, the pair of plated holes across the same two points, stays empty; the board prints `LEAVE OPEN` between them. Neither the assembler nor the owner fits a wire there: it would short the thermistor out. JP303 is left out of the position file and marked not fitted in the board, the schematic and the parts specification. If RT301 is ever taken off, the board has no 5 V until another is fitted.

First power is run through a dim-bulb tester in the mains cord (a 60 W to 100 W, 230 V lamp in series with the live conductor). No part on the board is touched for it, and the tester is removed once the first-power steps in `bring-up-provision.md` are done.

### Fuse links in the holders

Only ceramic links of the rating printed at each holder go in, never glass, which may not break the fault current an outlet can deliver. All are 5 x 20 mm, slow-blow, 250 V AC.

| Holder | Feeds | Link |
|---|---|---|
| F701 | coffee pump | 0.8 A, SETfuse SCT520T0.8A250V |
| F711 | steam pump | 0.5 A, SETfuse SCT520T0.5A250V |
| F731, printed T500mA 250V | both water valves | 0.5 A, SETfuse SCT520T0.5A250V |

Spare links are bought at the same ratings. F711 and F731 take the same one.

### Setting the in-stream probe jumpers

This table is all that is needed to set a probe channel, with the board, a multimeter and the probe. The board has two channels that work alike. Each has one 4-pin probe header and four small jumper headers that take push-on shorting caps.

**Switch the mains off at the plug before changing the element cap (J621 or J626)**, and take the USB lead off too if one is in: its pins are bare metal on the low-voltage supply. It is simplest to change all the caps with the power off.

| Header | Channel 1 | Channel 2 | Printed on the back of the board |
|---|---|---|---|
| Probe header, 4 pins | J620 | J625 | |
| Element cap, 2 pins | J621 | J626 | ELEM |
| FORCE2 cap, 3 pins | J624 | J629 | GND, F2, F+ beside pins 1, 2, 3 |
| F+ to R+ cap, 2 pins | J622 | J627 | F+R+ |
| R- to F- cap, 2 pins | J623 | J628 | R-F- |

Pin 1 of each header is the pad that is square, or square with rounded corners; the other pads are round or oval.

Choose the row for the probe's wire count and then the element column. Each element and wire count is one setting, six in all.

| Probe wires | FORCE2 cap (J624, J629) | F+ to R+ cap (J622, J627) | R- to F- cap (J623, J628) | Element cap (J621, J626), PT100 | Element cap (J621, J626), PT1000 | Probe wires go to probe header (J620, J625) | Caps used, PT100 / PT1000 |
|---|---|---|---|---|---|---|---|
| 2 | on pins 1 and 2 | on | on | on | off | one wire on pin 1, the other on pin 4 | 4 / 3 |
| 3 | on pins 2 and 3 | off | on | on | off | the two joined wires on pins 1 and 2, the single wire on pin 4 | 3 / 2 |
| 4 | on pins 1 and 2 | off | off | on | off | one joined pair on pins 1 and 2, the other pair on pins 3 and 4 | 2 / 1 |

- **Which wires are joined.** On a 3-wire or 4-wire probe, two wires that run to the same end of the element read near 0 ohm between them, or a few ohms for a long lead. Two wires at opposite ends read the element: at room temperature about 108 ohm for a PT100 and about 1080 ohm for a PT1000. That reading also tells which element the probe has.
- **First setting.** Both channels arrive set for a 2-wire PT100: caps on the element header, on FORCE2 pins 1 and 2, on F+ to R+ and on R- to F-.
- **Caps to buy: none.** The assembler fits four caps on each channel, eight in all, and no setting uses more than four. Keep the ones a setting leaves over; a cap parked on one pin alone does nothing. A lost one is replaced by any 2.54 mm pitch shorting cap.
- **Tell the software.** The board cannot report the element or the wire count, so both are entered in the software after the caps are changed.
- **Check it.** The probe steps of `bring-up-provision.md` give the voltage to read. A reading more than 2.5 degC from a room thermometer means a cap, a wire or the software setting is wrong.

### Harness headers J791 and J821, bought and fitted by hand

The two 9-way harness headers, J791 (gauge, `SP2`) and J821 (operator panel, `CON2`), are the Molex Sherlock header 35362-0950, the family the retained plugs latch onto (`sherlock-header-record.md`). The owner buys them and fits them by hand (the owner's ruling of 2026-12-20): the catalogue entry read for the part, LCSC C563771, showed stock 0 at JLCPCB and LCSC, 0.2602 USD at 1 to 49 pieces and the maker's status not recommended for new designs, all on 2026-12-20, and the pre-order check refuses an assembler-fitted part with that status. Neither position carries a catalogue number. Each is left out of the position file (the footprint carries `exclude_from_pos_files`) and listed in the bill of materials without an assembler part number, so the assembler leaves both empty; neither is marked "exclude from bill of materials".

1. Buy two Molex 35362-0950 headers, with spares, from a distributor that stocks them, by maker and part number. The mating housing 35507-0900 is the retained harness's and is not bought. Molex's suggested replacement 53253-0970 has no face bumps, does not latch the retained plugs and is not a substitute.
2. Fit each header on the front side with its bump face towards its clamp column, as the silkscreen's pin-1 mark and the footprint's outline show, seated flat, and solder its nine pins on the back.

## Unresolved before ordering

Both are unresolved in the records and must be checked at the quote, not assumed:

1. **Finish of vias over 0.55 mm at six layers.** The maker fills and plates over vias of 0.15 to 0.55 mm diameter by default at six layers and above; the page says nothing about a via over 0.55 mm. The board has 624 vias, all with a pad over that range (564 of 0.6 mm, 1 of 0.7 mm, 59 of 0.75 mm) and a 0.3 mm hole, none of 0.55 mm or less. Four of them stand in or against a pad that is soldered or probed (Vias and drills, above), so the order asks for filled and plated-over vias in words.
2. **The six-layer engineering and board fee and the ENIG charge at 131 x 125.6 mm.** Only the quote reads them; the cost estimate carries an estimate, not a quote.

## Deviations carried by this board, all signed

Every one of these is signed. None changes a signed figure of the basis (accepted by the owner on 2026-11-18, after the acceptances of 2026-11-05 and 2026-11-06 that it supersedes on every entry, and re-signed on 2026-11-28 when he accepted seven further pairs, on 2026-12-20 for the Sherlock headers, on 2026-12-23 with the three distances that count the parts' bodies, and on 2026-12-24 with the further distances over parts' bodies and between their leads at K741, K201, U701 and U711, which `owner-sign-off.md` S-128, S-129, S-160 and S-161 give). They are held, with their measurements, in `owner-sign-off.md`; this file points to them and does not restate them.

- The 0.15 mm annular width of the 0.6 / 0.3 mm via (above): `owner-sign-off.md` S-24, signed on the owner's behalf under his standing instruction of 2026-11-07.
- The detour ratios of routed critical nets: `owner-sign-off.md` S-48 and S-49, signed on the owner's behalf in the workmanship acceptance lines (`workmanship-acceptance.yaml`, sessions of 2026-11-12 and 2026-11-14; the S-49 line of the coffee pump LED anode net, 2026-11-14). The mains-to-mains spacing shortfalls the layout check reports are excused by the basis's signed exceptions (47 today: 42 accepted_on 2026-11-18 and 5 item-pair entries accepted_on 2026-11-28, which cover seven pairs; the 42 first accepted as 33 on 2026-11-06, of which the C606 pad pair was removed on 2026-11-07, then 23 first accepted on 2026-11-06, 3 on 2026-11-07 and 16 on 2026-11-14, each of those acceptances superseded on every one of the 42 by the owner's acceptance of 2026-11-18). **Amended 2026-12-25 (the records read against the finished board):** the basis now holds 37 exceptions: 31 dated 2026-11-18, 4 dated 2026-11-28 and 2 dated 2026-12-20.
- The plated-hole pairs at 1.20 mm (J791 and J821, the Sherlock headers drilled 0.80 mm, the drill of the Molex SD-35362-002 drawing, accepted by the owner on 2026-12-20 ("fine accept")), at 1.25 mm (J861) and at 1.15 mm (J630 and J635, drilled 0.85 mm since 2026-11-14): exceptions of `hardware/sunbeam-em7000/separation-basis.yaml`, each entry other than those of J791 and J821 accepted_on 2026-11-18 (the J861 entries first accepted on 2026-11-06 and the 1.15 mm entries on 2026-11-14), each by the owner, entered by Claude on the owner's written instruction (`owner-sign-off.md`, S-32, records the hole sizes).

## The board as it stands

- Board file `main-board.kicad_pcb`, sha256 9c8bd7985b2501d3e07a213cb3bad7b9b88f0b98b6594683de9fa923b456c759 (the board of 2026-12-24).
- 264 locked items in the mains classes (163 tracks, 74 vias and 27 zones, read with `locked_copper.py record` on 2026-12-24), 624 vias, and the silkscreen title "BREW STATE" with the text "v1  2026-11".
- The back silkscreen carries the test points' net names, the probe settings table with the names of its caps, the functions of the connectors whose front has no room for them, and `MOD` and `USB` at the two positions of the selector JP301. The settings table stands under the module U301, about 30 mm from the probe headers J621 to J629 it is for. On the front, `WT1` names the load-cell header J630 and stands 2.7 mm to its left; J635, the header below it, is `WT2`, named on the back. The name of the fuse holder F731 is under the holder; it is the one beside the relay K731. F711 carries the same mark, `T500mA 250V`, so the mark alone does not tell the two apart. The names H1 to H4 are under the lid screws. The back silkscreen once carried the text "JLCJLCJLCJLC" at about (100, 8) mm on B.SilkS, drawn as the placeholder for the maker's order number; the maker's page on marking a board (https://jlcpcb.com/help/article/How-to-mark-on-PCB) states the order number has not been available since May 2026 and that the text must not be added to a silkscreen layer for that purpose, so on the next order it would print as those letters. The text is removed from the board file and from `silkscreen.yaml`; it was silkscreen only, so no copper, mask or drill changed. The owner's earlier decision on whether to pay to have it removed no longer arises.
