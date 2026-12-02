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
W_VALVE = 0.3      # PLAN3 F2: valve nets carry at most the 0.4 A of F731
W_SIG = 0.25

# ------------------------------------------------------------------------------------------------ MOVES
# the part positions of the block are in moves_north.json (build_mains applies them); the clamps' positions are in TVS below
MOVES = []
PAD_NETS = []
TEXT_AT = {}

# ------------------------------------------------------------------------------------------------ TABLES
TRACKS = []
VIAS = []
ZONES = []
W_ZC = 0.25
ZC_V1 = (52.95, 25.2)        # ZC_LED_A via east of U602.2, under its body, 0.6/0.3
ZC_V2 = (24.2, 57.6)         # ZC_LED_A via south of the LINE_BR lane, 0.6/0.3


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# --- the pump gate strings sit in two rows on the top strip, pads abutting, so the only copper they need is the strings' two ends:
#     coffee row y 4.0 [F702 R705 R704], steam row y 10.0 [F712 R715 R714], OPTO end west, MT2 end east
TRACKS += [
    (PUMP + 'PUMP_S_MT2', 'F', 1.0, [(42.757, 10.0), (42.757, 15.0)]),
    (PUMP + 'PUMP_S_MT2', 'F', 1.0, [(39.05, 20.5), (42.0, 20.5)]),
    (PUMP + 'PUMP_S_MT2', 'F', 1.0, [(42.35, 24.6), (42.35, 19.6)]),
    (PUMP + 'PUMP_C_MT2', 'F', 0.6, [(42.757, 4.0), (43.8, 4.0)]),
    (PUMP + 'PUMP_C_MT2', 'B', 0.6, [(43.8, 4.0), (43.8, 32.6)]),
    (PUMP + 'PUMP_C_MT2', 'F', 1.0, [(44.0, 37.1), (44.0, 34.0)]),
    (PUMP + 'PUMP_C_MT2', 'F', 1.0, [(39.05, 31.1), (42.0, 31.1)]),
    (PUMP + 'PUMP_C_OPTO_MT', 'F', W_SIG, [(21.98, 4.0), (20.6, 4.0)]),
    (PUMP + 'PUMP_C_OPTO_MT', 'B', W_SIG, [(20.6, 4.0), (20.6, 14.0), (21.0, 14.4), (21.0, 22.8)]),
    (PUMP + 'PUMP_C_OPTO_MT', 'In2', W_SIG, [(21.0, 22.8), (24.2, 26.0), (48.6, 26.0), (50.9, 28.3), (54.55, 28.3), (55.0, 27.85)]),
    (PUMP + 'PUMP_C_OPTO_MT', 'F', W_SIG, [(55.0, 27.85), (55.24, 28.91)]),
    (PUMP + 'PUMP_S_OPTO_MT', 'F', W_SIG, [(21.98, 10.0), (21.98, 13.4), (22.98, 14.4), (24.2, 14.4)]),
    (PUMP + 'PUMP_S_OPTO_MT', 'In2', W_SIG, [(24.2, 14.4), (54.4, 14.4), (55.6, 13.2)]),
    (PUMP + 'PUMP_S_OPTO_MT', 'F', W_SIG, [(55.6, 13.2), (55.24, 14.81)]),
    (PUMP + 'PUMP_S_TRIAC_G', 'F', W_SIG, [(50.54, 14.92), (50.54, 16.99), (53.43, 19.89), (55.24, 19.89)]),
    (PUMP + 'PUMP_C_TRIAC_G', 'F', W_SIG, [(50.54, 29.72), (50.54, 31.5), (53.03, 33.99), (55.24, 33.99)]),
]
VIAS += [(PUMP + 'PUMP_C_MT2', 43.8, 4.0), (PUMP + 'PUMP_C_MT2', 43.8, 32.6),
         (PUMP + 'PUMP_C_OPTO_MT', 20.6, 4.0), (PUMP + 'PUMP_C_OPTO_MT', 21.0, 22.8), (PUMP + 'PUMP_C_OPTO_MT', 55.0, 27.85),
         (PUMP + 'PUMP_S_OPTO_MT', 24.2, 14.4), (PUMP + 'PUMP_S_OPTO_MT', 55.6, 13.2)]
# --- VALVE_COM: F731.1 (west pad) on B under the holder row to K731.14; K731.14 north on B, round K741.13 by the hook, to K741.14
TRACKS += [
    (VCOM, 'B', W_LOAD, [(16.55, 41.2), (20.85, 36.9), (47.46, 36.9), (49.46, 38.9)]),
    (VCOM, 'B', W_LOAD, [(47.46, 36.9), (47.2, 36.9), (47.2, 14.6), (51.56, 14.6), (52.16, 14.0), (52.16, 5.8), (50.11, 3.75), (48.01, 3.75)]),
]
# --- COFVALVE: K731.13 on B west under D701 and F731 to a via, then on F as before to the J106 tab pair
TRACKS += [
    (COF, 'B', W_LOAD, [(49.46, 45.25), (49.21, 45.5), (25.6, 45.5)]),
    (COF, 'F', W_LOAD, [(25.6, 45.5), (13.84, 45.5), (9.54, 49.8)]),
]
VIAS += [(COF, 25.6, 45.5)]
# --- HOTVALVE: the J109 tab pair on F, then one In3 line from the K741.13 ring west under the rows and down past F711.1 to J109
TRACKS += [
    (HOT, 'F', W_VALVE, [(4.46, 21.0), (9.54, 21.0)]),
    (HOT, 'In3', W_VALVE, [(48.01, 10.1), (47.01, 11.1), (30.4, 11.1), (27.4, 14.1), (27.4, 21.6), (22.8, 26.2), (14.74, 26.2), (9.54, 21.0)]),
]
# --- pump loads to the holders' first pads
TRACKS += [
    ('/COFFPUMP', 'F', W_LOAD, [(4.46, 39.3), (12.2, 39.3), (16.8, 34.7), (16.8, 31.1)]),
    ('/STEAMPUMP', 'F', W_LOAD, [(4.46, 29.7), (12.1, 29.7), (16.8, 25.0), (16.8, 20.5)]),
]
# --- NEUTRAL: D711.2 to U602.1; D701.2 to F731.2; T711.1 and T701.1 each to a via, the two vias joined on B so the In2 strip between the
#     two opto lanes is never an island
TRACKS += [
    (N_NEUTRAL, 'F', W_LOAD, [(49.15, 24.6), (49.15, 23.13), (51.7, 23.13)]),
    (N_NEUTRAL, 'F', W_LOAD, [(44.0, 43.9), (40.2, 43.9), (39.05, 42.75), (39.05, 41.2)]),
    (N_NEUTRAL, 'F', W_LOAD, [(50.54, 19.48), (51.2, 20.14), (51.2, 21.2)]),
    (N_NEUTRAL, 'F', W_LOAD, [(50.54, 34.28), (51.08, 34.28), (52.2, 35.4)]),
    (N_NEUTRAL, 'B', W_LOAD, [(51.2, 21.2), (51.5, 21.5), (51.5, 34.7), (52.2, 35.4)]),
]
VIAS += [(N_NEUTRAL, 51.2, 21.2), (N_NEUTRAL, 52.2, 35.4)]
# --- ZC_LED_A: U602.2 to a via east of it, one In3 line west under the band, straight south down x 22.3, 45 degrees to the via ZC_V2,
#     one F leg from R631.2 to it
TRACKS += [
    (ZCNET, 'F', W_ZC, [(51.7, 25.67), (52.48, 25.67), ZC_V1]),
    (ZCNET, 'In3', W_ZC, [ZC_V1, (30.97, ZC_V1[1]), (22.3, 33.87), (22.3, 55.7), ZC_V2]),
    (ZCNET, 'F', W_ZC, [(22.3, 56.18), (22.78, 56.18), ZC_V2]),
]
SMALL_VIAS = [(ZCNET, ZC_V1[0], ZC_V1[1]), (ZCNET, ZC_V2[0], ZC_V2[1]),
              (PUMP + 'PUMP_C_OPTO_MT', 20.6, 4.0), (PUMP + 'PUMP_C_OPTO_MT', 21.0, 22.8), (PUMP + 'PUMP_C_OPTO_MT', 55.0, 27.85),
              (PUMP + 'PUMP_S_OPTO_MT', 24.2, 14.4), (PUMP + 'PUMP_S_OPTO_MT', 55.6, 13.2)]
VIAS += [(ZCNET, ZC_V1[0], ZC_V1[1]), (ZCNET, ZC_V2[0], ZC_V2[1])]
# --- the triacs' thermal copper under the two holders (MT2 nets, F and B), each clear of the new lanes and vias by 2.6
ZONES += [
    (PUMP + 'PUMP_C_MT2', 'F', rect(24.2, 29.1, 41.5, 36.9), 'north PUMP_C_MT2 F'),
    (PUMP + 'PUMP_C_MT2', 'B', rect(24.3, 28.8, 39.6, 33.9), 'north PUMP_C_MT2 B'),
    (PUMP + 'PUMP_S_MT2', 'F', rect(33.3, 17.7, 41.5, 21.5), 'north PUMP_S_MT2 F'),
    (PUMP + 'PUMP_S_MT2', 'B', rect(24.3, 17.6, 39.6, 23.0), 'north PUMP_S_MT2 B'),
]
# a bidirectional TVS clamp D701 / D711 (SMCJ400CA, SMC package) sits across each triac, MT2 to NEUTRAL, each beside its own triac
#     (D711 in the gap between the triacs, D701 upright under T701).  Pad 1 is MT2, pad 2 is NEUTRAL as the schematic has it.
DELETE_REFS = ("R706", "C701", "R716", "C711")
TVS_LIB = 'Diode_SMD'
TVS_NAME = 'D_SMC'
TVS_FIELDS = {"Value": "SMCJ400CA", "LCSC": "C151285", "MPN": "SMCJ400CA", "Manufacturer": "Littelfuse",
              "Rating": "400 V stand-off bidirectional TVS, 1500 W at 10/1000 us; VBR 447 to 494 V at 1 mA, VC 648 V at 2.3 A, IR 1 uA at VR; DO-214AB (SMC); Littelfuse SMCJ series datasheet revised 11/20/15", "Description": "Bidirectional transient-voltage-suppression diode"}
TVS = [("D701", 44.0, 40.5, 270.0, PUMP + 'PUMP_C_MT2'), ("D711", 45.75, 24.6, 0.0, PUMP + 'PUMP_S_MT2')]
REF_TEXT_AT = {}
HEAT_X = (33.8, 35.0, 36.2, 37.4)
VIAS += [(PUMP + 'PUMP_C_MT2', x, y) for x in HEAT_X for y in (29.6, 30.8, 32.0, 33.2)]
VIAS += [(PUMP + 'PUMP_S_MT2', x, y) for x in HEAT_X for y in (18.4, 19.6, 20.8)]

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
