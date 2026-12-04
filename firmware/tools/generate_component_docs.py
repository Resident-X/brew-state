#!/usr/bin/env python3
"""Regenerate the machine's component documents from the sources they draw on, and check them.

Four committed documents are built from committed templates: the component
specification, the controller I/O enumeration, and the two views cut from the
enumeration, the purchase list and the control-board electrical requirements
sheet. A template holds the authored wording. A marker in it is replaced by a
value another source holds, so that value has one home:

    {{param|FILE|NAME|FIELD}}   a declared parameter: FIELD is value, unit, kind,
                                spread, number (the value in its shortest form)
                                or scaled (a milli- unit's value in the unit)
    {{fw|FILE|SYMBOL|FIELD}}    a firmware line found by its symbol, a C #define
                                or `section:key` in an .ini file: FIELD is value,
                                number, hz (a period in milliseconds as a rate)
                                or line
    {{node|ID|FIELD}}           a requirement graph node, found by its id: title
                                or status
    {{device|SHOWN|LEADING}}    a device the machine has fitted: SHOWN is written,
                                and LEADING (SHOWN when left out) must be the
                                leading name of a bullet under the declared
                                configuration's "Already fitted" heading, ended
                                there by punctuation or the end of the bullet
    {{machine|HEADING|RE}}      a figure of the declared configuration: the first
                                group of RE in the section under HEADING
    {{section|HEADING}}         a section of the declared configuration, which must
                                be one of its headings
    {{part|FIELD}}              the controller part record: part, lcsc or pins
                                (how many port pins it lists)
    {{row|CHANNEL|COLUMN|RE}}   a value of the enumeration row whose channel
                                starts CHANNEL: the first group of RE in COLUMN
    {{count|CHANNEL+CHANNEL}}   the leading figures of those rows' Count cells,
                                added up
    {{path|SHOWN|TARGET}}       a cited path: SHOWN is written, and TARGET (SHOWN
                                when left out) must exist from the repository root
                                or the document's folder; its content is not read
    {{external|NAME}}           the name of a file that is not the repository's,
                                such as a vendor's header

The enumeration is rendered first and the row markers of the views read the
rendered enumeration. Every node id a document names, a bare `.Cn` after one
included, must resolve to a node file under specs/. A section of the declared
configuration cited as its file name followed by a section sign is written with
the section marker, so that the whole heading is held to it. A file name or a
path under the repository's folders in a template's own wording is refused: it is
written with the path marker, or with the external one. No marker may stand for a
blank.

Nothing is cached and no hash of an input is recorded: the check renders every
document again and compares the bytes. The requirement engine is not called, so
a reader holding only the repository, the task runner, Python and PyYAML can run
this.

Usage: generate_component_docs.py {regenerate,check,reads} [--root DIR] [--format {text,json}]
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import posixpath
import re
import sys
from decimal import Decimal, InvalidOperation

FOLDER = "docs/sunbeam-em7000"
ENUMERATION = f"{FOLDER}/controller-io.md"
#: Every generated document, the enumeration first because the views read it.
DOCUMENTS = (
    ENUMERATION,
    f"{FOLDER}/component-specification.md",
    f"{FOLDER}/controller-io-bom.csv",
    f"{FOLDER}/control-board-electrical-requirements.csv",
)
TEMPLATES = "firmware/tools/component_docs/"
REFERENCE_MACHINE = f"{FOLDER}/reference-machine.md"
PART_RECORD = "hardware/sunbeam-em7000/controller-part.yaml"
SPECS = "specs"
GENERATOR = "firmware/tools/generate_component_docs.py"
TESTS = "firmware/tools/tests/test_component_docs.py"

REGENERATE = "task docs:regenerate"
FITTED_HEADING = "Already fitted"

#: What a line on standard error begins with when a tool is missing, as the
#: board tools write it.
MISSING_TOOL = "CANNOT RUN |"

MARKER = re.compile(r"\{\{(.*?)\}\}(?!\})", re.DOTALL)
NODE_ID = re.compile(
    r"(?<![A-Za-z0-9_-])(?:DEL|SOL|REQ|OBL|DEC|DEF|JRN|OUT|PER|MS|TSK|RM|EVD|EV)"
    r"-[A-Z0-9]+(?:-[A-Z0-9]+)*(?:\.C\d+)?(?![A-Za-z0-9_-])"
)
CITED_ID = re.compile(f"(?P<full>{NODE_ID.pattern})|(?<![A-Za-z0-9])(?P<short>\\.C\\d+)(?![A-Za-z0-9_])")
CITED_SECTION = re.compile(
    re.escape(posixpath.basename(REFERENCE_MACHINE))
    + r"[`\"')\]]*(?:\([^()]*\))?(?:'s)?,?\s*§\s*"
)
CHAINED_SECTION = re.compile(r"(?:\s*\([^()]*\))?\s*[,;]?\s*(?:and\s+)?§\s*")
SECTION = "section "
#: A file name, or a path under the repository's folders, standing in a
#: template's own wording.
UNMARKED_PATH = re.compile(
    r"(?<![\w./\-])(?:(?:docs|firmware|hardware|specs|\.github)/[\w./\-]*"
    r"|(?:[\w.\-]+/)*\w[\w.\-]*\.(?:md|csv|ya?ml|json|toml|txt|pdf|declaration|params|limits|ini|py|sh"
    r"|c|h|ld|repl|resc|in|kicad_\w+)(?![\w/\-]))"
    r"|(?<=`)(?:[\w.\-]+/)+(?=`)"
)
DECLARATION = re.compile(
    r"^(?P<name>[^\s=@]+)(?:\s*=\s*(?P<value>\S+)(?:\s*~\s*(?P<spread>\S+))?"
    r"(?:\s+(?![@~])(?P<unit>\S+))?)?\s+@(?P<kind>\w+)(?:\s.*)?$"
)


class Problem(Exception):
    """A source that cannot give what a document draws from it.

    `kind` tells one failure from another for a reader of the JSON, `source` is
    the file or node it lies in, and the message names that source.
    """

    def __init__(self, kind: str, source: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.source = source
        self.message = message


class Sources:
    """The files under a repository root that the documents are drawn from.

    Every file whose content is read is remembered in `read`.
    """

    def __init__(self, root: str):
        self.root = root
        self.read: set[str] = set()
        self._texts: dict[str, str] = {}
        self._nodes: dict[str, list[str]] | None = None

    def full(self, path: str) -> str:
        return os.path.join(self.root, *path.split("/"))

    def text(self, path: str, what: str) -> str:
        """The text of a source, which must be there, readable, text and not empty."""
        self.read.add(path)
        if path not in self._texts:
            try:
                with open(self.full(path), "rb") as handle:
                    content = handle.read()
            except FileNotFoundError:
                raise Problem("source-missing", path, f"{what} {path} is missing") from None
            except OSError as error:
                raise Problem(
                    "source-unreadable", path,
                    f"{what} {path} cannot be read ({error.strerror or error})",
                ) from None
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as error:
                raise Problem(
                    "source-malformed", path, f"{what} {path} is malformed: it is not UTF-8 ({error.reason})"
                ) from None
            if not text.strip():
                raise Problem("source-empty", path, f"{what} {path} is empty")
            self._texts[path] = text
        return self._texts[path]

    def mapping(self, path: str, what: str) -> dict:
        """A YAML source that holds a mapping."""
        text = self.text(path, what)
        try:
            import yaml
        except ImportError:
            raise Problem(
                "tool-missing", path,
                f"PyYAML is needed to read {what} {path} and is not installed (pip install pyyaml)",
            ) from None
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as error:
            line = getattr(getattr(error, "problem_mark", None), "line", None)
            where = "" if line is None else f" at line {line + 1}"
            raise Problem(
                "source-malformed", path, f"{what} {path} is malformed: it is not YAML{where}"
            ) from None
        if not isinstance(data, dict):
            raise Problem("source-malformed", path, f"{what} {path} is malformed: it holds no mapping")
        return data

    def node_path(self, identifier: str) -> str:
        """Where the node of an id lives, found by its file name wherever it sits."""
        if self._nodes is None:
            if not os.path.isdir(self.full(SPECS)):
                raise Problem("source-missing", SPECS, f"the requirement graph folder {SPECS} is missing")
            found: dict[str, list[str]] = {}
            for directory, folders, names in os.walk(self.full(SPECS)):
                folders.sort()
                for name in sorted(names):
                    if name.endswith(".req.yaml"):
                        relative = os.path.relpath(os.path.join(directory, name), self.root)
                        found.setdefault(name[: -len(".req.yaml")], []).append(
                            relative.replace(os.sep, "/")
                        )
            self._nodes = found
        paths = self._nodes.get(identifier, [])
        if not paths:
            raise Problem(
                "node-unresolved", identifier,
                f"the cited node id {identifier} does not resolve: no {identifier}.req.yaml under {SPECS}/",
            )
        if len(paths) > 1:
            raise Problem(
                "source-malformed", identifier,
                f"the cited node id {identifier} is malformed: it names {len(paths)} files, {', '.join(paths)}",
            )
        return paths[0]

    def node(self, identifier: str) -> dict:
        path = self.node_path(identifier)
        data = self.mapping(path, "the graph node file")
        if data.get("id") != identifier:
            raise Problem(
                "source-malformed", path,
                f"the graph node file {path} is malformed: its id is not {identifier}",
            )
        return data

    def declaration(self, path: str, name: str) -> dict:
        """The account of one name in a parameter description or declaration."""
        found = []
        for number, line in enumerate(self.text(path, "the parameter declaration").split("\n"), 1):
            if not line.strip() or line.startswith("#"):
                continue
            match = DECLARATION.match(line.rstrip())
            if match is None:
                raise Problem(
                    "source-malformed", path,
                    f"the parameter declaration {path} is malformed at line {number}",
                )
            if match.group("name") == name:
                found.append(match.groupdict())
        if not found:
            raise Problem("value-absent", path, f"the parameter declaration {path} declares no {name}")
        if len(found) > 1:
            raise Problem(
                "source-malformed", path,
                f"the parameter declaration {path} is malformed: it declares {name} {len(found)} times",
            )
        return found[0]

    def symbol(self, path: str, symbol: str) -> tuple[str, int]:
        """The value written for a symbol in a firmware file, and the line it is on."""
        lines = self.text(path, "the firmware source").split("\n")
        found: list[tuple[str, int]] = []
        if path.endswith(".ini"):
            section, _, key = symbol.rpartition(":")
            current = ""
            for number, line in enumerate(lines, 1):
                header = re.match(r"^\[(.+)\]\s*$", line)
                if header:
                    current = header.group(1)
                    continue
                match = re.match(rf"^{re.escape(key)}\s*=\s*(.*?)\s*$", line)
                if match and current == section:
                    found.append((match.group(1), number))
        else:
            definition = re.compile(
                rf"^\s*#\s*define\s+{re.escape(symbol)}\s+(.*?)\s*(?:/\*.*|//.*)?$"
            )
            for number, line in enumerate(lines, 1):
                match = definition.match(line)
                if match:
                    found.append((match.group(1), number))
        if not found or not found[0][0]:
            raise Problem("symbol-absent", path, f"the cited firmware symbol {symbol} is absent from {path}")
        if len(found) > 1:
            raise Problem(
                "source-malformed", path,
                f"the firmware source {path} is malformed for a citation: it defines {symbol} "
                f"{len(found)} times",
            )
        return found[0]

    def section(self, name: str) -> str:
        """The text under one heading of the declared configuration, down to the
        next heading of its level or above."""
        lines = self.text(REFERENCE_MACHINE, "the declared configuration").split("\n")
        found: list[list[str]] = []
        level = 0
        for line in lines:
            heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
            if heading and level and len(heading.group(1)) <= level:
                level = 0
            if heading and heading.group(2) == name:
                level = len(heading.group(1))
                found.append([])
            elif level:
                found[-1].append(line)
        if len(found) != 1:
            raise Problem(
                "heading-missing", REFERENCE_MACHINE,
                f'the declared configuration {REFERENCE_MACHINE} has {len(found)} headings "{name}", not one',
            )
        return "\n".join(found[0])

    def headings(self) -> list[str]:
        text = self.text(REFERENCE_MACHINE, "the declared configuration")
        found = [match.strip() for match in re.findall(r"(?m)^#{1,6}\s+(.*)$", text)]
        if not found:
            raise Problem(
                "source-malformed", REFERENCE_MACHINE,
                f"the declared configuration {REFERENCE_MACHINE} is malformed: it holds no heading",
            )
        return found

    def fitted(self) -> list[str]:
        """The text of each bullet under the declared configuration's fitted heading."""
        text = self.text(REFERENCE_MACHINE, "the declared configuration")
        inside = False
        found = None
        for line in text.split("\n"):
            heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
            if heading:
                if len(heading.group(1)) <= 2:
                    inside = heading.group(2) == FITTED_HEADING
                    if inside:
                        found = []
            elif inside and line.startswith("- "):
                found.append(line[2:])
        if found is None:
            raise Problem(
                "heading-missing", REFERENCE_MACHINE,
                f'the declared configuration {REFERENCE_MACHINE} has no "{FITTED_HEADING}" heading',
            )
        return found

    def part(self) -> dict:
        record = self.mapping(PART_RECORD, "the controller part record")
        pins = record.get("pins")

        def malformed() -> Problem:
            return Problem(
                "source-malformed", PART_RECORD,
                f"the controller part record {PART_RECORD} is malformed: it must state part, lcsc and "
                "a list of pins, each as text",
            )

        if not ({"part", "lcsc", "pins"} <= set(record) and isinstance(pins, (list, type(None)))):
            raise malformed()
        entries = [("part", record["part"]), ("lcsc", record["lcsc"])]
        entries += [(f"pins, entry {number}", pin) for number, pin in enumerate(pins or [], 1)]
        if not pins:
            entries.append(("pins", None))
        for field, value in entries:
            if value is None or (isinstance(value, str) and not value.strip()):
                raise Problem(
                    "source-empty", PART_RECORD,
                    f"the controller part record {PART_RECORD} is empty in its field {field}",
                )
            if not isinstance(value, str):
                raise malformed()
        return {"part": record["part"], "lcsc": record["lcsc"], "pins": str(len(pins))}


def _plain(number: Decimal) -> str:
    if number == number.to_integral_value():
        return str(number.quantize(Decimal(1)))
    return format(number.normalize(), "f")


def _number(text: str, source: str, what: str) -> Decimal:
    try:
        number = Decimal(re.sub(r"(?<=[\d.])[fFuUlL]+$", "", text))
    except InvalidOperation:
        number = None
    if number is None or not number.is_finite():
        raise Problem("source-malformed", source, f"{what} in {source} is malformed: {text!r} is no number")
    return number


def table_rows(document: str) -> list[dict]:
    """The rows of every table of the enumeration whose first column is Channel."""
    rows: list[dict] = []
    header: list[str] | None = None
    for line in document.split("\n"):
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip()[1:-1].split("|")]
        if header is None:
            header = cells
        elif not all(set(cell) <= set("-: ") for cell in cells) and header[0] == "Channel":
            rows.append(dict(zip(header, cells)))
    return rows


class Renderer:
    """One document rendered from its template.

    `spans` holds, for every substitution, where its value landed in the output
    and what it was drawn from; `problems` every source that failed, each marker
    that met one leaving its own text in the output.
    """

    def __init__(self, sources: Sources, document: str, enumeration: str | None):
        self.sources = sources
        self.document = document
        self.template = TEMPLATES + posixpath.basename(document) + ".tmpl"
        self.enumeration = enumeration
        self.spans: list[tuple[int, int, str, str]] = []
        self.problems: list[Problem] = []
        self.output: str | None = None

    def render(self) -> "Renderer":
        try:
            template = self.sources.text(self.template, "the template")
        except Problem as problem:
            self.problems.append(problem)
            return self
        pieces: list[str] = []
        length = 0
        end = 0
        for match in MARKER.finditer(template):
            before = template[end:match.start()]
            pieces.append(before)
            length += len(before)
            end = match.end()
            try:
                value, source, locator = self.substitute(match.group(1).split("|"))
            except Problem as problem:
                self.problems.append(problem)
                value, source, locator = match.group(0), problem.source, match.group(1)
            self.spans.append((length, length + len(value), source, locator))
            pieces.append(value)
            length += len(value)
        rest = template[end:]
        pieces.append(rest)
        authored = MARKER.sub("\0", template)
        for braces, said in (("{{", "opened and not closed"), ("}}", "closed and not opened")):
            if braces in authored:
                self.problems.append(Problem(
                    "source-malformed", self.template,
                    f"the template {self.template} is malformed: a marker is {said}",
                ))
        for cited in dict.fromkeys(UNMARKED_PATH.findall(authored)):
            self.problems.append(Problem(
                "source-malformed", self.template,
                f"the template {self.template} is malformed: it cites {cited} without a path marker",
            ))
        self.output = "".join(pieces)
        self.verify_ids()
        self.verify_sections()
        return self

    def substitute(self, fields: list[str]) -> tuple[str, str, str]:
        """The value a marker stands for, the source it came from and where in it."""
        kind, arguments = fields[0], fields[1:]
        handler = getattr(self, f"marker_{kind}", None)
        counts = {"param": (3,), "fw": (3,), "node": (2,), "device": (1, 2), "part": (1,), "section": (1,),
                  "machine": (2,), "row": (3,), "count": (1,), "path": (1, 2), "external": (1,)}
        if handler is None or len(arguments) not in counts[kind] or not all(a.strip() for a in arguments):
            raise Problem(
                "source-malformed", self.template,
                f"the template {self.template} is malformed: {{{{{'|'.join(fields)}}}}} is no marker",
            )
        value, source, locator = handler(*arguments)
        if not value.strip():
            raise Problem(
                "value-absent", source,
                f"{source} gives a blank for {{{{{'|'.join(fields)}}}}}",
            )
        return value, source, locator

    def unknown_field(self, kind: str, field: str) -> Problem:
        return Problem(
            "source-malformed", self.template,
            f"the template {self.template} is malformed: a {kind} marker has no field {field}",
        )

    def marker_param(self, path: str, name: str, field: str):
        if field not in ("value", "unit", "kind", "spread", "number", "scaled"):
            raise self.unknown_field("param", field)
        account = self.sources.declaration(path, name)
        if field in ("number", "scaled"):
            written = account["value"]
        else:
            written = account[field]
        if written is None:
            raise Problem(
                "value-absent", path,
                f"the parameter declaration {path} gives {name} no {'value' if field in ('number', 'scaled') else field}",
            )
        if field == "number":
            written = _plain(_number(written, path, name))
        if field == "scaled":
            if not (account["unit"] or "").startswith("milli-"):
                raise Problem(
                    "source-malformed", path,
                    f"the parameter declaration {path} is malformed for a citation: {name} is not in a milli- unit",
                )
            written = _plain(_number(written, path, name) / 1000)
        return written, path, f"{name} {field}"

    def marker_fw(self, path: str, symbol: str, field: str):
        if field not in ("value", "number", "hz", "line"):
            raise self.unknown_field("fw", field)
        written, line = self.sources.symbol(path, symbol)
        if field == "line":
            written = str(line)
        elif field == "number":
            written = _plain(_number(written, path, symbol))
        elif field == "hz":
            period = _number(written, path, symbol)
            if period <= 0:
                raise Problem("source-malformed", path, f"{symbol} in {path} is malformed: it is no period")
            written = _plain(Decimal(1000) / period)
        return written, path, f"{symbol} {field}"

    def marker_node(self, identifier: str, field: str):
        if field not in ("title", "status"):
            raise self.unknown_field("node", field)
        value = self.sources.node(identifier).get(field)
        path = self.sources.node_path(identifier)
        if not isinstance(value, str) or not value.strip():
            raise Problem("value-absent", path, f"the graph node file {path} states no {field} for {identifier}")
        return value, path, f"{identifier} {field}"

    def marker_device(self, shown: str, leading: str | None = None):
        leading = leading or shown
        # The name ends at punctuation or the bullet's end: a longer name that
        # begins with it is another thing. A hyphen joins words unless spaced.
        named = re.compile(re.escape(leading) + r"(?=\s*$|\s*[^\w\s-]|\s+-)")
        if not any(named.match(bullet) for bullet in self.sources.fitted()):
            raise Problem(
                "device-not-fitted", REFERENCE_MACHINE,
                f'the device "{leading}" is not the leading name of a bullet under "{FITTED_HEADING}" '
                f"in {REFERENCE_MACHINE}",
            )
        return shown, REFERENCE_MACHINE, f'device "{leading}"'

    def one_value(self, kind: str, pattern: str, text: str, source: str, where: str) -> str:
        """The one value the single group of a pattern finds in a text."""
        try:
            expression = re.compile(pattern)
        except re.error:
            expression = None
        if expression is None or expression.groups != 1:
            raise self.unknown_field(kind, f"{pattern!r} (one group is needed)")
        values = {match.group(1) for match in expression.finditer(text)}
        if len(values) != 1:
            raise Problem(
                "value-absent", source, f"{where} gives {len(values)} values for {pattern!r}, not one",
            )
        return values.pop()

    def marker_machine(self, heading: str, pattern: str):
        value = self.one_value(
            "machine", pattern, self.sources.section(heading), REFERENCE_MACHINE,
            f'the section "{heading}" of the declared configuration {REFERENCE_MACHINE}',
        )
        return value, REFERENCE_MACHINE, f'section "{heading}"'

    def marker_section(self, name: str):
        heading = " ".join(name.split())
        if heading not in self.sources.headings():
            raise Problem(
                "heading-missing", REFERENCE_MACHINE,
                f'{self.document} cites "§ {heading}", which is no heading of {REFERENCE_MACHINE}',
            )
        return name, REFERENCE_MACHINE, SECTION + heading

    def marker_part(self, field: str):
        if field not in ("part", "lcsc", "pins"):
            raise self.unknown_field("part", field)
        return self.sources.part()[field], PART_RECORD, field

    def row(self, channel: str, column: str) -> str:
        if self.enumeration is None:
            raise Problem(
                "source-missing", ENUMERATION,
                f"the enumeration {ENUMERATION} could not be rendered, so its row {channel!r} cannot be read",
            )
        found = [row for row in table_rows(self.enumeration) if row.get("Channel", "").startswith(channel)]
        if len(found) != 1:
            raise Problem(
                "row-missing", ENUMERATION,
                f"the enumeration {ENUMERATION} has {len(found)} rows whose channel starts {channel!r}, not one",
            )
        if column not in found[0]:
            raise Problem(
                "value-absent", ENUMERATION,
                f"the row {channel!r} of the enumeration {ENUMERATION} has no column {column!r}",
            )
        return found[0][column]

    def marker_row(self, channel: str, column: str, pattern: str):
        if self.document == ENUMERATION:
            raise Problem(
                "source-malformed", self.template,
                f"the template {self.template} is malformed: the enumeration cannot draw from its own rows",
            )
        value = self.one_value(
            "row", pattern, self.row(channel, column), ENUMERATION,
            f"the {column} cell of row {channel!r} of the enumeration {ENUMERATION}",
        )
        return value, ENUMERATION, f'row "{channel}", column {column}'

    def marker_count(self, channels: str):
        total = 0
        for channel in channels.split("+"):
            cell = self.row(channel, "Count")
            figure = re.match(r"\d+", cell)
            if figure is None:
                raise Problem(
                    "value-absent", ENUMERATION,
                    f"the Count cell of row {channel!r} of the enumeration {ENUMERATION} starts with no figure",
                )
            total += int(figure.group(0))
        return str(total), ENUMERATION, f'row "{channels}", column Count'

    def marker_path(self, shown: str, target: str | None = None):
        target = target or shown
        folder = posixpath.dirname(self.document)
        for candidate in (target, posixpath.join(folder, target)):
            if os.path.exists(self.sources.full(candidate)):
                return shown, candidate, "cited path"
        raise Problem("path-missing", target, f"the cited path {target} does not exist")

    def marker_external(self, name: str):
        return name, self.template, "external file name"

    def verify_ids(self) -> None:
        """Every node id the document names resolves, a bare .Cn after an id included."""
        parent = None
        cited: list[str] = []
        for match in CITED_ID.finditer(self.output):
            if match.group("full"):
                identifier = match.group("full")
                parent = identifier.split(".")[0]
            elif parent:
                identifier = parent + match.group("short")
            else:
                continue
            if identifier not in cited:
                cited.append(identifier)
        for identifier in cited:
            try:
                self.sources.node(identifier)
            except Problem as problem:
                if all(problem.message != other.message for other in self.problems):
                    self.problems.append(problem)

    def verify_sections(self) -> None:
        """Every cited section of the declared configuration is written with its marker."""
        marked = {span[0] for span in self.spans if span[3].startswith((SECTION, "section|"))}
        for match in CITED_SECTION.finditer(self.output):
            position = match.end()
            while position in marked:
                end = next(span[1] for span in self.spans if span[0] == position)
                chained = CHAINED_SECTION.match(self.output, end)
                if chained is None:
                    break
                position = chained.end()
            else:
                cited = " ".join(self.output[position:position + 50].split())
                self.problems.append(Problem(
                    "source-malformed", self.template,
                    f'the template {self.template} is malformed: it cites "§ {cited}" of '
                    f"{REFERENCE_MACHINE} without a section marker",
                ))


def render_all(sources: Sources, documents: tuple[str, ...] = DOCUMENTS) -> list[Renderer]:
    enumeration = None
    rendered = []
    for document in documents:
        renderer = Renderer(sources, document, enumeration).render()
        if document == ENUMERATION:
            enumeration = renderer.output
        rendered.append(renderer)
    return rendered


def differences(committed: str, renderer: Renderer) -> list[dict]:
    """Where the committed text parts from the rendered one, and what each difference was drawn from.

    A difference that falls in a substituted value names that value's source;
    one in the authored wording names the template.
    """
    new = renderer.output
    old_lines, new_lines = committed.splitlines(True), new.splitlines(True)
    offsets = [0]
    for line in new_lines:
        offsets.append(offsets[-1] + len(line))
    found: list[dict] = []
    seen = set()
    outer = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in outer.get_opcodes():
        if tag == "equal":
            continue
        old = re.findall(r"\w+|\W", "".join(old_lines[i1:i2]))
        fresh = re.findall(r"\w+|\W", "".join(new_lines[j1:j2]))
        starts = [offsets[j1]]
        for token in fresh:
            starts.append(starts[-1] + len(token))
        inner = difflib.SequenceMatcher(None, old, fresh, autojunk=False)
        for what, a1, a2, b1, b2 in inner.get_opcodes():
            if what == "equal":
                continue
            start, end = starts[b1], starts[b2]
            if start < end:
                touched = [span for span in renderer.spans if span[0] < end and start < span[1]]
            else:
                touched = [span for span in renderer.spans if span[0] <= start <= span[1]]
            drawn = [(span[2], span[3]) for span in touched] or [(renderer.template, "authored wording")]
            line = new.count("\n", 0, start) + 1
            for source, locator in drawn:
                if (line, source, locator) in seen:
                    continue
                seen.add((line, source, locator))
                found.append({
                    "line": line,
                    "source": source,
                    "locator": locator,
                    "committed": "".join(old[max(a1 - 6, 0):a2 + 6]),
                    "regenerated": "".join(fresh[max(b1 - 6, 0):b2 + 6]),
                })
    return found


def run(root: str, write: bool) -> dict:
    """Render every document and compare it with the committed one, writing it when asked.

    Nothing is written when any source fails, so a regeneration never leaves
    some documents new and others old.
    """
    sources = Sources(root)
    rendered = render_all(sources)
    failed = any(renderer.problems for renderer in rendered)
    report = {"verdict": "pass", "command": REGENERATE, "documents": [], "errors": []}
    pending = []
    for renderer in rendered:
        entry = {"document": renderer.document, "status": "current", "differences": [],
                 "command": REGENERATE}
        report["documents"].append(entry)
        for problem in renderer.problems:
            report["errors"].append({
                "kind": problem.kind, "document": renderer.document, "source": problem.source,
                "message": problem.message, "command": REGENERATE,
            })
        if renderer.problems:
            entry["status"] = "error"
            continue
        committed = None
        try:
            with open(sources.full(renderer.document), "rb") as handle:
                committed = handle.read()
        except FileNotFoundError:
            pass
        except OSError as error:
            report["errors"].append({
                "kind": "source-unreadable", "document": renderer.document, "source": renderer.document,
                "message": f"the committed document {renderer.document} cannot be read "
                           f"({error.strerror or error})",
                "command": REGENERATE,
            })
            entry["status"] = "error"
            failed = True
            continue
        fresh = renderer.output.encode("utf-8")
        if committed == fresh:
            continue
        if committed is None:
            entry["status"] = "missing"
            entry["differences"] = [{
                "line": 1, "source": renderer.template, "locator": "the whole document",
                "committed": "", "regenerated": "",
            }]
        else:
            entry["status"] = "differs"
            entry["differences"] = differences(committed.decode("utf-8", "replace"), renderer)
        pending.append((entry, sources.full(renderer.document), fresh))
    if write and not failed:
        for entry, path, fresh in pending:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as handle:
                    handle.write(fresh)
                entry["status"] = "written"
            except OSError as error:
                entry["status"] = "error"
                failed = True
                report["errors"].append({
                    "kind": "document-unwritable", "document": entry["document"],
                    "source": entry["document"],
                    "message": f"the document {entry['document']} cannot be written "
                               f"({error.strerror or error})",
                    "command": REGENERATE,
                })
    if failed or (pending and not write):
        report["verdict"] = "fail"
    return report


def reads(root: str) -> tuple[list[str], dict]:
    """Every file the generator reads, a folder read whole ending in a slash, and the report.

    The listing is whole only when the report holds no error: a source that
    fails may hide what would have been read after it, or a cited path may be
    gone.
    """
    sources = Sources(root)
    rendered = render_all(sources)
    report = {"verdict": "pass", "command": REGENERATE, "documents": [], "errors": [
        {"kind": problem.kind, "document": renderer.document, "source": problem.source,
         "message": problem.message, "command": REGENERATE}
        for renderer in rendered for problem in renderer.problems
    ]}
    if report["errors"]:
        report["verdict"] = "fail"
    listed = set(sources.read) | set(DOCUMENTS) | {TEMPLATES, GENERATOR, TESTS, REFERENCE_MACHINE, PART_RECORD}
    return sorted(listed), report


def as_text(action: str, report: dict) -> str:
    lines = []
    for error in report["errors"]:
        lines.append(f"ERROR [{error['kind']}] {error['document']}")
        lines.append(f"    source: {error['source']}")
        lines.append(f"    {error['message']}")
        lines.append(f"    once the source is put right, regenerate with: {error['command']}")
    for entry in report["documents"]:
        if entry["status"] in ("current", "error"):
            continue
        said = {"differs": "DIFFERS from regenerated output", "missing": "is MISSING",
                "written": "was REGENERATED"}[entry["status"]]
        lines.append(f"{entry['document']} {said}")
        for difference in entry["differences"]:
            lines.append(f"    line {difference['line']}: from {difference['source']} ({difference['locator']})")
            if entry["status"] != "missing":
                lines.append(f"        was:         {difference['committed']!r}")
                lines.append(f"        regenerated: {difference['regenerated']!r}")
        lines.append(f"    regenerate with: {entry['command']}")
    if action == "check":
        if report["verdict"] == "pass":
            lines.append(f"PASSED: {len(report['documents'])} document(s) match regenerated output.")
        else:
            lines.append(f"FAILED: the component documents do not match their sources. Regenerate with: {report['command']}")
    else:
        if report["verdict"] == "pass":
            written = sum(entry["status"] == "written" for entry in report["documents"])
            lines.append(f"PASSED: {written} of {len(report['documents'])} document(s) regenerated; the rest were current.")
        elif any(entry["status"] == "written" for entry in report["documents"]):
            lines.append(f"FAILED: not every document could be regenerated. Run again: {report['command']}")
        else:
            lines.append(f"FAILED: nothing was written. Put the sources right, then run: {report['command']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("regenerate", "check", "reads"))
    parser.add_argument("--root", default=os.getcwd(), help="the repository root (default: here)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    arguments = parser.parse_args(argv)
    if arguments.action == "reads":
        listed, report = reads(arguments.root)
        # A listing that cannot be whole is not printed: a part of it must not be
        # read as the whole.
        if arguments.format == "json":
            print(json.dumps(report if report["errors"] else {**report, "reads": listed}, indent=2))
        elif report["errors"]:
            print(as_text("check", report), file=sys.stderr)
        else:
            print("\n".join(listed))
    else:
        report = run(arguments.root, write=arguments.action == "regenerate")
        print(json.dumps(report, indent=2) if arguments.format == "json" else as_text(arguments.action, report))
    for message in sorted({e["message"] for e in report["errors"] if e["kind"] == "tool-missing"})[:1]:
        print(f"{MISSING_TOOL} {message}", file=sys.stderr)
    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
