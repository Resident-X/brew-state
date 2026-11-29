#!/usr/bin/env python3
"""The locked-copper check: a board's rules confirmed, its critical-class copper locked, recorded before the routing round trip and compared after it.

The nets a board depends on are routed by hand and locked before an external
router is let loose on the rest, and nothing about the round trip -- KiCad's
exporter, the router, KiCad's importer -- is trusted to have left them alone.
So every track, arc, via and zone on a net in one of the board's critical net
classes is recorded immediately before export, and the imported board is
compared with that record: each recorded item must still be there, locked and
unchanged, and no critical-class net may carry an item the record does not
hold. Copper on any other net is the router's to place, and is ignored.

Before routing, the rules are confirmed by asking KiCad: its rule check is run
on the board with the board's own custom rules file and a marker rule appended
to it, which fires on the items of one net only if KiCad loaded the whole file,
and each named class's nets are then listed as KiCad places them. The lock command marks
every critical-class track, arc, via and zone locked in the board file, writing
the lock exactly where KiCad writes it and touching nothing else.

Every command but the rules confirmation acts on the board file itself, so each
refuses while KiCad's lock file beside the board shows it open in an editor.
A board must declare MAINS as present or none; on one that declares present,
Mains is a critical class, and every critical class named must hold a net.

The critical nets at comparison are every net the record names as well as every
net the critical classes hold then, and every class the record names must still
be defined, so a change to class membership between the two -- a project file
rewritten by the import, or a different one given -- cannot hide added copper.
A record is of one board, taken with that board's own project file, and is
compared only with that board opened with that project file.

Which nets are in which class is asked of KiCad, through the same class read
the pre-order check uses to learn the Mains class, on boards of one track per
net of the board carrying its project file and its layout's own classes, so the
project file's assignments and patterns and any class the layout file carries
all count as KiCad applies them, however large the board. The layout is read with
the pre-order check's own S-expression reader, in the one form KiCad writes
it; anything else fails by name rather than being taken as no copper. The record
is a working file, refused inside any design's folder so it is never committed
or copied as part of a design.

    locked_copper.py confirm --board B.kicad_pcb --project B.kicad_pro --class NAME [--class NAME ...]
    locked_copper.py lock    --board B.kicad_pcb --project B.kicad_pro --class NAME [--class NAME ...]
    locked_copper.py record  --board B.kicad_pcb --project B.kicad_pro --class NAME [--class NAME ...] --record FILE
    locked_copper.py compare --board B.kicad_pcb --project B.kicad_pro --record FILE
    locked_copper.py mains-compare --before-board A.kicad_pcb --before-project A.kicad_pro --board B.kicad_pcb --project B.kicad_pro --distance MM [--class NAME ...] [--format text|json]

The mains-compare command holds two boards' Mains-class copper (the class named
by --class, Mains by default, in each board's own project) against each other
with no record between them: every track, arc, via and zone on a Mains-class net
of either board must be on the other, identical and still locked where it was, and
no copper of the second board on any other net may lie nearer than MM millimetres,
edge to edge on a shared layer, to Mains-class copper of the second board. Copper
exactly MM away passes. A zone counts as its drawn outline, not its fill. Which
distance to state is the board's own choice. Its findings are ADDED, MISSING,
CHANGED, UNLOCKED and NEAR lines, or one JSON object with `--format json`.

Every finding is one line of a fixed shape, a result line comes last, and the
exit status is the verdict: 0 when the rules are confirmed, the board is locked,
the record is written or the board matches it, 1 when any of those is refused
or fails, 2 when the check cannot run at all, for example because a tool is
missing.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import secrets
import shutil
import sys
import tempfile
from typing import Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_check  # noqa: E402
import board_geometry  # noqa: E402
import sexpr  # noqa: E402
from board_geometry import Unreadable, item_net, net_table  # noqa: E402,F401
from board_check import UNWRITABLE, CannotRun, clean  # noqa: E402

#: What a record says it is, so a file of any other kind is not read as one.
FORMAT = "locked-copper record 1"

#: Each kind of item recorded, the layout keyword it is written under, and the
#: properties it is recorded by, in the order a report names them.
KINDS = {
    "track": ("segment", ("net", "layer", "start", "end", "width")),
    "arc": ("arc", ("net", "layer", "start", "mid", "end", "width")),
    "via": ("via", ("net", "at", "diameter", "drill", "layers")),
    "zone": ("zone", ("net", "layers", "outline")),
}
KIND_OF = {keyword: kind for kind, (keyword, _) in KINDS.items()}


# --- Reading the layout ---------------------------------------------------------


def nanometres(value, what: str) -> int:
    """A length KiCad writes in millimetres, as the whole nanometres it holds internally."""
    try:
        return round(float(value) * 1_000_000)
    except (TypeError, ValueError) as error:
        raise Unreadable(f"{what} is '{value}', not a length in millimetres") from error


def point(node, what: str) -> List[int]:
    if not isinstance(node, list) or len(node) != 3:
        raise Unreadable(f"{what} is {sexpr.dump(node) if node is not None else 'missing'}, not one x and y")
    return [nanometres(node[1], what), nanometres(node[2], what)]


def one(node: list, keyword: str, what: str) -> list:
    """The single child list `keyword` of `node`, which KiCad writes exactly once."""
    found = sexpr.children(node, keyword)
    if len(found) != 1:
        raise Unreadable(f"{what} has {len(found) or 'no'} ({keyword} ...) where KiCad writes one")
    return found[0]


def locked(node: list, what: str) -> bool:
    flags = sexpr.children(node, "locked")
    if not flags:
        return False
    if len(flags) == 1 and len(flags[0]) == 2 and flags[0][1] in ("yes", "no"):
        return flags[0][1] == "yes"
    raise Unreadable(f"{what} marks its lock as {' '.join(sexpr.dump(flag) for flag in flags)}, "
                     "where KiCad writes (locked yes) or nothing")


def layer_names(node: list, what: str) -> List[str]:
    """The copper layers an item is on, from its (layer ...) or (layers ...), in a fixed order."""
    given = sexpr.children(node, "layer") + sexpr.children(node, "layers")
    if len(given) != 1 or len(given[0]) < 2 or any(isinstance(name, list) for name in given[0][1:]):
        raise Unreadable(f"{what} does not name its layers in one (layer ...) or (layers ...)")
    return sorted(str(name) for name in given[0][1:])


def outline(zone: list, what: str) -> List[list]:
    """A zone's outline as KiCad writes it: each (polygon (pts ...)), its corners and arcs in order.

    The fill is not part of the outline, since KiCad recomputes it on every
    refill; only what the designer drew is recorded.
    """
    polygons = sexpr.children(zone, "polygon")
    if not polygons:
        raise Unreadable(f"{what} has no (polygon ...) outline")
    shape = []
    for polygon in polygons:
        pts = one(polygon, "pts", what)
        corners = []
        for node in pts[1:]:
            if sexpr.head(node) == "xy":
                corners.append(point(node, f"{what} outline corner"))
            elif sexpr.head(node) == "arc":
                corners.append(["arc"] + [point(one(node, key, what), f"{what} outline arc {key}")
                                          for key in ("start", "mid", "end")])
            else:
                raise Unreadable(f"{what} outline holds {sexpr.dump(node)}, where KiCad writes (xy ...) or (arc ...)")
        shape.append(corners)
    return shape


def read_item(node: list, table: Dict[str, str]) -> dict:
    """One track, arc, via or zone, by the properties it is recorded by."""
    kind = KIND_OF[sexpr.head(node)]
    uuid = sexpr.child(node, "uuid")
    uuid = str(uuid[1]) if uuid is not None and len(uuid) > 1 else ""
    what = f"a {kind}" + (f" ({uuid})" if uuid else "")
    item = {"kind": kind, "net": item_net(node, table, what), "uuid": uuid}
    if kind in ("track", "arc"):
        layer = one(node, "layer", what)
        if len(layer) != 2 or isinstance(layer[1], list):
            raise Unreadable(f"{what} names its layer as {sexpr.dump(layer)}, where KiCad writes one (layer \"name\")")
        item["layer"] = str(layer[1])
        for key in ("start", "mid", "end") if kind == "arc" else ("start", "end"):
            item[key] = point(one(node, key, what), f"{what} {key}")
        width = one(node, "width", what)
        item["width"] = nanometres(width[1] if len(width) == 2 else None, f"{what} width")
    elif kind == "via":
        item["at"] = point(one(node, "at", what), f"{what} position")
        size = one(node, "size", what)
        diameter: list = [nanometres(size[1] if len(size) == 2 else None, f"{what} diameter")]
        padstack = sexpr.child(node, "padstack")
        if padstack is not None:
            for layer in sexpr.children(padstack, "layer"):
                inner = sexpr.child(layer, "size")
                if len(layer) > 1 and inner is not None:
                    diameter.append([str(layer[1]), nanometres(inner[1] if len(inner) == 2 else None,
                                                               f"{what} diameter on {layer[1]}")])
        item["diameter"] = diameter
        drill = one(node, "drill", what)
        item["drill"] = nanometres(drill[1] if len(drill) > 1 else None, f"{what} drill")
        item["layers"] = layer_names(node, what)
    else:
        item["layers"] = layer_names(node, what)
        item["outline"] = outline(node, what)
    item["locked"] = locked(node, what)
    return item


def read_layout(path: str) -> list:
    try:
        with open(path, encoding="utf-8") as handle:
            tree = sexpr.parse_one(handle.read())
    except (OSError, UnicodeDecodeError, sexpr.SexprError) as error:
        raise Unreadable(f"the board {path} cannot be read ({error})") from error
    if sexpr.head(tree) != "kicad_pcb":
        raise Unreadable(f"{path} is not a KiCad layout: it begins ({sexpr.head(tree) or '?'} ...), not (kicad_pcb ...)")
    return tree


def copper(layout: list, path: str, rule_areas: bool = True) -> List[dict]:
    """Every track, arc, via and zone the layout carries at its top level, each read in full.

    A rule area (a zone carrying a (keepout ...)) holds no copper; it is left out when `rule_areas` is false.
    """
    table = net_table(layout)
    found = []
    for node in layout:
        if sexpr.head(node) in KIND_OF:
            if not rule_areas and sexpr.head(node) == "zone" and sexpr.children(node, "keepout"):
                continue
            try:
                found.append(read_item(node, table))
            except Unreadable as error:
                raise Unreadable(f"the board {path} cannot be read: {error}") from error
    return found


def defined_classes(project: dict, layout: list) -> Set[str]:
    """The net classes a design defines: those in its project file and those its layout file carries."""
    classes = board_check.setting(project, "net_settings", "classes")
    named = {str(entry.get("name")) for entry in classes if isinstance(entry, dict)} if isinstance(classes, list) else set()
    return named | {str(block[1]) for block in sexpr.children(layout, "net_class") if len(block) > 1}


def class_name_problems(classes: Sequence[str]) -> List[Tuple[str, str]]:
    """Every way a list of critical classes cannot be put to KiCad as given: (class, why)."""
    problems = [(netclass, "a class name holding a quote or backslash cannot be put to KiCad in a rule; rename the class")
                for netclass in classes if UNWRITABLE & set(netclass)]
    if len(set(classes)) != len(classes):
        problems.append((", ".join(classes), "a critical class is named more than once; name each once"))
    return problems


def own_project(board: str, project: str) -> Optional[str]:
    """Why `project` is not the project file KiCad opens `board` with, or None when it is."""
    beside = os.path.splitext(board)[0] + ".kicad_pro"
    if os.path.realpath(project) == os.path.realpath(beside):
        return None
    return (f"KiCad opens {board} with the project file {beside} beside it, not {project}, so class membership "
            "read with the one given would not be the board's own; give the board's own project file")


def read_project(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            project = json.load(handle, object_pairs_hook=board_check.unique_keys)
    except board_check.DuplicateKey as error:
        raise Unreadable(f"the project file {path} gives the key '{error}' more than once in one object") from error
    except (OSError, ValueError) as error:
        raise Unreadable(f"the project file {path} cannot be read ({error})") from error
    if not isinstance(project, dict):
        raise Unreadable(f"the project file {path} is not a JSON object")
    return project


def editor_lock(board: str) -> str:
    """The lock file KiCad writes beside a board while an editor holds it open, and deletes when it closes it."""
    return os.path.join(os.path.dirname(board), "~" + os.path.basename(board) + ".lck")


def open_in_editor(board: str) -> Optional[Tuple[str, str]]:
    """(lock file, why) when KiCad's lock file shows the board open in an editor, or None."""
    lock = editor_lock(board)
    if not os.path.lexists(lock):
        return None
    return (lock, f"KiCad's lock file shows {board} open in an editor, which would work on a copy this command does "
                  "not see and save it back over the file; close the board in every editor, and if no KiCad process "
                  "is running the lock file is stale, left by a KiCad that did not close the board, so delete it")


def mains_problems(project: dict, path: str, classes: Sequence[str]) -> List[Tuple[str, str]]:
    """Why the board's mains declaration, or the classes named for it, cannot be acted on: (what, why).

    A board declaring mains names Mains among its critical classes, since its
    mains copper is the copper most worth protecting.
    """
    variables = project.get("text_variables")
    mains = variables.get("MAINS") if isinstance(variables, dict) else None
    if mains not in ("present", "none"):
        said = "is not set" if mains is None else f"is {json.dumps(mains)}"
        return [(f"{path} text_variables.MAINS",
                 f"the project variable MAINS {said}; every board declares it as exactly present or none, so set it")]
    if mains == "present" and "Mains" not in classes:
        return [("Mains", "MAINS is present, so Mains is a critical class and its copper is protected with the rest; "
                          "name it with --class Mains")]
    return []


def refused(refusals: List[Tuple[str, str]], result: str, out, finding: str = "REFUSED") -> int:
    """Report each refusal and the result line; the exit status for a refusal."""
    for what, detail in refusals:
        print(f"{finding} | {clean(what)} | {clean(detail)}", file=out)
    print(f"RESULT | {result}", file=out)
    return 1


# --- Asking KiCad which nets are critical -------------------------------------------


def members(kicad_cli: str, board: str, project: str, layout: list, classes: Sequence[str]) -> Dict[str, Set[str]]:
    """The nets of the board KiCad places in each of `classes`, with its project file and its layout's own classes."""
    with tempfile.TemporaryDirectory(prefix="locked-copper-") as work:
        found, why = board_check.class_members(kicad_cli, work, project, classes, board_check.layout_nets(layout),
                                               secrets.token_hex(8), board_check.layout_version(layout),
                                               board_check.class_blocks(layout))
    if found is None:
        raise Unreadable(f"KiCad could not say which nets of {board} are in {', '.join(classes)}: {why}")
    return found


def named_classes(board: str, project: str, classes: Sequence[str]) -> Tuple[list, List[Tuple[str, str]]]:
    """The board's layout, and every reason the classes named for it cannot be acted on before KiCad is asked."""
    layout = read_layout(board)
    settings = read_project(project)
    defined = defined_classes(settings, layout)
    refusals = mains_problems(settings, project, classes)
    refusals += [(netclass, f"the design defines no net class of this name (it defines {', '.join(sorted(defined)) or 'none'}); "
                            "name each critical class exactly as the design does")
                 for netclass in classes if netclass not in defined]
    return layout, refusals + class_name_problems(classes)


def empty_classes(nets: Dict[str, Set[str]]) -> List[Tuple[str, str]]:
    return [(netclass, "KiCad places no net of the board in this class, so naming it protects nothing; assign the "
                       "board's nets to it as intended, or stop naming it")
            for netclass, held in nets.items() if not held]


def class_lines(classes: Sequence[str], nets: Dict[str, Set[str]], out) -> None:
    for netclass in classes:
        print(f"CLASS | {clean(netclass)} | {len(nets[netclass])} net{'s' if len(nets[netclass]) != 1 else ''}"
              + (f" | {clean(', '.join(sorted(nets[netclass])))}" if nets[netclass] else ""), file=out)


# --- Describing items ---------------------------------------------------------------


def mm(value: int) -> str:
    return board_check.coordinate(value / 1_000_000)


def where(xy: List[int]) -> str:
    return f"({mm(xy[0])}, {mm(xy[1])})"


def shown(key: str, value) -> str:
    """One recorded property, as a report names it."""
    if key in ("start", "mid", "end", "at"):
        return f"{where(value)} mm"
    if key in ("width", "drill"):
        return f"{mm(value)} mm"
    if key == "diameter":
        return f"{mm(value[0])} mm" + "".join(f", {layer} {mm(size)} mm" for layer, size in value[1:])
    if key == "layers":
        return " ".join(value)
    if key == "outline":
        rings = []
        for ring in value:
            corners = [where(c) if c[0] != "arc" else "arc " + " ".join(where(p) for p in c[1:]) for c in ring]
            rings.append(" ".join(corners))
        return "; ".join(rings) + " mm"
    return str(value)


def describe(item: dict) -> str:
    kind, net = item["kind"], item["net"]
    if kind == "track":
        text = f"track [{net}] on {item['layer']} from {shown('start', item['start'])} to {shown('end', item['end'])}, width {shown('width', item['width'])}"
    elif kind == "arc":
        text = (f"arc [{net}] on {item['layer']} from {shown('start', item['start'])} through {shown('mid', item['mid'])} "
                f"to {shown('end', item['end'])}, width {shown('width', item['width'])}")
    elif kind == "via":
        text = (f"via [{net}] at {shown('at', item['at'])} on {shown('layers', item['layers'])}, diameter "
                f"{shown('diameter', item['diameter'])}, drill {shown('drill', item['drill'])}")
    else:
        first = item["outline"][0][0] if item["outline"] and item["outline"][0] else None
        corner = f" with its first corner at {where(first if first[0] != 'arc' else first[1])} mm" if first else ""
        text = f"zone [{net}] on {shown('layers', item['layers'])}{corner}"
    return text + (f" (uuid {item['uuid']})" if item.get("uuid") else "")


# --- Comparing --------------------------------------------------------------------


def key(item: dict) -> str:
    """Everything an item is recorded by except whether it is locked, as one comparable value."""
    return json.dumps([item["kind"]] + [item[name] for name in KINDS[item["kind"]][1]])


def differences(was: dict, now: dict) -> List[str]:
    return [f"{name} {shown(name, was[name])} -> {shown(name, now[name])}"
            for name in KINDS[was["kind"]][1] if was[name] != now[name]]


def compare_items(recorded: List[dict], current: List[dict]) -> List[Tuple[str, str, str]]:
    """Every way the board's critical-class copper departs from the record: (finding, item, detail).

    Items are matched by every recorded property, as a count, so an added item
    identical to a recorded one is still an addition. Where several identical
    items are present, a locked one is matched first, so the one left over is
    the addition and an unlocked copy cannot stand in for the locked original.
    Each recorded item left unmatched is paired, where it can be, with a left-over
    item of the same kind -- the same item by uuid first, on whichever critical
    net it now is, then the one on the same net differing in fewest properties --
    and reported as changed; whatever is still unpaired is missing or added.
    """
    findings = []
    waiting: Dict[str, List[dict]] = {}
    for item in sorted(current, key=lambda item: not item["locked"]):
        waiting.setdefault(key(item), []).append(item)
    unmatched = []
    for item in recorded:
        pool = waiting.get(key(item))
        if pool:
            now = pool.pop(0)
            if not now["locked"]:
                findings.append(("UNLOCKED", describe(item),
                                 "was locked when recorded and is not locked now; lock it, and if it was moved, route "
                                 "it again deliberately and record afresh"))
        else:
            unmatched.append(item)
    left = [item for pool in waiting.values() for item in pool]
    for item in unmatched:
        twin = next((now for now in left if item["uuid"] and now["kind"] == item["kind"]
                     and now["uuid"] == item["uuid"]), None)
        same = [now for now in left if now["kind"] == item["kind"] and now["net"] == item["net"]]
        if twin is None and same:
            twin = min(same, key=lambda now: len(differences(item, now)))
        if twin is None:
            findings.append(("MISSING", describe(item), "is in the record but not on the board"))
            continue
        left.remove(twin)
        changed = differences(item, twin)
        if not twin["locked"]:
            changed.append("locked yes -> no")
        findings.append(("CHANGED", describe(item), "; ".join(changed)))
    for item in left:
        findings.append(("ADDED", describe(item), "is on a critical-class net but not in the record, so it was placed "
                         "after recording -- by the router or the importer, or by hand without a fresh record"))
    return findings


# --- The record ---------------------------------------------------------------------


#: Everything a record holds, as recording writes it and comparing reads it.
RECORD_KEYS = ("format", "board", "classes", "nets", "items")


def write_record(path: str, board: str, classes: Sequence[str], nets: Dict[str, Set[str]], items: List[dict]) -> None:
    """Write the record whole or not at all, so a failed write never leaves a partial record to compare against."""
    document = {
        "format": FORMAT,
        "board": os.path.realpath(board),
        "classes": list(classes),
        "nets": {netclass: sorted(nets[netclass]) for netclass in classes},
        "items": items,
    }
    handle, partial = tempfile.mkstemp(prefix=".locked-copper-", dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(document, stream, indent=1)
            stream.write("\n")
        os.replace(partial, path)
    except BaseException:
        if os.path.exists(partial):
            os.remove(partial)
        raise


def _length(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _point(value) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(_length(part) for part in value)


def _corner(value) -> bool:
    return _point(value) or (isinstance(value, list) and len(value) == 4 and value[0] == "arc"
                             and all(_point(part) for part in value[1:]))


def _names(value) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(name, str) for name in value)


#: The form each recorded property takes in a record, as recording writes it.
FORMS = {
    "net": lambda value: isinstance(value, str) and bool(value),
    "uuid": lambda value: isinstance(value, str),
    "locked": lambda value: isinstance(value, bool),
    "layer": lambda value: isinstance(value, str) and bool(value),
    "layers": _names,
    "start": _point, "mid": _point, "end": _point, "at": _point,
    "width": _length, "drill": _length,
    "diameter": lambda value: isinstance(value, list) and bool(value) and _length(value[0]) and all(
        isinstance(part, list) and len(part) == 2 and isinstance(part[0], str) and _length(part[1]) for part in value[1:]),
    "outline": lambda value: isinstance(value, list) and bool(value) and all(
        isinstance(ring, list) and ring and all(_corner(corner) for corner in ring) for ring in value),
}


def read_record(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle, object_pairs_hook=board_check.unique_keys)
    except board_check.DuplicateKey as error:
        raise Unreadable(f"the record {path} gives the key '{error}' more than once in one object") from error
    except (OSError, ValueError) as error:
        raise Unreadable(f"the record {path} cannot be read ({error})") from error
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise Unreadable(f"{path} is not a locked-copper record (it does not say it is a {FORMAT})")
    if set(document) != set(RECORD_KEYS):
        raise Unreadable(f"the record {path} holds {', '.join(sorted(map(str, document)))}, where recording writes "
                         f"exactly {', '.join(sorted(RECORD_KEYS))}")
    board, classes, nets, items = (document[name] for name in ("board", "classes", "nets", "items"))
    if not isinstance(board, str) or not os.path.isabs(board):
        raise Unreadable(f"the record {path} does not name the board it was taken of by its full path")
    if not isinstance(classes, list) or not classes or not all(isinstance(name, str) and name for name in classes):
        raise Unreadable(f"the record {path} names no critical classes")
    problems = class_name_problems(classes)
    if problems:
        raise Unreadable(f"the record {path} names its classes in a form recording refuses "
                         f"({'; '.join(f'{name}: {why}' for name, why in problems)})")
    if not isinstance(nets, dict) or set(nets) != set(classes) or not all(
            isinstance(names, list) and all(isinstance(name, str) and name for name in names) for names in nets.values()):
        raise Unreadable(f"the record {path} does not give the nets of each of its classes, {', '.join(classes)}, "
                         "and of no other")
    if not isinstance(items, list):
        raise Unreadable(f"the record {path} holds no list of items")
    critical = set().union(*nets.values())
    for index, item in enumerate(items):
        kind = item.get("kind") if isinstance(item, dict) else None
        wanted = ("kind", "net", "uuid", "locked") + (KINDS[kind][1] if kind in KINDS else ())
        if kind not in KINDS or set(item) != set(wanted) or not all(FORMS[name](item[name]) for name in wanted[1:]):
            raise Unreadable(f"the record {path} item {index + 1} is not a track, arc, via or zone in the form recording writes")
        if item["net"] not in critical:
            raise Unreadable(f"the record {path} item {index + 1} is on the net {item['net']}, which none of its classes holds")
        if not item["locked"]:
            raise Unreadable(f"the record {path} item {index + 1} is not locked, where recording takes only locked items")
    return document


# --- Locking -------------------------------------------------------------------------


#: The child KiCad writes an item's (locked yes) immediately before, for each kind.
LOCK_BEFORE = {"track": ("layer",), "arc": ("layer",), "via": ("net",), "zone": ("layer", "layers")}


def forms_within(text: str, start: int, end: int) -> List[Tuple[object, int, int]]:
    """Every form inside the list written at text[start:end], each with its own offsets in `text`."""
    spans: List[Tuple[int, int, int]] = []
    forms = sexpr.parse(text[start + 1:end - 1], spans=spans)
    return [(form, start + 1 + first, start + 1 + last) for form, (first, last, _) in zip(forms, spans)]


def locked_text(text: str, path: str, critical: Set[str]) -> Tuple[str, List[dict], int]:
    """The board's text with every unlocked item on `critical` nets locked: (text, items locked, items already locked).

    Each lock is written where KiCad writes it, with the spacing the item's own
    children are written with, and nothing else in the text is touched.
    """
    start, end = text.index("("), text.rindex(")") + 1
    table = net_table(sexpr.parse_one(text))
    edits: List[Tuple[int, int, str]] = []
    changed, already = [], 0
    for node, first, last in forms_within(text, start, end):
        if sexpr.head(node) not in KIND_OF:
            continue
        try:
            item = read_item(node, table)
        except Unreadable as error:
            raise Unreadable(f"the board {path} cannot be read: {error}") from error
        if item["net"] not in critical:
            continue
        if item["locked"]:
            already += 1
            continue
        parts = forms_within(text, first, last)
        flag = [(at, to) for form, at, to in parts if sexpr.head(form) == "locked"]
        if flag:
            edits.append((flag[0][0], flag[0][1], "(locked yes)"))
        else:
            anchor = next((index for index, (form, _, _) in enumerate(parts)
                           if sexpr.head(form) in LOCK_BEFORE[item["kind"]]), None)
            if anchor is None or anchor == 0:
                raise Unreadable(f"the board {path} cannot be read: {describe(item)} has no "
                                 f"({' or '.join(LOCK_BEFORE[item['kind']])} ...) to write its lock before")
            at = parts[anchor][1]
            spacing = text[parts[anchor - 1][2]:at]
            edits.append((at, at, "(locked yes)" + spacing))
        changed.append(item)
    for at, to, replacement in sorted(edits, reverse=True):
        text = text[:at] + replacement + text[to:]
    return text, changed, already


def lock(board: str, project: str, classes: Sequence[str], kicad_cli: str, out) -> int:
    """Lock every track, arc, via and zone on the board's critical-class nets in the board file; the exit status."""
    refusals = [found for found in [open_in_editor(board)] if found is not None]
    why = own_project(board, project)
    if why is not None:
        refusals.append((project, why))
    if refusals:
        return refused(refusals, "REFUSED | the board was not changed", out)
    layout, refusals = named_classes(board, project, classes)
    if refusals:
        return refused(refusals, "REFUSED | the board was not changed", out)
    nets = members(kicad_cli, board, project, layout, classes)
    refusals = empty_classes(nets)
    if refusals:
        return refused(refusals, "REFUSED | the board was not changed", out)
    critical = set().union(*nets.values())
    try:
        with open(board, encoding="utf-8", newline="") as handle:
            text = handle.read()
        new, changed, already = locked_text(text, board, critical)
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise Unreadable(f"the board {board} cannot be read ({error})") from error
    expected = [dict(item, locked=item["locked"] or item["net"] in critical) for item in copper(layout, board)]
    if copper(sexpr.parse_one(new), board) != expected:
        raise Unreadable(f"locking {board} would change more than its critical items' locks, so it was not changed")
    if changed:
        handle, partial = tempfile.mkstemp(prefix=".locked-copper-", dir=os.path.dirname(os.path.abspath(board)))
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
                stream.write(new)
            shutil.copymode(board, partial)
            os.replace(partial, board)
        except BaseException:
            if os.path.exists(partial):
                os.remove(partial)
            raise
    for item in changed:
        print(f"LOCKED | {clean(describe(item))} | locked now", file=out)
    class_lines(classes, nets, out)
    print(f"RESULT | LOCKED | {len(changed)} item{'s' if len(changed) != 1 else ''} locked now and {already} already "
          f"locked, on {len(critical)} critical-class nets | {clean(board)}", file=out)
    return 0


# --- Confirming the rules ------------------------------------------------------------


def confirm(board: str, project: str, classes: Sequence[str], kicad_cli: str, out) -> int:
    """Ask KiCad whether it loads the board's custom rules file and which nets each class holds; the exit status."""
    why = own_project(board, project)
    if why is not None:
        return refused([(project, why)], "FAIL | nothing was confirmed", out)
    layout, refusals = named_classes(board, project, classes)
    if refusals:
        return refused(refusals, "FAIL | nothing was confirmed", out)
    rules = os.path.splitext(board)[0] + ".kicad_dru"
    try:
        with open(rules, encoding="utf-8", errors="replace") as handle:
            existing = handle.read()
    except FileNotFoundError:
        return refused([(rules, "the board has no custom rules file, so there is nothing for KiCad to load; write its "
                                "rules there, beginning with (version 1)")], "FAIL | nothing was confirmed", out, "RULES")
    except OSError as error:
        raise Unreadable(f"the custom rules file {rules} cannot be read ({error})") from error
    nonce = secrets.token_hex(8)
    net = board_check.marker_net(board_check.net_items(layout))
    with tempfile.TemporaryDirectory(prefix="locked-copper-") as work:
        shutil.copy2(board, os.path.join(work, "board.kicad_pcb"))
        shutil.copy2(project, os.path.join(work, "board.kicad_pro"))
        with open(os.path.join(work, "board.kicad_dru"), "w", encoding="utf-8") as handle:
            handle.write(existing + board_check.appended_rules(None, nonce, net))
        report, why = board_check.run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all",
                                              "board.kicad_pcb"], work)
        if report is None:
            raise Unreadable(f"KiCad could not check {board} with its rules: {why}")
        if not board_check.fired(report, board_check.marker_rule(nonce)):
            if board_check.cut_short(report):
                return refused([(rules, f"KiCad's report was cut short at its limit of {board_check.REPORT_LIMIT} "
                                        "assertion failures, the board's own assertion rules failing on that many "
                                        "items, so the marker showing it loaded the rules was dropped from the report; "
                                        "correct the items those rules fail on and confirm again")],
                               "FAIL | KiCad's report was cut short", out, "RULES")
            place, what = board_check.rejected_form(kicad_cli, work, "board.kicad_pcb",
                                                    os.path.join(work, "board.kicad_dru"), existing, nonce)
            return refused([(f"{rules} {place}", "KiCad did not load the board's custom rules file: it drops the whole "
                                                 f"file, without saying so, when any part of it is something it cannot "
                                                 f"parse, so none of its rules is in effect; {what}")],
                           "FAIL | KiCad does not load the board's custom rules", out, "RULES")
    nets = members(kicad_cli, board, project, layout, classes)
    class_lines(classes, nets, out)
    refusals = empty_classes(nets)
    if refusals:
        return refused(refusals, "FAIL | a named class holds no net", out, "EMPTY")
    print(f"RESULT | CONFIRMED | KiCad loads {clean(rules)} and places nets in each of {', '.join(classes)}", file=out)
    return 0


# --- Recording and comparing -------------------------------------------------------------


def inside(path: str, folder: str) -> bool:
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return os.path.commonpath([path, folder]) == folder


def design_folder(path: str, board: str) -> Optional[str]:
    """The design's folder `path` would sit in, at any depth, or None.

    That is the board's own folder, or any folder above `path` holding a
    project file, whichever design it belongs to.
    """
    own = os.path.dirname(os.path.realpath(board))
    if inside(path, own):
        return own
    folder = os.path.dirname(os.path.realpath(path))
    while True:
        try:
            if any(name.endswith(".kicad_pro") for name in os.listdir(folder)):
                return folder
        except OSError:
            pass
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def record(board: str, project: str, classes: Sequence[str], out_path: str, kicad_cli: str, out) -> int:
    """Record every track, arc, via and zone on the board's critical-class nets; the exit status."""
    refusals = [found for found in [open_in_editor(board)] if found is not None]
    folder = design_folder(out_path, board)
    if folder is not None:
        refusals.append((out_path, "the record is a working file and is never kept in a design's folder, where it could be "
                                   f"committed and copied as part of the design; {folder} holds a design's project file, "
                                   "so write the record outside it"))
    why = own_project(board, project)
    if why is not None:
        refusals.append((project, why))
    if refusals:
        return refused(refusals, "REFUSED | no record was written", out)
    layout, refusals = named_classes(board, project, classes)
    if refusals:
        return refused(refusals, "REFUSED | no record was written", out)
    items = copper(layout, board)
    nets = members(kicad_cli, board, project, layout, classes)
    refusals = empty_classes(nets)
    if refusals:
        return refused(refusals, "REFUSED | no record was written", out)
    critical = set().union(*nets.values())
    kept = [item for item in items if item["net"] in critical]
    loose = [item for item in kept if not item["locked"]]
    for item in loose:
        print(f"UNLOCKED | {clean(describe(item))} | every item on a critical-class net is locked before export; "
              "lock it and record again", file=out)
    if loose:
        print(f"RESULT | REFUSED | {len(loose)} of {len(kept)} critical-class items are not locked, so no record was written",
              file=out)
        return 1
    try:
        write_record(out_path, board, classes, nets, kept)
    except OSError as error:
        return refused([(out_path, f"the record cannot be written there ({error})")], "REFUSED | no record was written", out)
    class_lines(classes, nets, out)
    print(f"RESULT | RECORDED | {len(kept)} locked items on {len(critical)} critical-class nets | {clean(out_path)}", file=out)
    return 0


def compare(board: str, project: str, record_path: str, kicad_cli: str, out) -> int:
    """Compare the board's critical-class copper with the record; the exit status."""
    found = open_in_editor(board)
    if found is not None:
        return refused([found], "FAIL | the board is open in an editor, so nothing is taken as a pass", out, "OPEN")
    document = read_record(record_path)
    mismatches = []
    if document["board"] != os.path.realpath(board):
        mismatches.append((record_path, f"the record was taken of {document['board']}, not of {os.path.realpath(board)}; "
                                        "a board is compared only with its own record, so record this board afresh"))
    why = own_project(board, project)
    if why is not None:
        mismatches.append((project, why))
    classes = document["classes"]
    if mismatches:
        return refused(mismatches, f"FAIL | the board, project file and record given are not one board's, so nothing "
                                   f"in {', '.join(classes)} is taken as a pass", out, "MISMATCH")
    layout = read_layout(board)
    settings = read_project(project)
    defined = defined_classes(settings, layout)
    findings = [("MAINS", what, why) for what, why in mains_problems(settings, project, classes)]
    findings += [("UNDEFINED", netclass, "the record names this critical class and the design no longer defines it, so its "
                                        "nets' copper is no longer protected; restore the class, or record afresh")
                for netclass in classes if netclass not in defined]
    nets = members(kicad_cli, board, project, layout, classes)
    critical = set().union(*nets.values(), *document["nets"].values())
    current = [item for item in copper(layout, board) if item["net"] in critical]
    findings += compare_items(document["items"], current)
    for finding, item, detail in findings:
        print(f"{finding} | {clean(item)} | {clean(detail)}", file=out)
    if findings:
        print(f"RESULT | FAIL | {len(findings)} difference{'s' if len(findings) != 1 else ''} from the record of "
              f"{len(document['items'])} items in {', '.join(classes)}", file=out)
        return 1
    print(f"RESULT | PASS | all {len(document['items'])} recorded items present, locked and unchanged, and none added, "
          f"in {', '.join(classes)}", file=out)
    return 0


# --- Comparing the Mains-class copper of two boards ---------------------------------------


#: How much nearer than the stated distance copper may be read, in mm, before it counts as nearer: a floating-point remainder.
NEAR_TOLERANCE = 1e-6

#: The net class the mains-copper compare holds identical by default.
MAINS_CLASS = "Mains"


def mm_point(xy: List[int]) -> Tuple[float, float]:
    return (xy[0] / 1_000_000, xy[1] / 1_000_000)


def copper_shape(item: dict) -> Tuple[List[List[Tuple[float, float]]], float, bool]:
    """An item's copper as (lines or polygons, half width in mm, whether it is a polygon).

    A track is its centre line, an arc its centre line as straight pieces, a via
    a point, each with half its width or diameter; a zone is the polygons it is
    drawn as, with no width: its outline, not its fill, which KiCad recomputes.
    """
    kind = item["kind"]
    if kind == "pad":
        return [item["pad"].outline()], 0.0, True
    if kind == "track":
        return [[mm_point(item["start"]), mm_point(item["end"])]], item["width"] / 2_000_000, False
    if kind == "arc":
        line = board_geometry.arc_points(mm_point(item["start"]), mm_point(item["mid"]), mm_point(item["end"]))
        return [line], item["width"] / 2_000_000, False
    if kind == "via":
        return [[mm_point(item["at"])]], item["diameter"][0] / 2_000_000, False
    rings = []
    for ring in item["outline"]:
        corners: List[Tuple[float, float]] = []
        for corner in ring:
            if corner[0] == "arc":
                corners += board_geometry.arc_points(mm_point(corner[1]), mm_point(corner[2]), mm_point(corner[3]))[:-1]
            else:
                corners.append(mm_point(corner))
        rings.append(corners)
    return rings, 0.0, True


ALL_COPPER = "*"


def copper_layers(item: dict):
    """The copper layers an item has: a set of names, or ALL_COPPER for a through-hole pad and a via, which are on every one.

    A layer that carries no copper, such as a paste or mask aperture, is no layer of the item's copper.
    """
    if item["kind"] == "via":
        return ALL_COPPER
    if item["kind"] != "pad":
        return set(item_layers(item))
    layers = set()
    for layer in item["pad"].layers:
        if layer == "*.Cu":
            return ALL_COPPER
        if layer == "F&B.Cu":
            layers |= {"F.Cu", "B.Cu"}
        elif layer.endswith(".Cu"):
            layers.add(layer)
    return layers


def on_a_shared_layer(one: dict, other: dict) -> bool:
    """Whether two items have copper on one layer: a via and a through-hole pad are on every copper layer, a track or arc
    on its own, a zone on its layers, and a pad on the copper layers it has, never on a paste or mask layer."""
    first, second = copper_layers(one), copper_layers(other)
    if first == ALL_COPPER or second == ALL_COPPER:
        return bool(first) and bool(second)
    return bool(first & second)


def item_layers(item: dict) -> List[str]:
    return [item["layer"]] if "layer" in item else item["layers"]


def pieces(line: List[Tuple[float, float]]) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    return [(line[0], line[0])] if len(line) == 1 else list(zip(line, line[1:]))


def copper_box(item: dict) -> Tuple[float, float, float, float]:
    """(left, top, right, bottom) in mm of an item's copper, its width or diameter included: nothing of it lies outside."""
    lines, half, _ = copper_shape(item)
    xs = [point[0] for line in lines for point in line]
    ys = [point[1] for line in lines for point in line]
    return min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half


def boxes_apart(one: Tuple[float, float, float, float], other: Tuple[float, float, float, float]) -> float:
    """The least distance in mm between two boxes, 0 where they touch or overlap; never more than the copper's own gap."""
    return max(0.0, other[0] - one[2], one[0] - other[2], other[1] - one[3], one[1] - other[3])


def edges_near(rings: List[List[Tuple[float, float]]], box: Tuple[float, float, float, float], limit: float):
    """The sides of the polygons, each with its box, that lie within `limit` mm of a box."""
    found = []
    for ring in rings:
        for a, b in pieces(ring + ring[:1]):
            edge = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            if boxes_apart(edge, box) < limit:
                found.append((a, b, edge))
    return found


def polygons_gap(rings_a: List[List[Tuple[float, float]]], rings_b: List[List[Tuple[float, float]]], limit: float) -> float:
    """The least distance in mm between two sets of polygons where it is under `limit`, 0 where they touch or overlap, and
    `limit` where they are no nearer than that (the same as board_geometry.polygon_distance wherever that is under `limit`)."""
    for a in rings_a:
        for b in rings_b:
            if any(board_geometry.within(point, b) for point in a) or any(board_geometry.within(point, a) for point in b):
                return 0.0
    box_a = (min(p[0] for r in rings_a for p in r), min(p[1] for r in rings_a for p in r),
             max(p[0] for r in rings_a for p in r), max(p[1] for r in rings_a for p in r))
    box_b = (min(p[0] for r in rings_b for p in r), min(p[1] for r in rings_b for p in r),
             max(p[0] for r in rings_b for p in r), max(p[1] for r in rings_b for p in r))
    edges_a, edges_b = edges_near(rings_a, box_b, limit), edges_near(rings_b, box_a, limit)
    best = limit
    for a, b, box in edges_a:
        for c, d, other in edges_b:
            if boxes_apart(box, other) >= best:
                continue
            best = min(best, board_geometry.segment_distance(a, b, c, d))
            if best == 0.0:
                return 0.0
    return best


def copper_gap(one: dict, other: dict, limit: float = math.inf) -> float:
    """The least distance in mm between the copper of two items, 0 where they touch or overlap; where it is `limit` or
    more, any value of `limit` or more."""
    lines_a, half_a, is_poly_a = copper_shape(one)
    lines_b, half_b, is_poly_b = copper_shape(other)
    if is_poly_a and is_poly_b:
        return polygons_gap(lines_a, lines_b, limit)
    if is_poly_a or is_poly_b:
        rings, line, half = (lines_a, lines_b[0], half_b) if is_poly_a else (lines_b, lines_a[0], half_a)
        found = []
        for ring in rings:
            if any(board_geometry.within(point, ring) for point in line):
                return 0.0
            edges = pieces(ring + ring[:1])
            found.append(min(board_geometry.segment_distance(a, b, c, d) for a, b in pieces(line) for c, d in edges))
        return max(0.0, min(found) - half)
    gap = min(board_geometry.segment_distance(a, b, c, d) for a, b in pieces(lines_a[0]) for c, d in pieces(lines_b[0]))
    return max(0.0, gap - half_a - half_b)


#: What a pad is compared by in the mains compare, in the order a report names them. Pads are copper here, though the
#: locked-copper record, the views and the history do not hold them.
PAD_PROPERTIES = ("net", "layers", "at", "size", "angle", "shape")


def pad_items(layout: list) -> List[dict]:
    """Every pad of the layout as an item of kind pad, with the properties it is compared by.

    The pad of a copperless tooling hole holds no copper, so it is no item here; the recogniser is the board check's
    own (board_check.tooling_references), the one set its measures leave out. A fixing's pad, and a tooling-named
    footprint with a plated or ringed pad, stay items.
    """
    found = []
    empty_holes = set(board_check.tooling_references(layout))
    for pad in board_geometry.pads(layout):
        if pad.reference in empty_holes:
            continue
        if not any(layer.endswith(".Cu") for layer in pad.layers):
            continue
        found.append({"kind": "pad", "pad": pad, "net": pad.net, "uuid": "", "locked": True,
                      "layers": sorted(layer for layer in pad.layers if layer.endswith(".Cu")),
                      "at": [round(pad.centre[0] * 1_000_000), round(pad.centre[1] * 1_000_000)],
                      "size": [round(pad.size[0] * 1_000_000), round(pad.size[1] * 1_000_000)],
                      "angle": round(pad.angle, 6), "shape": pad.shape,
                      "name": f"{pad.reference or '?'} pad {pad.number or '(unnumbered)'}"})
    return found


def describe_pad(item: dict) -> str:
    return (f"pad [{item['net']}] {item['name']} at {where(item['at'])} mm, size "
            f"{mm(item['size'][0])} x {mm(item['size'][1])} mm on {' '.join(item['layers'])}")


def pad_findings(first: List[dict], second: List[dict]) -> List[Tuple[str, str, str]]:
    """How the second board's Mains-class pads depart from the first's, matched by part reference and pad number."""
    findings = []
    now = {}
    for item in second:
        now.setdefault(item["name"], []).append(item)
    for item in first:
        pool = now.get(item["name"])
        if not pool:
            findings.append(("MISSING", describe_pad(item), "is on a Mains-class net of the first board and not of the second"))
            continue
        twin = pool.pop(0)
        changed = [f"{name} {shown(name, item[name]) if name in ('at', 'layers') else item[name]} -> "
                   f"{shown(name, twin[name]) if name in ('at', 'layers') else twin[name]}"
                   for name in PAD_PROPERTIES if item[name] != twin[name]]
        if changed:
            findings.append(("CHANGED", describe_pad(item), "; ".join(changed)))
    for pool in now.values():
        for item in pool:
            findings.append(("ADDED", describe_pad(item), "is on a Mains-class net of the second board and not of the first"))
    return findings


#: The side in mm of a cell of the grid that finds the Mains-class copper near an item, never less than the distance.
GRID_CELL = 5.0


def cells(box: Tuple[float, float, float, float], size: float):
    """The grid cells a box covers."""
    for x in range(math.floor(box[0] / size), math.floor(box[2] / size) + 1):
        for y in range(math.floor(box[1] / size), math.floor(box[3] / size) + 1):
            yield x, y


def nearest_mains(items: List[dict], mains: List[dict], distance: float, indexed: bool = True) -> List[Tuple[dict, Optional[Tuple[float, dict]]]]:
    """For each item, the nearest of the `mains` items sharing a copper layer with it and nearer than `distance` mm, as
    (item, (gap, mains item)) or (item, None); the first of equally near items in `mains` order is the one named.

    `indexed` looks only at the mains items whose cells the item's box, grown by the distance, reaches; with False every
    mains item is looked at, which finds the same items and is the reference the indexed search is held to.
    """
    boxes = [copper_box(other) for other in mains]
    size = max(GRID_CELL, distance)
    grid: Dict[Tuple[int, int], List[int]] = {}
    if indexed:
        for index, box in enumerate(boxes):
            for cell in cells(box, size):
                grid.setdefault(cell, []).append(index)
    result = []
    for item in items:
        box = copper_box(item)
        if indexed:
            grown = (box[0] - distance, box[1] - distance, box[2] + distance, box[3] + distance)
            candidates = sorted({index for cell in cells(grown, size) for index in grid.get(cell, ())})
        else:
            candidates = range(len(mains))
        nearest = None
        for index in candidates:
            if boxes_apart(box, boxes[index]) >= distance or not on_a_shared_layer(item, mains[index]):
                continue
            gap = copper_gap(item, mains[index], distance)
            if nearest is None or gap < nearest[0]:
                nearest = (gap, mains[index])
        result.append((item, nearest if nearest is not None and nearest[0] < distance - NEAR_TOLERANCE else None))
    return result


def near_findings(items: List[dict], mains: List[dict], distance: float, indexed: bool = True) -> List[Tuple[str, str, str]]:
    """A NEAR finding for each of the items nearer than `distance` mm to Mains-class copper on a shared layer."""
    def shown_item(item: dict) -> str:
        return describe_pad(item) if item["kind"] == "pad" else describe(item)
    return [("NEAR", shown_item(item), f"is {mm(round(nearest[0] * 1_000_000))} mm from {shown_item(nearest[1])}, "
                                       f"nearer than {board_check.coordinate(distance)} mm")
            for item, nearest in nearest_mains(items, mains, distance, indexed) if nearest is not None]


def mains_copper_compare(before_board: str, before_project: str, after_board: str, after_project: str,
                         classes: Sequence[str], distance: float, kicad_cli: str) -> Tuple[List[Tuple[str, str, str]], int, int]:
    """Every way the second board's Mains-class copper departs from the first's, or lets low-voltage copper nearer than
    `distance` mm: ([(finding, item, detail)], Mains-class items on the first board, on the second).

    Raises Unreadable when a board or project cannot be read.
    """
    findings: List[Tuple[str, str, str]] = []
    layouts, nets = [], []
    for board, project in ((before_board, before_project), (after_board, after_project)):
        found = open_in_editor(board)
        if found is not None:
            findings.append(("OPEN", found[0], found[1]))
        layout, refusals = named_classes(board, project, classes)
        findings += [("REFUSED", what, why) for what, why in refusals]
        layouts.append((layout, board, project))
    if findings:
        return findings, 0, 0
    for layout, board, project in layouts:
        nets.append(set().union(*members(kicad_cli, board, project, layout, classes).values()))
    named = ", ".join(classes)
    for net in sorted(nets[0] ^ nets[1]):
        in_first = net in nets[0]
        findings.append(("CHANGED", f"net {net}",
                         f"is Mains-class on the {'first' if in_first else 'second'} board (in one of {named}) and not on the "
                         f"{'second' if in_first else 'first'} board (in none of {named})"))
    first = [item for item in copper(layouts[0][0], before_board, rule_areas=False) if item["net"] in nets[0]]
    second_all = copper(layouts[1][0], after_board, rule_areas=False)
    first_pads = [item for item in pad_items(layouts[0][0]) if item["net"] in nets[0]]
    second_pads = pad_items(layouts[1][0])
    second_all = second_all + second_pads
    second = [item for item in second_all if item["net"] in nets[1]]
    mains = nets[1]
    first_count = len(first) + len(first_pads)
    second_count = len(second)
    reword = {"MISSING": "is on a Mains-class net of the first board and not of the second",
              "ADDED": "is on a Mains-class net of the second board and not of the first",
              "UNLOCKED": "was locked on the first board and is not locked on the second"}
    for finding, item, detail in compare_items(first, [item for item in second if item["kind"] != "pad"]):
        findings.append((finding, item, reword.get(finding, detail)))
    findings += pad_findings(first_pads, [item for item in second if item["kind"] == "pad"])
    findings += near_findings([item for item in second_all if item["net"] not in nets[1]], second, distance)
    return findings, first_count, second_count


def mains_compare(args, kicad_cli: str, out) -> int:
    """Compare two boards' Mains-class copper and report in the format asked; the exit status."""
    if not distance_ok(args.distance):
        findings: List[Tuple[str, str, str]] = [("REFUSED", "--distance", f"{args.distance} is not a distance above zero in mm")]
        first = second = 0
    else:
        findings, first, second = mains_copper_compare(args.before_board, args.before_project, args.board, args.project,
                                                       args.classes or [MAINS_CLASS], args.distance, kicad_cli)
    failed = bool(findings)
    verdict = "FAIL" if failed else "PASS"
    detail = (f"{len(findings)} finding{'s' if len(findings) != 1 else ''}" if failed else
              f"all {first} Mains-class items identical on both boards and no low-voltage copper nearer than "
              f"{board_check.coordinate(args.distance)} mm" + (" (no Mains-class copper on either board)" if not first and not second else ""))
    if args.format == "json":
        print(json.dumps({"result": verdict, "detail": detail, "distance_mm": args.distance, "mains_items_first": first,
                          "mains_items_second": second,
                          "findings": [{"finding": f, "item": i, "detail": d} for f, i, d in findings]}, indent=2, sort_keys=True), file=out)
    else:
        for finding, item, why in findings:
            print(f"{finding} | {clean(item)} | {clean(why)}", file=out)
        print(f"RESULT | {verdict} | {detail}", file=out)
    return 1 if failed else 0


def distance_ok(distance) -> bool:
    return isinstance(distance, (int, float)) and distance > 0 and distance == distance and distance != float("inf")


#: What each command's result line says when its input cannot be read.
UNREAD_RESULT = {"confirm": "FAIL", "lock": "REFUSED", "record": "REFUSED", "compare": "FAIL", "mains-compare": "FAIL"}


def main(argv: Optional[List[str]] = None, out=sys.stdout) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--kicad-cli", default="kicad-cli", help="KiCad's command-line tool (default: kicad-cli on the search path)")
    commands = parser.add_subparsers(dest="command", required=True)
    confirming = commands.add_parser("confirm", help="confirm KiCad loads the board's rules and list each class's nets")
    locking = commands.add_parser("lock", help="lock every critical-class item in the board file, with the board closed")
    taking = commands.add_parser("record", help="record the critical-class copper before export")
    checking = commands.add_parser("compare", help="compare the imported board with the record")
    mains = commands.add_parser("mains-compare", help="compare two boards' Mains-class copper and low-voltage copper's distance from it")
    mains.add_argument("--before-board", required=True, help="the first layout file (.kicad_pcb), the one the second is held to")
    mains.add_argument("--before-project", required=True, help="the first layout's project file (.kicad_pro)")
    mains.add_argument("--distance", type=float, required=True, metavar="MM",
                       help="the least distance in mm low-voltage copper on the second board may be from Mains-class copper")
    mains.add_argument("--class", dest="classes", action="append", metavar="NAME",
                       help=f"a net class held identical, as the design names it; give each one (default: {MAINS_CLASS})")
    mains.add_argument("--format", choices=("text", "json"), default="text")
    for sub in (confirming, locking, taking):
        sub.add_argument("--class", dest="classes", action="append", required=True, metavar="NAME",
                         help="a critical net class, as the design names it; give each one")
    for sub in (confirming, locking, taking, checking, mains):
        sub.add_argument("--board", required=True, help="the layout file (.kicad_pcb)" + (", the second board, compared with the first" if sub is mains else ""))
        sub.add_argument("--project", required=True, help="the layout's project file (.kicad_pro)")
    for sub in (taking, checking):
        sub.add_argument("--record", required=True, help="the record: written by record, read by compare")
    args = parser.parse_args(argv)
    try:
        board_check.require_python()
        version = board_check.require_kicad(args.kicad_cli)
        with tempfile.TemporaryDirectory(prefix="locked-copper-kicad-") as home:
            board_check.KICAD_ENVIRONMENT = board_check.isolate_kicad(args.kicad_cli, version, home)
            try:
                if args.command == "confirm":
                    return confirm(args.board, args.project, args.classes, args.kicad_cli, out)
                if args.command == "lock":
                    return lock(args.board, args.project, args.classes, args.kicad_cli, out)
                if args.command == "record":
                    return record(args.board, args.project, args.classes, args.record, args.kicad_cli, out)
                if args.command == "mains-compare":
                    return mains_compare(args, args.kicad_cli, out)
                return compare(args.board, args.project, args.record, args.kicad_cli, out)
            finally:
                board_check.KICAD_ENVIRONMENT = None
    except Unreadable as error:
        if getattr(args, "format", "text") == "json":
            print(json.dumps({"result": UNREAD_RESULT[args.command], "detail": "the input cannot be read, so nothing is taken as a pass",
                              "findings": [{"finding": "UNREADABLE", "item": clean(str(error)), "detail": ""}]}, indent=2), file=out)
            return 1
        print(f"UNREADABLE | {clean(str(error))}", file=out)
        print(f"RESULT | {UNREAD_RESULT[args.command]} | the input cannot be read, so nothing is taken as a pass", file=out)
        return 1
    except CannotRun as error:
        print(f"CANNOT RUN | {clean(str(error))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
