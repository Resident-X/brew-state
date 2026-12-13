#!/usr/bin/env python3
"""Fail when the declared load-draw figures are not usable, and carry them into a build.

The trip is the rise in the aggregate mains current that counts as a load
drawing while every load is commanded off. It is data rather than a constant in
the source, so a lower figure set at bring-up is a data edit and no code change.
What that costs is that the compiler no longer sees where the figure came from,
so this reads the declaration and refuses one that is missing, written twice,
written in another unit or not as a whole number, without an origin and an
account behind it, not above zero, or above the 50 mA the detection is required
to meet.

The declaration may also carry `load-draw-ceiling`, the absolute contact-open
reading set when the built board is brought up, at or above which a switch-on is
refused whatever the stored baseline says. It is optional: a declaration that
does not carry it declares none, and the build then compiles no ceiling in. Where
it is written it is held to the same rules as the trip, bar the 50 mA limit,
which is a limit on a rise and not on a reading.

With --header it also writes the figures as C definitions, which is how every
build takes them in. The same limit on the trip is held again where it is
compiled in, so a header written by anything but this is refused too.

Usage: check_load_draw_declaration.py --include-dir <dir> --declaration <file>
                                      [--header <file>]
"""

from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from check_parameter_origins import load_vocabulary  # noqa: E402

PREFIX = "check_load_draw_declaration"

#: The one figure the declaration carries, and the unit it is written in.
NAME = "load-draw-trip"
UNIT = "milli-a"

#: The highest trip the detection is required to meet, in milliamps.
CEILING_MILLIAMPS = 50

#: The definition the figure is compiled in as.
MACRO = "LOAD_DRAW_TRIP_MILLIAMPS"

#: The optional absolute threshold, and the definition it is compiled in as,
#: which is written only where it is declared.
CEILING_NAME = "load-draw-ceiling"
CEILING_MACRO = "LOAD_DRAW_CEILING_MILLIAMPS"

_WHOLE_NUMBER = re.compile(r"^[0-9]+$")


def read_figures(
    path: str, origin_words: frozenset[str]
) -> tuple[tuple[int, int | None] | None, list[str]]:
    """The declared trip and the declared ceiling (None where there is none), or
    None with everything wrong with the declaration."""
    problems: list[str] = []
    values: dict[str, list[int]] = {NAME: [], CEILING_NAME: []}
    lines_naming: dict[str, int] = {NAME: 0, CEILING_NAME: 0}

    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.read().splitlines()

    for number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, equals, rest = line.partition("=")
        name = name.strip()
        if not equals or name not in values:
            problems.append(
                f"{path}:{number}: '{line}' is not a '{NAME}' or '{CEILING_NAME}' line"
            )
            continue
        lines_naming[name] += 1
        value, marker, account = rest.partition("@")
        words = value.split()
        if len(words) != 2 or words[1] != UNIT:
            problems.append(
                f"{path}:{number}: '{name}' is written '{value.strip()}', not a figure in {UNIT}"
            )
            continue
        if not _WHOLE_NUMBER.match(words[0]):
            problems.append(f"{path}:{number}: '{words[0]}' is not a whole number of {UNIT}")
            continue
        origin = account.split()
        if not marker or not origin or origin[0] not in origin_words or not origin[1:]:
            problems.append(
                f"{path}:{number}: '{name}' needs an origin, one of {sorted(origin_words)}, "
                "and an account of what the figure was arrived at from"
            )
            continue
        figure = int(words[0])
        if figure < 1:
            what = "a trip" if name == NAME else "a ceiling"
            problems.append(f"{path}:{number}: {what} of {figure} {UNIT} counts no rise at all")
        elif name == NAME and figure > CEILING_MILLIAMPS:
            problems.append(
                f"{path}:{number}: a trip of {figure} {UNIT} is above the {CEILING_MILLIAMPS} "
                f"{UNIT} the detection is required to meet"
            )
        else:
            values[name].append(figure)

    if lines_naming[NAME] == 0:
        problems.append(f"{path}: '{NAME}' is declared nowhere")
    for name, count in lines_naming.items():
        if count > 1:
            problems.append(f"{path}: '{name}' is declared {count} times")

    if problems:
        return None, problems
    ceiling = values[CEILING_NAME][0] if values[CEILING_NAME] else None
    return (values[NAME][0], ceiling), []


def write_header(path: str, figure: int, ceiling: int | None, source: str) -> None:
    text = (
        "/* Generated. Do not edit, and do not check in.\n"
        f" * From {os.path.basename(source)}. */\n"
        f"#define {MACRO} {figure}\n"
    )
    if ceiling is not None:
        text += f"#define {CEILING_MACRO} {ceiling}\n"
    existing = None
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as handle:
            existing = handle.read()
    # Written only when it differs, so an unchanged figure rebuilds nothing.
    if existing != text:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-dir", required=True, help="where the seam's headers live")
    parser.add_argument("--declaration", required=True, help="the declaration to read")
    parser.add_argument("--header", help="the C header to write the figure into")
    args = parser.parse_args(argv)

    vocabulary, problems = load_vocabulary(args.include_dir)
    if vocabulary is None:
        for problem in problems:
            print(f"{PREFIX}: {problem}", file=sys.stderr)
        return 2
    if not os.path.isfile(args.declaration):
        print(f"{PREFIX}: there is no declaration at {args.declaration}", file=sys.stderr)
        return 2

    figures, problems = read_figures(args.declaration, vocabulary.words)
    if figures is None:
        print(f"{PREFIX}: the load-draw declaration is refused", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    figure, ceiling = figures
    if args.header:
        write_header(args.header, figure, ceiling, args.declaration)
    else:
        print(f"{PREFIX}: the load-draw trip is {figure} {UNIT}")
        if ceiling is not None:
            print(f"{PREFIX}: the load-draw ceiling is {ceiling} {UNIT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
