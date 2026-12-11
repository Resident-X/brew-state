#!/usr/bin/env python3
"""The pre-order check: every board design in the repository, through KiCad's own rule checks.

A board design is a KiCad project file together with the schematic and layout
beside it, and the check finds every one git tracks, wherever it sits, so a
design is checked because it exists rather than because a list names it. Each
is put through KiCad's own command-line electrical rule check and layout rule
check, the layout check with schematic parity and freshly filled zones, and is
held to the signed separation basis in the nearest separation-basis.yaml at or
above it rather than to whatever figure the design itself declares.

Nothing is judged here that KiCad can judge. What this adds is the part KiCad
leaves open: that a check set to ignore, a violation marked as excluded, or a
rules file KiCad silently declines to load would otherwise read as a pass, and
that a design's own rules and overrides could otherwise undercut the signed
separation figure. A design is read only as git holds it -- only tracked files
are copied for KiCad, and the separation basis record must be committed exactly
as it stands -- and nothing a design writes can pass for the check's own rules.

Wherever KiCad can answer a question -- which nets are in a class, which rule
file it loaded, what a zone fills to, which library a symbol comes from -- the
check asks KiCad, run with a configuration of its own so nothing set up on one
machine reaches the answer. Wherever the check has to read a file itself, it
accepts the one form it reads exactly as KiCad does and fails any other form by
name, rather than guessing what KiCad will make of it.

Every finding is printed on one line of a fixed shape,

    VIOLATION | <design> | <rule> | <location> | <message>

after a verdict line for its design, and the exit status is the verdict: 0 when
every design passes, 1 when any fails, 2 when the check cannot run at all.

With --design PROJECT it checks only that one design, named by its project
file's repository path, and gives the verdict and findings the full run gives
for it; a name that is not the project file of a design git tracks is refused,
naming it, before KiCad is asked for. Each design is a verification unit of its
own, so a build round checks only the designs whose reads changed.

With --list-reads it runs no check and needs no KiCad and no PyYAML. It lists
what each design git tracks reads, one entry a line: first, as `shared | <path>`,
the reads every design has (the check's own code, and the records found above
the designs that every design is held to, the manufacturer record among them),
then, as `<project> | <path>`, each design's other reads, apart from every other
design's. With --design PROJECT beside it, it lists, one path a line, everything
that one design reads, the shared reads included, which is how a design's
verification unit declares its reads.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import tempfile
import unicodedata
from fractions import Fraction
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_geometry  # noqa: E402
import kicad_cache  # noqa: E402
import sexpr  # noqa: E402

MIN_PYTHON = (3, 9)
MIN_KICAD = (10, 0)
MIN_PYYAML = (5, 1)
#: The first git whose status takes --porcelain=v1, which is how a committed
#: record is told from one changed since.
MIN_GIT = (2, 11)

#: The one condition a design's Mains separation rule may carry, and the one the
#: signed rule is appended with: a Mains-class item against any item outside it.
MAINS_CONDITION = "A.hasNetclass('Mains') && !B.hasNetclass('Mains')"

RECORD_NAME = "separation-basis.yaml"

#: The record a design's connectivity is held to, found the way RECORD_NAME is.
PIN_RECORD_NAME = "pin-allocation.yaml"

#: The record naming the one microcontroller a design is held to, found the way RECORD_NAME is.
CONTROLLER_RECORD_NAME = "controller-part.yaml"
#: The keys that record holds; every one but synthetic is required.
CONTROLLER_KEYS = ("part", "lcsc", "pins", "synthetic")

#: Every rule the check adds to the temporary copy's rules file is named with
#: this, and a design rule whose name contains it fails, so a line of KiCad's
#: report naming it can only come from the check.
RESERVED = "pre-order check"

#: The signed rule, which the report shows wherever it finds low-voltage copper
#: too close; its name stays the same from run to run so the report reads alike.
SIGNED_RULE = f"{RESERVED}: signed separation basis"


def marker_rule(nonce: str) -> str:
    """The rule whose firing shows KiCad loaded the rules file at all."""
    return f"{RESERVED} {nonce}: rules loaded"


def probe_rule(nonce: str, netclass: str = "Mains") -> str:
    """The rule reporting every item KiCad places in `netclass`."""
    return f"{RESERVED} {nonce}: {netclass} item"

#: A value standing in for a signature rather than being one.
PLACEHOLDERS = {"unsigned", "tbd", "todo", "none", "placeholder"}

#: The most one KiCad run may take. A board with ground and neutral pours and
#: slots has checks that outlast 900 s, so this is about four times the slowest
#: full design check measured on one (see the hardware notes); a run that hangs
#: past it fails the design rather than the check waiting forever.
KICAD_TIMEOUT_S = 7200

#: The most assertion failures, and the most of any class or marker report,
#: KiCad's command-line layout check reports, as KiCad 10.0.7 is observed to do.
#: Past it KiCad reports that many and drops the rest, and which it drops changes
#: from run to run, so a report holding this many of them cannot be read as
#: holding them all. Clearance failures have their own, larger limit,
#: CLEARANCE_REPORT_LIMIT.
REPORT_LIMIT = 199

#: The most clearance failures KiCad 10.0.7's command-line layout check reports.
#: Measured on the main board: one report held exactly 499 clearance entries,
#: 199 track_angle and 199 track_segment_length entries. A clearance list of
#: fewer entries is a list KiCad reported in full; one of exactly this many was
#: cut short.
CLEARANCE_REPORT_LIMIT = 499

#: Characters a name cannot hold and still be written into a rule's condition
#: or a rule's name.
UNWRITABLE = set("'\"\\")

TOOL_HELP = "see hardware/README.md for what the check needs and where to get it"


class CannotRun(Exception):
    """The check cannot be run at all, so it reports nothing rather than a pass."""


class Violation:
    """One finding, in the shape every report line takes."""

    def __init__(self, design: str, rule: str, location: str, message: str):
        self.design = design
        self.rule = rule
        self.location = location
        self.message = message

    def line(self) -> str:
        fields = (self.design, self.rule, self.location, self.message)
        return "VIOLATION | " + " | ".join(clean(field) for field in fields)

    def __repr__(self) -> str:
        return self.line()


def clean(text: str) -> str:
    """A field that cannot break the line it is printed on."""
    return " ".join(str(text).replace("|", "/").split())


# --- Tools --------------------------------------------------------------------


def version_tuple(text: str) -> Optional[Tuple[int, int]]:
    match = re.search(r"(\d+)\.(\d+)", text)
    return (int(match.group(1)), int(match.group(2))) if match else None


def require_python(version_info: Sequence[int] = tuple(sys.version_info)) -> None:
    if tuple(version_info[:2]) < MIN_PYTHON:
        found = ".".join(str(part) for part in version_info[:3])
        raise CannotRun(
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer is needed to run the check, and this is "
            f"Python {found}. Install a newer Python from https://www.python.org/downloads/ ({TOOL_HELP})."
        )


def require_yaml():
    """PyYAML, which reads the separation basis record, at its minimum version."""
    try:
        import yaml
    except ImportError as error:
        raise CannotRun(
            f"PyYAML {MIN_PYYAML[0]}.{MIN_PYYAML[1]} or newer is needed to read the separation basis "
            "record, and is not installed. Install it (pip install pyyaml, or your system's "
            f"python3-yaml package) ({TOOL_HELP})."
        ) from error
    found = version_tuple(getattr(yaml, "__version__", ""))
    if found is None or found < MIN_PYYAML:
        raise CannotRun(
            f"PyYAML {MIN_PYYAML[0]}.{MIN_PYYAML[1]} or newer is needed to read the separation basis "
            f"record, and the installed one is {getattr(yaml, '__version__', 'of unknown version')}. "
            f"Upgrade it (pip install --upgrade pyyaml) ({TOOL_HELP})."
        )
    return yaml


def require_git(git: str, root: str) -> str:
    """The top of the git work tree holding `root`, which is where designs are looked for."""
    how = f"Install git {MIN_GIT[0]}.{MIN_GIT[1]} or newer from https://git-scm.com/downloads ({TOOL_HELP})."
    try:
        version = subprocess.run([git, "--version"], capture_output=True, text=True)
    except OSError as error:
        raise CannotRun(
            f"git is needed to find the board designs the repository tracks, and '{git}' could not be "
            f"run ({error}). {how}"
        ) from error
    found = version_tuple(version.stdout)
    if version.returncode != 0 or found is None or found < MIN_GIT:
        said = " ".join((version.stdout + version.stderr).split())[:200] or f"exit {version.returncode}"
        raise CannotRun(
            f"git {MIN_GIT[0]}.{MIN_GIT[1]} or newer is needed to tell a committed file from one changed since, "
            f"and '{git}' reports {said}. {how}"
        )
    result = subprocess.run([git, "-C", root, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if result.returncode != 0:
        raise CannotRun(
            f"the check finds board designs through git, and {root} is not inside a git work tree "
            f"({result.stderr.strip()})."
        )
    return result.stdout.strip()


def require_kicad(kicad_cli: str) -> str:
    """KiCad's command-line tool at its minimum version; its version string."""
    how = (
        f"Install KiCad {MIN_KICAD[0]}.{MIN_KICAD[1]} or newer from https://www.kicad.org/download/. "
        "kicad-cli is often installed off the search path: if so, run the task with "
        "KICAD_CLI=/path/to/kicad-cli (hardware/README.md gives its usual location on each operating system)."
    )
    try:
        result = subprocess.run([kicad_cli, "version"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CannotRun(f"kicad-cli was not found or could not be run at '{kicad_cli}' ({error}). {how}") from error
    found = version_tuple(result.stdout)
    if result.returncode != 0 or found is None:
        raise CannotRun(
            f"'{kicad_cli}' did not report a KiCad version (exit {result.returncode}: "
            f"{(result.stdout + result.stderr).strip()[:200]}). {how}"
        )
    if found < MIN_KICAD:
        raise CannotRun(
            f"kicad-cli at '{kicad_cli}' is KiCad {result.stdout.strip()}, older than the "
            f"{MIN_KICAD[0]}.{MIN_KICAD[1]} this repository's board files need. {how}"
        )
    return result.stdout.strip()


#: The environment every KiCad run of the check is given, set by isolate_kicad;
#: None runs KiCad as the caller's environment leaves it.
KICAD_ENVIRONMENT: Optional[Dict[str, str]] = None


def isolate_kicad(kicad_cli: str, version: str, home: str) -> Dict[str, str]:
    """An environment running KiCad with a configuration of the check's own, in `home`.

    KiCad otherwise reads the user's own configuration: their machine-wide
    library tables, the path variables they defined, and any KICAD variable in
    their environment. A design leaning on any of those would pass on the
    machine it was drawn on and nowhere else. Here KiCad sees, besides the
    design's own tables, only the libraries it installs with itself, named
    through its own template variable so it finds them wherever it is
    installed; a library from anywhere else is then reported by KiCad as one
    its configuration does not include.
    """
    environment = {name: value for name, value in os.environ.items()
                   if not name.upper().startswith("KICAD") and name.upper() != "KIPRJMOD"}
    environment["KICAD_CONFIG_HOME"] = home
    subprocess.run([kicad_cli, "version"], env=environment, capture_output=True, timeout=120)
    folders = [name for name in os.listdir(home) if os.path.isdir(os.path.join(home, name))]
    if len(folders) != 1:
        raise CannotRun(f"KiCad did not set up a configuration of its own in {home} (found {folders or 'nothing'}), "
                        f"so the check cannot keep this machine's KiCad settings out of the result ({TOOL_HELP}).")
    major = version_tuple(version)[0]
    for kind in ("sym", "fp"):
        with open(os.path.join(home, folders[0], f"{kind}-lib-table"), "w", encoding="utf-8") as handle:
            handle.write(f'({kind}_lib_table\n\t(version 7)\n\t(lib (name "KiCad")(type "Table")'
                         f'(uri "${{KICAD{major}_TEMPLATE_DIR}}/{kind}-lib-table")(options "")'
                         '(descr "The libraries KiCad installs with itself"))\n)\n')
    return kicad_cache.Environment(environment, home, version)


# --- Finding the designs -------------------------------------------------------


class Design:
    """One KiCad project and the schematic and layout beside it, by repository-relative path."""

    def __init__(self, project: str):
        self.project = project
        stem = project[: -len(".kicad_pro")]
        self.directory = os.path.dirname(project)
        self.schematic = stem + ".kicad_sch"
        self.layout = stem + ".kicad_pcb"
        self.rules = stem + ".kicad_dru"
        self.name = os.path.basename(stem)


class Repository:
    """The files git tracks, which are all the check ever reads of a design."""

    def __init__(self, root: str, tracked, git: str = "git"):
        self.root = root
        self.tracked = set(tracked)
        self.git = git

    def on_disk(self, path: str) -> bool:
        return os.path.lexists(os.path.join(self.root, path))

    def untracked(self, path: str) -> Optional[str]:
        """Why a file present beside a design is not one the check may read, or None when git tracks it."""
        if path in self.tracked or not self.on_disk(path):
            return None
        ignored = subprocess.run([self.git, "-C", self.root, "check-ignore", "-q", "--", path], capture_output=True)
        return "is ignored by git" if ignored.returncode == 0 else "is not tracked in the repository"

    def uncommitted(self, path: str) -> Optional[str]:
        """Why a file is not committed exactly as it stands on disk, or None when it is."""
        if path not in self.tracked:
            return self.untracked(path) or "is not tracked in the repository"
        status = subprocess.run([self.git, "-C", self.root, "status", "--porcelain=v1", "--ignored", "--", path],
                                capture_output=True, text=True)
        if status.returncode != 0:
            return f"could not be compared with the last commit ({status.stderr.strip()})"
        code = status.stdout[:2]
        if not code:
            return None
        if "D" in code:
            return "is deleted in the working tree but not in the last commit"
        if code[0] == "A":
            return "is staged but has never been committed"
        return "has changes that are not committed"


def tracked_files(git: str, root: str) -> List[str]:
    result = subprocess.run([git, "-C", root, "ls-files", "-z"], capture_output=True)
    if result.returncode != 0:
        raise CannotRun(f"git could not list the files tracked under {root}: {result.stderr.decode(errors='replace').strip()}")
    return [path for path in result.stdout.decode("utf-8", errors="replace").split("\0") if path]


def sheet_files(root: str, schematic: str, tracked: Set[str], seen: Optional[Set[str]] = None,
                missing: Optional[List[Tuple[str, str]]] = None,
                unnamed: Optional[List[Tuple[str, str, int]]] = None) -> Set[str]:
    """Every schematic file a root schematic reaches through its hierarchical sheets.

    A sheet git does not track is never read, since the check reads a design
    only as the repository holds it; it is added to `missing` as (the sheet,
    the schematic naming it) instead. A sheet is read in the one form KiCad 10
    writes, naming its file in exactly one Sheetfile property; one naming its
    file any other way, or more than once, is added to `unnamed` as (the
    schematic, the sheet's name, how many files it names), since which file
    KiCad would open for it is not something to guess. Raises SexprError or
    OSError when a tracked sheet cannot be read.
    """
    seen = set() if seen is None else seen
    if schematic in seen:
        return seen
    seen.add(schematic)
    with open(os.path.join(root, schematic), encoding="utf-8") as handle:
        tree = sexpr.parse_one(handle.read())
    for sheet in sexpr.children(tree, "sheet"):
        named = [prop for prop in sexpr.children(sheet, "property") if len(prop) > 1 and prop[1] == "Sheetfile"]
        if len(named) != 1 or len(named[0]) < 3 or isinstance(named[0][2], list):
            if unnamed is not None:
                title = next((str(prop[2]) for prop in sexpr.children(sheet, "property")
                              if len(prop) > 2 and prop[1] == "Sheetname"), "(unnamed)")
                unnamed.append((schematic, title, len(named)))
            continue
        target = os.path.normpath(os.path.join(os.path.dirname(schematic), named[0][2])).replace(os.sep, "/")
        if target not in tracked:
            if missing is not None and target not in seen:
                missing.append((target, schematic))
            seen.add(target)
            continue
        sheet_files(root, target, tracked, seen, missing, unnamed)
    return seen


def sheet_instances(root: str, schematic: str, tracked: Set[str], trail: Tuple[str, ...] = (),
                    ancestry: Tuple[str, ...] = ()) -> List[Tuple[str, ...]]:
    """Every sheet instance a root schematic draws, as the chain of sheet names from the root down.

    The root is the empty chain. A sheet file placed twice is two instances,
    one under each name it is placed under, and a sheet below a sheet is
    reached through the sheet above it. A sheet read as `sheet_files` reads
    it; one it would not follow (untracked, or naming no one file) is not
    counted, since `discover` reports it. A schematic that places itself
    again below itself is followed once. Raises SexprError or OSError when a
    tracked sheet cannot be read.
    """
    found: List[Tuple[str, ...]] = [trail]
    if schematic in ancestry:
        return found
    with open(os.path.join(root, schematic), encoding="utf-8") as handle:
        tree = sexpr.parse_one(handle.read())
    for sheet in sexpr.children(tree, "sheet"):
        props = sexpr.children(sheet, "property")
        named = [prop for prop in props if len(prop) > 1 and prop[1] == "Sheetfile"]
        if len(named) != 1 or len(named[0]) < 3 or isinstance(named[0][2], list):
            continue
        target = os.path.normpath(os.path.join(os.path.dirname(schematic), named[0][2])).replace(os.sep, "/")
        if target not in tracked:
            continue
        title = next((str(prop[2]) for prop in props if len(prop) > 2 and prop[1] == "Sheetname"), "")
        found.extend(sheet_instances(root, target, tracked, trail + (title,), ancestry + (schematic,)))
    return found


#: What KiCad names a sheet nobody named, optionally numbered when a second is left unnamed.
DEFAULT_SHEET_NAME = re.compile(r"Untitled Sheet( [0-9]+)?")


def sheet_names(root: str, schematic: str, tracked: Set[str], ancestry: Tuple[str, ...] = ()
                ) -> List[Tuple[str, str]]:
    """Every sheet symbol a schematic and the sheets below it draw, as (the schematic drawing it, its Sheetname).

    Sheets are followed as `sheet_instances` follows them, so the root, which
    has no sheet symbol, is not among them; a sheet with no Sheetname property
    reads as a blank one. Raises SexprError or OSError when a tracked sheet
    cannot be read.
    """
    if schematic in ancestry:
        return []
    with open(os.path.join(root, schematic), encoding="utf-8") as handle:
        tree = sexpr.parse_one(handle.read())
    found: List[Tuple[str, str]] = []
    for sheet in sexpr.children(tree, "sheet"):
        props = sexpr.children(sheet, "property")
        found.append((schematic, next((str(prop[2]) for prop in props if len(prop) > 2 and prop[1] == "Sheetname"), "")))
        named = [prop for prop in props if len(prop) > 1 and prop[1] == "Sheetfile"]
        if len(named) != 1 or len(named[0]) < 3 or isinstance(named[0][2], list):
            continue
        target = os.path.normpath(os.path.join(os.path.dirname(schematic), named[0][2])).replace(os.sep, "/")
        if target in tracked:
            found.extend(sheet_names(root, target, tracked, ancestry + (schematic,)))
    return found


def unnamed_sheets(design: Design, repository: Repository) -> List[Violation]:
    """A hierarchical sheet whose name is blank or the tool's default fails; a sheet that cannot be read is `discover`'s to report."""
    try:
        sheets = sheet_names(repository.root, design.schematic, repository.tracked)
    except (OSError, sexpr.SexprError):
        return []
    found = []
    for parent, name in sheets:
        if name.strip() and not DEFAULT_SHEET_NAME.fullmatch(name.strip()):
            continue
        shown = f"{name!r}, KiCad's default for a sheet nobody named" if name.strip() else "blank"
        found.append(Violation(
            design.project, "unnamed_sheet", parent,
            f"a sheet drawn in {parent} carries no name of its own: its name is {shown}, so a reader "
            "following the schematic by what each sheet does is told nothing; rename the sheet for its function "
            "in its Sheetname property"))
    return found


def discover(root: str, files: List[str]) -> Tuple[List[Design], List[Violation], Dict[str, List[Violation]]]:
    """The designs among the tracked files, the files belonging to none, and what is wrong with each design's set."""
    tracked = set(files)
    designs = [Design(path) for path in sorted(files) if path.endswith(".kicad_pro")]
    owned: Set[str] = set()
    problems: Dict[str, List[Violation]] = {}
    for design in designs:
        found = problems.setdefault(design.project, [])
        for path, kind in ((design.schematic, "schematic"), (design.layout, "layout")):
            owned.add(path)
            if path not in tracked:
                found.append(Violation(
                    design.project, "design_discovery", path,
                    f"the project has no {kind} beside it: {path} is not tracked in the repository, so the "
                    "design cannot be checked; a board design is a project file with both its schematic and "
                    "its layout beside it, so commit the missing file or remove the project"))
        if design.schematic in tracked and os.path.exists(os.path.join(root, design.schematic)):
            missing: List[Tuple[str, str]] = []
            unnamed: List[Tuple[str, str, int]] = []
            try:
                owned.update(sheet_files(root, design.schematic, tracked, missing=missing, unnamed=unnamed))
            except (OSError, sexpr.SexprError) as error:
                found.append(Violation(
                    design.project, "design_unreadable", design.schematic,
                    f"the schematic or one of its sheets cannot be read ({error}); correct the file at that point, "
                    "or restore it from the repository's history"))
            for sheet, parent in missing:
                found.append(Violation(
                    design.project, "design_discovery", sheet,
                    f"{parent} names the sheet {sheet}, which is not tracked in the repository, so the design "
                    "is only half committed and its schematic cannot be checked as the repository holds it; "
                    "commit the sheet, or remove it from the schematic"))
            for parent, title, count in unnamed:
                found.append(Violation(
                    design.project, "design_discovery", f"{parent} sheet '{title}'",
                    f"the sheet {('has no Sheetfile property', 'has a Sheetfile property naming no file')[count] if count < 2 else f'has {count} Sheetfile properties'}, "
                    "where KiCad 10 writes exactly one naming the sheet's file, so which file it holds cannot be told "
                    "and the design cannot be checked whole; give the sheet one Sheetfile property naming its file"))
    orphans = []
    for path in sorted(files):
        if path.endswith((".kicad_sch", ".kicad_pcb")) and path not in owned:
            kind = "schematic" if path.endswith(".kicad_sch") else "layout"
            orphans.append(Violation(
                path, "design_discovery", path,
                f"a {kind} is tracked without being part of any board design: no project file "
                f"(.kicad_pro) beside it names it, so it would otherwise escape the check; commit its "
                "project beside it, or remove it"))
    return designs, orphans, problems


#: The library tables a KiCad project may carry beside it.
LIBRARY_TABLES = ("sym-lib-table", "fp-lib-table")

#: Variables naming the libraries KiCad installs with itself, which a reader
#: holding the named tools has; every other variable is set on one machine.
KICAD_LIBRARY_VARIABLE = re.compile(r"KICAD\d*_(SYMBOL|FOOTPRINT|3DMODEL|TEMPLATE)_DIR")


def library_path(design: Design, uri: str) -> Tuple[Optional[str], str]:
    """Where in the repository a library table entry points, or why it points nowhere a reader has.

    Returns (repository-relative path, '') for a library the repository can
    hold, (None, '') for one KiCad installs with itself, and (None, why) for one
    that only the machine the table was written on can reach.
    """
    text = str(uri).replace("\\", "/")
    anchored = re.match(r"\$[{(]KIPRJMOD[)}]/*", text)
    if anchored:
        text = text[anchored.end():]
    variables = re.findall(r"\$[{(]([^)}]*)[)}]", text)
    if variables:
        if all(KICAD_LIBRARY_VARIABLE.fullmatch(name) for name in variables):
            return None, ""
        foreign = ", ".join(f"${{{name}}}" for name in variables if not KICAD_LIBRARY_VARIABLE.fullmatch(name))
        return None, (f"it is reached through {foreign}, which this machine's KiCad configuration defines and the "
                      "repository does not")
    if re.match(r"/|[A-Za-z]:/|~", text):
        return None, "it is named by an absolute path, which holds only on the machine the table was written on"
    path = os.path.normpath(os.path.join(design.directory, text)).replace(os.sep, "/")
    if path == ".." or path.startswith("../"):
        return None, "it lies outside the repository"
    return path, ""


#: Each clause a library table entry may hold, and whether it must be there.
LIBRARY_CLAUSES = {"name": True, "type": True, "uri": True, "options": False, "descr": False,
                   "disabled": False, "hidden": False}


def library_entries(design: Design, path: str, table: list) -> Tuple[List[Tuple[str, str]], List[Violation]]:
    """The (nickname, location) of each library a table names, and every part of it not in the form KiCad writes.

    The one form read is the table KiCad writes: a list headed for its kind,
    an optional (version ...), and (lib ...) entries, each holding exactly one
    name, one type of KiCad, one location, and at most one of each other clause
    KiCad writes. Anything else -- another kind of library, which a reader may
    not have the means to open, a nickname given twice, of which KiCad uses only
    one, or a clause the check does not know -- fails by name rather than being
    read past.
    """
    kind = os.path.basename(path).replace("-", "_")
    found: List[Violation] = []

    def fail(where: str, message: str) -> None:
        found.append(Violation(design.project, "design_library", where,
                               f"{message}; a library table holds only (version ...) and (lib (name ...) (type \"KiCad\") "
                               "(uri ...) (options ...) (descr ...)) entries, as KiCad writes them, so write it in that form"))

    if sexpr.head(table) != kind:
        fail(path, f"the file is headed ({sexpr.head(table) or '...'} ...), not ({kind} ...)")
        return [], found
    entries: List[Tuple[str, str]] = []
    seen: Set[str] = set()
    versions = 0
    for item in table[1:]:
        if sexpr.head(item) == "version":
            versions += 1
            if versions > 1:
                fail(path, "the table states its (version ...) more than once")
            continue
        if sexpr.head(item) != "lib":
            fail(path, f"the table holds a ({sexpr.head(item) or str(item)} ...) form, which is not a library entry")
            continue
        clauses: Dict[str, List[list]] = {}
        for clause in item[1:]:
            clauses.setdefault(sexpr.head(clause) or str(clause), []).append(clause)
        name_clause = clauses.get("name", [[]])[0]
        name = str(name_clause[1]) if len(name_clause) > 1 else "(unnamed)"
        where = f"{path} library '{name}'"
        problems = [f"a ({clause} ...) clause, which is not one KiCad writes in a library entry"
                    for clause in clauses if clause not in LIBRARY_CLAUSES]
        for clause, required in LIBRARY_CLAUSES.items():
            count = len(clauses.get(clause, []))
            if count > 1:
                problems.append(f"{count} ({clause} ...) clauses, of which KiCad reads only one")
            elif required and count == 0:
                problems.append(f"no ({clause} ...) clause")
            elif count and clause in ("name", "type", "uri") and (len(clauses[clause][0]) != 2
                                                                    or isinstance(clauses[clause][0][1], list)):
                problems.append(f"a ({clause} ...) clause holding something other than one value")
        library_type = clauses.get("type", [[]])[0]
        if not problems and str(library_type[1]) != "KiCad":
            problems.append(f"the type '{library_type[1]}', where the check reads only KiCad's own library format, "
                            "the one a reader holding the named tools can open")
        if not problems and name in seen:
            problems.append(f"the nickname '{name}', which an earlier entry already takes, so KiCad uses only one of them")
        if problems:
            fail(where, "the library entry holds " + "; ".join(problems))
            continue
        seen.add(name)
        entries.append((name, str(clauses["uri"][0][1])))
    return entries, found


def design_files(design: Design, repository: Repository) -> Tuple[List[str], List[Violation]]:
    """Every tracked file KiCad reads for a design, and every file it would read that a reader does not have.

    That is everything tracked in the design's own folder, the sheets its
    schematic reaches wherever they sit, and each library its tables name
    wherever in the repository it sits, so a design reaching above its own
    folder is checked with what it reaches rather than without it. A library
    the repository does not hold fails by name instead of KiCad quietly
    loading it from wherever this machine keeps it, or not at all.
    """
    tracked = repository.tracked
    prefix = design.directory + "/" if design.directory else ""
    files = {path for path in tracked if path.startswith(prefix)}
    try:
        files |= sheet_files(repository.root, design.schematic, tracked) & tracked
    except (OSError, sexpr.SexprError):
        pass
    found = []
    for table in LIBRARY_TABLES:
        path = prefix + table
        untracked = repository.untracked(path)
        if untracked is not None:
            found.append(Violation(design.project, "design_library", path,
                                   f"the library table {untracked}, so KiCad would load the design's libraries "
                                   "here from a table the repository does not hold; commit it, or remove it"))
            continue
        if path not in tracked or not os.path.isfile(os.path.join(repository.root, path)):
            continue
        try:
            with open(os.path.join(repository.root, path), encoding="utf-8") as handle:
                table = sexpr.parse_one(handle.read())
        except (OSError, sexpr.SexprError) as error:
            found.append(Violation(design.project, "design_unreadable", path,
                                   f"the library table cannot be read ({error}); correct the file at that point, "
                                   "or restore it from the repository's history"))
            continue
        entries, misread = library_entries(design, path, table)
        found += misread
        for name, uri in entries:
            target, why = library_path(design, uri)
            where = f"{path} library '{name}'"
            if why:
                found.append(Violation(design.project, "design_library", where,
                                       f"the library '{name}' is at {uri}, and {why}, so a reader holding only the "
                                       "repository and the named tools cannot check the design with it; put the "
                                       "library in the repository and name it from the table through ${KIPRJMOD}"))
                continue
            if target is None:
                continue
            held = {file for file in tracked if file == target or file.startswith(target + "/")}
            if not held:
                found.append(Violation(design.project, "design_library", where,
                                       f"the library '{name}' is at {uri}, which is {target} in the repository, and "
                                       "git tracks nothing there, so the design cannot be checked with the library "
                                       "it names; commit the library, or correct the table"))
            files |= held
    return sorted(files), found


# --- The separation basis record ---------------------------------------------


def find_record(root: str, directory: str, tracked: Set[str] = frozenset(), name: str = RECORD_NAME) -> Optional[str]:
    """The nearest record called `name` at or above a design's folder, repository-relative.

    One that is on disk or tracked counts, so an uncommitted record nearer the
    design than a committed one is the one found, and fails, rather than being
    passed over for the committed one above it.
    """
    current = directory
    while True:
        candidate = (os.path.join(current, name) if current else name).replace(os.sep, "/")
        if candidate in tracked or os.path.lexists(os.path.join(root, candidate)):
            return candidate
        if not current:
            return None
        current = os.path.dirname(current)


def is_placeholder(value: str) -> bool:
    text = value.strip()
    return text.lower() in PLACEHOLDERS or re.search(r"<[^>]*>", text) is not None


def positive_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


#: The keys a separation basis record holds, and the two each mains_to_low_voltage-style pair holds.
RECORD_KEYS = {"standard", "supply", "working_voltage", "pollution_degree", "material_group", "environment",
               "barriers", "mains_to_low_voltage", "accepted_by", "accepted_on", "synthetic",
               "overvoltage_category", "altitude_m", "barrier_types", "table_rows", "mains_to_mains",
               "accepted_exceptions"}
PAIR_KEYS = {"clearance_mm", "creepage_mm"}
#: The keys the mains_to_mains mapping holds, every one but downstream_basis required of a record held by a design that declares mains present.
MAINS_TO_MAINS_KEYS = ("clearance_mm", "terminal_clearance_mm", "creepage_mm", "creepage_ahead_of_fuse_mm", "entry_fuse",
                       "held_at_reinforced", "downstream_basis")
MAINS_TO_MAINS_FIGURES = ("clearance_mm", "terminal_clearance_mm", "creepage_mm", "creepage_ahead_of_fuse_mm")
#: The keys an entry of accepted_exceptions holds, every one required, the pairs and constraints it may name, and the owner's
#: acceptance of the entry, which the judgement of the entry reads and the reader of the record does not.
EXCEPTION_KEYS = ("pair", "constraint", "between", "accepted_mm", "reason", "bounded_by", "accepted_by", "accepted_on")
EXCEPTION_PAIRS = ("mains_to_low_voltage", "mains_to_mains")
EXCEPTION_CONSTRAINTS = ("clearance", "creepage")
#: The third form of an entry, which excuses the plated-hole spacing between pads of one connector at its own pin pitch: its
#: pair, the one constraint it names, and its keys, which hold a connector and its pitch where the spacing forms hold between.
SAME_CONNECTOR_PAIR = "same_connector_pins"
PLATED_HOLE_CONSTRAINT = "hole_to_hole"
SAME_CONNECTOR_KEYS = ("pair", "constraint", "connector", "pitch_mm", "accepted_mm", "reason", "bounded_by", "accepted_by",
                       "accepted_on")
#: The fourth form of an entry, which excuses a mains_to_mains shortfall between two sets of nets: the key that selects it, its
#: keys (every one but nets_b required), the one pair it may name, and the least distance any entry may accept.
NET_PAIR_FORM_KEY = "nets_a"
NET_PAIR_KEYS = ("pair", "constraint", "nets_a", "nets_b", "working_voltage_v", "accepted_mm", "reason", "bounded_by",
                 "accepted_by", "accepted_on")
NET_PAIR_REQUIRED = tuple(key for key in NET_PAIR_KEYS if key != "nets_b")
NET_PAIR_PAIRS = ("mains_to_mains",)
LEAST_EXCEPTION_MM = 0.2
#: How far from an entry's pitch_mm the distance between two pad centres may stand for the pair to be at that pitch.
PITCH_TOLERANCE_MM = 0.01
#: A reference designator as a connector is named in an entry: letters, then digits.
REFERENCE_DESIGNATOR = re.compile(r"[A-Za-z]+[0-9]+")
#: The keys inside the inputs a record states, each of which is optional on a record; the rest of the forms the
#: separation basis decision fixes for them are read in read_inputs.
INSULATIONS = ("basic", "reinforced")
#: A table row may also be of the insulation downstream of the entry fuse, which a barrier never is.
ROW_INSULATIONS = INSULATIONS + ("functional",)
#: Where a table row applies: to the terminals of a part, or to conductors elsewhere, which is what a row stating none is.
LOCATIONS = ("terminal", "conductor")
BARRIER_KEYS = ("barrier", "insulation", "earth_bonded", "touchable", "formed_by")
CITATION_KEYS = ("document", "edition", "locator")
ROW_KEYS = ("citation", "inputs", "figure")
ROW_INPUT_KEYS = ("working_voltage_v", "insulation", "overvoltage_category", "pollution_degree", "material_group",
                  "altitude_m", "location")


class Signed(tuple):
    """The signed mains_to_low_voltage figures as (clearance, creepage) in mm, carrying the record they were read from.

    `basis` is the record's mapping, so the rules that hold a design to more
    than the two figures read the inputs and table rows from the one reading.
    """

    def __new__(cls, clearance: float, creepage: float, basis: dict):
        signed = super().__new__(cls, (clearance, creepage))
        signed.basis = basis
        return signed

    @property
    def mains_to_mains(self) -> Optional[dict]:
        """The record's mains_to_mains mapping, once read whole; None for figures built without a record."""
        held = getattr(self, "basis", {}).get("mains_to_mains")
        return held if isinstance(held, dict) else None

    @property
    def exceptions(self) -> list:
        """The record's accepted_exceptions entries, once read whole; empty for a record that accepts none."""
        held = getattr(self, "basis", {}).get("accepted_exceptions")
        return held if isinstance(held, list) else []


class RecordForm(Exception):
    """The record is YAML, but not in the one form the check reads."""


def strict_yaml(yaml, text: str):
    """The YAML document in `text`, refusing a key given twice or a merge key.

    PyYAML keeps the last of two equal keys and folds a merge key's mapping in
    beneath the keys written beside it, so a record read past either could say
    one thing to a reader and another to the check.
    """
    class Loader(yaml.SafeLoader):
        pass

    def mapping(loader, node, deep=False):
        keys = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise RecordForm(f"it uses a YAML merge key (<<) at line {key_node.start_mark.line + 1}, which the "
                                 "check does not read; write every key out in full")
            key = loader.construct_object(key_node, deep=True)
            if key in keys:
                raise RecordForm(f"it gives the key '{key}' more than once (again at line {key_node.start_mark.line + 1}), "
                                 "and a reader and the check could each take a different one; give it once")
            keys.add(key)
        return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    return yaml.load(text, Loader=Loader)


class Reading:
    """The violations found in one record, each at a path inside it, and the forms a record's values are read in."""

    def __init__(self, design: Design, rule: str, record: str, what: str):
        self.design = design
        self.rule = rule
        self.record = record
        self.what = what
        self.found: List[Violation] = []

    def bad(self, path: str, message: str) -> None:
        self.found.append(Violation(self.design.project, self.rule, f"{self.record} {path}".strip(), message))

    def distinct(self, path: str, keys: Sequence[str], what: str) -> None:
        """Reports each key that `keys` holds more than once, since a reader that indexes by it would let the later entry replace the earlier."""
        seen: Set[str] = set()
        for key in keys:
            if key in seen:
                self.bad(path, f"{path} lists {what} '{key}' more than once, so one entry would replace another; list it once")
            seen.add(key)

    def mapping(self, path: str, value, keys: Sequence[str], required: Sequence[str] = (), whose: str = "") -> bool:
        """Whether `value` is a mapping; if so, every key in it that `keys` does not hold and every `required` one it lacks is reported."""
        label = path or "the record"
        if not isinstance(value, dict):
            self.bad(path, f"{label} is not a mapping of the keys {', '.join(keys)}")
            return False
        for key in sorted(set(map(str, value)) - set(keys)):
            self.bad(f"{path}.{key}" if path else key,
                     f"{label} holds the key '{key}', which is not one {whose or 'a ' + self.what} has: its keys are "
                     f"{', '.join(sorted(keys))}; correct the key's spelling, or remove it")
        for key in required:
            if key not in value:
                self.bad(f"{path}.{key}" if path else key, f"{label} lacks {key}, which every {whose or self.what} states")
        return True

    def listed(self, path: str, value, what: str, empty: bool = False) -> bool:
        if not isinstance(value, list):
            self.bad(path, f"{path} is not a list of {what}")
            return False
        if not value and not empty:
            self.bad(path, f"{path} lists no {what}, so it would hold a design to nothing")
            return False
        return True

    def text(self, path: str, value) -> bool:
        if not isinstance(value, str) or not value.strip():
            self.bad(path, f"{path} is {value!r}, where it is a non-empty string; quote a value that YAML would read as a number")
            return False
        return True

    def positive(self, path: str, value, unit: str = "") -> bool:
        if not positive_number(value):
            self.bad(path, f"{path} is {value!r}, which is not a positive number{unit}")
            return False
        return True

    def number(self, path: str, value) -> bool:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            self.bad(path, f"{path} is {value!r}, which is not a number")
            return False
        return True

    def whole(self, path: str, value, low: int, high: int) -> bool:
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            self.bad(path, f"{path} is {value!r}, where it is a whole number from {low} to {high}")
            return False
        return True

    def boolean(self, path: str, value) -> bool:
        if not isinstance(value, bool):
            self.bad(path, f"{path} is {value!r}, where it is true or false")
            return False
        return True

    def date(self, path: str, value) -> bool:
        if iso_date(value) is None:
            self.bad(path, f"{path} {value!s} is not a valid calendar date written as YYYY-MM-DD")
            return False
        return True

    def one_of(self, path: str, value, choices: Sequence[str]) -> bool:
        if value not in choices or not isinstance(value, str):
            self.bad(path, f"{path} is {value!r}, where it is {' or '.join(choices)}")
            return False
        return True


def read_inputs(design: Design, record: str, data: dict) -> List[Violation]:
    """The form of the inputs a separation basis record states its figures at, each key optional on the record."""
    reading = Reading(design, "separation_basis", record, "separation basis record")
    if "overvoltage_category" in data:
        reading.whole("overvoltage_category", data["overvoltage_category"], 1, 4)
    if "altitude_m" in data:
        reading.positive("altitude_m", data["altitude_m"], " of metres")

    if "barrier_types" in data:
        named = data.get("barriers", [])
        names: Optional[Set[str]] = None
        if not isinstance(named, list) or not all(isinstance(item, str) and item.strip() for item in named):
            reading.bad("barriers", "barriers is not a list of the barriers' names, so barrier_types cannot name an "
                                    "entry for each; write each barrier as a name")
        else:
            names = set(named)
        if reading.listed("barrier_types", data["barrier_types"], "barrier entries", empty=True):
            entries = {}
            for index, entry in enumerate(data["barrier_types"]):
                where = f"barrier_types[{index}]"
                if not reading.mapping(where, entry, BARRIER_KEYS, BARRIER_KEYS, "a barrier entry"):
                    continue
                if "insulation" in entry:
                    reading.one_of(f"{where}.insulation", entry["insulation"], INSULATIONS)
                if "earth_bonded" in entry:
                    reading.boolean(f"{where}.earth_bonded", entry["earth_bonded"])
                if "formed_by" in entry:
                    reading.text(f"{where}.formed_by", entry["formed_by"])
                if "touchable" in entry and reading.listed(f"{where}.touchable", entry["touchable"], "parts", empty=True):
                    for position, part in enumerate(entry["touchable"]):
                        reading.text(f"{where}.touchable[{position}]", part)
                name = entry.get("barrier")
                if "barrier" in entry and reading.text(f"{where}.barrier", name):
                    if names is not None and name not in names:
                        reading.bad(f"{where}.barrier", f"{where}.barrier is '{name}', which barriers does not list; "
                                                        "name a barrier the record relies on, or list it under barriers")
                    elif name in entries:
                        reading.bad(f"{where}.barrier", f"{where}.barrier is '{name}', which the entry at "
                                                        f"barrier_types[{entries[name]}] already describes; each barrier has one entry")
                    else:
                        entries[name] = index
            for name in sorted((names or set()) - set(entries)):
                reading.bad("barrier_types", f"barriers lists '{name}' and barrier_types holds no entry for it; "
                                             "each barrier relied on has exactly one entry")

    if "table_rows" in data and reading.listed("table_rows", data["table_rows"], "table rows", empty=True):
        for index, row in enumerate(data["table_rows"]):
            where = f"table_rows[{index}]"
            if not reading.mapping(where, row, ROW_KEYS, ROW_KEYS, "a table row"):
                continue
            if "citation" in row and reading.mapping(f"{where}.citation", row["citation"], CITATION_KEYS, CITATION_KEYS, "a citation"):
                for key in CITATION_KEYS:
                    if key in row["citation"]:
                        reading.text(f"{where}.citation.{key}", row["citation"][key])
            inputs = row.get("inputs")
            if "inputs" in row and reading.mapping(f"{where}.inputs", inputs, ROW_INPUT_KEYS, (), "a table row's inputs"):
                if not inputs:
                    reading.bad(f"{where}.inputs", f"{where}.inputs is empty, so it states no input the row is read at")
                form = {"working_voltage_v": lambda path, value: reading.positive(path, value, " of volts"),
                        "insulation": lambda path, value: reading.one_of(path, value, ROW_INSULATIONS),
                        "location": lambda path, value: reading.one_of(path, value, LOCATIONS),
                        "overvoltage_category": lambda path, value: reading.whole(path, value, 1, 4),
                        "pollution_degree": lambda path, value: reading.whole(path, value, 1, 4),
                        "material_group": reading.text,
                        "altitude_m": lambda path, value: reading.positive(path, value, " of metres")}
                for key in ROW_INPUT_KEYS:
                    if key in inputs:
                        form[key](f"{where}.inputs.{key}", inputs[key])
            figure = row.get("figure")
            if "figure" in row and reading.mapping(f"{where}.figure", figure, tuple(sorted(PAIR_KEYS)), (), "a table row's figure"):
                if not figure:
                    reading.bad(f"{where}.figure", f"{where}.figure is empty, where it holds clearance_mm, creepage_mm or both")
                for key in sorted(PAIR_KEYS):
                    if key in figure:
                        reading.positive(f"{where}.figure.{key}", figure[key], " of millimetres")
    return reading.found


def is_fixture(data: object, not_for_manufacture: bool) -> bool:
    """Whether a design is a fixture: it declares NOT_FOR_MANUFACTURE true and its record is marked synthetic.

    A fixture exists to exercise the tooling and cannot be ordered, so the
    mains_to_mains rules, which hold the layout of a board that can be ordered,
    do not require it to carry the mapping or the MAINS_ENTRY declaration. A
    record marked synthetic on an orderable design is not a fixture; it fails
    for being synthetic, and a signed record on a design marked not for
    manufacture is held to the whole rules.
    """
    return not_for_manufacture and isinstance(data, dict) and data.get("synthetic") is True


def record_is_unmapped_fixture(yaml, root: str, record: Optional[str], not_for_manufacture: bool) -> bool:
    """Whether the record at `record` is a fixture's and carries no mains_to_mains mapping; false when it cannot be read.

    Such a design is out of scope of the mains_to_mains requirement whole. A
    fixture that does carry the mapping exercises the rules, so it is held to
    the MAINS_ENTRY declaration as an orderable design is.
    """
    if record is None or not not_for_manufacture:
        return False
    try:
        with open(os.path.join(root, record), encoding="utf-8") as handle:
            data = strict_yaml(yaml, handle.read())
    except Exception:  # a record that cannot be read is judged where it is read
        return False
    return is_fixture(data, not_for_manufacture) and data.get("mains_to_mains") is None


def read_mains_to_mains(design: Design, record: str, data: dict, fixture: bool = False) -> List[Violation]:
    """What is wrong with the record's mains_to_mains mapping, which a design that declares mains present must carry whole.

    A fixture needs no mapping; one it carries is read in full.
    """
    held = data.get("mains_to_mains")
    if held is None and fixture:
        return []
    if held is None:
        return [Violation(design.project, "separation_basis", f"{record} mains_to_mains",
                          "the record lacks mains_to_mains, the mapping holding clearance_mm, terminal_clearance_mm, "
                          "creepage_mm, creepage_ahead_of_fuse_mm, entry_fuse and held_at_reinforced that a design "
                          "declaring mains present is held to; add it to the signed record")]
    reading = Reading(design, "separation_basis", record, "mains_to_mains mapping")
    required = tuple(key for key in MAINS_TO_MAINS_KEYS if key != "downstream_basis")
    if not reading.mapping("mains_to_mains", held, MAINS_TO_MAINS_KEYS, required, "a mains_to_mains mapping"):
        return reading.found
    figures = {}
    for key in MAINS_TO_MAINS_FIGURES:
        if key in held and reading.positive(f"mains_to_mains.{key}", held[key], " of millimetres"):
            figures[key] = held[key]
    if "entry_fuse" in held:
        reading.text("mains_to_mains.entry_fuse", held["entry_fuse"])
    if "downstream_basis" in held:
        reading.text("mains_to_mains.downstream_basis", held["downstream_basis"])
    if "terminal_clearance_mm" in figures and "clearance_mm" in figures and figures["terminal_clearance_mm"] < figures["clearance_mm"]:
        reading.bad("mains_to_mains.terminal_clearance_mm",
                    f"mains_to_mains.terminal_clearance_mm is {figures['terminal_clearance_mm']:g} mm, below clearance_mm "
                    f"{figures['clearance_mm']:g} mm; the terminals of a part are held to a clearance no less than conductors elsewhere")
    if "creepage_ahead_of_fuse_mm" in figures and "creepage_mm" in figures:
        ahead, downstream = figures["creepage_ahead_of_fuse_mm"], figures["creepage_mm"]
        if ahead < downstream:
            reading.bad("mains_to_mains.creepage_ahead_of_fuse_mm",
                        f"mains_to_mains.creepage_ahead_of_fuse_mm is {ahead:g} mm, below creepage_mm {downstream:g} mm; "
                        "the creepage ahead of the fuse is the basic-insulation figure and is no less than the one downstream")
        elif downstream < ahead and "downstream_basis" not in held:
            reading.bad("mains_to_mains.creepage_mm",
                        f"mains_to_mains.creepage_mm is {downstream:g} mm, below creepage_ahead_of_fuse_mm {ahead:g} mm, and the "
                        "mapping holds no downstream_basis stating the fault current and the entry fuse clearing a tracking fault "
                        "at it; state downstream_basis, or raise creepage_mm to the figure ahead of the fuse")
    if "held_at_reinforced" in held and reading.listed("mains_to_mains.held_at_reinforced", held["held_at_reinforced"],
                                                       "pairs of net names", empty=True):
        for index, pair in enumerate(held["held_at_reinforced"]):
            where = f"mains_to_mains.held_at_reinforced[{index}]"
            if (not isinstance(pair, list) or len(pair) != 2
                    or not all(isinstance(name, str) and name.strip() for name in pair)):
                reading.bad(where, f"{where} is {pair!r}, where it is a pair of two net names")
            elif any(UNWRITABLE & set(name) for name in pair):
                reading.bad(where, f"{where} names a net with a quote or a backslash in its name, which a KiCad rule "
                                   "condition cannot carry; rename the net")
    return reading.found


def read_exceptions(design: Design, record: str, data: dict) -> List[Violation]:
    """What is wrong with the form of the record's accepted_exceptions, which a record may leave out or hold as an empty list.

    The form is all this reads; whether an entry is signed, relaxes a figure
    and is used by a shortfall is judged against the layout in judge_exceptions.
    """
    if "accepted_exceptions" not in data:
        return []
    reading = Reading(design, "separation_basis", record, "accepted_exceptions entry")
    if not reading.listed("accepted_exceptions", data["accepted_exceptions"], "spacing exceptions", empty=True):
        return reading.found
    connectors: Dict[str, int] = {}
    for index, entry in enumerate(data["accepted_exceptions"]):
        where = f"accepted_exceptions[{index}]"
        same = isinstance(entry, dict) and entry.get("pair") == SAME_CONNECTOR_PAIR
        nets = isinstance(entry, dict) and NET_PAIR_FORM_KEY in entry and not same
        keys = SAME_CONNECTOR_KEYS if same else NET_PAIR_KEYS if nets else EXCEPTION_KEYS
        required = NET_PAIR_REQUIRED if nets else keys
        if nets and "between" in entry:
            keys = keys + ("between",)
        if not reading.mapping(where, entry, keys, required, "an accepted_exceptions entry"):
            continue
        if nets and "between" in entry:
            reading.bad(f"{where}.between", f"{where} holds both between and {NET_PAIR_FORM_KEY}; an entry is one form, "
                                            "so name its items with between, or its sets of nets with nets_a and nets_b")
        if "pair" in entry:
            reading.one_of(f"{where}.pair", entry["pair"],
                           NET_PAIR_PAIRS if nets else EXCEPTION_PAIRS + (SAME_CONNECTOR_PAIR,))
        if "constraint" in entry:
            reading.one_of(f"{where}.constraint", entry["constraint"], (PLATED_HOLE_CONSTRAINT,) if same else EXCEPTION_CONSTRAINTS)
        if "between" in entry and not nets:
            items = entry["between"]
            if not isinstance(items, list) or len(items) != 2:
                reading.bad(f"{where}.between", f"{where}.between is {items!r}, where it is a list of two items, each a pad "
                                                "written as a reference designator, a dot and the pad name, or a net name")
            else:
                for position, item in enumerate(items):
                    reading.text(f"{where}.between[{position}]", item)
        for key in ("nets_a", "nets_b"):
            if nets and key in entry and reading.listed(f"{where}.{key}", entry[key], "net names"):
                listed = [reading.text(f"{where}.{key}[{position}]", item) for position, item in enumerate(entry[key])]
                if all(listed):
                    reading.distinct(f"{where}.{key}", entry[key], "net")
        if "working_voltage_v" in entry:
            reading.positive(f"{where}.working_voltage_v", entry["working_voltage_v"], " of volts rms")
        if "connector" in entry:
            connector = entry["connector"]
            if not isinstance(connector, str) or not REFERENCE_DESIGNATOR.fullmatch(connector):
                reading.bad(f"{where}.connector", f"{where}.connector is {connector!r}, where it is the reference designator "
                                                  "of one connector, letters then digits, as J630")
            elif connector in connectors:
                reading.bad(f"{where}.connector", f"{where}.connector names {connector}, which accepted_exceptions[{connectors[connector]}] "
                                                  "names already; one entry covers every pair of a connector at its pitch, so "
                                                  "state it once")
            else:
                connectors[connector] = index
        if "pitch_mm" in entry:
            reading.positive(f"{where}.pitch_mm", entry["pitch_mm"], " of millimetres")
        if "accepted_mm" in entry:
            reading.positive(f"{where}.accepted_mm", entry["accepted_mm"], " of millimetres")
        for key in ("reason", "bounded_by"):
            if key in entry:
                reading.text(f"{where}.{key}", entry[key])
    return reading.found


def read_record(yaml, root: str, design: Design, record: Optional[str], not_for_manufacture: bool,
                today: datetime.date, uncommitted: Optional[str] = None
                ) -> Tuple[Optional[Signed], List[Violation]]:
    """The signed mains-to-low-voltage (clearance, creepage) in mm with the record's inputs and table rows, or what stops it being usable.

    `uncommitted` is why the record is not committed exactly as it stands, if it
    is not: the commit that adds or changes a record is its audit trail, so a
    record the commit does not hold is not one anybody has been seen to accept.
    """
    def fail(location: str, message: str) -> Tuple[None, List[Violation]]:
        return None, [Violation(design.project, "separation_basis", location, message)]

    if record is None:
        return fail(
            os.path.join(design.directory, RECORD_NAME),
            f"MAINS is present but there is no {RECORD_NAME} in the design's folder or any folder above it, "
            "so there is no signed separation basis to hold the design to; the separation basis must be "
            "declared and signed before layout")
    if uncommitted is not None:
        return fail(record, f"the separation basis record {uncommitted}; the commit that adds or changes it is its "
                            "audit trail, so the check holds a design only to a record committed exactly as it "
                            "stands: commit it, or discard the change")
    try:
        with open(os.path.join(root, record), encoding="utf-8") as handle:
            data = strict_yaml(yaml, handle.read())
    except RecordForm as error:
        return fail(record, f"the separation basis record cannot be parsed as the check reads it: {error}")
    except Exception as error:  # a YAML error, or a file that cannot be read
        return fail(record, f"the separation basis record cannot be parsed ({' '.join(str(error).split())})")
    if not isinstance(data, dict):
        return fail(record, "the separation basis record cannot be parsed: it is not a mapping of keys")

    pair = data.get("mains_to_low_voltage")
    if not isinstance(pair, dict):
        return fail(f"{record} mains_to_low_voltage",
                    "the record lacks mains_to_low_voltage, the mapping holding clearance_mm and creepage_mm")
    figures = []
    problems = []
    for key, value in sorted(data.items(), key=lambda item: str(item[0])):
        key = str(key)
        if key in RECORD_KEYS:
            continue
        if isinstance(value, dict) and set(map(str, value)) == PAIR_KEYS:
            continue
        problems.append(Violation(design.project, "separation_basis", f"{record} {key}",
                                  f"the record holds the key '{key}', which is not one a separation basis record has: "
                                  f"its keys are {', '.join(sorted(RECORD_KEYS))}, and any further pair of distances "
                                  "for readers is a mapping holding exactly clearance_mm and creepage_mm; correct the "
                                  "key's spelling, or remove it"))
    for key in sorted(set(map(str, pair)) - PAIR_KEYS):
        problems.append(Violation(design.project, "separation_basis", f"{record} mains_to_low_voltage.{key}",
                                  f"mains_to_low_voltage holds '{key}', where it holds only clearance_mm and "
                                  "creepage_mm, the figures compared; correct the key's spelling, or remove it"))
    problems += read_inputs(design, record, data)
    problems += read_mains_to_mains(design, record, data, is_fixture(data, not_for_manufacture))
    problems += read_exceptions(design, record, data)
    for key in ("clearance_mm", "creepage_mm"):
        if key not in pair:
            problems.append(Violation(design.project, "separation_basis", f"{record} mains_to_low_voltage.{key}",
                                      f"the record lacks mains_to_low_voltage.{key}, so there is no signed figure to hold the design to"))
        elif not positive_number(pair[key]):
            problems.append(Violation(design.project, "separation_basis", f"{record} mains_to_low_voltage.{key}",
                                      f"mains_to_low_voltage.{key} is {pair[key]!r}, which is not a positive number of millimetres"))
        else:
            figures.append(float(pair[key]))

    acceptor = data.get("accepted_by")
    if not isinstance(acceptor, str) or not acceptor.strip():
        problems.append(Violation(design.project, "separation_basis", f"{record} accepted_by",
                                  "the record is unsigned: accepted_by is missing; it must name who accepted the basis"))
    elif is_placeholder(acceptor):
        problems.append(Violation(design.project, "separation_basis", f"{record} accepted_by",
                                  f"the record is unsigned: accepted_by '{acceptor}' is a placeholder, not the identity of whoever accepted the basis"))

    accepted = data.get("accepted_on")
    when: Optional[datetime.date] = None
    if isinstance(accepted, datetime.datetime):
        when = None
    elif isinstance(accepted, datetime.date):
        when = accepted
    elif isinstance(accepted, str):
        try:
            when = datetime.date.fromisoformat(accepted.strip())
        except ValueError:
            when = None
    if accepted is None:
        problems.append(Violation(design.project, "separation_basis", f"{record} accepted_on",
                                  "the record is unsigned: accepted_on, the date the basis was accepted, is missing"))
    elif when is None:
        problems.append(Violation(design.project, "separation_basis", f"{record} accepted_on",
                                  f"the record is unsigned: accepted_on {accepted!s} is not a valid calendar date written as YYYY-MM-DD"))
    elif when > today:
        problems.append(Violation(design.project, "separation_basis", f"{record} accepted_on",
                                  f"the record is unsigned: accepted_on {when.isoformat()} is later than today ({today.isoformat()})"))

    synthetic = data.get("synthetic")
    if "synthetic" in data and not isinstance(synthetic, bool):
        problems.append(Violation(design.project, "separation_basis", f"{record} synthetic",
                                  f"synthetic is {synthetic!r}, where it is true on a record made only to prove the "
                                  "check and false or absent otherwise; write true or false"))
    elif synthetic is True and not not_for_manufacture:
        problems.append(Violation(design.project, "separation_basis", f"{record} synthetic",
                                  "the record is marked synthetic, made only to prove the check, and the design is not "
                                  "marked not for manufacture (NOT_FOR_MANUFACTURE=true), so a proof record cannot let it pass"))

    if problems:
        return None, problems
    return Signed(figures[0], figures[1], data), []


#: The inputs a separation basis record states that the floor is read at, required when a design declares mains present.
FLOOR_KEYS = ("overvoltage_category", "altitude_m", "barrier_types")
#: How strong each insulation is, the strongest of a record's barriers being the one its table rows are read at.
STRENGTH = {"basic": 1, "reinforced": 2}
LEADING_NUMBER = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?)")


def basis_voltage(value) -> Optional[float]:
    """The working voltage in volts rms a basis states, the leading number of its text, or None when it states none."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    found = LEADING_NUMBER.match(value) if isinstance(value, str) else None
    return float(found.group(1)) if found and float(found.group(1)) > 0 else None


def row_applies(inputs: dict, basis: dict, voltage: float, insulation: Optional[str]) -> bool:
    """Whether a table row's inputs hold at the basis: an input the row omits does not constrain it.

    The row's working voltage and altitude are at or above the basis's, its
    overvoltage category, pollution degree and material group equal the
    basis's, and its insulation is the strongest of the basis's barriers; a
    row stating an insulation does not apply when the basis lists no barrier,
    and a row stating an input the basis does not state does not apply.
    """
    for key, held in (("working_voltage_v", voltage), ("altitude_m", basis.get("altitude_m"))):
        if key in inputs and (held is None or inputs[key] < held):
            return False
    for key in ("overvoltage_category", "pollution_degree", "material_group"):
        if key in inputs and inputs[key] != basis.get(key):
            return False
    return "insulation" not in inputs or inputs["insulation"] == insulation


#: What each mains_to_mains figure is compared with: the insulation, the location and the row figure of the table rows that give its floor.
MAINS_TO_MAINS_FLOORS = (("clearance_mm", "basic", "conductor", "clearance_mm"),
                         ("terminal_clearance_mm", "basic", "terminal", "clearance_mm"),
                         ("creepage_ahead_of_fuse_mm", "basic", "conductor", "creepage_mm"),
                         ("creepage_mm", None, "conductor", "creepage_mm"))


def mains_to_mains_floor(design: Design, record: str, signed: Signed, voltage: float) -> List[Violation]:
    """What is wrong with the signed mains_to_mains figures against the floor the record's own table rows give.

    A figure's floor is the largest figure over the applicable rows of the
    insulation and location that figure is read from: basic for all but the
    creepage downstream of the entry fuse, which is functional where the
    mapping holds downstream_basis and basic otherwise; terminal for the
    terminal clearance and conductor, which a row stating no location is, for
    the rest. A row must state its insulation to be read here. Where a row is
    at exactly the basis working voltage, the derived row, rows of the same
    insulation and location at a higher working voltage, the rows it was
    interpolated toward, are not read for that figure.
    """
    held = signed.mains_to_mains
    if held is None:
        return []
    basis = signed.basis
    found = []
    for key, insulation, location, figure_key in MAINS_TO_MAINS_FLOORS:
        insulation = insulation or ("functional" if "downstream_basis" in held else "basic")
        where = f"{record} mains_to_mains.{key}"
        given = []
        for position, row in enumerate(basis.get("table_rows") or []):
            inputs = row["inputs"]
            if (inputs.get("insulation") == insulation and inputs.get("location", "conductor") == location
                    and figure_key in row["figure"] and row_applies(inputs, basis, voltage, insulation)):
                given.append((position, row["figure"][figure_key], inputs.get("working_voltage_v")))
        if any(at is not None and abs(at - voltage) < 1e-9 for _, _, at in given):
            given = [(position, figure, at) for position, figure, at in given if at is None or at <= voltage + 1e-9]
        if not given:
            found.append(Violation(design.project, "separation_floor", where,
                                   f"no table row of the record gives a {figure_key} of {insulation} insulation at the "
                                   f"{location} that applies at working_voltage_v {voltage:g}, overvoltage_category "
                                   f"{basis['overvoltage_category']}, altitude_m {basis['altitude_m']:g}, so the signed "
                                   f"mains_to_mains.{key} has no floor to be held to; add the table row that gives it, "
                                   "stating its insulation and, for a terminal, its location"))
            continue
        floor = max(figure for _, figure, _ in given)
        if held[key] < floor - 1e-9:
            at = ", ".join(f"table_rows[{position}]" for position, figure, _ in given if figure == floor)
            found.append(Violation(design.project, "separation_floor", where,
                                   f"the signed mains_to_mains.{key} is {held[key]:g} mm, below the {floor:g} mm floor the "
                                   f"record's own table rows give ({at}); raise the signed figure to at least {floor:g} mm, "
                                   "or correct the row or the inputs it is read at"))
    return found


def separation_floor(design: Design, record: str, signed: Signed) -> List[Violation]:
    """What is wrong with the signed figures against the floor the record's own table rows give.

    The basis keys overvoltage_category, altitude_m and barrier_types are
    required here, and so is a working_voltage that begins with a number: a
    design that declares mains present and omits one fails by key. The floor
    for each figure is the largest of that figure over the applicable rows
    that give it; a figure with no applicable row to give it has no floor and
    fails, as does a signed figure below its floor.
    """
    basis = signed.basis
    found = []
    for key in FLOOR_KEYS:
        if key not in basis:
            found.append(Violation(design.project, "separation_floor", f"{record} {key}",
                                   f"the record lacks {key}, which a design that declares mains present must state so "
                                   "the floor its table rows give can be found; add it to the signed record"))
    voltage = basis_voltage(basis.get("working_voltage"))
    if voltage is None:
        found.append(Violation(design.project, "separation_floor", f"{record} working_voltage",
                               f"working_voltage is {basis.get('working_voltage')!r}, which does not begin with a number "
                               "of volts rms, so the rows' working_voltage_v cannot be compared with it; write it as "
                               "'<number> V rms'"))
    if found:
        return found
    strongest = max((entry["insulation"] for entry in basis["barrier_types"]), key=STRENGTH.get, default=None)
    rows = [(index, row) for index, row in enumerate(basis.get("table_rows") or [])
            if row_applies(row["inputs"], basis, voltage, strongest)]
    for index, key in enumerate(("clearance_mm", "creepage_mm")):
        given = [(position, row["figure"][key]) for position, row in rows if key in row["figure"]]
        where = f"{record} mains_to_low_voltage.{key}"
        if not given:
            found.append(Violation(design.project, "separation_floor", where,
                                   f"no table row of the record gives a {key} that applies at working_voltage_v {voltage:g}, "
                                   f"overvoltage_category {basis['overvoltage_category']}, altitude_m {basis['altitude_m']:g} and "
                                   f"{strongest or 'no'} insulation, so the signed {key} has no floor to be held to; "
                                   "add the table row that gives it, or correct the inputs the rows are read at"))
            continue
        floor = max(figure for _, figure in given)
        if signed[index] < floor - 1e-9:
            at = ", ".join(f"table_rows[{position}]" for position, figure in given if figure == floor)
            found.append(Violation(design.project, "separation_floor", where,
                                   f"the signed {key} is {signed[index]:g} mm, below the {floor:g} mm floor the record's own "
                                   f"table rows give ({at}); raise the signed figure to at least {floor:g} mm, or correct "
                                   "the row or the inputs it is read at"))
    return found + mains_to_mains_floor(design, record, signed, voltage)


#: The two rules written after the signed rule to hold a non-plated hole and a plated hole to the signed distance.
HOLE_RULE = f"{RESERVED}: mounting hole"
PLATED_RULE = f"{RESERVED}: plated hole"
#: The pad types of a drilled pad, plated and not.
DRILLED = ("thru_hole", "np_thru_hole")


def drilled(pad: list) -> bool:
    """Whether a pad is a drilled hole, plated or not."""
    return len(pad) > 2 and str(pad[2]) in DRILLED and sexpr.child(pad, "drill") is not None


def hole_footprints(tree: list) -> List[str]:
    """The references of the footprints that are fixings: at least one pad, each a drilled hole, and any of four marks.

    A footprint with a pad that is not drilled, a surface-mount pad, is a part.
    One of drilled pads is a fixing when every pad is non-plated, or it is left
    out of the bill of materials (KiCad's footprint attribute exclude_from_bom,
    which its stock mounting-hole footprints carry), or its library item name
    begins with MountingHole, or it has exactly one pad, plated and on no net.
    The last keeps a forgotten bill-of-materials flag on a custom plated
    mounting pad from skipping the extent checks. A plated pad on a net is an
    electrical terminal, as a blade-tab terminal or a one-pin part is, and is no
    mark of a fixing by being the footprint's only pad; the net is the one the
    layout gives the pad, read as the copper measure reads it, so a net written
    twice or malformed raises Unreadable. A non-plated hole in any other
    footprint is held by the hole rules. A copperless tooling hole (is_copperless_tooling) is never a
    fixing: it is an empty hole that holds nothing and bridges nothing to a
    chassis, so the mounting-hole distance to Mains does not apply to it; the
    tooling-hole rules hold it.
    """
    table = board_geometry.net_table(tree)
    found = []
    for reference, footprint in board_footprints(tree).items():
        pads = sexpr.children(footprint, "pad")
        if not pads or not all(drilled(pad) for pad in pads):
            continue
        name = str(footprint[1]).split(":")[-1] if len(footprint) > 1 else ""
        if is_copperless_tooling(footprint):
            continue
        if (all(str(pad[2]) == "np_thru_hole" for pad in pads) or "exclude_from_bom" in (sexpr.child(footprint, "attr") or [])
                or name.startswith("MountingHole")
                or (len(pads) == 1 and not board_geometry.item_net(pads[0], table, f"a pad of the footprint {reference}"))):
            found.append(reference)
    return sorted(found)


def hole_rules(distance: float) -> str:
    """The rules, in KiCad's own form, holding every hole to `distance` mm of a Mains-class item on every layer.

    A non-plated hole is held by its hole and the pad it is drilled through;
    a plated hole on a net outside Mains is held by its hole. A fixing's own
    pad copper and courtyard are measured from the layout file by fixing_gaps.
    """
    return (f'(rule "{HOLE_RULE}"\n\t(condition "A.Pad_Type == \'NPTH, mechanical\' && B.hasNetclass(\'Mains\')")\n'
            f'\t(constraint hole_clearance (min {distance:g}mm))\n\t(constraint physical_clearance (min {distance:g}mm)))\n'
            f'(rule "{PLATED_RULE}"\n\t(condition "A.Pad_Type == \'Through-hole\' && !A.hasNetclass(\'Mains\') && '
            f'B.hasNetclass(\'Mains\')")\n\t(constraint hole_clearance (min {distance:g}mm)))\n')


def hole_probes(nonce: str, tree: list) -> Tuple[str, List[str]]:
    """The assertion rules that show KiCad matches the pad-type conditions the hole rules use, and the names they must fire as.

    One probe for a non-plated pad and one for a plated one, each limited to
    the first footprint of the layout (in reference order) that has such a
    pad, so a probe reports once and cannot crowd the report. A kind the
    layout has no pad of, or only on references that cannot be written into
    a condition, is given no probe.
    """
    text, expected = "", []
    for kind, pad_type, condition in (("non-plated", "np_thru_hole", "NPTH, mechanical"), ("plated", "thru_hole", "Through-hole")):
        names = sorted(name for name, footprint in board_footprints(tree).items()
                       if not UNWRITABLE & set(name)
                       and any(len(pad) > 2 and str(pad[2]) == pad_type for pad in sexpr.children(footprint, "pad")))
        if names:
            rule = f"{RESERVED} {nonce}: {kind} hole item"
            text += (f'(rule "{rule}"\n\t(condition "A.Pad_Type == \'{condition}\' && A.Reference == \'{names[0]}\'")\n'
                     '\t(constraint assertion "false"))\n')
            expected.append(rule)
    return text, expected


def fixing_extents(tree: list, holes: Sequence[str], mains: Set[str]) -> Dict[str, List[Tuple[str, List[Tuple[float, float]]]]]:
    """Each mounting-hole footprint's extent: a polygon for each of its pads' copper and one for its courtyard.

    A pad on a Mains net is left out, being the fixing's own Mains copper. The
    courtyard is the one on the side the footprint is placed on, and a
    footprint that draws none is measured by its pads alone.
    """
    table = board_geometry.net_table(tree)
    found = {}
    for footprint in sexpr.children(tree, "footprint"):
        name = board_geometry.reference(footprint)
        if name not in holes:
            continue
        extents = [(f"pad {pad.number or '(unnumbered)'}", pad.outline())
                   for pad in board_geometry.footprint_pads(footprint, table) if pad.net not in mains]
        layer = sexpr.child(footprint, "layer")
        yard = courtyard(footprint, "B" if layer is not None and len(layer) > 1 and str(layer[1]).startswith("B.") else "F", name)
        if yard is not None:
            extents.append(("courtyard", yard))
        found[name] = extents
    return found


def fixing_gaps(design: Design, tree: list, fills, holes: Sequence[str], mains: Set[str], distance: float) -> List[Violation]:
    """Every mounting hole whose pad copper or courtyard stands inside `distance` mm of a pad, track, via or pour fill of a Mains net.

    The Mains copper is measured on every copper layer, a fixing being a hole
    through the board. The copper of the net a fixing's own pads are on is its
    own and is not measured against it; every other Mains copper is, including
    another fixing's Mains pad. A gap of exactly `distance` meets it. One
    failure is reported for each fixing extent, net and kind of copper, at the
    nearest gap found.
    """
    if not holes:
        return []
    stack = copper_layers(tree)
    every = board_geometry.pads(tree)
    held = set(holes)
    pieces = [(None, piece) for piece in copper_pieces(tree, stack, [pad for pad in every if pad.reference not in held], fills)
              if piece.net in mains]
    pieces += [(pad.reference, Piece("pad", pad.net, [layer for layer in stack if pad.on(layer)], [pad.outline()]))
               for pad in every if pad.reference in held and pad.net in mains]
    extents = fixing_extents(tree, holes, mains)
    own_nets = {name: {pad.net for pad in every if pad.reference == name and pad.net in mains} for name in holes}
    found = []
    for name in holes:
        nearest: Dict[Tuple[str, str, str], Tuple[float, Piece]] = {}
        for label, polygon in extents.get(name, []):
            xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
            for owner, piece in pieces:
                if owner == name or piece.net in own_nets[name]:
                    continue
                left, top, right, bottom = piece.bounds
                if left > max(xs) + distance or right < min(xs) - distance or top > max(ys) + distance or bottom < min(ys) - distance:
                    continue
                gap = min(board_geometry.polygon_distance(polygon, other) for other in piece.polygons)
                key = (label, piece.net, piece.kind)
                if gap < distance - ROUNDING and (key not in nearest or gap < nearest[key][0]):
                    nearest[key] = (gap, piece)
        for (label, net, kind), (gap, piece) in sorted(nearest.items()):
            found.append(Violation(
                design.project, "mounting_hole", f"{design.layout} {name} {label}; {kind} of {net} on {', '.join(piece.layers)}",
                f"the {label} of the mounting hole {name} stands {gap:.3f} mm from a {kind} of Mains-class net {net} on "
                f"{', '.join(piece.layers)}, inside the {distance:g} mm that is the larger of the signed clearance and "
                "creepage, whether or not the fixing is bonded to protective earth; move the hole or the Mains copper apart, "
                "or revise the signed basis"))
    return found


def drilled_hole(pad: list, at: Tuple[float, float, float], what: str) -> board_geometry.Shape:
    """The drilled hole of a pad as a shape on the board: a disc for a round drill, a capsule for an oval one."""
    drill = sexpr.child(pad, "drill")
    own = sexpr.child(pad, "at")
    centre = board_geometry.placed(board_geometry.xy(own, what), at)
    angle = board_geometry.number(own, 3, what) if len(own) > 3 else 0.0
    sizes = [board_geometry.number(drill, index, what) for index in range(1, len(drill))
             if not isinstance(drill[index], list) and str(drill[index]) != "oval"]
    if not sizes or min(sizes) <= 0:
        raise board_geometry.Unreadable(f"{what} has a drill the check cannot size from the board file")
    width, height = sizes[0], sizes[-1]
    if width == height:
        return board_geometry.Shape([board_geometry.disc(centre, width / 2)])
    half = abs(width - height) / 2
    along = board_geometry.turned((half, 0.0) if width > height else (0.0, half), angle)
    ends = [(centre[0] - along[0], centre[1] - along[1]), (centre[0] + along[0], centre[1] + along[1])]
    return board_geometry.Shape(board_geometry.swept(ends, min(width, height)))


class HoleGap:
    """A plated hole of a part, a piece of Mains copper near it, and the two distances measured between them."""

    def __init__(self, reference: str, number: str, net: str, piece: Piece, straight: float, route: float, rounds: int):
        self.reference, self.number, self.net, self.piece = reference, number, net, piece
        self.straight, self.route, self.rounds = straight, route, rounds


def part_plated_holes(tree: list, fixings: Sequence[str], mains: Set[str]) -> List[Tuple[str, str, str, board_geometry.Shape]]:
    """The plated holes of the parts, a fixing's left out, on a net outside Mains: (reference, pad number, net, the hole)."""
    table = board_geometry.net_table(tree)
    held = set(fixings)
    found = []
    for reference, footprint in board_footprints(tree).items():
        if reference in held:
            continue
        what = f"a pad of the footprint {reference}"
        at = board_geometry.placement(footprint, what)
        for node in sexpr.children(footprint, "pad"):
            if not drilled(node) or str(node[2]) != "thru_hole":
                continue
            net = board_geometry.item_net(node, table, what)
            if net in mains:
                continue
            found.append((reference, str(node[1]) if len(node) > 1 else "", net, drilled_hole(node, at, what)))
    return found


def plated_hole_gaps(tree: list, fills, mains: Set[str], clearance: float, creepage: float) -> List[HoleGap]:
    """Every plated hole of a part on a net outside Mains that stands too near Mains copper, at its nearest piece by the way round.

    A part's plated hole is held to `clearance` by the straight distance from
    its edge to the Mains copper, and to `creepage` by the shortest way between
    them that crosses no barrier slot, as the cross-layer rule holds a pair; a
    pair with no slot between is held to the larger figure by either. The hole
    goes through the board, so Mains copper on every layer counts. A fixing's
    plated hole is left to the straight measure of the rule KiCad is given.
    """
    stack = copper_layers(tree)
    holes = part_plated_holes(tree, hole_footprints(tree), mains)
    if not holes:
        return []
    reach = max(clearance, creepage)
    ways = board_geometry.Detours(board_geometry.barrier_slots(tree))
    pieces = [piece for piece in copper_pieces(tree, stack, board_geometry.pads(tree), fills) if piece.net in mains and piece.polygons]
    shapes: Dict[int, board_geometry.Shape] = {}
    found = []
    for reference, number, net, hole in holes:
        nearest: Optional[HoleGap] = None
        for piece in pieces:
            left, top, right, bottom = piece.bounds
            if (left > hole.bounds[2] + reach or right < hole.bounds[0] - reach
                    or top > hole.bounds[3] + reach or bottom < hole.bounds[1] - reach):
                continue
            shape = shapes.setdefault(id(piece), board_geometry.Shape(piece.polygons))
            straight = board_geometry.shape_distance(hole, shape, reach)
            if straight >= reach - ROUNDING:
                continue
            route, rounds = straight, 0
            if straight >= clearance - ROUNDING:
                route, rounds = board_geometry.route_length(hole, shape, ways, creepage, straight)
                if route >= creepage - ROUNDING:
                    continue
            if nearest is None or route < nearest.route:
                nearest = HoleGap(reference, number, net, piece, straight, route, rounds)
        if nearest is not None:
            found.append(nearest)
    return found


#: A pad as KiCad's report describes it: a through-hole pad as "PTH pad 2 [/net] of J1", one of no name by its net alone.
REPORTED_HOLE = re.compile(r"\bpad (?:(\S+) (?:\[.*\] )?|\[.*\] )of (\S+)\s*$", re.IGNORECASE)
DISTANCE_REPORTED = re.compile(r"actual ([0-9.]+) mm")


def measured_pad_keys(tree: list, holes: Sequence[Tuple[str, str, str, board_geometry.Shape]]) -> Set[Tuple[str, str]]:
    """The (pad number, reference) of each plated hole in `holes` that names exactly one pad of the whole layout.

    A reference two footprints share, or a pad number a footprint repeats, names no one hole: KiCad's line for such a
    key cannot be told from the line of a hole nothing measured, so the key is left out and its line is kept.
    """
    count: Dict[Tuple[str, str], int] = {}
    for footprint in sexpr.children(tree, "footprint"):
        for pad in sexpr.children(footprint, "pad"):
            key = (str(pad[1]) if len(pad) > 1 else "", board_geometry.reference(footprint))
            count[key] = count.get(key, 0) + 1
    return {(number, reference) for reference, number, _, _ in holes if count.get((number, reference)) == 1}


def held_by_route(item: dict, parts: Set[Tuple[str, str]]) -> bool:
    """Whether an item of KiCad's report is the plated hole of a part, which plated_hole_gaps measures from the layout instead."""
    named = REPORTED_HOLE.search(str(item.get("description", "")))
    return bool(named) and ((named.group(1) or "", named.group(2)) in parts)


def plated_hole_violations(design: Design, gaps: Sequence[HoleGap], signed: Signed) -> List[Violation]:
    """One failure for each part's plated hole, at the nearest Mains item: the hole, the item and both distances measured."""
    found = []
    for gap in gaps:
        hole = f"pad {gap.number or '(unnumbered)'} [{gap.net or NO_NET}] of {gap.reference}"
        item = f"{gap.piece.kind} of {gap.piece.net} on {', '.join(gap.piece.layers)}"
        way = f" and {gap.route:.3f} mm by the shortest way round the barrier slots" if gap.straight >= signed[0] else ""
        found.append(Violation(
            design.project, "mounting_hole", f"{design.layout} {hole}; {item}",
            f"a plated hole on a net outside Mains stands {gap.straight:.3f} mm in a straight line{way} "
            f"from a {item}, the hole of {hole}, inside the signed clearance of {signed[0]:g} mm in a straight line or the signed "
            f"creepage of {signed[1]:g} mm by the shortest way that crosses no barrier slot; move the hole or the Mains copper "
            "apart, or revise the signed basis"))
    return found


def mounting_holes(kicad_cli: str, design: Design, copy: str, layout: str, rules_copy: str, existing: str,
                   signed: Signed, nonce: str, net: Optional[str], tree: list, mains: Set[str], fills=()) -> List[Violation]:
    """Every hole, plated hole or fixing the layout puts inside the larger of the signed figures of a Mains item.

    The distance is the larger of the signed clearance and creepage, on every
    layer, however the fixing is bonded. A fixing's pad copper and courtyard
    are measured from the layout file against the Mains copper, `fills` being
    the layout's fills as KiCad has refilled them. A second KiCad run on the
    copy, after the signed rule and the Mains class are known, holds the rules
    hole_rules writes after them, with a probe for each kind of pad the layout
    has, which must fire for the rules' pad-type conditions to be known to
    match; only the rules' own findings are read. A design with no hole is held
    to nothing for that: its rules fire on nothing. The rules text is handed to
    KiCad without its creepage constraints, which this pass never reads and
    which are the slow part of a KiCad run on a poured board; the creepage
    pass judges the creepage.

    A plated hole of a part, a fixing's left out, is not held by the straight
    distance KiCad reports: plated_hole_gaps measures it from the layout, the
    straight distance to the signed clearance and the shortest way round the
    barrier slots to the signed creepage, and KiCad's line for such a hole is
    dropped only when it is the line of a hole measured there that its reference
    and pad number name alone in the layout, KiCad's plated rule naming the hole
    as the one item that is not Mains. A fixing's plated hole and every
    non-plated hole keep the straight measure at the larger figure.
    """
    distance = max(signed[0], signed[1])
    try:
        measured = fixing_gaps(design, tree, fills, hole_footprints(tree), mains, distance)
        measured += plated_hole_violations(design, plated_hole_gaps(tree, fills, mains, signed[0], signed[1]), signed)
        parts = measured_pad_keys(tree, part_plated_holes(tree, hole_footprints(tree), mains))
    except board_geometry.Unreadable as unread:
        return [Violation(design.project, "design_unreadable", design.layout,
                          f"the layout's copper cannot be read for the distance of its mounting holes from Mains ({unread})")]
    probes, expected = hole_probes(nonce, tree)
    with open(rules_copy, "w", encoding="utf-8") as handle:
        handle.write(without_creepage(existing + appended_rules(signed, nonce, net) + hole_rules(distance) + probes))
    report, why = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", layout], copy)
    if report is None:
        return measured + [Violation(design.project, "mounting_hole", design.layout,
                                     f"the holes' distance to Mains cannot be checked: {why}")]
    if not fired(report, marker_rule(nonce)) and not cut_short(report):
        return measured + [Violation(design.project, "mounting_hole", design.layout,
                                     "KiCad did not load the rules that hold the holes to the signed distance from Mains, so no hole was checked")]
    if cut_short(report):
        return measured + [Violation(design.project, "mounting_hole", design.layout,
                                     f"KiCad's report was cut short at {REPORT_LIMIT} assertion failures, so a hole inside the "
                                     "distance may have been dropped from it; correct the design's own assertion failures first")]
    measured = measured + cut_lists(design, report, "mounting-hole pass")
    unmatched = [rule for rule in expected if not fired(report, rule)]
    if unmatched:
        return measured + [Violation(design.project, "mounting_hole", design.layout,
                                     "KiCad loaded the rules that hold the holes to the signed distance from Mains but "
                                     "matched no pad of a kind the layout has by its pad type, so a hole inside the "
                                     "distance would pass unseen; run the check with KiCad 10.0 or newer")]
    found = list(measured)
    seen = set()
    ours = tuple(f"(rule '{name}" for name in (HOLE_RULE, PLATED_RULE))
    for entry in without_tooling_lines(tree, report.get("violations") or []):
        description = entry.get("description", "")
        if not any(mark in description for mark in ours):
            continue
        items = entry.get("items") or []
        if PLATED_RULE in description and any(held_by_route(item, parts) for item in items):
            continue
        gap = DISTANCE_REPORTED.search(description)
        kind = "a plated hole on a net outside Mains" if PLATED_RULE in description else "a non-plated hole or its pad"
        location = "; ".join(item_text(item) for item in items) or design.layout
        pair = (kind, frozenset(item_text(item) for item in items))
        if pair in seen:
            continue
        seen.add(pair)
        found.append(Violation(design.project, "mounting_hole", location,
                               f"{kind} stands {gap.group(1) + ' mm' if gap else 'too close'} from a Mains-class item, inside "
                               f"the {distance:g} mm that is the larger of the signed clearance {signed[0]:g} mm and "
                               f"creepage {signed[1]:g} mm, whether or not the fixing is bonded to protective earth; move "
                               "the hole or the Mains copper apart, or revise the signed basis"))
    return found


# --- The pin allocation record and the connectivity it holds a design to ------


class Channel:
    """One entry of the pin allocation record: where a channel's net must land."""

    def __init__(self, channel: str, net: str, controller_pin: Optional[str], connector: Optional[str], connector_pin: Optional[str],
                 far_channel: Optional[str] = None, rail: Optional[str] = None):
        self.channel = channel
        self.net = net
        self.controller_pin = controller_pin
        self.connector = connector
        self.connector_pin = connector_pin
        self.far_channel = far_channel
        self.rail = rail


class PinChannels(list):
    """The channels of a pin allocation record, and whether the record declares that its design places no controller."""

    no_controller = False


#: A controller pin's own name: port letter, then number, as in PC6.
PORT_PIN = re.compile(r"P[A-Z][0-9]+")

#: What KiCad names a net no pin joins to anything, which carries no connection.
UNCONNECTED_NET = "unconnected-("

#: How KiCad begins the name of a net the designer left unnamed, wherever in a sheet path it sits.
GENERATED_NET = re.compile(r"(^|/)Net-\(")


def read_pin_record(yaml, root: str, design: Design, record: Optional[str], not_for_manufacture: bool
                    ) -> Tuple[Optional[List[Channel]], List[Violation]]:
    """The channels of the pin allocation record, or what stops it being usable.

    The record holds a list under `channels`; each entry holds `channel`, `net`
    and `controller_pin`, and `connector` with `connector_pin` unless the channel
    stays on the board. Keys the check does not read, such as the firmware's
    own, are ignored.

    A record whose top level carries `controller: none` declares that its design
    places no controller: each entry then carries no controller pin, a connector
    and its pin, and exactly one of `far_channel` and `rail`. In any record an
    entry carrying `rail` in place of a controller pin lists a connector pin that
    carries a supply or a return; its channel is a label and its net may be
    listed by more than one rail entry.
    """
    def fail(location: str, message: str) -> Tuple[None, List[Violation]]:
        return None, [Violation(design.project, "pin_allocation", location, message)]

    if record is None:
        return fail(os.path.join(design.directory, PIN_RECORD_NAME),
                    f"there is no {PIN_RECORD_NAME} in the design's folder or any folder above it, so there is no pin "
                    "allocation to hold the design's connectivity to; the record must list every channel's net, "
                    "controller pin, connector and connector pin before the board is ordered")
    try:
        with open(os.path.join(root, record), encoding="utf-8") as handle:
            data = strict_yaml(yaml, handle.read())
    except RecordForm as error:
        return fail(record, f"the pin allocation record cannot be parsed as the check reads it: {error}")
    except Exception as error:  # a YAML error, or a file that cannot be read
        return fail(record, f"the pin allocation record cannot be parsed ({' '.join(str(error).split())})")
    if not isinstance(data, dict):
        return fail(record, "the pin allocation record cannot be parsed: it is not a mapping of keys")
    entries = data.get("channels")
    if not isinstance(entries, list):
        return fail(f"{record} channels", "the record lacks channels, the list of the channels with the net, controller pin, "
                                           "connector and connector pin of each")
    if not entries:
        return fail(f"{record} channels", "the record lists no channel, so it would hold any design to nothing; list "
                                          "every channel the board carries")

    problems: List[Violation] = []
    channels = PinChannels()
    if "controller" in data:
        if data["controller"] == "none":
            channels.no_controller = True
        else:
            problems.append(Violation(design.project, "pin_allocation", f"{record} controller",
                                      f"controller is {data['controller']!r}, where the only value it takes is none, declaring "
                                      "that the design places no controller; leave the key out for a design that places one"))
    declared = channels.no_controller

    def text(entry: dict, key: str, where: str, required: bool = True) -> Optional[str]:
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and key == "connector_pin":
            value = str(value)
        if value is None:
            if required:
                problems.append(Violation(design.project, "pin_allocation", where, f"the entry lacks {key}"))
            return None
        if not isinstance(value, str) or not value.strip():
            problems.append(Violation(design.project, "pin_allocation", where,
                                      f"{key} is {value!r}, where it is the text naming the {key.replace('_', ' ')}"))
            return None
        return value.strip()

    for index, entry in enumerate(entries):
        where = f"{record} channels[{index}]"
        if not isinstance(entry, dict):
            problems.append(Violation(design.project, "pin_allocation", where,
                                      "the entry is not a mapping holding channel, net, controller_pin, connector and connector_pin"))
            continue
        name = text(entry, "channel", where)
        where = f"{record} channel {name}" if name else where
        net = text(entry, "net", where)
        rail = text(entry, "rail", where, required=False)
        far = text(entry, "far_channel", where, required=False)
        has_rail, has_far = "rail" in entry, "far_channel" in entry
        controller = None
        if declared:
            if "controller_pin" in entry:
                problems.append(Violation(design.project, "pin_allocation", where,
                                          "the record declares controller: none, so the entry carries no controller_pin; "
                                          "the pin it names belongs to the board that places the controller"))
            if has_rail == has_far:
                problems.append(Violation(design.project, "pin_allocation", where,
                                          "the entry carries " + ("both far_channel and rail" if has_rail else "neither far_channel nor rail")
                                          + "; give exactly one, the far channel another design's record lists, or the rail "
                                            "the pin carries"))
        elif has_rail:
            if "controller_pin" in entry:
                problems.append(Violation(design.project, "pin_allocation", where,
                                          "the entry carries both rail and controller_pin; a rail entry lists a supply or "
                                          "return pin and carries no controller pin"))
        else:
            controller = text(entry, "controller_pin", where)
        connector = text(entry, "connector", where, required=declared or has_rail)
        connector_pin = text(entry, "connector_pin", where, required=declared or has_rail)
        if (connector is None) != (connector_pin is None):
            problems.append(Violation(design.project, "pin_allocation", where,
                                      "the entry gives only one of connector and connector_pin; give both, or neither for a "
                                      "channel that stays on the board with no connector"))
        if name and net and (controller or declared or has_rail):
            channels.append(Channel(name, net, controller, connector, connector_pin, far, rail))

    if not declared and not any(channel.controller_pin for channel in channels) and not problems:
        problems.append(Violation(design.project, "pin_allocation", f"{record} channels",
                                  "the record lists no channel with a controller pin, so it holds a design that places no "
                                  "controller to nothing; a design that places none declares controller: none, and one that "
                                  "places a controller lists the channels it drives"))

    for label, key in (("channel", lambda c: c.channel), ("net", lambda c: None if c.rail else c.net),
                       ("controller pin", lambda c: c.controller_pin),
                       ("connector pin", lambda c: (c.connector, c.connector_pin) if c.connector else None)):
        seen: Dict[object, Channel] = {}
        for channel in channels:
            value = key(channel)
            if value is None:
                continue
            if value in seen:
                problems.append(Violation(design.project, "pin_allocation", f"{record} channel {channel.channel}",
                                          f"the {label} {value if isinstance(value, str) else ' pin '.join(value)} is listed for "
                                          f"channel {seen[value].channel} as well; each {label} is listed once"))
            seen.setdefault(value, channel)

    synthetic = data.get("synthetic")
    if "synthetic" in data and not isinstance(synthetic, bool):
        problems.append(Violation(design.project, "pin_allocation", f"{record} synthetic",
                                  f"synthetic is {synthetic!r}, where it is true on a record made only to prove the "
                                  "check and false or absent otherwise; write true or false"))
    elif synthetic is True and not not_for_manufacture:
        problems.append(Violation(design.project, "pin_allocation", f"{record} synthetic",
                                  "the record is marked synthetic, made only to prove the check, and the design is not "
                                  "marked not for manufacture (NOT_FOR_MANUFACTURE=true), so a proof record cannot let it pass"))
    if problems:
        return None, problems
    return channels, []


class PinNode:
    """One pin a net joins in KiCad's netlist: the part, the pin's number and the pin's own name."""

    def __init__(self, ref: str, pin: str, function: str):
        self.ref = ref
        self.pin = pin
        self.function = function

    def names(self) -> List[str]:
        """The names the pin answers to: its own name without the pin number KiCad appends, split at each slash."""
        name = self.function
        if name.endswith("_" + self.pin):
            name = name[:-len(self.pin) - 1]
        return [part for part in name.split("/") if part]

    def ports(self) -> List[str]:
        return [part for part in self.names() if PORT_PIN.fullmatch(part)]

    def describe(self) -> str:
        return f"{self.ref} pin {self.pin}"


def schematic_pin_nodes(netlist: list) -> Dict[str, List[PinNode]]:
    """Every net in KiCad's own netlist of the schematic: name -> the pins it joins, each with its pin name."""
    nets: Dict[str, List[PinNode]] = {}
    for group in walk(netlist, "nets"):
        for net in sexpr.children(group, "net"):
            name = sexpr.child(net, "name")
            if name is None or len(name) < 2:
                continue
            pins = []
            for node in sexpr.children(net, "node"):
                ref, pin, function = sexpr.child(node, "ref"), sexpr.child(node, "pin"), sexpr.child(node, "pinfunction")
                if ref is not None and len(ref) > 1 and pin is not None and len(pin) > 1:
                    pins.append(PinNode(str(ref[1]), str(pin[1]), str(function[1]) if function is not None and len(function) > 1 else ""))
            nets[str(name[1])] = pins
    return nets


def connectivity(design: Design, record: str, channels: List[Channel], nets: Dict[str, List[PinNode]]) -> List[Violation]:
    """The ways the schematic's netlist departs from the channels of the pin allocation record.

    A record names a net as the schematic writes it, or without the leading
    slash KiCad puts before a net of the top sheet. A controller pin is any pin
    named as a port pin, such as PC6, on a part the record names no connector
    for, and a connector pin is any pin of a connector reference the record names.
    An entry with no controller pin, a rail or far channel entry, is held to its
    connector pin alone; a record that declares no controller leaves the port
    pins of a part to `controller_part`, which names the part.
    """
    def fail(location: str, message: str) -> Violation:
        return Violation(design.project, "connectivity", location, message)

    connectors = {channel.connector for channel in channels if channel.connector}
    found: List[Violation] = []

    def pins_of(net: str) -> Optional[Tuple[str, List[PinNode]]]:
        for name in (net, "/" + net, net[1:] if net.startswith("/") else net):
            if name in nets:
                return name, nets[name]
        return None

    for channel in channels:
        where = f"{record} channel {channel.channel}"
        wanted = " and ".join(
            ([f"controller pin {channel.controller_pin}"] if channel.controller_pin else [])
            + ([f"connector pin {channel.connector} pin {channel.connector_pin}"] if channel.connector else []))
        reached = pins_of(channel.net)
        if reached is None:
            found.append(fail(where, f"channel {channel.channel}: the record lists net {channel.net}, which the design does "
                                     f"not have; the record names {wanted}"))
            continue
        name, pins = reached
        controller = sorted({port for pin in pins if pin.ref not in connectors for port in pin.ports()})
        if channel.controller_pin and channel.controller_pin not in controller:
            found.append(fail(where, f"channel {channel.channel}: net {name} reaches "
                                     f"{'controller pin ' + ', '.join(controller) if controller else 'no controller pin'}, "
                                     f"where the record names controller pin {channel.controller_pin}"))
        if channel.connector and not any(pin.ref == channel.connector and pin.pin == channel.connector_pin for pin in pins):
            landed = sorted(pin.describe() for pin in pins if pin.ref in connectors or re.fullmatch(r"J[0-9]+", pin.ref))
            found.append(fail(where, f"channel {channel.channel}: net {name} reaches "
                                     f"{'connector pin ' + ', '.join(landed) if landed else 'no connector pin'}, "
                                     f"where the record names connector pin {channel.connector} pin {channel.connector_pin}"))

    listed_controller = {channel.controller_pin for channel in channels if channel.controller_pin}
    declared = getattr(channels, "no_controller", False)
    listed_connector = {(channel.connector, channel.connector_pin) for channel in channels if channel.connector}
    for name in sorted(nets):
        if name.startswith(UNCONNECTED_NET):
            continue
        for pin in nets[name]:
            if pin.ref in connectors:
                if (pin.ref, pin.pin) not in listed_connector:
                    found.append(fail(f"{design.schematic} {pin.describe()}",
                                      f"net {name} is on connector pin {pin.describe()}, which the record does not list; "
                                      "list the channel it carries, or take the connection off the pin"))
            elif pin.ports() and not declared and not listed_controller.intersection(pin.ports()):
                found.append(fail(f"{design.schematic} {pin.describe()}",
                                  f"net {name} is on controller pin {', '.join(pin.ports())} ({pin.describe()}), which the "
                                  "record does not list; list the channel it carries, or take the connection off the pin"))
    return found


# --- The controller part record and the controller a design places ----------------


class ControllerRecord:
    """The controller part record as read: the maker's part number, the catalogue number and the port pins the part has."""

    def __init__(self, path: str, part: str, lcsc: str, pins: Set[str]):
        self.path = path
        self.part = part
        self.lcsc = lcsc
        self.pins = pins


def machine_folder(directory: str) -> Optional[str]:
    """A design's machine folder, hardware/<machine>: the first folder below hardware/ that holds the design.

    A design directly under hardware/, or outside it, has none, and neither has one under hardware/proof/, which
    holds proof designs and not a machine's.
    """
    parts = directory.replace(os.sep, "/").split("/")
    return "/".join(parts[:2]) if len(parts) >= 2 and parts[0] == "hardware" and parts[1] != "proof" else None


def other_designs_records(design: Design, designs: List[Design], tracked: Set[str], root: str, own: Optional[str]) -> List[str]:
    """The pin allocation records the other designs in this design's machine folder are held to, repository-relative.

    A record is another design's when a different design in the machine folder finds it, and the record this design is
    itself held to is not counted, so a record shared by both says nothing about the far side.
    """
    folder = machine_folder(design.directory)
    if folder is None:
        return []
    found: List[str] = []
    for other in designs:
        if other.project == design.project or not (other.directory + "/").startswith(folder + "/"):
            continue
        record = find_record(root, other.directory, tracked, PIN_RECORD_NAME)
        if record and record != own and record not in found:
            found.append(record)
    return found


def far_channels(yaml, root: str, design: Design, record: str, channels: List[Channel], others: List[str]) -> List[Violation]:
    """The far channels of a record that declares no controller which no other design's record lists.

    A far channel is listed by another record when an entry there names it with a controller pin, whether or not it names a connector. An
    entry names a controller pin only when `controller_pin` is text that, stripped, is a port pin's name (stricter than the record's own parser,
    which requires only text, and the test the controller part rule applies), the entry carries neither `rail` nor `far_channel`, and its `channel` is text; anything else lists nothing, since the other
    design's own check, not this one, refuses such an entry. A record that cannot be read lists none, and its own design fails for it.
    """
    listed: Set[str] = set()
    for other in others:
        try:
            with open(os.path.join(root, other), encoding="utf-8") as handle:
                data = strict_yaml(yaml, handle.read())
        except Exception:  # unreadable or malformed: the design it belongs to fails for it
            continue
        entries = data.get("channels") if isinstance(data, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or "rail" in entry or "far_channel" in entry or not isinstance(entry.get("channel"), str):
                continue
            pin = entry.get("controller_pin")
            if isinstance(pin, str) and PORT_PIN.fullmatch(pin.strip()) is not None:
                listed.add(entry["channel"].strip())
    return [Violation(design.project, "pin_allocation", f"{record} channel {channel.channel}",
                      f"channel {channel.channel} names far channel {channel.far_channel}, which no other design's record in "
                      f"the machine folder lists with a controller pin ({', '.join(others) if others else 'it has no other design with a record'}); "
                      "list it in the record of the board that places the controller, or correct the name")
            for channel in channels if channel.far_channel and channel.far_channel not in listed]


def read_controller_record(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                           ) -> Tuple[Optional[ControllerRecord], Optional[str], List[Violation]]:
    """The controller part record the design's folders hold, its path, and the violations of its form.

    No record at all gives no path and no violation, since a design that places no controller needs none; whether
    one is owed is `controller_part`'s to say. A record that cannot be used gives its path and no record.
    """
    data, reading = read_optional(yaml, root, repository, design, CONTROLLER_RECORD_NAME, "controller_record",
                                  "controller part record", CONTROLLER_KEYS, not_for_manufacture)
    if reading is None:
        return None, None, []
    if data is not None and data.get("synthetic") is not True:
        own = machine_folder(design.directory)
        if os.path.dirname(reading.record) != own:
            reading.bad("", f"the {reading.what} is not marked synthetic and is not in the machine's own folder "
                            f"({own or 'the design is in no machine folder, so it has none'}), and only the record "
                            "there names the selected controller; a record nearer the design cannot stand in for it, so "
                            "remove this record, or mark it synthetic if it is made only to prove the check")
    if data is not None:
        for key in ("part", "lcsc"):
            if key in data:
                reading.text(key, data[key])
        pins = data.get("pins")
        if "pins" in data and reading.listed("pins", pins, "port pins"):
            for index, pin in enumerate(pins):
                if not isinstance(pin, str) or PORT_PIN.fullmatch(pin) is None:
                    reading.bad(f"pins[{index}]", f"pins[{index}] is {pin!r}, where it is a port pin's name, port letter "
                                                  "then number, as in PC6")
            reading.distinct("pins", [pin for pin in pins if isinstance(pin, str)], "the pin")
    if reading.found:
        return None, reading.record, reading.found
    return ControllerRecord(reading.record, data["part"].strip(), data["lcsc"].strip(), set(data["pins"])), reading.record, []


def controller_part(design: Design, path: Optional[str], record: Optional[ControllerRecord], channels: Optional[List[Channel]],
                    pin_record: Optional[str], nets: Dict[str, List[PinNode]],
                    placed: Dict[str, Dict[str, Optional[str]]]) -> List[Violation]:
    """The ways the controller a design places departs from the controller part record.

    A controller is every placed part with a pin named as a port pin, the test the connectivity check applies, so a
    design that places none is not held to the record at all. Each controller's LCSC field must equal the record's
    catalogue number, and each channel of the pin allocation record must name a controller pin the part has.

    A design whose pin allocation record declares that it places no controller fails for each part that has a
    port-named pin and for each part whose catalogue number is the record's, naming the part; with no usable record
    only the port-named pins are looked for.
    """
    controllers = sorted({pin.ref for pins in nets.values() for pin in pins if pin.ports()})
    if getattr(channels, "no_controller", False):
        found = [Violation(design.project, "controller_part", f"{design.schematic} {ref}",
                           f"the pin allocation record {pin_record} declares controller: none, but the design places {ref}, "
                           "a part with port-named pins; remove the declaration and list the channels the controller drives, "
                           "or take the part off the board")
                 for ref in controllers]
        if record is not None:
            found += [Violation(design.project, "controller_part", f"{design.schematic} {ref}",
                                f"the pin allocation record {pin_record} declares controller: none, but the design places "
                                f"{ref}, which carries the catalogue number {record.lcsc} of the selected {record.part}; "
                                "remove the declaration, or take the part off the board")
                      for ref in sorted(placed)
                      if ref not in controllers and ((placed[ref] or {}).get("lcsc") or "").strip() == record.lcsc]
        return found
    if not controllers:
        return []
    if path is None:
        return [Violation(design.project, "controller_record", os.path.join(design.directory, CONTROLLER_RECORD_NAME),
                          f"there is no {CONTROLLER_RECORD_NAME} in the design's folder or any folder above it, so there is "
                          f"no selected controller to hold the design to; the design places {', '.join(controllers)} with "
                          "port pins, and the record must name the part, its catalogue number and its port pins")]
    if record is None:
        return []
    found: List[Violation] = []
    for ref in controllers:
        number = ((placed.get(ref) or {}).get("lcsc") or "").strip()
        if number != record.lcsc:
            found.append(Violation(
                design.project, "controller_part", f"{design.schematic} {ref}",
                f"the controller {ref} " + (f"has the catalogue number {number}" if number else "has no LCSC field")
                + f", where the controller part record names {record.lcsc}, the selected {record.part}; build the board "
                  "around the selected part, or change the selection before the board is ordered"))
    for channel in channels or []:
        if channel.controller_pin and channel.controller_pin not in record.pins:
            found.append(Violation(
                design.project, "controller_part", f"{pin_record} channel {channel.channel}",
                f"channel {channel.channel} names controller pin {channel.controller_pin}, which the selected "
                f"{record.part} does not have; the controller part record lists the pins it has"))
    return found


# --- The parts specification record and the catalogue extract -------------------

PARTS_RECORD_NAME = "parts-specification.yaml"
CATALOGUE_NAME = "catalogue-extract.yaml"

#: The keys a position of the specification record holds; reference and lcsc are required, and class is
#: required of every position by the derated-voltage rule, which reports a position without it.
POSITION_KEYS = ("reference", "value", "package", "rating", "lcsc", "class", "fitted", "fitted_by", "jumper_on")
#: The one value of a position's optional `fitted` key: the position is not fitted (do not populate). A position with
#: no `fitted` key is fitted.
NOT_FITTED = "no"
#: The two values of a position's optional `fitted_by` key: who fits the part, the assembler or the owner (by hand after
#: delivery). The production-files step requires it of every position it writes into either file set.
FITTERS = ("assembler", "owner")
#: The third value of `fitted_by`: the position is not a part to be fitted by anyone (a mounting hole, a fiducial, a net
#: tie: copper or drilling only, no bill-of-materials line). It is in neither file set of the production-files step.
NOT_A_PART = "none"
FITTED_BY_VALUES = FITTERS + (NOT_A_PART,)
#: A position's `lcsc` where it has no catalogue number.
NO_CATALOGUE_NUMBER = "none"


def comment_problem(comment: object) -> Optional[str]:
    """Why `comment` is not an entry's parts-list comment (one line of plain text, not blank, no comma), or None."""
    if (not isinstance(comment, str) or not comment.strip() or "," in comment
            or any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") for c in comment)):
        return (f"{comment!r}, where it is one line of plain text, not blank, with no comma (a comma joins several "
                "values, and the parts list is comma-separated) and no control or separator character")
    return None


def is_numbered(number: object) -> bool:
    """Whether `number` is a real catalogue number: text, not blank once trimmed, and not `none` in any case. The one
    answer every check and tool uses to tell a numbered position from an unnumbered one."""
    return isinstance(number, str) and bool(number.strip()) and number.strip().lower() != NO_CATALOGUE_NUMBER


def fitter_problem(fitter: object, number: object) -> Optional[str]:
    """Why a position's `fitted_by` does not agree with its catalogue number, or None. A numbered part is fitted by the
    assembler or the owner, never `none`; a position with no number is not fitted by the assembler, which places only
    catalogue parts."""
    if not isinstance(fitter, str):
        return None
    numbered = is_numbered(number)
    if fitter == NOT_A_PART and numbered:
        return (f"fitted_by is {NOT_A_PART} but its catalogue number is {number.strip()}, so it is a part: write {' or '.join(FITTERS)}; "
                f"{NOT_A_PART} is for a position that is not a part (a hole, a fiducial, a net tie, a test point)")
    if fitter == "assembler" and not numbered:
        return ("fitted_by is assembler but it has no catalogue number, which the assembler needs to place a part: write owner "
                f"for a real part the owner supplies and fits, or {NOT_A_PART} for a position that is not a part")
    return None
def is_assembler_fitted(entry: object) -> bool:
    """Whether a record position is fitted by the assembler and not marked not fitted."""
    return (isinstance(entry, dict) and entry.get("fitted_by") == "assembler"
            and entry.get("fitted") != NOT_FITTED)


def jumper_judgement(positions: Dict[str, dict], drawn, absence: str = "the design draws no such part"
                     ) -> Tuple[Dict[str, str], List[Tuple[str, str]]]:
    """Tell a record position with no symbol that is explained from one that is not. `positions` holds the record's
    positions by reference and `drawn` the references the design draws; `absence` says, for a failure message, how the
    caller finds a position absent. Returns the valid shorting-jumper declarations
    (the position's reference to the header it sits on) and the failures, each a pair of the position's reference and
    the message. A position states `jumper_on` to say it is a loose shunt on that header; the declaration is valid when the
    position is not itself drawn and the header is drawn, listed, fitted by the assembler and not marked not fitted. An
    assembler-fitted position that is not drawn and has no valid declaration is a failure, and so is a declaration that is
    not valid."""
    drawn = set(drawn)
    valid: Dict[str, str] = {}
    failures: List[Tuple[str, str]] = []
    for reference, entry in positions.items():
        if "jumper_on" in entry:
            header = entry["jumper_on"]
            if reference in drawn:
                failures.append((reference, f"the position {reference} declares jumper_on {header}, but the design draws {reference}; "
                                            "a drawn position is not a loose shunt, so remove the declaration"))
            elif not isinstance(header, str) or not header.strip():
                failures.append((reference, f"the position {reference} declares jumper_on {header!r}, where it is the reference "
                                            "of the header the shunt sits on"))
            elif header not in drawn or header not in positions:
                failures.append((reference, f"the position {reference} declares jumper_on {header}, but the design draws no "
                                            f"position {header} that the record lists; name the header the shunt sits on"))
            elif not is_assembler_fitted(positions[header]):
                failures.append((reference, f"the position {reference} declares jumper_on {header}, but {header} is not fitted "
                                            "by the assembler (it is fitted by the owner or none, or marked not fitted), so "
                                            "no shunt rides on it at assembly; declare a header the assembler fits"))
            else:
                valid[reference] = header
        elif is_assembler_fitted(entry) and reference not in drawn:
            failures.append((reference, f"{reference} is marked for the assembler but {absence}, and no jumper_on declaration "
                                        "explains it; draw it, declare it a shorting jumper on its header with jumper_on, "
                                        "or remove the line"))
    return valid, failures


#: The keys an entry of the catalogue extract holds, every one required.
ENTRY_KEYS = ("lcsc", "library_class", "stock", "unit_price")
#: The keys an entry may hold beside them: a lifecycle mapping, which holds all three of LIFECYCLE_KEYS when present and
#: which the lifecycle rule requires on the entry of every part the design places, and a category, the first category
#: name of the part's parts-library record, a non-empty string when present, and a comment, the one line of plain text the
#: assembler's parts list carries for the number (not blank, no comma).
OPTIONAL_ENTRY_KEYS = ("lifecycle", "category", "comment")
#: The parts-library first category names of parts that have no supply pin, read on 2026-10-30 from the records of
#: C108051 (LITEON LTV-814S-TA1-A) and C899826 (onsemi MOC3052SVM). Optocouplers with a gate-driver or logic output and
#: digital isolators have supply pins and are not listed.
NO_SUPPLY_CATEGORIES = ("Transistor, Photovoltaic Output Optoisolators", "Triac, SCR Output Optoisolators")
LIFECYCLE_KEYS = ("status", "source", "read_on")
#: The lifecycle statuses an entry may state: the rule fails the first three below, and a part whose status states that no
#: source publishes one is not failed for that.
ACTIVE = "active"
NO_SOURCE = "no source publishes one"
UNFIT_STATUSES = ("not recommended for new designs", "end of life", "obsolete")
LIFECYCLE_STATUSES = (ACTIVE,) + UNFIT_STATUSES + (NO_SOURCE,)

DERATING_NAME = "derating-policy.yaml"
PIN_LIMITS_NAME = "pin-limits.yaml"
#: The keys of the derating policy record, of each class in it, and of the share each class states for a quantity.
DERATING_KEYS = ("source", "classes", "accepted_exceptions", "synthetic")
#: The keys of each owner-accepted exception the derating policy record may list.
DERATING_EXCEPTION_KEYS = ("position", "accepted_v", "reason", "bounded_by", "accepted_by", "accepted_on")
#: The keys a record may leave out, which the derating policy record states beyond its required ones.
DERATING_OPTIONAL_KEYS = ("synthetic", "accepted_exceptions")
#: The workmanship acceptance record the owner may keep beside a design, its keys, and the keys of each entry in it.
WORKMANSHIP_ACCEPTANCE_NAME = "workmanship-acceptance.yaml"
WORKMANSHIP_ACCEPTANCE_KEYS = ("accepted_workmanship", "synthetic")
WORKMANSHIP_ACCEPTANCE_OPTIONAL = ("synthetic",)
WORKMANSHIP_ENTRY_KEYS = ("rule", "scope", "count", "reason", "bounded_by", "accepted_by", "accepted_on")
#: The workmanship and neatness rules whose lines an entry of the record may accept, as the report names them.
ACCEPTABLE_WORKMANSHIP = ("workmanship_detour", "workmanship_pad_entry", "workmanship_pad_corner", "workmanship_width",
                          "workmanship_direction", "track_angle", "track_segment_length", "courtyards_overlap",
                          "test_point_courtyard", "designator_astray", "silk_overlap", "items_not_allowed", "pour_gap", "decoupling_via",
                          "starved_thermal", "silk_over_copper", "footprint_symbol_field_mismatch", "footprint_symbol_mismatch",
                          "lib_footprint_mismatch", "silk_line_width", "silk_text_height")
#: The severity policy record the owner may keep beside a design, its keys, and the keys of each entry in it.
SEVERITY_POLICY_NAME = "severity-policy.yaml"
SEVERITY_POLICY_KEYS = ("severity_policy", "synthetic")
SEVERITY_POLICY_OPTIONAL = ("synthetic",)
SEVERITY_ENTRY_KEYS = ("class", "severity", "count", "reason", "accepted_by", "accepted_on")
SEVERITIES = ("ERROR", "WARNING")
#: The classes of line, as the report names them by rule, a policy entry may name at either severity: silkscreen and
#: designator lines, routing-neatness lines, then the narrow-track and return-path lines. A class is added only by changing the check.
POLICY_CLASSES = ("silk_overlap", "silk_edge_clearance", "designator_astray", "reference_off_silkscreen", "track_angle",
                  "track_segment_length", "workmanship_direction", "workmanship_pad_entry", "workmanship_pad_corner",
                  "workmanship_detour", "track_width", "workmanship_width", "ground_return", "test_point_courtyard")
#: The policy classes whose lists KiCad cuts at REPORT_LIMIT, so their found count is a floor and not a count.
POLICY_CAPPED = ("track_angle", "track_segment_length")
#: Why a rule the check reports and the policy refuses is refused, for the ones that read like cosmetic lines.
NEVER_WARNING_POLICY = {
    "silk_over_copper": "KiCad reports silkscreen clipped by solder mask, and the check cannot tell silk over a pad's "
                        "solderable area, which is an error, from other cases",
    "courtyards_overlap": "two overlapping courtyards can mean parts that cannot be assembled or reworked, a manufacturing "
                          "consequence",
    "items_not_allowed": "it is a floorplan placement finding, which only the per-line acceptance record may excuse",
}
#: The rules the record never accepts though they read like workmanship, each with why.
NEVER_ACCEPTED_WORKMANSHIP = {
    "side_fiducials": "missing fiducials are not accepted by place: the parts that cause them move to the front, or the "
                      "board rules record carries the owner's signed assembler_fiducials statement",
    "hole_to_hole": "its shortfall is accepted only by a same_connector_pins entry of the separation basis record, since "
                    "the owner can vouch for a connector's use but not for an arbitrary pair of holes",
    "workmanship_rule": "it reports a rules file the check cannot read, so there is no measured line to accept",
    "workmanship_figure": "it reports a figure the project does not state, so there is no measured line to accept",
    "workmanship_pad_copper": "it reports a pad whose copper the check cannot measure, so there is no measured line to accept",
}
#: A line of a custom rule of the design, which KiCad words as (rule 'name' ...), and the name a line that is the whole of
#: its rule clause carries.
CUSTOM_RULE_LINE = re.compile(r"\(rule '")
REPORTED_RULE_NAME = re.compile(r"\(rule '([^']*)'\)")
#: The one form a floorplan region's rule takes in the design's rules file: named for its region with " region parts", one
#: condition naming the footprints it keeps out of an area, and the constraint that disallows a footprint.
FLOORPLAN_REGION_SUFFIX = " region parts"
FLOORPLAN_REGION_CONDITION = re.compile(r"A\.Type == 'Footprint' && A\.intersectsArea\('[^']+'\)(?: && A\.Reference != '[^']+')*")
CLASS_KEYS = ("class", "voltage", "power", "temperature")
SHARE_KEYS = ("share", "source")
#: The keys of the pin-limit record, of each power domain, part, part source and pin in it.
PIN_LIMITS_KEYS = ("domains", "parts", "synthetic")
DOMAIN_KEYS = ("name", "rail", "highest_voltage_v")
#: The keys a power domain may also state to ride on another domain's voltage.
RIDING_KEYS = ("rides_on", "fraction", "offset_v")
LIMIT_PART_KEYS = ("lcsc", "source", "pins")
LIMIT_SOURCE_KEYS = ("document", "revision", "section", "read_on")
LIMIT_PIN_KEYS = ("pin", "domain", "absolute_max_v", "absolute_min_v", "tolerates_driven_unpowered")
#: The keys the catalogue extract states of itself that the check requires.
EXTRACT_KEYS = ("read_on", "max_age_days", "entries")

ABSENT = "(absent)"


def iso_date(value) -> Optional[datetime.date]:
    """A calendar date written as YYYY-MM-DD, or None for anything else."""
    if isinstance(value, datetime.datetime):
        return None
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        try:
            return datetime.date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def load_yaml_record(yaml, root: str, repository: Repository, design: Design, name: str, rule: str, what: str
                     ) -> Tuple[Optional[dict], Optional[str], List[Violation]]:
    """The mapping in the nearest file `name` at or above the design, with its path, or why it cannot be used."""
    record = find_record(root, design.directory, repository.tracked, name)

    def fail(location: str, message: str) -> Tuple[None, Optional[str], List[Violation]]:
        return None, record, [Violation(design.project, rule, location, message)]

    if record is None:
        return fail(os.path.join(design.directory, name),
                    f"there is no {name} in the design's folder or any folder above it, so there is no {what} "
                    "to hold the design's parts to; the design's parts must be specified and checked before it is ordered")
    if record not in repository.tracked:
        return fail(record, f"the {what} {repository.untracked(record) or 'is not tracked in the repository'}; "
                            "the check holds a design only to a file the repository holds, so commit it")
    try:
        with open(os.path.join(root, record), encoding="utf-8") as handle:
            data = strict_yaml(yaml, handle.read())
    except RecordForm as error:
        return fail(record, f"the {what} cannot be parsed as the check reads it: {error}")
    except Exception as error:  # a YAML error, or a file that cannot be read
        return fail(record, f"the {what} cannot be parsed ({' '.join(str(error).split())})")
    if not isinstance(data, dict):
        return fail(record, f"the {what} cannot be parsed: it is not a mapping of keys")
    return data, record, []


def synthetic_problem(design: Design, rule: str, record: str, data: dict, what: str, not_for_manufacture: bool
                      ) -> List[Violation]:
    synthetic = data.get("synthetic")
    if "synthetic" in data and not isinstance(synthetic, bool):
        return [Violation(design.project, rule, f"{record} synthetic",
                          f"synthetic is {synthetic!r}, where it is true on a {what} made only to prove the check "
                          "and false or absent otherwise; write true or false")]
    if synthetic is True and not not_for_manufacture:
        return [Violation(design.project, rule, f"{record} synthetic",
                          f"the {what} is marked synthetic, made only to prove the check, and the design is not "
                          "marked not for manufacture (NOT_FOR_MANUFACTURE=true), so a proof record cannot let it pass")]
    return []


def read_specification(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                       ) -> Tuple[Optional[Dict[str, Dict[str, str]]], List[Violation]]:
    """The specification record's positions by reference, each its stated keys, or what stops it being usable."""
    what = "parts specification record"
    data, record, problems = load_yaml_record(yaml, root, repository, design, PARTS_RECORD_NAME, "parts_record", what)
    if data is None:
        return None, problems

    def bad(location: str, message: str) -> None:
        problems.append(Violation(design.project, "parts_record", f"{record} {location}".strip(), message))

    problems += synthetic_problem(design, "parts_record", record, data, what, not_for_manufacture)
    positions = data.get("positions")
    stated: Dict[str, Dict[str, str]] = {}
    if not isinstance(positions, list):
        bad("positions", f"the {what} lacks positions, the list holding one entry for each position the design places")
    elif not positions:
        bad("positions", f"the {what} lists no positions, so it would hold any design to nothing; list every "
                         "position the design places")
    else:
        for index, entry in enumerate(positions):
            where = f"positions[{index}]"
            if not isinstance(entry, dict):
                bad(where, f"{where} is not a mapping of the keys {', '.join(POSITION_KEYS)}")
                continue
            for key in sorted(set(map(str, entry)) - set(POSITION_KEYS)):
                bad(f"{where}.{key}", f"{where} holds the key '{key}', which is not one a position has: its keys are "
                                      f"{', '.join(POSITION_KEYS)}; correct the key's spelling, or remove it")
            for key in POSITION_KEYS:
                if key in entry and (not isinstance(entry[key], str) or not entry[key].strip()):
                    bad(f"{where}.{key}", f"{where}.{key} is {entry[key]!r}, where it is a non-empty string; quote a "
                                          "value that YAML would read as a number")
            for key in ("reference", "lcsc"):
                if key not in entry:
                    bad(f"{where}.{key}", f"{where} lacks {key}, which every position states")
            if isinstance(entry.get("fitted"), str) and entry["fitted"].strip() and entry["fitted"] != NOT_FITTED:
                bad(f"{where}.fitted", f"{where}.fitted is {entry['fitted']!r}, where its one value is '{NOT_FITTED}', "
                                       "a position not fitted (do not populate); leave the key out of a fitted position")
            if isinstance(entry.get("fitted_by"), str) and entry["fitted_by"].strip() and entry["fitted_by"] not in FITTED_BY_VALUES:
                bad(f"{where}.fitted_by", f"{where}.fitted_by is {entry['fitted_by']!r}, where it is one of "
                                          f"{', '.join(FITTED_BY_VALUES)}: who fits the part, or {NOT_A_PART} for a position "
                                          "that is not a part (a hole, a fiducial, a net tie)")
            mismatch = fitter_problem(entry.get("fitted_by"), entry.get("lcsc"))
            if mismatch:
                bad(f"{where}.fitted_by", f"{where} ({entry.get('reference')}): {mismatch}")
            reference = entry.get("reference")
            if isinstance(reference, str) and reference.strip():
                if reference in stated:
                    bad(f"{where}.reference", f"the position {reference} is listed more than once")
                stated[reference] = {key: entry[key] for key in POSITION_KEYS[1:]
                                     if isinstance(entry.get(key), str) and entry[key].strip()}
    return (None if problems else stated), problems


class Extract(NamedTuple):
    """The catalogue extract as the parts checks read it: each entry's stock, its lifecycle mapping (None where the
    entry has none) and its category (None where it has none) by catalogue number, and the age the extract allows a
    reading."""

    stock: Dict[str, object]
    lifecycle: Dict[str, Optional[Dict[str, object]]]
    max_age_days: Optional[int]
    category: Optional[Dict[str, Optional[str]]] = None
    record: Optional[str] = None


def aged_line(design: Design, rule: str, field: str, read_on: datetime.date, today: datetime.date, limit: int,
              allows: str, who: str = "") -> str:
    """The AGED report line of a dated record read longer ago than its limit: reported, never a violation.

    `allows` says whose limit it is, and `who` any catalogue numbers the reading covers.
    """
    return "AGED | " + " | ".join(clean(part) for part in (
        design.project, rule, field,
        f"read on {read_on.isoformat()}, {(today - read_on).days} days before today ({today.isoformat()}), past the "
        f"{limit} days {allows}{who}; reported, not failed: the order's parts list refuses it until it is read again"))


def read_extract(yaml, root: str, repository: Repository, design: Design, today: datetime.date,
                 not_for_manufacture: bool, aged: Optional[List[str]] = None
                 ) -> Tuple[Optional[Extract], List[Violation]]:
    """The catalogue extract's entries by catalogue number, or what stops it being usable.

    An extract dated later than today is still read, and the violation says so. One read longer ago than its own
    max_age_days is read too and is not a violation: `aged` receives its AGED report line.
    """
    what = "catalogue extract"
    data, record, problems = load_yaml_record(yaml, root, repository, design, CATALOGUE_NAME, "parts_record", what)
    if data is None:
        return None, problems
    usable = True

    def bad(location: str, message: str, rule: str = "parts_record") -> None:
        nonlocal usable
        if rule == "parts_record":
            usable = False
        problems.append(Violation(design.project, rule, f"{record} {location}", message))

    unsynthetic = synthetic_problem(design, "parts_record", record, data, what, not_for_manufacture)
    if unsynthetic:
        usable = False
        problems += unsynthetic
    for key in EXTRACT_KEYS:
        if key not in data:
            bad(key, f"the {what} lacks {key}")
    read_on = None
    if "read_on" in data:
        read_on = iso_date(data["read_on"])
        if read_on is None:
            bad("read_on", f"read_on {data['read_on']!s} is not a valid calendar date written as YYYY-MM-DD")
        elif read_on > today:
            bad("read_on", f"the extract is dated {read_on.isoformat()}, later than today ({today.isoformat()}), "
                           "so its date cannot be trusted", "parts_catalogue")
    limit = data.get("max_age_days")
    if "max_age_days" in data and (isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0):
        bad("max_age_days", f"max_age_days is {limit!r}, where it is a whole number of days above zero")
    elif (aged is not None and read_on is not None and isinstance(limit, int) and read_on <= today
          and (today - read_on).days > limit):
        aged.append(aged_line(design, "parts_catalogue", f"{record} read_on", read_on, today, limit, "it allows itself"))
    entries = data.get("entries")
    found: Dict[str, object] = {}
    lifecycles: Dict[str, Optional[Dict[str, object]]] = {}
    categories: Dict[str, Optional[str]] = {}
    if "entries" in data:
        if not isinstance(entries, list):
            bad("entries", f"entries is not a list of catalogue entries")
        elif not entries:
            bad("entries", f"the {what} lists no entries, so it would show no part in stock")
        else:
            for index, entry in enumerate(entries):
                where = f"entries[{index}]"
                if not isinstance(entry, dict):
                    bad(where, f"{where} is not a mapping of the keys {', '.join(ENTRY_KEYS)}")
                    continue
                for key in sorted(set(map(str, entry)) - set(ENTRY_KEYS) - set(OPTIONAL_ENTRY_KEYS)):
                    bad(f"{where}.{key}", f"{where} holds the key '{key}', which is not one an entry has: its keys "
                                          f"are {', '.join(ENTRY_KEYS + OPTIONAL_ENTRY_KEYS)}")
                if "lifecycle" in entry:
                    reading = Reading(design, "parts_record", record, what)
                    life = f"{where}.lifecycle"
                    if reading.mapping(life, entry["lifecycle"], LIFECYCLE_KEYS, LIFECYCLE_KEYS, "a lifecycle"):
                        for key in ("status", "source"):
                            if key in entry["lifecycle"]:
                                reading.text(f"{life}.{key}", entry["lifecycle"][key])
                        status = entry["lifecycle"].get("status")
                        if isinstance(status, str) and status.strip() and status not in LIFECYCLE_STATUSES:
                            reading.bad(f"{life}.status", f"{life}.status is {status!r}, where it is one of "
                                                          f"{', '.join(LIFECYCLE_STATUSES)}")
                        if "read_on" in entry["lifecycle"]:
                            reading.date(f"{life}.read_on", entry["lifecycle"]["read_on"])
                    if reading.found:
                        usable = False
                        problems += reading.found
                for key in ENTRY_KEYS:
                    if key not in entry:
                        bad(f"{where}.{key}", f"{where} lacks {key}")
                number = entry.get("lcsc")
                if "lcsc" in entry and (not isinstance(number, str) or not number.strip()):
                    bad(f"{where}.lcsc", f"{where}.lcsc is {number!r}, where it is a non-empty string")
                    number = None
                category = entry.get("category")
                if "category" in entry and (not isinstance(category, str) or not category.strip()):
                    bad(f"{where}.category", f"{where}.category is {category!r}, where it is a non-empty string")
                    category = None
                comment = entry.get("comment")
                if "comment" in entry and comment_problem(comment):
                    bad(f"{where}.comment", f"{where}.comment is {comment_problem(comment)}")
                klass = entry.get("library_class")
                if "library_class" in entry and (not isinstance(klass, str) or not klass.strip()):
                    bad(f"{where}.library_class", f"{where}.library_class is {klass!r}, where it is a non-empty string")
                price = entry.get("unit_price")
                if "unit_price" in entry and (isinstance(price, bool) or not isinstance(price, (int, float))
                                              or not math.isfinite(price) or price < 0):
                    bad(f"{where}.unit_price", f"{where}.unit_price is {price!r}, where it is a number of at least zero")
                stock = entry.get("stock")
                if "stock" in entry and (isinstance(stock, bool) or not isinstance(stock, int) or stock < 0):
                    bad(f"{where}.stock", f"{where}.stock is {stock!r}, which is not a whole number of zero or more, so the "
                                          "extract is malformed; write the stock as a whole number, and 0 for a part out of stock",
                        "parts_catalogue")
                    stock = None
                if isinstance(number, str):
                    key = number.strip()
                    if key in found:
                        bad(f"{where}.lcsc", f"{where}.lcsc is {key}, which another entry also carries, so the extract "
                                             "is malformed; keep one entry for each catalogue number", "parts_catalogue")
                    found[key] = stock if "stock" in entry else None
                    life = entry.get("lifecycle")
                    lifecycles[key] = life if isinstance(life, dict) else None
                    categories[key] = category if isinstance(category, str) else None
    return (Extract(found, lifecycles, limit if isinstance(limit, int) and not isinstance(limit, bool) else None,
                    categories, record)
            if usable else None), problems


def read_optional(yaml, root: str, repository: Repository, design: Design, name: str, rule: str, what: str,
                  keys: Sequence[str], not_for_manufacture: bool, optional: Sequence[str] = ("synthetic",)
                  ) -> Tuple[Optional[dict], Optional[Reading]]:
    """The record `name` the design's folders hold, read in its top-level form; nothing at all where they hold none.

    The record is a mapping with `keys` and no others, `optional` ones aside, its violations in the Reading
    returned. A design whose folders hold no such record is not failed for it.
    """
    if find_record(root, design.directory, repository.tracked, name) is None:
        return None, None
    data, record, problems = load_yaml_record(yaml, root, repository, design, name, rule, what)
    reading = Reading(design, rule, record or name, what)
    reading.found += problems
    if data is None:
        return None, reading
    reading.found += synthetic_problem(design, rule, record, data, what, not_for_manufacture)
    reading.mapping("", data, keys, [key for key in keys if key not in optional])
    return data, reading


def read_derating(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool) -> List[Violation]:
    """The derating policy record's form where the design's folders hold one."""
    return load_derating(yaml, root, repository, design, not_for_manufacture)[1]


def load_derating(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                  ) -> Tuple[Optional[dict], List[Violation]]:
    """The derating policy record's mapping and the violations of its form; no mapping where the design's
    folders hold none or the record is not in its form."""
    data, reading = read_optional(yaml, root, repository, design, DERATING_NAME, "derating_record",
                                  "derating policy record", DERATING_KEYS, not_for_manufacture, DERATING_OPTIONAL_KEYS)
    if data is None:
        return None, (reading.found if reading else [])
    if "source" in data:
        reading.text("source", data["source"])
    if "classes" in data and reading.listed("classes", data["classes"], "part classes"):
        for index, entry in enumerate(data["classes"]):
            where = f"classes[{index}]"
            if not reading.mapping(where, entry, CLASS_KEYS, CLASS_KEYS, "a part class"):
                continue
            if "class" in entry:
                reading.text(f"{where}.class", entry["class"])
            for quantity in CLASS_KEYS[1:]:
                if quantity not in entry:
                    continue
                share = entry[quantity]
                at = f"{where}.{quantity}"
                if not reading.mapping(at, share, SHARE_KEYS, SHARE_KEYS, "a share"):
                    continue
                if "share" in share:
                    value = share["share"]
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1:
                        reading.bad(f"{at}.share", f"{at}.share is {value!r}, where it is a number above zero and at most "
                                                   "one, the fraction of the rating a part may use")
                if "source" in share:
                    reading.text(f"{at}.source", share["source"])
        reading.distinct("classes", [str(c["class"]).strip() for c in data["classes"]
                                     if isinstance(c, dict) and isinstance(c.get("class"), str)], "the class")
    if "accepted_exceptions" in data and reading.listed("accepted_exceptions", data["accepted_exceptions"],
                                                        "owner-accepted exceptions", empty=True):
        for index, entry in enumerate(data["accepted_exceptions"]):
            where = f"accepted_exceptions[{index}]"
            if not reading.mapping(where, entry, DERATING_EXCEPTION_KEYS, DERATING_EXCEPTION_KEYS,
                                   "an accepted_exceptions entry"):
                continue
            for key in ("position", "reason", "bounded_by"):
                if key in entry:
                    reading.text(f"{where}.{key}", entry[key])
            if "accepted_v" in entry:
                reading.positive(f"{where}.accepted_v", entry["accepted_v"], " of volts")
        reading.distinct("accepted_exceptions", [entry["position"].strip() for entry in data["accepted_exceptions"]
                                                 if isinstance(entry, dict) and isinstance(entry.get("position"), str)
                                                 and entry["position"].strip()], "the position")
    return (None if reading.found else data), reading.found


def load_workmanship_acceptance(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                                ) -> Tuple[Optional[str], List[Tuple[int, dict]], List[Violation]]:
    """The workmanship acceptance record's path, its well-formed entries with their positions in the list, and the
    violations of its form; no path where the design's folders hold no record, and no entries where the record as a
    whole is not in its form."""
    data, reading = read_optional(yaml, root, repository, design, WORKMANSHIP_ACCEPTANCE_NAME, "workmanship_acceptance",
                                  "workmanship acceptance record", WORKMANSHIP_ACCEPTANCE_KEYS, not_for_manufacture,
                                  WORKMANSHIP_ACCEPTANCE_OPTIONAL)
    if reading is None:
        return None, [], []
    entries: List[Tuple[int, dict]] = []
    if data is None or reading.found:
        return reading.record, entries, reading.found
    if "accepted_workmanship" not in data:
        reading.bad("accepted_workmanship", "the record lacks accepted_workmanship, the list of lines the owner accepts, "
                                           "which is an empty list when it accepts none")
        return reading.record, entries, reading.found
    if not reading.listed("accepted_workmanship", data["accepted_workmanship"], "accepted workmanship entries", empty=True):
        return reading.record, entries, reading.found
    first: Dict[Tuple[str, str], int] = {}
    for index, entry in enumerate(data["accepted_workmanship"]):
        where = f"accepted_workmanship[{index}]"
        before = len(reading.found)
        if reading.mapping(where, entry, WORKMANSHIP_ENTRY_KEYS, WORKMANSHIP_ENTRY_KEYS, "an accepted_workmanship entry"):
            for key in ("rule", "scope", "reason", "bounded_by"):
                if key in entry:
                    reading.text(f"{where}.{key}", entry[key])
            count = entry.get("count")
            if "count" in entry and (isinstance(count, bool) or not isinstance(count, int) or count < 1):
                reading.bad(f"{where}.count", f"{where}.count is {count!r}, where it is a whole number of lines, at least one")
            if len(reading.found) == before:
                pair = (entry["rule"].strip(), entry["scope"].strip())
                if pair in first:
                    reading.bad(f"{where}.scope", f"{where} repeats the rule '{pair[0]}' and scope '{pair[1]}' of "
                                                  f"accepted_workmanship[{first[pair]}], so one entry would replace another; "
                                                  "keep one entry for each rule and scope")
                else:
                    first[pair] = index
        if len(reading.found) == before:
            entries.append((index, entry))
    return reading.record, entries, reading.found

def load_severity_policy(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                         ) -> Tuple[Optional[str], List[Tuple[int, dict]], List[Violation]]:
    """The severity policy record's path, its well-formed entries with their positions in the list, and the violations
    of its form; no path where the design's folders hold no record, and no entries where the record as a whole is not
    in its form."""
    data, reading = read_optional(yaml, root, repository, design, SEVERITY_POLICY_NAME, "severity_policy",
                                  "severity policy record", SEVERITY_POLICY_KEYS, not_for_manufacture,
                                  SEVERITY_POLICY_OPTIONAL)
    if reading is None:
        return None, [], []
    entries: List[Tuple[int, dict]] = []
    if data is None or reading.found:
        return reading.record, entries, reading.found
    if "severity_policy" not in data:
        reading.bad("severity_policy", "the record lacks severity_policy, the list of classes the owner classifies, which is "
                                       "an empty list when it classifies none")
        return reading.record, entries, reading.found
    if not reading.listed("severity_policy", data["severity_policy"], "severity policy entries", empty=True):
        return reading.record, entries, reading.found
    first: Dict[str, int] = {}
    for index, entry in enumerate(data["severity_policy"]):
        where = f"severity_policy[{index}]"
        before = len(reading.found)
        if reading.mapping(where, entry, SEVERITY_ENTRY_KEYS, [key for key in SEVERITY_ENTRY_KEYS if key != "count"],
                           "a severity_policy entry"):
            for key in ("class", "reason"):
                if key in entry:
                    reading.text(f"{where}.{key}", entry[key])
            severity = entry.get("severity")
            if "severity" in entry:
                reading.one_of(f"{where}.severity", severity, SEVERITIES)
            count = entry.get("count")
            if severity == "WARNING" and "count" not in entry:
                reading.bad(f"{where}.count", f"{where} is a WARNING entry and lacks count, the number of warning lines of "
                                              "the class the owner accepted")
            elif severity == "WARNING" and (isinstance(count, bool) or not isinstance(count, int) or count < 0):
                reading.bad(f"{where}.count", f"{where}.count is {count!r}, where it is a whole number of lines, zero or more")
            elif severity == "ERROR" and "count" in entry:
                reading.bad(f"{where}.count", f"{where} is an ERROR entry and carries count {count!r}; an ERROR entry states "
                                              "no count")
            if len(reading.found) == before:
                name = entry["class"].strip()
                if name in first:
                    reading.bad(f"{where}.class", f"{where} repeats the class '{name}' of severity_policy[{first[name]}], so "
                                                  "one entry would replace another; keep one entry for each class")
                else:
                    first[name] = index
        if len(reading.found) == before:
            entries.append((index, entry))
    return reading.record, entries, reading.found



def read_pin_limits(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool) -> List[Violation]:
    """The pin-limit record's form where the design's folders hold one."""
    return load_pin_limits(yaml, root, repository, design, not_for_manufacture)[1]


def ride(host: float, fraction: Optional[float], offset: Optional[float]) -> float:
    """A riding domain's figure from its host's: the fraction of it, or the host's plus the signed offset."""
    return host * fraction if fraction is not None else host + offset


def read_riding(reading, entries: list) -> None:
    """Reports the faults of the rides_on, fraction and offset_v keys of the power domains in `entries`, each naming
    the domain and the key, and a highest_voltage_v that differs from the figure the keys derive."""
    def number(value) -> bool:
        return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)

    named = {e["name"]: e for e in entries if isinstance(e, dict) and isinstance(e.get("name"), str)}
    index_of = {e["name"]: i for i, e in reversed(list(enumerate(entries))) if isinstance(e, dict) and isinstance(e.get("name"), str)}
    relations: Dict[str, Tuple[str, Optional[float], Optional[float]]] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        name, where = entry["name"], f"domains[{index}]"
        if "rides_on" not in entry:
            for key in ("fraction", "offset_v"):
                if key in entry:
                    reading.bad(f"{where}.{key}", f"the domain {name} states {key} without rides_on, so there is no "
                                                  "domain for it to apply to; name the domain it rides on, or remove it")
            continue
        host, fraction, offset = entry["rides_on"], entry.get("fraction"), entry.get("offset_v")
        sound = True
        if not isinstance(host, str) or host not in named:
            reading.bad(f"{where}.rides_on", f"the domain {name} has rides_on {host!r}, which domains does not list; "
                                             "name a power domain the record lists")
            sound = False
        elif host == name:
            reading.bad(f"{where}.rides_on", f"the domain {name} has rides_on naming itself; name another domain")
            sound = False
        if "fraction" in entry and "offset_v" in entry:
            reading.bad(f"{where}.offset_v", f"the domain {name} states both fraction and offset_v; state exactly one")
            sound = False
        elif "fraction" not in entry and "offset_v" not in entry:
            reading.bad(f"{where}.rides_on", f"the domain {name} states rides_on with neither fraction nor offset_v; "
                                             "state exactly one")
            sound = False
        if "fraction" in entry and not (number(fraction) and 0 < fraction <= 1):
            reading.bad(f"{where}.fraction", f"the domain {name} has fraction {fraction!r}, where it is a number above "
                                             "zero and at most one, its share of the host's highest_voltage_v")
            sound = False
        if "offset_v" in entry and not (number(offset) and offset != 0):
            reading.bad(f"{where}.offset_v", f"the domain {name} has offset_v {offset!r}, where it is a number other "
                                             "than zero, the volts added to the host's highest_voltage_v")
            sound = False
        if sound:
            relations[name] = (host, fraction, offset)
    for name in relations:
        seen, here = {name}, relations[name][0]
        while here in relations and here not in seen:
            seen.add(here)
            here = relations[here][0]
        if here == name:
            reading.bad(f"domains[{index_of[name]}].rides_on",
                        f"the domain {name} has rides_on that leads back to itself through its hosts; break the cycle")
    derived: Dict[str, Optional[float]] = {}

    def figure(name: str, trail: Tuple[str, ...] = ()) -> Optional[float]:
        if name in derived:
            return derived[name]
        value: Optional[float] = None
        if name not in trail:
            if name in relations:
                base = figure(relations[name][0], trail + (name,))
                if base is not None:
                    value = ride(base, relations[name][1], relations[name][2])
                    if value <= 0:
                        reading.bad(f"domains[{index_of[name]}].offset_v",
                                    f"the domain {name} has offset_v that leaves its figure {value:g}, where it is "
                                    "above 0; the figure derived from the host must be above 0")
                        value = None
            elif number(named[name].get("highest_voltage_v")):
                value = named[name]["highest_voltage_v"]
        derived[name] = value
        return value

    for name, entry in named.items():
        value = figure(name)
        stated = entry.get("highest_voltage_v")
        if name in relations and value is not None and number(stated) and abs(stated - value) > VOLTAGE_SLACK * max(1.0, abs(value)):
            reading.bad(f"domains[{index_of[name]}].highest_voltage_v",
                        f"the domain {name} states highest_voltage_v {stated:g}, which differs from {value:g}, the figure "
                        "derived from its host by rides_on and fraction or offset_v; state the derived figure")


def load_pin_limits(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                    ) -> Tuple[Optional[dict], List[Violation]]:
    """The pin-limit record's mapping and the violations of its form; no mapping where the design's folders
    hold none or the record is not in its form."""
    data, reading = read_optional(yaml, root, repository, design, PIN_LIMITS_NAME, "pin_limits_record",
                                  "pin-limit record", PIN_LIMITS_KEYS, not_for_manufacture)
    if data is None:
        return None, (reading.found if reading else [])
    domains = set()
    if "domains" in data and reading.listed("domains", data["domains"], "power domains"):
        for index, entry in enumerate(data["domains"]):
            where = f"domains[{index}]"
            if not reading.mapping(where, entry, DOMAIN_KEYS + RIDING_KEYS, DOMAIN_KEYS, "a power domain"):
                continue
            if "name" in entry and reading.text(f"{where}.name", entry["name"]):
                domains.add(entry["name"])
            if "rail" in entry:
                reading.text(f"{where}.rail", entry["rail"])
            if "highest_voltage_v" in entry:
                reading.number(f"{where}.highest_voltage_v", entry["highest_voltage_v"])
        read_riding(reading, data["domains"])
        reading.distinct("domains", [d["name"] for d in data["domains"]
                                     if isinstance(d, dict) and isinstance(d.get("name"), str)], "the domain")
        reading.distinct("domains", [net_key(d["rail"].strip()) for d in data["domains"]
                                     if isinstance(d, dict) and isinstance(d.get("rail"), str)], "the rail")
    if "parts" in data and reading.listed("parts", data["parts"], "parts"):
        for index, entry in enumerate(data["parts"]):
            where = f"parts[{index}]"
            if not reading.mapping(where, entry, LIMIT_PART_KEYS, LIMIT_PART_KEYS, "a part"):
                continue
            if "lcsc" in entry:
                reading.text(f"{where}.lcsc", entry["lcsc"])
            source = entry.get("source")
            if "source" in entry and reading.mapping(f"{where}.source", source, LIMIT_SOURCE_KEYS, LIMIT_SOURCE_KEYS,
                                                     "a part's source"):
                for key in ("document", "revision", "section"):
                    if key in source:
                        reading.text(f"{where}.source.{key}", source[key])
                if "read_on" in source:
                    reading.date(f"{where}.source.read_on", source["read_on"])
            if "pins" in entry and reading.listed(f"{where}.pins", entry["pins"], "pins"):
                for position, pin in enumerate(entry["pins"]):
                    at = f"{where}.pins[{position}]"
                    if not reading.mapping(at, pin, LIMIT_PIN_KEYS, LIMIT_PIN_KEYS, "a pin"):
                        continue
                    if "pin" in pin and (isinstance(pin["pin"], bool) or not isinstance(pin["pin"], (str, int))
                                         or (isinstance(pin["pin"], str) and not pin["pin"].strip())):
                        reading.bad(f"{at}.pin", f"{at}.pin is {pin['pin']!r}, where it is the pin's name or number")
                    if "domain" in pin and reading.text(f"{at}.domain", pin["domain"]) and pin["domain"] not in domains:
                        reading.bad(f"{at}.domain", f"{at}.domain is '{pin['domain']}', which domains does not list; "
                                                    "name a power domain the record lists, or list it")
                    high, low = pin.get("absolute_max_v"), pin.get("absolute_min_v")
                    ok_high = "absolute_max_v" not in pin or reading.number(f"{at}.absolute_max_v", high)
                    ok_low = "absolute_min_v" not in pin or reading.number(f"{at}.absolute_min_v", low)
                    if ok_high and ok_low and "absolute_max_v" in pin and "absolute_min_v" in pin and low > high:
                        reading.bad(f"{at}.absolute_min_v", f"{at}.absolute_min_v is {low!r}, above absolute_max_v {high!r}; "
                                                            "a pin's lowest allowed voltage cannot exceed its highest")
                    if "tolerates_driven_unpowered" in pin:
                        reading.boolean(f"{at}.tolerates_driven_unpowered", pin["tolerates_driven_unpowered"])
        reading.distinct("parts", [p["lcsc"].strip() for p in data["parts"]
                                   if isinstance(p, dict) and isinstance(p.get("lcsc"), str)], "the catalogue number")
    return (None if reading.found else data), reading.found


def placed_positions(root: str, design: Design, repository: Repository
                     ) -> Tuple[Dict[str, Dict[str, Optional[str]]], List[str], List[Tuple[str, str, str, str]]]:
    """The positions the design places, by reference, each its Value, footprint library item name, LCSC and Rating,
    the references that more than one symbol carries, and the disagreements between units of one reference.

    Where a further unit of a reference carries a Value, footprint library item, LCSC or Rating that differs from the
    first unit's, the disagreement is listed as (reference, property, first unit's value, this unit's value), each
    property once for a reference; KiCad shares these across the units, so a difference is a hand edit.

    A position is a schematic symbol on the board, in the design's schematic or any sheet it reaches, counted once
    however many units it has; a symbol is a power symbol by its library symbol's power flag, never by how its
    reference is written, and a power symbol is no position. Two symbols carry one reference when they are the same
    unit of one library symbol or are different library symbols. Properties are None where the symbol has none. A
    sheet that cannot be read is skipped, since the design fails for it already.
    """
    placed: Dict[str, Dict[str, Optional[str]]] = {}
    seen: Dict[str, Tuple[str, set]] = {}
    repeated: List[str] = []
    disagreements: List[Tuple[str, str, str, str]] = []
    try:
        files = sorted(sheet_files(root, design.schematic, repository.tracked))
    except (OSError, sexpr.SexprError):
        return placed, repeated, disagreements
    for path in files:
        if not os.path.isfile(os.path.join(root, path)):
            continue
        try:
            with open(os.path.join(root, path), encoding="utf-8") as handle:
                tree = sexpr.parse_one(handle.read())
        except (OSError, sexpr.SexprError):
            continue
        library = sexpr.child(tree, "lib_symbols") or []
        power = {str(item[1]) for item in sexpr.children(library, "symbol") if len(item) > 1 and sexpr.child(item, "power")}
        for symbol in sexpr.children(tree, "symbol"):
            if sexpr.child(symbol, "lib_id") is None:
                continue
            identity = str((sexpr.child(symbol, "lib_name") or sexpr.child(symbol, "lib_id"))[1])
            on_board = sexpr.child(symbol, "on_board")
            if identity in power or (on_board is not None and len(on_board) > 1 and on_board[1] == "no"):
                continue
            fields = {str(prop[1]): str(prop[2]) for prop in sexpr.children(symbol, "property") if len(prop) > 2}
            references = []
            for project in sexpr.children(sexpr.child(symbol, "instances") or [], "project"):
                if len(project) > 1 and project[1] == design.name:
                    references += [str(ref[1]) for where in sexpr.children(project, "path")
                                   for ref in sexpr.children(where, "reference") if len(ref) > 1]
            if not references and fields.get("Reference"):
                references = [fields["Reference"]]
            unit_item = sexpr.child(symbol, "unit")
            unit = str(unit_item[1]) if unit_item is not None and len(unit_item) > 1 else "1"
            footprint = fields.get("Footprint", "")
            stated = {"value": fields.get("Value", ""),
                      "package": footprint.split(":", 1)[-1] if footprint else "",
                      "lcsc": fields.get("LCSC"), "rating": fields.get("Rating")}
            for reference in references:
                if reference in placed:
                    kind, units = seen[reference]
                    if (kind != identity or unit in units) and reference not in repeated:
                        repeated.append(reference)
                    elif kind == identity:
                        for key, name in (("value", "Value"), ("package", "Footprint"), ("lcsc", "LCSC"),
                                          ("rating", "Rating")):
                            if stated[key] != placed[reference][key] and not any(
                                    item[:2] == (reference, name) for item in disagreements):
                                disagreements.append((reference, name,
                                                      placed[reference][key] if placed[reference][key] is not None else ABSENT,
                                                      stated[key] if stated[key] is not None else ABSENT))
                    units.add(unit)
                    continue
                seen[reference] = (identity, {unit})
                placed[reference] = stated
    return placed, repeated, disagreements


def check_parts(yaml, root: str, design: Design, repository: Repository, today: datetime.date,
                not_for_manufacture: bool, aged: Optional[List[str]] = None) -> List[Violation]:
    """The design's placed parts held to its specification record and to the catalogue extract. Reads files only.

    `aged` receives the AGED report line of an extract, and of each distinct lifecycle read date, past its age limit.
    """
    stated, found = read_specification(yaml, root, repository, design, not_for_manufacture)
    catalogue, listed = read_extract(yaml, root, repository, design, today, not_for_manufacture, aged)
    old: Dict[datetime.date, List[str]] = {}
    found += listed
    placed, repeated, disagreements = placed_positions(root, design, repository)
    for reference, name, first, other in sorted(disagreements):
        found.append(Violation(design.project, "parts_part", f"{reference} {name}",
                               f"the units of the position {reference} disagree on {name}: one unit has '{first}' and "
                               f"another has '{other}'; KiCad shares {name} across the units, so make them agree"))
    for reference in sorted(repeated):
        found.append(Violation(design.project, "parts_part", reference,
                               f"more than one symbol carries the reference {reference}, so the position cannot be "
                               "held to the record; give each symbol its own reference"))
    for reference in sorted(placed):
        part = placed[reference]
        if stated is not None:
            record = stated.get(reference)
            if record is None:
                found.append(Violation(design.project, "parts_part", reference,
                                       f"the design places the position {reference} and the parts specification record "
                                       "does not list it; list it in the record, or remove the part"))
            else:
                for key in ("value", "package", "rating", "lcsc"):
                    if key in record and record[key] != part[key]:
                        found.append(Violation(
                            design.project, "parts_part", f"{reference} {key}",
                            f"the position {reference} {key} differs: the record states '{record[key]}' and the design "
                            f"has '{part[key] if part[key] is not None else ABSENT}'"))
        found += catalogue_judgement(design, reference, part["lcsc"], catalogue, today, old)
    if stated is not None:
        declared, unexplained = jumper_judgement(stated, placed)
        for reference, message in unexplained:
            found.append(Violation(design.project, "parts_part", f"{reference} position", message))
        for reference in sorted(declared):
            if is_assembler_fitted(stated[reference]):
                found += catalogue_judgement(design, reference, stated[reference].get("lcsc"), catalogue, today, old)
    if aged is not None and catalogue is not None and catalogue.max_age_days is not None:
        for read_on in sorted(old):
            aged.append(aged_line(design, "parts_lifecycle", f"{catalogue.record} lifecycle read_on", read_on, today,
                                  catalogue.max_age_days, "the extract allows",
                                  f" (catalogue numbers {', '.join(sorted(set(old[read_on])))})"))
    return found


def catalogue_judgement(design: Design, reference: str, number: object, catalogue: Optional[Extract],
                        today: datetime.date,
                        old: Optional[Dict[datetime.date, List[str]]] = None) -> List[Violation]:
    """A numbered position held to the catalogue extract: listed, in stock, and its lifecycle."""
    found: List[Violation] = []
    if not is_numbered(number) or catalogue is None:
        return found
    if number.strip() not in catalogue.stock:
        found.append(Violation(design.project, "parts_catalogue", f"{reference} lcsc",
                               f"the position {reference} has the catalogue number {number}, which the "
                               "catalogue extract does not list"))
    else:
        if catalogue.stock[number.strip()] == 0:
            found.append(Violation(design.project, "parts_catalogue", f"{reference} lcsc",
                                   f"the position {reference} has the catalogue number {number}, which the "
                                   "catalogue extract shows with no stock"))
        found += part_lifecycle(design, reference, number.strip(), catalogue, today, old)
    return found


def part_lifecycle(design: Design, reference: str, number: str, catalogue: Extract, today: datetime.date,
                   old: Optional[Dict[datetime.date, List[str]]] = None) -> List[Violation]:
    """What is wrong with the lifecycle the catalogue extract states for a placed part, if anything.

    The mapping is required on the entry of every part the design places. A status of end of life, obsolete or not
    recommended for new designs fails; so does a reading dated later than today. A reading older than the age the
    extract allows is not a violation: `old` receives its catalogue number under its read date. A status stating that no source publishes one is not failed for that: the mapping's source names the
    sources that were looked at.
    """
    def fail(message: str) -> List[Violation]:
        return [Violation(design.project, "parts_lifecycle", f"{reference} lifecycle", message)]

    life = catalogue.lifecycle.get(number)
    if life is None:
        return fail(f"the position {reference}, catalogue number {number}, has no lifecycle in the catalogue extract; "
                    "read the part's lifecycle status from its maker or the catalogue and add the entry's lifecycle "
                    "mapping holding status, source and read_on")
    status = life.get("status")
    found = []
    if status in UNFIT_STATUSES:
        found += fail(f"the position {reference}, catalogue number {number}, has the lifecycle status '{status}' "
                      f"(source: {life.get('source')}, read on {life.get('read_on')}); choose a part that is active, or "
                      "one whose status no source publishes, and record it")
    read_on = iso_date(life.get("read_on"))
    if read_on is None:
        return found
    if read_on > today:
        found += fail(f"the lifecycle of {reference}, catalogue number {number}, is dated {read_on.isoformat()}, later "
                      f"than today ({today.isoformat()}), so its date cannot be trusted")
    elif old is not None and catalogue.max_age_days is not None and (today - read_on).days > catalogue.max_age_days:
        old.setdefault(read_on, []).append(number)
    return found


# --- The derated-voltage and pin-limit rules --------------------------------------

#: The slack, relative to the figure compared, that floating-point arithmetic on a peak may need.
VOLTAGE_SLACK = 1e-9
#: A figure written with unit V, VDC or VAC in any letter case, as a rating states it.
#: A number directly followed by a V unit, with an optional thousands separator or k or m prefix, in any letter case
#: and whatever follows the unit: a voltage as a rating writes it, whether or not the rule can read it.
VOLTAGE_SHAPED = re.compile(r"[0-9](?:[0-9,.]*[0-9])?\s*[km]?V", re.IGNORECASE)
RATING_FIGURE = re.compile(r"(?<![A-Za-z0-9.])([0-9]+(?:\.[0-9]+)?)\s*(VAC|VDC|V)(?![A-Za-z])", re.IGNORECASE)
#: A resistor value that is zero.
ZERO_OHMS = re.compile(r"0+(?:\.0+)?\s*(?:R|Ω|ohms?)?", re.IGNORECASE)
INTEGRATED_CIRCUIT = "integrated circuit"
SEMICONDUCTOR = "semiconductor"
JOINS_NETS = "joins nets"
PASSIVE = "passive or mechanical part"


LEADING_LETTERS = re.compile(r"[A-Za-z]*")


def part_kind(reference: str, value: Optional[str]) -> str:
    """A part's kind, read from the leading letters of its reference designator and, for a resistor, its value.

    The leading letters are matched whole and without regard to case: U is an integrated circuit, D, Q or
    LED a semiconductor, FB, L or F, or R with the value zero, a part that
    joins nets, and any other designator a passive or mechanical part. The
    part's class plays no part in it.
    """
    letters = LEADING_LETTERS.match(reference.strip()).group(0).upper()
    if letters == "U":
        return INTEGRATED_CIRCUIT
    if letters in ("D", "Q", "LED"):
        return SEMICONDUCTOR
    if letters in ("FB", "L", "F") or (letters == "R" and ZERO_OHMS.fullmatch((value or "").strip())):
        return JOINS_NETS
    return PASSIVE


def rating_peak(text: Optional[str]) -> Optional[float]:
    """The first figure with unit V, VDC or VAC a rating states, in volts, an AC figure at its peak; None where it states none."""
    found = RATING_FIGURE.search(text) if isinstance(text, str) else None
    if found is None or float(found.group(1)) <= 0:
        return None
    return float(found.group(1)) * (math.sqrt(2) if found.group(2).upper() == "VAC" else 1)


def voltage_shaped(text: Optional[str]) -> bool:
    """Whether a rating states a figure shaped like a voltage, readable by rating_peak or not."""
    return isinstance(text, str) and VOLTAGE_SHAPED.search(text) is not None


def net_key(name: str) -> str:
    """A net as a record names it: the name without the slash KiCad puts before a net of the top sheet."""
    return name[1:] if name.startswith("/") else name


def exceeds(figure: float, limit: float) -> bool:
    return figure > limit + VOLTAGE_SLACK * max(1.0, abs(limit))


class NetVoltages:
    """The highest and lowest voltage each net of a design can reach, worked out from the pin-limit record.

    A net takes its voltage from the power domain whose rail it is and from the
    domain of every listed pin on it, and shares it with every net joined to it,
    directly or in a chain, through a part that joins nets. A resistor or
    capacitor joins nothing. The highest is the largest highest_voltage_v of
    those domains, and the lowest the smallest of 0 V for a domain other than a
    mains domain and minus its highest_voltage_v for a mains domain, since mains
    alternates, or for a domain that rides on a host its host's lowest with the
    fraction applied or the offset added. A net no domain reaches has neither.
    """

    def __init__(self, nets: Dict[str, List[PinNode]], domains: Dict[str, Tuple[str, float]], mains_nets: Set[str],
                 joiners: Set[str], listed: Dict[str, Set[str]],
                 rides: Optional[Dict[str, Tuple[str, Optional[float], Optional[float]]]] = None):
        """`domains` maps a domain's name to its rail and highest voltage, `joiners` holds the references of the
        parts that join nets, `listed` maps a net to the domains of the listed pins on it, and `rides` maps a
        domain that rides on another to its host and its fraction or offset."""
        self.domains = domains
        self.rides = rides or {}
        self.names = [name for name in nets if not name.rsplit("/", 1)[-1].startswith(UNCONNECTED_NET)]
        mains_keys = {net_key(name) for name in mains_nets}
        rails = {net_key(rail): name for name, (rail, _) in domains.items()}
        self.mains = {name for name, (rail, _) in domains.items() if net_key(rail) in mains_keys}
        parent = {name: name for name in self.names}

        def find(name: str) -> str:
            while parent[name] != name:
                parent[name] = parent[parent[name]]
                name = parent[name]
            return name

        touched: Dict[str, List[str]] = {}
        for name in self.names:
            for pin in nets[name]:
                if pin.ref in joiners and name not in touched.setdefault(pin.ref, []):
                    touched[pin.ref].append(name)
        for reached in touched.values():
            for name in reached[1:]:
                parent[find(name)] = find(reached[0])

        self.known = set(self.names)
        self._root = {name: find(name) for name in self.names}
        self.sources: Dict[str, Set[str]] = {}
        for name in self.names:
            held = self.sources.setdefault(self._root[name], set())
            if net_key(name) in rails:
                held.add(rails[net_key(name)])
            held |= listed.get(name, set())

    def domains_of(self, net: str) -> Set[str]:
        return self.sources.get(self._root.get(net, ""), set())

    def highest(self, net: str) -> Optional[float]:
        held = self.domains_of(net)
        return max(self.domains[d][1] for d in held) if held else None

    def lowest_of(self, domain: str) -> float:
        if domain in self.rides:
            host, fraction, offset = self.rides[domain]
            return ride(self.lowest_of(host), fraction, offset)
        return -self.domains[domain][1] if domain in self.mains else 0.0

    def lowest(self, net: str) -> Optional[float]:
        held = self.domains_of(net)
        return min(self.lowest_of(d) for d in held) if held else None

    def chain(self, domain: str) -> List[str]:
        """The domain followed by its host, that host's host, and so on to the root."""
        links = [domain]
        while links[-1] in self.rides:
            links.append(self.rides[links[-1]][0])
        return links

    def related(self, first: str, second: str) -> bool:
        """Whether a domain of one net rides on a domain of the other, or both ride, directly or in a chain, on one host."""
        return any(x != y and set(self.chain(x)) & set(self.chain(y))
                   for x in self.domains_of(first) for y in self.domains_of(second))

    def from_mains(self, net: str) -> bool:
        """Whether the net takes its highest voltage from a mains domain."""
        top = self.highest(net)
        return top is not None and any(d in self.mains and not exceeds(top, self.domains[d][1])
                                       for d in self.domains_of(net))


def working_voltage(volts: NetVoltages, nets: List[str]) -> float:
    """The largest, over every pair of the nets, of the difference between their highest voltages, where a pair both
    taking theirs from a mains domain counts as the largest highest_voltage_v of a mains domain on either, since mains
    swings between them, unless one rides on the other's domain or both ride on one host, when it is the difference."""
    worst = 0.0
    for index, first in enumerate(nets):
        for second in nets[index + 1:]:
            if volts.from_mains(first) and volts.from_mains(second) and not volts.related(first, second):
                mains = max(volts.domains[d][1] for d in (volts.domains_of(first) | volts.domains_of(second)) & volts.mains)
                worst = max(worst, mains)
            else:
                worst = max(worst, abs(volts.highest(first) - volts.highest(second)))
    return worst


def voltage_rules(design: Design, yaml, root: str, repository: Repository, not_for_manufacture: bool, mains: Optional[str],
                  signed: Optional[Signed], nets: Dict[str, List[PinNode]], mains_nets: Set[str],
                  today: Optional[datetime.date] = None, accepted: Optional[List[str]] = None) -> List[Violation]:
    """The derated-voltage rule and the pin-limit rule, which share one reading of each net's voltage.

    Both read the design's files and the records it is held to: the parts
    specification, the derating policy and the pin-limit record. A form the
    readers have already failed is not judged again.

    A position over its limit passes on a signed entry of the derating policy's
    accepted_exceptions that accepts at least its working voltage, which goes
    into `accepted` as an ACCEPTED line; an entry that is unsigned, names no
    position of the schematic, relaxes nothing or is used by no failure fails.
    """
    found: List[Violation] = []
    schematic = design.schematic
    stated, _ = read_specification(yaml, root, repository, design, not_for_manufacture)
    placed, _, _ = placed_positions(root, design, repository)
    policy_path = find_record(root, design.directory, repository.tracked, DERATING_NAME)
    limits_path = find_record(root, design.directory, repository.tracked, PIN_LIMITS_NAME)
    policy, policy_form = load_derating(yaml, root, repository, design, not_for_manufacture)
    limits, limits_form = load_pin_limits(yaml, root, repository, design, not_for_manufacture)

    def fail(rule: str, location: str, message: str) -> None:
        found.append(Violation(design.project, rule, location, message))

    domains: Dict[str, Tuple[str, float]] = {}
    entries: Dict[str, dict] = {}
    rides: Dict[str, Tuple[str, Optional[float], Optional[float]]] = {}
    if limits is not None:
        domains = {d["name"]: (d["rail"], d["highest_voltage_v"]) for d in limits["domains"]}
        rides = {d["name"]: (d["rides_on"], d.get("fraction"), d.get("offset_v")) for d in limits["domains"] if "rides_on" in d}
        entries = {str(p["lcsc"]).strip(): p for p in limits["parts"]}

    by_part: Dict[str, List[Tuple[str, PinNode]]] = {}
    for net, pins in nets.items():
        for pin in pins:
            by_part.setdefault(pin.ref, []).append((net, pin))

    def kind(ref: str) -> str:
        return part_kind(ref, (placed.get(ref) or {}).get("value"))

    def number(ref: str) -> str:
        return ((placed.get(ref) or {}).get("lcsc") or "").strip()

    listed: Dict[str, Set[str]] = {}
    listings: Dict[str, List[Tuple[str, PinNode, dict]]] = {}
    lacking: List[Tuple[str, str]] = []
    for ref in sorted(placed):
        entry = entries.get(number(ref))
        if entry is None:
            continue
        for pin in entry["pins"]:
            wanted = str(pin["pin"])
            matched = False
            for net, node in by_part.get(ref, []):
                if node.pin == wanted or wanted in node.names():
                    matched = True
                    listed.setdefault(net, set()).add(pin["domain"])
                    listings.setdefault(ref, []).append((net, node, pin))
            if not matched:
                lacking.append((ref, wanted))
    joiners = {ref for ref in by_part if kind(ref) == JOINS_NETS}
    volts = NetVoltages(nets, domains, mains_nets, joiners, listed, rides)

    # The derated-voltage rule.
    day = today if today is not None else datetime.date.today()
    exceptions: Dict[str, Tuple[int, dict]] = {}
    if policy is not None:
        for index, entry in enumerate(policy.get("accepted_exceptions") or []):
            exceptions[entry["position"].strip()] = (index, entry)
    used: Set[str] = set()
    limits_seen: Dict[str, float] = {}
    reported: Set[str] = set()
    exception_at = f"{policy_path}" if policy_path else DERATING_NAME
    if stated is not None:
        classes: Optional[Dict[str, float]] = None
        if policy_path is None:
            classes = {}
        elif policy is not None:
            classes = {c["class"].strip(): c["voltage"]["share"] for c in policy["classes"]}
        for ref in sorted(stated):
            where = f"{schematic} {ref}"
            record = stated[ref]
            named = record.get("class")
            if named is None:
                fail("derated_voltage", where, f"the position {ref} has no class in the parts specification record; "
                                               "name a class of the derating policy, or none for a part no class covers")
                continue
            if named == "none":
                stated_ratings = [(source, text) for source, text in (
                    ("the parts specification record", record.get("rating")),
                    ("the design's Rating field", (placed.get(ref) or {}).get("rating"))) if voltage_shaped(text)]
                for source, text in stated_ratings:
                    fail("derated_voltage", f"{where} rating",
                         f"the position {ref} names the class none and {source} gives {text!r}, a figure in a voltage unit; "
                         "none is for a part with no such rating, so name the class of the derating policy that covers it")
                continue
            if classes is None:
                continue
            if named not in classes:
                fail("derated_voltage", where, f"the position {ref} names the class '{named}', which "
                     + ("the derating policy does not list" if policy_path else "the design has no derating policy to list")
                     + "; name a class the policy lists, or none")
                continue
            peaks = []
            for source, text in (("the parts specification record", record.get("rating")),
                                 ("the design's Rating field", (placed.get(ref) or {}).get("rating"))):
                peak = rating_peak(text)
                if peak is None:
                    fail("derated_voltage", f"{where} rating",
                         f"the position {ref} is in the class '{named}' and {source} gives "
                         f"{'no rating' if text is None else repr(text)} with no figure in V, VDC or VAC; "
                         "write the voltage rating with its unit")
                else:
                    peaks.append(peak)
            if len(peaks) < 2 or limits_form:
                continue
            reached = []
            for net in dict.fromkeys(net for net, _ in by_part.get(ref, [])):
                if net in volts.known:
                    reached.append(net)
            unknown = [net for net in reached if volts.highest(net) is None]
            for net in unknown:
                fail("derated_voltage", f"{where} {net}",
                     f"the net {net} of {ref} has a voltage that cannot be worked out, reached only through resistors or "
                     "capacitors with no rail or listed pin; declare it as the rail of a power domain in the pin-limit record")
            if unknown:
                continue
            working = working_voltage(volts, reached)
            limit = classes[named] * peaks[0]
            limits_seen[ref] = limit
            if exceeds(working, limit):
                message = (f"the position {ref} sees a working voltage of {working:g} V across {', '.join(reached)}, above "
                           f"{limit:g} V, the class '{named}' voltage share {classes[named]:g} times its rating peak "
                           f"{peaks[0]:g} V")
                held = exceptions.get(ref)
                if held is None:
                    fail("derated_voltage", where, message)
                    continue
                index, entry = held
                used.add(ref)
                label = f"accepted_exceptions[{index}]"
                if entry_unsigned(entry, None, day) is not None or not exceeds(entry["accepted_v"], limit):
                    fail("derated_voltage", where, message + f"; {label} excuses nothing")
                elif exceeds(working, entry["accepted_v"]):
                    fail("derated_voltage", where, message + f"; {label} accepts only {entry['accepted_v']:g} V, below "
                         "the working voltage")
                elif accepted is not None:
                    accepted.append("ACCEPTED | " + " | ".join(clean(field) for field in (
                        design.project, "derating_exception", f"{exception_at} {label}",
                        f"the position {ref} sees a working voltage of {working:g} V, above its limit of {limit:g} V, "
                        f"and the owner accepts up to {entry['accepted_v']:g} V: {entry['reason'].strip()} "
                        f"(bounded by {entry['bounded_by'].strip()}; accepted by {entry['accepted_by'].strip()} "
                        f"on {iso_date(entry['accepted_on']).isoformat()})")))

    # An entry of the derating policy that nothing uses, or that is no acceptance.
    if policy is not None and stated is not None and not limits_form:
        for ref, (index, entry) in sorted(exceptions.items(), key=lambda item: item[1][0]):
            label = f"accepted_exceptions[{index}]"
            at = f"{exception_at} {label}"
            unsigned = entry_unsigned(entry, None, day)
            if unsigned is not None:
                fail("derating_exception", at, f"{label} for {ref}: {unsigned}; the owner signs an exception, and an "
                                               "unsigned draft excuses nothing")
            elif ref not in placed:
                fail("derating_exception", at, f"{label} names {ref}, which is no position of the design's schematic; "
                                               "name a position the schematic places, or remove the exception")
            elif ref in limits_seen and not exceeds(entry["accepted_v"], limits_seen[ref]):
                fail("derating_exception", at, f"{label} accepts {entry['accepted_v']:g} V for {ref}, which does not "
                                               f"exceed its limit of {limits_seen[ref]:g} V, so it relaxes nothing; "
                                               "remove the exception")
            elif ref not in used:
                fail("derating_exception", at, f"{label} is used by no failure: the rule reports no working voltage over "
                                               f"the limit for {ref}; remove the exception, or restore the stress it excused")

    # The mains domain.
    if mains == "present" and not limits_form:
        peak = basis_voltage(signed.basis.get("working_voltage")) if signed is not None else None
        peak = peak * math.sqrt(2) if peak is not None else None
        if limits is None:
            fail("derated_voltage", os.path.join(design.directory, PIN_LIMITS_NAME),
                 "the design declares mains present and holds no pin-limit record, so there is no mains domain; "
                 "add the record with a domain whose rail is a net of the Mains class")
        elif not volts.mains:
            fail("derated_voltage", f"{limits_path} domains",
                 "the design declares mains present and no domain of the pin-limit record has a rail on a net of "
                 "the Mains class; add the mains domain, with its rail a net of that class")
        elif peak is not None:
            for name in sorted(volts.mains):
                root = volts.chain(name)[-1]
                if root != name and exceeds(peak, domains[root][1]):
                    fail("derated_voltage", f"{limits_path} domains {name}",
                         f"the mains domain {name} rides on {rides[name][0]}, whose chain ends at {root} stating "
                         f"highest_voltage_v {domains[root][1]:g}, below {peak:g} V, the peak of the separation basis "
                         "working_voltage; the host must state at least the peak")
                elif root == name and exceeds(peak, domains[name][1]):
                    fail("derated_voltage", f"{limits_path} domains {name}",
                         f"the mains domain {name} states highest_voltage_v {domains[name][1]:g}, below {peak:g} V, "
                         "the peak of the separation basis working_voltage; state at least the peak")

    # A domain's rail must be a net of the design.
    if limits is not None:
        present = {net_key(name) for name in nets}
        for name, (rail, _) in domains.items():
            if net_key(rail) not in present:
                fail("pin_limit", f"{limits_path} domains {name}",
                     f"the domain {name} names the rail {rail}, which is no net of the design; name a net of the design, "
                     "or remove the domain")

    # The pin-limit rule.
    for ref in sorted(placed):
        if kind(ref) not in (INTEGRATED_CIRCUIT, SEMICONDUCTOR) or limits_form:
            continue
        where = f"{schematic} {ref}"
        if limits is None:
            fail("pin_limit", where, f"the design places the {kind(ref)} {ref} and holds no pin-limit record to "
                                     "state its pins' limits; add the record")
        elif not number(ref):
            fail("pin_limit", where, f"the {kind(ref)} {ref} has no LCSC number, so the pin-limit record cannot be "
                                     "read for it; give the part its number")
        elif number(ref) not in entries:
            fail("pin_limit", where, f"the pin-limit record omits the {kind(ref)} {ref}, catalogue number {number(ref)}; "
                                     "add its entry")
    rails = {net_key(rail) for rail, _ in domains.values()}
    for ref in sorted(placed):
        entry = entries.get(number(ref))
        if entry is None or kind(ref) not in (INTEGRATED_CIRCUIT, SEMICONDUCTOR) or limits_form:
            continue
        for net, node in by_part.get(ref, []):
            if len(nets[net]) < 2 and net_key(net) not in rails:
                continue
            if not any(node.pin == str(listed["pin"]) or str(listed["pin"]) in node.names() for listed in entry["pins"]):
                fail("pin_limit", f"{schematic} {node.describe()}",
                     f"the pin-limit record entry for the {kind(ref)} {ref}, catalogue number {number(ref)}, omits {node.describe()}, "
                     f"which is connected on net {net}; add an entry for it, by its number or its name")
    for ref, wanted in lacking:
        fail("pin_limit", f"{schematic} {ref}",
             f"the pin-limit record lists pin {wanted} of catalogue number {number(ref)}, which the part {ref} does not have; "
             "name a pin the part's symbol has, by its number or its name")
    for ref in sorted(listings):
        for net, node, pin in listings[ref]:
            where = f"{schematic} {node.describe()}"
            own = pin["domain"]
            top, bottom = volts.highest(net), volts.lowest(net)
            if top is not None and exceeds(top, pin["absolute_max_v"]):
                fail("pin_limit", where, f"{node.describe()} is on net {net}, which can reach {top:g} V, above the pin's "
                                         f"absolute_max_v {pin['absolute_max_v']:g}")
            if bottom is not None and exceeds(pin["absolute_min_v"], bottom):
                fail("pin_limit", where, f"{node.describe()} is on net {net}, which can fall to {bottom:g} V, below the "
                                         f"pin's absolute_min_v {pin['absolute_min_v']:g}")
            others = sorted(d for d in volts.domains_of(net) if d != own and domains[d][1] > 0)
            if others and pin["tolerates_driven_unpowered"] is False:
                fail("pin_limit", where, f"{node.describe()} of domain {own} is on net {net}, driven from the domain "
                                         f"{', '.join(others)}, and the record states it does not tolerate being driven "
                                         "while its own domain is unpowered")
    return found


# --- The board rules record, the sensing clearance and the ground returns ---------

BOARD_RULES_NAME = "board-rules.yaml"
#: The keys of the board rules record, of the sensing mapping, of the ground-return mapping and of each signal class in it.
BOARD_RULES_KEYS = ("sensing", "ground_returns", "fabrication", "assembly", "assembler_fiducials", "assembler_tooling_holes",
                    "synthetic")
#: The keys the board rules record may leave out.
BOARD_RULES_OPTIONAL = ("synthetic", "assembler_fiducials", "assembler_tooling_holes")
#: The keys of the assembly mapping, both required: the assembly service the order uses and where the order's choice is recorded.
ASSEMBLY_KEYS = ("service", "source")
#: The values of the assembly mapping's service: the assembler's economic and standard services, and none for a board no
#: assembler fits a part to.
ASSEMBLY_SERVICES = ("economic", "standard", "none")
#: The keys of the assembler_fiducials mapping, every one required: the owner's signed statement that the assembler's
#: own process supplies the fiducial marks the board's assembled sides lack, why, on what published source, by whom and when.
ASSEMBLER_FIDUCIAL_KEYS = ("reason", "source", "accepted_by", "accepted_on")
#: The keys of the assembler_tooling_holes mapping, every one required, as the assembler_fiducials mapping's are: the
#: owner's signed statement that the order relies on the assembler adding the tooling holes the board lacks.
ASSEMBLER_TOOLING_KEYS = ASSEMBLER_FIDUCIAL_KEYS
#: The keys of the fabrication mapping: the finished outer copper weight the order must select, and why that weight was chosen.
FABRICATION_KEYS = ("outer_copper_oz", "source")
SENSING_KEYS = ("classes", "noisy_classes", "clearance_mm", "source")
GROUND_RETURN_KEYS = ("ground_classes", "non_signal_classes", "signal_classes")
SIGNAL_CLASS_KEYS = ("class", "signal_pins_per_return", "source")
#: What a mapping of the board rules record states when the design has nothing of its kind.
NOTHING = "none"
#: The rule each sensing and noisy class pair is held to is named with this and the two classes.
SENSING_RULE = f"{RESERVED}: sensing clearance"
#: The class a net falls in when no other class holds it.
DEFAULT_CLASS = "Default"


def read_board_rules(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool) -> List[Violation]:
    """The board rules record's form, which every design needs."""
    return load_board_rules(yaml, root, repository, design, not_for_manufacture)[1]


def load_board_rules(yaml, root: str, repository: Repository, design: Design, not_for_manufacture: bool
                     ) -> Tuple[Optional[dict], List[Violation]]:
    """The board rules record's mapping and the violations of its form; no mapping where the record is missing or not in its form.

    The sensing-clearance and ground-return rules compare a figure the record
    holds, so a design whose folders hold none fails, and so does one whose
    record is silent on either mapping. Each mapping may instead be the word
    none, for a design with no sensing class or no connector signals to hold.
    """
    if find_record(root, design.directory, repository.tracked, BOARD_RULES_NAME) is None:
        return None, [Violation(design.project, "board_rules_record", os.path.join(design.directory, BOARD_RULES_NAME),
                                f"there is no {BOARD_RULES_NAME} in the design's folder or any folder above it, so the "
                                "sensing-clearance, ground-return and board-minimums rules have nothing to hold the design to; "
                                f"add the record, stating each of sensing and ground_returns, or {NOTHING} where the design has "
                                "none, and the fabrication mapping with the finished outer copper weight the order selects")]
    data, reading = read_optional(yaml, root, repository, design, BOARD_RULES_NAME, "board_rules_record",
                                  "board rules record", BOARD_RULES_KEYS, not_for_manufacture, BOARD_RULES_OPTIONAL)
    if data is None:
        return None, reading.found
    if "assembler_fiducials" in data:
        read_assembler_fiducials(reading, data["assembler_fiducials"])
    if "assembler_tooling_holes" in data:
        read_assembler_tooling_holes(reading, data["assembler_tooling_holes"])
    if "assembly" in data:
        read_assembly(reading, data["assembly"])
    for key, read in (("sensing", read_sensing), ("ground_returns", read_ground_returns)):
        if key not in data or data[key] == NOTHING:
            continue
        if not isinstance(data[key], dict):
            reading.bad(key, f"{key} is {data[key]!r}, where it is a mapping or the word {NOTHING} for a design with none")
        else:
            read(reading, data[key])
    if "fabrication" in data:
        read_fabrication(reading, data["fabrication"])
    return (None if reading.found else data), reading.found


def read_fabrication(reading: Reading, fabrication) -> None:
    """The fabrication mapping's form: the finished outer copper weight in ounces and the source that says why it was chosen.

    Unlike the other mappings it may not state none, because the manufacturer takes the weight as an order option and
    no layout file carries it, so a design that declares none is held to no process.
    """
    if fabrication == NOTHING:
        reading.bad("fabrication", f"fabrication is the word {NOTHING}, where it is a mapping of {', '.join(FABRICATION_KEYS)}: "
                                   "the order takes the finished outer copper weight as an option and no layout file "
                                   "carries it, so a design declares the weight it orders")
        return
    if not reading.mapping("fabrication", fabrication, FABRICATION_KEYS, FABRICATION_KEYS, "a fabrication declaration"):
        return
    if "outer_copper_oz" in fabrication:
        reading.positive("fabrication.outer_copper_oz", fabrication["outer_copper_oz"], " of ounces")
    if "source" in fabrication:
        reading.text("fabrication.source", fabrication["source"])


def read_assembler_fiducials(reading: Reading, statement) -> None:
    """The assembler_fiducials mapping's form: a reason, the published source it rests on, and the owner's signature.

    It is the one way a board's side with assembled surface-mount parts may carry fewer than FIDUCIALS_PER_SIDE
    fiducials: the owner states, on the manufacturer's own published word, that the assembler adds the marks itself.
    Whether the signature is a signature, and whether the statement excuses anything, is judged with the layout.
    """
    if not reading.mapping("assembler_fiducials", statement, ASSEMBLER_FIDUCIAL_KEYS, ASSEMBLER_FIDUCIAL_KEYS,
                           "an assembler fiducials statement"):
        return
    for key in ("reason", "source", "accepted_by"):
        if key in statement:
            reading.text(f"assembler_fiducials.{key}", statement[key])
    if "accepted_on" in statement:
        reading.date("assembler_fiducials.accepted_on", statement["accepted_on"])


def read_assembler_tooling_holes(reading: Reading, statement) -> None:
    """The assembler_tooling_holes mapping's form: a reason, the assembler's published words it rests on, and the owner's signature.

    It is the one way a board that declares the economic assembly service may lack tooling holes to the assembler's
    published specification: the owner states, on the assembler's own published word, that the order relies on the
    assembler adding them. Whether the signature is a signature, and whether the statement excuses anything, is judged
    with the layout.
    """
    if not reading.mapping("assembler_tooling_holes", statement, ASSEMBLER_TOOLING_KEYS, ASSEMBLER_TOOLING_KEYS,
                           "an assembler tooling holes statement"):
        return
    for key in ("reason", "source", "accepted_by"):
        if key in statement:
            reading.text(f"assembler_tooling_holes.{key}", statement[key])
    if "accepted_on" in statement:
        reading.date("assembler_tooling_holes.accepted_on", statement["accepted_on"])


def read_assembly(reading: Reading, assembly) -> None:
    """The assembly mapping's form: the assembly service the order uses, and the source that says where that choice is recorded.

    The service is an order option no layout file carries, so a record that omits the mapping fails, as one that omits
    the finished copper weight does; the word none is a service, for a board no assembler fits a part to.
    """
    if not reading.mapping("assembly", assembly, ASSEMBLY_KEYS, ASSEMBLY_KEYS, "an assembly declaration"):
        return
    if "service" in assembly:
        reading.one_of("assembly.service", assembly["service"], ASSEMBLY_SERVICES)
    if "source" in assembly:
        reading.text("assembly.source", assembly["source"])


def class_names(reading: Reading, path: str, names, empty: bool = False) -> List[str]:
    """The net class names a list holds, each a non-empty string and each once."""
    if not reading.listed(path, names, "net classes", empty):
        return []
    for index, name in enumerate(names):
        reading.text(f"{path}[{index}]", name)
    held = [name for name in names if isinstance(name, str) and name.strip()]
    reading.distinct(path, held, "the class")
    return held


def read_sensing(reading: Reading, sensing: dict) -> None:
    if not reading.mapping("sensing", sensing, SENSING_KEYS, SENSING_KEYS, "a sensing declaration"):
        return
    held = {key: class_names(reading, f"sensing.{key}", sensing[key]) for key in SENSING_KEYS[:2] if key in sensing}
    if len(held) == 2:
        for name in sorted(set(held["classes"]) & set(held["noisy_classes"])):
            reading.bad("sensing", f"sensing lists the class '{name}' as both a sensing and a noisy class, so it would be held "
                                   "apart from itself; list it in one")
    if "clearance_mm" in sensing:
        reading.positive("sensing.clearance_mm", sensing["clearance_mm"], " of millimetres")
    if "source" in sensing:
        reading.text("sensing.source", sensing["source"])


def read_ground_returns(reading: Reading, returns: dict) -> None:
    if not reading.mapping("ground_returns", returns, GROUND_RETURN_KEYS, GROUND_RETURN_KEYS, "a ground-return declaration"):
        return
    names: List[str] = []
    for key, empty in (("ground_classes", False), ("non_signal_classes", True)):
        if key in returns:
            names += class_names(reading, f"ground_returns.{key}", returns[key], empty)
    if "signal_classes" in returns and reading.listed("ground_returns.signal_classes", returns["signal_classes"], "signal net classes"):
        for index, entry in enumerate(returns["signal_classes"]):
            where = f"ground_returns.signal_classes[{index}]"
            if not reading.mapping(where, entry, SIGNAL_CLASS_KEYS, SIGNAL_CLASS_KEYS, "a signal class"):
                continue
            if "class" in entry and reading.text(f"{where}.class", entry["class"]):
                names.append(entry["class"])
            if "signal_pins_per_return" in entry:
                figure = entry["signal_pins_per_return"]
                if isinstance(figure, bool) or not isinstance(figure, int) or figure < 1:
                    reading.bad(f"{where}.signal_pins_per_return",
                                f"{where}.signal_pins_per_return is {figure!r}, where it is a positive whole number, the most "
                                "signal pins one ground-return pin may serve")
            if "source" in entry:
                reading.text(f"{where}.source", entry["source"])
    reading.distinct("ground_returns", names, "the class")


def sensing_rules(sensing: dict, signed: Optional[Tuple[float, float]]) -> Tuple[str, str, Dict[str, Tuple[str, str, float]]]:
    """The rules holding each sensing and noisy class pair to the declared clearance, in KiCad's own form.

    Returns the rules that go ahead of the signed rule, those that go after it,
    and each rule's name with its two classes and figure. A pair without the
    Mains class goes ahead, at the declared clearance. The signed rule's
    condition already matches a pair with the Mains class and, being last, would
    decide its clearance, so that pair's rule goes after it, holds the clearance
    constraint alone and is set at the larger of the declared and signed
    clearances: it can only tighten, and the signed creepage stays with the
    signed rule.
    """
    ahead, after, named = "", "", {}
    for sensed in sensing["classes"]:
        for noisy in sensing["noisy_classes"]:
            name = f"{SENSING_RULE}: {sensed} against {noisy}"
            mains = signed is not None and "Mains" in (sensed, noisy)
            figure = max(sensing["clearance_mm"], signed[0]) if mains else sensing["clearance_mm"]
            text = (f'(rule "{name}"\n\t(condition "A.hasNetclass(\'{sensed}\') && B.hasNetclass(\'{noisy}\')")\n'
                    f'\t(constraint clearance (min {figure:g}mm)))\n')
            named[name] = (sensed, noisy, figure)
            if mains:
                after += text
            else:
                ahead += text
    return ahead, after, named


def sensing_classes(design: Design, record: str, sensing: dict, project_classes: Set[str], members: Dict[str, Set[str]]
                    ) -> List[Violation]:
    """Every class the sensing declaration names that the rules cannot be enforced against.

    A class the project does not define, or one that holds no net on the layout,
    would leave its pairs' rules applying to nothing, so a design cannot pass by
    how a class is spelt; a name KiCad's rule syntax cannot carry is refused too.
    """
    found = []
    for key in ("classes", "noisy_classes"):
        for name in sensing[key]:
            where = f"{record} sensing.{key}"
            if UNWRITABLE & set(name):
                found.append(Violation(design.project, "sensing_clearance", where,
                                       f"the class '{name}' holds a quote or backslash, which a rule's condition cannot carry, so "
                                       "the clearance cannot be enforced against it; rename the class"))
            elif name not in project_classes:
                found.append(Violation(design.project, "sensing_clearance", where,
                                       f"the class '{name}' is no net class of the design's project file, so its rules would "
                                       "apply to nothing; name a class the project defines"))
            elif not members.get(name):
                found.append(Violation(design.project, "sensing_clearance", where,
                                       f"the class '{name}' holds no net on the layout, so its rules would apply to nothing; "
                                       "assign the nets to the class, or take it out of the declaration"))
    return found


def sensing_clearance(kicad_cli: str, design: Design, copy: str, layout: str, rules_copy: str, existing: str,
                      signed: Optional[Signed], nonce: str, net: Optional[str], record: str, sensing: dict,
                      project_classes: Set[str], members: Dict[str, Set[str]]) -> List[Violation]:
    """Every sensing item the layout puts closer to a noisy item than the record's declared clearance.

    A second KiCad run on the temporary copy holds the rules sensing_rules
    writes, ahead of the signed rule and after it as that function says, so a
    finding is reported under the sensing rule's own name; only those rules'
    findings are read. The design's own rules stay as it wrote them in the first
    run, so a pair the design holds more strictly is still held to its own figure
    there. As in the mounting-hole pass, the rules text is handed to KiCad
    without its creepage constraints, which this pass never reads.
    """
    problems = sensing_classes(design, record, sensing, project_classes, members)
    if problems:
        return problems
    ahead, after, named = sensing_rules(sensing, signed)
    with open(rules_copy, "w", encoding="utf-8") as handle:
        handle.write(without_creepage(existing + ahead + appended_rules(signed, nonce, net) + after))
    report, why = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", layout], copy)

    def fail(message: str) -> List[Violation]:
        return [Violation(design.project, "sensing_clearance", design.layout, message)]

    if report is None:
        return fail(f"the clearance of the sensing classes from the noisy classes cannot be checked: {why}")
    if cut_short(report):
        return fail(f"KiCad's report was cut short at {REPORT_LIMIT} assertion failures, so a sensing item inside the "
                    "clearance may have been dropped from it; correct the design's own assertion failures first")
    if not fired(report, marker_rule(nonce)):
        return fail("KiCad did not load the rules that hold the sensing classes to the declared clearance, so no sensing item was checked")
    clearances = [entry for entry in report.get("violations") or [] if entry.get("type") == "clearance"]
    if len(clearances) >= CLEARANCE_REPORT_LIMIT:
        return fail(f"KiCad's report holds {len(clearances)} clearance failures, as many as it reports of that kind, so a sensing "
                    "item inside the declared clearance may have been dropped from it; correct the design's own clearance failures first")
    found, seen = [], set()
    for entry in clearances:
        description = entry.get("description", "")
        rule = next((name for name in named if f"(rule '{name}'" in description), None)
        if rule is None:
            continue
        sensed, noisy, figure = named[rule]
        items = entry.get("items") or []
        pair = (rule, frozenset(item_text(item) for item in items))
        if pair in seen:
            continue
        seen.add(pair)
        gap = DISTANCE_REPORTED.search(description)
        involving = (f", the larger of the declared {sensing['clearance_mm']:g} mm and the signed clearance {signed[0]:g} mm "
                     "since the pair involves Mains") if signed is not None and "Mains" in (sensed, noisy) and figure != sensing["clearance_mm"] else ""
        found.append(Violation(
            design.project, "sensing_clearance", "; ".join(item_text(item) for item in items) or design.layout,
            f"an item of the sensing class {sensed} stands {gap.group(1) + ' mm' if gap else 'too close'} from an item of the noisy "
            f"class {noisy}, inside the {figure:g} mm that {record} declares{involving}; move the two apart, or revise "
            "sensing.clearance_mm with its source"))
    return found


def sensing_overrides(design: Design, layout: list, record: str, figure: float, nets: Set[str]) -> List[Violation]:
    """Local clearance overrides below the declared sensing clearance on a sensing or noisy class net.

    KiCad ranks a pad's or a footprint's local clearance override above every
    custom rule, so one below the figure on either item of a pair would win over
    the rules sensing_rules writes. A footprint has no net of its own and is read
    as on one of `nets` when any of its pads is. A pad on no net is not counted.
    """
    found = []
    why = (f"below the {figure:g} mm that {record} declares for sensing; KiCad ranks a pad or footprint clearance override above "
           f"every custom rule, so it would let a sensing item pass closer than the declared clearance. Remove it, or raise "
           f"it to at least {figure:g} mm")
    for footprint in walk(layout, "footprint"):
        reference = board_geometry.reference(footprint) or "?"
        reached = [pad for pad in sexpr.children(footprint, "pad") if net_of(pad) in nets]
        if not reached:
            continue
        for item in footprint:
            value = numeric_clearance(item)
            if value is not None and value < figure - 1e-9:
                found.append(Violation(design.project, "sensing_override", f"footprint {reference} at {at_text(footprint)}",
                                       f"footprint {reference} has a pad on a sensing or noisy class net and sets a local "
                                       f"clearance override of {value:g} mm, {why}"))
        for pad in reached:
            number = str(pad[1]) if len(pad) > 1 else "?"
            for node in walk(pad, "clearance"):
                value = numeric_clearance(node)
                if value is not None and value < figure - 1e-9:
                    found.append(Violation(design.project, "sensing_override",
                                           f"pad {number} [{net_of(pad)}] of {reference} (footprint at {at_text(footprint)})",
                                           f"pad {number} of {reference} is on the sensing or noisy class net {net_of(pad)} and "
                                           f"sets a local clearance override of {value:g} mm, {why}"))
    return found


def ground_returns(design: Design, tree: list, record: str, returns: dict, members: Dict[str, Set[str]]) -> List[Violation]:
    """Every connector short of ground-return pins for its signal pins, and every connector pin on a class the record leaves undeclared.

    A connector is a part whose reference designator begins with J. Its pins are
    the numbered pads of its footprint that sit on a net, counted once however
    many pads carry the number; a pad on no net, or on a net named
    unconnected-(...) that no other pad on the board carries, is no pin. A net
    of that name carried by two or more pads is a real net and its pads are pins. A pin's classes are those of the
    layout's net classes the net is in, or Default where it is in none. A pad
    with no number is no pin on a ground class, so it is never a ground return,
    while one on a signal class counts as a signal pin of its own, so leaving a
    pad's number out can never lower the signal count. A pin on
    a ground class is a ground-return pin and one on a signal class a signal
    pin; a pin on a non-signal class is counted for neither. A connector with
    signal pins fails when they exceed the smallest signal_pins_per_return of the
    signal classes it carries times its ground-return pins, compared on whole
    pins. A pin whose classes the record declares as none of the three, or as more
    than one of them, fails, since which it counts as cannot be told.
    """
    ground = set(returns["ground_classes"])
    non_signal = set(returns["non_signal_classes"])
    signal = {entry["class"]: entry["signal_pins_per_return"] for entry in returns["signal_classes"]}
    connectors: Dict[str, Dict[Tuple[str, str, bool], str]] = {}
    every_pad = list(board_geometry.pads(tree))
    carriers: Dict[str, int] = {}
    for pad in every_pad:
        carriers[pad.net] = carriers.get(pad.net, 0) + 1
    for index, pad in enumerate(every_pad):
        lone = pad.net.rsplit("/", 1)[-1].startswith(UNCONNECTED_NET) and carriers[pad.net] == 1 if pad.net else False
        if not pad.reference.upper().startswith("J") or not pad.net or lone:
            continue
        connectors.setdefault(pad.reference, {}).setdefault((pad.number or f"(pad {index})", pad.net, bool(pad.number)), pad.net)
    found = []
    for reference in sorted(connectors):
        returning, signalling = [], []
        for number, net, numbered in sorted(connectors[reference]):
            held = {name for name, inside in members.items() if net in inside} or {DEFAULT_CLASS}
            kinds = {kind for kind, declared in (("ground", ground), ("non-signal", non_signal), ("signal", signal)) if held & set(declared)}
            where = f"{design.layout} connector {reference} pin {number} [{net}]"
            if not kinds:
                found.append(Violation(design.project, "ground_return", where,
                                       f"pin {number} of connector {reference} is on net {net}, in the net class {', '.join(sorted(held))}, "
                                       f"which {record} ground_returns declares as none of ground, signal or non-signal; list "
                                       "the class under ground_classes, non_signal_classes or signal_classes"))
            elif len(kinds) > 1:
                found.append(Violation(design.project, "ground_return", where,
                                       f"pin {number} of connector {reference} is on net {net}, in the net classes {', '.join(sorted(held))}, "
                                       f"which {record} ground_returns declares as {' and '.join(sorted(kinds))}, so whether it is "
                                       "a ground return or a signal cannot be told; put the net in one class"))
            elif "ground" in kinds:
                if numbered:
                    returning.append((number, net))
            elif "signal" in kinds:
                signalling.append((number, net, min(signal[name] for name in held & set(signal))))
        if not signalling:
            continue
        most = min(figure for _, _, figure in signalling)
        if len(signalling) > most * len(returning):
            needed = -(-len(signalling) // most)
            found.append(Violation(
                design.project, "ground_return", f"{design.layout} connector {reference}",
                f"connector {reference} has {len(signalling)} signal pins ({', '.join(f'{n} [{net}]' for n, net, _ in signalling)}) "
                f"and {len(returning)} ground-return pins ({', '.join(f'{n} [{net}]' for n, net in returning) or 'none'}); "
                f"{record} ground_returns lets one return serve {most} signal pins at most, so it needs at least {needed}; "
                "add ground-return pins to the connector, or revise signal_pins_per_return with its source"))
    return found


# --- The design's own rules ----------------------------------------------------


def declared_mm(constraint: list) -> Optional[float]:
    """The minimum of a (constraint <kind> (min <number>mm)), or None for any other form."""
    if len(constraint) != 3 or sexpr.head(constraint[2]) != "min" or len(constraint[2]) != 2:
        return None
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)mm", str(constraint[2][1]))
    return float(match.group(1)) if match and not isinstance(constraint[2][1], sexpr.Quoted) else None


def one_line(node) -> str:
    """A form as KiCad's files write it, on one line, for quoting in a report."""
    return re.sub(r"\s*\)", ")", " ".join(sexpr.dump(node).split()))


def rule_name(rule: list) -> str:
    return str(rule[1]) if len(rule) > 1 and not isinstance(rule[1], list) else "(unnamed)"


class Rule(list):
    """One custom rule as parsed, with the line of the rules file it starts on (0 when not read from a file)."""

    line = 0


def rule_forms(text: str) -> List[Rule]:
    """Every (rule ...) form of a custom rules file's text, in order, each with its line."""
    spans: List[Tuple[int, int, int]] = []
    forms = sexpr.parse(text, comments=True, spans=spans)
    rules = []
    for form, (_, _, line) in zip(forms, spans):
        if sexpr.head(form) == "rule":
            rule = Rule(form)
            rule.line = line
            rules.append(rule)
    return rules


def rule_at(rule: list) -> str:
    """A rule as the report names it: its name, and its line when it was read from a file."""
    line = getattr(rule, "line", 0)
    return f"rule '{rule_name(rule)}'" + (f" at line {line}" if line else "")


#: The clauses KiCad takes once in a rule yet loads a rule holding twice, keeping
#: only one of them; a rule holding any other clause twice KiCad declines to
#: load at all, which the check finds through KiCad itself.
ONCE_ONLY_CLAUSES = ("condition", "severity")


def read_rules(root: str, design: Design, repository: Repository) -> Tuple[Optional[List[list]], List[Violation]]:
    """The design's custom rules, and any of them that hides what it finds or takes a name reserved for the check."""
    path = os.path.join(root, design.rules)
    untracked = repository.untracked(design.rules)
    if untracked is not None:
        return [], [Violation(design.project, "custom_rules", design.rules,
                              f"the custom rules file {untracked}, so the check, which reads a design only as the "
                              "repository holds it, would check the design without the rules KiCad applies to it "
                              "here; commit it, or remove it")]
    if design.rules not in repository.tracked or not os.path.isfile(path):
        return None, []
    try:
        with open(path, encoding="utf-8") as handle:
            rules: List[list] = list(rule_forms(handle.read()))
    except (OSError, sexpr.SexprError) as error:
        return [], [Violation(design.project, "custom_rules", design.rules,
                              f"the custom rules file cannot be read ({error}); KiCad drops a rules file it cannot "
                              "parse without saying so, so none of its rules would be checked")]
    found = []
    names: Dict[str, int] = {}
    for rule in rules:
        names[rule_name(rule)] = names.get(rule_name(rule), 0) + 1
    for name, count in sorted(names.items()):
        if count > 1:
            found.append(Violation(
                design.project, "custom_rules", f"{design.rules} rule '{name}'",
                f"{count} rules are named '{name}', and KiCad loads them all, so the report could not say which of "
                "them a finding comes from; give each rule a name of its own"))
    for rule in rules:
        for clause in ONCE_ONLY_CLAUSES:
            count = len(sexpr.children(rule, clause))
            if count > 1:
                found.append(Violation(
                    design.project, "custom_rules", f"{design.rules} rule '{rule_name(rule)}'",
                    f"the rule holds {count} ({clause} ...) clauses; KiCad loads it and keeps only one of them, so "
                    f"the rule would not mean what it reads as; give it one {clause}"))
        if RESERVED in rule_name(rule).lower():
            found.append(Violation(
                design.project, "custom_rules", f"{design.rules} rule '{rule_name(rule)}'",
                f"the rule's name contains '{RESERVED}', which is reserved for the rules the check adds to the "
                "copy it checks, so a finding of this rule would read in the report as the check's own; rename it"))
        for severity in sexpr.children(rule, "severity"):
            if len(severity) > 1 and severity[1] in ("ignore", "exclusion"):
                found.append(Violation(
                    design.project, "ignored_check", f"{design.rules} rule '{rule_name(rule)}'",
                    f"the custom rule sets its severity to {severity[1]}, which hides what it finds; a check "
                    "set to ignore or marked excluded fails rather than passing, so remove the severity "
                    "or set it to error or warning"))
    return rules, found


def mains_rule(design: Design, rules: Optional[List[list]], signed: Optional[Tuple[float, float]]) -> List[Violation]:
    """What is wrong with the design's own Mains separation rule, if anything.

    The rule is read in one form: a name, exactly one condition written exactly
    as MAINS_CONDITION, and exactly one (constraint clearance (min <n>mm)) and
    one (constraint creepage (min <n>mm)). Every other form fails by name rather
    than being read as near enough: whitespace inside a quoted net class name
    changes the class, a second condition is one KiCad would keep in place of
    the first, and a unit or a further limit KiCad reads differently from this
    check would make the declared figure a guess.
    """
    def fail(location: str, message: str) -> List[Violation]:
        return [Violation(design.project, "separation_rule", location, message)]

    if rules is None:
        return fail(design.rules,
                    "MAINS is present but the design has no custom rules file, so it states no separation "
                    f"rule; add one rule with condition {MAINS_CONDITION} holding both a clearance and a "
                    "creepage constraint")
    exact, narrowed = [], []
    for rule in rules:
        conditions = [str(condition[1]) if len(condition) > 1 else "" for condition in sexpr.children(rule, "condition")]
        if conditions == [MAINS_CONDITION]:
            exact.append(rule)
        elif any("hasNetclass" in text and "Mains" in text for text in conditions):
            narrowed.append(rule)
    if not exact:
        if narrowed:
            names = ", ".join(f"'{rule_name(rule)}'" for rule in narrowed)
            return fail(f"{design.rules} rule {names}",
                        f"the Mains separation rule is narrowed by its condition or not in the required form; "
                        f"its one condition must be exactly {MAINS_CONDITION}, written as shown, with nothing "
                        "narrowing it to a layer or an area")
        return fail(design.rules,
                    f"MAINS is present but no custom rule has the condition {MAINS_CONDITION}; add one holding "
                    "both a clearance and a creepage constraint")
    if len(exact) > 1:
        names = ", ".join(f"'{rule_name(rule)}'" for rule in exact)
        return fail(f"{design.rules} rule {names}",
                    "the Mains separation is split across more than one rule; state it as one rule holding "
                    "both the clearance and the creepage")
    rule = exact[0]
    where = f"{design.rules} rule '{rule_name(rule)}'"
    found = []
    if sexpr.child(rule, "layer") is not None:
        found += fail(where, "the Mains separation rule is narrowed by layer; it must hold on every layer, so remove its (layer ...)")
    constraints: Dict[str, List[list]] = {}
    for constraint in sexpr.children(rule, "constraint"):
        constraints.setdefault(str(constraint[1]) if len(constraint) > 1 else "", []).append(constraint)
    for kind in sorted(set(constraints) - {"clearance", "creepage"}):
        found += fail(where, f"the Mains separation rule holds a (constraint {kind or '...'} ...) "
                             "constraint, which the check does not read; the rule holds only its clearance and its "
                             "creepage, so state any other constraint in a rule of its own")
    for kind, index in (("clearance", 0), ("creepage", 1)):
        given = constraints.get(kind, [])
        if not given:
            found += fail(where, f"the Mains separation rule holds no {kind} constraint; it must hold both clearance and creepage")
            continue
        if len(given) > 1:
            found += fail(where, f"the Mains separation rule holds {len(given)} {kind} constraints, of which KiCad "
                                 f"applies only one; state the {kind} once")
            continue
        declared = declared_mm(given[0])
        if declared is None:
            found += fail(where, f"the Mains separation rule's {kind} is written {one_line(given[0])}, where the "
                                 f"check reads only (constraint {kind} (min <number>mm)): a minimum in millimetres "
                                 "and nothing else; write it in that form")
        elif signed is not None and declared < signed[index] - 1e-9:
            found += fail(where, f"the design declares a {kind} of {declared:g} mm, below the signed "
                                 f"{signed[index]:g} mm in its separation basis record")
    return found


# --- The manufacturer limits record and the board minimums --------------------------

MANUFACTURER_LIMITS_NAME = "manufacturer-limits.yaml"
#: The keys of the manufacturer limits record, of each process in it, and of the figure and citation of each limit.
MANUFACTURER_LIMITS_KEYS = ("read_on", "source", "max_age_days", "processes", "assembly_tooling_holes", "synthetic")
#: The keys the manufacturer limits record may leave out: the tooling-hole figures are required only of a board that
#: declares the economic assembly service, which the record alone cannot tell.
MANUFACTURER_LIMITS_OPTIONAL = ("synthetic", "assembly_tooling_holes")
#: The keys of the assembly_tooling_holes mapping, every one required: the date and address of the assembler's page the
#: figures were read from, the published diameter and solder-mask expansion in millimetres, and the fewest and most holes asked for.
TOOLING_LIMIT_KEYS = ("read_on", "source", "diameter_mm", "mask_expansion_mm", "min_count", "max_count")
#: The figures of that mapping that are lengths (stated as `mm`) and the ones that are counts (stated as `count`), each with the
#: citation of the entry of the dated prose manufacturer record it was read into.
TOOLING_LENGTH_FIGURES = ("diameter_mm", "mask_expansion_mm")
TOOLING_COUNT_FIGURES = ("min_count", "max_count")
PROCESS_KEYS = ("copper_layers", "outer_copper_oz", "limits")
#: A process may also list the minimums a board takes below the maker's recommended figure, each with what forces it.
PROCESS_OPTIONAL_KEYS = ("below_recommended",)
LIMIT_FIGURE_KEYS = ("mm", "citation")
#: A limit may also state the figure the maker recommends where it states one.
LIMIT_OPTIONAL_KEYS = ("recommended_mm",)
#: The keys of an entry of a process's below_recommended list: the setting, the figure the board takes, what forces it
#: and the catalogue item or requirement the cause rests on.
BELOW_RECOMMENDED_KEYS = ("setting", "figure_mm", "forced_by", "item")
BELOW_RECOMMENDED_STATED = ("setting", "figure_mm")
#: The entry of the dated prose manufacturer record a limit was read from: its section, its limit and its condition.
LIMIT_CITATION_KEYS = ("section", "limit", "condition")
#: A limit is named for the board-setup minimum it bounds, as KiCad names it.
LIMIT_NAME = re.compile(r"min_[a-z0-9_]+")
MINIMUMS_RULE = "board_minimums"
RECOMMENDED_RULE = "minimum_below_recommended"
#: The board-setup minimum each constraint of a custom rule, and each net class's clearance and track width, is held to.
CONSTRAINT_LIMITS = {
    "clearance": "min_clearance",
    "track_width": "min_track_width",
    "hole_size": "min_through_hole_diameter",
    "hole_to_hole": "min_hole_to_hole",
    "annular_width": "min_via_annular_width",
    "via_diameter": "min_via_diameter",
    "hole_clearance": "min_hole_clearance",
    "edge_clearance": "min_copper_edge_clearance",
}
#: What a net class of the project file states that a limit bounds, by the constraint it is held as.
CLASS_FIGURES = (("clearance", "min_clearance"), ("track_width", "min_track_width"))
#: How many millimetres a unit a custom rule may write a length in is; a rule with a bare number writes millimetres.
RULE_UNITS = {"": 1.0, "mm": 1.0, "mil": 0.0254, "in": 25.4}
RULE_LENGTH = re.compile(r"([0-9]+(?:\.[0-9]+)?)(mm|mil|in)?")
#: How much below a limit a figure may sit and not be looser than it: float rounding only, as the voltage rules allow.
LIMIT_SLACK = 1e-9


class Limits(NamedTuple):
    """The manufacturer limits record as the minimums rule reads it: each process's limits, by the process's copper
    layer count and finished outer copper weight, each limit its millimetres and the citation naming its entry."""

    processes: Dict[Tuple[int, float], Dict[str, Tuple[float, Dict[str, str]]]]
    record: str
    #: Each process's recommended figure, by the limit it is stated for, where the record states one.
    recommended: Dict[Tuple[int, float], Dict[str, float]] = {}
    #: Each process's entries for a minimum taken below its recommended figure, by the minimum: the figure taken, what
    #: forces it and the item it rests on, the last two as the record wrote them (empty where it wrote none).
    accepted: Dict[Tuple[int, float], Dict[str, Tuple[float, str, str]]] = {}
    #: The assembler's tooling-hole figures where the record states them.
    tooling: Optional["ToolingFigures"] = None


class ToolingFigures(NamedTuple):
    """The assembler's published tooling-hole specification as the manufacturer limits record states it."""

    read_on: datetime.date
    source: str
    diameter: float
    mask_expansion: float
    min_count: int
    max_count: int
    record: str


def read_tooling_figures(reading: Reading, mapping) -> Optional[ToolingFigures]:
    """The assembly_tooling_holes mapping's form, and its figures where the form holds: the page's date and address, the two
    lengths and the two counts, each figure with the citation naming its entry of the dated prose manufacturer record."""
    path = "assembly_tooling_holes"
    before = len(reading.found)
    if not reading.mapping(path, mapping, TOOLING_LIMIT_KEYS, TOOLING_LIMIT_KEYS, "an assembly tooling holes mapping"):
        return None
    if "read_on" in mapping:
        reading.date(f"{path}.read_on", mapping["read_on"])
    if "source" in mapping:
        reading.text(f"{path}.source", mapping["source"])
    held: Dict[str, float] = {}
    for name in TOOLING_LENGTH_FIGURES + TOOLING_COUNT_FIGURES:
        if name not in mapping:
            continue
        at = f"{path}.{name}"
        unit = "mm" if name in TOOLING_LENGTH_FIGURES else "count"
        if not reading.mapping(at, mapping[name], (unit, "citation"), (unit, "citation"), "a tooling hole figure"):
            continue
        figure = mapping[name]
        if unit in figure:
            ok = (reading.positive(f"{at}.mm", figure["mm"], " of millimetres") if unit == "mm"
                  else reading.whole(f"{at}.count", figure["count"], 1, 64))
            if ok:
                held[name] = float(figure[unit])
        if "citation" in figure and reading.mapping(f"{at}.citation", figure["citation"], LIMIT_CITATION_KEYS,
                                                    LIMIT_CITATION_KEYS, "a citation"):
            for part in LIMIT_CITATION_KEYS:
                if part in figure["citation"]:
                    reading.text(f"{at}.citation.{part}", figure["citation"][part])
    if "min_count" in held and "max_count" in held and held["min_count"] > held["max_count"]:
        reading.bad(f"{path}.min_count", f"{path}.min_count is {held['min_count']:g}, above max_count {held['max_count']:g}; "
                                         "the fewest holes asked for cannot be more than the most")
    day = iso_date(mapping.get("read_on"))
    if len(reading.found) > before or day is None or len(held) != len(TOOLING_LENGTH_FIGURES + TOOLING_COUNT_FIGURES):
        return None
    return ToolingFigures(day, mapping["source"].strip(), held["diameter_mm"], held["mask_expansion_mm"],
                          int(held["min_count"]), int(held["max_count"]), reading.record)


def load_manufacturer_limits(yaml, root: str, repository: Repository, design: Design, today: datetime.date,
                             not_for_manufacture: bool, aged: Optional[List[str]] = None
                             ) -> Tuple[Optional[Limits], List[Violation]]:
    """The manufacturer limits record the design is held to, and the violations of its form, its date and its use.

    The record is found as the separation basis record is: the nearest at or above the design's folder. A design whose
    folders hold none fails, and so does one whose record is not in its form, is synthetic on an orderable board or is
    dated later than today. A record dated later is still returned, so the minimums are judged beside the failure; one
    not in its form is not. A record read longer ago than its own max_age_days is returned and is not a violation:
    `aged` receives its AGED report line.
    """
    what = "manufacturer limits record"
    rule = "manufacturer_limits_record"
    if find_record(root, design.directory, repository.tracked, MANUFACTURER_LIMITS_NAME) is None:
        return None, [Violation(design.project, rule, os.path.join(design.directory, MANUFACTURER_LIMITS_NAME),
                                f"there is no {MANUFACTURER_LIMITS_NAME} in the design's folder or any folder above it, so the "
                                "board's minimums have no manufacturer limits to be held to; add the record, stating what "
                                "the manufacturer makes with the date it was read")]
    data, reading = read_optional(yaml, root, repository, design, MANUFACTURER_LIMITS_NAME, rule, what,
                                  MANUFACTURER_LIMITS_KEYS, not_for_manufacture, MANUFACTURER_LIMITS_OPTIONAL)
    if data is None:
        return None, reading.found
    record = reading.record
    tooling = (read_tooling_figures(reading, data["assembly_tooling_holes"]) if "assembly_tooling_holes" in data else None)
    read_on = iso_date(data.get("read_on")) if "read_on" in data else None
    if "read_on" in data:
        reading.date("read_on", data["read_on"])
    if "source" in data:
        reading.text("source", data["source"])
    limit = data.get("max_age_days")
    if "max_age_days" in data and (isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0):
        reading.bad("max_age_days", f"max_age_days is {limit!r}, where it is a whole number of days above zero")
    processes: Dict[Tuple[int, float], Dict[str, Tuple[float, Dict[str, str]]]] = {}
    recommended_all: Dict[Tuple[int, float], Dict[str, float]] = {}
    accepted_all: Dict[Tuple[int, float], Dict[str, Tuple[float, str, str]]] = {}
    if "processes" in data and reading.listed("processes", data["processes"], "processes"):
        keys: List[str] = []
        for index, entry in enumerate(data["processes"]):
            where = f"processes[{index}]"
            if not reading.mapping(where, entry, PROCESS_KEYS + PROCESS_OPTIONAL_KEYS, PROCESS_KEYS, "a process"):
                continue
            ok_layers = "copper_layers" not in entry or reading.whole(f"{where}.copper_layers", entry["copper_layers"], 1, 64)
            ok_weight = "outer_copper_oz" not in entry or reading.positive(f"{where}.outer_copper_oz", entry["outer_copper_oz"],
                                                                           " of ounces")
            figures: Dict[str, Tuple[float, Dict[str, str]]] = {}
            recommended: Dict[str, float] = {}
            if "limits" in entry and not isinstance(entry["limits"], dict):
                reading.bad(f"{where}.limits", f"{where}.limits is not a mapping from the name of a board-setup minimum to its "
                                               f"figure ({', '.join(LIMIT_FIGURE_KEYS)})")
            elif "limits" in entry:
                if not entry["limits"]:
                    reading.bad(f"{where}.limits", f"{where}.limits lists no limit, so the process would hold a board to nothing")
                for name, figure in entry["limits"].items():
                    at = f"{where}.limits.{name}"
                    if not isinstance(name, str) or not LIMIT_NAME.fullmatch(name):
                        reading.bad(at, f"{at} is not the name of a board-setup minimum as KiCad names it (min_track_width, "
                                        "min_clearance and the like)")
                        continue
                    if not reading.mapping(at, figure, LIMIT_FIGURE_KEYS + LIMIT_OPTIONAL_KEYS, LIMIT_FIGURE_KEYS, "a limit"):
                        continue
                    ok_mm = "mm" not in figure or reading.positive(f"{at}.mm", figure["mm"], " of millimetres")
                    if "recommended_mm" in figure and reading.positive(f"{at}.recommended_mm", figure["recommended_mm"],
                                                                       " of millimetres"):
                        if ok_mm and "mm" in figure and figure["recommended_mm"] < figure["mm"]:
                            reading.bad(f"{at}.recommended_mm", f"{at}.recommended_mm is {figure['recommended_mm']!r}, below "
                                                                f"the stated minimum {figure['mm']!r}; the recommended figure "
                                                                "is the larger of the two")
                        else:
                            recommended[name] = float(figure["recommended_mm"])
                    cited: Dict[str, str] = {}
                    if "citation" in figure and reading.mapping(f"{at}.citation", figure["citation"], LIMIT_CITATION_KEYS,
                                                                LIMIT_CITATION_KEYS, "a citation"):
                        for part in LIMIT_CITATION_KEYS:
                            if part in figure["citation"] and reading.text(f"{at}.citation.{part}", figure["citation"][part]):
                                cited[part] = figure["citation"][part]
                    if ok_mm and "mm" in figure and len(cited) == len(LIMIT_CITATION_KEYS):
                        figures[name] = (float(figure["mm"]), cited)
            accepted: Dict[str, Tuple[float, str, str]] = {}
            if "below_recommended" in entry and reading.listed(f"{where}.below_recommended", entry["below_recommended"],
                                                               "minimums taken below the recommended figure", empty=True):
                named: List[str] = []
                for position, taken in enumerate(entry["below_recommended"]):
                    at = f"{where}.below_recommended[{position}]"
                    if not reading.mapping(at, taken, BELOW_RECOMMENDED_KEYS, BELOW_RECOMMENDED_STATED, "a below_recommended entry"):
                        continue
                    setting_name = taken.get("setting")
                    ok_setting = "setting" in taken and reading.text(f"{at}.setting", setting_name)
                    if ok_setting:
                        named.append(setting_name)
                        if setting_name not in recommended:
                            reading.bad(f"{at}.setting", f"{at}.setting is '{setting_name}', a limit this process gives no "
                                                         "recommended_mm for, so there is no recommended figure to be below")
                    if "figure_mm" in taken and reading.positive(f"{at}.figure_mm", taken["figure_mm"], " of millimetres"):
                        if ok_setting and setting_name in recommended and taken["figure_mm"] >= recommended[setting_name]:
                            reading.bad(f"{at}.figure_mm", f"{at}.figure_mm is {taken['figure_mm']!r}, not below the "
                                                           f"recommended {recommended[setting_name]:g} mm; remove the entry")
                        elif ok_setting and setting_name in recommended:
                            accepted[setting_name] = (float(taken["figure_mm"]),
                                                      taken["forced_by"].strip() if isinstance(taken.get("forced_by"), str) else "",
                                                      taken["item"].strip() if isinstance(taken.get("item"), str) else "")
                reading.distinct(f"{where}.below_recommended", named, "the setting")
            if ok_layers and ok_weight and "copper_layers" in entry and "outer_copper_oz" in entry:
                keys.append(f"{entry['copper_layers']} copper layers at {entry['outer_copper_oz']:g} oz")
                process_key = (entry["copper_layers"], float(entry["outer_copper_oz"]))
                processes[process_key] = figures
                recommended_all[process_key] = recommended
                accepted_all[process_key] = accepted
        reading.distinct("processes", keys, "the process")
    if reading.found:
        return None, reading.found
    found = []
    if read_on is not None and read_on > today:
        found.append(Violation(design.project, rule, f"{record} read_on",
                               f"the record is dated {read_on.isoformat()}, later than today ({today.isoformat()}), so its date "
                               "cannot be trusted"))
    elif aged is not None and read_on is not None and isinstance(limit, int) and (today - read_on).days > limit:
        aged.append(aged_line(design, rule, f"{record} read_on", read_on, today, limit, "it allows itself"))
    if tooling is not None:
        if tooling.read_on > today:
            found.append(Violation(design.project, rule, f"{record} assembly_tooling_holes.read_on",
                                   f"the tooling-hole figures are dated {tooling.read_on.isoformat()}, later than today "
                                   f"({today.isoformat()}), so their date cannot be trusted"))
        elif aged is not None and isinstance(limit, int) and (today - tooling.read_on).days > limit:
            aged.append(aged_line(design, rule, f"{record} assembly_tooling_holes.read_on", tooling.read_on, today,
                                  limit, "the record allows itself"))
    return Limits(processes, record, recommended_all, accepted_all, tooling), found


def rule_length_mm(text) -> Optional[float]:
    """A length a custom rule writes, in millimetres: a bare number, or one in mm, mil or in; None for any other form."""
    if isinstance(text, (list, sexpr.Quoted)):
        return None
    match = RULE_LENGTH.fullmatch(str(text))
    return float(match.group(1)) * RULE_UNITS[match.group(2) or ""] if match else None


def below_recommended(design: Design, limits: Limits, process_key: Tuple[int, float], process_name: str, name: str,
                      value: float, where: str) -> List[Violation]:
    """The line for a board-setup minimum that is no looser than its limit but is below the maker's recommended figure.

    A minimum below the recommended figure the record gives for it fails, naming the setting and both figures, unless the
    record's below_recommended entry for the setting states the figure taken, a non-empty cause and the item the cause
    rests on, and the minimum is no smaller than the entry's figure. An entry that states no cause or no item fails, and
    so does a minimum smaller than its entry's figure.
    """
    recommended = limits.recommended.get(process_key, {}).get(name)
    if recommended is None or value >= recommended - LIMIT_SLACK:
        return []
    head = (f"the board setup's {name} is {value:g} mm, below the {recommended:g} mm the manufacturer recommends "
            f"({limits.record} limits {name} recommended_mm, for {process_name})")
    entry = limits.accepted.get(process_key, {}).get(name)
    if entry is None:
        return [Violation(design.project, RECOMMENDED_RULE, where,
                          f"{head}, and {limits.record} has no below_recommended entry for {name} stating the figure taken, "
                          "what forces it and the item it rests on; raise it to the recommended figure, or add the entry")]
    figure, forced_by, item = entry
    if not forced_by or not item:
        lacking = "forced_by" if not forced_by else "item"
        return [Violation(design.project, RECOMMENDED_RULE, where,
                          f"{head}, and the below_recommended entry for {name} in {limits.record} names no cause: its "
                          f"{lacking} is empty, where it states what forces the figure and the catalogue item or requirement "
                          "it rests on")]
    if value < figure - LIMIT_SLACK:
        return [Violation(design.project, RECOMMENDED_RULE, where,
                          f"{head}, and below the {figure:g} mm the below_recommended entry for {name} in {limits.record} "
                          "states; raise it to that figure, or change the entry")]
    return []


def board_minimums(design: Design, project: dict, rules: Optional[List[list]], tree: list, limits: Limits,
                   outer_copper_oz: float) -> List[Violation]:
    """Every minimum the board sets that is looser than the manufacturer limit of its process.

    The process is the layout's copper layer count, read from its own layer stack,
    and the finished outer copper weight the board rules record declares. A
    process the record does not list fails. For the limits of that process: each
    board-setup minimum a limit names must be stated by the project file and be no
    smaller than the limit, since an unstated one would be KiCad's own default,
    which no record reviews; each net class's clearance and track width is held to
    the limit of min_clearance and min_track_width; and every minimum a custom
    rule's constraint sets is held to the limit of the board-setup minimum
    CONSTRAINT_LIMITS maps its kind to, converted to millimetres from the unit the
    rule writes it in. A kind the map does not hold, such as track_angle, creepage
    or courtyard_clearance, is not judged, and neither is a minimum the record
    does not state. A minimum a rule writes in a form that cannot be read as a
    length fails, since it cannot be shown to be no looser than the limit. A board-setup minimum no looser than
    its limit is also held to the record's recommended figure for it (below_recommended).
    """
    def fail(location: str, message: str) -> Violation:
        return Violation(design.project, MINIMUMS_RULE, location, message)

    layers = len(copper_layers(tree))
    wanted = (layers, float(outer_copper_oz))
    process = limits.processes.get(wanted)
    if process is None:
        listed = "; ".join(f"{count} copper layers at {weight:g} oz" for count, weight in sorted(limits.processes)) or "none"
        return [fail(limits.record, f"the board has {layers} copper layers and its board rules record declares a finished outer "
                                    f"copper weight of {outer_copper_oz:g} oz, a process {limits.record} does not list (it lists "
                                    f"{listed}); change the layer count or the weight, or add the manufacturer's limits for "
                                    "that process to the record")]
    process_name = f"{layers} copper layers at {outer_copper_oz:g} oz"
    found = []

    def cited(name: str) -> str:
        figure, citation = process[name]
        return (f"{limits.record} limits {name}, {figure:g} mm for {process_name}, read from "
                f"{citation['section']}: {citation['limit']}, {citation['condition']}")

    for name in sorted(process):
        value = setting(project, "board", "design_settings", "rules", name)
        where = f"{design.project} board.design_settings.rules.{name}"
        if value is None:
            found.append(fail(where, f"the project file's board setup states no {name}, which {cited(name)} bounds, so KiCad "
                                     "would apply its own default, which no record reviews; set it in Board Setup to at least "
                                     "the limit"))
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            found.append(fail(where, f"the project file's board setup gives {name} as {json.dumps(value)[:40]}, which is not a "
                                     f"number of millimetres, so it cannot be held to the limit; {cited(name)}"))
        elif value < process[name][0] - LIMIT_SLACK:
            found.append(fail(where, f"the board setup's {name} is {value:g} mm, looser than the manufacturer's {cited(name)}; "
                                     "raise it to at least the limit"))
        else:
            found += below_recommended(design, limits, wanted, process_name, name, value, where)
    for entry in setting(project, "net_settings", "classes") or []:
        if not isinstance(entry, dict):
            continue
        for key, name in CLASS_FIGURES:
            if name not in process or key not in entry:
                continue
            value = entry[key]
            where = f"{design.project} net_settings.classes '{entry.get('name')}' {key}"
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                found.append(fail(where, f"the net class {entry.get('name')} gives its {key} as {json.dumps(value)[:40]}, which "
                                         f"is not a number of millimetres, so it cannot be held to the limit; {cited(name)}"))
            elif value < process[name][0] - LIMIT_SLACK:
                found.append(fail(where, f"the net class {entry.get('name')} has a {key} of {value:g} mm, looser than the "
                                         f"manufacturer's {cited(name)}; raise it to at least the limit"))
    for rule in rules or []:
        for constraint in sexpr.children(rule, "constraint"):
            kind = str(constraint[1]) if len(constraint) > 1 else ""
            name = CONSTRAINT_LIMITS.get(kind)
            if name is None or name not in process:
                continue
            for clause in constraint[2:]:
                if sexpr.head(clause) != "min":
                    continue
                value = rule_length_mm(clause[1]) if len(clause) == 2 else None
                where = f"{design.rules} {rule_at(rule)}"
                if value is None:
                    found.append(fail(where, f"{rule_at(rule)} writes its {kind} minimum as {one_line(clause)}, where the check "
                                             "reads a length as a number with mm, mil or in, or a bare number of millimetres, so "
                                             f"it cannot be shown to be no looser than the limit; {cited(name)}"))
                elif value < process[name][0] - LIMIT_SLACK:
                    found.append(fail(where, f"{rule_at(rule)} sets a {kind} minimum of {value:g} mm, looser than the "
                                             f"manufacturer's {cited(name)}; raise it to at least the limit, or remove the rule"))
    return found


# --- Local clearance overrides ------------------------------------------------


def numeric_clearance(node) -> Optional[float]:
    if sexpr.head(node) == "clearance" and len(node) > 1 and not isinstance(node[1], list):
        try:
            return float(node[1])
        except ValueError:
            return None
    return None


def walk(node, keyword: str):
    """Every list headed `keyword` anywhere below `node`."""
    if isinstance(node, list):
        if sexpr.head(node) == keyword:
            yield node
        for item in node:
            yield from walk(item, keyword)


def net_of(node) -> str:
    net = sexpr.child(node, "net")
    if net is not None and len(net) > 1:
        return str(net[-1])
    name = sexpr.child(node, "net_name")
    return str(name[1]) if name is not None and len(name) > 1 else ""


def at_text(node, keyword: str = "at") -> str:
    at = sexpr.child(node, keyword)
    if at is not None and len(at) > 2:
        return f"({at[1]}, {at[2]}) mm"
    return "(position not stated)"


def net_items(layout: list) -> Dict[str, List[str]]:
    """Every pad, track, arc, via and zone on the layout that carries a net, by net, each as a report names it."""
    found: Dict[str, List[str]] = {}
    for footprint in walk(layout, "footprint"):
        reference = next((str(prop[2]) for prop in sexpr.children(footprint, "property")
                          if len(prop) > 2 and prop[1] == "Reference"), "?")
        for pad in sexpr.children(footprint, "pad"):
            number = str(pad[1]) if len(pad) > 1 else "?"
            found.setdefault(net_of(pad), []).append(
                f"pad {number} [{net_of(pad)}] of {reference} (footprint at {at_text(footprint)})")
    for keyword, kind, where in (("segment", "track", "start"), ("arc", "arc", "start"), ("via", "via", "at")):
        for node in walk(layout, keyword):
            found.setdefault(net_of(node), []).append(f"{kind} [{net_of(node)}] at {at_text(node, where)}")
    for zone in walk(layout, "zone"):
        points = next(walk(zone, "xy"), None)
        corner = f" with a corner at ({points[1]}, {points[2]}) mm" if points is not None and len(points) > 2 else ""
        found.setdefault(net_of(zone), []).append(f"zone [{net_of(zone)}]{corner}")
    found.pop("", None)
    return found


def marker_net(items: Dict[str, List[str]]) -> Optional[str]:
    """The net carrying the fewest items on the layout whose name a rule's condition can hold, or None when there is none."""
    candidates = [(len(found), net) for net, found in items.items() if found and not UNWRITABLE & set(net)]
    return min(candidates)[1] if candidates else None


def overrides(design: Design, layout: list, signed_clearance: float, mains_nets: Set[str]) -> List[Violation]:
    """Clearance overrides that could let low-voltage copper sit closer to Mains copper than the signed figure.

    KiCad ranks a pad's or a footprint's local clearance override above every
    custom rule, taking the larger of the two items' overrides, so one below the
    signed figure on either side of a Mains/low-voltage pair would win over the
    appended signed rule; any such override fails, whatever net it is on. A
    zone's clearance does not outrank custom rules, and a Mains-class zone may
    still not declare one below the signed figure. A zone clearance written as 0
    is none: KiCad writes 0 where no local clearance is set, and the zone then
    takes the rules' figure.
    """
    found = []
    why = (f"below the signed {signed_clearance:g} mm; KiCad ranks a pad or footprint clearance override above "
           "every custom rule, so it would let low-voltage copper pass closer than the signed figure. Remove it, "
           f"or raise it to at least {signed_clearance:g} mm and state any smaller clearance as a custom rule instead")
    for footprint in walk(layout, "footprint"):
        reference = "?"
        for prop in sexpr.children(footprint, "property"):
            if len(prop) > 2 and prop[1] == "Reference":
                reference = str(prop[2])
        for item in footprint:
            value = numeric_clearance(item)
            if value is not None and value < signed_clearance - 1e-9:
                found.append(Violation(design.project, "local_clearance_override",
                                       f"footprint {reference} at {at_text(footprint)}",
                                       f"footprint {reference} sets a local clearance override of {value:g} mm, {why}"))
        for pad in sexpr.children(footprint, "pad"):
            number = str(pad[1]) if len(pad) > 1 else "?"
            for node in walk(pad, "clearance"):
                value = numeric_clearance(node)
                if value is not None and value < signed_clearance - 1e-9:
                    found.append(Violation(design.project, "local_clearance_override",
                                           f"pad {number} [{net_of(pad)}] of {reference} (footprint at {at_text(footprint)})",
                                           f"pad {number} of {reference} sets a local clearance override of {value:g} mm, {why}"))
    for zone in walk(layout, "zone"):
        net = net_of(zone)
        if net not in mains_nets:
            continue
        connect = sexpr.child(zone, "connect_pads")
        for node in (connect or []):
            value = numeric_clearance(node)
            if value is not None and value != 0 and value < signed_clearance - 1e-9:
                corner = ""
                points = next(walk(zone, "xy"), None)
                if points is not None and len(points) > 2:
                    corner = f" with a corner at ({points[1]}, {points[2]}) mm"
                found.append(Violation(design.project, "local_clearance_override", f"zone [{net}]{corner}",
                                       f"a zone on Mains-class net {net} sets a clearance of {value:g} mm, below the signed "
                                       f"{signed_clearance:g} mm; a Mains-class zone may not declare a clearance below the "
                                       f"separation basis, so raise it to at least {signed_clearance:g} mm"))
    return found


def net_ties(design: Design, layout: list, mains_nets: Set[str]) -> List[Violation]:
    """Net-tie footprints joining a Mains-class net to a net outside the class.

    A net tie joins its nets in copper, which is what it is for, and KiCad 10.0.7
    checks no clearance between the pads it ties: a tie between a Mains-class
    net and any other would join low-voltage copper to mains outright, with the
    signed clearance unchecked where they meet. Each pad group is read as KiCad writes
    it, a string of pad numbers separated by commas; a group naming a pad the
    footprint does not have is not one whose nets can be told, and fails too.
    """
    found = []
    for footprint in walk(layout, "footprint"):
        groups = sexpr.child(footprint, "net_tie_pad_groups")
        if groups is None:
            continue
        reference = next((str(prop[2]) for prop in sexpr.children(footprint, "property")
                          if len(prop) > 2 and prop[1] == "Reference"), "?")
        where = f"footprint {reference} at {at_text(footprint)}"
        pads: Dict[str, Set[str]] = {}
        for pad in sexpr.children(footprint, "pad"):
            pads.setdefault(str(pad[1]) if len(pad) > 1 else "", set()).add(net_of(pad))
        for group in groups[1:]:
            numbers = [number.strip() for number in str(group).split(",")]
            unknown = [number for number in numbers if number not in pads]
            if isinstance(group, list) or unknown:
                found.append(Violation(design.project, "mains_net_tie", where,
                                       f"net tie group {one_line(group)} of {reference} names "
                                       f"{'pad' + ('s ' if len(unknown) > 1 else ' ') + ', '.join(unknown) + ', which the footprint does not have' if unknown else 'no pad numbers'}, "
                                       "so which nets it joins cannot be told; name the tied pads by number, separated by commas"))
                continue
            nets = set().union(*(pads[number] for number in numbers))
            inside, outside = sorted(nets & mains_nets), sorted(nets - mains_nets)
            if inside and outside:
                found.append(Violation(design.project, "mains_net_tie", where,
                                       f"net tie {reference} joins Mains-class {', '.join(inside)} to "
                                       f"{', '.join(name or '(no net)' for name in outside)}, outside the class, through "
                                       f"pads {', '.join(numbers)}; a net tie joins its nets in copper, so this joins low-voltage "
                                       "copper to mains, and KiCad checks no clearance between the pads it ties: a net tie may "
                                       "join only Mains-class nets to one another"))
    return found


# --- Workmanship --------------------------------------------------------------
#
# The workmanship area of the method's layout practice catalogue holds items of
# two kinds of rule. The angle at a joint, the length of a segment, and a
# track end or a via left unconnected are KiCad's to measure, through a custom
# rule in the design's rules file or, for the track end and the via, unaided;
# the check only requires that the rules are there. What KiCad does not
# measure, the check measures itself from the layout file, each against a
# figure the design sets, as a project text variable or, for two tracks
# meeting at a pad, as the corner rule's own minimum, so no figure is ever the
# check's own.


#: Each measured rule: the catalogue item it is, what it measures, the project
#: text variable its figure is set in, the figure's unit, and the least and
#: most the figure may be (a most of None is open-ended).
MEASURED = (
    ("WORK-2", "route length", "WORK_DETOUR_RATIO",
     "times the shortest straight-line tree joining the net's pads", 1.0, None),
    ("WORK-4", "branch at a pad", "WORK_PAD_ANGLE_DEG", "degrees at least between two of three or more tracks of a "
     "net that leave a pad on one layer", 0.0, 180.0),
    ("WORK-8", "narrowing", "WORK_NECK_MM", "mm off its net's pads that a track narrower than its net class's "
     "track width may run", 0.0, None),
    ("WORK-9", "direction", "WORK_ANGLE_TOLERANCE_DEG", "degrees off the board's edges or 45 degrees to them, "
     "and off a long pad's axis", 0.0, 22.5),
    ("WORK-10", "pad entry", "WORK_PAD_ENTRY_RATIO", "times as long as wide, beyond which a pad is entered only "
     "along its long axis", 1.0, None),
    ("MAINS-5", "barrier copper", "BARRIER_COPPER_MM2", "mm² of copper at most between the pad rows of a part that "
     "bridges the barrier", 0.0, None),
    ("MFG-4", "paste over a via", "PASTE_OVER_VIA_MM2", "mm² at most of a via's hole under a paste opening", 0.0, None),
    ("TEST-5", "test point to courtyard", "TEST_COURTYARD_MM", "mm at least from a test point's pad to the courtyard of "
     "any other part, on either side of the board", 1.0, None),
)

#: Each custom rule a design's rules file must hold, by the catalogue item it
#: is, the KiCad constraint, and how its minimum is written.
WORKMANSHIP_RULES = (
    ("WORK-4", "corner", "track_angle", r"[0-9]+(?:\.[0-9]+)?", "(min <angle>), a bare number of degrees"),
    ("WORK-5", "jog", "track_segment_length", r"[0-9]+(?:\.[0-9]+)?mm", "(min <length>mm)"),
)

#: The conditions a workmanship custom rule may carry: none, or one naming
#: every track, so that the rule holds on every track of the board.
EVERY_TRACK = ("A.Type == 'Track'",)

#: The catalogue item each of KiCad's own workmanship findings is, so the
#: report names the item whichever of them reports it.
KICAD_WORKMANSHIP = {
    "track_angle": "WORK-4 corners turned at 45 degrees or as arcs",
    "track_segment_length": "WORK-5 no jog",
    "track_dangling": "WORK-6 no stub",
    "via_dangling": "WORK-7 no via a route does not need",
}

#: How near two points must be to be read as one, in mm: well under anything
#: drawn, well over the nanometre KiCad rounds a coordinate to.
TOUCH = 1e-4

#: How far a straight piece standing in for part of an arc may lie off the
#: arc, in mm: a fifth of the 0.005 mm KiCad allows itself by default when it
#: draws an arc as straight pieces, so an arc of any radius is read as closely.
ARC_SAG = 1e-3


def workmanship_figures(design: Design, variables: dict) -> Tuple[Dict[str, float], List[Violation]]:
    """The figure each measured rule is held to, read from the project's text variables, and every one missing or malformed."""
    figures: Dict[str, float] = {}
    found = []
    for item, what, name, unit, least, most in MEASURED:
        where = f"{design.project} text_variables.{name}"
        value = variables.get(name)
        if value is None:
            found.append(Violation(design.project, "workmanship_figure", where,
                                   f"{item} ({what}) has no figure: the project text variable {name} is not set, so "
                                   f"the rule cannot be measured; set it to the figure the board's rules table gives "
                                   f"for {item}, a plain decimal number of {unit}"))
            continue
        number_ = float(value) if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(value).strip()) else None
        if number_ is None or number_ < least or (most is not None and number_ >= most):
            limits = f"no less than {least:g}" + (f" and less than {most:g}" if most is not None else "")
            found.append(Violation(design.project, "workmanship_figure", where,
                                   f"{item} ({what}) has a malformed figure: the project text variable {name} is "
                                   f"'{value}', where it is a plain decimal number of {unit}, {limits}; write the "
                                   f"figure the board's rules table gives for {item} in that form"))
            continue
        figures[name] = number_
    return figures, found


def written_minimum(rule: list, constraint: str, form: str) -> Optional[str]:
    """The minimum a rule writes for a workmanship constraint, as written, or None when it writes it in no other form than
    one (constraint <constraint> (min <figure>)) with the figure in `form`."""
    holding = [node for node in sexpr.children(rule, "constraint") if len(node) > 1 and str(node[1]) == constraint]
    minimum = holding[0][2] if len(holding) == 1 and len(holding[0]) == 3 else None
    if (sexpr.head(minimum) == "min" and len(minimum) == 2 and not isinstance(minimum[1], (list, sexpr.Quoted))
            and re.fullmatch(form, str(minimum[1]))):
        return str(minimum[1])
    return None


def held(rules: Optional[List[list]], constraint: str, form: str) -> Tuple[List[list], List[Tuple[list, str]]]:
    """Every rule holding a workmanship constraint, and those of them in force on every track, each with the minimum it writes."""
    candidates, good = [], []
    for rule in rules or []:
        if not any(len(node) > 1 and str(node[1]) == constraint for node in sexpr.children(rule, "constraint")):
            continue
        candidates.append(rule)
        conditions = tuple(str(condition[1]) if len(condition) > 1 else "" for condition in sexpr.children(rule, "condition"))
        minimum = written_minimum(rule, constraint, form)
        if minimum is not None and conditions in ((), EVERY_TRACK) and sexpr.child(rule, "layer") is None:
            good.append((rule, minimum))
    return candidates, good


def figure_of(minimum: str) -> float:
    """A workmanship rule's minimum as a number, in degrees or mm."""
    return float(minimum[:-2] if minimum.endswith("mm") else minimum)


def workmanship_rules(design: Design, rules: Optional[List[list]]) -> List[Violation]:
    """Every workmanship custom rule the design's rules file lacks, does not hold on every track, or loosens.

    The rule in force on every track is the last one with no condition, or
    the every-track condition, and no layer, since KiCad applies the last rule
    that matches; its minimum is the board's figure. Any other rule holding the
    constraint, before or after it, with or without a condition, fails unless
    it writes a minimum no looser than that figure: a later one would loosen the
    item wherever it matches, and an earlier one would state a figure the board
    is not held to.
    """
    found = []
    for item, what, constraint, form, written in WORKMANSHIP_RULES:
        candidates, good = held(rules, constraint, form)
        if good:
            in_force, figure = good[-1]
            unit = "mm" if figure.endswith("mm") else " degrees"
            for rule in candidates:
                if rule is in_force:
                    continue
                minimum = written_minimum(rule, constraint, form)
                if minimum is not None and figure_of(minimum) >= figure_of(figure):
                    continue
                writes = (f"writes {constraint} (min {minimum}), looser than" if minimum is not None
                          else f"writes {constraint} in no other form than (min ...) as {written}, so it cannot be "
                               "shown to be no looser than")
                found.append(Violation(design.project, "workmanship_rule", f"{design.rules} {rule_at(rule)}",
                                       f"{item} ({what}) is loosened: {rule_at(rule)} {writes} the board's figure of "
                                       f"{figure_of(figure):g}{unit} in {rule_at(in_force)}, so the tracks it matches "
                                       f"could break the item while KiCad's check passes; remove the rule, or write its "
                                       f"minimum as {written} at {figure_of(figure):g}{unit} or tighter"))
            continue
        if candidates:
            names = ", ".join(f"'{rule_name(rule)}'" for rule in candidates)
            found.append(Violation(design.project, "workmanship_rule", f"{design.rules} rule {names}",
                                   f"{item} ({what}) is not in force on every track: the rule holding its "
                                   f"{constraint} constraint is narrowed by its condition or its layer, or does not "
                                   f"write its minimum as {written}; write one rule with no condition, or the one "
                                   f"condition {EVERY_TRACK[0]}, no layer, and (constraint {constraint} {written})"))
        else:
            found.append(Violation(design.project, "workmanship_rule", design.rules,
                                   f"{item} ({what}) has no rule: the design's rules file holds no "
                                   f"(constraint {constraint} ...), so KiCad does not measure it; add a rule holding "
                                   f"(constraint {constraint} {written}) at the figure the board's rules table gives "
                                   f"for {item}"))
    return found


#: The least distance, in mm, the crystal keep-clear holds the parts unrelated to the oscillator from the crystal's courtyard.
KEEP_CLEAR_MM = 10.0

#: A footprint name that is a crystal or a ceramic resonator, as KiCad's own libraries name them.
CRYSTAL_FOOTPRINT = re.compile(r"(?i)(crystal|resonator)_")

#: The condition of the crystal keep-clear: the crystal, and each part exempt from it.
KEEP_CLEAR_CONDITION = re.compile(r"A\.Reference == '([^']+)'((?: && B\.Reference != '[^']+')*)")

#: The condition of the ground pad reliefs: pads of one net class, bar each exposed pad it names.
RELIEF_PAD = r"\(A\.Reference == '[^']+' && A\.Pad_Number == '[^']+'\)"
RELIEF_CONDITION = re.compile(r"A\.Type == 'Pad' && A\.hasNetclass\('([^']+)'\)((?: && !" + RELIEF_PAD + ")*)")


def sole_rule_form(rule: list) -> Optional[str]:
    """The text of a rule's one condition where its only other clause is one constraint, else None."""
    clauses = [node for node in rule[2:] if isinstance(node, list)]
    conditions = [node for node in clauses if sexpr.head(node) == "condition"]
    constraints = [node for node in clauses if sexpr.head(node) == "constraint"]
    if len(clauses) != 2 or len(conditions) != 1 or len(constraints) != 1 or len(conditions[0]) != 2:
        return None
    return str(conditions[0][1])


def board_footprints(tree: list) -> Dict[str, list]:
    """Every footprint of a layout by its reference."""
    return {board_geometry.reference(footprint): footprint for footprint in sexpr.children(tree, "footprint")
            if board_geometry.reference(footprint)}


def crystal_keep_clear(design: Design, rules: Optional[List[list]], tree: list) -> List[Violation]:
    """Every crystal on the layout the rules file does not hold KiCad to keeping unrelated parts clear of.

    A footprint named for a crystal or a resonator needs a rule holding
    (constraint courtyard_clearance (min <figure>mm)) with a figure of at least
    KEEP_CLEAR_MM, whose one condition names it as A and exempts parts from
    B only by reference, and which leaves at least one other footprint of the
    layout unexempted: a rule that exempts every part, or is written in any
    other form, holds nothing. Any other rule holding the constraint that names
    the crystal is a rule KiCad may apply after it, so it fails too. A rule in
    that one form for another reference is passed over for this crystal: its
    B.Reference != clauses only remove pairs, so it exempts and never names.
    """
    footprints = board_footprints(tree)
    crystals = sorted(reference for reference, footprint in footprints.items()
                      if CRYSTAL_FOOTPRINT.match(str(footprint[1]).split(":")[-1]))
    found = []
    holding = [rule for rule in rules or [] if any(len(node) > 1 and str(node[1]) == "courtyard_clearance"
                                                  for node in sexpr.children(rule, "constraint"))]
    for crystal in crystals:
        others = set(footprints) - {crystal}
        forms = []
        for rule in holding:
            text = sole_rule_form(rule)
            matched = KEEP_CLEAR_CONDITION.fullmatch(text) if text is not None else None
            minimum = written_minimum(rule, "courtyard_clearance", r"[0-9]+(?:\.[0-9]+)?mm")
            if matched and matched.group(1) == crystal and minimum is not None:
                forms.append((rule, figure_of(minimum), set(re.findall(r"B\.Reference != '([^']+)'", matched.group(2)))))
        if not forms:
            found.append(Violation(design.project, "crystal_keepclear", f"{design.rules} crystal {crystal}",
                                   f"{crystal} is a crystal, and the rules file holds no rule keeping the parts unrelated "
                                   f"to the oscillator clear of it: add (rule \"Crystal keep-clear\" (condition "
                                   f"\"A.Reference == '{crystal}' && B.Reference != '<related part>'\") (constraint "
                                   f"courtyard_clearance (min {KEEP_CLEAR_MM:g}mm))), with one B.Reference != '<part>' "
                                   "for each part related to the oscillator"))
            continue
        for rule, figure, exempt in forms:
            if figure < KEEP_CLEAR_MM:
                found.append(Violation(design.project, "crystal_keepclear", f"{design.rules} {rule_at(rule)}",
                                       f"{rule_at(rule)} keeps parts {figure:g} mm from the courtyard of {crystal}, "
                                       f"under the {KEEP_CLEAR_MM:g} mm the crystal keep-clear holds; raise its minimum"))
            elif others and not others - exempt:
                found.append(Violation(design.project, "crystal_keepclear", f"{design.rules} {rule_at(rule)}",
                                       f"{rule_at(rule)} exempts every other part of the layout from the keep-clear of "
                                       f"{crystal}, so it holds nothing; exempt only the parts related to the oscillator"))
        formed = {id(rule) for rule, _, _ in forms}
        for rule in holding:
            text = sole_rule_form(rule)
            elsewhere = KEEP_CLEAR_CONDITION.fullmatch(text) if text is not None else None
            if elsewhere and elsewhere.group(1) != crystal:
                continue
            if id(rule) in formed or f"'{crystal}'" not in " ".join(str(node[1]) for node in sexpr.children(rule, "condition") if len(node) > 1):
                continue
            found.append(Violation(design.project, "crystal_keepclear", f"{design.rules} {rule_at(rule)}",
                                   f"{rule_at(rule)} holds a courtyard_clearance constraint and names {crystal}, but not "
                                   "in the one form of the crystal keep-clear, so KiCad may apply it after the keep-clear "
                                   "and loosen it; remove it, or write it as the keep-clear"))
    return found


def exposed_pad(pads: Sequence[board_geometry.Pad], one: board_geometry.Pad) -> bool:
    """Whether a pad is its footprint's exposed pad: the footprint has more than two pads and this one is strictly the largest."""
    area = one.size[0] * one.size[1]
    return len(pads) > 2 and all(area > other.size[0] * other.size[1] for other in pads if other is not one)


#: A net class named ground or gnd in any case is a ground class (see ground_reliefs).
GROUND_CLASS = re.compile(r"(?i)ground|gnd")


def ground_reliefs(design: Design, rules: Optional[List[list]], tree: list, members: Dict[str, Set[str]]
                   ) -> List[Violation]:
    """Every ground net class of the board, with pads the relief applies to, that the rules file does not hold to thermal reliefs.

    A net class named ground or gnd in any case is a ground class. Where a
    pad of the layout on a net of one is not its footprint's exposed pad, the
    rules file needs a rule holding (constraint zone_connection thermal_reliefs)
    whose one condition is a pad of that class, bar each exposed pad it names as
    a reference and a pad number, and every pad it exempts must be an exposed
    pad on a net of the class, with at least one other pad of the class left
    under the rule. A rule in any other form holds nothing.
    """
    table = board_geometry.net_table(tree)
    placed = [board_geometry.footprint_pads(footprint, table) for footprint in sexpr.children(tree, "footprint")]
    found = []
    for ground in sorted(name for name in members if GROUND_CLASS.search(name)):
        pads = [(pad, exposed_pad(group, pad)) for group in placed for pad in group if pad.net in members[ground]]
        if not any(not exposed for _, exposed in pads):
            continue
        exposed = {(pad.reference, pad.number) for pad, is_exposed in pads if is_exposed}
        forms = []
        for rule in rules or []:
            constraints = [node for node in sexpr.children(rule, "constraint") if len(node) > 1 and str(node[1]) == "zone_connection"]
            if not constraints:
                continue
            text = sole_rule_form(rule)
            matched = RELIEF_CONDITION.fullmatch(text) if text is not None else None
            if matched and matched.group(1) == ground and constraints[0][2:] == ["thermal_reliefs"]:
                forms.append((rule, set(re.findall(r"A\.Reference == '([^']+)' && A\.Pad_Number == '([^']+)'", matched.group(2)))))
        where = f"{design.rules} ground class {ground}"
        if not forms:
            found.append(Violation(design.project, "ground_relief", where,
                                   f"the pads of net class {ground} are joined to a pour by the zone's own setting alone: "
                                   f"the rules file holds no rule giving them thermal reliefs; add (rule \"Ground pad "
                                   f"reliefs\" (condition \"A.Type == 'Pad' && A.hasNetclass('{ground}')\") (constraint "
                                   "zone_connection thermal_reliefs)), with && !(A.Reference == '<part>' && A.Pad_Number "
                                   "== '<n>') for each exposed thermal pad that is joined in full"))
            continue
        for rule, exempt in forms:
            stray = sorted(exempt - exposed)
            if stray:
                found.append(Violation(design.project, "ground_relief", f"{design.rules} {rule_at(rule)}",
                                       f"{rule_at(rule)} exempts {', '.join(f'{ref} pad {number}' for ref, number in stray)} "
                                       f"from the reliefs of net class {ground}, but it is not an exposed pad on a net of "
                                       "the class; exempt only an exposed thermal pad"))
    return found


def corner_minimum(rules: Optional[List[list]]) -> Optional[float]:
    """The least angle the design's corner rule allows at a joint, as KiCad applies it, or None when no corner rule is in force.

    Where several rules in force hold the constraint, KiCad applies the last
    one in the file, so its figure is the one read.
    """
    _, good = held(rules, "track_angle", WORKMANSHIP_RULES[0][3])
    return float(good[-1][1]) if good else None


class Copper:
    """One track or arc on the layout: its net, layer, ends, width and length, and for an arc its mid point."""

    def __init__(self, net: str, layer: str, start, end, width: float, mid=None):
        self.net, self.layer, self.start, self.end, self.width, self.mid = net, layer, start, end, width, mid
        self.centre = self.radius = None
        if mid is not None:
            circle = circumcircle(start, mid, end)
            if circle is not None:
                self.centre, self.radius = circle
        self.length = self.arc_length() if self.centre is not None else math.dist(start, end)

    def kind(self) -> str:
        return "arc" if self.mid is not None else "track"

    def place(self) -> str:
        return (f"{self.kind()} [{self.net}] on {self.layer} from ({coordinate(self.start[0])}, {coordinate(self.start[1])}) "
                f"to ({coordinate(self.end[0])}, {coordinate(self.end[1])}) mm")

    def sweep(self) -> float:
        """The angle the arc turns through from start to end, by way of its mid point, signed."""
        first, through, last = (math.atan2(p[1] - self.centre[1], p[0] - self.centre[0])
                                for p in (self.start, self.mid, self.end))
        sweep = (last - first) % (2 * math.pi)
        if (through - first) % (2 * math.pi) > sweep:
            sweep -= 2 * math.pi
        return sweep

    def arc_length(self) -> float:
        return abs(self.sweep()) * self.radius

    def heading(self, at) -> Tuple[float, float]:
        """The direction the copper runs at one of its ends, as a unit vector along the line it lies on there."""
        if self.centre is None:
            dx, dy = self.end[0] - self.start[0], self.end[1] - self.start[1]
        else:
            dx, dy = -(at[1] - self.centre[1]), at[0] - self.centre[0]
        size = math.hypot(dx, dy)
        return (dx / size, dy / size) if size else (0.0, 0.0)

    def points(self) -> List[Tuple[float, float]]:
        """Points along the copper's centre line, an arc's close enough together that no straight piece between two lies
        more than ARC_SAG off the arc, whatever its radius."""
        if self.centre is None:
            return [self.start, self.end]
        first = math.atan2(self.start[1] - self.centre[1], self.start[0] - self.centre[0])
        sweep = self.sweep()
        step = 2 * math.acos(max(-1.0, 1 - ARC_SAG / self.radius))
        pieces = max(32, math.ceil(abs(sweep) / step))
        return [(self.centre[0] + self.radius * math.cos(first + sweep * i / pieces),
                 self.centre[1] + self.radius * math.sin(first + sweep * i / pieces)) for i in range(pieces + 1)]


def circumcircle(a, b, c):
    """The centre and radius of the circle through three points, or None when they lie on one line."""
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    ux = ((a[0] ** 2 + a[1] ** 2) * (b[1] - c[1]) + (b[0] ** 2 + b[1] ** 2) * (c[1] - a[1])
          + (c[0] ** 2 + c[1] ** 2) * (a[1] - b[1])) / d
    uy = ((a[0] ** 2 + a[1] ** 2) * (c[0] - b[0]) + (b[0] ** 2 + b[1] ** 2) * (a[0] - c[0])
          + (c[0] ** 2 + c[1] ** 2) * (b[0] - a[0])) / d
    return (ux, uy), math.hypot(a[0] - ux, a[1] - uy)


class Layout:
    """The copper of a layout the measured rules read: every track, arc and pad, by net.

    Whether a track meets a pad is judged from the copper by board_geometry's
    contact rule, and a pad whose copper that rule cannot size is never
    measured: it is listed in `unsized` when tracks of its net reach a layer it
    is on, and the measures fail the board naming it.
    """

    def __init__(self, tree: list):
        table = board_geometry.net_table(tree)
        self.copper: List[Copper] = []
        for node in tree[1:]:
            head = sexpr.head(node)
            if head not in ("segment", "arc"):
                continue
            what = f"a {'track' if head == 'segment' else 'arc'} of the layout"
            layer = sexpr.child(node, "layer")
            width = sexpr.child(node, "width")
            self.copper.append(Copper(
                board_geometry.item_net(node, table, what), str(layer[1]) if layer is not None and len(layer) > 1 else "",
                board_geometry.xy(sexpr.child(node, "start"), what), board_geometry.xy(sexpr.child(node, "end"), what),
                board_geometry.number(width, 1, what) if width is not None else 0.0,
                board_geometry.xy(sexpr.child(node, "mid"), what) if head == "arc" else None))
        self.pads = board_geometry.pads(tree)
        self.edges = edge_angle(tree)
        routed = {(copper.net, copper.layer) for copper in self.copper if copper.net}
        self.unsized = [pad for pad in self.pads if not pad.sized() and pad.net
                        and any(net == pad.net and pad.on(layer) for net, layer in routed)]

    def pads_of(self, net: str, layer: str) -> List[board_geometry.Pad]:
        """Every pad of a net on a layer whose copper the contact rule can size."""
        return [pad for pad in self.pads if pad.net == net and pad.on(layer) and pad.sized()]

    def reached(self, copper: Copper, end) -> List[board_geometry.Pad]:
        """Every pad of the copper's net and layer that its end at `end` reaches."""
        return [pad for pad in self.pads_of(copper.net, copper.layer)
                if board_geometry.end_reaches(pad, end, copper.width)]


def shape_sides(node: list, place) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Every straight side of one outline shape, each end carried to the board by `place`.

    A line is one side. A rectangle is four, each shortened at both ends by
    the radius its corners are rounded to, and none where that leaves nothing
    straight. A polygon has a side between each two corners its outline runs
    straight between, and none along a piece it writes as an arc. An arc, a
    circle and a curve turn all along their length, so none has a direction
    to give the edges and none is a side.
    """
    head = sexpr.head(node)[3:]
    what = "a board edge"
    if head == "line":
        return [(place(board_geometry.xy(sexpr.child(node, "start"), what)),
                 place(board_geometry.xy(sexpr.child(node, "end"), what)))]
    if head == "rect":
        (x0, y0), (x1, y1) = (board_geometry.xy(sexpr.child(node, key), what) for key in ("start", "end"))
        radius = sexpr.child(node, "radius")
        rounded = board_geometry.number(radius, 1, what) if radius is not None else 0.0
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        sides = []
        for a, b in zip(corners, corners[1:] + corners[:1]):
            length = math.dist(a, b)
            if length > 2 * rounded + TOUCH:
                step = (rounded * (b[0] - a[0]) / length, rounded * (b[1] - a[1]) / length)
                sides.append((place((a[0] + step[0], a[1] + step[1])), place((b[0] - step[0], b[1] - step[1]))))
        return sides
    if head == "poly":
        ring = []
        for part in (sexpr.child(node, "pts") or [])[1:]:
            if sexpr.head(part) == "xy":
                ring.append((board_geometry.xy(part, what), True))
            elif sexpr.head(part) == "arc":
                ring.append((board_geometry.xy(sexpr.child(part, "start"), what), False))
                ring.append((board_geometry.xy(sexpr.child(part, "end"), what), True))
        return [(place(a), place(ring[(index + 1) % len(ring)][0])) for index, (a, straight) in enumerate(ring)
                if straight and math.dist(a, ring[(index + 1) % len(ring)][0]) > TOUCH]
    return []


def on_edge(node: list) -> bool:
    layer = sexpr.child(node, "layer")
    return layer is not None and len(layer) > 1 and str(layer[1]) == "Edge.Cuts"


def edge_sides(tree: list) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Every straight side of the board's outline as drawn, its own shapes and its footprints', on the board."""
    sides = []
    for node in tree[1:]:
        if sexpr.head(node).startswith("gr_") and on_edge(node):
            sides += shape_sides(node, lambda point: point)
    for footprint in sexpr.children(tree, "footprint"):
        at = board_geometry.placement(footprint, f"the footprint {board_geometry.reference(footprint) or '?'}")
        for node in footprint[1:]:
            if sexpr.head(node).startswith("fp_") and on_edge(node):
                sides += shape_sides(node, lambda point, at=at: board_geometry.placed(point, at))
    return sides


def edge_angle(tree: list) -> float:
    """The direction of the board's edges, in degrees modulo 90: that of the longest straight side of its outline, or 0,
    the board's own axes, for an outline with none."""
    longest, angle = 0.0, 0.0
    for a, b in edge_sides(tree):
        if math.dist(a, b) > longest:
            longest, angle = math.dist(a, b), math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90
    return angle


def off_45(angle: float) -> float:
    """How far an angle in degrees lies from the nearest multiple of 45 degrees."""
    rest = angle % 45
    return min(rest, 45 - rest)


def off_axis(heading, axis) -> float:
    """The angle in degrees between a direction and an axis, read as lines, so 0 to 90."""
    cosine = abs(heading[0] * axis[0] + heading[1] * axis[1])
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def pad_corners(design: Design, layout: Layout, corner: Optional[float], branch: float) -> List[Violation]:
    """WORK-4 at a pad: every two tracks of a net that leave one of its pads on one layer closer together than the item allows.

    KiCad's corner rule does not compare tracks that meet at a pad, so they
    are measured here, each track's direction taken as it leaves the pad. Two
    tracks meeting at a pad are one route turning there, held to `corner`,
    the corner rule's own minimum; a route branches at a pad only where three
    or more of its tracks leave it on one layer, and those are held to
    `branch`. With no corner rule in force, which the check already fails,
    two tracks meeting at a pad are not measured.
    """
    found = []
    for pad in layout.pads:
        if not pad.sized():
            continue
        for layer in sorted({copper.layer for copper in layout.copper if copper.net == pad.net and pad.on(copper.layer)}):
            leaving = []
            for copper in layout.copper:
                if copper.net != pad.net or copper.layer != layer:
                    continue
                for end, other in ((copper.start, copper.end), (copper.end, copper.start)):
                    if (board_geometry.end_reaches(pad, end, copper.width)
                            and not board_geometry.end_reaches(pad, other, copper.width)):
                        heading = copper.heading(end)
                        if copper.centre is None and end == copper.end:
                            heading = (-heading[0], -heading[1])
                        elif copper.centre is not None:
                            towards = (other[0] - end[0], other[1] - end[1])
                            if heading[0] * towards[0] + heading[1] * towards[1] < 0:
                                heading = (-heading[0], -heading[1])
                        leaving.append((copper, heading))
            if len(leaving) == 2:
                least, held = corner, "the corner rule's track_angle allows"
                said = f"{pad.net} turns through {pad.name()} on {layer}"
                remedy = "turn the route through the pad straight or at 45 degrees, as at any other joint"
            else:
                least, held = branch, "WORK_PAD_ANGLE_DEG allows"
                said = f"{pad.net} branches at {pad.name()} on {layer}, {len(leaving)} of its tracks leaving it"
                remedy = "turn its branches to leave the pad square to one another or wider"
            if least is None:
                continue
            for index, (first, a) in enumerate(leaving):
                for second, b in leaving[index + 1:]:
                    apart = math.degrees(math.acos(max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1]))))
                    if apart < least - 1e-6:
                        found.append(Violation(design.project, "workmanship_pad_corner",
                                               f"net {pad.net}: {pad.name()} at ({coordinate(pad.centre[0])}, "
                                               f"{coordinate(pad.centre[1])}) mm on {layer}: {first.place()}; {second.place()}",
                                               f"WORK-4 corners turned at 45 degrees or as arcs: {said}, and two tracks "
                                               f"leave it {apart:.2f} degrees apart, where {held} no less than {least:g} "
                                               f"degrees; KiCad's corner rule does not compare tracks that meet at a pad, "
                                               f"so {remedy}"))
    return found


def detours(design: Design, layout: Layout, ratio: float) -> List[Violation]:
    """WORK-2: every net routed in tracks whose track length exceeds `ratio` times the shortest tree joining all its pads.

    The tree joins the centres of every pad of the net, whatever joins them,
    so zones never enter the measure: a zone cannot shorten the tree, so it
    can neither exempt a net nor take a pad out of it, and a net whose
    connection a zone carries only gains room against it. A pad's centre is
    known whatever its copper, so every net is measured.
    """
    found = []
    nets = board_geometry.by_net(layout.pads)
    for net in sorted({copper.net for copper in layout.copper if copper.net}):
        pads_ = nets.get(net, [])
        if len(pads_) < 2:
            continue
        tree = board_geometry.pad_tree(pads_)
        length = sum(copper.length for copper in layout.copper if copper.net == net)
        if tree > 0 and length > ratio * tree + 1e-6:
            first = sorted(pads_, key=lambda pad: (pad.reference, pad.number))[0]
            found.append(Violation(design.project, "workmanship_detour",
                                   f"net {net}: {len(pads_)} pads, from {first.name()} at "
                                   f"({coordinate(first.centre[0])}, {coordinate(first.centre[1])}) mm",
                                   f"WORK-2 routes run direct: {net}'s tracks are {length:.2f} mm long, {length / tree:.2f} "
                                   f"times the {tree:.2f} mm of the shortest straight-line tree joining its pads, where "
                                   f"WORK_DETOUR_RATIO allows {ratio:g} times; route it the direct way, or move its parts "
                                   "together"))
    return found


def directions(design: Design, layout: Layout, tolerance: float) -> List[Violation]:
    """WORK-9: every track not parallel to the board's edges or at 45 degrees to them.

    A straight track runs one way along its length. An arc turns, so it is held
    by the way it runs at its two ends: a fillet joining two tracks that each
    run one of those ways leaves and meets them along those ways and passes,
    while a flat arc standing in for a track drawn at an odd angle runs that
    angle at its ends and fails.
    """
    found = []
    for copper in layout.copper:
        if copper.length <= TOUCH:
            continue
        ends = (copper.start,) if copper.centre is None else (copper.start, copper.end)
        off, end = max((off_45(math.degrees(math.atan2(*reversed(copper.heading(end)))) - layout.edges), end) for end in ends)
        if off > tolerance + 1e-9:
            how = ("track runs" if copper.centre is None else "arc runs") + f" {off:.2f} degrees off the nearest of those directions"
            if copper.centre is not None:
                how += (f" at its end at ({coordinate(end[0])}, {coordinate(end[1])}) mm, which is the way an arc leaves "
                        "or meets the route")
            found.append(Violation(design.project, "workmanship_direction", f"net {copper.net}: {copper.place()}",
                                   f"WORK-9 routing runs parallel to the board's edges or at 45 degrees to them: the "
                                   f"{how}, where WORK_ANGLE_TOLERANCE_DEG allows {tolerance:g} degrees; redraw it "
                                   "along one of them"))
    return found


def crossed(layout: Layout, copper: Copper) -> List[Tuple[Tuple[float, float], board_geometry.Pad]]:
    """Each pad of its net whose copper the track's copper runs over with neither end reaching it, with a point of the
    track's centre line where it does, at which its direction is read."""
    found = []
    line = copper.points()
    for pad in layout.pads_of(copper.net, copper.layer):
        if (not board_geometry.joins(pad, line, copper.width)
                or any(board_geometry.end_reaches(pad, end, copper.width) for end in (copper.start, copper.end))):
            continue
        over = [(a, b) for a, b in zip(line, line[1:]) if board_geometry.line_reaches(pad, a, b, copper.width)]
        if over:
            a, b = min(over, key=lambda piece: board_geometry.distance_to_segment(pad.centre, *piece))
            found.append((((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), pad))
    return found


def pad_entries(design: Design, layout: Layout, ratio: float, tolerance: float) -> List[Violation]:
    """WORK-10: every track entering, or running across, a pad more than `ratio` times as long as it is wide other than along its long axis."""
    found = []
    for copper in layout.copper:
        meetings = []
        for end, other_end in ((copper.start, copper.end), (copper.end, copper.start)):
            for pad in layout.reached(copper, end):
                if not board_geometry.end_reaches(pad, other_end, copper.width):
                    meetings.append((end, pad, "enters it"))
        meetings += [(point, pad, "runs across it") for point, pad in crossed(layout, copper)]
        for end, pad, how in meetings:
            axis = pad.long_axis()
            if axis is None or max(pad.size) <= ratio * min(pad.size) + 1e-9:
                continue
            off = off_axis(copper.heading(end), axis)
            if off > tolerance + 1e-9:
                found.append(Violation(design.project, "workmanship_pad_entry",
                                       f"net {copper.net}: {copper.place()}, "
                                       f"{'entering' if how == 'enters it' else 'running across'} {pad.name()} at "
                                       f"({coordinate(pad.centre[0])}, {coordinate(pad.centre[1])}) mm",
                                       f"WORK-10 tracks enter a pad along its long axis from its end: {pad.name()} is "
                                       f"{max(pad.size):g} by {min(pad.size):g} mm, more than the {ratio:g} times as long "
                                       f"as wide WORK_PAD_ENTRY_RATIO sets, and the {copper.kind()} {how} {off:.2f} "
                                       f"degrees off its long axis, where WORK_ANGLE_TOLERANCE_DEG allows "
                                       f"{tolerance:g} degrees; bring the track straight into the pad's end"))
    return found


def off_pads(layout: Layout, copper: Copper, steps: int = 200) -> float:
    """How much of a track's length lies off the copper of its net's pads on its layer."""
    line = copper.points()
    pads_ = layout.pads_of(copper.net, copper.layer)
    off = 0.0
    for a, b in zip(line, line[1:]):
        piece = math.dist(a, b) / steps
        for i in range(steps):
            t = (i + 0.5) / steps
            point = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            if not any(pad.distance(point) <= board_geometry.CONTACT for pad in pads_):
                off += piece
    return off


def narrowings(design: Design, layout: Layout, neck: float, widths: Dict[str, float]) -> List[Violation]:
    """WORK-8: every run of track narrower than its net class's track width other than where it necks down into a pad.

    `widths` is each net's class track width. A track narrower than that is
    allowed only as part of a run of such tracks that reaches a pad of its net
    and runs no more than `neck` in all off the copper of its net's pads. A track wider than its class's width,
    a power path widened where there is room, is never a narrowing.
    """
    narrow = [copper for copper in layout.copper if copper.net in widths and copper.width < widths[copper.net] - 1e-6]
    groups: List[List[Copper]] = []
    for copper in narrow:
        joined = [group for group in groups if any(
            other.net == copper.net and other.layer == copper.layer
            and min(math.dist(a, b) for a in (copper.start, copper.end) for b in (other.start, other.end)) <= TOUCH
            for other in group)]
        merged = [copper] + [item for group in joined for item in group]
        groups = [group for group in groups if group not in joined] + [merged]
    found = []
    for group in groups:
        length = sum(off_pads(layout, copper) for copper in group)
        at_pad = any(layout.reached(copper, end) for copper in group for end in (copper.start, copper.end))
        if at_pad and length <= neck + 1e-6:
            continue
        copper = min(group, key=lambda item: (item.start, item.end))
        width = widths[copper.net]
        found.append(Violation(design.project, "workmanship_width", f"net {copper.net}: {copper.place()}",
                               f"WORK-8 one track width for each net class along a route: the track is "
                               f"{min(item.width for item in group):g} mm wide, narrower than its net class's "
                               f"{width:g} mm, along {length:.2f} mm of route off its pads "
                               + ("that reaches no pad" if not at_pad else "from the pad it enters")
                               + f", where WORK_NECK_MM allows a narrower track only within {neck:g} mm of a pad; "
                                 "draw it at its class's width"))
    return found


def unsized_pads(design: Design, layout: Layout) -> List[Violation]:
    """Every pad tracks of its net reach a layer of, whose copper the contact rule cannot size, so the measures that ask
    whether a track meets it cannot be made."""
    return [Violation(design.project, "workmanship_pad_copper",
                      f"net {pad.net}: {pad.name()} at ({coordinate(pad.centre[0])}, {coordinate(pad.centre[1])}) mm",
                      f"WORK-4, WORK-8 and WORK-10 cannot be measured at {pad.name()}: {pad.unsized}, and the "
                      f"check sizes a pad's copper only as a circle, an oval, a rectangle or a rounded rectangle, so it "
                      f"cannot tell whether a track of {pad.net} meets it; give the pad one of those shapes")
            for pad in layout.unsized]


#: The most a pad may stand off a straight line, in mm, and still be on it.
ROW_TOLERANCE = 0.05
#: Fewest distinct numbers a footprint needs for its direction to be judged.
NUMBERING_MIN_NUMBERS = 4


def hull_corners(points: Sequence[board_geometry.Point]) -> List[board_geometry.Point]:
    """The corners of the convex hull of `points`, in order, with no point that only lies along a side."""
    ordered = sorted(set(points))
    if len(ordered) < 3:
        return ordered

    def half(sequence):
        chain: List[board_geometry.Point] = []
        for point in sequence:
            while len(chain) >= 2 and ((chain[-1][0] - chain[-2][0]) * (point[1] - chain[-2][1])
                                       - (chain[-1][1] - chain[-2][1]) * (point[0] - chain[-2][0])) <= 1e-9:
                chain.pop()
            chain.append(point)
        return chain
    return half(ordered)[:-1] + half(list(reversed(ordered)))[:-1]


def numbered_ring(footprint: list, table: Dict[str, str]) -> Dict[int, board_geometry.Point]:
    """Where each pad number of a footprint stands on the board, for the numbers that lie round the part.

    Only a numbered pad with copper counts: a pad whose number is not a whole number, a hole with no copper and an
    opening on a paste or mask layer alone are left out. A pad that lies inside the outline of the rest, such as an
    exposed centre pad, is left out, and so is a number that more than one of the remaining pads carries.
    """
    nodes = sexpr.children(footprint, "pad")
    centres: List[Tuple[int, board_geometry.Point]] = []
    for node, pad in zip(nodes, board_geometry.footprint_pads(footprint, table)):
        kind = str(node[2]) if len(node) > 2 else ""
        if (kind != "np_thru_hole" and re.fullmatch(r"[0-9]+", pad.number)
                and any(layer.endswith(".Cu") for layer in pad.layers)):
            centres.append((int(pad.number), pad.centre))
    corners = hull_corners([point for _, point in centres])
    if len(corners) < 3:
        return {}
    sides = list(zip(corners, corners[1:] + corners[:1]))
    ring = [(number, point) for number, point in centres
            if min(board_geometry.distance_to_segment(point, a, b) for a, b in sides) <= ROW_TOLERANCE]
    counts: Dict[int, int] = {}
    for number, _ in ring:
        counts[number] = counts.get(number, 0) + 1
    return {number: point for number, point in ring if counts[number] == 1}


def on_lines(points: Sequence[board_geometry.Point]) -> Optional[List[List[board_geometry.Point]]]:
    """The straight lines the points stand in, the line with most points first, or None for more than four.

    Two points are the least a line holds; a point on no such line stands alone.
    """
    left = list(points)
    lines: List[List[board_geometry.Point]] = []
    while left:
        best = [left[0]]
        for i, a in enumerate(left):
            for b in left[i + 1:]:
                held = [p for p in left
                        if abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / math.dist(a, b) <= ROW_TOLERANCE]
                if len(held) > len(best):
                    best = held
        lines.append(best)
        left = [p for p in left if p not in best]
    return lines if len(lines) <= 4 else None


def direction_of(line: Sequence[board_geometry.Point]) -> Optional[float]:
    """The direction of a line of two points or more, in degrees modulo 180, or None for one point."""
    if len(line) < 2:
        return None
    far = max(((a, b) for a in line for b in line), key=lambda pair: math.dist(*pair))
    return math.degrees(math.atan2(far[1][1] - far[0][1], far[1][0] - far[0][0])) % 180


def rows_or_sides(ring: Dict[int, board_geometry.Point]) -> bool:
    """Whether the pads stand in two parallel rows or on the four sides of a part."""
    lines = on_lines(list(ring.values()))
    if lines is None or len(lines) < 2:
        return False
    directions = [direction_of(line) for line in lines if len(line) > 1]

    def apart(a: float, b: float) -> float:
        return min((a - b) % 180, (b - a) % 180)
    if len(lines) == 2:
        return len(directions) < 2 or apart(directions[0], directions[1]) <= 1.0
    if len(lines) != 4 or len(directions) != 4:
        return False
    turns = sorted(apart(directions[0], d) for d in directions[1:])
    return turns[0] <= 1.0 and all(abs(turn - 90) <= 1.0 for turn in turns[1:])


def numbered_clockwise(footprint: list, table: Dict[str, str]) -> Optional[bool]:
    """Whether the pad numbers of a dual-row or four-sided footprint run clockwise round the part as seen from its top,
    or None when the footprint is not judged: its pads do not stand in two parallel rows or on four sides, it has
    fewer than four distinct numbers, or its numbers follow no single direction round the part.

    The numbers are taken in ascending order and the turn from each to the next is read about the centroid of the
    pads, with y pointing down the board as KiCad writes it, so a growing angle is clockwise on the screen. Every turn
    has to be in the same direction, none of nought (a pad in line with the centroid and another), and all together less than a full turn. A
    footprint on the back of the board is seen from the back, so the sense is turned about.
    """
    ring = numbered_ring(footprint, table)
    if len(ring) < NUMBERING_MIN_NUMBERS or not rows_or_sides(ring):
        return None
    points = [ring[number] for number in sorted(ring)]
    cx, cy = sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)
    angles = [math.degrees(math.atan2(p[1] - cy, p[0] - cx)) for p in points]
    steps = [(b - a + 180) % 360 - 180 for a, b in zip(angles, angles[1:])]
    if all(step > 1e-6 for step in steps):
        clockwise = True
    elif all(step < -1e-6 for step in steps):
        clockwise = False
    else:
        return None
    if abs(sum(steps)) >= 360:
        return None
    layer = sexpr.child(footprint, "layer")
    on_back = layer is not None and len(layer) > 1 and str(layer[1]).startswith("B.")
    return clockwise != on_back


def pad_numbering(design: Design, tree: list) -> List[Violation]:
    """Every footprint of a layout, in two parallel rows or on four sides, whose pad numbers run clockwise as seen from
    the top of the part. Real dual-row and four-sided packages number counter-clockwise from pin 1, so a footprint that
    runs the other way is the mirror image of the part and fits it only turned over."""
    table = board_geometry.net_table(tree)
    found = []
    for footprint in sexpr.children(tree, "footprint"):
        if numbered_clockwise(footprint, table) is not True:
            continue
        reference = board_geometry.reference(footprint) or "?"
        name = str(footprint[1]).split(":")[-1] if len(footprint) > 1 else "?"
        part = next((str(item[2]) for item in sexpr.children(footprint, "property")
                     if len(item) > 2 and str(item[1]) == "MPN" and str(item[2]).strip()), "")
        what = f"{reference} ({name}{', part ' + part if part else ''})"
        found.append(Violation(design.project, "pad_numbering", what,
                               f"the pad numbers of {what} run clockwise round the part as seen from its top, the mirror "
                               "image of the counter-clockwise numbering from pin 1 that a dual-row or four-sided package "
                               "has, so the part would fit only turned over; number the pads counter-clockwise from pin 1"))
    return found


#: The values of a schematic symbol's text field named dnp that say the part is not populated, compared in lower case.
DNP_TEXTS = ("true", "yes", "1")


class SymbolMarks(NamedTuple):
    """What one schematic symbol (one unit of a reference) says about being populated."""

    unit: str
    attribute: bool
    text: Optional[bool]


def schematic_marks(root: str, design: Design, repository: Repository) -> Dict[str, List[SymbolMarks]]:
    """Each reference the design's schematic places, with what each of its units says: KiCad's own do-not-populate
    attribute on the symbol instance, and the truth of a text field named dnp in any case (None where it has none).

    Every sheet the schematic reaches is read, a power symbol and a symbol with `on_board` set to `no` are left out, as
    `placed_positions` leaves them out, and a sheet that cannot be read is skipped, since the design fails for it already.
    """
    marks: Dict[str, List[SymbolMarks]] = {}
    try:
        files = sorted(sheet_files(root, design.schematic, repository.tracked))
    except (OSError, sexpr.SexprError):
        return marks
    for path in files:
        try:
            with open(os.path.join(root, path), encoding="utf-8") as handle:
                tree = sexpr.parse_one(handle.read())
        except (OSError, sexpr.SexprError):
            continue
        library = sexpr.child(tree, "lib_symbols") or []
        power = {str(item[1]) for item in sexpr.children(library, "symbol") if len(item) > 1 and sexpr.child(item, "power")}
        for symbol in sexpr.children(tree, "symbol"):
            if sexpr.child(symbol, "lib_id") is None:
                continue
            identity = str((sexpr.child(symbol, "lib_name") or sexpr.child(symbol, "lib_id"))[1])
            on_board = sexpr.child(symbol, "on_board")
            if identity in power or (on_board is not None and len(on_board) > 1 and on_board[1] == "no"):
                continue
            fields = [(str(prop[1]), str(prop[2])) for prop in sexpr.children(symbol, "property") if len(prop) > 2]
            references = []
            for project in sexpr.children(sexpr.child(symbol, "instances") or [], "project"):
                if len(project) > 1 and project[1] == design.name:
                    references += [str(ref[1]) for where in sexpr.children(project, "path")
                                   for ref in sexpr.children(where, "reference") if len(ref) > 1]
            if not references:
                references = [text for name, text in fields if name == "Reference" and text]
            flag = sexpr.child(symbol, "dnp")
            attribute = flag is not None and len(flag) > 1 and str(flag[1]) == "yes"
            texts = [text.strip().lower() in DNP_TEXTS for name, text in fields if name.lower() == "dnp"]
            unit_item = sexpr.child(symbol, "unit")
            unit = str(unit_item[1]) if unit_item is not None and len(unit_item) > 1 else "1"
            for reference in references:
                marks.setdefault(reference, []).append(SymbolMarks(unit, attribute, texts[0] if texts else None))
    return marks


def dnp_agreement(design: Design, tree: list, yaml, root: str, repository: Repository,
                  not_for_manufacture: bool) -> List[Violation]:
    """Every part the layout, the schematic and the parts record do not agree is populated, and every schematic symbol
    whose text field named dnp disagrees with its do-not-populate attribute.

    The ordering step builds the parts list from the schematic with KiCad's `--exclude-dnp`, which reads only the
    attribute, and the placement file from the layout, so a part marked in one and not the other is listed as fitted
    or placed without being listed. The layout marks a part with the `dnp` attribute of its footprint; the schematic
    marks it when any unit of its symbol carries the attribute (a reference whose units differ fails); the record marks
    it with `fitted: "no"`, and a position without that key is fitted. A source that does not list a reference says
    nothing about it, and a record that cannot be read is no source here, since the design fails for it already.
    """
    layout = {}
    for footprint in sexpr.children(tree, "footprint"):
        reference = board_geometry.reference(footprint)
        if reference:
            attributes = sexpr.child(footprint, "attr") or []
            layout[reference] = "dnp" in [str(item) for item in attributes[1:]]
    schematic = schematic_marks(root, design, repository)
    stated, _ = read_specification(yaml, root, repository, design, not_for_manufacture)
    found = []
    for reference in sorted(schematic):
        units = schematic[reference]
        if len({unit.attribute for unit in units}) > 1:
            found.append(Violation(design.project, "dnp_agreement", reference,
                                   f"the units of {reference} disagree on do not populate: unit "
                                   f"{', '.join(u.unit for u in units if u.attribute)} say it is not populated and unit "
                                   f"{', '.join(u.unit for u in units if not u.attribute)} say it is fitted; set the attribute "
                                   "on every unit alike"))
        for unit in units:
            if unit.text is not None and unit.text != unit.attribute:
                says = "do not populate" if unit.text else "fitted"
                has = "do not populate" if unit.attribute else "fitted"
                found.append(Violation(design.project, "dnp_agreement", f"{reference} unit {unit.unit}",
                                       f"the schematic symbol {reference} (unit {unit.unit}) carries a text field dnp that says "
                                       f"{says} while its do-not-populate attribute says {has}; KiCad's parts list reads only "
                                       "the attribute, so set the attribute and make the field agree or remove it"))
    for reference in sorted(set(layout) | set(schematic) | (set(stated) if stated is not None else set())):
        said = {}
        if reference in layout:
            said["the layout"] = layout[reference]
        if reference in schematic:
            said["the schematic"] = any(unit.attribute for unit in schematic[reference])
        if stated is not None and reference in stated:
            said["the parts record"] = stated[reference].get("fitted") == NOT_FITTED
        if len(set(said.values())) < 2:
            continue
        words = ", ".join(f"{who} marks it {'not populated' if flag else 'fitted'}" for who, flag in said.items())
        found.append(Violation(design.project, "dnp_agreement", reference,
                               f"{reference} is not held to one answer on do not populate: {words}; the parts list, the "
                               "placement file and the parts record each read their own, so make all three agree"))
    return found


def measured(design: Design, layout: Layout, figures: Dict[str, float], corner: Optional[float]) -> List[Violation]:
    """Every measured workmanship rule but the width rule, which needs the nets' classes, each whose figure the design sets.

    `corner` is the corner rule's minimum, which two tracks meeting at a pad are held to.
    """
    found = unsized_pads(design, layout)
    if "WORK_PAD_ANGLE_DEG" in figures:
        found += pad_corners(design, layout, corner, figures["WORK_PAD_ANGLE_DEG"])
    if "WORK_DETOUR_RATIO" in figures:
        found += detours(design, layout, figures["WORK_DETOUR_RATIO"])
    if "WORK_ANGLE_TOLERANCE_DEG" in figures:
        found += directions(design, layout, figures["WORK_ANGLE_TOLERANCE_DEG"])
        if "WORK_PAD_ENTRY_RATIO" in figures:
            found += pad_entries(design, layout, figures["WORK_PAD_ENTRY_RATIO"], figures["WORK_ANGLE_TOLERANCE_DEG"])
    return found


def class_widths(project: dict) -> Tuple[Dict[str, Tuple[float, float]], List[str]]:
    """Each net class's (priority, track width) from the project file, and every class whose width cannot be read.

    A class that leaves its track width out, or writes it null, takes the
    Default class's, as KiCad gives it; one that writes anything but a positive
    number of millimetres is named, as is a Default class with no width. A
    class with no priority ranks below every class that has one.
    """
    given: Dict[str, Tuple[float, Optional[float]]] = {}
    unreadable = []
    for netclass in setting(project, "net_settings", "classes") or []:
        if not isinstance(netclass, dict) or not isinstance(netclass.get("name"), str):
            continue
        priority = netclass.get("priority")
        rank = float(priority) if isinstance(priority, (int, float)) and not isinstance(priority, bool) else math.inf
        width = netclass.get("track_width")
        if width is None:
            given[netclass["name"]] = (rank, None)
        elif positive_number(width):
            given[netclass["name"]] = (rank, float(width))
        else:
            unreadable.append(netclass["name"])
    default = given.get("Default", (math.inf, None))[1]
    if default is None and "Default" not in unreadable:
        unreadable.append("Default")
    widths = {name: (rank, width if width is not None else default) for name, (rank, width) in given.items()}
    return {name: (rank, width) for name, (rank, width) in widths.items() if width is not None}, unreadable


def project_class_names(project: dict) -> Set[str]:
    """Every net class the project file names, and Mains and Mains_Entry, whatever its track width reads as.

    The classes a layout's nets are resolved against are these, not the ones
    with a readable width, so a net in a class whose width cannot be read is
    still placed in that class and never falls to Default.
    """
    return {entry["name"] for entry in setting(project, "net_settings", "classes") or []
            if isinstance(entry, dict) and isinstance(entry.get("name"), str)} | {"Mains", "Mains_Entry"}


def net_widths(nets: Set[str], members: Dict[str, Set[str]], widths: Dict[str, Tuple[float, float]]) -> Dict[str, float]:
    """Each net's class track width, as KiCad resolves it.

    A net KiCad places in several classes takes the width of the one ranked
    first, the lowest priority number; a net in none takes the Default class's.
    """
    found = {}
    for net in nets:
        held = sorted((widths[name][0], name) for name, inside in members.items() if net in inside and name in widths)
        if held:
            found[net] = widths[held[0][1]][1]
        elif "Default" in widths:
            found[net] = widths["Default"][1]
    return found


# --- Barriers, paste and pours ---------------------------------------------------
#
# Three more rules KiCad does not measure, each read from the layout file as
# copper on the board. None is held to a figure of the check's own: the barrier
# and the paste are held to an area the design sets as a project text variable
# (see MEASURED), and the pour gap to the board's own minimum clearance. The
# barrier and the pour gap read the fills of the layout as KiCad has just
# refilled them, never as the file was committed, since a committed fill may be
# out of date.


#: How much more than its figure, in mm squared, an area may be measured to be and still meet it: far under
#: anything drawn, over the error of an area found by polygons.
AREA = 1e-6

#: How much a gap may fall short of the board's minimum clearance, in mm, and
#: still meet it: the nanometre KiCad rounds a coordinate to.
ROUNDING = 1e-6
#: How far under its figure the measure's route may stand before the pair counts as one KiCad's report ought to name: KiCad approximates curved copper by polygons, so a pair at the figure can read a few hundredths under it there.
OMISSION_TOLERANCE_MM = 0.05


def zone_fills(tree: list) -> List[Tuple[str, str, List[board_geometry.Point]]]:
    """Every fill a layout holds, as (the zone's net, the layer it is on, the corners of its outline).

    KiCad writes each fill as one outline per polygon, any holes joined into it
    by a bridge of no width, so a point is inside it by the even-odd rule. A
    zone with no net is a rule area and carries no fill. A fill written in any
    other form raises Unreadable.
    """
    table = board_geometry.net_table(tree)
    found = []
    for zone in sexpr.children(tree, "zone"):
        net = board_geometry.item_net(zone, table, "a zone of the layout")
        if not net:
            continue
        for fill in sexpr.children(zone, "filled_polygon"):
            layer, points = sexpr.child(fill, "layer"), sexpr.child(fill, "pts")
            what = f"a fill of the zone of {net}"
            if layer is None or len(layer) < 2 or points is None:
                raise board_geometry.Unreadable(f"{what} has no layer or no corners where KiCad writes them")
            if any(sexpr.head(corner) != "xy" for corner in points[1:]) or len(points) < 4:
                raise board_geometry.Unreadable(f"{what} is {sexpr.dump(points)[:60]}, not a run of (xy ...) corners")
            found.append((net, str(layer[1]), [board_geometry.xy(corner, what) for corner in points[1:]]))
    return found


def copper_layers(tree: list) -> List[str]:
    """The copper layers of a layout in the order KiCad stacks them, front to back; the two outer ones where it names none."""
    named = [str(entry[1]) for entry in (sexpr.child(tree, "layers") or [])[1:]
             if isinstance(entry, list) and len(entry) > 1 and str(entry[1]).endswith(".Cu")]
    if not named:
        return ["F.Cu", "B.Cu"]
    inner = sorted((name for name in named if name not in ("F.Cu", "B.Cu")), key=lambda name: (len(name), name))
    return [name for name in ["F.Cu"] if name in named] + inner + [name for name in ["B.Cu"] if name in named]


class Via:
    """One via on the layout: its net, centre, size and drill, and the copper layers its hole joins."""

    def __init__(self, net: str, centre, size: float, drill: float, layers: Sequence[str]):
        self.net, self.centre, self.size, self.drill, self.layers = net, centre, size, drill, tuple(layers)

    def place(self) -> str:
        return f"via at ({coordinate(self.centre[0])}, {coordinate(self.centre[1])}) mm"


def board_vias(tree: list, stack: Sequence[str]) -> List[Via]:
    """Every via on the layout, the copper layers of `stack` between the two it names as the ones it joins."""
    table = board_geometry.net_table(tree)
    found = []
    for node in sexpr.children(tree, "via"):
        what = "a via of the layout"
        size, drill = sexpr.child(node, "size"), sexpr.child(node, "drill")
        ends = [stack.index(str(name)) for name in (sexpr.child(node, "layers") or [])[1:] if str(name) in stack]
        found.append(Via(board_geometry.item_net(node, table, what), board_geometry.xy(sexpr.child(node, "at"), what),
                         board_geometry.number(size, 1, what) if size is not None else 0.0,
                         board_geometry.number(drill, 1, what) if drill is not None else 0.0,
                         stack[min(ends):max(ends) + 1] if ends else stack))
    return found


class Piece:
    """One piece of copper on the layout: what it is, its net, the layers it is on, and its outline as polygons."""

    def __init__(self, kind: str, net: str, layers: Sequence[str], polygons: List[board_geometry.Polygon]):
        self.kind, self.net, self.layers, self.polygons = kind, net, tuple(layers), polygons
        points = [point for polygon in polygons for point in polygon]
        self.bounds = (min(x for x, _ in points), min(y for _, y in points),
                       max(x for x, _ in points), max(y for _, y in points)) if points else (0.0, 0.0, 0.0, 0.0)


def copper_pieces(tree: list, stack: Sequence[str], pads: Sequence[board_geometry.Pad], fills) -> List[Piece]:
    """Every track, arc, via, pad and fill of a layout as a piece of copper with its outline on the board."""
    found = []
    for copper in Layout(tree).copper:
        found.append(Piece(copper.kind(), copper.net, [copper.layer], board_geometry.swept(copper.points(), copper.width)))
    for via in board_vias(tree, stack):
        found.append(Piece("via", via.net, via.layers, [board_geometry.disc(via.centre, via.size / 2)]))
    for pad in pads:
        found.append(Piece("pad", pad.net, [layer for layer in stack if pad.on(layer)], [pad.outline()]))
    for net, layer, polygon in fills:
        found.append(Piece("zone fill", net, [layer], [polygon]))
    return found


def barrier_strip(inside: Sequence[board_geometry.Pad], outside: Sequence[board_geometry.Pad]
                  ) -> Optional[Tuple[float, float, float, float]]:
    """The rectangle between two groups of pads, as (left, top, right, bottom), or None where their boxes overlap on both axes.

    Each group is the box about its pads' full sizes. Where the groups are
    apart along x the strip runs from the inner edge of one to the inner edge
    of the other over the extent of both along y; otherwise, where they are
    apart along y, the same turned the other way.
    """
    first = [pad.box() for pad in inside]
    second = [pad.box() for pad in outside]
    a = (min(b[0] for b in first), min(b[1] for b in first), max(b[2] for b in first), max(b[3] for b in first))
    b = (min(b[0] for b in second), min(b[1] for b in second), max(b[2] for b in second), max(b[3] for b in second))
    left, top, right, bottom = min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])
    if a[2] <= b[0]:
        return a[2], top, b[0], bottom
    if b[2] <= a[0]:
        return b[2], top, a[0], bottom
    if a[3] <= b[1]:
        return left, a[3], right, b[1]
    if b[3] <= a[1]:
        return left, b[3], right, a[1]
    return None


def pad_numbers(pads: Sequence[board_geometry.Pad]) -> str:
    numbers = ", ".join(pad.number or "(unnumbered)" for pad in pads)
    return f"pad{'s' if len(pads) > 1 else ''} {numbers}"


def mains_barrier(design: Design, tree: list, fills, mains: Set[str], allowed: float) -> List[Violation]:
    """Every piece of copper under a part that bridges the barrier between the Mains net class and the rest of the board.

    A part with a pad on a Mains-class net and a pad on another net crosses
    the barrier the separation rule holds, and under it, between the two
    groups of pads, no more than `allowed` mm squared of copper may lie, summed
    over its layers: a track, an arc, a via, a pad or a pour's fill, so no
    creepage path runs under the part. The strip between the groups is
    measured as board_check.barrier_strip gives it. A part whose copper in it
    is more than `allowed` fails once for each kind of copper of one net on one
    layer that has area in it, naming that area and the part's total. The
    copper of the pads that define the two groups is the strip's edges and is
    not in it. A part with Mains-class pads and pads of no Mains class that
    cannot be measured fails by name: one whose two groups' boxes overlap along
    both axes, so no strip lies between them, or whose pads off the class have
    no net, so it is not known to bridge. A pad on a Mains-class net is a
    Mains-class pad whatever its number, copper layer or net name. A pad that
    carries no net is in neither group: one on a net named unconnected-(...)
    that no other pad carries, and one with no net that has no number or no
    copper layer. A part whose pads off the class are all such pads is not
    judged. The copper of every pad, those included, still lies in the strip.
    `fills` are the layout's fills as KiCad has refilled them.
    """
    table = board_geometry.net_table(tree)
    parts = []
    every = []
    found = []
    footprints = [(footprint, board_geometry.footprint_pads(footprint, table)) for footprint in sexpr.children(tree, "footprint")]
    carriers: Dict[str, int] = {}
    for _, placed in footprints:
        every += placed
        for pad in placed:
            carriers[pad.net] = carriers.get(pad.net, 0) + 1
    for footprint, placed in footprints:
        inside = [pad for pad in placed if pad.net in mains]
        outside, unnetted = [], []
        for pad in placed:
            if pad.net in mains:
                continue
            if pad.net:
                lone = pad.net.rsplit("/", 1)[-1].startswith(UNCONNECTED_NET) and carriers[pad.net] == 1
                if not lone:
                    outside.append(pad)
            elif pad.number and any(layer.endswith(".Cu") for layer in pad.layers):
                unnetted.append(pad)
        if not inside or not (outside or unnetted):
            continue
        reason, strip = "", None
        if not outside:
            outside = unnetted
            reason = (f"its only pads off the Mains class, {pad_numbers(unnetted)}, have no net, so whether it bridges "
                      "the barrier is not known")
        else:
            strip = barrier_strip(inside, outside)
            if strip is None:
                reason = "the boxes of its two groups of pads overlap along both axes, so no strip lies between them"
        if reason:
            name = board_geometry.reference(footprint) or "?"
            at = board_geometry.placement(footprint, f"the footprint {name}")
            found.append(Violation(
                design.project, "mains_barrier", f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm: barrier not measurable",
                f"{name} has Mains-class {', '.join(sorted({pad.net for pad in inside}))} ({pad_numbers(inside)}) and other "
                f"pads ({pad_numbers(outside)}), and the copper between them cannot be measured: {reason}; the barrier "
                "rule does not support such a part, so use a part whose Mains-class pads lie apart from its other pads "
                "along one axis, with every numbered, coppered pad that is not Mains-class on a net, a pin meant to be open "
                "being flagged no-connect in the schematic"))
            continue
        parts.append((footprint, inside, outside, strip))
    if not parts:
        return found
    stack = copper_layers(tree)
    pieces = copper_pieces(tree, stack, every, fills)
    for footprint, inside, outside, strip in parts:
        name = board_geometry.reference(footprint) or "?"
        left, top, right, bottom = strip
        lying: Dict[Tuple[int, str, str, str], Tuple[float, int, Tuple[float, float]]] = {}
        for piece in pieces:
            if piece.bounds[2] <= left or piece.bounds[0] >= right or piece.bounds[3] <= top or piece.bounds[1] >= bottom:
                continue
            area, where = 0.0, None
            for polygon in piece.polygons:
                clipped = board_geometry.clip_to_box(polygon, strip)
                share = board_geometry.polygon_area(clipped) if len(clipped) > 2 else 0.0
                if share > 0 and where is None:
                    where = (sum(x for x, _ in clipped) / len(clipped), sum(y for _, y in clipped) / len(clipped))
                area += share
            if area <= AREA:
                continue
            for layer in piece.layers:
                key = (stack.index(layer) if layer in stack else len(stack), layer, piece.net, piece.kind)
                total, count, first = lying.get(key, (0.0, 0, where))
                lying[key] = (total + area, count + 1, first)
        total = sum(area for area, _, _ in lying.values())
        if total <= allowed + AREA:
            continue
        at = board_geometry.placement(footprint, f"the footprint {name}")
        for (_, layer, net, kind), (area, count, first) in sorted(lying.items()):
            what = f"{count} {kind}s" if count > 1 else f"a {kind}"
            found.append(Violation(
                design.project, "mains_barrier",
                f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm: {kind} of {net or '(no net)'} on {layer}",
                f"{name} joins Mains-class {', '.join(sorted({pad.net for pad in inside}))} ({pad_numbers(inside)}) to "
                f"{', '.join(sorted({pad.net for pad in outside}))} ({pad_numbers(outside)}), and {what} of "
                f"{('net ' + net) if net else 'no net'} on {layer} {'lie' if count > 1 else 'lies'} under it between them: {area:.3f} square mm inside "
                f"the strip from ({coordinate(left)}, {coordinate(top)}) to ({coordinate(right)}, {coordinate(bottom)}) mm, "
                f"near ({coordinate(first[0])}, {coordinate(first[1])}) mm; the part has {total:.3f} square mm of copper "
                f"between its Mains-class pads and its other pads, over all layers, where BARRIER_COPPER_MM2 allows "
                f"{allowed:g}, so move the copper, and cut any pour back, clear of that strip"))
    return found


# --- Mains copper against low-voltage copper on every layer -----------------------


#: The violation the rule raises for any pair of copper it holds too close, and for copper it cannot measure.
LAYER_RULE = "mains_layer_separation"

#: The name the rule goes by inside the layout rule check's own wording, which the signed exceptions are matched against.
LAYER_SHORTFALL_RULE = f"{RESERVED}: mains-to-low-voltage layer separation"

#: How far inner-layer copper of any net keeps from the wall of a barrier slot, in mm: the wall is exposed glass fibre.
#: It is a figure of the check, not of the signed record.
SLOT_WALL_MM = 1.5

#: The distance at which two pieces of copper in plan view overlap, in mm.
OVERLAP_MM = board_geometry.CONTACT

#: KiCad's word for an item with no net, written between square brackets.
NO_NET = "<no net>"

#: The cell, in mm, of the grid that finds the low-voltage copper near a Mains-class item.
FIND_CELL_MM = 20.0

#: The graphics a layout draws that are copper when they are on a copper layer, and the texts that are never measured.
COPPER_GRAPHICS = ("line", "arc", "circle", "rect", "poly")
COPPER_TEXTS = ("gr_text", "fp_text", "gr_text_box", "fp_text_box")

#: Why a curve drawn on a copper layer fails by name.
COPPER_CURVE = "cannot measure a copper curve, which the layout file gives as a Bezier this check does not size; draw it as arcs and lines"


class LayerItem:
    """One piece of copper as the cross-layer rule holds it.

    `stored` is the layers KiCad compares it on: the copper layers a pad is
    written on, a via's span, a track's layer, a pour's. `reach` is the layers
    it has copper on, which a plated through hole widens to every copper layer.
    `name` is KiCad's wording for it. A non-empty `unmeasured` says why its
    copper cannot be measured from the layout file.
    """

    def __init__(self, kind: str, net: str, stored: Sequence[str], reach: Sequence[str],
                 polygons: Sequence[board_geometry.Polygon], name: str, unmeasured: str = "", margin: float = 0.0):
        self.kind, self.net = kind, net
        self.stored, self.reach = tuple(stored), tuple(reach)
        self.shape = board_geometry.Shape(polygons, margin)
        self.name = name
        self.unmeasured = unmeasured

    def centre(self) -> Tuple[float, float]:
        left, top, right, bottom = self.shape.bounds
        return (left + right) / 2, (top + bottom) / 2

    def on(self, stack: Sequence[str]) -> str:
        return "every copper layer" if len(stack) > 2 and set(self.reach) == set(stack) else ", ".join(self.reach)


class LayerFinding:
    """One pair of copper, or one piece of copper and a slot, held too close by the cross-layer rule."""

    def __init__(self, test: str, mains: Optional[LayerItem], other: LayerItem, measured: float, figure: float,
                 rounds: int = 0, slot: str = ""):
        self.test, self.mains, self.other = test, mains, other
        self.measured, self.figure, self.rounds, self.slot = measured, figure, rounds, slot
        self.shortfall: Optional[Shortfall] = None

    def key(self, stack: Sequence[str]) -> tuple:
        if self.mains is None:
            return (self.test, self.slot, self.other.kind, self.other.net, self.other.on(stack))
        return (self.test, self.mains.kind, self.mains.net, self.mains.on(stack),
                self.other.kind, self.other.net, self.other.on(stack))


class LayerResult:
    """What the cross-layer rule found: the findings, and what it could not measure."""

    def __init__(self):
        self.findings: List[LayerFinding] = []
        self.unmeasured: Dict[str, str] = {}


def graphic_polygons(node: list, place, what: str) -> Tuple[List[board_geometry.Polygon], float]:
    """The copper of a graphic drawn on a copper layer, as polygons and a margin: a stroke swept along its line, or the area it fills with the stroke's half width round it.

    KiCad draws a filled graphic's outline with its stroke as well as filling
    it, so its copper reaches half the stroke's width past the ring; that half
    width is the margin returned, 0 for an unfilled graphic whose stroke is
    the polygons.
    """
    head = sexpr.head(node)[3:]
    stroke = sexpr.child(node, "stroke")
    width_node = sexpr.child(stroke, "width") if stroke is not None else sexpr.child(node, "width")
    width = board_geometry.number(width_node, 1, what) if width_node is not None else 0.0
    fill = sexpr.child(node, "fill")
    filled = fill is not None and len(fill) > 1 and str(fill[1]) in ("yes", "solid")
    if head == "line":
        line = [place(board_geometry.xy(sexpr.child(node, "start"), what)), place(board_geometry.xy(sexpr.child(node, "end"), what))]
    elif head == "arc":
        line = [place(p) for p in board_geometry.arc_points(board_geometry.xy(sexpr.child(node, "start"), what),
                                                              board_geometry.xy(sexpr.child(node, "mid"), what),
                                                              board_geometry.xy(sexpr.child(node, "end"), what))]
    else:
        if head == "circle":
            centre, edge = board_geometry.xy(sexpr.child(node, "center"), what), board_geometry.xy(sexpr.child(node, "end"), what)
            ring = [place(p) for p in board_geometry.circle_points(centre, math.dist(centre, edge))]
        elif head == "rect":
            (x1, y1), (x2, y2) = (board_geometry.xy(sexpr.child(node, "start"), what), board_geometry.xy(sexpr.child(node, "end"), what))
            ring = [place(p) for p in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
        else:
            corners = sexpr.child(node, "pts")
            if corners is None or len(corners) < 4:
                raise board_geometry.Unreadable(f"{what} has a polygon with fewer than three corners")
            ring = [place(board_geometry.xy(corner, what)) for corner in corners[1:]]
        if filled:
            return [ring], width / 2
        line = ring + ring[:1]
    return board_geometry.swept(line, width), 0.0


def zone_copper_layers(zone: list, stack: Sequence[str]) -> List[str]:
    """The copper layers of `stack` a zone is on, its F&B.Cu and *.Cu wildcards written out."""
    named = sexpr.child(zone, "layers") or sexpr.child(zone, "layer") or []
    layers = [str(name) for name in named[1:] if str(name) in stack]
    if "F&B.Cu" in [str(name) for name in named[1:]]:
        layers += [name for name in (stack[0], stack[-1]) if name not in layers]
    if "*.Cu" in [str(name) for name in named[1:]]:
        layers = list(stack)
    return layers


def pour_items(tree: list, stack: Sequence[str]) -> List[LayerItem]:
    """Every copper pour of a layout on each of its layers: the fill as the layout stores it, or its outline where it stores none there.

    A zone with no net is a pour of no net; a zone with a keepout clause is a
    rule area and carries no copper.
    """
    table = board_geometry.net_table(tree)
    found = []
    for zone in sexpr.children(tree, "zone"):
        if sexpr.child(zone, "keepout") is not None:
            continue
        what = "a zone of the layout"
        net = board_geometry.item_net(zone, table, what)
        layers = zone_copper_layers(zone, stack)
        outlines = []
        for polygon in sexpr.children(zone, "polygon"):
            points = sexpr.child(polygon, "pts")
            if points is None or len(points) < 4:
                raise board_geometry.Unreadable(f"{what} of {net or NO_NET} has an outline of fewer than three corners")
            outlines.append([board_geometry.xy(corner, what) for corner in points[1:]])
        stored: Dict[str, List[board_geometry.Polygon]] = {}
        for fill in sexpr.children(zone, "filled_polygon"):
            layer, points = sexpr.child(fill, "layer"), sexpr.child(fill, "pts")
            if layer is None or len(layer) < 2 or points is None or len(points) < 4:
                raise board_geometry.Unreadable(f"a fill of the zone of {net or NO_NET} has no layer or no corners where KiCad writes them")
            if any(sexpr.head(corner) != "xy" for corner in points[1:]):
                raise board_geometry.Unreadable(f"a fill of the zone of {net or NO_NET} is not a run of (xy ...) corners")
            stored.setdefault(str(layer[1]), []).append([board_geometry.xy(corner, what) for corner in points[1:]])
        for layer in layers:
            polygons = stored.get(layer) or outlines
            if polygons:
                found.append(LayerItem("zone", net, [layer], [layer], polygons, f"Zone [{net or NO_NET}] on {layer}"))
    return found


def tie_net(footprint: list, table: Dict[str, str], mains: Set[str]) -> str:
    """The Mains-class net a net-tie footprint's copper graphic is the copper of, '' where it is the copper of none.

    A net tie joins the nets of the pads its net_tie_pad_groups name, and the
    netless graphic it draws is the copper that joins them. It is Mains-class
    copper when any pad it ties is on a Mains-class net, named by the first such
    net in name order. A group that is no string of pad numbers is the net-tie
    rule's to fail, and ties no pad here.
    """
    groups = sexpr.child(footprint, "net_tie_pad_groups")
    if groups is None:
        return ""
    numbers = {number.strip() for group in groups[1:] if not isinstance(group, list) for number in str(group).split(",")}
    tied = {board_geometry.item_net(node, table, f"a pad of the net tie {board_geometry.reference(footprint) or '?'}")
            for node in sexpr.children(footprint, "pad") if len(node) > 1 and str(node[1]) in numbers}
    return min(tied & mains, default="")


def layer_items(tree: list, stack: Sequence[str], holes: Sequence[str],
                mains: Set[str] = frozenset()) -> Tuple[List[LayerItem], Dict[str, str]]:
    """Every piece of copper of a layout as the cross-layer rule holds it, and the copper it cannot measure by name.

    Tracks, arcs, vias, the pads of every part but the mounting holes, pours
    and the graphics drawn on a copper layer, a net tie's graphic being the
    copper of the Mains-class net its pads tie where they tie one (`mains`
    being the layout's Mains-class nets). The text drawn on a copper layer is
    copper the layout file does not size, and is returned by name.
    """
    table = board_geometry.net_table(tree)
    found: List[LayerItem] = []
    marked: List[Tuple[LayerItem, board_geometry.Pad]] = []
    unmeasured: Dict[str, str] = {}
    for copper in Layout(tree).copper:
        if copper.layer in stack:
            word = "Track" if copper.kind() == "track" else "Arc"
            found.append(LayerItem(copper.kind(), copper.net, [copper.layer], [copper.layer],
                                   board_geometry.swept(copper.points(), copper.width), f"{word} [{copper.net or NO_NET}] on {copper.layer}"))
    for via in board_vias(tree, stack):
        found.append(LayerItem("via", via.net, via.layers, via.layers, [board_geometry.disc(via.centre, via.size / 2)],
                               f"Via [{via.net or NO_NET}] on {via.layers[0]} - {via.layers[-1]}"))
    held = set(holes)
    for footprint in sexpr.children(tree, "footprint"):
        name = board_geometry.reference(footprint) or "?"
        at = board_geometry.placement(footprint, f"the footprint {name}")
        tied = tie_net(footprint, table, mains)
        if name not in held:
            for node, pad in zip(sexpr.children(footprint, "pad"), board_geometry.footprint_pads(footprint, table)):
                stored = [layer for layer in stack if pad.on(layer)]
                if not stored:
                    continue
                kind = str(node[2]) if len(node) > 2 else ""
                through = kind == "thru_hole"
                word = "PTH" if through else "NPTH" if kind == "np_thru_hole" else "SMD"
                custom = pad.shape == "custom" or "layer by layer" in pad.unsized
                found.append(LayerItem(
                    "pad", pad.net, stored, stack if through else stored, [pad.outline()],
                    f"{word} pad {pad.number} [{pad.net or NO_NET}] of {name}",
                    f"its copper is {pad.unsized or 'not sized'}, which the layout file does not give" if custom else ""))
                if through and pad.removes_unused:
                    marked.append((found[-1], pad))
        for node in footprint[1:]:
            if not isinstance(node, list) or not sexpr.head(node).startswith("fp_"):
                continue
            layer = sexpr.child(node, "layer")
            if layer is None or len(layer) < 2 or str(layer[1]) not in stack:
                continue
            if sexpr.head(node)[3:] in COPPER_GRAPHICS:
                polygons, margin = graphic_polygons(node, lambda point, at=at: board_geometry.placed(point, at), f"the footprint {name}")
                found.append(LayerItem("graphic", tied, [str(layer[1])], [str(layer[1])], polygons, f"Graphic on {layer[1]} of {name}",
                                       margin=margin))
            elif sexpr.head(node) in COPPER_TEXTS:
                unmeasured[f"text on {layer[1]} of {name}"] = "text on a copper layer has copper the layout file does not size"
            elif sexpr.head(node) == "fp_curve":
                unmeasured[f"curve on {layer[1]} of {name}"] = COPPER_CURVE
        for node in sexpr.children(footprint, "property"):
            layer = sexpr.child(node, "layer")
            if layer is not None and len(layer) > 1 and str(layer[1]) in stack and sexpr.child(node, "hide") is None:
                unmeasured[f"property {node[1] if len(node) > 1 else '?'} on {layer[1]} of {name}"] = (
                    "text on a copper layer has copper the layout file does not size")
    for node in tree[1:]:
        if not isinstance(node, list) or not sexpr.head(node).startswith("gr_"):
            continue
        layer = sexpr.child(node, "layer")
        if layer is None or len(layer) < 2 or str(layer[1]) not in stack:
            continue
        if sexpr.head(node)[3:] in COPPER_GRAPHICS:
            polygons, margin = graphic_polygons(node, lambda point: point, "the layout")
            found.append(LayerItem("graphic", "", [str(layer[1])], [str(layer[1])], polygons, f"Graphic on {layer[1]}", margin=margin))
        elif sexpr.head(node) in COPPER_TEXTS:
            unmeasured[f"text on {layer[1]}"] = "text on a copper layer has copper the layout file does not size"
        elif sexpr.head(node) == "gr_curve":
            unmeasured[f"curve on {layer[1]}"] = COPPER_CURVE
    found += pour_items(tree, stack)
    for item, pad in marked:
        item.reach = connected_layers(item, pad, found, stack)
    return found, unmeasured


#: How near a track, a via or a pour of a pad's net must stand to the pad's copper on a layer to be connected to it there, in mm.
CONNECTED_MM = 1e-3


def connected_layers(item: LayerItem, pad: board_geometry.Pad, items: Sequence[LayerItem], stack: Sequence[str]) -> Tuple[str, ...]:
    """The copper layers a through-hole pad marked to remove its unused layers keeps its copper on, in stack order.

    The maker removes the pad's copper on each layer where nothing connects to
    it: no track, via or pour of the pad's net touches it there. The outer
    layers are kept whether or not anything connects there when the pad is also
    marked to keep its end layers.
    """
    kept = []
    for layer in stack:
        if pad.keeps_ends and layer in (stack[0], stack[-1]):
            kept.append(layer)
            continue
        for other in items:
            if (other is item or not pad.net or other.net != pad.net or other.kind not in ("track", "arc", "via", "zone")
                    or layer not in other.reach or board_geometry.apart(item.shape, other.shape, CONNECTED_MM)):
                continue
            if board_geometry.shape_distance(item.shape, other.shape, CONNECTED_MM) <= CONNECTED_MM:
                kept.append(layer)
                break
    return tuple(kept)


def layer_separation(tree: list, mains: Set[str], clearance: float, creepage: float) -> LayerResult:
    """Every pair of a Mains-class item and a low-voltage item on layers KiCad does not compare, and every inner-layer item near a slot, held too close.

    A Mains-class item is copper of a net in `mains`; a low-voltage item is
    every other copper, a net of its own or none. A pair is judged here when
    the layers KiCad compares them on, their `stored` layers, share none, since
    KiCad's own rule reports a pair that shares one. Seen from above the
    straight distance between the two is held to `clearance`, the shortest way
    between them that does not cross a barrier slot to `creepage`, and the two
    overlapping, which is a distance of nothing, fails as an overlap whatever the
    figures are. Inner-layer copper of any net stands SLOT_WALL_MM from every slot's wall.
    """
    stack = copper_layers(tree)
    items, texts = layer_items(tree, stack, copperless_holes(tree), mains)
    result = LayerResult()
    result.unmeasured.update(texts)
    slots = board_geometry.barrier_slots(tree)
    ways = board_geometry.Detours(slots)
    reach = max(clearance, creepage)
    cells: Dict[Tuple[int, int], List[int]] = {}
    low = [item for item in items if item.net not in mains]
    for index, item in enumerate(low):
        left, top, right, bottom = item.shape.bounds
        for column in range(math.floor(left / FIND_CELL_MM), math.floor(right / FIND_CELL_MM) + 1):
            for row in range(math.floor(top / FIND_CELL_MM), math.floor(bottom / FIND_CELL_MM) + 1):
                cells.setdefault((column, row), []).append(index)
    for item in (item for item in items if item.net in mains):
        left, top, right, bottom = item.shape.bounds
        near: Set[int] = set()
        for column in range(math.floor((left - reach) / FIND_CELL_MM), math.floor((right + reach) / FIND_CELL_MM) + 1):
            for row in range(math.floor((top - reach) / FIND_CELL_MM), math.floor((bottom + reach) / FIND_CELL_MM) + 1):
                near.update(cells.get((column, row), ()))
        for index in sorted(near):
            other = low[index]
            if set(item.stored) & set(other.stored) or board_geometry.apart(item.shape, other.shape, reach):
                continue
            if item.unmeasured or other.unmeasured:
                for held in (item, other):
                    if held.unmeasured:
                        result.unmeasured[held.name] = held.unmeasured
                continue
            distance = board_geometry.shape_distance(item.shape, other.shape, reach)
            if distance >= reach - ROUNDING:
                continue
            if distance <= OVERLAP_MM:
                result.findings.append(LayerFinding("overlap", item, other, 0.0, clearance))
            elif distance < clearance - ROUNDING:
                result.findings.append(LayerFinding("clearance", item, other, distance, clearance))
            if distance < creepage - ROUNDING:
                length, rounds = board_geometry.route_length(item.shape, other.shape, ways, creepage, distance)
                if length < creepage - ROUNDING:
                    result.findings.append(LayerFinding("creepage", item, other, length, creepage, rounds))
    inner = [item for item in items if any(layer not in (stack[0], stack[-1]) for layer in item.reach)]
    for slot in slots:
        wall = board_geometry.Shape([slot.points])
        for item in inner:
            if board_geometry.apart(item.shape, wall, SLOT_WALL_MM):
                continue
            if item.unmeasured:
                result.unmeasured[item.name] = item.unmeasured
                continue
            distance = board_geometry.shape_distance(item.shape, wall, SLOT_WALL_MM)
            if distance < SLOT_WALL_MM - ROUNDING:
                result.findings.append(LayerFinding("pull-back", None, item, distance, SLOT_WALL_MM, slot=slot.label()))
    return result


def layer_shortfall(found: LayerFinding) -> Shortfall:
    """A finding of a pair as the layout rule check would have reported it, in its wording, for the signed exceptions to judge."""
    kind = "creepage" if found.test == "creepage" else "clearance"
    entry = {"type": kind,
             "description": f"{kind.capitalize()} violation (rule '{LAYER_SHORTFALL_RULE}' {kind} {found.figure:g} mm; "
                            f"actual {found.measured:.4f} mm)",
             "items": [{"description": item.name, "pos": {"x": item.centre()[0], "y": item.centre()[1]}}
                       for item in (found.mains, found.other)]}
    found.shortfall = Shortfall(entry, "mains_to_low_voltage", found.figure, entry["items"])
    return found.shortfall


def layer_violations(design: Design, findings: Sequence[LayerFinding], unmeasured: Dict[str, str], stack: Sequence[str]) -> List[Violation]:
    """The violations of the findings no exception judged, one for each test and kind of copper pair, at the nearest, and one for each copper not measured."""
    nearest: Dict[tuple, LayerFinding] = {}
    counts: Dict[tuple, int] = {}
    for found in findings:
        key = found.key(stack)
        counts[key] = counts.get(key, 0) + 1
        if key not in nearest or found.measured < nearest[key].measured:
            nearest[key] = found
    violations = []
    for key, found in sorted(nearest.items(), key=lambda entry: (entry[1].test, entry[1].other.name, entry[1].measured)):
        more = f"; {counts[key] - 1} more pair{'s' if counts[key] > 2 else ''} of the same kinds are no nearer" if counts[key] > 1 else ""
        other = f"{found.other.name} (copper on {found.other.on(stack)})"
        if found.mains is None:
            violations.append(Violation(
                design.project, LAYER_RULE, f"{design.layout} {found.other.name}; pull-back from {found.slot}",
                f"pull-back: {other} stands {found.measured:.3f} mm in plan view from the wall of {found.slot}, inside the "
                f"{found.figure:g} mm that inner-layer copper of any net keeps off the wall of a barrier slot{more}; move the "
                "copper back, or cut the pour back, from the slot"))
            continue
        mains = f"{found.mains.name} (Mains-class, copper on {found.mains.on(stack)})"
        if found.test == "overlap":
            what = f"overlap: {mains} and {other} overlap in plan view on different layers, which no figure excuses"
        elif found.test == "clearance":
            what = (f"clearance: {mains} and {other} stand {found.measured:.3f} mm apart in plan view, under the signed "
                    f"mains_to_low_voltage clearance of {found.figure:g} mm")
        else:
            round_ = f", round {found.rounds} slot{'s' if found.rounds > 1 else ''}" if found.rounds else ""
            what = (f"creepage: the shortest path in plan view between {mains} and {other} that crosses no barrier slot is "
                    f"{found.measured:.3f} mm{round_}, under the signed mains_to_low_voltage creepage of {found.figure:g} mm")
        violations.append(Violation(
            design.project, LAYER_RULE, f"{design.layout} {found.mains.name} and {found.other.name}; {found.test}",
            f"{what}{more}; KiCad's own check compares copper on one layer only, so move the items apart in plan view, or the "
            "owner accepts a smaller distance for the pair"))
    for name, why in sorted(unmeasured.items()):
        violations.append(Violation(
            design.project, LAYER_RULE, f"{design.layout} {name}",
            f"{name} cannot be held to the Mains-class copper it may stand near on another layer: {why}; draw it as copper the "
            "layout file sizes, or take it off the copper layers"))
    return violations


#: What a Mains pad whose gap to a Mains neighbour of its own part cannot be measured is reported under.
PAD_PAIR_RULE = "mains_pad_pair"
#: The least share of its outline a Mains-class zone's fill may cover on a layer, and what a zone short of it is reported under.
#: A sound pour on the main board fills 0.992 or more; the proof design's two pours with relief cut-outs fill 0.939 and
#: 0.946; a pour a clearance has trimmed filled 0.09 to 0.49. 0.90 separates the two with room on both sides and
#: fails no sound design.
MINIMUM_ZONE_FILL = 0.90
ZONE_FILL_RULE = "mains_zone_fill"


def kicad_pad_name(node: list, pad: board_geometry.Pad, layer: str) -> str:
    """A pad as KiCad's report words it: a through-hole pad as "PTH pad 2 [/net] of J1", a surface-mount one as "Pad 2 [/net] of T1 on F.Cu"."""
    kind = str(node[2]) if len(node) > 2 else ""
    base = f"pad {pad.number} [{pad.net or NO_NET}] of {pad.reference}"
    if kind == "thru_hole":
        return f"PTH {base}"
    if kind == "np_thru_hole":
        return f"NPTH {base}"
    return f"Pad {pad.number} [{pad.net or NO_NET}] of {pad.reference} on {layer}"


def same_part_pad_pairs(design: Design, tree: list, mains: Set[str], signed: Signed) -> Tuple[List[dict], List[Violation]]:
    """Every pair of pads of one footprint on two different Mains-class nets that stand nearer than the signed pad-to-pad clearance, as KiCad's report would list it.

    The edge-to-edge gap of each pair is measured here, from the pads' own
    copper (circle, oval, rectangle and rounded rectangle, turned as placed), on
    the copper layers the two share. A pair nearer than the signed
    terminal_clearance_mm, or than the larger of the mains_to_low_voltage and
    mains_to_mains clearances where its two nets are a pair held at reinforced,
    is returned as a clearance entry of KiCad's wording, naming the rule KiCad
    holds that pair to, so the exception judgement reads it as it reads KiCad's
    own line for the same pair. The second result holds a violation for each Mains-class
    pad that has a Mains-class neighbour on another net in its footprint and whose copper the
    layout file does not size, since its gap cannot be measured.
    """
    held = signed.mains_to_mains
    stack = copper_layers(tree)
    table = board_geometry.net_table(tree)
    reinforced = [(index + 1, set(pair)) for index, pair in enumerate(held["held_at_reinforced"])]
    entries: List[dict] = []
    problems: List[Violation] = []
    unsized: Dict[str, str] = {}
    for footprint in sexpr.children(tree, "footprint"):
        nodes = sexpr.children(footprint, "pad")
        live = [(node, pad) for node, pad in zip(nodes, board_geometry.footprint_pads(footprint, table)) if pad.net in mains]
        shapes: Dict[int, board_geometry.Shape] = {}
        for position, (node_a, one) in enumerate(live):
            for node_b, other in live[position + 1:]:
                if one.net == other.net:
                    continue
                shared = [layer for layer in stack if one.on(layer) and other.on(layer)]
                if not shared:
                    continue
                if one.unsized or other.unsized:
                    for node, pad in ((node_a, one), (node_b, other)):
                        if pad.unsized:
                            unsized[kicad_pad_name(node, pad, shared[0])] = (
                                f"its copper is {pad.unsized}, which the layout file does not give")
                    continue
                rule, figure = TERMINAL_RULE, held["terminal_clearance_mm"]
                for index, nets in reinforced:
                    if nets == {one.net, other.net}:
                        rule, figure = f"{REINFORCED_RULE} {index}", max(signed[0], held["clearance_mm"])
                for pad in (one, other):
                    shapes.setdefault(id(pad), board_geometry.Shape([pad.outline(64)]))
                first, second = shapes[id(one)], shapes[id(other)]
                if board_geometry.apart(first, second, figure):
                    continue
                gap = board_geometry.shape_distance(first, second, figure)
                if gap >= figure - ROUNDING:
                    continue
                entries.append({
                    "type": "clearance", "severity": "error",
                    "description": f"Clearance violation (rule '{rule}' clearance {figure:.4f} mm; actual {gap:.4f} mm)",
                    "items": [{"description": kicad_pad_name(node, pad, shared[0]), "pos": {"x": pad.centre[0], "y": pad.centre[1]}}
                              for node, pad in ((node_a, one), (node_b, other))]})
    for name, why in sorted(unsized.items()):
        problems.append(Violation(design.project, PAD_PAIR_RULE, f"{design.layout} {name}",
                                  f"{name} stands on a Mains-class net beside a Mains-class pad of another net in its own part, and "
                                  f"{why}, so the gap between them cannot be measured; draw its copper as a circle, oval, rectangle or "
                                  "rounded rectangle"))
    return entries, problems


def pad_pair_key(entry: dict) -> Optional[Tuple[str, Tuple[str, str]]]:
    """The footprint and the two pad names of a clearance line between two pads of one footprint, or None where it is of anything else."""
    items = entry.get("items") or []
    if entry.get("type") != "clearance" or len(items) != 2:
        return None
    found = [REPORTED_PAD.search(item.get("description", "")) for item in items]
    if any(pad is None for pad in found) or found[0].group(2) != found[1].group(2):
        return None
    return found[0].group(2), tuple(sorted(pad.group(1) or "" for pad in found))


def with_measured_pad_pairs(reported: Sequence[dict], measured: Sequence[dict]) -> List[dict]:
    """KiCad's lines less those for a pair of pads the check measured itself, and the check's own lines in their place.

    A pair is the same finding whichever of the two found it, so it is
    reported once, in the check's measure, and what KiCad's list holds or
    cuts changes nothing about it.
    """
    pairs = {pad_pair_key(entry) for entry in measured}
    return [entry for entry in reported if pad_pair_key(entry) not in pairs] + list(measured)


#: What a Mains-class item whose copper cannot be measured from the layout file is reported under.
ITEM_PAIR_RULE = "mains_item_pair"
#: What a run is reported under when KiCad's creepage report leaves out a net pair the check's own measure found short.
CREEPAGE_OMITTED_RULE = "creepage_result_incomplete"


class MeasuredPair:
    """One pair of Mains-class copper on different nets and on one layer, standing under the figure it is held to.

    `test` is "clearance" for a pair of pads of two parts held to the signed
    terminal clearance, and "creepage" for any other pair, held to the signed
    creepage as the route round the barrier slots measures it. `gap` is that
    distance, `figure` the figure the rule KiCad holds the pair to gives, and
    `rule` its name.
    """

    def __init__(self, test: str, one: "LayerItem", two: "LayerItem", layer: str, gap: float, figure: float, rule: str, rounds: int = 0):
        self.test, self.one, self.two, self.layer = test, one, two, layer
        self.gap, self.figure, self.rule, self.rounds = gap, figure, rule, rounds

    def entry(self) -> dict:
        """The pair as KiCad's report words a clearance or creepage violation, so the exception judgement reads it as it reads KiCad's own."""
        round_ = f", round {self.rounds} slot{'s' if self.rounds > 1 else ''}" if self.rounds else ""
        return {"type": self.test, "severity": "error",
                "description": f"{self.test.capitalize()} violation (rule '{self.rule}' {self.test} {self.figure:.4f} mm; "
                               f"actual {self.gap:.4f} mm{round_})",
                "items": [{"description": kicad_item_name(item, self.layer), "pos": {"x": item.centre()[0], "y": item.centre()[1]}}
                          for item in (self.one, self.two)]}

    def nets(self) -> frozenset:
        return frozenset((self.one.net, self.two.net))


def kicad_item_name(item: "LayerItem", layer: str) -> str:
    """A piece of copper as KiCad's report words it: a surface-mount pad as "Pad 2 [/net] of T1 on F.Cu", any other item as its own name."""
    if item.name.startswith("SMD pad"):
        return f"Pad{item.name[len('SMD pad'):]} on {layer}"
    return item.name


def reported_item_key(description: str) -> tuple:
    """What names a piece of copper in a line of KiCad's report: a pad by its part and name, any other item by its words up to a comma or position."""
    pad = REPORTED_PAD.search(description)
    if pad is not None:
        return ("pad", pad.group(2), pad.group(1) or "")
    return ("item", re.split(r"\s*(?:,|@)", description, maxsplit=1)[0].strip())


def pair_key(entry: dict) -> Optional[tuple]:
    """The kind and the two pieces of copper of a clearance or creepage line of two items, or None where it is of anything else."""
    items = entry.get("items") or []
    if entry.get("type") not in ("clearance", "creepage") or len(items) != 2:
        return None
    return (entry["type"], frozenset(reported_item_key(item.get("description", "")) for item in items))


def mains_item_pairs(design: Design, tree: list, mains: Set[str], entry_nets: Set[str], signed: Signed) -> Tuple[List[MeasuredPair], List[Violation]]:
    """Every pair of Mains-class copper on two nets and one layer that stands under its signed figure, measured here, and the copper that cannot be measured.

    The pieces are the pads, tracks, arcs, vias and pours of the layout as the
    cross-layer rule holds them, a pour as the fill the layout stores; the
    copper a net tie draws is left out, being the copper of every net it ties
    and no conductor of a net of its own. Two of
    them are a pair when they stand on different Mains-class nets and have
    copper on a layer in common. A pair of pads of two parts is held to the
    signed terminal clearance in a straight line, as KiCad's terminal rule
    holds it; the pads of one part are the same-part measure's. Every other pair
    is held to the signed creepage as the shortest way between the two that
    crosses no barrier slot, as KiCad's creepage rule holds it, the creepage
    ahead of the fuse where a net is in the Mains_Entry class (`entry_nets`),
    and the larger reinforced figures for a net pair held at reinforced. A pair
    at or above its figure is not returned. The second result holds a violation
    for each piece of Mains-class copper whose size the layout file does not
    give and that stands within a figure of Mains-class copper of another net.
    """
    held = signed.mains_to_mains
    stack = copper_layers(tree)
    items, _ = layer_items(tree, stack, copperless_holes(tree), mains)
    live = [item for item in items if item.net in mains and item.kind != "graphic"]
    reinforced = [(index + 1, set(pair)) for index, pair in enumerate(held["held_at_reinforced"])]
    reach = max(held["creepage_mm"], held["creepage_ahead_of_fuse_mm"], held["terminal_clearance_mm"], signed[1], signed[0])
    ways = board_geometry.Detours(board_geometry.barrier_slots(tree))
    cells: Dict[Tuple[int, int], List[int]] = {}
    for index, item in enumerate(live):
        left, top, right, bottom = item.shape.bounds
        for column in range(math.floor(left / FIND_CELL_MM), math.floor(right / FIND_CELL_MM) + 1):
            for row in range(math.floor(top / FIND_CELL_MM), math.floor(bottom / FIND_CELL_MM) + 1):
                cells.setdefault((column, row), []).append(index)
    found: List[MeasuredPair] = []
    unmeasured: Dict[str, str] = {}
    for index, item in enumerate(live):
        left, top, right, bottom = item.shape.bounds
        near: Set[int] = set()
        for column in range(math.floor((left - reach) / FIND_CELL_MM), math.floor((right + reach) / FIND_CELL_MM) + 1):
            for row in range(math.floor((top - reach) / FIND_CELL_MM), math.floor((bottom + reach) / FIND_CELL_MM) + 1):
                near.update(cells.get((column, row), ()))
        for position in sorted(near):
            other = live[position]
            if position <= index or other.net == item.net:
                continue
            shared = [layer for layer in stack if layer in item.reach and layer in other.reach]
            if not shared or board_geometry.apart(item.shape, other.shape, reach):
                continue
            if item.unmeasured or other.unmeasured:
                for piece in (item, other):
                    if piece.unmeasured:
                        unmeasured[piece.name] = piece.unmeasured
                continue
            nets = {item.net, other.net}
            gap = board_geometry.shape_distance(item.shape, other.shape, reach)
            pads = item.kind == "pad" and other.kind == "pad"
            parts = {REPORTED_PAD.search(piece.name).group(2) for piece in (item, other) if REPORTED_PAD.search(piece.name)}
            if pads and len(parts) == 2:
                rule, figure = TERMINAL_RULE, held["terminal_clearance_mm"]
                for number, pair in reinforced:
                    if pair == nets:
                        rule, figure = f"{REINFORCED_RULE} {number}", max(signed[0], held["clearance_mm"])
                if gap < figure - ROUNDING:
                    found.append(MeasuredPair("clearance", item, other, shared[0], gap, figure, rule))
                continue
            if pads:
                continue
            rule, figure = MAINS_TO_MAINS_RULE, held["creepage_mm"]
            if nets & entry_nets:
                rule, figure = AHEAD_OF_FUSE_RULE, held["creepage_ahead_of_fuse_mm"]
            for number, pair in reinforced:
                if pair == nets:
                    rule, figure = f"{REINFORCED_RULE} {number}", max(signed[1], held["creepage_mm"])
            if gap >= figure - ROUNDING:
                continue
            length, rounds = board_geometry.route_length(item.shape, other.shape, ways, figure, gap)
            if length < figure - ROUNDING:
                found.append(MeasuredPair("creepage", item, other, shared[0], length, figure, rule, rounds))
    found.sort(key=lambda pair: (pair.test, pair.gap, pair.one.name, pair.two.name))
    problems = [Violation(design.project, ITEM_PAIR_RULE, f"{design.layout} {name}",
                          f"{name} stands on a Mains-class net beside Mains-class copper of another net, and {why}, so the "
                          "gap between them cannot be measured; draw it as copper the layout file sizes")
                for name, why in sorted(unmeasured.items())]
    return found, problems


def with_measured_item_pairs(reported: Sequence[dict], measured: Sequence[MeasuredPair]) -> List[dict]:
    """KiCad's lines, and after them the lines of the measured pairs KiCad's report does not name.

    A pair KiCad names is the same finding whichever of the two found it, so
    it is reported once, as KiCad words it, and its length stays KiCad's. Each
    KiCad line stands for the nearest measured pair of the same kind between
    the same two pieces of copper, since KiCad names one path where several
    pieces share a name; every other measured pair is a line of its own.
    """
    named: Dict[tuple, int] = {}
    for entry in reported:
        key = pair_key(entry)
        if key is not None:
            named[key] = named.get(key, 0) + 1
    extra = []
    for pair in sorted(measured, key=lambda found: found.gap):
        line = pair.entry()
        key = pair_key(line)
        if named.get(key):
            named[key] -= 1
            continue
        extra.append(line)
    return list(reported) + extra


def signed_net_pair_creepage(signed: Signed, nets: frozenset, today: datetime.date) -> Optional[float]:
    """The creepage distance a signed net-pair entry of the record accepts between two nets, or None where none covers both.

    An entry covers the pair when it is a mains_to_mains creepage entry of the net-pair form, is signed as
    `entry_unsigned` reads it, holds a working voltage and distance the record's band rows allow, and lists one
    net in each of its two lists (both in the first where the second is omitted). Where several cover it the
    largest distance is returned, the strictest.
    """
    if len(nets) != 2:
        return None
    one, other = sorted(nets)
    record_day = iso_date(signed.basis.get("accepted_on"))
    found = []
    for entry in signed.exceptions:
        if not isinstance(entry, dict) or NET_PAIR_FORM_KEY not in entry:
            continue
        if entry.get("pair") != "mains_to_mains" or entry.get("constraint") != "creepage":
            continue
        try:
            if entry_unsigned(entry, record_day, today) is not None or net_pair_entry_problem(entry, signed.basis) is not None:
                continue
            accepted = float(entry["accepted_mm"])
        except (KeyError, TypeError, ValueError):
            continue
        first = set(entry["nets_a"])
        second = set(entry.get("nets_b") or first)
        if (one in first and other in second) or (other in first and one in second):
            found.append(accepted)
    return max(found) if found else None


def omitted_creepage(design: Design, creepage: Sequence[dict], measured: Sequence[MeasuredPair], names: Set[str],
                     signed: Optional[Signed] = None, today: Optional[datetime.date] = None) -> List[Violation]:
    """A violation for each net pair the check's own measure found under its creepage that KiCad's creepage report does not name.

    KiCad names one creepage path for each pair of nets, so a net pair the
    measure found short and the report holds no line for is a pair KiCad's
    search lost, and the report is not complete. A pair whose route is within `OMISSION_TOLERANCE_MM` of the figure is left to KiCad's own
    polygon approximation and does not fail. A pair a signed net-pair creepage
    entry of `signed` covers, whose measured gap is at or above the distance
    that entry accepts, does not fail either: the record holds it. A pair
    under that distance, or no entry covers, fails. Only the omission fails:
    the length of a pair KiCad does name stays KiCad's.
    """
    day = today if today is not None else datetime.date.today()
    named = set()
    for entry in creepage:
        if entry.get("type") != "creepage" or len(entry.get("items") or []) != 2:
            continue
        nets = Shortfall(entry, "", 0.0, entry["items"]).nets(names)
        if nets is not None:
            named.add(frozenset(nets))
    failed: Dict[frozenset, MeasuredPair] = {}

    def held_by_signed_entry(pair: MeasuredPair) -> bool:
        accepted = signed_net_pair_creepage(signed, pair.nets(), day) if signed is not None else None
        return accepted is not None and pair.gap >= accepted - ROUNDING

    for pair in measured:
        if pair.test == "creepage" and pair.gap < pair.figure - OMISSION_TOLERANCE_MM and pair.nets() not in named and not held_by_signed_entry(pair) and (pair.nets() not in failed or pair.gap < failed[pair.nets()].gap):
            failed[pair.nets()] = pair
    return [Violation(design.project, CREEPAGE_OMITTED_RULE, f"{design.layout} {kicad_item_name(pair.one, pair.layer)}; "
                                                              f"{kicad_item_name(pair.two, pair.layer)}",
                      f"KiCad's creepage result is incomplete: its report names no creepage between the nets {' and '.join(sorted(nets))}, "
                      f"where the check's own measure finds {kicad_item_name(pair.one, pair.layer)} and {kicad_item_name(pair.two, pair.layer)} "
                      f"{pair.gap:.3f} mm apart on {pair.layer}, under the {pair.figure:g} mm signed creepage; the run cannot be passed on a "
                      "report that leaves a short net pair out, so run the check again")
            for nets, pair in sorted(failed.items(), key=lambda entry: sorted(entry[0]))]


def item_pair_pass(design: Design, tree: list, classes: Dict[str, Set[str]], signed: Signed, reported: Sequence[dict],
                   creepage: Optional[Sequence[dict]]) -> Tuple[List[dict], List[Violation]]:
    """KiCad's lines with the lines of the pairs of Mains-class copper the check measured and KiCad did not name, and what stops the measure.

    `classes` is the layout's resolved net classes, `creepage` the creepage
    lines of a creepage pass that ran, or None where none ran. Where one ran,
    a net pair the measure found under its creepage that those lines leave out
    is a violation: KiCad's creepage result is incomplete.
    """
    measured, problems = mains_item_pairs(design, tree, classes["Mains"], classes["Mains_Entry"], signed)
    if creepage is not None:
        problems = problems + omitted_creepage(design, creepage, measured, layout_nets(tree), signed)
    return with_measured_item_pairs(reported, measured), problems


def zone_outline_area(zone: list, what: str) -> float:
    """The area of a zone's outline in mm2: its polygons, arcs sampled, one lying inside another taken as a hole of it."""
    rings: List[List[board_geometry.Point]] = []
    for polygon in sexpr.children(zone, "polygon"):
        points = sexpr.child(polygon, "pts")
        if points is None:
            raise board_geometry.Unreadable(f"{what} has an outline with no corners")
        ring: List[board_geometry.Point] = []
        for corner in points[1:]:
            if sexpr.head(corner) == "arc":
                ring += board_geometry.arc_points(*(board_geometry.xy(sexpr.child(corner, key), what) for key in ("start", "mid", "end")))
            else:
                ring.append(board_geometry.xy(corner, what))
        if len(ring) < 3:
            raise board_geometry.Unreadable(f"{what} has an outline of fewer than three corners")
        rings.append(ring)
    if not rings:
        raise board_geometry.Unreadable(f"{what} has no outline")
    total = 0.0
    for ring in rings:
        depth = sum(1 for other in rings if other is not ring and board_geometry.within(ring[0], other))
        total += board_geometry.polygon_area(ring) * (1 if depth % 2 == 0 else -1)
    return total


def mains_zone_fill(design: Design, tree: list, mains: Set[str]) -> List[Violation]:
    """Each Mains-class zone whose fill, as KiCad has just stored it, covers less of its outline than MINIMUM_ZONE_FILL on a layer it is on.

    A rule area is not judged. A zone's layers are judged one by one, the
    outline's area against the area of its filled polygons on that layer (each
    polygon carries its holes joined in by a bridge of no width, so its area
    is the copper's). A clearance that trims a pour to nothing, or to a sliver,
    leaves the nets still looking connected through the pads the pour overlaps;
    this is where that is seen.
    """
    stack = copper_layers(tree)
    table = board_geometry.net_table(tree)
    found = []
    for zone in sexpr.children(tree, "zone"):
        net = board_geometry.item_net(zone, table, "a zone of the layout")
        if sexpr.child(zone, "keepout") is not None or net not in mains:
            continue
        name = sexpr.child(zone, "name")
        label = f"zone {name[1]} [{net}]" if name is not None and len(name) > 1 else f"zone [{net}]"
        what = f"the {label}"
        outline = zone_outline_area(zone, what)
        filled: Dict[str, float] = {}
        for fill in sexpr.children(zone, "filled_polygon"):
            layer, points = sexpr.child(fill, "layer"), sexpr.child(fill, "pts")
            if layer is None or len(layer) < 2 or points is None or len(points) < 4:
                raise board_geometry.Unreadable(f"a fill of the {label} has no layer or no corners where KiCad writes them")
            if any(sexpr.head(corner) != "xy" for corner in points[1:]):
                raise board_geometry.Unreadable(f"a fill of the {label} is not a run of (xy ...) corners")
            filled[str(layer[1])] = filled.get(str(layer[1]), 0.0) + board_geometry.polygon_area(
                [board_geometry.xy(corner, what) for corner in points[1:]])
        for layer in zone_copper_layers(zone, stack):
            share = filled.get(layer, 0.0) / outline if outline > 0 else 0.0
            if share < MINIMUM_ZONE_FILL:
                found.append(Violation(
                    design.project, ZONE_FILL_RULE, f"{design.layout} {label} on {layer}",
                    f"the {label} on Mains-class net {net} fills {share:.3f} of its {outline:.2f} mm2 outline on {layer}, below the "
                    f"{MINIMUM_ZONE_FILL:g} the pour must keep: a clearance or another zone has trimmed it, so the net is joined "
                    "only where its pads and tracks overlap; correct the zone's clearance, outline or priority until it fills"))
    return found


def first_written(*values: Optional[float]) -> float:
    """The first of the values a layout writes, or 0 where it writes none."""
    return next((value for value in values if value is not None), 0.0)


def written_number(node, keyword: str, what: str) -> Optional[float]:
    """The number a node writes under `keyword`, or None where it writes none."""
    found = sexpr.child(node, keyword) if node is not None else None
    return board_geometry.number(found, 1, what) if found is not None else None


def paste_openings(tree: list) -> List[Tuple[board_geometry.Pad, float]]:
    """Every pad that has solder paste, with how far its paste opening reaches beyond its copper on every side, in mm.

    The reach is the paste margin, the pad's own else its footprint's else the
    board's, plus the margin ratio, resolved the same way, times the pad's
    shorter side, as the layout writes them; with neither written it is 0.
    """
    table = board_geometry.net_table(tree)
    setup = sexpr.child(tree, "setup")
    found = []
    for footprint in sexpr.children(tree, "footprint"):
        what = f"a pad of the footprint {board_geometry.reference(footprint) or '?'}"
        for node, pad in zip(sexpr.children(footprint, "pad"), board_geometry.footprint_pads(footprint, table)):
            if "F.Paste" not in pad.layers and "B.Paste" not in pad.layers:
                continue
            margin = first_written(written_number(node, "solder_paste_margin", what),
                                   written_number(footprint, "solder_paste_margin", what),
                                   written_number(setup, "pad_to_paste_clearance", what))
            ratio = first_written(written_number(node, "solder_paste_margin_ratio", what),
                                  written_number(footprint, "solder_paste_margin_ratio", what),
                                  written_number(setup, "pad_to_paste_clearance_ratio", what))
            found.append((pad, margin + ratio * min(pad.size)))
    return found


def paste_over_vias(design: Design, tree: list, allowed: float) -> List[Violation]:
    """Every via whose hole a pad's solder paste opening covers more than `allowed` mm squared of, once for each opening.

    Paste printed over a via's hole runs down it and starves the joint, on
    whichever side the paste is, since the hole goes through. A pad's opening
    is its copper's shape grown (shrunk, where the reach is negative) on every
    side by the reach paste_openings gives, never to a negative size, and
    paste on a pad with no copper counts as it does on any other. The area is
    that of the hole, a circle, inside the opening. A pad with
    paste whose shape is not sized here cannot be measured and fails by name
    wherever the board has a via, rather than being guessed.
    """
    vias = [via for via in board_vias(tree, copper_layers(tree)) if via.drill > 0]
    found = []
    for pad, reach in paste_openings(tree) if vias else []:
        side = " and ".join(layer for layer in ("F.Paste", "B.Paste") if layer in pad.layers)
        where = f"{pad.name()} at ({coordinate(pad.centre[0])}, {coordinate(pad.centre[1])}) mm"
        if pad.unsized:
            found.append(Violation(design.project, "paste_via", f"net {pad.net or '(no net)'}: {where}",
                                   f"whether the {side} opening of {pad.name()} reaches a via's hole cannot be measured: "
                                   f"{pad.unsized}, and the check sizes a paste opening only for a circle, an oval, a "
                                   f"rectangle or a rounded rectangle; give the pad one of those shapes, or take its paste "
                                   f"layer off"))
            continue
        margin = (f"grown by {reach:g} mm on every side" if reach > 0 else
                  f"shrunk by {-reach:g} mm on every side" if reach < 0 else "with no paste margin")
        opening = pad.resized((max(pad.size[0] + 2 * reach, 0.0), max(pad.size[1] + 2 * reach, 0.0)))
        if min(opening.size) <= 0:
            continue
        for via in vias:
            radius = via.drill / 2
            if math.dist(pad.centre, via.centre) > math.hypot(*opening.size) / 2 + radius:
                continue
            covered = (board_geometry.overlap_area(board_geometry.disc(via.centre, radius, 360), opening.outline(64))
                       if opening.distance(via.centre) < radius else 0.0)
            if covered > allowed + AREA:
                found.append(Violation(
                    design.project, "paste_via",
                    f"net {via.net or '(no net)'}: {via.place()}, under the paste of {where}",
                    f"solder paste is printed over the hole of the {via.drill:g} mm {via.place()} of "
                    f"{('net ' + via.net) if via.net else 'no net'}: the {side} opening of {pad.name()} at "
                    f"({coordinate(pad.centre[0])}, {coordinate(pad.centre[1])}) mm, the pad's shape "
                    f"{margin}, covers {covered:.4f} square mm of the hole of {math.pi * radius ** 2:.4f}, where "
                    f"PASTE_OVER_VIA_MM2 allows {allowed:g}; paste in a via's hole runs through it and starves the joint, "
                    f"so move the via out from under the opening, or shrink the pad's paste until it clears the hole, or "
                    f"take the pad's paste layer off"))
    return found


def pour_gap_figure(design: Design, project: dict) -> Tuple[Optional[float], List[Violation]]:
    """The narrowest gap a pour may leave, the board's minimum clearance from its design rules, or why the project states none."""
    value = setting(project, "board", "design_settings", "rules", "min_clearance")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        said = "states none" if value is None else f"states {json.dumps(value)}"
        return None, [Violation(design.project, "pour_gap", f"{design.project} board.design_settings.rules.min_clearance",
                                f"MFG-6 pour gap has no figure: the project's board design rules {said} for min_clearance, "
                                "so the narrowest gap a pour may leave between its fill and copper of its own net cannot "
                                "be measured; set the minimum clearance in Board Setup to the manufacturer's figure")]
    return float(value), []


def track_gap(line: Sequence[board_geometry.Point], radius: float):
    """How far a track's copper, its centre line swept by `radius`, passes from a straight line from a to b."""
    return lambda a, b: max(min(board_geometry.segment_distance(p, q, a, b) for p, q in zip(line, line[1:])) - radius, 0.0)


def via_gap(via: Via):
    """How far a via's copper passes from a straight line from a to b."""
    return lambda a, b: max(board_geometry.distance_to_segment(via.centre, a, b) - via.size / 2, 0.0)


def pour_gaps(design: Design, tree: list, fills, minimum: float) -> List[Violation]:
    """Every gap narrower than `minimum` between a pour's fill and copper of the pour's own net that the fill stops short of.

    KiCad's clearance check compares no copper of one net, so a pour whose
    fill stops a hair short of a track, via or pad of its own net, at the edge
    of a rule area or the board's outline, leaves a slot it never reports,
    which can close or leave a sliver when etched. Copper on the fill's net and
    layer, a via on every layer it joins, is touched by a fill when its centre
    is inside the outline by the even-odd rule or the nearest its copper comes
    to the outline is within TOUCH, and passes; otherwise the nearest it comes,
    its edge to the outline, must be at least `minimum`. A pad whose copper is
    not sized is taken as the box of its full size.
    """
    stack = copper_layers(tree)
    items = []
    for copper in Layout(tree).copper:
        items.append((copper.net, [copper.layer], copper.start, copper.points(), copper.width / 2,
                      track_gap(copper.points(), copper.width / 2),
                      f"{copper.kind()} from ({coordinate(copper.start[0])}, {coordinate(copper.start[1])}) to "
                      f"({coordinate(copper.end[0])}, {coordinate(copper.end[1])}) mm"))
    for via in board_vias(tree, stack):
        items.append((via.net, via.layers, via.centre, [via.centre], via.size / 2, via_gap(via), via.place()))
    for pad in board_geometry.pads(tree):
        if pad.net:
            solid = pad if pad.sized() else pad.resized(pad.size, "rect")
            items.append((pad.net, [layer for layer in stack if pad.on(layer)], pad.centre, solid.outline(), 0.0,
                          solid.distance_to_line,
                          f"{pad.name()} at ({coordinate(pad.centre[0])}, {coordinate(pad.centre[1])}) mm"))
    found = []
    for net, layer, outline in fills:
        edges = list(zip(outline, outline[1:] + outline[:1]))
        reach = [(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])) for a, b in edges]
        xs, ys = [point[0] for point in outline], [point[1] for point in outline]
        island = (f"({coordinate(min(xs))}, {coordinate(min(ys))}) to ({coordinate(max(xs))}, {coordinate(max(ys))}) mm")
        for item_net, layers, centre, line, radius, gap, place in items:
            if item_net != net or layer not in layers:
                continue
            near = (min(x for x, _ in line) - radius - minimum, min(y for _, y in line) - radius - minimum,
                    max(x for x, _ in line) + radius + minimum, max(y for _, y in line) + radius + minimum)
            close = [edge for edge, box in zip(edges, reach)
                     if box[0] <= near[2] and box[2] >= near[0] and box[1] <= near[3] and box[3] >= near[1]]
            if not close or board_geometry.within(centre, outline):
                continue
            narrowest = min(gap(a, b) for a, b in close)
            if TOUCH < narrowest < minimum - ROUNDING:
                found.append(Violation(
                    design.project, "pour_gap", f"net {net}: {place} on {layer}",
                    f"MFG-6 pour gap: the pour of {net} on {layer} (a fill spanning {island}) stops {narrowest:.3f} mm "
                    f"short of {place}, copper of its own net, narrower than the board's {minimum:g} mm minimum clearance; "
                    "KiCad's clearance check compares no copper of one net, so it never reports a gap this narrow, yet it "
                    "can close or leave a sliver when etched; draw the copper into the pour, or move it at least "
                    f"{minimum:g} mm clear of the fill's edge, or let the pour reach it by moving the rule area or the "
                    "outline edge that holds the fill back"))
    return found


# --- Running KiCad ------------------------------------------------------------


def appended_rules(signed: Optional[Tuple[float, float]], nonce: str, net: Optional[str] = None) -> str:
    """The rules added after the design's own on the temporary copy, the signed one after the marker.

    Rules the check writes after the signed one can only tighten it: they hold
    other constraint types, or a clearance no less than the signed figure.

    The marker matches the items of `net`, or every item when no net is given,
    so its absence from KiCad's report shows KiCad did not load the rules file
    at all. It is an assertion, which KiCad evaluates for every matching rule
    rather than letting a later one replace an earlier, so it changes nothing
    any other rule enforces. Matching one net's items keeps its failures few,
    since KiCad reports only REPORT_LIMIT assertion failures and drops the
    rest at random; a marker on every item of a large board would crowd the
    design's own assertion failures out of the report. It is named for this run
    alone, from `nonce`, so no rule a design writes can pass for it and have its
    own findings taken for the check's.
    """
    text = "\n" + marker(nonce, EVERY_ITEM if net is None else f"A.NetName == '{net}'")
    if signed is not None:
        text += (f'(rule "{SIGNED_RULE}"\n\t(condition "{MAINS_CONDITION}")\n'
                 f'\t(constraint clearance (min {signed[0]:g}mm))\n\t(constraint creepage (min {signed[1]:g}mm)))\n')
        text += mains_to_mains_rules(signed)
    return text


#: A creepage constraint in the one form the check recognises: its minimum, maximum or optimum figures in parentheses and nothing else.
CREEPAGE_CONSTRAINT = re.compile(r"\(\s*constraint\s+creepage\s+(?:\(\s*(?:min|max|opt)\s+[^()\s\"]+\s*\)\s*)+\)", re.IGNORECASE)


def _balanced_forms(text: str, start: int = 0, stop: Optional[int] = None) -> Optional[List[Tuple[int, int]]]:
    """The spans of the parenthesised forms written directly between `start` and `stop`, or None where the text is not balanced.

    Quoted strings, with their backslash escapes, and comments from a # to the
    end of the line are skipped, so a bracket inside either counts for nothing.
    """
    stop = len(text) if stop is None else stop
    spans: List[Tuple[int, int]] = []
    depth, begin, index = 0, 0, start
    while index < stop:
        char = text[index]
        if char == '"':
            index += 1
            while index < stop and text[index] != '"':
                index += 2 if text[index] == "\\" else 1
            if index >= stop:
                return None
        elif char == "#":
            while index < stop and text[index] != "\n":
                index += 1
        elif char == "(":
            if depth == 0:
                begin = index
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return None
            if depth == 0:
                spans.append((begin, index + 1))
        index += 1
    return spans if depth == 0 else None


def without_creepage(text: str) -> str:
    """The rules text with every creepage constraint taken out, and every rule left holding no constraint with it.

    KiCad's creepage test is the slowest of its tests on a board with poured
    planes, and a pass of the check that reads no creepage finding gains
    nothing from it. A constraint is taken out only in the form
    (constraint creepage (min <figure>) ...), the form the check writes and
    reads; one in any other form stays, as does text that does not balance, so
    the pass is then slower and never hides a finding. A rule that held no
    constraint before is left as written. Constraints of any other kind, the
    clearance included, and the order of the rules are untouched.
    """
    forms = _balanced_forms(text)
    if forms is None:
        return text
    cuts: List[Tuple[int, int]] = []
    for begin, end in forms:
        if not re.match(r"\(\s*rule\b", text[begin:end], re.IGNORECASE):
            continue
        inside = _balanced_forms(text, begin + 1, end - 1)
        if inside is None:
            continue
        constraints = [span for span in inside if re.match(r"\(\s*constraint\b", text[span[0]:span[1]], re.IGNORECASE)]
        creepage = [span for span in constraints if CREEPAGE_CONSTRAINT.fullmatch(text[span[0]:span[1]])]
        if not creepage:
            continue
        if len(creepage) == len(constraints):
            cuts.append((begin, end + 1 if text[end:end + 1] == "\n" else end))
        else:
            for first, last in creepage:
                while first > begin and text[first - 1] in " \t":
                    first -= 1
                cuts.append((first, last))
    out, position = [], 0
    for first, last in cuts:
        out.append(text[position:first])
        position = last
    out.append(text[position:])
    return "".join(out)


#: A constraint of the creepage kind in any form, however its figures are written.
ANY_CREEPAGE = re.compile(r"\(\s*constraint\s+creepage\b", re.IGNORECASE)
#: A figure of a creepage constraint, in millimetres.
CREEPAGE_FIGURE = re.compile(r"\(\s*(?:min|max|opt)\s+([0-9]*\.?[0-9]+)\s*mm\s*\)", re.IGNORECASE)
RULE_CONDITION = re.compile(r'\(\s*condition\s+"((?:[^"\\]|\\.)*)"', re.IGNORECASE)
NET_NAME_TERM = re.compile(r"""NetName\s*==\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""")


def only_creepage(text: str) -> str:
    """The rules text with every rule that holds a creepage constraint cut down to those constraints, and every other rule taken out.

    It is the inverse of without_creepage: KiCad's creepage test is run on its
    own from it. A constraint of the creepage kind in any form stays, so a form
    without_creepage leaves in the first pass is also judged here; the conditions
    and the order of the rules are untouched, since the last matching rule
    decides. Anything that is not a rule, the version line included, stays.
    Text that does not balance is returned unchanged, so no constraint is ever
    lost from it.
    """
    forms = _balanced_forms(text)
    if forms is None:
        return text
    cuts: List[Tuple[int, int]] = []
    for begin, end in forms:
        if not re.match(r"\(\s*rule\b", text[begin:end], re.IGNORECASE):
            continue
        inside = _balanced_forms(text, begin + 1, end - 1)
        if inside is None:
            continue
        constraints = [span for span in inside if re.match(r"\(\s*constraint\b", text[span[0]:span[1]], re.IGNORECASE)]
        creepage = [span for span in constraints if ANY_CREEPAGE.match(text[span[0]:span[1]])]
        if not creepage:
            cuts.append((begin, end + 1 if text[end:end + 1] == "\n" else end))
            continue
        for first, last in constraints:
            if (first, last) not in creepage:
                while first > begin and text[first - 1] in " \t":
                    first -= 1
                if first > begin and text[first - 1] == "\n" and text[last:last + 1] == "\n":
                    last += 1
                cuts.append((first, last))
    out, position = [], 0
    for first, last in sorted(cuts):
        out.append(text[position:first])
        position = last
    out.append(text[position:])
    return "".join(out)


class CreepageRule:
    """A rule of a rules text that holds a creepage constraint: its condition, its figures in millimetres, and whether they were all read."""

    def __init__(self, condition: str, figures: Sequence[float], readable: bool):
        self.condition, self.figures, self.readable = condition, tuple(figures), readable

    def nets(self) -> Set[str]:
        """The nets the condition names outright."""
        return {first or second for first, second in NET_NAME_TERM.findall(self.condition)}

    def about_mains(self) -> bool:
        """Whether the condition holds one side to a Mains class or to a named net, so a conductor a creepage figure reaches from is known."""
        return "hasNetclass('Mains" in self.condition or bool(self.nets())


def creepage_rules(text: str) -> Optional[List[CreepageRule]]:
    """Every rule of the text holding a creepage constraint, or None where the text does not balance."""
    forms = _balanced_forms(text)
    if forms is None:
        return None
    found = []
    for begin, end in forms:
        if not re.match(r"\(\s*rule\b", text[begin:end], re.IGNORECASE):
            continue
        inside = _balanced_forms(text, begin + 1, end - 1)
        if inside is None:
            return None
        spans = [text[first:last] for first, last in inside if ANY_CREEPAGE.match(text[first:last])]
        if not spans:
            continue
        figures, readable = [], True
        for span in spans:
            read = [float(number) for number in CREEPAGE_FIGURE.findall(span)]
            figures += read
            readable = readable and bool(read) and CREEPAGE_CONSTRAINT.fullmatch(span) is not None
        condition = RULE_CONDITION.search(text[begin:end])
        found.append(CreepageRule(condition.group(1) if condition else "", figures, readable))
    return found


#: How much farther than the creepage limit the guard measures a ground pour from Mains, so it can say how near the pour came.
GUARD_REPORT_MARGIN_MM = 5.0


class PourGuard:
    """What stands between the creepage test and a ground pour left out of it.

    `limit` is the largest creepage figure the rules hold, in mm, or None where
    the rules are not all of a form the guard can read, in which case no pour
    is left out and `why` says so. `removable` holds the indices of the layout's
    zones, in file order, that are ground pours left out of the creepage test:
    those standing at least `limit` from every conductor a creepage rule reaches
    from, and those `judged` here instead. A ground pour standing nearer than
    `limit` to Mains-class copper only is judged by the check's own geometry,
    on the layers it shares with that copper, the shortest way round the barrier
    slots held to `limit`; its shortfalls are `findings`. One standing nearer to
    a conductor of a net a rule names is `kept` in the layout the creepage test
    reads. `nearest` is, for each ground pour, its label, the least straight
    distance found, which is the margin's end where it stands farther, and the
    conductor it is from.
    """

    def __init__(self):
        self.limit: Optional[float] = None
        self.why = ""
        self.removable: List[int] = []
        self.judged: List[Tuple[str, float, str]] = []
        self.findings: List["LayerFinding"] = []
        self.kept: List[Tuple[str, float, str]] = []
        self.nearest: List[Tuple[str, float, str]] = []


def zone_label(zone: list, table: Dict[str, str]) -> str:
    """A zone as a person finds it: its net, its layers and its name or identifier."""
    net = board_geometry.item_net(zone, table, "a zone of the layout")
    layers = sexpr.child(zone, "layers") or sexpr.child(zone, "layer") or []
    name = sexpr.child(zone, "name")
    ident = sexpr.child(zone, "uuid")
    tag = f" {name[1]}" if name is not None and len(name) > 1 else f" {ident[1]}" if ident is not None and len(ident) > 1 else ""
    return f"Zone [{net or NO_NET}] on {', '.join(str(layer) for layer in layers[1:])}{tag}"


def ground_pour_guard(tree: list, rules_text: str, mains: Set[str], grounds: Set[str]) -> PourGuard:
    """Which ground pours of a refilled layout can be left out of the creepage test without hiding a finding.

    The shortest way along a surface between two conductors is never shorter
    than the straight line between them, so a pour standing at least the
    creepage limit in a straight line from every conductor a creepage rule
    reaches from cannot lie on a path shorter than that limit, nor be one end
    of a pair under it. The conductors are the Mains-class copper and the
    nets a creepage rule's condition names. The line is measured here by the
    check's own geometry on every copper layer. A pour nearer than that to
    Mains-class copper alone is no hidden finding either, for a path between
    two conductors that passes along the pour begins with a path from the one
    to the pour, which is judged here, on the layers they share, over the
    shortest way round the barrier slots; layers the two do not share are
    the cross-layer rule's. A creepage rule whose figures
    or condition are not of a form read here, so no conductor it reaches from
    is known, leaves every pour in.
    """
    guard = PourGuard()
    rules = creepage_rules(rules_text)
    if rules is None:
        guard.why = "the rules text does not balance"
        return guard
    unread = [rule for rule in rules if not rule.readable or not rule.about_mains()]
    if unread:
        guard.why = "a creepage rule holds a figure or a condition the guard cannot read, so no conductor it reaches from is known"
        return guard
    figures = [figure for rule in rules for figure in rule.figures]
    if not figures:
        guard.why = "the rules hold no creepage figure"
        return guard
    guard.limit = max(figures)
    named = set().union(set(), *(rule.nets() for rule in rules))
    reached = set(mains) | named
    stack = copper_layers(tree)
    items, _ = layer_items(tree, stack, copperless_holes(tree), mains)
    conductors = [item for item in items if item.net in reached]
    table = board_geometry.net_table(tree)
    heads = [node for node in tree[1:] if isinstance(node, list) and sexpr.head(node) == "net"]
    reach = guard.limit + GUARD_REPORT_MARGIN_MM
    ways = board_geometry.Detours(board_geometry.barrier_slots(tree))
    for index, zone in enumerate(sexpr.children(tree, "zone")):
        net = board_geometry.item_net(zone, table, "a zone of the layout")
        if sexpr.child(zone, "keepout") is not None or net not in grounds or net in reached:
            continue
        label = zone_label(zone, table)
        least, near = reach, ""
        inside: List[Tuple[LayerItem, LayerItem, float]] = []
        for pour in pour_items([tree[0]] + heads + [zone], stack):
            for conductor in conductors:
                if board_geometry.apart(pour.shape, conductor.shape, reach):
                    continue
                distance = board_geometry.shape_distance(pour.shape, conductor.shape, reach)
                if distance < least:
                    least, near = distance, conductor.name
                if distance < guard.limit - ROUNDING:
                    inside.append((pour, conductor, distance))
        guard.nearest.append((label, least, near))
        if not inside:
            guard.removable.append(index)
        elif all(conductor.net in mains for _, conductor, _ in inside):
            guard.removable.append(index)
            guard.judged.append((label, least, near))
            for pour, conductor, distance in inside:
                if not set(pour.stored) & set(conductor.stored):
                    continue
                length, rounds = board_geometry.route_length(conductor.shape, pour.shape, ways, guard.limit, distance)
                if length < guard.limit - ROUNDING:
                    guard.findings.append(LayerFinding("creepage", conductor, pour, length, guard.limit, rounds))
        else:
            guard.kept.append((label, least, near))
    return guard


def without_zones(text: str, indices: Sequence[int], count: int) -> Optional[str]:
    """The layout text with the zones at the given positions, in file order, taken out; None where the text does not hold `count` zones.

    A zone is cut from its opening bracket to its closing one with the line
    that ends it, everything else, the fills of the other zones included, left
    byte for byte as it was.
    """
    forms = _balanced_forms(text)
    if forms is None or len(forms) != 1:
        return None
    begin, end = forms[0]
    inside = _balanced_forms(text, begin + 1, end - 1)
    if inside is None:
        return None
    zones = [span for span in inside if re.match(r"\(\s*zone\b", text[span[0]:span[1]])]
    if len(zones) != count:
        return None
    out, position = [], 0
    for index in sorted(set(indices)):
        first, last = zones[index]
        while first > begin and text[first - 1] in " \t":
            first -= 1
        out.append(text[position:first])
        position = last + 1 if text[last:last + 1] == "\n" else last
    out.append(text[position:])
    return "".join(out)


def creepage_pass(kicad_cli: str, design: Design, copy: str, layout: str, rules_copy: str, rules_text: str, nonce: str,
                  net: Optional[str], refilled: list, mains: Set[str], grounds: Set[str]) -> Tuple[List[dict], List[Violation], PourGuard]:
    """KiCad's creepage test, run on its own over the refilled layout, with the ground pours that cannot matter left out.

    The first pass holds no creepage constraint, since KiCad's creepage search
    does not finish on a board with many pours. This pass hands KiCad only the
    creepage constraints of the same rules text, in the same order and under
    the same rule names, and the layout the first pass saved after it refilled
    its zones, less the ground pours ground_pour_guard clears: those standing at
    least the creepage limit from every conductor a creepage rule reaches from,
    and those standing nearer to Mains-class copper alone, which the guard
    judges itself. A ground pour that stands nearer to a conductor of a net a
    rule names stays in, and the pass is then the slow one. The
    layout file is put back as it was after the run. Returns KiCad's creepage
    findings, the violations that stop the pass from being a judgement, and the
    guard.
    """
    guard = PourGuard()
    rules = creepage_rules(rules_text)
    if rules is None or not rules:
        guard.why = "the rules hold no creepage constraint" if rules is not None else "the rules text does not balance"
        return [], [], guard
    guard = ground_pour_guard(refilled, rules_text, mains, grounds)
    path = os.path.join(copy, layout)
    with open(path, encoding="utf-8") as handle:
        original = handle.read()
    text = without_zones(original, guard.removable, len(sexpr.children(refilled, "zone"))) if guard.removable else original
    if text is None:
        text, guard.removable = original, []
        guard.why = "the layout's zones cannot be told apart in its text, so every pour stays in"
    with open(rules_copy, "w", encoding="utf-8") as handle:
        handle.write(only_creepage(rules_text) + "\n" + marker(nonce, EVERY_ITEM if net is None else f"A.NetName == '{net}'"))
    kept = "; ".join(f"{label} stands {distance:.3f} mm from {near}" for label, distance, near in guard.kept)
    slow = (f" the ground pours kept in the creepage test because they stand inside the {guard.limit:g} mm creepage limit of "
            f"such copper make it the slow one ({kept})" if guard.kept else "")
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        report, why = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", layout], copy)
    finally:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(original)
    if report is None:
        return [], [Violation(design.project, "design_unreadable", design.layout,
                              f"the creepage cannot be checked: {why};{slow or ' every ground pour was left in or out by the guard'}")], guard
    if not fired(report, marker_rule(nonce)):
        return [], [Violation(design.project, "custom_rules", design.rules,
                              "KiCad did not load the creepage rules the check hands its creepage pass, so no creepage was checked")], guard
    cut = cut_lists(design, report, "creepage pass") if mains else []
    return without_tooling_lines(refilled, [entry for entry in report.get("violations") or [] if entry.get("type") == "creepage"]), cut, guard


#: The names of the rules written after the signed one for the spacing between conductors at different mains potentials.
MAINS_TO_MAINS_RULE = f"{RESERVED}: signed mains-to-mains spacing"
TERMINAL_RULE = f"{RESERVED}: signed terminal clearance"
AHEAD_OF_FUSE_RULE = f"{RESERVED}: signed creepage ahead of the fuse"
REINFORCED_RULE = f"{RESERVED}: net pair held at reinforced"
#: Mains-class items on different nets: KiCad checks no clearance or creepage between two items of one net.
MAINS_TO_MAINS_CONDITION = "A.hasNetclass('Mains') && B.hasNetclass('Mains')"
TERMINAL_CONDITION = "A.Type == 'Pad' && B.Type == 'Pad' && A.hasNetclass('Mains') && B.hasNetclass('Mains')"
AHEAD_OF_FUSE_CONDITION = "A.hasNetclass('Mains_Entry') && B.hasNetclass('Mains')"


def mains_to_mains_rules(signed) -> str:
    """The rules, in KiCad's own form, holding Mains-class items on different nets to the signed mains_to_mains figures.

    They are written after the signed Mains rule, so the last matching rule is
    theirs whatever the design writes: the clearance and creepage between any
    two Mains-class items, the larger clearance between two pads, the creepage
    ahead of the fuse for a pair with an item of the Mains_Entry class, and
    for each pair of nets held at reinforced the larger of each
    mains_to_low_voltage figure and the matching mains_to_mains figure.
    KiCad tries a condition with each item as A in turn, so a pair is matched
    whichever order it is written.
    """
    held = getattr(signed, "mains_to_mains", None)
    if held is None:
        return ""
    text = (f'(rule "{MAINS_TO_MAINS_RULE}"\n\t(condition "{MAINS_TO_MAINS_CONDITION}")\n'
            f'\t(constraint clearance (min {held["clearance_mm"]:g}mm))\n'
            f'\t(constraint creepage (min {held["creepage_mm"]:g}mm)))\n'
            f'(rule "{TERMINAL_RULE}"\n\t(condition "{TERMINAL_CONDITION}")\n'
            f'\t(constraint clearance (min {held["terminal_clearance_mm"]:g}mm)))\n'
            f'(rule "{AHEAD_OF_FUSE_RULE}"\n\t(condition "{AHEAD_OF_FUSE_CONDITION}")\n'
            f'\t(constraint creepage (min {held["creepage_ahead_of_fuse_mm"]:g}mm)))\n')
    for index, (first, second) in enumerate(held["held_at_reinforced"]):
        text += (f'(rule "{REINFORCED_RULE} {index + 1}"\n'
                 f'\t(condition "A.NetName == \'{first}\' && B.NetName == \'{second}\'")\n'
                 f'\t(constraint clearance (min {max(signed[0], held["clearance_mm"]):g}mm))\n'
                 f'\t(constraint creepage (min {max(signed[1], held["creepage_mm"]):g}mm)))\n')
    return text


#: The rules that split the first pass's Mains clearance question between two KiCad runs, so that neither list reaches the cap.
PAD_PAIRS_SILENCED_RULE = f"{RESERVED}: pad pairs of the Mains class left to the second run"
OTHER_PAIRS_SILENCED_RULE = f"{RESERVED}: every pair but two pads left to the first run"


def pad_pairs_silenced() -> str:
    """A rule, written last, that holds a pair of Mains-class pads to no clearance, so the run's list leaves those pairs out."""
    return (f'(rule "{PAD_PAIRS_SILENCED_RULE}"\n\t(condition "{TERMINAL_CONDITION}")\n'
            '\t(constraint clearance (min 0mm)))\n')


def other_pairs_silenced() -> str:
    """A rule, written last, that holds every pair but two pads to no clearance, so the run's list holds only pairs of pads."""
    return (f'(rule "{OTHER_PAIRS_SILENCED_RULE}"\n\t(condition "A.Type != \'Pad\' || B.Type != \'Pad\'")\n'
            '\t(constraint clearance (min 0mm)))\n')


#: The most lines of each kind KiCad reports in one run, for the kinds a Mains rule's lines can be of. Clearance is measured;
#: the others are held to the limit KiCad applies to its other lists, no list of them having been seen cut.
CAPPED_KINDS = {"clearance": CLEARANCE_REPORT_LIMIT, "creepage": REPORT_LIMIT, "hole_clearance": REPORT_LIMIT,
                "physical_clearance": REPORT_LIMIT}


def cut_lists(design: Design, report: dict, which: str) -> List[Violation]:
    """A violation for each list of a Mains rule's kind in one KiCad run that holds as many lines as KiCad reports.

    A list at its cap may be missing lines, which KiCad drops at random, so a
    cut list is not a verdict: a shortfall may be among the lines dropped.
    """
    counts: Dict[str, int] = {}
    for entry in report.get("violations") or []:
        kind = entry.get("type")
        if kind in CAPPED_KINDS:
            counts[kind] = counts.get(kind, 0) + 1
    return [Violation(design.project, "report_cut_short", design.layout,
                      f"KiCad's list of {kind} lines in the {which} holds {count}, as many as it reports of that kind ({CAPPED_KINDS[kind]}), "
                      "so the list was cut and a cut list is not a verdict: a shortfall of mains spacing may be among the lines dropped; "
                      "split the question across KiCad runs or correct the design's own failures until the list falls below the cap")
            for kind, count in sorted(counts.items()) if count >= CAPPED_KINDS[kind]]


def pad_pair_pass(kicad_cli: str, design: Design, copy: str, layout: str, rules_copy: str, existing: str, signed, nonce: str,
                  net: Optional[str]) -> Tuple[List[dict], List[Violation]]:
    """The clearance lines of pairs of Mains-class pads, KiCad's second run over the layout its first run refilled and saved.

    The first run holds those pairs silent, so that its clearance list stays
    under KiCad's cap; this run holds every other pair silent, so that its list
    holds pairs of pads alone. It refills nothing, and so reads the layout as
    the first run left it. Only the lines under the check's own terminal and
    reinforced rules are read, those being the rules a pair of Mains-class pads
    meets last; the lines KiCad lists for other pairs of pads are the first
    run's. The rules text is handed over without its creepage constraints.
    """
    with open(rules_copy, "w", encoding="utf-8") as handle:
        handle.write(without_creepage(existing + appended_rules(signed, nonce, net) + other_pairs_silenced()))
    report, why = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", layout], copy)
    if report is None:
        return [], [Violation(design.project, "design_unreadable", design.layout,
                              f"the clearance between pairs of Mains-class pads cannot be checked: {why}")]
    # Assertions come only from a rules file, so a report full of them shows the
    # file was loaded even where the marker's own was among those dropped at the cap.
    if not fired(report, marker_rule(nonce)) and not cut_short(report):
        return [], [Violation(design.project, "custom_rules", design.rules,
                              "KiCad did not load the rules the check hands its pad-pair pass, so no pair of Mains-class pads "
                              "was checked")]
    problems = cut_lists(design, report, "pad-pair run")
    names = (f"(rule '{TERMINAL_RULE}'", f"(rule '{REINFORCED_RULE}")
    lines = [entry for entry in report.get("violations") or []
             if entry.get("type") == "clearance" and any(name in entry.get("description", "") for name in names)]
    return lines, problems


def joined_once(first: List[dict], second: List[dict]) -> List[dict]:
    """The first run's lines and those of the second it does not already hold, a line KiCad words the same way twice being one finding."""
    def key(entry: dict) -> str:
        return json.dumps(entry, sort_keys=True)
    held = {key(entry) for entry in first}
    out = list(first)
    for entry in second:
        if key(entry) not in held:
            held.add(key(entry))
            out.append(entry)
    return out


#: The marker's condition when it is to fire on every item.
EVERY_ITEM = "A.Type != ''"


def marker(nonce: str, condition: str = EVERY_ITEM) -> str:
    return f'(rule "{marker_rule(nonce)}"\n\t(condition "{condition}")\n\t(constraint assertion "false"))\n'


def class_probe(nonce: str, netclass: str) -> str:
    """The assertion KiCad fails for every item it places in `netclass`, however the class was given."""
    return (f'(rule "{probe_rule(nonce, netclass)}"\n\t(condition "A.hasNetclass(\'{netclass}\')")\n'
            '\t(constraint assertion "false"))\n')


def fired(report: dict, rule: str) -> List[dict]:
    """The assertion failures KiCad reports for one of the check's own rules."""
    return [entry for entry in assertions(report) if f"(rule '{rule}')" in entry.get("description", "")]


def assertions(report: dict) -> List[dict]:
    """Every assertion failure KiCad reports, whichever rule it is of."""
    return [entry for entry in report.get("violations") or [] if entry.get("type") == "assertion_failure"]


def cut_short(report: dict) -> bool:
    """Whether KiCad's report holds as many assertion failures as it reports, so it may be missing more."""
    return len(assertions(report)) >= REPORT_LIMIT


def run_kicad(command: List[str], cwd: str, output: str = "report.json") -> Tuple[Optional[str], str]:
    """The text of the report a KiCad command writes to `output`, or why there is none."""
    output = os.path.join(cwd, output)
    if os.path.exists(output):
        os.remove(output)
    command = command + ["-o", output]
    try:
        result = kicad_cache.execute(command, cwd, output, KICAD_ENVIRONMENT, lambda: subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, timeout=KICAD_TIMEOUT_S, env=KICAD_ENVIRONMENT))
    except subprocess.TimeoutExpired:
        return None, f"KiCad did not finish within {KICAD_TIMEOUT_S} s"
    said = " ".join((result.stdout + " " + result.stderr).split())
    if result.returncode != 0 or not os.path.exists(output):
        return None, f"KiCad could not open it (exit {result.returncode}: {said[:300]})"
    with open(output, encoding="utf-8", errors="replace") as handle:
        return handle.read(), ""


def run_report(command: List[str], cwd: str) -> Tuple[Optional[dict], str]:
    """KiCad's JSON report for a rule check, or why there is none."""
    text, why = run_kicad(command, cwd)
    if text is None:
        return None, why
    try:
        return json.loads(text), ""
    except ValueError as error:
        return None, f"KiCad's report could not be read ({error})"


def coordinate(value: float) -> str:
    return ("%.4f" % value).rstrip("0").rstrip(".")


def item_text(item: dict) -> str:
    pos = item.get("pos") or {}
    where = ""
    if "x" in pos and "y" in pos:
        where = f" @ ({coordinate(pos['x'])}, {coordinate(pos['y'])}) mm"
    return f"{item.get('description', '?')}{where}"


def kicad_violation(design: Design, entry: dict, fallback: str, sheet: str = "") -> Violation:
    items = entry.get("items") or []
    location = "; ".join(item_text(item) for item in items) or fallback
    if sheet and sheet != "/":
        location = f"sheet {sheet}: {location}"
    message = entry.get("description", "")
    rule = entry.get("type", "unknown")
    if rule in ("lib_symbol_issues", "lib_footprint_issues") and "does not include" in message:
        rule = "design_library"
        message += ("; KiCad is run with the design's own library tables and the libraries it installs with itself, "
                    "and nothing else, so a library only one machine's own tables name is not one a reader has: "
                    "put the library in the repository and name it in the design's own table through ${KIPRJMOD}")
    if rule in KICAD_WORKMANSHIP:
        message += f" (workmanship item {KICAD_WORKMANSHIP[rule]})"
    if entry.get("severity") == "exclusion":
        message += " (the design marks this violation as excluded; an excluded violation still fails the check, so fix it)"
    return Violation(design.project, rule, location, message)


def ignored(design: Design, report: dict, setting: str) -> List[Violation]:
    return [Violation(design.project, "ignored_check", f"{design.project} {setting}.{entry.get('key', '?')}",
                      f"{entry.get('description', entry.get('key', '?'))}: the project sets this check to ignore, "
                      "whether or not that is KiCad's own default, so KiCad did not run it; set it to error or warning")
            for entry in report.get("ignored_checks") or []]


def exclusions(design: Design, project: dict) -> List[Violation]:
    """Violations the project file marks as excluded, each a failure whatever KiCad makes of the entry."""
    found = []
    lists = (
        setting(project, "board", "design_settings", "drc_exclusions") or [],
        setting(project, "erc", "erc_exclusions") or [],
    )
    for entries, file_, scale in ((lists[0], design.layout, 1e-6), (lists[1], design.schematic, 1e-4)):
        for entry in entries:
            key = entry[0] if isinstance(entry, list) and entry else entry
            parts = str(key).split("|")
            location = file_
            if len(parts) > 2:
                try:
                    location = f"{file_} @ ({coordinate(int(parts[1]) * scale)}, {coordinate(int(parts[2]) * scale)}) mm"
                except ValueError:
                    pass
            found.append(Violation(
                design.project, parts[0] or "unknown", location,
                "the design marks this violation as excluded in its project file; an excluded violation still "
                f"fails the check, so fix it and remove the exclusion ({key})"))
    return found


def layout_nets(layout: list) -> Set[str]:
    """Every net name the layout's items carry."""
    return {net_of(["item", node]) for node in walk(layout, "net") if len(node) > 1} - {""}


def probed_nets(probe: List[dict], names: Set[str]) -> Set[str]:
    """The nets of the items KiCad's probe reports, matched against the layout's own net names.

    KiCad writes an item's net between square brackets, and a net name may
    itself hold a bracket, so the name is found as the longest of the layout's
    names that the description carries in brackets rather than read up to the
    first closing one.
    """
    nets = set()
    for entry in probe:
        for item in entry.get("items") or []:
            description = item.get("description", "")
            carried = [name for name in names if f"[{name}]" in description]
            if carried:
                nets.add(max(carried, key=len))
            else:
                match = re.search(r"\[(.*)\]", description)
                if match:
                    nets.add(match.group(1))
    return nets


def schematic_nets(netlist: list) -> Dict[str, Tuple[List[str], List[str]]]:
    """Every net in KiCad's own netlist of the schematic: name -> (its net classes, the pins it joins)."""
    nets = {}
    for group in walk(netlist, "nets"):
        for net in sexpr.children(group, "net"):
            name, kind = sexpr.child(net, "name"), sexpr.child(net, "class")
            if name is None or len(name) < 2:
                continue
            classes = [part.strip() for part in str(kind[1]).split(",")] if kind is not None and len(kind) > 1 else []
            pins = []
            for node in sexpr.children(net, "node"):
                ref, pin = sexpr.child(node, "ref"), sexpr.child(node, "pin")
                if ref is not None and len(ref) > 1:
                    pins.append(f"{ref[1]} pin {pin[1]}" if pin is not None and len(pin) > 1 else str(ref[1]))
            nets[str(name[1])] = (classes, pins)
    return nets


def tool_named_nets(design: Design, nets: Dict[str, Tuple[List[str], List[str]]]) -> List[Violation]:
    """Every net KiCad named itself because the designer left it unnamed; a pin nothing joins is not a net and is exempt."""
    found = []
    for name in sorted(nets):
        if not GENERATED_NET.search(name) or name.rsplit("/", 1)[-1].startswith(UNCONNECTED_NET):
            continue
        found.append(Violation(
            design.project, "tool_named_net", design.schematic,
            f"the net {name} carries a name KiCad generated, so a reader following the schematic by its nets "
            f"is told nothing; name it with a net label that says what it carries ({', '.join(nets[name][1][:3]) or 'no pins'})"))
    return found


def schematic_mains(nets: Dict[str, Tuple[List[str], List[str]]]) -> Set[str]:
    """The nets KiCad's own netlist of the schematic puts in the Mains class, wherever the schematic says so."""
    return {name for name, (classes, _) in nets.items() if "Mains" in classes}


def quoted(text: str) -> str:
    """A string as KiCad's files write one between double quotes."""
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def project_mains(kicad_cli: str, scratch: str, project: str, names: Set[str], nonce: str,
                  version: str = "20260206") -> Tuple[Optional[Set[str]], str]:
    """The nets of `names` the project file's own net settings put in the Mains class, as KiCad resolves them.

    The project file assigns nets to classes by name and by pattern, and KiCad
    applies both to the layout, so the layout's membership alone cannot show
    what the project file says: the layout file can carry classes of its own,
    and a net the project names may have no copper. KiCad is therefore asked
    through class_members with the project file alone, carrying none of the
    layout's own classes, for every net name given. The boards are written in
    `version`, the file format of the design's own layout, which the installed
    KiCad has already opened.
    """
    members, why = class_members(kicad_cli, scratch, project, ["Mains"], names, nonce, version)
    if members is None:
        return None, why
    return members["Mains"], ""


#: Why class_members has no answer when KiCad ran but did not load its rules file.
PROBES_NOT_LOADED = "KiCad did not load the rules that ask it which nets are in which net class"


def layout_version(layout: list) -> str:
    """The file format a layout is written in, which the installed KiCad has opened it in."""
    version = sexpr.child(layout, "version")
    return str(version[1]) if version is not None and len(version) > 1 else "20260206"


def class_blocks(layout: list) -> List[list]:
    """The (net_class ...) blocks a layout file carries itself, which older KiCad versions wrote and KiCad 10 honours."""
    return sexpr.children(layout, "net_class")


def layout_class_names(layout: list) -> Set[str]:
    """The names of the (net_class ...) blocks a layout file carries; a block with no string name is no class."""
    return {block[1] for block in class_blocks(layout) if len(block) > 1 and isinstance(block[1], str)}


def resolvable_classes(project: dict, layout: list) -> Set[str]:
    """Every net class KiCad can place a net of the layout in: the project file's, the layout's own blocks', and Mains."""
    return project_class_names(project) | layout_class_names(layout)


def class_batches(names: Set[str], classes: Sequence[str]) -> List[List[str]]:
    """`names`, in batches small enough that one run's assertion failures stay below KiCad's report limit.

    One run reports the marker once and each net of its batch at most once per
    class, so a batch of n nets read for k classes reports at most 1 + n * k
    failures, and n is the most that keeps that below REPORT_LIMIT.
    """
    size = max(1, (REPORT_LIMIT - 2) // max(1, len(classes)))
    ordered = sorted(names)
    return [ordered[start:start + size] for start in range(0, len(ordered), size)]


def batch_members(report: dict, classes: Sequence[str], names: Set[str], nonce: str
                  ) -> Tuple[Optional[Dict[str, Set[str]]], str]:
    """The nets of `names` KiCad's report of one class run places in each of `classes`, or why it cannot be read.

    A report holding as many assertion failures as KiCad reports may have
    dropped any number more, the marker's or any class's, so it is refused
    rather than read as complete; a correct batching never reaches it.
    """
    if cut_short(report):
        return None, (f"KiCad's report while reading which nets are in {', '.join(classes)} reached its limit of "
                      f"{REPORT_LIMIT} failures of one kind, so it may leave out nets of "
                      f"{'that class' if len(classes) == 1 else 'those classes'} and is not read as complete")
    if not fired(report, marker_rule(nonce)):
        return None, PROBES_NOT_LOADED
    return {netclass: probed_nets(fired(report, probe_rule(nonce, netclass)), names) for netclass in classes}, ""


def merged(answers: List[Dict[str, Set[str]]], classes: Sequence[str]) -> Dict[str, Set[str]]:
    """Each class's nets across every batch's answer."""
    return {netclass: set().union(*(answer[netclass] for answer in answers)) for netclass in classes}


def class_members(kicad_cli: str, scratch: str, project: str, classes: Sequence[str], names: Set[str], nonce: str,
                  version: str, blocks: Sequence[list] = ()) -> Tuple[Optional[Dict[str, Set[str]]], str]:
    """The nets of `names` KiCad places in each of `classes`, opened with the project file `project`.

    KiCad is asked on boards of nothing but one track per net name, written in
    a folder of their own in `scratch` in the file format `version`, each opened
    with a copy of the project file and carrying `blocks`, the (net_class ...)
    blocks of the layout whose classes are wanted. So KiCad applies the project
    file's assignments and patterns and any class the layout file carries,
    exactly as it would on the layout itself. Each board's layout check runs
    with a marker and one probe per class: the marker fires on the one track
    laid on the back copper, showing the rules were loaded, so an empty answer
    means no net rather than an unread rules file; each probe fires on every
    track KiCad places in its class. A board of one track per net reports each
    net once per class however much copper the net carries on the layout, and
    the nets are split into batches small enough that no run reaches KiCad's
    report limit, so the answer is the whole of each class on every run, on a
    board of any size. The batches' answers are merged.
    """
    work = tempfile.mkdtemp(prefix="classes-", dir=scratch)
    shutil.copy2(project, os.path.join(work, "classes.kicad_pro"))
    with open(os.path.join(work, "classes.kicad_dru"), "w", encoding="utf-8") as handle:
        handle.write("(version 1)\n" + marker(nonce, "A.Layer == 'B.Cu'")
                     + "".join(class_probe(nonce, netclass) for netclass in classes))
    carried = "".join(f"\t{sexpr.dump(block)}\n" for block in blocks)
    answers = []
    for batch in class_batches(names, classes):
        tracks = "".join(
            f'\t(segment (start 0 {2 * index}) (end 1 {2 * index}) (width 0.1) '
            f'(layer "{"B.Cu" if index == 0 else "F.Cu"}") (net {quoted(name)}) '
            f'(uuid "00000000-0000-4000-8000-{index:012d}"))\n'
            for index, name in enumerate(batch))
        with open(os.path.join(work, "classes.kicad_pcb"), "w", encoding="utf-8") as handle:
            handle.write(f'(kicad_pcb\n\t(version {version})\n\t(generator "pcbnew")\n\t(generator_version "10.0")\n'
                         '\t(general (thickness 1.6))\n\t(paper "A4")\n'
                         '\t(layers\n\t\t(0 "F.Cu" signal)\n\t\t(2 "B.Cu" signal)\n\t\t(25 "Edge.Cuts" user)\n\t)\n'
                         + carried + tracks + ")\n")
        report, why = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", "classes.kicad_pcb"],
                                 work)
        if report is None:
            return None, why
        answer, why = batch_members(report, classes, set(batch), nonce)
        if answer is None:
            return None, why
        answers.append(answer)
    return merged(answers, classes), ""


#: Where each of the three statements of Mains membership is read from, in the
#: order a disagreement names them.
ON_LAYOUT, IN_SCHEMATIC, IN_PROJECT = "on the layout", "in the schematic", "in the project file's net settings"


def mains_agreement(design: Design, mains: Optional[str], sources: Dict[str, Set[str]],
                    locate: Dict[str, Dict[str, str]]) -> List[Violation]:
    """Every net the three statements of Mains membership do not all agree on.

    The layout's membership is the one the separation rule is enforced
    against, so a net any other source puts in Mains while the layout does not
    would carry mains with nothing holding low-voltage copper away from it,
    and a net only the layout puts there is one the design's own record of its
    mains nets does not know about. Neither is read past by taking the union:
    every source must name exactly the nets the others name.
    """
    found = []
    for net in sorted(set().union(*sources.values())):
        having = [place for place in (ON_LAYOUT, IN_SCHEMATIC, IN_PROJECT) if net in sources[place]]
        lacking = [place for place in (ON_LAYOUT, IN_SCHEMATIC, IN_PROJECT) if net not in sources[place]]
        if not lacking:
            continue
        where = next((locate[place][net] for place in having if net in locate.get(place, {})), "")
        fix = ("take it out of Mains wherever it is, or set MAINS to present" if mains == "none" else
               "assign it to Mains in the schematic, save the schematic so the project file carries the "
               "assignment, and update the layout from the schematic; or take it out of Mains in all three")
        if having == [ON_LAYOUT]:
            fix += ("; a class only the layout gives a net comes from a (net_class ...) block in the layout file "
                    "itself, which older KiCad versions wrote, so remove that block")
        found.append(Violation(
            design.project, "mains_class", f"net {net}" + (f": {where}" if where else ""),
            f"net {net} is in the Mains net class {' and '.join(having)} but not {' or '.join(lacking)}; the "
            "layout's Mains nets are the ones the separation rule is enforced against, so the schematic, the "
            f"project file and the layout must name exactly the same Mains nets: {fix}"))
    return found


def rejected_form(kicad_cli: str, copy: str, layout: str, rules_copy: str, text: str, nonce: str
                  ) -> Tuple[str, str]:
    """Which part of a rules file KiCad declines to load, as (where, what), found with KiCad alone.

    The design's file is put back together a form at a time after its header,
    each candidate followed by the marker, and KiCad's layout check run on it:
    the first form whose addition stops the marker firing is the one KiCad
    rejects. A bisection over the forms finds it in a handful of runs. When no
    one form can be named, what is said is why: the file cannot be split into
    forms at all, or every form loads and what KiCad rejects lies between them.
    """
    spans: List[Tuple[int, int, int]] = []
    try:
        forms = sexpr.parse(text, comments=True, spans=spans)
    except sexpr.SexprError as error:
        line = re.search(r"line (\d+)", str(error))
        return (f"at line {line.group(1)}" if line else "at its end",
                f"the file is not well-formed ({error}), so it cannot be split into rules to find the one KiCad "
                "rejects; balance its parentheses and close its quoted strings at that point")
    header = forms[0] if forms and sexpr.head(forms[0]) == "version" else None
    items = list(zip(forms, spans))[1 if header is not None else 0:]
    head_text = text[spans[0][0]:spans[0][1]] + "\n" if header is not None else ""

    def loads(count: int) -> bool:
        body = "".join(text[start:end] + "\n" for _, (start, end, _) in items[:count])
        with open(rules_copy, "w", encoding="utf-8") as handle:
            handle.write(head_text + body + "\n" + marker(nonce))
        report, _ = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", layout], copy)
        return report is not None and bool(fired(report, marker_rule(nonce)))

    if not loads(0):
        if header is None:
            return "the start of the file", "the file does not begin with a (version 1) header, without which KiCad loads none of it; add (version 1) as its first line"
        return f"the header at line {spans[0][2]}", f"its header {text[spans[0][0]:spans[0][1]]} is not one KiCad accepts; make it (version 1)"
    if loads(len(items)):
        return ("between its rules",
                "KiCad loads every form of the file once the comments and spacing between them are left out, so what "
                "it rejects lies there rather than in any one rule; KiCad reads a comment from a '#' to the end of "
                "its line, so correct or remove the comments between the rules")
    good, bad = 0, len(items)
    while bad - good > 1:
        middle = (good + bad) // 2
        if loads(middle):
            good = middle
        else:
            bad = middle
    form, (_, _, line) = items[bad - 1]
    if sexpr.head(form) == "rule":
        return (f"rule '{rule_name(form)}' at line {line}",
                f"KiCad loads every form before rule '{rule_name(form)}' and none of the file once it is added, so "
                "this is the rule it rejects: check its constraint names, units and condition expression against "
                "KiCad's custom rules syntax (the Custom Design Rules section of KiCad's PCB Editor manual)")
    return (f"the {sexpr.head(form) or 'bare'} form at line {line}",
            f"KiCad loads every form before this one and none of the file once it is added; a rules file holds only "
            "its (version 1) header and (rule ...) forms, so correct or remove it")


# --- The project file ----------------------------------------------------------


class DuplicateKey(ValueError):
    """A JSON object gives one key twice."""


def unique_keys(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise DuplicateKey(key)
        seen[key] = value
    return seen


def setting(project: dict, *path: str):
    """The project file's setting at `path`, or None where any step of it is absent."""
    value = project
    for step in path:
        if not isinstance(value, dict):
            return None
        value = value.get(step)
    return value


#: Each project-file setting the check reads itself, and the JSON type KiCad writes it as.
PROJECT_SETTINGS = (
    (("text_variables",), dict, "an object of text variables"),
    (("board", "design_settings", "drc_exclusions"), list, "a list of exclusions"),
    (("erc", "erc_exclusions"), list, "a list of exclusions"),
    (("net_settings", "netclass_assignments"), dict, "an object assigning nets to classes"),
    (("net_settings", "classes"), list, "a list of net classes"),
)


def project_form(design: Design, project: dict) -> List[Violation]:
    """Every setting the check reads from the project file that is not in the form KiCad writes it in.

    The check reads the project file's text variables, its exclusion lists and
    the net names its class assignments give, and reads each only in the form
    KiCad writes: each setting absent, null or of KiCad's own type, every text
    variable a string, and NOT_FOR_MANUFACTURE true or false. Anything else
    fails by name rather than being taken as absent.
    """
    found = []
    for path, kind, said in PROJECT_SETTINGS:
        value = setting(project, *path)
        if value is not None and not isinstance(value, kind):
            found.append(Violation(design.project, "project_file", f"{design.project} {'.'.join(path)}",
                                   f"{'.'.join(path)} is {json.dumps(value)[:80]}, where KiCad writes {said}; "
                                   "correct it, or let KiCad rewrite the project file by saving the design"))
    variables = setting(project, "text_variables")
    if isinstance(variables, dict):
        for name, value in sorted(variables.items()):
            if not isinstance(value, str):
                found.append(Violation(design.project, "project_file", f"{design.project} text_variables.{name}",
                                       f"the text variable {name} is {json.dumps(value)[:80]}, where KiCad writes "
                                       "every text variable as a string; write it as one"))
        marked = variables.get("NOT_FOR_MANUFACTURE")
        if isinstance(marked, str) and marked not in ("true", "false"):
            found.append(Violation(design.project, "project_file", f"{design.project} text_variables.NOT_FOR_MANUFACTURE",
                                   f"the project text variable NOT_FOR_MANUFACTURE is '{marked}'; set it to true on a "
                                   "design that is never to be ordered, and to false or leave it out otherwise"))
    return found


# --- Decoupling and silkscreen -------------------------------------------------------
#
# Three more rules KiCad does not measure, each read from the layout file. None
# needs a project text variable of its own, so none adds a figure to the
# designs: DECOUPLE-6, MFG-7 and MFG-9 are held to an inherent zero: no via in the
# decoupling path, no reference off the silkscreen, no designator inside a courtyard
# or nearer another part than its own.


def ground_nets(members: Dict[str, Set[str]]) -> Set[str]:
    """Every net in a ground net class."""
    return set().union(set(), *(inside for name, inside in members.items() if GROUND_CLASS.search(name)))


def decoupling_vias(design: Design, tree: list, ground: Set[str]) -> List[Violation]:
    """Every via standing between a decoupling part's supply pad and the pin of its circuit it decouples.

    The circuits and their decoupling parts are those of the review views
    (board_views.circuits): a circuit is a footprint whose reference begins
    with U, its supply nets those of its pads typed power input or power
    output, and a decoupling part a two-pad part across two of them, kept with
    the nearest such circuit. A part's supply pad is its pad not on a net of a
    ground net class (both pads when neither is, or both are), and the pin it
    decouples is the circuit's pad on the same net nearest that pad. The space
    between them is the box about the two pads' copper; a via on the pad's
    net whose centre lies in the box, or whose copper reaches into it, is a
    violation (a via of another net standing in the box is not in the
    capacitor's path). A board whose pads carry no pin types has no
    decoupling parts.
    """
    vias = board_vias(tree, copper_layers(tree))
    found = []
    for circuit, name, pad, pin in decoupling_paths(tree, ground)[1] if vias else []:
        boxes = (pad.box(), pin.box())
        left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
        right, bottom = max(box[2] for box in boxes), max(box[3] for box in boxes)
        for via in vias:
            if via.net != pad.net:
                continue
            reach = math.hypot(max(left - via.centre[0], 0.0, via.centre[0] - right),
                               max(top - via.centre[1], 0.0, via.centre[1] - bottom))
            if reach > via.size / 2:
                continue
            where = "in" if reach == 0 else f"{reach:.2f} mm off, its copper reaching into,"
            found.append(Violation(
                design.project, "decoupling_via",
                f"net {via.net or '(no net)'}: {via.place()}, between {pad.name()} and {pin.name()}",
                f"DECOUPLE-6 no via sits between a decoupling capacitor's supply pad and the pin it decouples: "
                f"{via.place()} of {('net ' + via.net) if via.net else 'no net'} lies {where} the box from "
                f"({coordinate(left)}, {coordinate(top)}) to ({coordinate(right)}, {coordinate(bottom)}) mm about "
                f"{pad.name()} of {pad.net} and {pin.name()}, the pin of {circuit} that {name} "
                "decouples; the capacitor's current would pass through the via, so move the via out of the way "
                "and join the capacitor's pad to the pin on the surface layer"))
    return found


def untyped_circuits(design: Design, tree: list, not_for_manufacture: bool,
                     catalogue: Optional[Extract] = None, positions: Optional[Dict[str, Dict[str, Optional[str]]]] = None
                     ) -> List[Violation]:
    """Every integrated circuit of an orderable board that has netted pads and none typed as a power pin.

    A circuit is a footprint whose reference begins with U, as
    board_views.circuits has it. Without a pad typed power input or power
    output it has no supply nets, so the decoupling rule finds no decoupling
    part for it and measures nothing, and the board would pass on that. A
    design marked not for manufacture is not refused, since the gate's proof
    design is such a board; its coverage line shows the paths measured. A
    circuit none of whose pads is on a net is not refused: it has no supply pad
    to decouple.

    A circuit is also not refused when the catalogue number of its position
    maps to an entry of the usable `catalogue` whose category is one of
    NO_SUPPLY_CATEGORIES, since such a part has no supply pin; one of them with
    a pad typed power input or power output is refused, the layout contradicting
    the category. Every other case is refused as before: no usable extract, a
    position with no number or a number the extract lacks, an entry without a
    category, a category outside the list.
    """
    if not_for_manufacture:
        return []
    positions = positions or {}
    import board_views
    table = board_geometry.net_table(tree)
    found = []
    for footprint in sexpr.children(tree, "footprint"):
        name = board_geometry.reference(footprint)
        if not name.startswith("U"):
            continue
        held = board_views.pads(footprint, table)
        typed = any(kind in ("power_in", "power_out") for _, kind in held)
        number = (positions.get(name) or {}).get("lcsc")
        category = ((catalogue.category or {}).get(number.strip()) if catalogue is not None and isinstance(number, str)
                    else None)
        supplyless = category in NO_SUPPLY_CATEGORIES
        if supplyless and typed:
            at = board_geometry.placement(footprint, f"the footprint {name}")
            found.append(Violation(
                design.project, "decoupling_pintype", f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm",
                f"DECOUPLE-6 {name}'s catalogue entry has the category '{category}', a part with no supply pin, and "
                f"the layout contradicts the category: {name} has a pad typed power input or power output (pintype in "
                "the layout file); correct the pad's type, or the category in the catalogue extract"))
        elif any(net for net, _ in held) and not typed and not supplyless:
            at = board_geometry.placement(footprint, f"the footprint {name}")
            found.append(Violation(
                design.project, "decoupling_pintype", f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm",
                f"DECOUPLE-6 the decoupling rule measures every integrated circuit's decoupling: {name} has netted "
                "pads and none typed power input or power output (pintype in the layout file), so the rule finds no "
                f"supply nets for it and measures nothing; type {name}'s supply pads from its symbol's pin types, "
                "record the part's category in the catalogue extract if the part has no supply pin, "
                "or mark the design not for manufacture (NOT_FOR_MANUFACTURE=true) if it is a proof board"))
    return found


def untyped_circuits_by_category(yaml, root: str, repository: Repository, design: Design, tree: list,
                                 today: datetime.date, not_for_manufacture: bool) -> List[Violation]:
    """untyped_circuits with the catalogue extract and the placed positions it reads the categories through.

    The extract is the one check_parts reads, found by the same nearest-folder rule; one that cannot be read or is
    unusable gives no category, and its own violations are reported by check_parts, not here.
    """
    if not_for_manufacture:
        return []
    # The problems of this read and of placed_positions repeat check_parts' own reads and are reported there.
    catalogue = read_extract(yaml, root, repository, design, today, not_for_manufacture)[0]
    return untyped_circuits(design, tree, not_for_manufacture, catalogue, placed_positions(root, design, repository)[0])


def decoupling_paths(tree: list, ground: Set[str]) -> Tuple[int, list]:
    """The number of circuits with a supply pin, and each decoupling path as (circuit, part, supply pad, pin).

    A path is a decoupling part's supply pad with the pad of its circuit on
    the same net nearest it; the circuits and parts are those of
    board_views.circuits. The pin always exists: a part's net is one of the
    circuit's supply nets, which are the nets of its own pads.
    """
    import board_views
    table = board_geometry.net_table(tree)
    footprints: Dict[str, list] = {}
    for footprint in sexpr.children(tree, "footprint"):
        footprints.setdefault(board_geometry.reference(footprint), footprint)
    paths = []
    measured = [circuit for circuit in board_views.circuits(tree) if circuit["supply_nets"]]
    for circuit in measured:
        chip = board_geometry.footprint_pads(footprints[circuit["reference"]], table)
        for name in circuit["parts"]:
            held = board_geometry.footprint_pads(footprints[name], table)
            low = [pad for pad in held if pad.net in ground]
            for pad in held if len(low) != 1 else [pad for pad in held if pad.net not in ground]:
                pin = min((pin for pin in chip if pin.net == pad.net), key=lambda one: math.dist(one.centre, pad.centre))
                paths.append((circuit["reference"], name, pad, pin))
    return len(measured), paths


def references_off_silkscreen(design: Design, tree: list) -> List[Violation]:
    """Every footprint whose Reference text is hidden or on a layer other than the silkscreen of its side of the board.

    A hidden reference on the right silkscreen is allowed on a footprint that
    is excluded from the bill of materials, as a mounting hole is. A footprint
    with no Reference text at all is a violation, exempt or not.
    """
    found = []
    for footprint in sexpr.children(tree, "footprint"):
        side = sexpr.child(footprint, "layer")
        wanted = "B.SilkS" if side is not None and len(side) > 1 and str(side[1]) == "B.Cu" else "F.SilkS"
        node = next((item for item in sexpr.children(footprint, "property") if len(item) > 2 and str(item[1]) == "Reference"), None)
        if node is None:
            node = next((item for item in sexpr.children(footprint, "fp_text") if len(item) > 2 and str(item[1]) == "reference"), None)
        if node is None:
            name = str(footprint[1]) if len(footprint) > 1 else "?"
            at = board_geometry.placement(footprint, f"the footprint {name}")
            found.append(Violation(
                design.project, "reference_off_silkscreen", f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm",
                f"MFG-7 every part's reference designator is on a silkscreen layer: the footprint {name} has no "
                f"reference text; give it one on {wanted}, the silkscreen of the side it is on, and show it"))
            continue
        layer = sexpr.child(node, "layer")
        on = str(layer[1]) if layer is not None and len(layer) > 1 else "no layer"
        hidden = silk_hidden(node)
        # A footprint that is not a part of the bill of materials (a mounting hole, a fiducial) may hide its reference.
        attributes = sexpr.child(footprint, "attr") or []
        if hidden and on == wanted and bare_flag(attributes, "exclude_from_bom"):
            continue
        if on == wanted and not hidden:
            continue
        name = board_geometry.reference(footprint) or "?"
        at = board_geometry.placement(footprint, f"the footprint {name}")
        found.append(Violation(
            design.project, "reference_off_silkscreen", f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm",
            f"MFG-7 every part's reference designator is on a silkscreen layer: the reference of {name} is "
            + (f"on {on}, not {wanted}" if on != wanted else f"on {wanted}") + (", and hidden" if hidden and on != wanted else ", but hidden" if hidden else "")
            + f"; put it on {wanted}, the silkscreen of the side {name} is on, and show it"))
    return found


#: The board fabricator's published legend minimums, the only place the check holds them: the JLCPCB PCB capabilities page,
#: https://jlcpcb.com/capabilities/pcb-capabilities, section Legend, read 2026-12-08, gives a minimum line width of 0.15 mm
#: ("Characters width less than 0.15mm will be unidentifiable") and a minimum text height of 1.0 mm (40 mil). Every
#: silkscreen stroke and text that prints is held to them, and each line names the figure it reads by these names.
SILK_LINE_WIDTH_MM = 0.15
SILK_TEXT_HEIGHT_MM = 1.0
SILK_SOURCE = "the JLCPCB PCB capabilities page, https://jlcpcb.com/capabilities/pcb-capabilities, Legend, read 2026-12-08"
#: The names of the two figures, which a workmanship acceptance entry may name as its scope.
SILK_FIGURES = ("SILK_LINE_WIDTH_MM", "SILK_TEXT_HEIGHT_MM")
#: The size KiCad gives a text whose font states none, in mm (60 mil), and the share of a text's width its strokes take
#: when the font states no thickness: an eighth, or a fifth for bold text. KiCad never draws a text's strokes wider than a
#: quarter of its smaller size. Read from KiCad 10.0.7's own reading of a layout file.
KICAD_TEXT_SIZE_MM = 1.524
KICAD_TEXT_PEN_SHARE = 1 / 8
KICAD_BOLD_PEN_SHARE = 1 / 5
KICAD_TEXT_PEN_LIMIT = 1 / 4
#: The silkscreen drawings the rule reads, on the board and in a footprint; a polygon is filled unless it says otherwise,
#: every other shape only when it says so. A layer alignment target is drawn as lines of its width.
SILK_SHAPES = ("gr_line", "gr_rect", "gr_circle", "gr_arc", "gr_poly", "gr_curve",
               "fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_curve", "target")
SILK_POLYGONS = ("gr_poly", "fp_poly")
SILK_TEXTS = ("gr_text", "fp_text", "property", "gr_text_box", "fp_text_box")
#: A dimension draws its lines and arrows at its style's thickness and prints its value as a text; a table prints each
#: cell's text and draws its border and separators at their strokes; a zone prints only its filled area.
SILK_DIMENSION = "dimension"
SILK_TABLE = "table"
SILK_AREAS = ("zone",)
SILK_LAYERS = ("F.SilkS", "B.SilkS")


def silk_filled(item: list) -> bool:
    """Whether a silkscreen shape prints its area: its fill is solid (yes or solid), and a polygon that states no fill is
    filled, as KiCad reads it. A hatched fill (hatch, reverse_hatch, cross_hatch) prints strokes at the shape's line width,
    and any other fill value is not known to print an area, so both are judged as lines."""
    fill = sexpr.child(item, "fill")
    if fill is None or len(fill) < 2:
        return str(item[0]) in SILK_POLYGONS
    value = fill[1]
    if isinstance(value, list):
        kind = sexpr.child(fill, "type")
        value = kind[1] if kind is not None and len(kind) > 1 else "none"
    return str(value) in ("yes", "solid")


def bare_flag(node: list, name: str, start: int = 1) -> bool:
    """Whether a node carries the bare flag name, or (name yes), at or after position start: a quoted string is text,
    never a flag, so a text or value that reads the flag's name does not set it."""
    for item in node[start:]:
        if isinstance(item, list):
            if len(item) > 1 and str(item[0]) == name and str(item[1]) == "yes":
                return True
        elif not isinstance(item, sexpr.Quoted) and str(item) == name:
            return True
    return False


def silk_hidden(node: list) -> bool:
    """Whether a text is hidden, so prints nothing: KiCad's bare hide flag, or (hide yes), on the text after its name and
    body, or in its effects. A text or a property's value that reads hide is printed, not hidden."""
    body = 3 if node and str(node[0]) in ("property", "fp_text") else 2
    return bare_flag(node, "hide", body) or bare_flag(sexpr.child(node, "effects") or [], "hide")


def silk_body(node: list) -> str:
    """What a silkscreen text prints: a property's value or an fp_text's text, which follow their name or kind, or the
    text of any other, which comes first; empty where the file writes none."""
    index = 2 if str(node[0]) in ("property", "fp_text") else 1
    body = node[index] if len(node) > index else ""
    return "" if isinstance(body, list) else str(body)


def silk_minimums(design: Design, tree: list) -> List[Violation]:
    """Every silkscreen line and text that prints below the fabricator's legend minimums.

    An unfilled shape is held to SILK_LINE_WIDTH_MM by its stroke width; a filled shape prints its area and is not judged
    by its outline. A text that is shown is held to SILK_TEXT_HEIGHT_MM by its height and to SILK_LINE_WIDTH_MM by the
    width KiCad draws its strokes at: its stated thickness, or with none stated KiCad's default share of its width, in
    either case no more than KiCad's limit of a quarter of its smaller size. A hidden or empty text prints nothing and is
    skipped. A text box is a text, and its border a line unless it says it has none. A dimension's lines and arrows are
    lines of its style's thickness and its value a text; a table's cells are texts, and its border and separators lines
    wherever it draws them. A zone filled solid prints its area; a hatched zone prints strips held to SILK_LINE_WIDTH_MM
    by its hatch thickness, and a zone in any other fill mode, or hatched with no stated thickness, fails as
    silk_unmeasured. Any other item on a silkscreen layer prints at a width and
    height the rule cannot read, and a line that states no width prints at one the rule cannot read; each fails as
    silk_unmeasured, a rule outside the closed set the workmanship acceptance record may accept and naming no figure, so
    nothing on a silkscreen layer passes unmeasured.
    """
    found: List[Violation] = []

    def where(item: list, footprint: Optional[list]) -> Tuple[float, float]:
        point = None
        for key in ("start", "center", "at"):
            node = sexpr.child(item, key)
            if node is not None and len(node) > 2:
                point = board_geometry.xy(node, f"the silkscreen {item[0]}")
                break
        if point is None and str(item[0]) == SILK_TABLE:
            cell = next(iter(sexpr.children(sexpr.child(item, "cells") or [], "table_cell")), None)
            start = sexpr.child(cell, "start") if cell is not None else None
            point = board_geometry.xy(start, "the silkscreen table") if start is not None and len(start) > 2 else None
        if point is None:
            points = sexpr.child(item, "pts")
            first = sexpr.child(points, "xy") if points is not None else None
            point = board_geometry.xy(first, f"the silkscreen {item[0]}") if first is not None else (0.0, 0.0)
        if footprint is not None:
            point = board_geometry.placed(point, board_geometry.placement(footprint, f"the footprint {board_geometry.reference(footprint)}"))
        return point

    def place(item: list, footprint: Optional[list], layer: str) -> str:
        x, y = where(item, footprint)
        kind = str(item[0])
        if kind == "property":
            label = f"{item[1]} text '{silk_body(item)}'"
        elif kind in SILK_TEXTS or kind == "table_cell":
            label = f"{kind} '{silk_body(item)}'"
        else:
            label = kind
        owner = f"{board_geometry.reference(footprint) or '?'} " if footprint is not None else ""
        return f"{owner}{label} on {layer} at ({coordinate(x)}, {coordinate(y)}) mm"

    def unmeasured(location: str, what: str) -> None:
        # Its own rule, outside the closed set the acceptance record may accept, and naming no figure a scope could
        # match: an item the check cannot measure always fails.
        found.append(Violation(
            design.project, "silk_unmeasured", location,
            f"MFG-1 nothing on a silkscreen layer passes unmeasured: {location} {what}, so the check cannot hold it to "
            "the fabricator's legend minimums; draw it as silkscreen lines and texts that state their widths, or move it "
            "off the silkscreen. No workmanship acceptance can accept this line"))

    def line_width(location: str, width: Optional[float], how: str) -> None:
        if width is None:
            unmeasured(location, f"prints its strokes at a width it does not state{how}")
            return
        if width >= SILK_LINE_WIDTH_MM - 1e-9:
            return
        found.append(Violation(
            design.project, "silk_line_width", location,
            f"MFG-1 every silkscreen line prints at the fabricator's minimum line width: {location} prints its strokes "
            f"{width:g} mm wide{how}, under the {SILK_LINE_WIDTH_MM:g} mm minimum line width SILK_LINE_WIDTH_MM ({SILK_SOURCE}); widen "
            f"it to {SILK_LINE_WIDTH_MM:g} mm at least, keeping its centreline, or record the owner's acceptance in the "
            "workmanship acceptance record with the scope SILK_LINE_WIDTH_MM and a count"))

    def stroke_width(item: list) -> Optional[float]:
        stroke = sexpr.child(item, "stroke")
        width = sexpr.child(stroke, "width") if stroke is not None else sexpr.child(item, "width")
        return board_geometry.number(width, 1, f"the silkscreen {item[0]}'s width") if width is not None and len(width) > 1 else None

    def text(item: list, footprint: Optional[list], location: str) -> None:
        if silk_hidden(item):
            return
        effects = sexpr.child(item, "effects") or []
        font = sexpr.child(effects, "font") or []
        size = sexpr.child(font, "size")
        what = f"the silkscreen {item[0]}"
        height = board_geometry.number(size, 1, what) if size is not None and len(size) > 2 else KICAD_TEXT_SIZE_MM
        width = board_geometry.number(size, 2, what) if size is not None and len(size) > 2 else KICAD_TEXT_SIZE_MM
        thickness = sexpr.child(font, "thickness")
        bold = bare_flag(font, "bold")
        if thickness is not None and len(thickness) > 1 and board_geometry.number(thickness, 1, what) > 0:
            pen = board_geometry.number(thickness, 1, what)
            how = ", its stated thickness"
        else:
            pen = width * (KICAD_BOLD_PEN_SHARE if bold else KICAD_TEXT_PEN_SHARE)
            how = (f", KiCad's default for a text that states no thickness, {'a fifth' if bold else 'an eighth'} of its "
                   f"{width:g} mm width")
        limit = KICAD_TEXT_PEN_LIMIT * min(height, width)
        if pen > limit + 1e-9:
            pen, how = limit, f", KiCad's limit of a quarter of its {min(height, width):g} mm size, narrower than its thickness"
        line_width(location, round(pen, 6), how)
        if height < SILK_TEXT_HEIGHT_MM - 1e-9:
            found.append(Violation(
                design.project, "silk_text_height", location,
                f"MFG-1 every silkscreen text is at least the fabricator's minimum text height: {location} is "
                f"{height:g} mm high, under the {SILK_TEXT_HEIGHT_MM:g} mm minimum text height SILK_TEXT_HEIGHT_MM "
                f"({SILK_SOURCE}); raise it to {SILK_TEXT_HEIGHT_MM:g} mm at least, or record the owner's acceptance in "
                "the workmanship acceptance record with the scope SILK_TEXT_HEIGHT_MM and a count"))

    def layer_of(item: list, default: str = "") -> str:
        # An item names its layer as (layer X), or, as a zone may, its layers as (layers X Y ...): the first silkscreen
        # layer it prints on is the one it is judged on.
        layer = sexpr.child(item, "layer")
        if layer is not None and len(layer) > 1:
            return str(layer[1])
        layers = sexpr.child(item, "layers")
        named = []
        for name in (str(name) for name in layers[1:]) if layers is not None else []:
            # KiCad writes an item on both silkscreen layers as "*.SilkS", and may write "F&B.SilkS".
            named += sorted(SILK_LAYERS) if name in ("*.SilkS", "F&B.SilkS") else [name]
        return next((name for name in named if name in SILK_LAYERS), named[0] if named else default)

    def zone(item: list, location: str) -> None:
        # A zone fill is solid unless its mode says otherwise: a solid fill prints its area; a hatched fill prints strips
        # at its hatch thickness, a line; any other mode prints at a width the check cannot read.
        fill = sexpr.child(item, "fill")
        mode = sexpr.child(fill, "mode") if fill is not None else None
        kind = str(mode[1]) if mode is not None and len(mode) > 1 else "solid"
        if kind == "solid":
            return
        if kind == "hatch":
            thickness = sexpr.child(fill, "hatch_thickness")
            stated = board_geometry.number(thickness, 1, "the silkscreen zone's hatch thickness") \
                if thickness is not None and len(thickness) > 1 else None
            line_width(location, stated, ", its hatch")
            return
        unmeasured(location, f"is a zone filled in the mode {kind}, whose printed width the check cannot read")

    def judge(item: list, footprint: Optional[list]) -> None:
        kind = str(item[0])
        on = layer_of(item)
        if on not in SILK_LAYERS:
            return
        location = place(item, footprint, on)
        if kind in SILK_SHAPES:
            if not silk_filled(item):
                line_width(location, stroke_width(item), "")
        elif kind in SILK_TEXTS:
            if silk_body(item).strip():
                text(item, footprint, location)
            if kind.endswith("_text_box"):
                border = sexpr.child(item, "border")
                if border is None or len(border) < 2 or str(border[1]) != "no":
                    line_width(location, stroke_width(item), ", its border")
        elif kind == SILK_DIMENSION:
            style = sexpr.child(item, "style")
            thickness = sexpr.child(style, "thickness") if style is not None else None
            stated = board_geometry.number(thickness, 1, "the silkscreen dimension's thickness") \
                if thickness is not None and len(thickness) > 1 else None
            line_width(location, stated, ", its lines and arrows")
            for value in sexpr.children(item, "gr_text"):
                if silk_body(value).strip() and layer_of(value, on) in SILK_LAYERS:
                    text(value, footprint, place(value, footprint, layer_of(value, on)))
        elif kind == SILK_TABLE:
            for part, flags in (("border", ("external", "header")), ("separators", ("rows", "cols"))):
                drawn = sexpr.child(item, part)
                if drawn is not None and any(bare_flag(drawn, flag) for flag in flags):
                    line_width(location, stroke_width(drawn), f", its {part}")
            for cell in sexpr.children(sexpr.child(item, "cells") or [], "table_cell"):
                if silk_body(cell).strip() and layer_of(cell, on) in SILK_LAYERS:
                    text(cell, footprint, place(cell, footprint, layer_of(cell, on)))
        elif kind in SILK_AREAS:
            zone(item, location)
        else:
            unmeasured(location, f"is a {kind}, whose printed width and height the check cannot read")

    for item in tree:
        if not isinstance(item, list) or not item:
            continue
        if str(item[0]) == "footprint":
            for drawn in item:
                if isinstance(drawn, list) and drawn:
                    judge(drawn, item)
        else:
            judge(item, None)
    return found


#: How far one character of a reference designator's text advances, as a share of the font's width size. KiCad draws
#: designators in its stroke font, whose capitals and digits advance about 0.6 of the size; that is the figure the
#: text box is built on, so a long name's extent grows with its character count.
TEXT_ADVANCE = 0.6
#: How much nearer another part's courtyard than its own a designator's text must stand to count as nearer the other
#: part, in mm. The box is an estimate, so a gap that differs by less than this is a tie and is not judged.
TEXT_NEARER = 0.1
#: How far a text box may reach into a courtyard before the designator counts as inside it, in mm. A stroke that
#: touches the courtyard line, or stands over it by no more than the rounding of the box's estimate, is not inside.
TEXT_REACH = 0.05


def text_box(footprint: list, node: list, name: str) -> Optional[Tuple[list, str]]:
    """The box a reference designator's text covers on the board, as four corners, and the layer it is on.

    The box is estimated from the text, not drawn from the font: its length is
    the character count times TEXT_ADVANCE times the font's width size, and
    its height the font's height size, both widened by the stroke thickness.
    It is turned to the text's angle, which the file writes as the board's,
    and placed about the text's anchor by its justification (centred on the
    anchor when none is written; a mirrored text exchanges left and right),
    the justification measured along the text's own directions. The box
    returned is the axes-aligned box about that turned rectangle. The anchor is moved to the board
    as the footprint is, so a footprint turned on the board carries its text
    with it. None when the text has no position.
    """
    at = sexpr.child(node, "at")
    if at is None or len(at) < 3:
        return None
    effects = sexpr.child(node, "effects") or []
    font = sexpr.child(effects, "font") or []
    size = sexpr.child(font, "size")
    thickness = sexpr.child(font, "thickness")
    width_size = board_geometry.number(size, 1, f"the text of {name}") if size is not None and len(size) > 2 else 1.0
    height_size = board_geometry.number(size, 2, f"the text of {name}") if size is not None and len(size) > 2 else 1.0
    line = board_geometry.number(thickness, 1, f"the text of {name}") if thickness is not None and len(thickness) > 1 else 0.15
    length = len(str(footprint_text(node))) * TEXT_ADVANCE * width_size + line
    height = height_size + line
    angle = board_geometry.number(at, 3, f"the text of {name}") if len(at) > 3 else 0.0
    words = {str(word) for item in sexpr.children(effects, "justify") for word in item[1:]}
    before, after = ("right", "left") if "mirror" in words else ("left", "right")
    along = length / 2 if before in words else -length / 2 if after in words else 0.0
    across = height / 2 if "top" in words else -height / 2 if "bottom" in words else 0.0
    # The text's own directions on the board: along its line, and down its page. Positive angles turn it counter-clockwise
    # as the board is seen, which is the way the board's y axis (pointing down) makes (cos, -sin).
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    run, down = (cos, -sin), (sin, cos)
    place = board_geometry.placement(footprint, f"the footprint {name}")
    anchor = board_geometry.placed(board_geometry.xy(at, f"the text of {name}"), place)
    centre = (anchor[0] + along * run[0] + across * down[0], anchor[1] + along * run[1] + across * down[1])
    reach_x = (abs(run[0]) * length + abs(down[0]) * height) / 2
    reach_y = (abs(run[1]) * length + abs(down[1]) * height) / 2
    layer = sexpr.child(node, "layer")
    return ([(centre[0] - reach_x, centre[1] - reach_y), (centre[0] + reach_x, centre[1] - reach_y),
             (centre[0] + reach_x, centre[1] + reach_y), (centre[0] - reach_x, centre[1] + reach_y)],
            str(layer[1]) if layer is not None and len(layer) > 1 else "")


def footprint_text(node: list) -> str:
    return str(node[2]) if len(node) > 2 else ""


def arc_points(item: list, what: str) -> List[Tuple[float, float]]:
    """Points along an arc drawn by its start, mid and end points, from its start through its mid to its end.

    The arc is the circle through the three points, sampled every 5 degrees,
    so a box about the points reaches as far as the arc does. A straight
    arc (three points in a line) has none beyond its own.
    """
    a, m, e = (board_geometry.xy(sexpr.child(item, key), what) for key in ("start", "mid", "end"))
    d = 2 * (a[0] * (m[1] - e[1]) + m[0] * (e[1] - a[1]) + e[0] * (a[1] - m[1]))
    if abs(d) < 1e-9:
        return []
    ux = ((a[0] ** 2 + a[1] ** 2) * (m[1] - e[1]) + (m[0] ** 2 + m[1] ** 2) * (e[1] - a[1]) + (e[0] ** 2 + e[1] ** 2) * (a[1] - m[1])) / d
    uy = ((a[0] ** 2 + a[1] ** 2) * (e[0] - m[0]) + (m[0] ** 2 + m[1] ** 2) * (a[0] - e[0]) + (e[0] ** 2 + e[1] ** 2) * (m[0] - a[0])) / d
    radius = math.dist((ux, uy), a)
    start, mid, end = (math.atan2(p[1] - uy, p[0] - ux) for p in (a, m, e))
    sweep_mid, sweep_end = (mid - start) % (2 * math.pi), (end - start) % (2 * math.pi)
    sweep = sweep_end if sweep_mid <= sweep_end else sweep_end - 2 * math.pi
    steps = max(2, int(abs(sweep) / math.radians(5)) + 1)
    return [(ux + radius * math.cos(start + sweep * i / steps), uy + radius * math.sin(start + sweep * i / steps)) for i in range(steps + 1)]


def courtyard(footprint: list, side: str, name: str) -> Optional[List[Tuple[float, float]]]:
    """A part's courtyard on one side of the board, as the box about its courtyard drawing, placed as the part is.

    The box is the part's drawing on `side`'s courtyard layer, taken as the
    four corners of the smallest box about it in the footprint's own axes
    and carried to the board with the footprint. None when the part draws no
    courtyard on that layer.
    """
    layer = f"{side}.CrtYd"
    points: List[Tuple[float, float]] = []
    for item in footprint:
        if not isinstance(item, list) or not item or str(item[0]) not in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
            continue
        on = sexpr.child(item, "layer")
        if on is None or len(on) < 2 or str(on[1]) != layer:
            continue
        for key in ("start", "end", "center", "mid"):
            node = sexpr.child(item, key)
            if node is not None:
                points.append(board_geometry.xy(node, f"the courtyard of {name}"))
        circle = sexpr.child(item, "center") if str(item[0]) == "fp_circle" else None
        if circle is not None and sexpr.child(item, "end") is not None:
            centre, edge = board_geometry.xy(circle, f"the courtyard of {name}"), board_geometry.xy(sexpr.child(item, "end"), f"the courtyard of {name}")
            reach = math.dist(centre, edge)
            points += [(centre[0] + dx * reach, centre[1] + dy * reach) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        if str(item[0]) == "fp_arc":
            points += arc_points(item, f"the courtyard of {name}")
        for group in sexpr.children(item, "pts"):
            points += [board_geometry.xy(point, f"the courtyard of {name}") for point in sexpr.children(group, "xy")]
    if not points:
        return None
    place = board_geometry.placement(footprint, f"the footprint {name}")
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    top, bottom = min(p[1] for p in points), max(p[1] for p in points)
    return [board_geometry.placed(corner, place) for corner in ((left, top), (right, top), (right, bottom), (left, bottom))]


def polygon_gap(one: List[Tuple[float, float]], other: List[Tuple[float, float]]) -> float:
    """How far apart two convex polygons stand, 0 when they touch or overlap."""
    if board_geometry.overlap_area(one, other) > 0 or any(board_geometry.within(p, other) for p in one) \
            or any(board_geometry.within(p, one) for p in other):
        return 0.0
    return min(board_geometry.segment_distance(a, b, c, d)
               for a, b in zip(one, one[1:] + one[:1]) for c, d in zip(other, other[1:] + other[:1]))


def designators_astray(design: Design, tree: list) -> List[Violation]:
    """Every reference designator whose text stands inside a part's courtyard, or nearer another part than its own.

    The text is the box text_box estimates, for a reference shown on the
    silkscreen of its footprint's side of the board; a hidden reference, or
    one on another layer, is left to the silkscreen rule. The parts it is held
    against are those with a courtyard drawn on the courtyard layer of the
    same side, the part's own included. The text is inside a courtyard when
    its box reaches into it by more than TEXT_REACH on every side of the
    overlap; it is nearer another part when the gap from its box to another
    part's courtyard is less than the gap to its own part's courtyard, which
    is 0 when the text is inside its own, by more than TEXT_NEARER. A part
    that draws no courtyard of its own is held to the first test only: a
    missing courtyard is another defect, and there is no gap to compare with.
    """
    footprints = []
    for footprint in sexpr.children(tree, "footprint"):
        name = board_geometry.reference(footprint)
        if name:
            footprints.append((name, footprint))
    found = []
    for name, footprint in footprints:
        node = next((item for item in sexpr.children(footprint, "property") if len(item) > 2 and str(item[1]) == "Reference"), None)
        if node is None:
            node = next((item for item in sexpr.children(footprint, "fp_text") if len(item) > 2 and str(item[1]) == "reference"), None)
        if node is None:
            continue
        if silk_hidden(node):
            continue
        text = text_box(footprint, node, name)
        if text is None or text[1] not in ("F.SilkS", "B.SilkS"):
            continue
        box, layer = text
        side = layer[0]
        shrunk_x = (min(p[0] for p in box) + TEXT_REACH, max(p[0] for p in box) - TEXT_REACH)
        shrunk_y = (min(p[1] for p in box) + TEXT_REACH, max(p[1] for p in box) - TEXT_REACH)
        core = [(shrunk_x[0], shrunk_y[0]), (shrunk_x[1], shrunk_y[0]), (shrunk_x[1], shrunk_y[1]), (shrunk_x[0], shrunk_y[1])]
        if shrunk_x[0] >= shrunk_x[1] or shrunk_y[0] >= shrunk_y[1]:
            core = box
        centre = (sum(p[0] for p in box) / 4, sum(p[1] for p in box) / 4)
        where = f"{name} at ({coordinate(centre[0])}, {coordinate(centre[1])}) mm"
        gaps = {}
        inside = []
        for other, held in footprints:
            yard = courtyard(held, side, other)
            if yard is None:
                continue
            gaps[other] = polygon_gap(box, yard)
            if board_geometry.overlap_area(core, yard) > 0 or any(board_geometry.within(p, yard) for p in core):
                inside.append(other)
        if inside:
            found.append(Violation(
                design.project, "designator_astray", where,
                f"MFG-9 each designator stands outside every part's courtyard, beside its own part: the text of {name} "
                f"stands inside the courtyard of {', '.join(inside)}; move it clear of every courtyard, beside {name}"))
            continue
        own = gaps.get(name)
        nearer = sorted((gap, other) for other, gap in gaps.items() if other != name and own is not None and gap < own - TEXT_NEARER)
        if nearer:
            found.append(Violation(
                design.project, "designator_astray", where,
                f"MFG-9 each designator stands outside every part's courtyard, beside its own part: the text of {name} "
                f"is {coordinate(nearer[0][0])} mm from the courtyard of {nearer[0][1]}, "
                f"nearer than the {coordinate(own)} mm from its own; move it beside {name}"))
    return found


def crowded_test_points(design: Design, tree: list, distance: float) -> List[Violation]:
    """Every test point whose pad stands nearer than `distance` to the courtyard of another part, on either side of the board.

    A test point is a part whose reference designator begins TP. The parts
    it is held against are every other footprint with a courtyard drawn on
    either side's courtyard layer; a part that draws none is skipped, as is
    the test point's own footprint. The pad is its copper's outline, and the
    courtyard the box courtyard() gives; a courtyard that is no box is
    over-covered, which can only fail a clean board too early.
    """
    table = board_geometry.net_table(tree)
    footprints = []
    for footprint in sexpr.children(tree, "footprint"):
        name = board_geometry.reference(footprint)
        if name:
            footprints.append((name, footprint))
    yards = []
    for other, held in footprints:
        for side in ("F", "B"):
            yard = courtyard(held, side, other)
            if yard is not None:
                yards.append((other, side, yard))
    found = []
    for name, footprint in footprints:
        if not name.startswith("TP"):
            continue
        for pad in board_geometry.footprint_pads(footprint, table):
            outline = pad.outline()
            nearest = [(polygon_gap(outline, yard), other, side) for other, side, yard in yards if other != name]
            if not nearest:
                continue
            gap, other, side = min(nearest)
            if gap < distance:
                found.append(Violation(
                    design.project, "test_point_courtyard", f"{pad.name()} at ({coordinate(pad.centre[0])}, {coordinate(pad.centre[1])}) mm",
                    f"TEST-5 a test pad stands at least TEST_COURTYARD_MM from the courtyard of any part: the pad of test "
                    f"point {name} is {coordinate(gap)} mm from the {side}.CrtYd courtyard of {other}, where "
                    f"TEST_COURTYARD_MM requires {coordinate(distance)} mm; move {name} or {other} until the gap is "
                    f"{coordinate(distance)} mm or more"))
    return found


#: How many fiducials each side of the board that carries assembled surface-mount parts needs.
FIDUCIALS_PER_SIDE = 3
#: How much nearer pad one a silkscreen graphic must stand than any other pad to count as marking it, and how far a
#: silkscreen drawing may differ from its image under a symmetry of the pads and still count as unchanged, in mm.
MARK_MARGIN = 0.05
#: How far apart two pads' centres and extents may be, in mm, and still be one pad's image under a symmetry.
PAD_MATCH = 0.01
#: The silkscreen graphics that can mark a pin; text, the designator included, is not one.
MARK_ITEMS = ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly")
#: Pin names that say a part has a direction: the pair a diode or an electrolytic capacitor is named for.
POLAR_PAIRS = (({"a", "anode"}, {"k", "cathode"}), ({"+", "plus", "pos"}, {"-", "−", "minus", "neg"}))
#: How a footprint's side is written on its own layer.
SILKSCREEN = {"F.Cu": "F.SilkS", "B.Cu": "B.SilkS"}


def fiducial_pads(footprint: list) -> int:
    """How many of a footprint's pads carry KiCad's global fiducial pad property."""
    return sum(1 for pad in sexpr.children(footprint, "pad")
               if any(len(prop) > 1 and str(prop[1]) == "pad_prop_fiducial_glob" for prop in sexpr.children(pad, "property")))


def missing_fiducials(design: Design, tree: list) -> List[Violation]:
    """Every side of the board that carries surface-mount parts and holds fewer than FIDUCIALS_PER_SIDE fiducials.

    A fiducial is a pad with the global fiducial pad property, counted on the
    side its footprint sits on. A side carries surface-mount parts when it
    holds a footprint with the surface-mount attribute that is not a fiducial
    and is not left out of the position file, which the assembler places from;
    a test point left out of it does not make a side count.
    """
    counts = {"F.Cu": 0, "B.Cu": 0}
    parts = {"F.Cu": 0, "B.Cu": 0}
    for footprint in sexpr.children(tree, "footprint"):
        layer = sexpr.child(footprint, "layer")
        side = str(layer[1]) if layer is not None and len(layer) > 1 else "F.Cu"
        if side not in counts:
            continue
        found = fiducial_pads(footprint)
        counts[side] += found
        attributes = sexpr.child(footprint, "attr") or []
        if not found and "smd" in attributes and "exclude_from_pos_files" not in attributes:
            parts[side] += 1
    violations = []
    for side, name in (("F.Cu", "front"), ("B.Cu", "back")):
        if parts[side] and counts[side] < FIDUCIALS_PER_SIDE:
            violations.append(Violation(
                design.project, "side_fiducials", f"the {name} side ({side})",
                f"MFG-10 each side with assembled surface-mount parts carries at least {FIDUCIALS_PER_SIDE} fiducials: the {name} side "
                f"has {parts[side]} surface-mount parts and {counts[side]} fiducials; add {FIDUCIALS_PER_SIDE - counts[side]} "
                f"or more footprints on {side} with a pad carrying the global fiducial property, so the machine can find the board"))
    return violations


def judge_fiducials(design: Design, tree: list, record: str, statement: Optional[dict], today: datetime.date,
                    accepted: Optional[List[str]] = None) -> List[Violation]:
    """The side_fiducials lines of the layout, less those the board rules record's signed assembler_fiducials statement covers.

    With no statement every line stands. A statement that is not signed (accepted_by a placeholder or blank,
    accepted_on not a date or later than today) excuses nothing, and each line stands with that said. A signed
    statement takes every side's line and gives `accepted` a report line for each; a signed statement on a board
    whose sides lack no fiducial excuses nothing and fails as stale.
    """
    lines = missing_fiducials(design, tree)
    if statement is None:
        return lines
    where = f"{record} assembler_fiducials"
    unsigned = entry_unsigned(statement, None, today)
    if unsigned is not None:
        return [Violation(line.design, line.rule, line.location,
                          f"{line.message}; {where} excuses nothing, {unsigned}; the owner signs the statement")
                for line in lines]
    if not lines:
        return [Violation(design.project, "side_fiducials", where,
                          f"{where} states that the assembler supplies the fiducials, but no side of the board that "
                          "carries assembled surface-mount parts lacks them, so the statement excuses nothing and is "
                          "stale; remove it")]
    if accepted is not None:
        for line in lines:
            accepted.append("ACCEPTED | " + " | ".join(clean(field) for field in (
                design.project, "side_fiducials", where,
                f"{line.location}: {line.message}; the owner accepts that the assembler supplies the fiducials: "
                f"{statement['reason'].strip()} (source {statement['source'].strip()}; accepted by "
                f"{statement['accepted_by'].strip()} on {iso_date(statement['accepted_on']).isoformat()})")))
    return []


# --- Assembly tooling holes ---------------------------------------------------------

#: The rules the tooling-hole judgements are reported under: the declaration, count, form, placement and statement; and the
#: copper near a hole on a layer.
TOOLING_RULE = "tooling_holes"
TOOLING_CLEARANCE_RULE = "tooling_hole_clearance"
#: A footprint is a tooling hole when its library item name contains this, as a mounting hole is recognised by its name; no
#: other footprint is one, whatever its hole.
TOOLING_NAME = "Tooling"
#: How far a tooling hole's figure may differ from the published one, in mm.
TOOLING_TOLERANCE = 0.0005
#: The four corners of the board outline's box, each as the side of its width and the side of its height.
CORNERS = {("west", "north"): "north-west", ("east", "north"): "north-east", ("west", "south"): "south-west",
           ("east", "south"): "south-east"}
#: The corner pairs that are diagonally opposite.
DIAGONALS = (frozenset({"north-west", "south-east"}), frozenset({"north-east", "south-west"}))


class ToolingHole(NamedTuple):
    """One tooling-hole footprint of a layout: its reference, where its hole is, its drill and what is wrong with its form."""

    reference: str
    centre: Tuple[float, float]
    drill: Optional[float]
    defects: List[str]


def is_tooling(footprint: list) -> bool:
    """Whether a footprint is a tooling hole: its library item name contains TOOLING_NAME."""
    return len(footprint) > 1 and TOOLING_NAME in str(footprint[1]).split(":")[-1]


def tooling_footprints(tree: list) -> List[list]:
    """Every footprint of the layout whose library item name contains TOOLING_NAME, in the layout's order."""
    return [footprint for footprint in sexpr.children(tree, "footprint") if is_tooling(footprint)]


def empty_hole_pad(pad: list) -> bool:
    """Whether a pad is an empty hole: non-plated (np_thru_hole) with a round drill and a pad no larger than it, so no copper ring."""
    if len(pad) < 4 or str(pad[2]) != "np_thru_hole":
        return False
    drill_node, size = sexpr.child(pad, "drill"), sexpr.child(pad, "size")
    if drill_node is None or size is None or len(size) < 3:
        return False
    sizes = [item for item in drill_node[1:] if not isinstance(item, list)]
    if len(sizes) != 1 or "oval" in map(str, sizes):
        return False
    try:
        drill = float(sizes[0])
        return all(abs(float(size[index]) - drill) <= TOOLING_TOLERANCE for index in (1, 2))
    except (TypeError, ValueError):
        return False


def is_copperless_tooling(footprint: list) -> bool:
    """Whether a footprint named as a tooling hole is one in fact: it has pads and every one is an empty hole (empty_hole_pad).

    Only such a footprint is left out of the copper items, the fixings and KiCad's mounting-hole and creepage lines. A
    footprint with Tooling in its name and a plated pad, or a pad with a copper ring, is an ordinary part there, so no
    measure of Mains is blind to it; the tooling-hole form rule still fails it on a board that declares the economic service.
    """
    pads = sexpr.children(footprint, "pad")
    return is_tooling(footprint) and bool(pads) and all(empty_hole_pad(pad) for pad in pads)


def tooling_references(tree: list) -> List[str]:
    """The references of the layout's copperless tooling-hole footprints: the one set every exclusion is drawn from."""
    return [reference for reference in (board_geometry.reference(footprint) for footprint in tooling_footprints(tree)
                                        if is_copperless_tooling(footprint)) if reference]


def copperless_holes(tree: list) -> List[str]:
    """The references of the footprints whose pads are not copper items of the layout: the fixings and the tooling holes."""
    return sorted(set(hole_footprints(tree)) | set(tooling_references(tree)))


#: The footprint a KiCad item text names as owning a pad, as "NPTH pad of H5", "NPTH pad 1 [/NET] of H5" or "Pad 1 of H5 on F.Cu".
PAD_OWNER = re.compile(r"\bpad\b.* of (\S+?)(?: on \S+)?\s*(?:@.*)?$", re.IGNORECASE)


def without_tooling_lines(tree: list, entries: Sequence[dict]) -> List[dict]:
    """KiCad's lines with those that name the pad of a copperless tooling hole (tooling_references) left out.

    A copperless tooling hole is no fixing and carries no copper, so a mounting-hole or
    creepage test that takes its pad for an item is measuring an empty hole;
    the tooling-hole rules hold it.
    """
    named = set(tooling_references(tree))
    if not named:
        return list(entries)

    def of_tooling(item: dict) -> bool:
        found = PAD_OWNER.search(item.get("description", ""))
        return found is not None and found.group(1) in named

    return [entry for entry in entries if not any(of_tooling(item) for item in entry.get("items") or [])]


def effective_mask_expansion(tree: list, footprint: list, pad: list) -> float:
    """The solder-mask expansion KiCad applies to a pad: its own margin, else its footprint's, else the board setup's."""
    for node, what in ((pad, "a pad"), (footprint, "a footprint")):
        margin = sexpr.child(node, "solder_mask_margin")
        if margin is not None and len(margin) > 1:
            return board_geometry.number(margin, 1, f"the solder-mask margin of {what} of a tooling hole")
    setup = sexpr.child(tree, "setup")
    margin = sexpr.child(setup, "pad_to_mask_clearance") if setup is not None else None
    return board_geometry.number(margin, 1, "the board setup's pad-to-mask clearance") if margin is not None and len(margin) > 1 else 0.0


def tooling_hole(tree: list, footprint: list, figures: Optional[ToolingFigures]) -> ToolingHole:
    """A tooling-hole footprint read: where its hole is and every way its form misses the specification.

    It conforms when it has exactly one pad, non-plated (np_thru_hole), circular with a round drill, the pad's size the drill's
    so it carries no copper ring, the drill the published diameter and the solder-mask expansion the published figure, each
    within TOOLING_TOLERANCE. Where `figures` is None only what needs no published figure is judged.
    """
    name = board_geometry.reference(footprint) or "?"
    what = f"the tooling hole {name}"
    at = board_geometry.placement(footprint, what)
    pads = sexpr.children(footprint, "pad")
    if len(pads) != 1:
        return ToolingHole(name, (at[0], at[1]), None,
                           [f"it has {len(pads)} pads where a tooling hole has exactly one"])
    pad = pads[0]
    centre = board_geometry.placed(board_geometry.xy(sexpr.child(pad, "at"), what), at)
    defects: List[str] = []
    if len(pad) < 4 or str(pad[2]) != "np_thru_hole":
        defects.append(f"its pad is {pad[2] if len(pad) > 2 else 'of no type'}, where a tooling hole's is non-plated (np_thru_hole)")
    if len(pad) < 4 or str(pad[3]) != "circle":
        defects.append(f"its pad is {pad[3] if len(pad) > 3 else 'of no shape'}, where a tooling hole's is circular")
    drill_node = sexpr.child(pad, "drill")
    drill: Optional[float] = None
    if drill_node is None:
        defects.append("its pad has no drill")
    else:
        sizes = [item for item in drill_node[1:] if not isinstance(item, list)]
        if "oval" in map(str, sizes) or len(sizes) != 1:
            defects.append("its drill is oval, where a tooling hole's is round")
        else:
            drill = board_geometry.number(drill_node, 1, what)
        if sexpr.child(drill_node, "offset") is not None:
            defects.append("its drill is offset from the pad, where a tooling hole's is centred in it")
    size = sexpr.child(pad, "size")
    if size is None or len(size) < 3:
        defects.append("its pad has no size")
    elif drill is not None:
        width, height = board_geometry.number(size, 1, what), board_geometry.number(size, 2, what)
        if abs(width - drill) > TOOLING_TOLERANCE or abs(height - drill) > TOOLING_TOLERANCE:
            defects.append(f"its pad is {width:g} by {height:g} mm round a {drill:g} mm drill, where a tooling hole's pad is the "
                           "drill's size, so that no copper ring is left")
    if figures is not None:
        if drill is not None and abs(drill - figures.diameter) > TOOLING_TOLERANCE:
            defects.append(f"its drill is {drill:g} mm, where the assembler publishes {figures.diameter:g} mm")
        expansion = effective_mask_expansion(tree, footprint, pad)
        if abs(expansion - figures.mask_expansion) > TOOLING_TOLERANCE:
            defects.append(f"its solder-mask expansion is {expansion:g} mm, where the assembler publishes {figures.mask_expansion:g} mm "
                           "(read as KiCad applies it: the pad's margin, else the footprint's, else the board setup's)")
    return ToolingHole(name, centre, drill, defects)


def board_outline(tree: list) -> Optional[board_geometry.Loop]:
    """The closed line of the outline layer that encloses the most area, or None where the layout draws none."""
    loops = board_geometry.edge_loops(tree)
    return max(loops, key=board_geometry.Loop.area) if loops else None


def tooling_corner(centre: Tuple[float, float], bounds: Tuple[float, float, float, float]) -> Optional[str]:
    """The corner of the outline's box a hole is in the region of, or None. The corner is the one nearest the hole's centre, and
    the region is within a quarter of the box's width across and a quarter of its height up or down from it."""
    left, top, right, bottom = bounds
    side = ("west" if centre[0] <= (left + right) / 2 else "east", "north" if centre[1] <= (top + bottom) / 2 else "south")
    corner_x = left if side[0] == "west" else right
    corner_y = top if side[1] == "north" else bottom
    if abs(centre[0] - corner_x) <= (right - left) / 4 and abs(centre[1] - corner_y) <= (bottom - top) / 4:
        return CORNERS[side]
    return None


def inside_outline(hole: ToolingHole, outline: board_geometry.Loop) -> bool:
    """Whether a tooling hole's whole drill lies inside the board outline, or on it."""
    return hole.drill is not None and all(board_geometry.on_or_within(point, outline.points)
                                          for point in board_geometry.disc(hole.centre, hole.drill / 2))


def tooling_hole_clearance(design: Design, tree: list, fills, project: dict, figures: Optional[ToolingFigures]) -> List[Violation]:
    """Every tooling hole whose edge stands nearer than the clearance to copper of any net, on any copper layer.

    The clearance is the larger of the board setup's copper-to-hole clearance (min_hole_clearance) and the assembler's published
    solder-mask expansion; the copper is every pad, track, via and pour fill (as KiCad has refilled it) of the layout, measured
    from the hole's edge, the hole's own pad left out. A breach on an inner layer is the assembler's missing isolation ring; a
    board with no inner layer is judged on its outer ones. It applies to every tooling-hole footprint of every board, whatever
    assembly service the board declares, since a drilled hole is drilled whatever the service.
    """
    footprints = tooling_footprints(tree)
    if not footprints:
        return []
    stack = copper_layers(tree)
    held = {board_geometry.reference(footprint) for footprint in footprints}
    pieces = copper_pieces(tree, stack, [pad for pad in board_geometry.pads(tree) if pad.reference not in held], fills)
    setting_value = setting(project, "board", "design_settings", "rules", "min_hole_clearance")
    base = float(setting_value) if isinstance(setting_value, (int, float)) and not isinstance(setting_value, bool) else 0.0
    found = []
    for footprint in footprints:
        hole = tooling_hole(tree, footprint, figures)
        if hole.drill is None:
            continue
        mask = figures.mask_expansion if figures is not None else max(
            effective_mask_expansion(tree, footprint, sexpr.children(footprint, "pad")[0]), 0.0)
        required = max(base, mask)
        edge = board_geometry.disc(hole.centre, hole.drill / 2)
        nearest: Dict[Tuple[str, str, str], Tuple[float, Piece]] = {}
        for piece in pieces:
            left, top, right, bottom = piece.bounds
            if (left > hole.centre[0] + hole.drill / 2 + required or right < hole.centre[0] - hole.drill / 2 - required
                    or top > hole.centre[1] + hole.drill / 2 + required or bottom < hole.centre[1] - hole.drill / 2 - required):
                continue
            gap = min(board_geometry.polygon_distance(edge, other) for other in piece.polygons)
            if gap >= required - ROUNDING:
                continue
            for layer in (name for name in piece.layers if name in stack):
                key = (layer, piece.net, piece.kind)
                if key not in nearest or gap < nearest[key][0]:
                    nearest[key] = (gap, piece)
        for (layer, net, kind), (gap, piece) in sorted(nearest.items()):
            inner = layer not in ("F.Cu", "B.Cu")
            found.append(Violation(
                design.project, TOOLING_CLEARANCE_RULE, f"{design.layout} {hole.reference}; {kind} of {net or NO_NET} on {layer}",
                f"the tooling hole {hole.reference} has a {kind} of net {net or NO_NET} {gap:.3f} mm from its edge on {layer}, inside "
                f"the {required:g} mm that is the larger of the board setup's copper-to-hole clearance and the assembler's solder-mask "
                f"expansion" + (f"; {layer} is an inner layer, so the hole is missing its isolation ring there" if inner else "")
                + "; clear the copper from the hole on every layer, or move the hole"))
    return found


def tooling_lacks(holes: Sequence[ToolingHole], outline: board_geometry.Loop, figures: ToolingFigures) -> List[str]:
    """What the tooling holes lack of the specification's count and placement, one line each; empty for a conforming set.

    A hole is counted when its form conforms and it lies inside the outline; it must also be in a corner region. More holes than
    the page's most fails, and so does a set without two in diagonally opposite corners.
    """
    lacks: List[str] = []
    counted: List[ToolingHole] = []
    corners: Set[str] = set()
    for hole in holes:
        if hole.defects or not inside_outline(hole, outline):
            continue
        corner = tooling_corner(hole.centre, outline.bounds)
        if corner is None:
            lacks.append(f"the tooling hole {hole.reference} at ({coordinate(hole.centre[0])}, {coordinate(hole.centre[1])}) mm is "
                         "in no corner region of the board: its centre is not within a quarter of the outline's width and a "
                         "quarter of its height of a corner")
            continue
        counted.append(hole)
        corners.add(corner)
    if len(holes) > figures.max_count:
        lacks.append(f"the board carries {len(holes)} tooling holes, more than the {figures.max_count} the assembler asks for")
    if len(counted) < figures.min_count:
        lacks.append(f"the board carries {len(counted)} conforming tooling holes in corner regions, fewer than the "
                     f"{figures.min_count} the assembler asks for")
    elif not any(pair <= corners for pair in DIAGONALS):
        lacks.append("no two of the board's tooling holes are in diagonally opposite corners"
                     + (f" (they are in the {', '.join(sorted(corners))} corner{'s' if len(corners) != 1 else ''})" if corners else ""))
    return lacks


def judge_tooling_holes(design: Design, tree: list, record: str, service: str, limits: Optional[Limits],
                        statement: Optional[dict], today: datetime.date, accepted: Optional[List[str]] = None,
                        read: Optional[List[Tuple[str, str, str]]] = None) -> List[Violation]:
    """The tooling-hole declaration, count, form, placement and signed statement of one design.

    Only a board declaring the economic assembly service is held to the assembler's specification: its manufacturer limits
    record must state the published figures; it must carry two or three tooling holes, each conforming and inside the outline,
    each in a corner region and two in diagonally opposite corners; and its holes' lack is taken only by a signed
    assembler_tooling_holes statement, which is then reported as ACCEPTED. A statement on a board whose holes conform, or on
    one that does not declare the economic service, fails. A hole whose form is wrong is never excused.
    """
    where = f"{record} assembler_tooling_holes"
    if service != "economic":
        if statement is None:
            return []
        return [Violation(design.project, TOOLING_RULE, where,
                          f"{where} states that the order relies on the assembler adding tooling holes, but the board declares the "
                          f"assembly service {service}, where only the economic service asks for them, so the statement is "
                          "misplaced; remove it")]
    figures = limits.tooling if limits is not None else None
    found: List[Violation] = []
    if limits is not None and figures is None:
        found.append(Violation(design.project, TOOLING_RULE, limits.record,
                               f"the board declares the economic assembly service and {limits.record} states no assembly_tooling_holes, "
                               "the assembler's published diameter, solder-mask expansion and count; add the mapping, each figure "
                               "with its citation of the dated prose manufacturer record"))
    if figures is None:
        return found
    if read is not None:
        read.append(("MFG-13 tooling holes", f"{limits.record} assembly_tooling_holes",
                     f"{figures.min_count} or {figures.max_count} non-plated holes of {figures.diameter:g} mm with a "
                     f"{figures.mask_expansion:g} mm solder-mask expansion, in opposite corners; source {figures.source}, read on "
                     f"{figures.read_on.isoformat()}"))
    holes = [tooling_hole(tree, footprint, figures) for footprint in tooling_footprints(tree)]
    outline = board_outline(tree)
    if outline is None:
        return found + [Violation(design.project, TOOLING_RULE, design.layout,
                                  f"the layout draws no board outline on {board_geometry.OUTLINE_LAYER}, so the tooling holes' "
                                  "place in the board cannot be judged; draw the outline")]
    for hole in holes:
        for defect in hole.defects:
            found.append(Violation(design.project, TOOLING_RULE, f"{design.layout} {hole.reference}",
                                   f"the tooling hole {hole.reference} is malformed: {defect}; no statement excuses a malformed hole"))
        if not hole.defects and not inside_outline(hole, outline):
            found.append(Violation(design.project, TOOLING_RULE, f"{design.layout} {hole.reference}",
                                   f"the tooling hole {hole.reference} is not wholly inside the board outline; move it in"))
    lacks = tooling_lacks(holes, outline, figures)
    if not lacks:
        if statement is not None:
            found.append(Violation(design.project, TOOLING_RULE, where,
                                   f"{where} states that the order relies on the assembler adding tooling holes, but the board "
                                   "carries a conforming set, so the statement excuses nothing and is stale; remove it"))
        return found
    if statement is None:
        return found + [Violation(design.project, TOOLING_RULE, design.layout,
                                  f"MFG-13 {lack}; add tooling holes to the assembler's specification, or have the owner sign an "
                                  "assembler_tooling_holes statement in the board rules record") for lack in lacks]
    unsigned = entry_unsigned(statement, None, today)
    if unsigned is not None:
        return found + [Violation(design.project, TOOLING_RULE, design.layout,
                                  f"MFG-13 {lack}; {where} excuses nothing, {unsigned}; the owner signs the statement")
                        for lack in lacks]
    if accepted is not None:
        accepted.append("ACCEPTED | " + " | ".join(clean(field) for field in (
            design.project, TOOLING_RULE, where,
            f"{'; '.join(lacks)}; the owner accepts that the assembler adds the tooling holes: {statement['reason'].strip()} "
            f"(source {statement['source'].strip()}; accepted by {statement['accepted_by'].strip()} on "
            f"{iso_date(statement['accepted_on']).isoformat()})")))
    return found


def assembly_scope(design: Design, record: str, service: str, positions: Optional[Dict[str, Dict[str, str]]]) -> List[Violation]:
    """A board declaring the assembly service none that its parts specification has the assembler fit a part to.

    The declaration cannot leave the tooling-hole rules' scope while the specification gives a fitted position fitted_by
    assembler, so each such position fails, named.
    """
    if service != "none" or not positions:
        return []
    return [Violation(design.project, TOOLING_RULE, f"{record} assembly.service",
                      f"the board declares the assembly service none but its parts specification gives the position {reference} "
                      "fitted_by assembler, so an assembler fits it; declare the service the order uses, or have the owner "
                      "fit the part")
            for reference, entry in sorted(positions.items())
            if entry.get("fitted_by") == "assembler" and entry.get("fitted") != NOT_FITTED]


def schematic_parts(netlist: list) -> Dict[str, Tuple[str, List[str]]]:
    """Each part of KiCad's netlist by reference: the library item name of its symbol, and the name of each pin it has."""
    symbols: Dict[str, str] = {}
    for group in walk(netlist, "components"):
        for comp in sexpr.children(group, "comp"):
            ref, source = sexpr.child(comp, "ref"), sexpr.child(comp, "libsource")
            part = sexpr.child(source, "part") if source is not None else None
            if ref is not None and len(ref) > 1:
                symbols[str(ref[1])] = str(part[1]) if part is not None and len(part) > 1 else ""
    names: Dict[str, List[str]] = {ref: [] for ref in symbols}
    for pins in schematic_pin_nodes(netlist).values():
        for pin in pins:
            names.setdefault(pin.ref, []).extend(name.lower() for name in pin.names())
    return {ref: (symbols.get(ref, ""), names[ref]) for ref in names}


def is_polarised(footprint: list, pads: List["board_geometry.Pad"], symbol: str, pin_names: List[str]) -> bool:
    """Whether a part has a direction: pins named for anode and cathode or plus and minus, a polarised capacitor's
    symbol, or three pads on distinct nets. A footprint of pads on one net, or of non-plated holes alone, is left out;
    a plated pad, through-hole or surface-mount, makes it a candidate."""
    if len({pad.net for pad in pads}) < 2:
        return False
    nodes = sexpr.children(footprint, "pad")
    if nodes and all(len(node) > 2 and str(node[2]) == "np_thru_hole" for node in nodes):
        return False
    if symbol.startswith("C_Polarized"):
        return True
    if any(first & set(pin_names) and second & set(pin_names) for first, second in POLAR_PAIRS):
        return True
    return len({pad.net for pad in pads if pad.net}) >= 3


def silkscreen_segments(footprint: list, layer: str, name: str) -> List[List[Tuple[float, float]]]:
    """The footprint's own graphics on `layer`, as polylines on the board; text is not among them."""
    place = board_geometry.placement(footprint, f"the footprint {name}")
    what = f"the silkscreen of {name}"
    lines = []
    for item in footprint:
        if not isinstance(item, list) or not item or str(item[0]) not in MARK_ITEMS:
            continue
        on = sexpr.child(item, "layer")
        if on is None or len(on) < 2 or str(on[1]) != layer:
            continue
        kind = str(item[0])
        if kind == "fp_line":
            line = [board_geometry.xy(sexpr.child(item, "start"), what), board_geometry.xy(sexpr.child(item, "end"), what)]
        elif kind == "fp_rect":
            (x1, y1), (x2, y2) = (board_geometry.xy(sexpr.child(item, key), what) for key in ("start", "end"))
            line = [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
        elif kind == "fp_circle":
            centre, edge = (board_geometry.xy(sexpr.child(item, key), what) for key in ("center", "end"))
            radius = math.dist(centre, edge)
            line = [(centre[0] + radius * math.cos(2 * math.pi * i / 64), centre[1] + radius * math.sin(2 * math.pi * i / 64))
                    for i in range(65)]
        elif kind == "fp_arc":
            line = arc_points(item, what)
        else:
            line = [board_geometry.xy(point, what) for group in sexpr.children(item, "pts") for point in sexpr.children(group, "xy")]
            if line:
                line.append(line[0])
        if len(line) > 1:
            lines.append([board_geometry.placed(point, place) for point in line])
    return lines


def polyline_gap(line: List[Tuple[float, float]], outline: List[Tuple[float, float]]) -> float:
    """How far a polyline stands from a pad's convex outline, 0 where it touches or enters it."""
    if any(board_geometry.within(point, outline) for point in line):
        return 0.0
    return min(board_geometry.segment_distance(a, b, c, d)
               for a, b in zip(line, line[1:]) for c, d in zip(outline, outline[1:] + outline[:1]))


def along(lines: List[List[Tuple[float, float]]], step: float = 0.1) -> List[Tuple[float, float]]:
    """Points along the polylines no further than `step` mm apart, their ends included."""
    points = []
    for line in lines:
        for a, b in zip(line, line[1:]):
            pieces = max(1, int(math.dist(a, b) / step) + 1)
            points += [(a[0] + (b[0] - a[0]) * i / pieces, a[1] + (b[1] - a[1]) * i / pieces) for i in range(pieces)]
        points.append(line[-1])
    return points


def drawn_the_same(one: List[List[Tuple[float, float]]], other: List[List[Tuple[float, float]]]) -> bool:
    """Whether two drawings lie within MARK_MARGIN of each other, every point of each near some stroke of the other."""
    def covered(points, lines):
        return all(min(board_geometry.distance_to_segment(point, a, b) for line in lines for a, b in zip(line, line[1:]))
                   <= MARK_MARGIN for point in points)
    if not one or not other:
        return not one and not other
    return covered(along(one), other) and covered(along(other), one)


def pad_symmetries(pads: List["board_geometry.Pad"], firsts: List["board_geometry.Pad"]) -> list:
    """The turns and reflections about the pads' centre that map the pads onto themselves in position, size and shape
    while moving the pads `firsts` off themselves, each as a function of a board point. Only those fixing the centre can map a set onto itself,
    so each is found by sending the pad furthest from it to each pad as far from it, by rotation and by reflection."""
    cx = sum(pad.centre[0] for pad in pads) / len(pads)
    cy = sum(pad.centre[1] for pad in pads) / len(pads)
    anchor = max(pads, key=lambda pad: math.dist(pad.centre, (cx, cy)))
    reach = math.dist(anchor.centre, (cx, cy))
    if reach < PAD_MATCH:
        return []
    start = math.atan2(anchor.centre[1] - cy, anchor.centre[0] - cx)

    def make(kind: str, angle: float):
        cos, sin = math.cos(angle), math.sin(angle)
        if kind == "turn":
            return lambda p: (cx + (p[0] - cx) * cos - (p[1] - cy) * sin, cy + (p[0] - cx) * sin + (p[1] - cy) * cos)
        return lambda p: (cx + (p[0] - cx) * cos + (p[1] - cy) * sin, cy + (p[0] - cx) * sin - (p[1] - cy) * cos)

    found = []
    for target in pads:
        if abs(math.dist(target.centre, (cx, cy)) - reach) > PAD_MATCH:
            continue
        end = math.atan2(target.centre[1] - cy, target.centre[0] - cx)
        for kind, angle in (("turn", end - start), ("mirror", end + start)):
            image = make(kind, angle)
            if all(any(math.dist(image(pad.centre), other.centre) <= PAD_MATCH and pad.shape == other.shape
                       and all(abs(a - b) <= PAD_MATCH for a, b in zip(image_box(image, pad), other.box()))
                       for other in pads) for pad in pads) \
                    and not all(any(math.dist(image(one.centre), other.centre) <= PAD_MATCH for other in firsts) for one in firsts):
                found.append(image)
    return found


def plated_holes(footprint: list) -> list:
    """Each plated pad's hole as (position, drill sizes smallest first, long axis or None): the pad's own `at` point placed on
    the board with no drill offset, the drill's diameters, and for an oval drill the unit vector of its long axis as the pad lies."""
    name = board_geometry.reference(footprint)
    what = f"a pad of the footprint {name or '?'}"
    at = board_geometry.placement(footprint, what)
    holes = []
    for node in sexpr.children(footprint, "pad"):
        if len(node) > 2 and str(node[2]) == "np_thru_hole":
            continue
        own = sexpr.child(node, "at")
        point = board_geometry.placed(board_geometry.xy(own, what), at)
        angle = board_geometry.number(own, 3, what) if len(own) > 3 else 0.0
        drill = sexpr.child(node, "drill")
        sizes = [float(value) for value in (drill or [])[1:] if not isinstance(value, list) and str(value) != "oval"]
        axis = None
        if drill is not None and len(drill) > 1 and str(drill[1]) == "oval" and len(sizes) > 1 and abs(sizes[0] - sizes[1]) > PAD_MATCH:
            axis = board_geometry.turned((1.0, 0.0) if sizes[0] > sizes[1] else (0.0, 1.0), angle)
        holes.append((point, tuple(sorted(sizes[:2])), axis))
    return holes


def distinct_holes(holes: list) -> list:
    """`holes` with each hole kept once: two pads drawn at one hole, in position, drill sizes and, for an oval drill, long
    axis, are one hole, so a repeated pad does not move the centre of the pattern."""
    def alike(one, other) -> bool:
        if math.dist(one[0], other[0]) > PAD_MATCH or any(abs(a - b) > PAD_MATCH for a, b in zip(one[1], other[1])):
            return False
        if (one[2] is None) != (other[2] is None):
            return False
        return one[2] is None or abs(one[2][0] * other[2][1] - one[2][1] * other[2][0]) <= PAD_MATCH
    kept: list = []
    for hole in holes:
        if not any(alike(hole, other) for other in kept):
            kept.append(hole)
    return kept


def hole_turns(holes: list) -> list:
    """The turns other than the identity about the centre of `holes` that map them onto themselves in position and drill,
    each as a function of a board point. A hole is its position, its drill's sizes and, for an oval drill, the direction of
    its long axis; the pad's copper is not compared, and reflections do not count since a placed part cannot be mirrored."""
    holes = distinct_holes(holes)
    cx = sum(hole[0][0] for hole in holes) / len(holes)
    cy = sum(hole[0][1] for hole in holes) / len(holes)
    anchor = max(holes, key=lambda hole: math.dist(hole[0], (cx, cy)))
    reach = math.dist(anchor[0], (cx, cy))
    if reach < PAD_MATCH:
        return []
    start = math.atan2(anchor[0][1] - cy, anchor[0][0] - cx)

    def make(angle: float):
        cos, sin = math.cos(angle), math.sin(angle)
        return lambda p: (cx + (p[0] - cx) * cos - (p[1] - cy) * sin, cy + (p[0] - cx) * sin + (p[1] - cy) * cos)

    def same(image, hole, other) -> bool:
        if math.dist(image(hole[0]), other[0]) > PAD_MATCH or any(abs(a - b) > PAD_MATCH for a, b in zip(hole[1], other[1])):
            return False
        if (hole[2] is None) != (other[2] is None):
            return False
        if hole[2] is None:
            return True
        turned_axis = tuple(a - b for a, b in zip(image((hole[0][0] + hole[2][0], hole[0][1] + hole[2][1])), image(hole[0])))
        return abs(turned_axis[0] * other[2][1] - turned_axis[1] * other[2][0]) <= PAD_MATCH

    found = []
    for target in holes:
        if abs(math.dist(target[0], (cx, cy)) - reach) > PAD_MATCH:
            continue
        image = make(math.atan2(target[0][1] - cy, target[0][0] - cx) - start)
        if all(any(same(image, hole, other) for other in holes) for hole in holes) \
                and any(math.dist(image(hole[0]), hole[0]) > PAD_MATCH for hole in holes):
            found.append(image)
    return found


def no_first_pin_reason(footprint: list, pads: List["board_geometry.Pad"]) -> str:
    """Why a polarised part with no pad numbered 1 is not excused from having a first pin, or '' when its holes key it:
    every plated pad is through-hole, one plated pad is named, the holes lie at two or more positions and no turn but the identity
    maps them onto themselves in position and drill."""
    plated = [node for node in sexpr.children(footprint, "pad") if not (len(node) > 2 and str(node[2]) == "np_thru_hole")]
    if any(len(node) < 3 or str(node[2]) != "thru_hole" for node in plated):
        return "its pads are surface-mount"
    if not any(str(node[1]).strip() for node in plated if len(node) > 1):
        return "none of its pads is named"
    holes = plated_holes(footprint)
    if not any(math.dist(one[0], other[0]) > PAD_MATCH for one in holes for other in holes):
        return "its holes fix no orientation"
    if hole_turns(holes):
        return "its holes map onto themselves when turned"
    return ""


def image_box(image, pad: "board_geometry.Pad") -> Tuple[float, float, float, float]:
    """The box about a pad's outline once `image` has carried it: (left, top, right, bottom)."""
    corners = [image(point) for point in pad.outline()]
    return (min(p[0] for p in corners), min(p[1] for p in corners), max(p[0] for p in corners), max(p[1] for p in corners))


def unmarked_pins(design: Design, tree: list, parts: Dict[str, Tuple[str, List[str]]]) -> List[Violation]:
    """Every polarised part whose first pin is not marked on the silkscreen of its own side.

    The first pin is the pad numbered 1. It is marked when a graphic of the
    footprint on its side's silkscreen stands nearer its copper than every other
    pad's by more than MARK_MARGIN, and the footprint's silkscreen is not
    unchanged by any symmetry of its pads that moves that pad. A polarised
    part with no pad numbered 1 has no first pin to mark, and fails with the
    reason, unless every plated pad is through-hole, one plated pad is named, its
    holes lie at two or more positions and no turn but the identity maps them
    onto themselves in position and drill, in which case its holes fix its
    orientation and it needs no mark. The size and shape of the copper are not
    compared.
    """
    table = board_geometry.net_table(tree)
    found = []
    for footprint in sexpr.children(tree, "footprint"):
        name = board_geometry.reference(footprint)
        if not name:
            continue
        pads = board_geometry.footprint_pads(footprint, table)
        symbol, pin_names = parts.get(name, ("", []))
        if not is_polarised(footprint, pads, symbol, pin_names):
            continue
        layer = sexpr.child(footprint, "layer")
        side = str(layer[1]) if layer is not None and len(layer) > 1 else "F.Cu"
        silk = SILKSCREEN.get(side, "F.SilkS")
        firsts = [pad for pad in pads if pad.number == "1"]
        if not firsts:
            reason = no_first_pin_reason(footprint, pads)
            if not reason:
                continue
            at = board_geometry.placement(footprint, f"the footprint {name}")
            found.append(Violation(
                design.project, "polarity_mark", f"{name} at ({coordinate(at[0])}, {coordinate(at[1])}) mm",
                f"a polarised part marks its first pin on the silkscreen: {name} has no pad numbered 1, so it has no first pin "
                f"to mark, and its holes do not excuse that: {reason}; number its first pad 1 and mark it"))
            continue
        first = firsts[0]
        others = [pad for pad in pads if pad.number != "1"]
        lines = silkscreen_segments(footprint, silk, name)
        marked = False
        for line in lines:
            toward = min(polyline_gap(line, one.outline()) for one in firsts)
            away = min((polyline_gap(line, other.outline()) for other in others), default=math.inf)
            if toward < away - MARK_MARGIN:
                marked = True
                break
        where = f"{name} pad 1 at ({coordinate(first.centre[0])}, {coordinate(first.centre[1])}) mm"
        if not marked:
            why = (f"it has no graphic on {silk} nearer pad 1 than every other pad by more than {coordinate(MARK_MARGIN)} mm"
                   if lines else f"it draws nothing on {silk}")
            found.append(Violation(
                design.project, "polarity_mark", where,
                f"a polarised part marks its first pin on the silkscreen of its own side: {name} is not marked at pad 1, {why}; "
                f"draw a line, arc, circle or polygon on {silk} of {name}'s footprint that stands nearest pad 1 (text is no mark)"))
            continue
        for image in pad_symmetries(pads, firsts):
            moved = [[image(point) for point in line] for line in lines]
            if drawn_the_same(lines, moved):
                found.append(Violation(
                    design.project, "polarity_mark", where,
                    f"a polarised part marks its first pin on the silkscreen of its own side: the silkscreen of {name} looks the same "
                    "when its pads are turned or reflected onto themselves so that pad 1 moves, so it marks nothing; "
                    f"draw the mark of pad 1 on {silk} so that it breaks that symmetry"))
                break
    return found


def entry_declaration(design: Design, entry: Optional[str], ahead: Set[str], mains: Set[str]) -> List[Violation]:
    """What contradicts the MAINS_ENTRY declaration of a design that declares mains present.

    `ahead` is the nets of the layout in the Mains_Entry class and `mains` those
    in the Mains class. A declaration that is not present or none is reported
    where it is read; present needs a net in the class, and every net in it is
    also in Mains; none needs no net in it.
    """
    where = f"{design.project} text_variables.MAINS_ENTRY"
    found = []
    if entry == "present" and not ahead:
        found.append(Violation(design.project, "mains_declaration", design.layout,
                               "MAINS_ENTRY is present but no net on the layout is in the Mains_Entry net class, so the "
                               "creepage ahead of the fuse would apply to nothing; assign each net ahead of the entry "
                               "fuse to Mains_Entry as well as Mains"))
    if entry == "none" and ahead:
        found.append(Violation(design.project, "mains_declaration", where,
                               f"MAINS_ENTRY is none but the layout puts {', '.join(sorted(ahead))} in the Mains_Entry net "
                               "class; set MAINS_ENTRY to present, or take them out of Mains_Entry"))
    if entry == "present":
        for net in sorted(ahead - mains):
            found.append(Violation(design.project, "mains_declaration", f"{design.layout} net {net}",
                                   f"net {net} is in the Mains_Entry net class but not in the Mains class; every net ahead "
                                   "of the entry fuse is a mains net, so assign it to Mains as well"))
    return found


def mains_pairs(design: Design, record: str, signed: Signed, mains: Set[str], entry: Set[str],
                footprints: Dict[str, list]) -> List[Violation]:
    """What the layout contradicts in the mains_to_mains mapping it is held to: the entry fuse and the nets held at reinforced.

    Where the design declares a Mains_Entry class (`entry` is not empty),
    entry_fuse must name a reference of the layout with a pad on a net of that
    class and a pad on a net of the Mains class outside it, the two sides of a
    fuse at the mains entry. A design that declares none has no mains entry of
    its own, so its entry fuse is a part of another board and is not held to
    this layout. Each net of a held_at_reinforced pair must be in the Mains
    class of the layout.
    """
    held = signed.mains_to_mains
    if held is None:
        return []
    found = []
    if entry and held["entry_fuse"] not in footprints:
        found.append(Violation(design.project, "separation_basis", f"{record} mains_to_mains.entry_fuse",
                               f"mains_to_mains.entry_fuse is '{held['entry_fuse']}', which is no reference on the layout "
                               f"({', '.join(sorted(footprints)) or 'it has none'}); name the entry fuse's reference"))
    elif entry:
        nets = {net_of(pad) for pad in sexpr.children(footprints[held["entry_fuse"]], "pad")}
        if not (nets & entry) or not (nets & (mains - entry)):
            found.append(Violation(design.project, "separation_basis", f"{record} mains_to_mains.entry_fuse",
                                   f"mains_to_mains.entry_fuse is '{held['entry_fuse']}', whose pads stand on "
                                   f"{', '.join(sorted(n or '(no net)' for n in nets)) or 'no net'}; the entry fuse has one pad on a "
                                   "Mains_Entry net and one on a Mains net outside that class, so name the fuse "
                                   "between them"))
    for index, pair in enumerate(held["held_at_reinforced"]):
        for net in pair:
            if net not in mains:
                found.append(Violation(design.project, "mains_declaration", f"{record} mains_to_mains.held_at_reinforced[{index}]",
                                       f"the pair held at reinforced names {net}, which is not in the Mains net class of the "
                                       "layout; a pair across a device that defeats a safety function is of two Mains-class "
                                       "nets, so name the nets or put them in Mains"))
    return found


# --- The owner's accepted spacing exceptions ------------------------------------


#: The pair of the record each rule the check appends for a spacing shortfall holds; a net pair held at reinforced is
#: in none of them, so a shortfall there stays an ordinary violation whatever an entry says.
EXCEPTION_RULES = {SIGNED_RULE: "mains_to_low_voltage", LAYER_SHORTFALL_RULE: "mains_to_low_voltage",
                   MAINS_TO_MAINS_RULE: "mains_to_mains",
                   TERMINAL_RULE: "mains_to_mains", AHEAD_OF_FUSE_RULE: "mains_to_mains"}
#: KiCad's own text of the rule and its figure in a clearance or creepage violation.
RULE_FIGURE = re.compile(r"\(rule '([^']*)' (?:clearance|creepage) ([0-9.]+) mm")
#: A pad as KiCad's report describes it, and a net as it writes one between square brackets. KiCad writes a through-hole
#: pad as "PTH pad 2 [/net] of J1" and a surface-mount one as "Pad 2 [/net] of T1 on F.Cu"; the check's own report follows
#: either with " @ (x, y) mm". A pad of no name is written with its net alone, and the net may itself hold brackets.
REPORTED_PAD = re.compile(r"\bpad (?:(\S+) (?:\[.*\] )?|\[.*\] )of (\S+)(?: on \S+)?\s*(?:@|$)", re.IGNORECASE)
REPORTED_NET = re.compile(r"\[(.*)\]")
#: The name of the board's plated-hole spacing rule in its rules file, and KiCad's own text of that rule and its figure in a
#: hole_to_hole violation.
PLATED_HOLE_RULE = "Plated hole spacing"
HOLE_RULE_FIGURE = re.compile(r"\(rule '([^']*)' min ([0-9.]+) mm")


class Shortfall:
    """One clearance or creepage violation the layout rule check reports under a rule the check appends, with the items it is between."""

    def __init__(self, entry: dict, pair: str, rule_figure: float, items: List[dict]):
        self.entry = entry
        self.pair = pair
        self.kind = entry["type"]
        self.figure = rule_figure
        distance = DISTANCE_REPORTED.search(entry.get("description", ""))
        self.measured = float(distance.group(1)) if distance else 0.0
        self.items = items
        self.texts = [item.get("description", "") for item in items]

    def key(self) -> tuple:
        return (self.pair, self.kind, self.measured, tuple(sorted(self.texts)))

    def is_item(self, token: str, as_pad: bool, text: str) -> bool:
        if as_pad:
            found = REPORTED_PAD.search(text)
            return found is not None and f"{found.group(2)}.{found.group(1)}" == token
        found = REPORTED_NET.search(text)
        return found is not None and found.group(1) == token

    def pads(self) -> Optional[List[Tuple[str, float, float]]]:
        """The pad each of the two items is, as (reference designator, x, y) in mm from KiCad's own report, or None where an item is no pad."""
        found = []
        for item in self.items:
            pad = REPORTED_PAD.search(item.get("description", ""))
            where = item.get("pos") or {}
            if pad is None or not all(isinstance(where.get(axis), (int, float)) for axis in ("x", "y")):
                return None
            found.append((pad.group(2), float(where["x"]), float(where["y"])))
        return found

    def nets(self, names: Set[str]) -> Optional[Tuple[str, str]]:
        """The net each of the two items stands on as KiCad's report writes it, or None where an item names none.

        The longest net of the layout written between square brackets in the
        item's text is the net; a text that holds none of them is read for its
        bracketed text, which is then a net the layout lacks or '<no net>'.
        """
        found = []
        for text in self.texts:
            written = [name for name in names if f"[{name}]" in text]
            if written:
                found.append(max(written, key=len))
                continue
            bracketed = REPORTED_NET.search(text)
            if bracketed is None:
                return None
            found.append(bracketed.group(1))
        return (found[0], found[1]) if len(found) == 2 else None

    def lies_between_lists(self, names: Set[str], first: Set[str], second: Set[str]) -> bool:
        """Whether the two items stand on different nets, one in each set (in either order)."""
        nets = self.nets(names)
        if nets is None or nets[0] == nets[1]:
            return False
        return (nets[0] in first and nets[1] in second) or (nets[1] in first and nets[0] in second)

    def lies_between(self, tokens: List[Tuple[str, bool]]) -> bool:
        if len(self.texts) != 2:
            return False
        first, second = self.texts
        (a, a_pad), (b, b_pad) = tokens
        return ((self.is_item(a, a_pad, first) and self.is_item(b, b_pad, second))
                or (self.is_item(a, a_pad, second) and self.is_item(b, b_pad, first)))


class Judged:
    """What the accepted exceptions make of the shortfalls a layout rule check reported."""

    def __init__(self):
        self.violations: List[Violation] = []
        #: The report lines of the exceptions accepted, each as ACCEPTED | design | rule | entry | what.
        self.accepted: List[str] = []
        #: The reported violations an entry judged, accepted or failed, which are no longer ordinary violations.
        self.consumed: Set[int] = set()


def reported_shortfalls(violations: Sequence[dict]) -> List[Shortfall]:
    found = []
    for entry in violations:
        if entry.get("type") == PLATED_HOLE_CONSTRAINT:
            reported = HOLE_RULE_FIGURE.search(entry.get("description", ""))
            if reported is not None and reported.group(1) == PLATED_HOLE_RULE and len(entry.get("items") or []) == 2:
                found.append(Shortfall(entry, SAME_CONNECTOR_PAIR, float(reported.group(2)), entry["items"]))
            continue
        if entry.get("type") not in EXCEPTION_CONSTRAINTS:
            continue
        reported = RULE_FIGURE.search(entry.get("description", ""))
        pair = EXCEPTION_RULES.get(reported.group(1)) if reported else None
        if pair is not None and len(entry.get("items") or []) == 2:
            found.append(Shortfall(entry, pair, float(reported.group(2)), entry["items"]))
    return found


def entry_unsigned(entry: dict, record_day: Optional[datetime.date], today: datetime.date) -> Optional[str]:
    """Why an entry's own acceptance is no acceptance, or None when it is signed as the record is, and no later than it."""
    acceptor = entry.get("accepted_by")
    if not isinstance(acceptor, str) or not acceptor.strip():
        return f"accepted_by is {acceptor!r}, where it names who accepted the exception"
    if is_placeholder(acceptor):
        return f"accepted_by '{acceptor}' is a placeholder, not the identity of whoever accepted the exception"
    day = iso_date(entry.get("accepted_on"))
    if day is None:
        return f"accepted_on {entry.get('accepted_on')!s} is not a valid calendar date written as YYYY-MM-DD"
    if day > today:
        return f"accepted_on {day.isoformat()} is later than today ({today.isoformat()})"
    if record_day is not None and day > record_day:
        return (f"accepted_on {day.isoformat()} is later than the record's own accepted_on {record_day.isoformat()}, which "
                "covers the exceptions it holds; the record needs a fresh acceptance")
    return None


def plated_pad_centres(footprint: list) -> List[Tuple[float, float]]:
    """The centre of each plated through-hole pad of a footprint as the layout places it, in mm."""
    name = board_geometry.reference(footprint)
    what = f"a pad of the footprint {name or '?'}"
    at = board_geometry.placement(footprint, what)
    return [board_geometry.placed(board_geometry.xy(sexpr.child(node, "at"), what), at)
            for node in sexpr.children(footprint, "pad") if len(node) > 2 and str(node[2]) == "thru_hole"]


def band_rows(basis: dict) -> List[Tuple[Fraction, dict]]:
    """The record's functional table rows that give a band figure, as (working voltage, row figure), lowest voltage first.

    A band row is of insulation functional, at the conductors (location conductor
    or none), at the record's own pollution degree and material group, and states
    a positive working voltage. The voltage is taken from the record's text, never
    through floating point.
    """
    rows = []
    for row in basis.get("table_rows") or []:
        inputs, figure = (row.get("inputs"), row.get("figure")) if isinstance(row, dict) else (None, None)
        if not isinstance(inputs, dict) or not isinstance(figure, dict):
            continue
        if (inputs.get("insulation") != "functional" or inputs.get("location", "conductor") != "conductor"
                or inputs.get("pollution_degree") is None or inputs.get("pollution_degree") != basis.get("pollution_degree")
                or inputs.get("material_group") is None or inputs.get("material_group") != basis.get("material_group")
                or not positive_number(inputs.get("working_voltage_v"))):
            continue
        rows.append((Fraction(str(inputs["working_voltage_v"])), figure))
    return sorted(rows, key=lambda row: row[0])


def band_figure(basis: dict, figure_key: str, volts) -> Optional[Fraction]:
    """The creepage_mm or clearance_mm the record's band rows give for a working voltage, or None where they give none.

    The figure of the row at that voltage; the lowest row's figure below it;
    between two adjacent rows their linear interpolation rounded up to 0.1 mm,
    worked in decimal exactly; and none above the highest row. A row that lacks
    `figure_key` is not one of the rows read, and two rows at one voltage give
    the larger figure.
    """
    volts = Fraction(str(volts))
    by_voltage: Dict[Fraction, Fraction] = {}
    for voltage, figure in band_rows(basis):
        if positive_number(figure.get(figure_key)):
            by_voltage[voltage] = max(by_voltage.get(voltage, Fraction(0)), Fraction(str(figure[figure_key])))
    if not by_voltage:
        return None
    voltages = sorted(by_voltage)
    if volts > voltages[-1]:
        return None
    if volts <= voltages[0]:
        return by_voltage[voltages[0]]
    for low, high in zip(voltages, voltages[1:]):
        if volts == high:
            return by_voltage[high]
        if low <= volts < high:
            value = by_voltage[low] + (by_voltage[high] - by_voltage[low]) * (volts - low) / (high - low)
            return Fraction(math.ceil(value * 10), 10)
    return None


def net_pair_entry_problem(entry: dict, basis: dict) -> Optional[str]:
    """Why a net-pair entry's working voltage and accepted distance are not ones the record's band rows allow, or None.

    This reads only the entry and the record, never a layout. The working voltage
    stands at or below the record's and the highest band row; the accepted
    distance is at least LEAST_EXCEPTION_MM, at least the band clearance for the
    voltage, and, for creepage, at least the band creepage for it as well. A band
    figure the rows do not give fails the entry.
    """
    volts, accepted = entry["working_voltage_v"], Fraction(str(entry["accepted_mm"]))
    held = basis_voltage(basis.get("working_voltage"))
    if held is None:
        return "the record states no working voltage, so the entry's working voltage has nothing to be held below"
    rows = band_rows(basis)
    above = []
    if Fraction(str(volts)) > Fraction(str(held)):
        above.append(f"working_voltage_v {volts:g} V is above the record's working voltage {held:g} V")
    if not rows or Fraction(str(volts)) > rows[-1][0]:
        above.append(f"working_voltage_v {volts:g} V is above the highest functional band row of the record"
                     f"{f' ({float(rows[-1][0]):g} V)' if rows else ', which holds none'}, so there is no band figure to hold it to")
    if above:
        return "; ".join(above)
    if accepted < Fraction(str(LEAST_EXCEPTION_MM)):
        return f"accepted_mm {entry['accepted_mm']:g} mm is below {LEAST_EXCEPTION_MM:g} mm, the least distance an exception may accept"
    figures = {}
    for key in ("clearance_mm", "creepage_mm") if entry["constraint"] == "creepage" else ("clearance_mm",):
        figures[key] = band_figure(basis, key, volts)
        if figures[key] is None:
            return f"the record's functional band rows give no {key} for {volts:g} V, so the entry has no band figure to be held to"
    for key, figure in figures.items():
        if accepted < figure:
            name = key.split("_")[0]
            return (f"accepted_mm {entry['accepted_mm']:g} mm is below the band {name} {float(figure):g} mm the record gives for "
                    f"{volts:g} V; creepage is never accepted below the clearance of the pair, and neither below its band figure")
    return None


def judge_net_pair(judged: Judged, index: int, entry: dict, record: str, design: Design, shortfalls: Sequence[Shortfall],
                   names: Set[str], mains: Optional[Set[str]], held_pairs: Sequence[Sequence[str]], basis: dict,
                   record_day: Optional[datetime.date], today: datetime.date) -> None:
    """One net-pair entry judged against the mains_to_mains shortfalls the layout rule check reported.

    A shortfall of the entry's constraint whose two items stand on different nets,
    one in each of the entry's lists (both in nets_a where nets_b is omitted), is
    accepted when the distance KiCad reported is no less than accepted_mm and
    failed, naming the entry, when it is less. The entry fails when it is unsigned,
    lists a net the layout lacks or one outside the Mains class, states a working
    voltage or distance the record's band rows refuse, lists both nets of a pair
    held at reinforced on opposite sides, relaxes no figure a shortfall it covers
    was held to, or covers no shortfall another entry has not already taken. Where
    the Mains class is unknown every entry fails.
    """
    where = f"{record} accepted_exceptions[{index}]"
    label = f"accepted_exceptions[{index}]"

    def fail(message: str) -> None:
        judged.violations.append(Violation(design.project, "spacing_exception", where, f"{label} {message}"))

    unsigned = entry_unsigned(entry, record_day, today)
    if unsigned is not None:
        fail(f"is not an acceptance, so it excuses nothing: {unsigned}")
        return
    first = list(entry["nets_a"])
    second = list(entry.get("nets_b") or first)
    listed = first + [net for net in second if net not in first]
    absent = [net for net in listed if net not in names]
    if absent:
        fail(f"lists {', '.join(absent)}, which the layout lacks as a net; list the nets of the layout, or remove the entry")
        return
    if mains is None:
        fail("cannot be judged: the layout's Mains net class could not be resolved, so no net it lists can be told to be a mains net")
        return
    outside = [net for net in listed if net not in mains]
    if outside:
        fail(f"lists {', '.join(outside)}, which is not in the Mains net class, so the entry could excuse a pair spanning "
             "mains and low voltage; list only Mains nets, or remove the entry")
        return
    problem = net_pair_entry_problem(entry, basis)
    if problem is not None:
        fail(f"is refused: {problem}; state a working voltage and accept a distance the record's band rows allow, or remove the entry")
        return
    for one, other in held_pairs:
        if (one in first and other in second) or (other in first and one in second):
            fail(f"lists {one} and {other} on opposite sides, the pair held at reinforced across the open contact, which no "
                 "exception excuses; list them apart, or remove the entry")
            return
    nets_text = f"[{', '.join(first)}] and [{', '.join(second)}]"
    covered = [found for found in shortfalls
               if found.pair == "mains_to_mains" and found.kind == entry["constraint"] and id(found.entry) not in judged.consumed
               and found.lies_between_lists(names, set(first), set(second))]
    if not covered:
        fail(f"covers mains_to_mains {entry['constraint']} between {nets_text}, where the layout rule check reports no shortfall "
             "of it that another entry has not taken; remove the exception, or restore the geometry it excused")
        return
    accepted = float(entry["accepted_mm"])
    figure = max(found.figure for found in covered)
    if accepted >= figure:
        fail(f"accepts {accepted:g} mm, which is not below the {figure:g} mm figure the shortfall it covers was held to, so it "
             "relaxes nothing; accept a smaller distance, or remove it")
        return
    seen: Set[tuple] = set()
    taken: List[Shortfall] = []
    for found in covered:
        judged.consumed.add(id(found.entry))
        if found.key() in seen:
            continue
        seen.add(found.key())
        if found.measured >= accepted:
            taken.append(found)
        else:
            fail(f"accepts mains_to_mains {entry['constraint']} between {nets_text} down to {accepted:g} mm, and the layout "
                 f"leaves {found.measured:g} mm between {' and '.join(found.nets(names) or ('?', '?'))} "
                 f"({'; '.join(found.texts)}), below it; move the items apart, or the owner accepts a smaller distance")
    if taken:
        band = band_figure(basis, f"{entry['constraint']}_mm", entry["working_voltage_v"])
        covers = "; ".join(f"{' and '.join(found.texts)} at {found.measured:g} mm" for found in taken)
        judged.accepted.append(
            "ACCEPTED | " + " | ".join(clean(field) for field in (
                design.project, "spacing_exception", where,
                f"accepted exception: net pair mains_to_mains {entry['constraint']} between {nets_text}: {len(taken)} of "
                f"{len(seen)} shortfalls covered, narrowest {min(found.measured for found in taken):g} mm, accepted down to "
                f"{accepted:g} mm against the signed {figure:g} mm; working voltage {entry['working_voltage_v']:g} V, band "
                f"{float(band):g} mm; reason: {entry['reason']}; bounded by: {entry['bounded_by']}; item pairs covered: {covers}")))


def judge_same_connector(judged: Judged, index: int, entry: dict, record: str, design: Design, tree: list,
                         shortfalls: Sequence[Shortfall]) -> None:
    """One same_connector_pins entry judged against the plated-hole shortfalls the layout rule check reported.

    A shortfall between two pads of the entry's connector whose centres, as
    KiCad's report places them, stand pitch_mm apart is accepted when the
    distance KiCad reported between the hole edges is no less than accepted_mm
    and failed, naming the entry, when it is less. The entry fails when the
    layout lacks its connector or places it without two plated pads pitch_mm
    apart, when it is no less than the figure the plated-hole rule held for the
    shortfalls it covers, or when it covers none that another entry has not taken.
    """
    where = f"{record} accepted_exceptions[{index}]"
    label = f"accepted_exceptions[{index}]"
    connector, pitch, accepted = entry["connector"], float(entry["pitch_mm"]), float(entry["accepted_mm"])

    def fail(message: str) -> None:
        judged.violations.append(Violation(design.project, "spacing_exception", where, f"{label} {message}"))

    def at_pitch(one: Tuple[float, float], other: Tuple[float, float]) -> bool:
        return abs(math.dist(one, other) - pitch) <= PITCH_TOLERANCE_MM + 1e-9

    footprint = board_footprints(tree).get(connector)
    if footprint is None:
        fail(f"names the connector {connector}, which the layout lacks; name a connector of the layout, or remove the entry")
        return
    centres = plated_pad_centres(footprint)
    if not any(at_pitch(one, other) for position, one in enumerate(centres) for other in centres[position + 1:]):
        fail(f"names the connector {connector}, which the layout places without two plated pads {pitch:g} mm apart; correct "
             "pitch_mm, or remove the entry")
        return
    covered = []
    for found in shortfalls:
        if found.pair != SAME_CONNECTOR_PAIR or id(found.entry) in judged.consumed:
            continue
        pads = found.pads()
        if pads is not None and all(pad[0] == connector for pad in pads) and at_pitch(pads[0][1:], pads[1][1:]):
            covered.append(found)
    if not covered:
        fail(f"covers the plated holes of {connector} at {pitch:g} mm pitch, where the layout rule check reports no shortfall "
             "of them; remove the exception, or restore the geometry it excused")
        return
    figure = max(found.figure for found in covered)
    if accepted >= figure:
        fail(f"accepts {accepted:g} mm, which is not below the {figure:g} mm the plated-hole rule holds, so it relaxes nothing; "
             "accept a smaller distance, or remove it")
        return
    seen: Set[tuple] = set()
    for found in covered:
        judged.consumed.add(id(found.entry))
        if found.key() in seen:
            continue
        seen.add(found.key())
        names = " and ".join(f"{connector}.{REPORTED_PAD.search(text).group(1) or ''}" for text in found.texts)
        if found.measured >= accepted:
            judged.accepted.append(
                "ACCEPTED | " + " | ".join(clean(field) for field in (
                    design.project, "spacing_exception", where,
                    f"accepted exception: plated-hole spacing of connector {connector} at {pitch:g} mm pitch between {names} "
                    f"({'; '.join(found.texts)}) measures {found.measured:g} mm, accepted down to {accepted:g} mm against the "
                    f"plated-hole rule's {found.figure:g} mm; reason: {entry['reason']}; bounded by: {entry['bounded_by']}")))
        else:
            fail(f"accepts the plated-hole spacing of connector {connector} at {pitch:g} mm pitch between {names} down to "
                 f"{accepted:g} mm, and the layout leaves {found.measured:g} mm ({'; '.join(found.texts)}), below it; move the "
                 "holes apart, or the owner accepts a smaller distance")


def judge_exceptions(design: Design, record: str, signed: Signed, violations: Sequence[dict], tree: list,
                     today: datetime.date, mains: Optional[Set[str]] = None, extra: Sequence[Shortfall] = ()) -> Judged:
    """Each spacing shortfall the layout rule check reported, judged against the signed accepted_exceptions of the record.

    A shortfall between the one pair of items an entry's between lists, for the
    entry's pair and constraint, is accepted when the distance KiCad reported is
    no less than the entry's accepted_mm and failed, naming the entry, when it
    is less; any other shortfall is left to be an ordinary violation. An entry
    fails when it is unsigned or dated after the record's acceptance, names a pad
    or net the layout lacks, relaxes no figure that a shortfall it covers was
    held to, or covers no shortfall that another entry has not already taken.
    """
    judged = Judged()
    entries = signed.exceptions
    if not entries:
        return judged
    pads = {f"{reference}.{pad[1]}" for reference, footprint in board_footprints(tree).items()
            for pad in sexpr.children(footprint, "pad") if len(pad) > 1}
    nets = layout_nets(tree)
    record_day = iso_date(signed.basis.get("accepted_on"))
    shortfalls = reported_shortfalls(violations) + list(extra)

    def fail(index: int, message: str) -> None:
        judged.violations.append(Violation(design.project, "spacing_exception", f"{record} accepted_exceptions[{index}]",
                                           f"accepted_exceptions[{index}] {message}"))

    for index, entry in enumerate(entries):
        if NET_PAIR_FORM_KEY in entry:
            continue
        unsigned = entry_unsigned(entry, record_day, today)
        if unsigned is not None:
            fail(index, f"is not an acceptance, so it excuses nothing: {unsigned}")
            continue
        if entry["pair"] == SAME_CONNECTOR_PAIR:
            judge_same_connector(judged, index, entry, record, design, tree, shortfalls)
            continue
        tokens = [(token, token in pads) for token in entry["between"]]
        absent = [token for token, as_pad in tokens if not as_pad and token not in nets]
        if absent:
            fail(index, f"names {', '.join(absent)}, which the layout has neither as a pad (reference designator, dot and pad "
                        "name) nor as a net; name an item of the layout, or remove the entry")
            continue
        covered = [found for found in shortfalls
                   if found.pair == entry["pair"] and found.kind == entry["constraint"] and found.lies_between(tokens)
                   and id(found.entry) not in judged.consumed]
        if not covered:
            fail(index, f"covers {entry['pair']} {entry['constraint']} between {entry['between'][0]} and {entry['between'][1]}, "
                        "where the layout rule check reports no shortfall; remove the exception, or restore the geometry "
                        "it excused")
            continue
        accepted = float(entry["accepted_mm"])
        if accepted >= max(found.figure for found in covered):
            fail(index, f"accepts {accepted:g} mm, which is not below the {max(found.figure for found in covered):g} mm figure "
                        "the shortfall it covers was held to, so it relaxes nothing; accept a smaller distance, or remove it")
            continue
        seen: Set[tuple] = set()
        for found in covered:
            judged.consumed.add(id(found.entry))
            if found.key() in seen:
                continue
            seen.add(found.key())
            if found.measured >= accepted:
                judged.accepted.append(
                    "ACCEPTED | " + " | ".join(clean(field) for field in (
                        design.project, "spacing_exception", f"{record} accepted_exceptions[{index}]",
                        f"accepted exception: {entry['pair']} {entry['constraint']} between {entry['between'][0]} and "
                        f"{entry['between'][1]} ({'; '.join(found.texts)}) measures {found.measured:g} mm, accepted down to "
                        f"{accepted:g} mm against the signed {found.figure:g} mm; reason: {entry['reason']}; bounded by: "
                        f"{entry['bounded_by']}")))
            else:
                fail(index, f"accepts {entry['pair']} {entry['constraint']} between {entry['between'][0]} and "
                            f"{entry['between'][1]} down to {accepted:g} mm, and the layout leaves {found.measured:g} mm "
                            f"({'; '.join(found.texts)}), below it; move the items apart, or the owner accepts a smaller distance")
    held_pairs = (signed.mains_to_mains or {}).get("held_at_reinforced") or []
    for index, entry in enumerate(entries):
        if NET_PAIR_FORM_KEY in entry:
            judge_net_pair(judged, index, entry, record, design, shortfalls, nets, mains, held_pairs, signed.basis,
                           record_day, today)
    return judged


# --- One design ----------------------------------------------------------------


def floorplan_region_rules(rules: Optional[List[list]]) -> Set[str]:
    """The names of the design's own floorplan region rules among its custom rules: each named for a region with
    ` region parts`, in the one form the floorplan's rules take, and nothing else a design's rules file holds."""
    found = set()
    for rule in rules or []:
        name = rule_name(rule)
        form = sole_rule_form(rule)
        constraints = [[str(part) for part in node] for node in sexpr.children(rule, "constraint")]
        if (name.endswith(FLOORPLAN_REGION_SUFFIX) and form is not None and FLOORPLAN_REGION_CONDITION.fullmatch(form)
                and constraints == [["constraint", "disallow", "footprint"]]):
            found.add(name)
    return found


class Places(NamedTuple):
    """The places of a design a workmanship acceptance may name: its nets, its parts by reference, and its text variables
    with the names of the silkscreen figures the check reads, each a figure a line's message names."""
    nets: Set[str]
    references: Set[str]
    figures: Set[str]
    regions: Set[str]


def in_scope(scope: str, line: Violation, places: Places) -> bool:
    """Whether a line falls in the scope of an entry: a net the line is on, a reference designator the line names, or a
    text variable (a figure the rule reads) the line's message names."""
    def named(text: str) -> bool:
        return re.search(rf"(?<![A-Za-z0-9_]){re.escape(scope)}(?![A-Za-z0-9_])", text) is not None

    on_net = line.location.startswith(f"net {scope}:") or f"[{scope}]" in line.location
    return ((scope in places.nets and on_net) or (scope in places.references and named(line.location))
            or (scope in places.figures and named(line.message)))


def acceptable_line(line: Violation, places: Places) -> bool:
    """Whether a line is one the workmanship acceptance record may accept: a line of a rule of the closed set, and of
    courtyards_overlap only a plain part-courtyard overlap and of items_not_allowed only a rule that is one of the
    design's own floorplan region rules, as its rules file holds them."""
    if line.rule not in ACCEPTABLE_WORKMANSHIP:
        return False
    if line.rule == "courtyards_overlap":
        return CUSTOM_RULE_LINE.search(line.message) is None
    if line.rule == "items_not_allowed":
        named = REPORTED_RULE_NAME.search(line.message)
        return named is not None and named.group(1) in places.regions
    return True


def judge_workmanship(design: Design, record: str, entries: Sequence[Tuple[int, dict]], found: Sequence[Violation],
                      places: Optional[Places], today: datetime.date, accepted: Optional[List[str]],
                      warned: Sequence[str] = ()) -> List[Violation]:
    """The lines of a design with the ones a signed entry of the workmanship acceptance record covers taken out and reported
    in `accepted`, and a violation added for each entry that fails.

    An entry covers the lines of its own rule inside its own scope, up to its count, in the order the check reports them.
    An entry that is unsigned or future dated, names a rule outside the closed set, names a place the design lacks, or that
    no line uses covers nothing and fails, as does an entry for a rule that `warned`, the classes a valid signed severity
    policy marks WARNING, names.
    """
    result: List[Violation] = []

    def fail(index: int, entry: dict, message: str, key: str = "") -> None:
        at = f"{record} accepted_workmanship[{index}]" + (f".{key}" if key else "")
        result.append(Violation(design.project, "workmanship_acceptance", at,
                                f"accepted_workmanship[{index}] ({entry['rule'].strip()} at {entry['scope'].strip()}) {message}"))

    usable: List[Tuple[int, dict]] = []
    for index, entry in entries:
        rule, scope = entry["rule"].strip(), entry["scope"].strip()
        problems = 0
        if rule in warned:
            fail(index, entry, f"is stale: the signed severity policy marks the class {rule} WARNING, so its lines are "
                               "judged by the policy and no violation uses this entry; remove it", "rule")
            problems += 1
        if rule not in ACCEPTABLE_WORKMANSHIP:
            why = NEVER_ACCEPTED_WORKMANSHIP.get(rule)
            fail(index, entry, f"names the rule {rule}, which the record does not accept"
                 + (f": {why}" if why else ": it is not a workmanship or neatness rule of the check, and a rule that carries "
                    "a mains spacing, a derated voltage, a pin limit or any other safety finding has its own form or none")
                 + f"; the rules it accepts are {', '.join(ACCEPTABLE_WORKMANSHIP)}", "rule")
            problems += 1
        reason = entry_unsigned(entry, None, today)
        if reason is not None:
            fail(index, entry, f"is not signed: {reason}; an entry is the owner's to sign, and an unsigned one accepts nothing",
                 "accepted_by" if reason.startswith("accepted_by") else "accepted_on")
            problems += 1
        if places is None:
            fail(index, entry, "cannot be judged: the layout's nets and parts cannot be read, so the check cannot tell whether "
                               "the design has the place it names, and the entry accepts nothing", "scope")
            problems += 1
        elif scope not in places.nets | places.references | places.figures:
            fail(index, entry, f"names {scope}, which is no net, reference designator or text variable of the design", "scope")
            problems += 1
        if not problems:
            usable.append((index, entry))

    used = {index: 0 for index, _ in usable}
    for line in found:
        taker = None
        if places is not None and acceptable_line(line, places):
            taker = next(((index, entry) for index, entry in usable if entry["rule"].strip() == line.rule
                          and used[index] < entry["count"] and in_scope(entry["scope"].strip(), line, places)), None)
        if taker is None:
            result.append(line)
            continue
        index, entry = taker
        used[index] += 1
        if accepted is not None:
            accepted.append("ACCEPTED | " + " | ".join(clean(field) for field in (
                design.project, "workmanship_acceptance", f"{record} accepted_workmanship[{index}]",
                f"{line.rule} at {line.location}: {line.message}; the owner accepts {entry['scope'].strip()} "
                f"({used[index]} of up to {entry['count']} lines): {entry['reason'].strip()} (bounded by "
                f"{entry['bounded_by'].strip()}; accepted by {entry['accepted_by'].strip()} on "
                f"{iso_date(entry['accepted_on']).isoformat()})")))
    for index, entry in usable:
        if not used[index]:
            fail(index, entry, f"is used by no line: the check reports no {entry['rule'].strip()} line within the scope "
                               f"{entry['scope'].strip()} that the record can accept, so the entry is stale; remove it")
    return result


def judge_severity_policy(design: Design, record: str, entries: Sequence[Tuple[int, dict]], problems: Sequence[Violation],
                          found: Sequence[Violation], today: datetime.date, warnings: Optional[List[str]]
                          ) -> Tuple[List[Violation], List[str], List[Violation]]:
    """`found` less the lines a valid signed severity policy marks WARNING, the classes it marks, and the policy's own violations.

    The policy is valid only when its record is in form and every entry is signed and names a class the policy may
    name; one fault in any entry voids the whole policy, which then marks nothing. The lines of a class marked WARNING
    go to `warnings` as report lines, with a count line for each class, and a class whose found count is above its
    recorded count fails; a class whose KiCad list reached the cap is found at least that many and passes only when its
    recorded count equals the cap.
    """
    def fail(index: int, entry: dict, message: str, key: str = "") -> Violation:
        at = f"{record} severity_policy[{index}]" + (f".{key}" if key else "")
        return Violation(design.project, "severity_policy", at,
                         f"severity_policy[{index}] ({entry['class'].strip()}) {message}")

    own: List[Violation] = list(problems)
    for index, entry in entries:
        name = entry["class"].strip()
        if name not in POLICY_CLASSES:
            why = NEVER_WARNING_POLICY.get(name)
            own.append(fail(index, entry, f"names the class {name}, which the policy does not cover"
                            + (f": {why}" if why else ": it is not a silkscreen, designator, routing-neatness, narrow-track or return-path class the check "
                               "reports, and a class that carries a safety, mains spacing, creepage, clearance, derated-voltage, "
                               "pin-limit, mounting-hole, plated-hole, connectivity, hole, annular ring, drill, other "
                               "manufacturing, paste, solder, courtyard or separation basis finding is never a warning")
                            + f"; the classes it covers are {', '.join(POLICY_CLASSES)}", "class"))
        reason = entry_unsigned(entry, None, today)
        if reason is not None:
            own.append(fail(index, entry, f"is not signed: {reason}; an entry is the owner's to sign, and one unsigned "
                                          "entry voids the whole policy", "accepted_by" if reason.startswith("accepted_by")
                            else "accepted_on"))
    if own:
        return list(found), [], own
    if warnings is None:
        return list(found), [], own

    marked = {entry["class"].strip(): (index, entry) for index, entry in entries if entry["severity"] == "WARNING"}
    rest: List[Violation] = []
    taken: Dict[str, List[Violation]] = {name: [] for name in marked}
    for line in found:
        (taken[line.rule] if line.rule in marked else rest).append(line)
    for name, (index, entry) in marked.items():
        lines, signed = taken[name], entry["count"]
        capped = name in POLICY_CAPPED and len(lines) >= REPORT_LIMIT
        said = f"at least {len(lines)}, KiCad having cut its list at {REPORT_LIMIT}" if capped else str(len(lines))
        if capped and signed != REPORT_LIMIT:
            own.append(fail(index, entry, f"has a signed count of {signed}, where KiCad's list of {name} lines reached its cap of "
                                          f"{REPORT_LIMIT} and so holds at least that many; the count can only be signed at {REPORT_LIMIT} "
                                          "until the list falls below the cap", "count"))
        elif not capped and len(lines) > signed:
            own.append(fail(index, entry, f"found {len(lines)} lines, above its recorded count of {signed}; a count of warning "
                                          "lines rises only by the owner signing a higher one", "count"))
        if warnings is not None:
            for line in lines:
                warnings.append("WARNING | " + " | ".join(clean(field) for field in (
                    design.project, name, line.location,
                    f"{line.message}; the owner's severity policy marks {name} WARNING with a recorded count of {signed} "
                    f"(severity_policy[{index}], accepted by {entry['accepted_by'].strip()} on "
                    f"{iso_date(entry['accepted_on']).isoformat()}): {entry['reason'].strip()}")))
            warnings.append("COUNT | " + " | ".join(clean(field) for field in (
                design.project, name, f"{record} severity_policy[{index}]", f"found {said} of recorded {signed}")))
    return rest, sorted(marked), own


def judge_accepted_workmanship(yaml, repository: Repository, design: Design, today: datetime.date,
                               found: List[Violation], accepted: Optional[List[str]],
                               warnings: Optional[List[str]] = None) -> List[Violation]:
    """`found` judged against the severity policy and then the workmanship acceptance record the design's folders hold, if any.

    `warnings` receives the report line of each line the policy marks WARNING and the found count beside the recorded one.
    """
    if any(v.rule == "design_discovery" for v in found):
        return found
    root = repository.root
    try:
        with open(os.path.join(root, design.project), encoding="utf-8") as handle:
            project = json.load(handle, object_pairs_hook=unique_keys)
    except (OSError, ValueError):
        return found
    variables = project.get("text_variables") if isinstance(project, dict) else None
    variables = variables if isinstance(variables, dict) else {}
    not_for_manufacture = variables.get("NOT_FOR_MANUFACTURE") == "true"
    policy_record, policy_entries, policy_problems = load_severity_policy(yaml, root, repository, design, not_for_manufacture)
    warned: List[str] = []
    policy_failures: List[Violation] = []
    if policy_record is not None:
        found, warned, policy_failures = judge_severity_policy(design, policy_record, policy_entries, policy_problems, found,
                                                               today, warnings)
    record, entries, problems = load_workmanship_acceptance(yaml, root, repository, design, not_for_manufacture)
    if record is None:
        return found + policy_failures
    places: Optional[Places] = None
    try:
        with open(os.path.join(root, design.layout), encoding="utf-8") as handle:
            tree = sexpr.parse_one(handle.read())
        places = Places(layout_nets(tree), set(board_footprints(tree)), set(map(str, variables)) | set(SILK_FIGURES),
                        floorplan_region_rules(read_rules(root, design, repository)[0]))
    except (OSError, sexpr.SexprError, board_geometry.Unreadable):
        pass
    return judge_workmanship(design, record, entries, found, places, today, accepted, warned) + problems + policy_failures


def check_design(design: Design, repository: Repository, kicad_cli: str, yaml, today: datetime.date,
                 already: List[Violation], read: Optional[List[Tuple[str, str, str]]] = None,
                 accepted: Optional[List[str]] = None, warnings: Optional[List[str]] = None,
                 aged: Optional[List[str]] = None) -> List[Violation]:
    """Every violation of one design, less the lines of a class the owner-signed severity policy marks WARNING, which
    `warnings` receives as report lines, and the workmanship lines an owner-signed entry of the design's workmanship
    acceptance record covers, which `accepted` receives as report lines. `aged` receives the AGED line of each dated
    record read longer ago than its limit, which is reported and not a violation.

    The lines are judged over whichever way the design's check ends, so the early ends are judged too.
    """
    return judge_accepted_workmanship(yaml, repository, design, today,
                                      check_design_lines(design, repository, kicad_cli, yaml, today, already, read, accepted, aged),
                                      accepted, warnings)


def check_design_lines(design: Design, repository: Repository, kicad_cli: str, yaml, today: datetime.date,
                       already: List[Violation], read: Optional[List[Tuple[str, str, str]]] = None,
                       accepted: Optional[List[str]] = None, aged: Optional[List[str]] = None) -> List[Violation]:
    """Every violation of one design, before the workmanship lines the owner accepts are taken out.
    `read`, when given, receives each measured rule's figure as the design sets it,
    as (item and what it measures, the text variable, the figure with its unit); `accepted`, the report line of each
    spacing exception, and of each derating exception, the owner signed that the design uses."""
    root = repository.root
    found = list(already)
    if any(v.rule == "design_discovery" for v in already):
        return found
    try:
        with open(os.path.join(root, design.project), encoding="utf-8") as handle:
            project = json.load(handle, object_pairs_hook=unique_keys)
        if not isinstance(project, dict):
            raise ValueError("it is not a JSON object")
    except DuplicateKey as error:
        found.append(Violation(design.project, "project_file", design.project,
                               f"the project file gives the key '{error}' more than once in one object, and KiCad "
                               "and the check could each take a different one; give it once"))
        return found
    except (OSError, ValueError) as error:
        found.append(Violation(design.project, "design_unreadable", design.project,
                               f"the project file cannot be read ({error}); correct the file at that point, or "
                               "restore it from the repository's history"))
        return found
    misread = project_form(design, project)
    if misread:
        return found + misread

    variables = project.get("text_variables") or {}
    mains = variables.get("MAINS")
    not_for_manufacture = variables.get("NOT_FOR_MANUFACTURE") == "true"
    if mains not in ("present", "none"):
        said = "is not set" if mains is None else f"is '{mains}'"
        found.append(Violation(design.project, "mains_declaration", f"{design.project} text_variables.MAINS",
                               f"the project text variable MAINS {said}; set it to present if the board carries "
                               "mains, or none if it does not, since silence is never read as compliance"))
    entry_declared = variables.get("MAINS_ENTRY")
    record = None
    fixture = False
    if mains == "present":
        record = find_record(root, design.directory, repository.tracked)
        fixture = record_is_unmapped_fixture(yaml, root, record, not_for_manufacture)
    if mains == "present" and entry_declared not in ("present", "none") and not (fixture and entry_declared is None):
        said = "is not set" if entry_declared is None else f"is '{entry_declared}'"
        found.append(Violation(design.project, "mains_declaration", f"{design.project} text_variables.MAINS_ENTRY",
                               f"the project text variable MAINS_ENTRY {said}; set it to present if the board carries nets "
                               "ahead of the entry fuse, or none if it does not, since silence is never read as compliance"))

    figures, unset = workmanship_figures(design, variables)
    found += unset
    for item, what, name, unit, _, _ in MEASURED:
        if name in figures and read is not None:
            read.append((f"{item} {what}", name, f"{figures[name]:g} {unit}"))
    pour_minimum, no_minimum = pour_gap_figure(design, project)
    if pour_minimum is not None and read is not None:
        read.append(("MFG-6 pour gap", "Board Setup min_clearance", f"{pour_minimum:g} mm, the narrowest gap a pour may "
                     "leave between its fill and copper of its own net that it stops short of"))

    if read is not None:
        read.append(("DECOUPLE-6 via in the decoupling path", "none, inherent zero", "0 vias between a decoupling capacitor's "
                     "supply pad and the pin it decouples"))
        read.append(("MFG-7 reference on silkscreen", "none, inherent zero", "0 references off a silkscreen layer or hidden"))
        read.append(("MFG-1 silkscreen line width", f"SILK_LINE_WIDTH_MM, {SILK_SOURCE}",
                     f"{SILK_LINE_WIDTH_MM:g} mm at least, the width of every printed silkscreen line and text stroke"))
        read.append(("MFG-1 silkscreen text height", f"SILK_TEXT_HEIGHT_MM, {SILK_SOURCE}",
                     f"{SILK_TEXT_HEIGHT_MM:g} mm at least, the height of every printed silkscreen text"))
        read.append(("MFG-9 designator beside its part", "none, inherent zero", "0 designators inside a part's courtyard or "
                     "nearer another part than their own"))
        read.append(("MFG-10 fiducials on a side", "none, the item's own count", f"{FIDUCIALS_PER_SIDE} fiducials at least on each side "
                     "that carries assembled surface-mount parts, unless the board rules record's signed assembler_fiducials "
                     "statement says the assembler supplies them"))

    found += exclusions(design, project)
    rules, hidden = read_rules(root, design, repository)
    found += hidden
    found += workmanship_rules(design, rules)
    corner = corner_minimum(rules)
    if corner is not None and read is not None:
        read.append(("WORK-4 corner at a pad", "the rules file's track_angle", f"{corner:g} degrees at least between "
                     "two tracks of a net that meet at a pad, as at any other joint"))

    signed = None
    if mains == "present":
        signed, problems = read_record(yaml, root, design, record, not_for_manufacture, today,
                                       repository.uncommitted(record) if record is not None else None)
        found += problems
        found += mains_rule(design, rules, signed)
        if signed is not None:
            found += separation_floor(design, record, signed)

    pin_record = find_record(root, design.directory, repository.tracked, PIN_RECORD_NAME)
    channels, pin_problems = read_pin_record(yaml, root, design, pin_record, not_for_manufacture)
    found += pin_problems
    if channels is not None and getattr(channels, "no_controller", False) and machine_folder(design.directory):
        all_designs = discover(root, sorted(repository.tracked))[0]
        found += far_channels(yaml, root, design, pin_record, channels,
                              other_designs_records(design, all_designs, repository.tracked, root, pin_record))
    controller_record, controller_path, controller_problems = read_controller_record(yaml, root, repository, design,
                                                                                      not_for_manufacture)
    found += controller_problems

    found += check_parts(yaml, root, design, repository, today, not_for_manufacture, aged)
    found += read_derating(yaml, root, repository, design, not_for_manufacture)
    found += read_pin_limits(yaml, root, repository, design, not_for_manufacture)
    board_rules, rules_problems = load_board_rules(yaml, root, repository, design, not_for_manufacture)
    rules_record = find_record(root, design.directory, repository.tracked, BOARD_RULES_NAME) or BOARD_RULES_NAME
    found += rules_problems
    limits, limit_problems = load_manufacturer_limits(yaml, root, repository, design, today, not_for_manufacture, aged)
    found += limit_problems
    sensing = board_rules["sensing"] if board_rules is not None and board_rules["sensing"] != NOTHING else None
    if sensing and read is not None:
        read.append(("SENSE-6 sensing clearance", f"{BOARD_RULES_NAME} sensing.clearance_mm",
                     f"{sensing['clearance_mm']:g} mm at least between a sensing item and an item of a noisy class"))
    found += unnamed_sheets(design, repository)

    if any(v.rule == "design_unreadable" for v in found):
        return found

    nonce = secrets.token_hex(8)
    files, unreachable = design_files(design, repository)
    found += unreachable
    with tempfile.TemporaryDirectory(prefix="board-check-") as scratch, kicad_cache.design_check(
            scratch, os.path.join(scratch, "repository"), nonce, DESIGN_RECORD_NAMES, KICAD_LIBRARY_VARIABLE):
        # Only what git tracks is copied, so KiCad checks the design as the
        # repository holds it and nothing left lying beside it on this machine.
        # Each file keeps its place in the repository, so a sheet or a library
        # the design reaches above its own folder is where KiCad looks for it.
        replica = os.path.join(scratch, "repository")
        for path in files:
            if os.path.isfile(os.path.join(root, path)):
                target = os.path.join(replica, path)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(os.path.join(root, path), target)
        copy = os.path.join(replica, design.directory)
        os.makedirs(copy, exist_ok=True)
        schematic = os.path.basename(design.schematic)
        layout = os.path.basename(design.layout)
        try:
            with open(os.path.join(copy, layout), encoding="utf-8") as handle:
                tree: Optional[list] = sexpr.parse_one(handle.read())
            error = None
        except (OSError, sexpr.SexprError) as unread:
            tree, error = None, unread
        items = net_items(tree) if tree is not None else {}
        copper: Optional[Layout] = None
        if tree is not None:
            try:
                copper = Layout(tree)
                pasted = (paste_over_vias(design, tree, figures["PASTE_OVER_VIA_MM2"])
                          if "PASTE_OVER_VIA_MM2" in figures else [])
            except board_geometry.Unreadable as unread:
                found.append(Violation(design.project, "design_unreadable", design.layout,
                                       f"the layout's copper cannot be read for its workmanship rules ({unread})"))
                return found
            found += measured(design, copper, figures, corner)
            found += pad_numbering(design, tree)
            found += dnp_agreement(design, tree, yaml, root, repository, not_for_manufacture)
            found += pasted
            if limits is not None and board_rules is not None:
                found += board_minimums(design, project, rules, tree, limits, board_rules["fabrication"]["outer_copper_oz"])
        rules_copy = os.path.join(copy, os.path.basename(design.rules))
        existing = "(version 1)\n"
        if rules is not None and os.path.exists(rules_copy):
            with open(rules_copy, encoding="utf-8", errors="replace") as handle:
                existing = handle.read()
        first_rules = existing + appended_rules(signed, nonce, marker_net(items))
        # With the signed mains-to-mains rules the first run's clearance list passes KiCad's cap, which cuts it without
        # saying so; the pairs of Mains-class pads are left to a second run, so that neither list is cut.
        split = signed is not None and signed.mains_to_mains is not None
        with open(rules_copy, "w", encoding="utf-8") as handle:
            handle.write(without_creepage(first_rules + (pad_pairs_silenced() if split else "")))

        erc, why = run_report([kicad_cli, "sch", "erc", "--format", "json", "--severity-all", "--units", "mm", schematic], copy)
        netlist: Optional[Dict[str, Tuple[List[str], List[str]]]] = None
        parts: Dict[str, Tuple[str, List[str]]] = {}
        if erc is None:
            found.append(Violation(design.project, "design_unreadable", design.schematic,
                                   f"the schematic cannot be checked: {why}"))
        else:
            found += ignored(design, erc, "erc.rule_severities")
            for sheet in erc.get("sheets") or []:
                for entry in sheet.get("violations") or []:
                    found.append(kicad_violation(design, entry, design.schematic, sheet.get("path", "")))
            text, why = run_kicad([kicad_cli, "sch", "export", "netlist", "--format", "kicadsexpr", schematic],
                                  copy, "netlist.net")
            try:
                parsed = sexpr.parse_one(text) if text is not None else None
                netlist = schematic_nets(parsed) if parsed is not None else None
                parts = schematic_parts(parsed) if parsed is not None else {}
                if parsed is not None and channels is not None:
                    found += connectivity(design, pin_record, channels, schematic_pin_nodes(parsed))
                if parsed is not None:
                    found += controller_part(design, controller_path, controller_record, channels, pin_record,
                                             schematic_pin_nodes(parsed), placed_positions(root, design, repository)[0])
            except sexpr.SexprError as error:
                why = f"KiCad's netlist could not be read ({error})"
            if netlist is not None:
                found += tool_named_nets(design, netlist)
                found += voltage_rules(design, yaml, root, repository, not_for_manufacture, mains, signed,
                                       schematic_pin_nodes(parsed), schematic_mains(netlist), today, accepted)
            if netlist is None:
                found.append(Violation(design.project, "design_unreadable", design.schematic,
                                       f"the schematic's net classes cannot be read from KiCad's netlist: {why}"))

        drc, why = run_report([kicad_cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm",
                               "--schematic-parity", "--refill-zones", "--save-board", "--all-track-errors", layout], copy)
        if drc is None:
            found.append(Violation(design.project, "design_unreadable", design.layout,
                                   f"the layout cannot be checked: {why}"))
            return found

        # KiCad saves the board it refilled over the copy, so the fills the
        # pour rules measure are the ones it has just made, never the committed ones.
        fills: List[Tuple[str, str, List[board_geometry.Point]]] = []
        refilled: Optional[list] = None
        if tree is not None:
            try:
                with open(os.path.join(copy, layout), encoding="utf-8") as handle:
                    refilled = sexpr.parse_one(handle.read())
                fills = zone_fills(refilled)
                if fills:
                    if pour_minimum is None:
                        found += no_minimum
                    else:
                        found += pour_gaps(design, refilled, fills, pour_minimum)
            except (OSError, sexpr.SexprError, board_geometry.Unreadable) as unread:
                found.append(Violation(design.project, "design_unreadable", design.layout,
                                       f"the layout KiCad refilled cannot be read for its pours ({unread})"))
                return found

        markers = fired(drc, marker_rule(nonce))
        own = {id(entry) for entry in markers}
        found += ignored(design, drc, "board.design_settings.rule_severities")
        reported = [entry for entry in drc.get("violations") or [] if id(entry) not in own]
        if signed is not None:
            found += cut_lists(design, drc, "first run")
        if split and refilled is not None and markers:
            pad_lines, pad_problems = pad_pair_pass(kicad_cli, design, copy, layout, rules_copy, existing, signed, nonce,
                                                    marker_net(items))
            reported = joined_once(reported, pad_lines)
            found += pad_problems
        consumed: Set[int] = set()
        project_copy = os.path.join(copy, os.path.basename(design.project))
        classes_read: list = []

        def layout_classes():
            """The layout's net names, the project's classes and KiCad's resolution of them, resolved once."""
            if not classes_read:
                names = layout_nets(tree)
                project_classes = resolvable_classes(project, tree)
                members, why = class_members(kicad_cli, scratch, project_copy, sorted(project_classes - {DEFAULT_CLASS}),
                                             names, nonce, layout_version(tree), class_blocks(tree))
                classes_read.append((names, project_classes, members, why))
            return classes_read[0]

        poured: List[LayerFinding] = []
        creepage_named: Optional[List[dict]] = None
        if refilled is not None and markers and not cut_short(drc):
            members_now = layout_classes()[2]
            if members_now is not None:
                try:
                    creepage, stopped, guard = creepage_pass(kicad_cli, design, copy, layout, rules_copy, first_rules, nonce,
                                                             marker_net(items), refilled, members_now["Mains"], ground_nets(members_now))
                except (OSError, board_geometry.Unreadable) as unread:
                    creepage, stopped, guard = [], [Violation(design.project, "design_unreadable", design.layout,
                                                              f"the layout cannot be read for the creepage pass ({unread})")], PourGuard()
                reported += creepage
                found += stopped
                poured = guard.findings
                if not stopped and creepage_rules(first_rules):
                    creepage_named = list(creepage)

        layered = LayerResult()
        if (signed is not None and tree is not None and refilled is not None and netlist is not None and markers
                and not cut_short(drc)):
            resolved = layout_classes()[2]
            if resolved is not None and resolved["Mains"]:
                try:
                    layered = layer_separation(refilled, resolved["Mains"], signed[0], signed[1])
                except board_geometry.Unreadable as unread:
                    found.append(Violation(design.project, "design_unreadable", design.layout,
                                           f"the layout KiCad refilled cannot be read for the copper on every layer ({unread})"))
        layered.findings = layered.findings + poured
        if signed is not None and signed.mains_to_mains is not None and refilled is not None and markers:
            resolved = layout_classes()[2]
            if resolved is not None and resolved["Mains"]:
                try:
                    measured_pairs, unmeasured_pairs = same_part_pad_pairs(design, refilled, resolved["Mains"], signed)
                    reported = with_measured_pad_pairs(reported, measured_pairs)
                    found += unmeasured_pairs
                    reported, item_problems = item_pair_pass(design, refilled, resolved, signed, reported, creepage_named)
                    found += item_problems
                except board_geometry.Unreadable as unread:
                    found.append(Violation(design.project, "design_unreadable", design.layout,
                                           f"the layout KiCad refilled cannot be read for the pads of one part ({unread})"))
        if signed is not None and signed.exceptions and tree is not None and markers and not cut_short(drc):
            mains_class = None
            if any(NET_PAIR_FORM_KEY in entry for entry in signed.exceptions):
                resolved = layout_classes()[2]
                mains_class = resolved["Mains"] if resolved is not None else None
            judged = judge_exceptions(design, record, signed, reported, tree, today, mains_class,
                                      [layer_shortfall(entry) for entry in layered.findings if entry.mains is not None])
            found += judged.violations
            consumed = judged.consumed
            if accepted is not None:
                accepted += judged.accepted
        found += layer_violations(design, [entry for entry in layered.findings
                                           if entry.shortfall is None or id(entry.shortfall.entry) not in consumed],
                                  layered.unmeasured, copper_layers(refilled) if refilled is not None else [])
        for entry in reported:
            if id(entry) not in consumed:
                found.append(kicad_violation(design, entry, design.layout))
        for entry in (drc.get("unconnected_items") or []) + (drc.get("schematic_parity") or []):
            found.append(kicad_violation(design, entry, design.layout))

        # Assertions come only from a rules file, so a report full of them shows
        # the file was loaded even where the marker's own were among those dropped.
        if cut_short(drc):
            found.append(Violation(
                design.project, "custom_rules", design.rules,
                f"KiCad's report was cut short: it reports at most {REPORT_LIMIT} assertion failures, and this run "
                "reached that many, so any further failures were dropped from the report at random and the design "
                "cannot be passed on what is left; correct the items the design's own assertion rules fail on until "
                f"fewer than {REPORT_LIMIT} fail"))
        elif not markers:
            if rules is None:
                where, what = design.rules, ("the design has no custom rules file, and KiCad did not load the one "
                                             "the check writes in its place either, which holds only the check's own "
                                             "rules; run the check with KiCad 10.0 or newer")
            else:
                place, what = rejected_form(kicad_cli, copy, layout, rules_copy, existing, nonce)
                where = f"{design.rules} {place}"
            found.append(Violation(design.project, "custom_rules", where,
                                   "KiCad did not load the design's custom rules: it drops the whole file, without "
                                   "saying so, when any part of it is something it cannot parse, so neither the "
                                   f"design's own rules nor the signed separation rule were checked; {what}"))
            return found

        if netlist is None:
            return found
        if tree is None:
            found.append(Violation(design.project, "design_unreadable", design.layout,
                                   f"the layout cannot be read for its nets and clearance overrides ({error})"))
            return found

        # Three statements of which nets are in Mains, each as KiCad itself
        # resolves it: the layout's, which is what the separation rule is
        # enforced against; the schematic's; and the project file's net
        # settings, by name and by pattern. They must agree net for net.
        widths, unwidthed = class_widths(project)
        names, project_classes, members, why = layout_classes()
        if members is None:
            found.append(Violation(design.project, "design_unreadable", design.layout,
                                   f"the layout's net classes cannot be resolved by KiCad: {why}"))
            return found
        on_layout = members["Mains"]
        if signed is not None and on_layout:
            found += mounting_holes(kicad_cli, design, copy, layout, rules_copy, existing, signed, nonce,
                                    marker_net(items), tree, on_layout, fills)
        if sensing:
            found += sensing_clearance(kicad_cli, design, copy, layout, rules_copy, existing, signed, nonce, marker_net(items),
                                       rules_record, sensing, project_classes, members)
        if "WORK_NECK_MM" in figures and copper.copper:
            for name in unwidthed:
                found.append(Violation(design.project, "project_file", f"{design.project} net_settings.classes '{name}'",
                                       f"the net class {name} gives no track width a positive number of millimetres "
                                       "can be read from, so WORK-8 cannot tell a track of the class narrower than it; "
                                       "give the class its track width"))
            found += narrowings(design, copper, figures["WORK_NECK_MM"], net_widths(names, members, widths))
        named = set(names) | set(netlist) | set(map(str, setting(project, "net_settings", "netclass_assignments") or {}))
        in_project, why = project_mains(kicad_cli, scratch, project_copy, named, nonce, layout_version(tree))
        if in_project is None:
            found.append(Violation(design.project, "design_unreadable", f"{design.project} net_settings",
                                   f"the project file's net classes cannot be resolved by KiCad: {why}"))
            return found

    locate: Dict[str, Dict[str, str]] = {ON_LAYOUT: {}, IN_SCHEMATIC: {}, IN_PROJECT: {}}
    for net in on_layout:
        if items.get(net):
            locate[ON_LAYOUT][net] = "on the layout at " + items[net][0]
    for net, (_, pins) in netlist.items():
        if pins:
            locate[IN_SCHEMATIC][net] = "in the schematic at " + ", ".join(pins[:4]) + (", ..." if len(pins) > 4 else "")
    for net in in_project:
        locate[IN_PROJECT][net] = f"{design.project} net_settings"
    sources = {ON_LAYOUT: on_layout, IN_SCHEMATIC: schematic_mains(netlist), IN_PROJECT: in_project}
    found += mains_agreement(design, mains, sources, locate)

    if mains == "present" and not on_layout:
        found.append(Violation(design.project, "mains_declaration", design.layout,
                               "MAINS is present but no net on the layout is in the Mains net class, so the "
                               "separation rule would apply to nothing; assign every mains-referenced net to Mains"))
    if mains == "none" and on_layout:
        found.append(Violation(design.project, "mains_declaration", f"{design.project} text_variables.MAINS",
                               f"MAINS is none but the layout puts {', '.join(sorted(on_layout))} in the Mains net "
                               "class; set MAINS to present, or take them out of Mains"))

    if mains == "present":
        found += entry_declaration(design, entry_declared, members["Mains_Entry"], on_layout)
        if signed is not None:
            found += mains_pairs(design, record, signed, on_layout, members["Mains_Entry"], board_footprints(tree))

    found += net_ties(design, tree, on_layout)
    found += crystal_keep_clear(design, rules, tree)
    found += ground_reliefs(design, rules, tree, members)
    try:
        found += decoupling_vias(design, tree, ground_nets(members))
        found += untyped_circuits_by_category(yaml, root, repository, design, tree, today, not_for_manufacture)
        if read is not None:
            circuits, paths = decoupling_paths(tree, ground_nets(members))
            read.append(("DECOUPLE-6 decoupling paths measured", "the layout's pad pin types",
                         f"{len(paths)} paths of {circuits} circuits with a supply pin"))
        found += references_off_silkscreen(design, tree)
        found += silk_minimums(design, tree)
        found += designators_astray(design, tree)
        found += judge_fiducials(design, tree, rules_record,
                                 board_rules.get("assembler_fiducials") if board_rules is not None else None, today, accepted)
        if board_rules is not None:
            service = board_rules["assembly"]["service"]
            positions = read_specification(yaml, root, repository, design, not_for_manufacture)[0]
            found += assembly_scope(design, rules_record, service, positions)
            found += judge_tooling_holes(design, tree, rules_record, service, limits, board_rules.get("assembler_tooling_holes"),
                                         today, accepted, read)
        found += tooling_hole_clearance(design, tree, fills, project, limits.tooling if limits is not None else None)
        found += unmarked_pins(design, tree, parts)
        if board_rules is not None and board_rules["ground_returns"] != NOTHING:
            found += ground_returns(design, tree, rules_record, board_rules["ground_returns"], members)
        if "TEST_COURTYARD_MM" in figures:
            found += crowded_test_points(design, tree, figures["TEST_COURTYARD_MM"])
    except board_geometry.Unreadable as unread:
        found.append(Violation(design.project, "design_unreadable", design.layout,
                               f"the layout cannot be read for its decoupling and references ({unread})"))
    if signed is not None:
        found += overrides(design, tree, signed[0], on_layout)
    if sensing:
        found += sensing_overrides(design, tree, rules_record, sensing["clearance_mm"],
                                   set().union(*(members.get(name, set()) for name in sensing["classes"] + sensing["noisy_classes"])))
    try:
        if "BARRIER_COPPER_MM2" in figures:
            found += mains_barrier(design, refilled, fills, on_layout, figures["BARRIER_COPPER_MM2"])
    except board_geometry.Unreadable as unread:
        found.append(Violation(design.project, "design_unreadable", design.layout,
                               f"the layout KiCad refilled cannot be read for the barrier under a part ({unread})"))
    try:
        if refilled is not None:
            found += mains_zone_fill(design, refilled, on_layout)
    except board_geometry.Unreadable as unread:
        found.append(Violation(design.project, "design_unreadable", design.layout,
                               f"the layout KiCad refilled cannot be read for the fill of its Mains-class zones ({unread})"))
    return found


# --- The whole check ------------------------------------------------------------


def run(root: str, kicad_cli: str, git: str = "git", out=None,
        today: Optional[datetime.date] = None, only: Optional[str] = None, orphans_only: bool = False) -> int:
    out = out or sys.stdout
    require_python()
    top = require_git(git, root)
    if orphans_only:
        # Judging which tracked layouts and schematics belong to no design needs git alone.
        return report(top, kicad_cli, git, "", datetime.date.today(), None, out, orphans_only=True)
    yaml = require_yaml()
    if only is not None and not tracked_design(top, tracked_files(git, top), only):
        return 1
    if only is None:
        observe_orphan_discovery(top, kicad_cli, git)
    version = require_kicad(kicad_cli)
    today = today or datetime.date.today()
    global KICAD_ENVIRONMENT
    with tempfile.TemporaryDirectory(prefix="board-check-kicad-") as home:
        KICAD_ENVIRONMENT = isolate_kicad(kicad_cli, version, home)
        try:
            return report(top, kicad_cli, git, version, today, yaml, out, only)
        finally:
            KICAD_ENVIRONMENT = None


#: How the listing of what the designs read writes a folder read whole at the
#: top of the repository, which a bare slash would leave empty.
WHOLE_REPOSITORY = "./"


#: Every record the check reads itself to judge a design.
DESIGN_RECORD_NAMES = (RECORD_NAME, PIN_RECORD_NAME, CONTROLLER_RECORD_NAME, PARTS_RECORD_NAME, CATALOGUE_NAME, DERATING_NAME,
                       WORKMANSHIP_ACCEPTANCE_NAME, SEVERITY_POLICY_NAME, PIN_LIMITS_NAME, BOARD_RULES_NAME,
                       MANUFACTURER_LIMITS_NAME)


def design_reads(top: str, files: List[str], git: str = "git", only: Optional[str] = None) -> List[str]:
    """Every file, and every folder read whole, that a board design the repository tracks reads.

    For each design that is its own folder, written with a trailing slash so a
    file deleted from it is still one the design read, every file its folder,
    its sheets and its libraries hold, and the separation basis, pin allocation, controller part, parts specification,
    catalogue extract, derating policy, pin-limit, board rules and manufacturer limits records it is held to, whether or not a record is committed, and
    the pin allocation records of the other designs in its machine folder, which its far channels are checked against. A design in the top folder reads
    the whole repository, written as WHOLE_REPOSITORY.
    """
    repository = Repository(top, files, git)
    designs, _, _ = discover(top, files)
    reads: Set[str] = set()
    for design in designs:
        if only is not None and design.project != only:
            continue
        reads.add(design.directory + "/" if design.directory else WHOLE_REPOSITORY)
        reads.update(design_files(design, repository)[0])
        for name in DESIGN_RECORD_NAMES:
            record = find_record(top, design.directory, repository.tracked, name)
            if record:
                reads.add(record)
        reads.update(other_designs_records(design, designs, repository.tracked, top, None))
    return sorted(reads)


#: The modules the complete verification loads into every process it observes (firmware/tools/unit_observe.py and its
#: start-up hook), as repository paths: not the check's code, though a process it observes holds them.
OBSERVER_CODE = ("firmware/tools/unit_observe.py", "firmware/tools/unit_observe_hook/sitecustomize.py")


def tool_code(top: str) -> List[str]:
    """The check's own code: this module and every module of the repository it has imported, as repository paths."""
    found = set()
    prefix = os.path.realpath(top) + os.sep
    observer = {os.path.realpath(os.path.join(top, path)) for path in OBSERVER_CODE}
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and path.endswith(".py") and os.path.realpath(path).startswith(prefix) \
                and os.path.realpath(path) not in observer:
            found.add(os.path.relpath(os.path.realpath(path), os.path.realpath(top)).replace(os.sep, "/"))
    return sorted(found)


def reads_by_design(top: str, files: List[str], git: str = "git") -> Tuple[List[str], Dict[str, List[str]]]:
    """The reads every design shares, and each design's other reads, by its project file.

    Shared are the check's own code and the records every design is held to; a
    record only some designs are held to is listed under each of them.
    """
    designs, _, _ = discover(top, files)
    own = {design.project: set(design_reads(top, files, git, design.project)) for design in designs}
    records: Optional[Set[str]] = None
    for design in designs:
        found = {path for path in own[design.project]
                 if os.path.basename(path) in DESIGN_RECORD_NAMES and not path.startswith(design.directory + "/")}
        records = found if records is None else records & found
    shared = set(tool_code(top)) | (records or set())
    return sorted(shared), {project: sorted(reads - shared) for project, reads in sorted(own.items())}


def tracked_design(top: str, files: List[str], name: str) -> bool:
    """Whether a name is the project file of a design git tracks, saying so on standard error when it is not."""
    if name in {design.project for design in discover(top, files)[0]}:
        return True
    print(f"board_check: {name} is not the project file of a design git tracks", file=sys.stderr)
    return False


def list_reads(root: str, git: str = "git", out=None, only: Optional[str] = None) -> int:
    """Print what the designs read, each design apart and the shared reads marked, or, one path a
    line, everything the one design `only` names reads; the exit status, 1 when `only` names no
    design the repository tracks."""
    require_python()
    top = require_git(git, root)
    files = tracked_files(git, top)
    if only is not None:
        if not tracked_design(top, files, only):
            return 1
        for entry in sorted(set(design_reads(top, files, git, only)) | set(tool_code(top))):
            print(entry, file=out)
        return 0
    shared, apart = reads_by_design(top, files, git)
    for entry in shared:
        print(f"shared | {entry}", file=out)
    for project, entries in apart.items():
        for entry in entries:
            print(f"{project} | {entry}", file=out)
    return 0


#: The verification unit the orphans-only run is, as firmware/tools/unit_reads.py names it.
ORPHAN_UNIT = "orphans:orphan-discovery"


def observe_orphan_discovery(top: str, kicad_cli: str, git: str) -> None:
    """When the complete verification observes this whole run as the script its task starts, run the orphans-only
    check the build round runs on its own as well, its reads observed as that unit's own (firmware/tools/unit_observe.py), so its
    declaration is held to what that run reads. Its report is not printed: this run reports the orphans itself."""
    folder = os.environ.get("UNIT_OBSERVE_DIR")
    if not folder:
        return
    tools = os.path.join(top, "firmware", "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import unit_observe  # noqa: PLC0415
    if not unit_observe.observed_as_script():
        return
    started = time.monotonic()
    with unit_observe.observe_into(folder, ORPHAN_UNIT):
        run(top, kicad_cli, git, out=io.StringIO(), orphans_only=True)
    unit_observe.record_duration(ORPHAN_UNIT, time.monotonic() - started)


def record_design_duration(top: str, project: str, seconds: float) -> None:
    """Record how long one design's check took, as the duration of its verification unit,
    when the complete verification observes its units (firmware/tools/unit_observe.py)."""
    if not os.environ.get("UNIT_OBSERVE_DIR"):
        return
    tools = os.path.join(top, "firmware", "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import unit_observe  # noqa: PLC0415
    unit_observe.record_duration(f"design:{project}", seconds)


def report(top: str, kicad_cli: str, git: str, version: str, today: datetime.date, yaml, out,
           only: Optional[str] = None, orphans_only: bool = False) -> int:
    """Check every design under `top`, or only the one `only` names, or only for layouts and schematics
    that belong to no design, and print the report; the exit status."""
    files = tracked_files(git, top)
    repository = Repository(top, files, git)
    designs, orphans, problems = discover(top, files)
    discovered = bool(designs)
    if only is not None:
        designs = [design for design in designs if design.project == only]
        orphans = []
    if orphans_only:
        designs = []
        print(f"Checking the tracked layouts and schematics under {top} for any that belong to no board design", file=out)
    else:
        print(f"Checking board designs under {top} with KiCad {version}"
              + (f", the one design {only}" if only is not None else ""), file=out)

    results: List[Tuple[str, List[Violation]]] = []
    figures: Dict[str, List[Tuple[str, str, str]]] = {}
    exceptions: Dict[str, List[str]] = {}
    warned: Dict[str, List[str]] = {}
    old: Dict[str, List[str]] = {}
    for design in designs:
        read: List[Tuple[str, str, str]] = []
        accepted: List[str] = []
        warnings: List[str] = []
        aged: List[str] = []
        started = time.monotonic()
        results.append((design.project, check_design(design, repository, kicad_cli, yaml, today, problems[design.project],
                                                     read, accepted, warnings, aged)))
        record_design_duration(top, design.project, time.monotonic() - started)
        old[design.project] = aged
        figures[design.project] = read
        exceptions[design.project] = accepted
        warned[design.project] = warnings
    for orphan in orphans:
        results.append((orphan.design, [orphan]))
    if not designs and not discovered:
        results.append(("(repository)", [Violation(
            "(repository)", "design_discovery", top,
            "no board design was found: no project file (.kicad_pro) is tracked anywhere in the repository, "
            "and a check that finds nothing to inspect fails rather than reporting success")]))

    failed = 0
    for name, violations in results:
        count = sum(line.startswith("WARNING | ") for line in warned.get(name, []))
        warning = f"{count} warning{'s' if count != 1 else ''}"
        if violations:
            failed += 1
            print(f"DESIGN | {clean(name)} | FAIL | {len(violations)} violation{'s' if len(violations) != 1 else ''}"
                  + (f", {warning}" if count else ""), file=out)
        else:
            print(f"DESIGN | {clean(name)} | PASS" + (f" | {warning}" if count else ""), file=out)
        for rule, variable, figure in figures.get(name, []):
            print(f"FIGURE | {clean(name)} | {clean(rule)} | {clean(variable)} | {clean(figure)}", file=out)
        for line in exceptions.get(name, []) + warned.get(name, []) + old.get(name, []):
            print(line, file=out)
        for violation in violations:
            print(violation.line(), file=out)
    if failed:
        print(f"RESULT | FAIL | {failed} of {len(results)} designs failed", file=out)
        return 1
    print(f"RESULT | PASS | all {len(results)} designs passed", file=out)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=".", help="any folder inside the repository to check (default: here)")
    parser.add_argument("--kicad-cli", default="kicad-cli", help="KiCad's command-line tool (default: kicad-cli on the search path)")
    parser.add_argument("--git", default="git", help="git (default: git on the search path)")
    parser.add_argument("--list-reads", action="store_true",
                        help="list every file the board designs read, one per line, without running the check or needing KiCad")
    parser.add_argument("--design", default=None,
                        help="check, or with --list-reads list what is read by, only this design, named by its project "
                             "file's repository path")
    parser.add_argument("--orphans-only", action="store_true",
                        help="check only that every tracked layout and schematic belongs to a board design, which "
                             "--design leaves to this mode; needs git and Python, not KiCad")
    args = parser.parse_args(argv)
    if args.orphans_only and (args.design is not None or args.list_reads):
        parser.error("--orphans-only cannot be combined with --design or --list-reads")
    try:
        if args.list_reads:
            return list_reads(args.root, args.git, only=args.design)
        return run(args.root, args.kicad_cli, args.git, only=args.design, orphans_only=args.orphans_only)
    except CannotRun as error:
        print(f"CANNOT RUN | {clean(str(error))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
