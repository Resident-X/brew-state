"""route_north.py IN.kicad_pcb OUT.kicad_pcb

NORTH block mains routing, Sunbeam EM7000 main board (KiCad 10 pcbnew; run with KiCad's python, -I).
  apply_moves(board): the part MOVES of the block (and the PAD_NETS table, empty), idempotent
  build(board):       adds only north-block copper (tracks, vias, F/B zones); removes earlier north copper of the same items first
Standalone: loads IN, apply_moves, build, rebuilds the In2 NEUTRAL pour (neutral_pour.py, it cuts the antipads of the new
vias), fills every zone, saves twice (must match), re-inserts the 10 board-level property lines, removes .history / *.kicad_prl.
The chain (build_mains.py) calls apply_moves and build.  Board mm, x right, y down.  Everything is in the tables below.
"""
import sys, os, re, math, shutil, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
VIA_DIA, VIA_DRILL = 0.75, 0.3
PUMP = '/Pump drives/'
VCOM = '/Valve drives/VALVE_COM'
HOT = '/HOTVALVE'
COF = '/COFVALVE'
N_NEUTRAL = '/NEUTRAL'
ZCNET = '/Zero-crossing detector/ZC_LED_A'
W_LOAD = 0.6
W_VALVE = 0.6      # HOTVALVE: as COFVALVE, for the fuse F731 at 0.5 A
W_SIG = 0.25

# ------------------------------------------------------------------------------------------------ MOVES
# the part positions of the block are in moves_north.json (build_mains applies them); the clamps' positions are in TVS below
MOVES = []
PAD_NETS = []
TEXT_AT = {}

# ------------------------------------------------------------------------------------------------ TABLES
# Arrangement (mains owner, 2026-12-02): the two gate-string rows on the top strip (coffee y 4, steam y 10, OPTO end west, MT2 end
# east); the three holders 1.6 west of their first site so the steam clamp D711 stands between the triac tabs with its NEUTRAL pad
# 1.55 from the zero-cross via's barrel; the coffee clamp D701 upright under T701 (0.5 south of its first site, so its NEUTRAL pad keeps
# 2.676 creepage from F731.1 (VALVE_COM), its MT2 pad 2.687 from K731.14 and its NEUTRAL pad 2.651 from K731.13); K741 east so VALVE_COM reaches pin 14 from the
# south-west west of pin 13 (no copper in its barrier strip); K731 east of D701; F731 turned back (VALVE_COM east, NEUTRAL west).
TRACKS = []
VIAS = []
ZONES = []
W_ZC = 0.25
W_VCOM = 0.4       # VALVE_COM, one width end to end (at most the 0.4 A of F731)
ZC_V1 = (50.4, 25.67)        # ZC_LED_A via west of U602.2, outside U602's barrier strip; barrel 1.55 from D711.2, 3.15 from T701.3
ZC_V2 = (24.42, 57.6)        # ZC_LED_A via south of the LINE_BR lane, 0.6/0.3, east of R631.2 by the 0.7 leg and one 45-degree run


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# --- gate strings: rows on the top strip, pads abutting; each string's shared node is a copper bridge (a zone from pad centre to pad
#     centre, as tall as the shorter pad), so no track enters a 2512 pad across its long axis and the node spreads the resistors' heat
GATE_BRIDGES = [
    (PUMP + 'PUMP_C_GATE_R', 'F', rect(35.0075, 2.325, 36.8325, 5.675), 'north PUMP_C_GATE_R bridge'),
    (PUMP + 'PUMP_C_GATE_R2', 'F', rect(26.89, 2.425, 29.0825, 5.575), 'north PUMP_C_GATE_R2 bridge'),
    (PUMP + 'PUMP_S_GATE_R', 'F', rect(35.0075, 8.325, 36.8325, 11.675), 'north PUMP_S_GATE_R bridge'),
    (PUMP + 'PUMP_S_GATE_R2', 'F', rect(26.89, 8.425, 29.0825, 11.575), 'north PUMP_S_GATE_R2 bridge'),
]
ZONES += GATE_BRIDGES
# --- MT2 ends: steam straight down onto T711's tab; coffee through a via east of R704.1, one B column x 43.67 into T701's B pour
TRACKS += [
    (PUMP + 'PUMP_S_MT2', 'F', 1.0, [(42.757, 10.0), (42.757, 15.0)]),
    (PUMP + 'PUMP_C_MT2', 'F', 0.6, [(42.757, 4.0), (43.67, 4.0)]),
    (PUMP + 'PUMP_C_MT2', 'B', 0.6, [(43.67, 4.0), (43.67, 29.6)]),
]
VIAS += [(PUMP + 'PUMP_C_MT2', 43.67, 4.0)]
# --- OPTO ends.  Coffee: via west of F702.2, one B column x 20.4, B lane y 25.9 between the two MT2 back pours to the via under the
#     holders' east clips, one In2 run under the triac column (crossing ZC_LED_A on In3 at right angles) to the U701.4 via.
#     Steam: via south-east of F712.2, one In2 run y 12.3 north of the neutral pour, past K741.13 to the U711.4 via.
#     The U701.4 / U711.4 vias and stubs are the signed ones (pad 5 at 2.331 and 2.137).
TRACKS += [
    (PUMP + 'PUMP_C_OPTO_MT', 'F', W_SIG, [(21.98, 4.0), (20.4, 4.0)]),
    (PUMP + 'PUMP_C_OPTO_MT', 'B', W_SIG, [(20.4, 4.0), (20.4, 22.4), (23.9, 25.9), (36.5, 25.9)]),
    (PUMP + 'PUMP_C_OPTO_MT', 'In2', W_SIG, [(36.5, 25.9), (37.6, 27.0), (45.8, 27.0), (47.6, 28.8), (54.46, 28.8), (55.0, 29.34)]),
    (PUMP + 'PUMP_S_OPTO_MT', 'F', W_SIG, [(21.98, 10.0), (21.98, 11.88), (23.5, 13.4)]),
    (PUMP + 'PUMP_S_OPTO_MT', 'In2', W_SIG, [(23.5, 13.4), (24.6, 12.3), (45.6, 12.3), (47.4, 14.1), (54.1, 14.1), (55.0, 13.2)]),
    (PUMP + 'PUMP_S_OPTO_MT', 'F', W_SIG, [(55.0, 13.2), (55.0, 14.45)]),
]
VIAS += [(PUMP + 'PUMP_C_OPTO_MT', 20.4, 4.0), (PUMP + 'PUMP_C_OPTO_MT', 36.5, 25.9), (PUMP + 'PUMP_C_OPTO_MT', 55.0, 29.34),
         (PUMP + 'PUMP_S_OPTO_MT', 23.5, 13.4), (PUMP + 'PUMP_S_OPTO_MT', 55.0, 13.2)]
# --- triac gates as signed (pad 5 at 1.776 / 2.133 and 1.999 / 2.07)
TRACKS += [
    (PUMP + 'PUMP_S_TRIAC_G', 'F', W_SIG, [(50.54, 14.92), (50.54, 16.99), (53.75, 20.2), (54.9, 20.2)]),
    (PUMP + 'PUMP_C_TRIAC_G', 'F', W_SIG, [(50.54, 29.72), (50.54, 31.84), (53.9, 35.2), (54.9, 35.2)]),
]
# --- VALVE_COM: K741.14 from the south-west (west of pin 13, out of the barrier strip), one B column x 46.8 that steps onto pin 14's
#     axis and enters K731.14 straight from the north; F731.1 (east clip) on B to K731.14, stepping down past the D701 NEUTRAL via
#     (2.86 from it) to enter pin 14 at 45 degrees from the south-west, so the route turns through the pad at 135 degrees
TRACKS += [
    (VCOM, 'B', W_VCOM, [(50.65, 3.75), (46.8, 7.6), (46.8, 36.6), (47.9, 37.7), (47.9, 39.15)]),
    (VCOM, 'B', W_VCOM, [(37.45, 41.2), (39.65, 39.0), (44.0, 39.0), (45.6, 40.6), (46.45, 40.6), (47.9, 39.15)]),
]
# --- COFVALVE: K731.13 on B west under D701 and F731 to a via, then on F to the J106 tab pair
TRACKS += [
    (COF, 'B', W_LOAD, [(47.9, 45.5), (25.6, 45.5)]),
    (COF, 'F', W_LOAD, [(25.6, 45.5), (13.84, 45.5), (9.54, 49.8)]),
    (COF, 'F', W_LOAD, [(4.46, 49.9), (9.54, 49.9)]),
]
VIAS += [(COF, 25.6, 45.5)]
# --- HOTVALVE: the J109 tab pair on F; one In3 line from the K741.13 ring west under the rows, down x 27.4 (crossing the steam opto
#     run on In2 at a right angle), 45 degrees, west along y 25.4 south of F711.1, 45 degrees into the J109.1 ring
TRACKS += [
    (HOT, 'F', W_VALVE, [(4.46, 21.0), (9.54, 21.0)]),
    (HOT, 'In3', W_VALVE, [(50.85, 10.1), (28.4, 10.1), (27.4, 11.1), (27.4, 21.6), (23.6, 25.4), (13.4, 25.4), (9.54, 21.54)]),
]
# --- pump loads to the holders' first pads (holders 1.6 west)
TRACKS += [
    ('/COFFPUMP', 'F', W_LOAD, [(4.46, 39.3), (9.54, 39.3), (11.5, 37.34), (14.95, 33.89), (14.95, 31.1)]),
    ('/STEAMPUMP', 'F', W_LOAD, [(4.46, 29.7), (9.54, 29.7), (11.0, 28.24), (14.95, 24.29), (14.95, 20.5)]),
]
# --- NEUTRAL: no tracks (POWER-1); F tap zones join the pads to their vias into the In2 pour (POWER-3: 3 at T701.1, 2 at T711.1)
ZONES += [
    # T711.1: the pad's lower half, its two vias, U602.1 and D711.2; edges at 45 degrees, 1.55 from the gate and zero-cross copper
    (N_NEUTRAL, 'F', [(50.1, 19.0), (50.18, 19.0), (51.64, 20.46), (51.64, 20.6), (52.3, 21.26), (52.3, 22.45), (52.5, 22.65), (55.2, 22.65), (55.2, 23.35), (49.95, 23.35), (49.0, 24.3),
                      (48.0, 24.3), (48.0, 23.4), (49.5, 21.9), (50.1, 21.9)], 'north T711.1 NEUTRAL tap'),
    # T701.1: the pad's lower half and three vias south of it, 1.55 from the gate run and 2.65 from K731.14
    (N_NEUTRAL, 'F', [(50.1, 33.7), (52.2, 35.8), (52.2, 36.0), (51.9, 36.3), (51.3, 36.3), (50.3, 35.3), (50.1, 35.3)],
     'north T701.1 NEUTRAL tap'),
    # D701.2 (pad top y 43.15) to its via north of the pad, which keeps 2.75 from the COFVALVE B run at y 45.5
    (N_NEUTRAL, 'F', rect(41.9, 41.85, 42.9, 43.6), 'north D701 NEUTRAL tap'),
]
NEUTRAL_VIAS = [(N_NEUTRAL, 50.54, 21.3), (N_NEUTRAL, 51.6, 21.6),
                (N_NEUTRAL, 50.28, 35.3), (N_NEUTRAL, 51.04, 35.3), (N_NEUTRAL, 51.8, 35.3),
                (N_NEUTRAL, 42.4, 42.15)]
VIAS += NEUTRAL_VIAS
# --- ZC_LED_A: U602.2 west stub to ZC_V1, one In3 line west, south down x 44.4 (crossing the coffee opto run on In2 at a right
#     angle), west along y 36.9 between T701's heat vias and the F731 clips, south down x 22.3 between the JP303 rings to ZC_V2,
#     one F leg from R631.2 to it
TRACKS += [
    (ZCNET, 'F', W_ZC, [ZC_V1, (55.25, ZC_V1[1])]),
    (ZCNET, 'In3', W_ZC, [ZC_V1, (44.9, 25.67), (44.4, 26.17), (44.4, 35.9), (43.4, 36.9), (23.3, 36.9), (22.3, 37.9), (22.3, 55.48), ZC_V2]),
    (ZCNET, 'F', W_ZC, [(22.3, 56.18), (23.0, 56.18), ZC_V2]),
]
SMALL_VIAS = [(ZCNET, ZC_V1[0], ZC_V1[1]), (ZCNET, ZC_V2[0], ZC_V2[1]), (PUMP + 'PUMP_C_MT2', 43.67, 4.0),
              (PUMP + 'PUMP_C_OPTO_MT', 20.4, 4.0), (PUMP + 'PUMP_C_OPTO_MT', 36.5, 25.9), (PUMP + 'PUMP_S_OPTO_MT', 23.5, 13.4),
              (PUMP + 'PUMP_C_OPTO_MT', 55.0, 29.34)] + NEUTRAL_VIAS
VIAS += [(ZCNET, ZC_V1[0], ZC_V1[1]), (ZCNET, ZC_V2[0], ZC_V2[1])]
# --- the triacs' thermal copper (MT2 nets, F and B), drawn generous: neutral_pour.RESHAPE_ZONES cuts each outline back to the spacing
#     figures from foreign copper on its layer.  F: the tab, the holder's east clip, the heat vias and the clamp's MT2 pad.
ZONES += [
    (PUMP + 'PUMP_C_MT2', 'F', [(22.6, 29.1), (41.5, 29.1), (41.5, 34.4), (44.05, 34.4), (44.05, 38.85), (40.75, 38.85), (40.75, 37.25),
                                (22.6, 37.25)], 'north PUMP_C_MT2 F'),
    # B: east to 2.65 from the VALVE_COM column, its south-east corner cut along x + y = 74.5 (2.9 from the VALVE_COM run to F731.1)
    (PUMP + 'PUMP_C_MT2', 'B', [(22.7, 28.9), (43.95, 28.9), (43.95, 36.15), (38.35, 36.15), (37.2, 37.3), (22.7, 37.3)], 'north PUMP_C_MT2 B'),
    (PUMP + 'PUMP_S_MT2', 'F', [(31.7, 15.0), (41.5, 15.0), (41.5, 22.9), (41.9, 22.9), (41.9, 26.25), (39.45, 26.25), (39.45, 22.9),
                                (31.7, 22.9)], 'north PUMP_S_MT2 F'),
    # B: west to 2.65 from the coffee opto column, its corners cut 2.95 from the steam opto via and 2.78 from the coffee opto diagonal
    (PUMP + 'PUMP_S_MT2', 'B', [(23.2, 18.0), (25.9, 15.3), (40.7, 15.3), (40.7, 22.9), (24.92, 22.9), (23.2, 21.18)], 'north PUMP_S_MT2 B'),
]
# a bidirectional TVS clamp D701 / D711 (SMCJ400CA, SMC package) sits across each triac, MT2 to NEUTRAL, beside its own triac
#     (D711 in the gap between the triacs, D701 upright under T701).  Pad 1 is MT2, pad 2 is NEUTRAL as the schematic has it.
DELETE_REFS = ("R706", "C701", "R716", "C711")
TVS_LIB = 'Diode_SMD'
TVS_NAME = 'D_SMC'
TVS_FIELDS = {"Value": "SMCJ400CA", "LCSC": "C151285", "MPN": "SMCJ400CA", "Manufacturer": "Littelfuse",
              "Rating": "400 V stand-off bidirectional TVS, 1500 W at 10/1000 us; VBR 447 to 494 V at 1 mA, VC 648 V at 2.3 A, IR 1 uA at VR; DO-214AB (SMC); Littelfuse SMCJ series datasheet revised 11/20/15", "Description": "Bidirectional transient-voltage-suppression diode"}
TVS = [("D701", 42.4, 41.0, 270.0, PUMP + 'PUMP_C_MT2'), ("D711", 44.05, 24.6, 0.0, PUMP + 'PUMP_S_MT2')]
REF_TEXT_AT = {}
# heat vias: T701 24 (six columns of four, 1.1 pitch, clear of the opto via and with a 1.4 neck of the neutral pour south of them),
# T711 12 (rows low in the pour, so the neutral pour passes north of the steam holder's east clip)
HEAT_C_X = (30.1, 31.2, 32.3, 33.4, 34.5, 35.6)
HEAT_S_X = (32.2, 33.4, 34.6, 35.8)
VIAS += [(PUMP + 'PUMP_C_MT2', x, y) for x in HEAT_C_X for y in (29.5, 30.6, 31.7, 32.8)]
# and a column of three between the holder's east clip and the tab, as near the tab as the coffee opto run on In2 allows
VIAS += [(PUMP + 'PUMP_C_MT2', 39.9, y) for y in (30.3, 31.4, 32.5)]
VIAS += [(PUMP + 'PUMP_S_MT2', x, y) for x in HEAT_S_X for y in (19.7, 20.9, 22.1)]

# ------------------------------------------------------------------------------------------------ MACHINERY
_TAG = 'sunbeam-em7000/main-board-v2/north3/'


def _uuid(item, *key):
    import pcbnew
    item.SetUuid(pcbnew.KIID(str(uuid.uuid5(uuid.NAMESPACE_URL, _TAG + '/'.join(str(k) for k in key)))))


def _kiid(*key):
    import pcbnew
    return pcbnew.KIID(str(uuid.uuid5(uuid.NAMESPACE_URL, _TAG + '/'.join(str(k) for k in key))))


def _swap_parts(board):
    """delete the unfitted snubber parts, add the two TVS clamps (idempotent)"""
    import pcbnew
    mm = pcbnew.FromMM
    for ref in DELETE_REFS:
        f = board.FindFootprintByReference(ref)
        if f is not None:
            board.RemoveNative(f)
    for ref, x, y, rot, mt2 in TVS:
        if board.FindFootprintByReference(ref) is not None:
            continue
        import neutral_pour
        stock = neutral_pour.stock_footprints()
        fp = pcbnew.FootprintLoad(os.path.join(stock, TVS_LIB + '.pretty'), TVS_NAME)
        if fp is None:
            raise SystemExit('footprint not found: ' + TVS_NAME)
        fp.SetFPID(pcbnew.LIB_ID(TVS_LIB, TVS_NAME))
        board.Add(fp)                      # on the board first, then position and fields
        fp.SetReference(ref)
        fp.SetValue(TVS_FIELDS["Value"])
        for fname in ("LCSC", "MPN", "Manufacturer", "Rating", "Description"):
            fp.SetField(fname, TVS_FIELDS[fname])
            fp.GetField(fname).SetVisible(False)
            fp.GetField(fname).SetLayer(pcbnew.F_Fab)
        fp.Value().SetVisible(False)
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
        for pad in fp.Pads():
            pad.SetNet(board.FindNet(N_NEUTRAL if pad.GetNumber() == '2' else mt2))
        fp.SetUuid(_kiid('footprint', ref))
        for i, item in enumerate(list(fp.GetFields()) + list(fp.Pads()) + list(fp.GraphicalItems())):
            item.SetUuid(_kiid('footprint-item', ref, i))


def apply_moves(board):
    import pcbnew
    mm = pcbnew.FromMM
    _swap_parts(board)
    for m in MOVES:
        f = board.FindFootprintByReference(m['ref'])
        if f is None:
            raise SystemExit('footprint not found: ' + m['ref'])
        f.SetOrientationDegrees(m['rot'])
        f.SetPosition(pcbnew.VECTOR2I(mm(m['x']), mm(m['y'])))
        if m['ref'] in TEXT_AT:
            tx, ty = TEXT_AT[m['ref']]
            f.Reference().SetPosition(pcbnew.VECTOR2I(mm(tx), mm(ty)))
    for ref, (tx, ty) in REF_TEXT_AT.items():
        board.FindFootprintByReference(ref).Reference().SetPosition(pcbnew.VECTOR2I(mm(tx), mm(ty)))
    t0 = board.FindFootprintByReference("TP702")
    t1 = board.FindFootprintByReference("TP712")
    if t0 is not None and t1 is not None:
        t1.Reference().SetTextAngle(t0.Reference().GetTextAngle())
    for ref, num, netname in PAD_NETS:
        f = board.FindFootprintByReference(ref)
        n = board.FindNet(netname)
        if f is None or n is None:
            raise SystemExit('pad swap: not found ' + ref + ' ' + netname)
        hit = [p for p in f.Pads() if p.GetNumber() == num]
        if len(hit) != 1:
            raise SystemExit('pad swap: pad %s.%s' % (ref, num))
        hit[0].SetNet(n)


def own_uuids():
    """the deterministic uuids of every track, via and zone this script draws"""
    keys = []
    for (nname, layer, width, pts) in TRACKS:
        for a, b in zip(pts, pts[1:]):
            keys.append(('track', nname, layer, a, b))
    for (nname, x, y) in VIAS:
        keys.append(('via', nname, x, y))
    for (nname, layer, poly, zname) in ZONES:
        keys.append(('zone', zname))
    return {str(uuid.uuid5(uuid.NAMESPACE_URL, _TAG + '/'.join(str(x) for x in k))) for k in keys}


def remove_own(board):
    """remove copper this script added earlier (by its deterministic uuid), so a re-run is idempotent"""
    own = own_uuids()
    mine = []
    for t in list(board.GetTracks()) + list(board.Zones()):
        if str(t.m_Uuid.AsString()) in own:
            mine.append(t)
    for t in mine:
        board.RemoveNative(t)


def build(board):
    import pcbnew
    mm = pcbnew.FromMM
    F, B, I2 = pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In2_Cu
    LAYER = {'F': F, 'B': B, 'In2': I2, 'In3': pcbnew.In3_Cu}
    def V(x, y): return pcbnew.VECTOR2I(mm(x), mm(y))
    def net(name):
        n = board.FindNet(name)
        if n is None:
            raise SystemExit('net not found: ' + name)
        return n
    remove_own(board)
    for (nname, layer, width, pts) in TRACKS:
        for a, b in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(V(*a)); t.SetEnd(V(*b)); t.SetWidth(mm(width)); t.SetLayer(LAYER[layer]); t.SetNet(net(nname))
            _uuid(t, 'track', nname, layer, a, b)
            board.Add(t)
    for (nname, x, y) in VIAS:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(V(x, y)); v.SetViaType(pcbnew.VIATYPE_THROUGH)
        small = (nname, x, y) in SMALL_VIAS
        v.SetWidth(mm(0.6 if small else VIA_DIA)); v.SetDrill(mm(VIA_DRILL)); v.SetNet(net(nname))
        v.SetLayerPair(F, B)
        _uuid(v, 'via', nname, x, y)
        board.Add(v)
    for (nname, layer, poly, zname) in ZONES:
        if len(poly) < 3:
            raise SystemExit('zone with fewer than 3 points: ' + zname)
        z = pcbnew.ZONE(board)
        z.SetLayer(LAYER[layer]); z.SetNet(net(nname)); z.SetZoneName(zname)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetMinThickness(mm(0.2))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        z.SetLocalClearance(mm(3.0))
        ol = z.Outline(); ol.RemoveAllContours(); ol.NewOutline()
        for (x, y) in poly:
            ol.Append(mm(x), mm(y))
        _uuid(z, 'zone', zname)
        board.Add(z)


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    src, dst = args
    sys.path.insert(0, HERE)
    import pcbnew
    import neutral_pour
    text_before = open(src, encoding='utf-8', newline='').read()
    board = neutral_pour.load_board(src)
    apply_moves(board)
    build(board)
    neutral_pour.add_neutral_pour(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    neutral_pour.save_board(board, dst, text_before)
    d = os.path.dirname(os.path.abspath(dst))
    shutil.rmtree(os.path.join(d, '.history'), ignore_errors=True)
    for f in os.listdir(d):
        if f.endswith('.kicad_prl'):
            os.remove(os.path.join(d, f))
    print('written', dst, 'track runs', len(TRACKS), 'vias', len(VIAS), 'zones', len(ZONES))


if __name__ == '__main__':
    main(sys.argv[1:])
