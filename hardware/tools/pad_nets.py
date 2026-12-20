#!/usr/bin/env python3
"""The pad-net comparison: which net every pad of a design is on, and whether any pad changed net between two versions.

A change that moves parts, swaps a footprint or re-ends copper must leave every
pin on the net it was on. Diffing two layout files cannot show that: a moved
part rewrites every coordinate of its pads, and a net is written as a name
beside each pad, not as a list a reader can compare. This command reads each
pad's net directly and compares the two lists, pad by pad.

    pad_nets.py export  --design FILE [--format text|json]
    pad_nets.py compare --before FILE --after FILE [--format text|json]

A FILE is a KiCad layout (.kicad_pcb), whose pads carry their nets, or a
netlist KiCad's own exporter writes from a schematic (`kicad-cli sch export
netlist`, the KiCad S-expression format), whose nets list the pins they join.
A pad is named REFERENCE.NUMBER; a footprint with several pads of one number
(a thermal pad, a jumper) gives that pad every net its pads carry; a pad on no
net reads as the empty net. Positions, sizes and footprints are not compared,
so a part that moved or changed footprint with every pin on its net compares
the same. The two files of a comparison may be of different kinds.

`export` lists each pad and its net, one line each, sorted by reference and pad
number. `compare` lists each pad whose net differs, each pad only one version
has, and ends with one RESULT line.

Exit status: 0 when the comparison finds no pad changed, added or removed (and
always for `export`), 1 when it finds one, 2 when a file cannot be read.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sexpr  # noqa: E402


class CannotRun(Exception):
    """A file that cannot be read as a layout or a netlist."""


Nets = Dict[str, Tuple[str, ...]]


def natural(text: str):
    """A sort key that orders R2 before R10 and pad 2 before pad 10."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]


def read_tree(path: str) -> list:
    try:
        with open(path, encoding="utf-8") as handle:
            return sexpr.parse_one(handle.read())
    except (OSError, UnicodeDecodeError, sexpr.SexprError) as error:
        raise CannotRun(f"{path} cannot be read ({error})") from error


def text_of(node: Optional[list], index: int = 1) -> str:
    return str(node[index]) if node is not None and len(node) > index else ""


def layout_nets(tree: list, path: str) -> Nets:
    """Each pad of a layout and the nets it carries."""
    names = {}
    for node in sexpr.children(tree, "net"):
        if len(node) > 2:
            names[text_of(node)] = text_of(node, 2)
    found: Dict[str, set] = {}
    for footprint in sexpr.children(tree, "footprint"):
        reference = ""
        for prop in sexpr.children(footprint, "property"):
            if text_of(prop) == "Reference":
                reference = text_of(prop, 2)
        if not reference:
            reference = next((text_of(t, 2) for t in sexpr.children(footprint, "fp_text") if text_of(t) == "reference"), "")
        if not reference:
            raise CannotRun(f"{path} holds a footprint with no reference")
        for pad in sexpr.children(footprint, "pad"):
            number = text_of(pad)
            if not number:
                continue
            net = sexpr.child(pad, "net")
            if net is None:
                name = ""
            elif len(net) > 2:
                name = text_of(net, 2)
            else:
                # KiCad 10 writes the net name alone; earlier versions write a number and the name
                value = text_of(net)
                name = names.get(value, value)
            nets = found.setdefault(f"{reference}.{number}", set())
            if name:
                nets.add(name)
    return {pad: tuple(sorted(nets)) for pad, nets in found.items()}


def netlist_nets(tree: list, path: str) -> Nets:
    """Each pin a schematic netlist names and the nets it is on."""
    nets = sexpr.child(tree, "nets")
    if nets is None:
        raise CannotRun(f"{path} is a netlist with no (nets ...)")
    found: Dict[str, set] = {}
    for net in sexpr.children(nets, "net"):
        name = text_of(sexpr.child(net, "name"))
        for node in sexpr.children(net, "node"):
            reference, pin = text_of(sexpr.child(node, "ref")), text_of(sexpr.child(node, "pin"))
            if not reference or not pin:
                raise CannotRun(f"{path} has a node of net {name!r} with no reference or pin")
            found.setdefault(f"{reference}.{pin}", set()).add(name)
    return {pad: tuple(sorted(names)) for pad, names in found.items()}


def read_nets(path: str) -> Nets:
    tree = read_tree(path)
    head = sexpr.head(tree)
    if head == "kicad_pcb":
        return layout_nets(tree, path)
    if head == "export":
        return netlist_nets(tree, path)
    raise CannotRun(f"{path} begins ({head or '?'} ...), neither a KiCad layout (kicad_pcb) nor a KiCad netlist (export)")


def shown(nets: Tuple[str, ...]) -> str:
    return " + ".join(nets) if nets else "(no net)"


def compare(before: Nets, after: Nets) -> dict:
    changed = [{"pad": pad, "before": list(before[pad]), "after": list(after[pad])}
               for pad in sorted(set(before) & set(after), key=natural) if before[pad] != after[pad]]
    removed = [{"pad": pad, "before": list(before[pad])} for pad in sorted(set(before) - set(after), key=natural)]
    added = [{"pad": pad, "after": list(after[pad])} for pad in sorted(set(after) - set(before), key=natural)]
    return {"pads_before": len(before), "pads_after": len(after), "changed": changed, "removed": removed, "added": added,
            "same": not (changed or removed or added)}


def run(argv: Optional[Sequence[str]] = None, out=sys.stdout) -> int:
    parser = argparse.ArgumentParser(description="Each pad's net in a layout or netlist, and whether any pad changed net between two.")
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="list each pad and its net")
    export.add_argument("--design", required=True, help="a KiCad layout (.kicad_pcb) or a KiCad netlist")
    export.add_argument("--format", choices=("text", "json"), default="text")
    both = commands.add_parser("compare", help="compare each pad's net between two versions")
    both.add_argument("--before", required=True, help="the earlier layout or netlist")
    both.add_argument("--after", required=True, help="the later layout or netlist")
    both.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            nets = read_nets(args.design)
            if args.format == "json":
                json.dump({"design": args.design, "pads": {pad: list(nets[pad]) for pad in sorted(nets, key=natural)}}, out, indent=1)
                out.write("\n")
            else:
                for pad in sorted(nets, key=natural):
                    out.write(f"PAD | {pad} | {shown(nets[pad])}\n")
                out.write(f"RESULT | LISTED | {len(nets)} pads of {args.design}\n")
            return 0
        result = compare(read_nets(args.before), read_nets(args.after))
    except CannotRun as error:
        if getattr(args, "format", "text") == "json":
            json.dump({"cannot_run": str(error)}, out)
            out.write("\n")
        else:
            out.write(f"CANNOT RUN | {error}\n")
        return 2
    if args.format == "json":
        json.dump(dict(result, before=args.before, after=args.after), out, indent=1)
        out.write("\n")
    else:
        for item in result["changed"]:
            out.write(f"CHANGED | {item['pad']} | {shown(tuple(item['before']))} -> {shown(tuple(item['after']))}\n")
        for item in result["removed"]:
            out.write(f"REMOVED | {item['pad']} | was on {shown(tuple(item['before']))}\n")
        for item in result["added"]:
            out.write(f"ADDED | {item['pad']} | on {shown(tuple(item['after']))}\n")
        if result["same"]:
            out.write(f"RESULT | SAME | every one of {result['pads_after']} pads is on the net it was on\n")
        else:
            out.write(f"RESULT | DIFFERENT | {len(result['changed'])} pads changed net, {len(result['removed'])} removed, "
                      f"{len(result['added'])} added, of {result['pads_before']} pads before and {result['pads_after']} after\n")
    return 0 if result["same"] else 1


if __name__ == "__main__":
    sys.exit(run())
