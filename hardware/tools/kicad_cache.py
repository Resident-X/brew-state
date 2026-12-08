"""Reuse of KiCad results for the board check's own design checks.

`board_check.run_kicad` asks `execute` to run a KiCad command. Only a command run
inside `design_check` (the board check's own design checks), with the
environment `board_check.isolate_kicad` made, is ever looked up; every other
caller runs KiCad as it did before and neither reads nor writes anything here.

A result is held under a key made from content, never from a run's paths or
random values: the KiCad version and the directory of the stock libraries; the
command and its working folder, written relative to the run; every file in the
folder KiCad reads, the records the check reads itself and the outputs of earlier
commands left out; and the library tables in the run's configuration home. The
run's paths and rule-marker nonce are written as placeholders, in the key and in
what is stored, and the current run's are put back on a hit.

A result is reused within one run, in memory, and across runs when ENVIRONMENT
names a directory. A key that cannot be computed is a miss, and so is an entry
that cannot be read whole. Only a command that finished with an exit status is
stored.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import Callable, Collection, Dict, List, Optional, Pattern

import sexpr

#: The environment variable naming the directory results are kept in. Only the
#: shared tool test runner sets it.
ENVIRONMENT = "BOARD_CHECK_KICAD_CACHE"

LIBRARY_TABLES = ("sym-lib-table", "fp-lib-table")

#: Where a KiCad installation keeps its templates, from the folder of kicad-cli.
TEMPLATE_PLACES = (("..", "SharedSupport", "template"), ("..", "share", "kicad", "template"))

SHEET_FILE = re.compile(rb'"sheet ?file"', re.IGNORECASE)
SHEET_FILE_VALUE = re.compile(rb'"sheet ?file"\s+"((?:[^"\\]|\\.)*)"', re.IGNORECASE)


class Unkeyable(Exception):
    """KiCad would read something the key cannot cover, so the command is a miss."""


class Environment(dict):
    """The environment KiCad is given by isolate_kicad, with what a key needs of it and the results of this run."""

    def __init__(self, values: Dict[str, str], home: str, version: str):
        super().__init__(values)
        self.home = home
        self.version = version
        self.results: Dict[str, dict] = {}


class DesignCheck:
    """One design check: where it works, its rule-marker nonce and the files KiCad never reads."""

    def __init__(self, scratch: str, replica: str, nonce: str, records: Collection[str], stock: Pattern[str]):
        self.scratch = scratch
        self.replica = replica
        self.nonce = nonce
        self.records = frozenset(records)
        self.stock = stock
        #: The real paths of the outputs commands of this check have written.
        self.outputs: set = set()


_CHECK: Optional[DesignCheck] = None


@contextlib.contextmanager
def design_check(scratch: str, replica: str, nonce: str, records: Collection[str], stock: Pattern[str]):
    """Let the KiCad commands run inside this block use the cache.

    `scratch` is the check's own folder, `replica` the copy of the repository
    inside it, `records` the names of the files the check reads itself and
    `stock` the form of the variables naming KiCad's installed libraries.
    """
    global _CHECK
    previous, _CHECK = _CHECK, DesignCheck(scratch, replica, nonce, records, stock)
    try:
        yield
    finally:
        _CHECK = previous


def within(path: str, folder: str) -> bool:
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder + os.sep)


def template_directory(executable: str) -> str:
    found = shutil.which(executable)
    if found is None:
        raise Unkeyable(f"{executable} cannot be found")
    here = os.path.dirname(os.path.realpath(found))
    for place in TEMPLATE_PLACES:
        folder = os.path.realpath(os.path.join(here, *place))
        if os.path.isdir(folder):
            return folder
    raise Unkeyable(f"no template directory beside {found}")


def files_under(folder: str) -> List[str]:
    """Every file under a folder, relative to it, in order."""
    def failed(error: OSError) -> None:
        raise error

    found = []
    for directory, _, names in os.walk(folder, onerror=failed):
        found += [os.path.relpath(os.path.join(directory, name), folder).replace(os.sep, "/") for name in names]
    return sorted(found)


def read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def library_uris(content: bytes) -> List[tuple]:
    table = sexpr.parse_one(content.decode("utf-8"))
    found = []
    for library in sexpr.children(table, "lib"):
        kinds, uris = sexpr.children(library, "type"), sexpr.children(library, "uri")
        if len(kinds) != 1 or len(uris) != 1 or len(kinds[0]) != 2 or len(uris[0]) != 2:
            raise Unkeyable("a library entry that cannot be read")
        found.append((str(kinds[0][1]), str(uris[0][1]).replace("\\", "/")))
    return found


def held_within(reference: str, folder: str, root: str) -> bool:
    if re.match(r"/|[A-Za-z]:|~", reference):
        return False
    return within(os.path.join(folder, reference), root)


class Place:
    """One command's surroundings: what its key is made from and how its run's own words are written."""

    def __init__(self, check: DesignCheck, environment: Environment, cwd: str):
        if within(cwd, check.replica):
            self.root = check.replica
        elif within(cwd, check.scratch):
            self.root = cwd
        else:
            raise Unkeyable(f"{cwd} is not a folder of this check")
        self.check = check
        self.environment = environment
        self.cwd = cwd
        words = [(os.path.realpath(self.root), "root-real"), (self.root, "root"),
                 (os.path.realpath(environment.home), "home-real"), (environment.home, "home"),
                 (check.nonce, "nonce")]
        self.words = [(word, f"\0kicad-cache:{name}\0") for word, name in words]

    def neutral(self, text: str) -> str:
        for word, placeholder in self.words:
            text = text.replace(word, placeholder)
        return text

    def own(self, text: str) -> str:
        for word, placeholder in self.words:
            text = text.replace(placeholder, word)
        return text

    def neutral_bytes(self, content: bytes) -> bytes:
        for word, placeholder in self.words:
            content = content.replace(word.encode("utf-8"), placeholder.encode("utf-8"))
        return content

    def own_bytes(self, content: bytes) -> bytes:
        for word, placeholder in self.words:
            content = content.replace(placeholder.encode("utf-8"), word.encode("utf-8"))
        return content

    def key(self, command: List[str]) -> str:
        nonce, placeholder = self.check.nonce.encode("utf-8"), b"\0kicad-cache:nonce\0"
        files = []
        for relative in files_under(self.root):
            path = os.path.join(self.root, relative)
            name = os.path.basename(relative)
            if name in self.check.records or os.path.realpath(path) in self.check.outputs:
                continue
            content = read(path)
            if name in LIBRARY_TABLES:
                self.project_libraries(content, os.path.dirname(path))
            if name.endswith(".kicad_sch"):
                self.sheets(content, os.path.dirname(path))
            files.append([relative, digest(content.replace(nonce, placeholder))])
        tables = []
        for relative in files_under(self.environment.home):
            if os.path.basename(relative) in LIBRARY_TABLES:
                content = read(os.path.join(self.environment.home, relative))
                self.stock_libraries(content)
                tables.append([relative, digest(self.neutral_bytes(content))])
        described = {
            "kicad": self.environment.version,
            "templates": template_directory(command[0]),
            "command": [self.neutral(argument) for argument in command],
            "cwd": os.path.relpath(os.path.realpath(self.cwd), os.path.realpath(self.root)),
            "files": files,
            "tables": tables,
        }
        return digest(json.dumps(described, sort_keys=True).encode("utf-8"))

    def stock_libraries(self, content: bytes) -> None:
        """The configuration home's tables may name only what KiCad installs with itself."""
        for _, uri in library_uris(content):
            variable = re.match(r"\$\{([^}]*)\}/", uri)
            if not variable or not self.check.stock.fullmatch(variable.group(1)) or ".." in uri.split("/"):
                raise Unkeyable(f"the configuration names the library {uri}")

    def project_libraries(self, content: bytes, folder: str) -> None:
        """A design's tables may name only its own files in the copy and KiCad's installed libraries."""
        for kind, uri in library_uris(content):
            if kind != "KiCad":
                raise Unkeyable(f"a library of type {kind}")
            anchored = re.sub(r"^\$[{(]KIPRJMOD[)}]/*", "", uri)
            variables = re.findall(r"\$[{(]([^)}]*)[)}]", anchored)
            if variables:
                if all(self.check.stock.fullmatch(name) for name in variables) and ".." not in anchored.split("/"):
                    continue
                raise Unkeyable(f"the library {uri}")
            if not held_within(anchored or ".", folder, self.root):
                raise Unkeyable(f"the library {uri} is outside the copy")

    def sheets(self, content: bytes, folder: str) -> None:
        """Every sheet a schematic names is a file of the copy."""
        values = SHEET_FILE_VALUE.findall(content)
        if len(values) != len(SHEET_FILE.findall(content)):
            raise Unkeyable("a sheet file name that cannot be read")
        for value in values:
            name = value.decode("utf-8")
            if "$" in name or "\\" in name or not held_within(name, folder, self.root):
                raise Unkeyable(f"the sheet {name} is outside the copy")

    def snapshot(self) -> Dict[str, str]:
        return {relative: digest(read(os.path.join(self.root, relative))) for relative in files_under(self.root)}

    def entry(self, result: subprocess.CompletedProcess, before: Dict[str, str]) -> dict:
        after = self.snapshot()
        files: Dict[str, Optional[str]] = {relative: None for relative in before if relative not in after}
        for relative, held in after.items():
            if before.get(relative) != held:
                content = self.neutral_bytes(read(os.path.join(self.root, relative)))
                files[relative] = base64.b64encode(content).decode("ascii")
        return {"returncode": result.returncode, "stdout": self.neutral(result.stdout),
                "stderr": self.neutral(result.stderr), "files": files}

    def restore(self, command: List[str], entry: dict) -> subprocess.CompletedProcess:
        for relative, held in entry["files"].items():
            path = os.path.join(self.root, relative)
            if held is None:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(path)
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(self.own_bytes(base64.b64decode(held)))
        return subprocess.CompletedProcess(command, entry["returncode"], self.own(entry["stdout"]),
                                           self.own(entry["stderr"]))


def load(directory: str, key: str) -> Optional[dict]:
    """The entry stored under a key, or None when there is none that can be read whole."""
    try:
        written, _, body = read(os.path.join(directory, key)).partition(b"\n")
        if written.decode("ascii") != digest(body):
            return None
        entry = json.loads(body)
        if not (type(entry["returncode"]) is int and isinstance(entry["stdout"], str)
                and isinstance(entry["stderr"], str)):
            return None
        for relative, held in entry["files"].items():
            if os.path.isabs(relative) or ".." in relative.split("/"):
                return None
            if held is not None:
                base64.b64decode(held, validate=True)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return entry


def store(directory: str, key: str, entry: dict) -> None:
    """Write an entry under a temporary name and rename it into place; a directory that cannot take it stores nothing."""
    body = json.dumps(entry).encode("utf-8")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix="writing-", delete=False) as handle:
            temporary = handle.name
            handle.write(digest(body).encode("ascii") + b"\n" + body)
        os.replace(temporary, os.path.join(directory, key))
    except OSError:
        if temporary:
            with contextlib.suppress(OSError):
                os.remove(temporary)


def execute(command: List[str], cwd: str, output: str, environment: Optional[Dict[str, str]],
            run: Callable[[], subprocess.CompletedProcess]) -> subprocess.CompletedProcess:
    """What `run` would give for a KiCad command writing `output`, from an earlier identical one where allowed.

    `run` raising, as it does for a command that timed out or could not start,
    passes through with nothing stored.
    """
    check = _CHECK
    if check is None or not isinstance(environment, Environment):
        return run()
    check.outputs.add(os.path.realpath(output))
    try:
        place = Place(check, environment, cwd)
        key = place.key(command)
    except (Unkeyable, OSError, ValueError):
        return run()
    directory = os.environ.get(ENVIRONMENT)
    entry = environment.results.get(key)
    if entry is None and directory:
        entry = load(directory, key)
    if entry is not None:
        environment.results[key] = entry
        return place.restore(command, entry)
    before = place.snapshot()
    result = run()
    if result.returncode >= 0:
        entry = place.entry(result, before)
        environment.results[key] = entry
        if directory:
            store(directory, key, entry)
    return result
