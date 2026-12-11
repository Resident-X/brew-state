#!/usr/bin/env python3
"""List every verification unit with what it reads and the tools it needs, from its declaration.

A verification unit is the smallest piece of verification that runs in a process
of its own and gives its own verdict: a test module, a build, a build-time check,
a firmware unit-test suite, a host executable's run, the pre-order check of one
board design and the few single checks beside them. A build round can skip a unit
only while it knows everything the unit reads, so every unit declares its reads,
and this is the one reader of those declarations.

Where a declaration lives:

- A Python test module declares itself in a module-level value, UNIT_READS, a
  mapping read with the module's source and never by running it.
- Every other unit, and every product, is declared in a tier's declaration file,
  verification-units.yaml, anywhere in the working tree. It names tasks by name,
  never by the file defining them, so the task definitions can move between task
  files without a declaration changing. The same file names the suites, the
  folders whose test modules are units, and the discovery rules that find the
  other units from the commands of the tasks that run them or from the files
  that exist.

What a declaration lists, under these keys and no others:

- paths: repository paths it reads, each a file, a folder taken whole (ending
  in "/") or a glob, expanded against the working tree;
- committed: the same, read from the last commit rather than the working tree,
  and listed with that mark;
- products: named products, shared outputs declared once with their own reads
  and tools, whose inputs and tools the unit inherits, transitively;
- tools: the tools it needs, by name, from the closed list in TOOLS, each listed
  with the version a query for that tool gives, or "absent".

A tier's declaration file also says how its units are run one by one, so a build
round can run exactly the units it selects. Under runners, each entry names a
unit kind and the task whose units of that kind it runs, and how:

- run: own-command runs each selected unit's own command, the one of the task's
  commands the unit was discovered from, as the task runner compiles it, in the
  task's folder;
- run: command runs the one command of the task holding the text under command,
  as the task runner compiles it, in the task's folder, with the words under
  select added once for each selected unit;
- run: task runs the task itself, with the words under select added after its
  "--" once for each selected unit, so the task's own environment applies.

With alone: true each selected unit is run in a run of its own, as a tool that
takes one unit at a time needs. A note is a statement about what the runner
leaves out, which the round's closing lines print after each unit it ran. In select, {name} is the unit's name (its id
after the kind), {file} its own file and {module} that file's name without its
folder and suffix. A new kind of
unit so brings its runner with its declaration, and the gate does not change.

A unit's inputs are its own file or files, the repository modules they import
(followed transitively, through function-level and conditional imports and the
folders a module adds to the import path), its declared paths and the inputs of
every product it names. A declaration naming a path matching no file, an unknown
product or an unknown tool, or products that consume each other in a cycle, is
refused, naming the unit and the entry. A unit discovered with no declaration is
listed as undeclared, never given empty inputs, and a discovery that finds no
unit is refused.

Usage: unit_reads.py [--root DIR] [--format text|json] [--unit ID ...]
Exit status: 0 when every declaration was read, 1 when one is refused.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import fnmatch
import glob
import json
import os
import re
import shlex
import subprocess
import sys
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

#: The name every tier's declaration file has.
DECLARATION_FILE = "verification-units.yaml"

#: The module-level value a Python test module declares itself in.
MODULE_VALUE = "UNIT_READS"

#: The keys a declaration may hold, in a module or in a tier's file.
DECLARATION_KEYS = ("paths", "committed", "products", "tools")

#: What a test module is called in a suite folder.
TEST_MODULE = "test*.py"

#: The folders never walked for files or declarations: version control, build
#: output, provisioned tools and caches the working tree carries but does not hold.
SKIPPED_FOLDERS = {".git", ".pio", ".tooling", "__pycache__", "node_modules", ".venv"}

#: The single file the printed case's CAD environment is pinned in.
CAD_PINS = "hardware/cad-environment.txt"


class Refused(Exception):
    """A declaration that cannot be read as written, naming the unit and the entry."""

    def __init__(self, unit: str, entry: str, reason: str):
        super().__init__(f"{unit}: {entry}: {reason}")
        self.unit, self.entry, self.reason = unit, entry, reason

    def record(self) -> dict:
        return {"unit": self.unit, "entry": self.entry, "reason": self.reason}


# --- The closed list of tools ------------------------------------------------------


def _first_line(command: Sequence[str], pattern: str = r"(\d+(?:\.\d+)+\S*)") -> Tuple[str, str]:
    """Run a version query; ("present", version) or ("absent", why)."""
    try:
        done = subprocess.run(list(command), capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return "absent", f"{command[0]} could not be run ({error.__class__.__name__})"
    text = (done.stdout or "") + "\n" + (done.stderr or "")
    if done.returncode != 0:
        return "absent", f"{command[0]} exited {done.returncode} when asked its version"
    found = re.search(pattern, text)
    if not found:
        return "absent", f"{command[0]} printed no version"
    return "present", found.group(1)


def _executable(environment: Dict[str, str], variable: str, default: str) -> str:
    return environment.get(variable) or default


def _platform_version(name: str, environment: Dict[str, str]) -> Tuple[str, str]:
    core = environment.get("PLATFORMIO_CORE_DIR") or os.path.join(environment.get("HOME", ""), ".platformio")
    manifest = os.path.join(core, "platforms", name, "platform.json")
    try:
        with open(manifest, encoding="utf-8") as handle:
            version = json.load(handle).get("version")
    except (OSError, ValueError):
        return "absent", f"no installed platform {name} under {core}"
    return ("present", str(version)) if version else ("absent", f"{manifest} states no version")


def _emulator(root: str, environment: Dict[str, str]) -> Tuple[str, str]:
    candidates = [environment["RENODE"]] if environment.get("RENODE") else sorted(
        glob.glob(os.path.join(root, ".tooling", "renode-*", "renode")))
    for candidate in candidates:
        if os.access(candidate, os.X_OK):
            return _first_line([candidate, "--version"])
    return "absent", "no emulator provisioned under .tooling (task fw:emulate:provision) and RENODE unset"


def cad_pins(root: str) -> List[Tuple[str, str]]:
    """The CAD environment's pins, (name, version) in file order, from the single pin file."""
    pins = []
    with open(os.path.join(root, CAD_PINS), encoding="utf-8") as handle:
        for line in handle:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            name, separator, version = line.partition("==")
            if not separator or not name.strip() or not version.strip():
                raise ValueError(f"{CAD_PINS}: {line!r} is not name==version")
            pins.append((name.strip(), version.strip()))
    if not pins or pins[0][0] != "python":
        raise ValueError(f"{CAD_PINS}: the first pin must be python==<version>")
    return pins


def _cad_python(root: str, environment: Dict[str, str]) -> Tuple[str, str]:
    venv = environment.get("CAD_VENV") or os.path.join(
        environment.get("XDG_CACHE_HOME") or os.path.join(environment.get("HOME", ""), ".cache"),
        "brew-state", "cad")
    interpreter = environment.get("CAD_PYTHON") or os.path.join(venv, "bin", "python")
    try:
        pins = cad_pins(root)
    except (OSError, ValueError) as error:
        return "absent", f"the pin file cannot be read ({error})"
    if not os.access(interpreter, os.X_OK):
        return "absent", f"no CAD environment at {interpreter} (task hw:cad creates it)"
    return "present", " ".join(f"{name}=={version}" for name, version in pins)


#: The task file's variables the tool queries read from the environment, which the task file gives
#: defaults. A round hands the task file's resolved value of each to the gate, so a tool found only
#: through the default is found as the tasks will find it.
TOOL_VARIABLES = ("CC", "PIO", "KICAD_CLI", "RESVG", "GERBONARA_PYTHON", "BLENDER", "NODE", "CAD_PYTHON")


#: Every tool a unit may name, and the query that asks it its version. The list is
#: closed: a name not here is refused, because nothing would know how to ask it.
TOOLS: Dict[str, Callable[[str, Dict[str, str]], Tuple[str, str]]] = {
    "cc": lambda root, env: _first_line([_executable(env, "CC", "cc"), "--version"]),
    "platformio": lambda root, env: _first_line([_executable(env, "PIO", "pio"), "--version"]),
    "platformio-native": lambda root, env: _platform_version("native", env),
    "platformio-ststm32": lambda root, env: _platform_version("ststm32", env),
    "kicad": lambda root, env: _first_line([_executable(env, "KICAD_CLI", "kicad-cli"), "version"]),
    "resvg": lambda root, env: _first_line([_executable(env, "RESVG", "resvg"), "--version"]),
    "gerbonara": lambda root, env: _first_line(
        [_executable(env, "GERBONARA_PYTHON", "python3"), "-c", "import gerbonara; print(gerbonara.__version__)"]),
    "emulator": _emulator,
    "git": lambda root, env: _first_line(["git", "--version"]),
    "python": lambda root, env: ("present", ".".join(str(part) for part in sys.version_info[:3])),
    "blender": lambda root, env: _first_line([_executable(env, "BLENDER", "blender"), "--version"]),
    "node": lambda root, env: _first_line([_executable(env, "NODE", "node"), "--version"]),
    "cad-python": _cad_python,
}


def tool_version(name: str, root: str, environment: Optional[Dict[str, str]] = None,
                 cache: Optional[Dict[str, dict]] = None) -> dict:
    """{"name", "state", "version"} for one tool on the closed list; absent is a result, not an error."""
    if cache is not None and name in cache:
        return cache[name]
    state, value = TOOLS[name](root, dict(os.environ if environment is None else environment))
    result = {"name": name, "state": state, "version": value if state == "present" else None}
    if state != "present":
        result["why"] = value
    if cache is not None:
        cache[name] = result
    return result


# --- The files of the working tree --------------------------------------------------


class Files:
    """The files of the working tree and of the last commit, as repository paths."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self._working: Optional[List[str]] = None
        self._committed: Optional[List[str]] = None
        self._set: Optional[Set[str]] = None

    @property
    def working_set(self) -> Set[str]:
        if self._set is None:
            self._set = set(self.working)
        return self._set

    @property
    def working(self) -> List[str]:
        if self._working is None:
            listed = self._git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
            if listed is None:
                listed = []
                for folder, folders, names in os.walk(self.root):
                    folders[:] = sorted(name for name in folders if name not in SKIPPED_FOLDERS)
                    for name in names:
                        listed.append(os.path.relpath(os.path.join(folder, name), self.root).replace(os.sep, "/"))
            self._working = sorted(path for path in set(listed) if os.path.lexists(os.path.join(self.root, path)))
        return self._working

    @property
    def committed(self) -> List[str]:
        if self._committed is None:
            listed = self._git("ls-tree", "-r", "--name-only", "-z", "HEAD")
            self._committed = sorted(listed or [])
        return self._committed

    def _git(self, *arguments: str) -> Optional[List[str]]:
        if not os.path.isdir(os.path.join(self.root, ".git")) and not os.path.isfile(os.path.join(self.root, ".git")):
            return None
        try:
            done = subprocess.run(["git", "-C", self.root, *arguments], capture_output=True, text=True, check=False)
        except OSError:
            return None
        if done.returncode != 0:
            return None
        return [path for path in done.stdout.split("\0") if path]


def is_glob(entry: str) -> bool:
    return any(character in entry for character in "*?[")


def glob_pattern(entry: str) -> "re.Pattern[str]":
    """A repository glob as a pattern: * and ? stay within a folder, ** crosses folders."""
    out, index = [], 0
    while index < len(entry):
        if entry.startswith("**/", index):
            out.append("(?:.*/)?")
            index += 3
        elif entry.startswith("**", index):
            out.append(".*")
            index += 2
        elif entry[index] == "*":
            out.append("[^/]*")
            index += 1
        elif entry[index] == "?":
            out.append("[^/]")
            index += 1
        elif entry[index] == "[":
            end = entry.find("]", index + 1)
            if end == -1:
                out.append(re.escape(entry[index]))
                index += 1
            else:
                out.append("[" + entry[index + 1:end].replace("\\", "\\\\") + "]")
                index = end + 1
        else:
            out.append(re.escape(entry[index]))
            index += 1
    return re.compile("".join(out) + r"\Z")


def expand(entry: str, files: Sequence[str]) -> List[str]:
    """The files one declared entry selects: a file, a folder taken whole, or a glob.

    A glob ending in "/" selects every file under each folder it matches.
    """
    if entry.endswith("/"):
        if is_glob(entry):
            return _under_matched_folders(entry, files)
        return [path for path in files if path.startswith(entry)]
    if is_glob(entry):
        pattern = glob_pattern(entry)
        return [path for path in files if pattern.match(path)]
    return [entry] if entry in files else []


def _prefixes(path: str) -> List[str]:
    parts = path.split("/")
    return ["/".join(parts[:count]) for count in range(1, len(parts))]


def _under_matched_folders(entry: str, files: Sequence[str]) -> List[str]:
    """The files under every folder a glob ending in "/" matches, taken whole."""
    if not entry.endswith("/"):
        return []
    pattern = glob_pattern(entry[:-1])
    return [path for path in files if any(pattern.match(prefix) for prefix in _prefixes(path))]


# --- Imports ---------------------------------------------------------------------


def _evaluate(node: ast.AST, names: Dict[str, object], module_file: str) -> Optional[object]:
    """Work out a path expression built from __file__, literals and os.path or pathlib calls."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        if node.id == "__file__":
            return module_file
        return names.get(node.id)
    if isinstance(node, ast.Attribute):
        base = _evaluate(node.value, names, module_file)
        if isinstance(base, _Pure) and node.attr == "parent":
            return _Pure(os.path.dirname(base.path))
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _evaluate(node.left, names, module_file)
        right = _evaluate(node.right, names, module_file)
        if isinstance(left, _Pure) and isinstance(right, str):
            return _Pure(os.path.join(left.path, right))
        return None
    if isinstance(node, ast.Call):
        function = _dotted(node.func)
        arguments = [_evaluate(argument, names, module_file) for argument in node.args]
        if function in ("str", "os.fspath") and len(arguments) == 1:
            value = arguments[0]
            return value.path if isinstance(value, _Pure) else value if isinstance(value, str) else None
        if function in ("Path", "pathlib.Path") and arguments and all(isinstance(a, (str, _Pure)) for a in arguments):
            return _Pure(os.path.join(*[a.path if isinstance(a, _Pure) else a for a in arguments]))
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute"):
            base = _evaluate(node.func.value, names, module_file)
            return _Pure(os.path.abspath(base.path)) if isinstance(base, _Pure) else None
        if any(not isinstance(argument, str) for argument in arguments) or not arguments:
            return None
        if function == "os.path.join":
            return os.path.join(*arguments)
        if function == "os.path.dirname" and len(arguments) == 1:
            return os.path.dirname(arguments[0])
        if function in ("os.path.abspath", "os.path.realpath", "os.path.normpath") and len(arguments) == 1:
            return os.path.normpath(os.path.join(os.path.dirname(module_file), arguments[0])) \
                if not os.path.isabs(arguments[0]) else os.path.normpath(arguments[0])
    return None


class _Pure:
    def __init__(self, path: str):
        self.path = os.path.normpath(path)


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else ""
    return ""


@dataclasses.dataclass
class _ModuleFacts:
    imports: List[Tuple[str, int, Tuple[str, ...]]]  # (module, level, names imported from it)
    added_paths: List[str]  # absolute folders the module adds to the import path
    error: Optional[str] = None  # why the module could not be read or parsed, when it could not


_FACTS: Dict[str, _ModuleFacts] = {}


def _module_facts(path: str) -> _ModuleFacts:
    """What one module imports and adds to the import path, read once per process."""
    if path not in _FACTS:
        _FACTS[path] = _read_module_facts(path)
    return _FACTS[path]


def _read_module_facts(path: str) -> _ModuleFacts:
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
    except (OSError, SyntaxError, ValueError) as error:
        return _ModuleFacts([], [], f"{error.__class__.__name__}: {error}")
    names: Dict[str, object] = {}
    imports: List[Tuple[str, int, Tuple[str, ...]]] = []
    added: List[str] = []
    module_file = os.path.abspath(path)
    for node in _in_order(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            value = _evaluate(node.value, names, module_file)
            if value is not None:
                names[node.targets[0].id] = value
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((alias.name, 0, ()))
        elif isinstance(node, ast.ImportFrom):
            imports.append((node.module or "", node.level, tuple(alias.name for alias in node.names)))
        elif isinstance(node, ast.Call):
            function = _dotted(node.func)
            if function in ("sys.path.insert", "sys.path.append") and node.args:
                value = _evaluate(node.args[-1], names, module_file)
                value = value.path if isinstance(value, _Pure) else value
                if isinstance(value, str):
                    added.append(os.path.normpath(value if os.path.isabs(value)
                                                  else os.path.join(os.path.dirname(module_file), value)))
            elif function in ("importlib.import_module", "import_module", "__import__") and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    imports.append((first.value, 0, ()))
    return _ModuleFacts(imports, added)


def _in_order(tree: ast.AST) -> Iterable[ast.AST]:
    """Every node, parents before children and in source order, so an assignment is seen before its use."""
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def _find_module(name: str, search: Sequence[str]) -> List[str]:
    """The files `import name` loads from the first folder that holds it: each package's
    __init__.py on the way and the module itself."""
    parts = name.split(".")
    for folder in search:
        found = []
        current = folder
        for index, part in enumerate(parts):
            package = os.path.join(current, part)
            last = index == len(parts) - 1
            if os.path.isfile(os.path.join(package, "__init__.py")):
                found.append(os.path.join(package, "__init__.py"))
                current = package
                continue
            if last and os.path.isfile(package + ".py"):
                found.append(package + ".py")
                current = None
                break
            found = []
            break
        if found:
            return found
    return []


def import_closure(own: Sequence[str], root: str, extra_search: Sequence[str] = (),
                   owner: Optional[str] = None) -> List[str]:
    """The repository modules the files import, transitively, as repository paths.

    Each module's imports are resolved against the folders it and the modules that
    led to it add to the import path, its own folder and the folders given, in
    that order, the first folder holding the module winning as Python's does. A
    module found outside the repository is not followed. When an owner is named, a
    module on the way that cannot be read or parsed refuses the owner, naming the
    module, since its imports cannot be told and the closure would be narrower than
    what runs.
    """
    root = os.path.abspath(root)
    seen: Set[str] = set()
    found: Set[str] = set()
    queue: List[Tuple[str, Tuple[str, ...]]] = []
    for path in own:
        absolute = os.path.join(root, path)
        if absolute.endswith(".py") and os.path.isfile(absolute):
            queue.append((absolute, tuple(os.path.abspath(os.path.join(root, folder)) for folder in extra_search)))
    while queue:
        path, inherited = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        facts = _module_facts(path)
        if facts.error is not None and owner is not None:
            raise Refused(owner, os.path.relpath(path, root).replace(os.sep, "/"),
                          f"is a module the unit loads that cannot be parsed ({facts.error}), so what it imports "
                          "cannot be told")
        search = tuple(reversed(facts.added_paths)) + (os.path.dirname(path),) + inherited
        package_dir = os.path.dirname(path)
        for name, level, imported in facts.imports:
            candidates: List[str] = []
            if level:
                base = package_dir
                for _ in range(level - 1):
                    base = os.path.dirname(base)
                if name:
                    candidates += _find_module(name, (base,))
                    module_dir = os.path.join(base, *name.split("."))
                else:
                    module_dir = base
                for item in imported:
                    candidates += _find_module(item, (module_dir,))
            else:
                candidates += _find_module(name, search)
                if candidates and candidates[-1].endswith("__init__.py"):
                    package = os.path.dirname(candidates[-1])
                    for item in imported:
                        candidates += _find_module(item, (package,))
            for candidate in candidates:
                candidate = os.path.abspath(candidate)
                if not candidate.startswith(root + os.sep):
                    continue
                found.add(candidate)
                queue.append((candidate, search))
    own_absolute = {os.path.abspath(os.path.join(root, path)) for path in own}
    return sorted(os.path.relpath(path, root).replace(os.sep, "/") for path in found - own_absolute)


# --- Task files --------------------------------------------------------------------


#: The top-level settings of a task file that the key holds; any other changes how tasks run and is refused.
TASK_FILE_KEYS = ("version", "vars", "env", "includes", "tasks")
#: The settings of an include entry that the key holds or that change nothing a command does; any other changes how
#: the included tasks run and is refused.
INCLUDE_KEYS = ("taskfile", "flatten", "optional", "internal", "aliases", "excludes", "vars")
#: The settings of a task a command runner leaves out of its run besides those the key holds (commands, folder,
#: environment, variables): documentation and output only, which change nothing a command does.
TASK_NOTES = ("desc", "summary", "aliases", "label", "silent", "interactive", "internal")


def task_definitions(root: str, yaml) -> Dict[str, dict]:
    """Every task the task files define, by the name it is run under:
    {name: {"file", "dir", "cmds", "env", "vars", "deps", "body", "scope"}}, where "body" is the task as its
    file writes it and "scope" is the variables and environment the task's file and the root task file declare
    for every task they hold, with the include entry that brought the file in ("include", None for the root).

    The top task file is Taskfile.yml at the root; a task file it includes adds its
    tasks under the include's namespace (none when flattened), read the same way.
    """
    definitions: Dict[str, dict] = {}
    root_scope: Dict[str, object] = {}

    def read(path: str, namespace: str, seen: Tuple[str, ...], entry=None, inherited: Optional[str] = None) -> None:
        if path in seen:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                document = yaml.safe_load(handle) or {}
        except (OSError, yaml.YAMLError):
            return
        folder = os.path.dirname(path)
        unknown = sorted(str(key) for key in document if key not in TASK_FILE_KEYS)
        refused = (f"{os.path.relpath(path, root).replace(os.sep, '/')} sets {', '.join(unknown)}, which the key "
                   "does not hold and the round's runs do not apply") if unknown else inherited
        if not seen:
            root_scope.update(vars=document.get("vars") or {}, env=document.get("env") or {}, refused=refused)
        scope = {"vars": document.get("vars") or {}, "env": document.get("env") or {}, "root": root_scope,
                 "include": entry, "refused": refused}
        for name, task in (document.get("tasks") or {}).items():
            full = f"{namespace}:{name}" if namespace else str(name)
            body = task if isinstance(task, dict) else {}
            definitions.setdefault(full, {
                "file": os.path.relpath(path, root).replace(os.sep, "/"),
                "dir": body.get("dir"),
                "cmds": _commands(task),
                "env": body.get("env") or {},
                "vars": body.get("vars") or {},
                "deps": body.get("deps") or [],
                "body": task,
                "scope": scope,
            })
        for key, include in (document.get("includes") or {}).items():
            target = include if isinstance(include, str) else (include or {}).get("taskfile")
            flatten = isinstance(include, dict) and bool(include.get("flatten"))
            if not target:
                continue
            target = os.path.join(folder, target)
            if os.path.isdir(target):
                target = os.path.join(target, "Taskfile.yml")
            inner = namespace if flatten else (f"{namespace}:{key}" if namespace else str(key))
            extra = sorted(str(word) for word in include if word not in INCLUDE_KEYS) if isinstance(include, dict) else []
            unapplied = (f"the include {key} of {os.path.relpath(path, root).replace(os.sep, '/')} sets "
                         f"{', '.join(extra)}, which the key does not hold and the round's runs do not apply") if extra else None
            read(os.path.normpath(target), inner, seen + (path,), include, unapplied or inherited)

    read(os.path.join(root, "Taskfile.yml"), "", ())
    return definitions


def _commands(task) -> List[str]:
    if not isinstance(task, dict):
        return [task] if isinstance(task, str) else []
    commands = []
    for command in task.get("cmds") or []:
        if isinstance(command, str):
            commands.append(command.strip())
        elif isinstance(command, dict) and isinstance(command.get("cmd"), str):
            commands.append(command["cmd"].strip())
    return commands


# --- Declarations ------------------------------------------------------------------


@dataclasses.dataclass
class Declaration:
    paths: List[str]
    committed: List[str]
    products: List[str]
    tools: List[str]


@dataclasses.dataclass
class Unit:
    id: str
    kind: str
    task: Optional[str]
    files: List[str]
    declaration: Optional[Declaration]
    source: str  # where the declaration is, or would be
    search: Tuple[str, ...] = ()  # extra import folders, repository paths
    command: Optional[str] = None
    listing: Optional[str] = None
    dependencies: Optional[str] = None  # the folder a build leaves its compiler dependency output in


#: How a runner runs the units it is declared for.
RUNNER_MODES = ("own-command", "command", "task")


@dataclasses.dataclass
class Runner:
    """How the units of one kind that one task runs are run one by one (see runners above)."""
    kind: str
    task: str
    run: str
    source: str
    command: Optional[str] = None
    select: List[str] = dataclasses.field(default_factory=list)
    alone: bool = False
    note: str = ""

    def words(self, unit: "Unit") -> List[str]:
        """The words added for one unit, its placeholders filled in."""
        name = unit.id.split(":", 1)[1] if ":" in unit.id else unit.id
        own = unit.files[0] if unit.files else name
        module = os.path.splitext(os.path.basename(own))[0]
        return [word.replace("{name}", name).replace("{file}", own).replace("{module}", module)
                for word in self.select]


@dataclasses.dataclass
class Product:
    name: str
    files: List[str]
    declaration: Declaration
    source: str
    build: Optional[dict] = None
    dependencies: Optional[str] = None


def _declaration(unit: str, value, keys: Sequence[str] = DECLARATION_KEYS) -> Declaration:
    if not isinstance(value, dict):
        raise Refused(unit, MODULE_VALUE, "the declaration is not a mapping")
    unknown = sorted(str(key) for key in value if key not in keys)
    if unknown:
        raise Refused(unit, unknown[0], f"is not a declaration key (the keys are {', '.join(keys)})")
    lists = {}
    for key in DECLARATION_KEYS:
        entries = value.get(key, [])
        if not isinstance(entries, list) or not all(isinstance(entry, str) and entry for entry in entries):
            raise Refused(unit, key, "is not a list of non-empty strings")
        lists[key] = list(entries)
    return Declaration(**lists)


def module_declaration(path: str, unit: str) -> Optional[Declaration]:
    """The UNIT_READS value a module states, read from its source; None when it states none."""
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
    except (OSError, SyntaxError, ValueError) as error:
        raise Refused(unit, MODULE_VALUE, f"the module cannot be read ({error})")
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(target, ast.Name) and target.id == MODULE_VALUE for target in targets):
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                raise Refused(unit, MODULE_VALUE, "is not a literal that can be read without running the module")
            return _declaration(unit, value)
    return None


@dataclasses.dataclass
class Catalogue:
    root: str
    units: List[Unit]
    products: Dict[str, Product]
    refusals: List[Refused]
    tasks: Dict[str, dict]
    runners: List[Runner] = dataclasses.field(default_factory=list)

    def runner(self, unit: Unit) -> Optional[Runner]:
        """The runner declared for a unit's kind and task, or None when none is."""
        for runner in self.runners:
            if runner.kind == unit.kind and runner.task == unit.task:
                return runner
        return None


def _load_yaml():
    try:
        import yaml  # noqa: PLC0415
    except ImportError:
        sys.stderr.write("unit_reads: CANNOT RUN | PyYAML is not installed for this Python\n")
        raise SystemExit(2)
    return yaml


def _runner(value, source: str, tasks: Dict[str, dict]) -> Runner:
    """One runner entry of a tier's declaration file, read and checked against the tasks."""
    if not isinstance(value, dict):
        raise Refused(source, "runners", f"an entry is not a mapping ({value!r})")
    kind, task, mode = value.get("kind"), value.get("task"), value.get("run")
    label = f"runner {kind} of {task}"
    extra = sorted(set(value) - {"kind", "task", "run", "command", "select", "alone", "note"})
    if extra:
        raise Refused(label, extra[0], "is not a key of a runner (the keys are kind, task, run, command, select, alone "
                                       "and note)")
    note = value.get("note", "")
    if not isinstance(note, str) or (not note and "note" in value):
        raise Refused(label, "note", "is not a non-empty text")
    alone = value.get("alone", False)
    if not isinstance(alone, bool):
        raise Refused(label, "alone", "is not true or false")
    if not isinstance(kind, str) or not kind or not isinstance(task, str) or not task:
        raise Refused(source, "runners", f"an entry names no kind or no task ({value!r})")
    if task not in tasks:
        raise Refused(label, "task", f"names a task no task file defines ({task})")
    if mode not in RUNNER_MODES:
        raise Refused(label, "run", f"is not one of {', '.join(RUNNER_MODES)} ({mode!r})")
    select = value.get("select", [])
    if not isinstance(select, list) or not all(isinstance(word, str) and word for word in select):
        raise Refused(label, "select", "is not a list of non-empty strings")
    command = value.get("command")
    if mode == "command":
        if not isinstance(command, str) or not command:
            raise Refused(label, "command", "a runner that runs one of the task's commands names the text it holds")
        matching = [line for line in tasks[task]["cmds"] if command in line]
        if len(matching) != 1:
            raise Refused(label, "command", f"{len(matching)} of {task}'s commands hold {command!r}, not exactly one")
    elif command is not None:
        raise Refused(label, "command", f"only a runner whose run is command names one ({mode} does not)")
    if mode == "own-command" and select:
        raise Refused(label, "select", "a runner that runs each unit's own command adds nothing to it")
    return Runner(kind, task, mode, source, command, list(select), alone or mode == "own-command", note)


def declaration_files(files: Files) -> List[str]:
    return [path for path in files.working
            if os.path.basename(path) == DECLARATION_FILE
            and not any(part in SKIPPED_FOLDERS for part in path.split("/"))]


def _unit_id(kind: str, name: str) -> str:
    return f"{kind}:{name}"


def discover(root: str, yaml=None, modules: Optional[Set[str]] = None) -> Catalogue:
    """Every unit of every kind, with its declaration or none, and every product. A caller that asks about
    particular test modules names them in modules, and only those test modules are read and listed, so asking
    about one unit does not read every other's declaration."""
    yaml = yaml or _load_yaml()
    root = os.path.abspath(root)
    files = Files(root)
    tasks = task_definitions(root, yaml)
    refusals: List[Refused] = []
    units: Dict[str, Unit] = {}
    declared: Dict[str, Tuple[dict, str]] = {}
    products: Dict[str, Product] = {}
    suites: List[Tuple[dict, str]] = []
    rules: List[Tuple[dict, str]] = []
    runners: List[Runner] = []

    for source in declaration_files(files):
        try:
            with open(os.path.join(root, source), encoding="utf-8") as handle:
                document = yaml.safe_load(handle) or {}
        except (OSError, yaml.YAMLError) as error:
            refusals.append(Refused(source, DECLARATION_FILE, f"cannot be read ({error})"))
            continue
        if not isinstance(document, dict):
            refusals.append(Refused(source, DECLARATION_FILE, "is not a mapping"))
            continue
        unknown = sorted(key for key in set(document) - {"suites", "products", "units", "discover", "runners"}
                         if not (isinstance(document[key], list) and all(isinstance(item, str) for item in document[key])))
        if unknown:
            refusals.append(Refused(source, unknown[0], "is not a key of a tier's declaration file "
                                                        "(the keys are suites, products, units, discover and "
                                                        "runners, beside lists of paths kept for YAML anchors)"))
        for value in document.get("runners") or []:
            try:
                runners.append(_runner(value, source, tasks))
            except Refused as refusal:
                refusals.append(refusal)
        for suite in document.get("suites") or []:
            suites.append((suite, source))
        for rule in document.get("discover") or []:
            rules.append((rule, source))
        for name, value in (document.get("products") or {}).items():
            name = str(name)
            if name in products:
                refusals.append(Refused(f"product {name}", source, f"is declared again, first in {products[name].source}"))
                continue
            try:
                body = dict(value or {})
                build = body.pop("build", None)
                dependencies = body.pop("dependencies", None)
                own = body.pop("files", [])
                if not isinstance(own, list):
                    raise Refused(f"product {name}", "files", "is not a list")
                products[name] = Product(name, list(own), _declaration(f"product {name}", body), source, build,
                                         str(dependencies) if dependencies else None)
            except Refused as refusal:
                refusals.append(refusal)
        for value in document.get("units") or []:
            identifier = (value or {}).get("id") if isinstance(value, dict) else None
            if not isinstance(identifier, str) or ":" not in identifier:
                refusals.append(Refused(source, "units", f"an entry has no id of the form kind:name ({value!r})"))
                continue
            if identifier in declared:
                refusals.append(Refused(identifier, source, f"is declared again, first in {declared[identifier][1]}"))
                continue
            declared[identifier] = (value, source)

    # Python test modules: every test module in a declared suite folder.
    for suite, source in suites:
        folder = str((suite or {}).get("tests", "")).rstrip("/")
        task = (suite or {}).get("task")
        if not folder or not os.path.isdir(os.path.join(root, folder)):
            refusals.append(Refused(source, f"suite {folder or '(none)'}", "names no folder in the working tree"))
            continue
        if task not in tasks:
            refusals.append(Refused(source, f"suite {folder}", f"names a task no task file defines ({task})"))
        pattern = str((suite or {}).get("modules", TEST_MODULE))
        own_extra = [str(path) for path in (suite or {}).get("support", [])]
        search = tuple(str(path).rstrip("/") for path in (suite or {}).get("search", [folder]))
        for path in files.working:
            if os.path.dirname(path) != folder or not fnmatch.fnmatch(os.path.basename(path), pattern):
                continue
            unit_id = path
            if modules is not None and unit_id not in modules:
                continue
            try:
                declaration = module_declaration(os.path.join(root, path), unit_id)
            except Refused as refusal:
                refusals.append(refusal)
                declaration = None
            support = [entry for entry in own_extra if entry in files.working_set]
            units[unit_id] = Unit(unit_id, "test-module", task, [path] + support, declaration, path, search)

    # Every other unit: discovered by its tier's rules, declared in its tier's file.
    discovered: Dict[str, Tuple[str, Optional[str], Optional[str], str, Optional[str]]] = {}
    for rule, source in rules:
        kind = (rule or {}).get("kind")
        if not isinstance(kind, str) or not kind:
            refusals.append(Refused(source, "discover", f"a rule names no kind ({rule!r})"))
            continue
        if "glob" in rule:
            pattern = glob_pattern(str(rule["glob"]))
            folders = str(rule["glob"]).endswith("/")
            candidates = sorted({prefix + "/" for path in files.working for prefix in _prefixes(path)}) \
                if folders else files.working
            for path in candidates:
                if pattern.match(path):
                    name = os.path.basename(path.rstrip("/")) if rule.get("name") == "basename" else path
                    discovered.setdefault(_unit_id(kind, name), (kind, rule.get("task"), None, source,
                                                                  rule.get("dependencies")))
        elif "task" in rule:
            task = rule["task"]
            if task not in tasks:
                refusals.append(Refused(source, f"discover {kind}", f"names a task no task file defines ({task})"))
                continue
            pattern = re.compile(str(rule.get("pattern", r"(.+)")))
            for command in tasks[task]["cmds"]:
                found = pattern.search(command)
                if found:
                    name = rule.get("name") or (found.group(1) if found.groups() else command)
                    discovered.setdefault(_unit_id(kind, name), (kind, rule.get("unit_task", task), command, source,
                                                                  rule.get("dependencies")))
        else:
            refusals.append(Refused(source, f"discover {kind}", "a rule names neither a task nor a glob"))
    for unit_id, (kind, task, command, source, dependencies) in sorted(discovered.items()):
        value, where = declared.get(unit_id, (None, source))
        declaration, own, listing = None, [], None
        if value is not None:
            body = {key: item for key, item in value.items() if key in DECLARATION_KEYS}
            extra = sorted(set(value) - set(DECLARATION_KEYS) - {"id", "task", "files", "listing"})
            try:
                if extra:
                    raise Refused(unit_id, extra[0], "is not a key of a unit's declaration")
                declared_task = value.get("task")
                if declared_task is not None and declared_task not in tasks:
                    raise Refused(unit_id, "task", f"names a task no task file defines ({declared_task})")
                declaration = _declaration(unit_id, body)
                own = [str(path) for path in value.get("files", [])]
                listing = value.get("listing")
                task = declared_task or task
            except Refused as refusal:
                refusals.append(refusal)
                declaration = None
        if dependencies:
            dependencies = str(dependencies).replace("{name}", unit_id.split(":", 1)[1])
        units[unit_id] = Unit(unit_id, kind, task, own, declaration, where, (), command, listing, dependencies)
    for unit_id, (value, source) in sorted(declared.items()):
        if unit_id not in discovered:
            refusals.append(Refused(unit_id, source, "declares a unit nothing discovers: no rule of any tier "
                                                     "finds it among the tasks' commands or the files"))

    seen_runners: Dict[Tuple[str, str], str] = {}
    for runner in runners:
        if (runner.kind, runner.task) in seen_runners:
            refusals.append(Refused(f"runner {runner.kind} of {runner.task}", runner.source,
                                    f"is declared again, first in {seen_runners[(runner.kind, runner.task)]}"))
        seen_runners.setdefault((runner.kind, runner.task), runner.source)
    catalogue = Catalogue(root, sorted(units.values(), key=lambda unit: unit.id), products, refusals, tasks,
                          [runner for runner in runners if seen_runners[(runner.kind, runner.task)] == runner.source])
    if not catalogue.units:
        catalogue.refusals.append(Refused("(discovery)", "units", "no verification unit was found: no suite "
                                          "holds a test module and no rule finds a unit, and a reading that "
                                          "finds nothing to declare is refused rather than reported as complete"))
    return catalogue


# --- Resolution --------------------------------------------------------------------


@dataclasses.dataclass
class Inputs:
    files: Dict[str, bool]  # repository path -> read from the last commit
    tools: Set[str]
    products: List[str]
    entries: List[str] = dataclasses.field(default_factory=list)  # the declared entries, the products' included
    working: Set[str] = dataclasses.field(default_factory=set)  # the paths read from the working tree


def _working(declaration: Declaration, files: Files) -> Set[str]:
    """The paths a declaration reads from the working tree: its paths, not its committed entries."""
    found: Set[str] = set()
    for entry in declaration.paths:
        found.update(expand(entry, files.working))
    return found


def _expand_declaration(owner: str, declaration: Declaration, files: Files) -> Dict[str, bool]:
    inputs: Dict[str, bool] = {}
    for key, listing, committed in (("paths", files.working, False), ("committed", files.committed, True)):
        for entry in getattr(declaration, key):
            selected = expand(entry, listing)
            if not selected:
                where = "the last commit" if committed else "the working tree"
                raise Refused(owner, entry, f"names a path matching no file in {where}")
            for path in selected:
                inputs[path] = inputs.get(path, False) or committed
    for name in declaration.tools:
        if name not in TOOLS:
            raise Refused(owner, name, f"is not a tool on the closed list ({', '.join(sorted(TOOLS))})")
    return inputs


def declared_scripts(declaration: Declaration, files: Files) -> List[str]:
    """The repository Python files a declaration names one by one in its paths: the scripts a unit or product
    starts, whose own imports it loads in the process it starts and are therefore its inputs too."""
    return [entry for entry in declaration.paths
            if entry.endswith(".py") and not is_glob(entry) and entry in files.working_set]


class Resolver:
    """Works out each unit's and product's inputs and tools from a catalogue."""

    def __init__(self, catalogue: Catalogue):
        self.catalogue = catalogue
        self.files = Files(catalogue.root)
        self._products: Dict[str, Inputs] = {}

    def product(self, name: str, owner: str, chain: Tuple[str, ...] = ()) -> Inputs:
        if name in chain:
            raise Refused(owner, name, "products consume each other in a cycle: " + " -> ".join(chain + (name,)))
        if name in self._products:
            return self._products[name]
        product = self.catalogue.products.get(name)
        if product is None:
            raise Refused(owner, name, "names no declared product")
        label = f"product {name}"
        found = _expand_declaration(label, product.declaration, self.files)
        for path in product.files:
            if path not in self.files.working_set:
                raise Refused(label, path, "names a path matching no file in the working tree")
            found[path] = found.get(path, False)
        working = set(product.files) | _working(product.declaration, self.files)
        for path in import_closure(list(product.files) + declared_scripts(product.declaration, self.files),
                                   self.catalogue.root, owner=label):
            found.setdefault(path, False)
            working.add(path)
        tools = set(product.declaration.tools)
        consumed = []
        for inner in product.declaration.products:
            inherited = self.product(inner, label, chain + (name,))
            for path, committed in inherited.files.items():
                found[path] = found.get(path, False) or committed
            tools |= inherited.tools
            working |= inherited.working
            consumed += [inner] + [item for item in inherited.products if item not in consumed]
        entries = list(product.declaration.paths) + list(product.declaration.committed)
        for inner in product.declaration.products:
            entries += self._products[inner].entries
        self._products[name] = Inputs(found, tools, consumed, entries, working)
        return self._products[name]

    def unit(self, unit: Unit) -> Inputs:
        if unit.declaration is None:
            raise ValueError(f"{unit.id} has no declaration")
        found: Dict[str, bool] = {}
        for path in unit.files:
            if path not in self.files.working_set:
                raise Refused(unit.id, path, "names a path matching no file in the working tree")
            found[path] = False
        working = set(unit.files)
        for path in import_closure(unit.files, self.catalogue.root, unit.search, owner=unit.id):
            found.setdefault(path, False)
            working.add(path)
        for path, committed in _expand_declaration(unit.id, unit.declaration, self.files).items():
            found[path] = found.get(path, False) or committed
        for path in import_closure(declared_scripts(unit.declaration, self.files), self.catalogue.root,
                                   owner=unit.id):
            found.setdefault(path, False)
            working.add(path)
        working |= _working(unit.declaration, self.files)
        if unit.listing:
            for path in self.listed(unit):
                found.setdefault(path, False)
                working.add(path)
        tools = set(unit.declaration.tools)
        consumed: List[str] = []
        entries = list(unit.declaration.paths) + list(unit.declaration.committed)
        for name in unit.declaration.products:
            try:
                inherited = self.product(name, unit.id)
            except Refused as refusal:
                if refusal.unit == unit.id:
                    raise
                raise Refused(unit.id, name, f"the product cannot be read: {refusal.unit}: {refusal.entry}: "
                                             f"{refusal.reason}")
            for path, committed in inherited.files.items():
                found[path] = found.get(path, False) or committed
            tools |= inherited.tools
            entries += inherited.entries
            working |= inherited.working
            consumed += [name] + [item for item in inherited.products if item not in consumed]
        return Inputs(dict(sorted(found.items())), tools, consumed, entries, working)

    def listed(self, unit: Unit) -> List[str]:
        """The files a tool's own read listing gives for one unit, expanded against the working tree.

        The listing is a command in the unit's declaration, run from the root with
        the unit's name after the separator ({name} is replaced by the part of the
        unit's id after its kind), printing one repository path a line, a folder
        ending in "/".
        """
        name = unit.id.split(":", 1)[1]
        command = [part.replace("{name}", name) for part in shlex.split(str(unit.listing))]
        if command and command[0] in ("python", "python3"):
            command[0] = sys.executable
        try:
            done = subprocess.run(command, cwd=self.catalogue.root, capture_output=True, text=True, check=False)
        except OSError as error:
            raise Refused(unit.id, "listing", f"could not be run ({error})")
        if done.returncode != 0:
            raise Refused(unit.id, "listing", f"exited {done.returncode}: {done.stderr.strip()[:300]}")
        found: List[str] = []
        for line in done.stdout.splitlines():
            entry = line.strip()
            if not entry:
                continue
            if entry == "./":
                found += self.files.working
                continue
            found += expand(entry, self.files.working)
        return sorted(set(found))


def listing(catalogue: Catalogue, only: Sequence[str] = (), versions: bool = True,
            environment: Optional[Dict[str, str]] = None) -> dict:
    """The reader's whole answer: every unit with its inputs and tools, the undeclared and the refused."""
    resolver = Resolver(catalogue)
    cache: Dict[str, dict] = {}
    refusals = list(catalogue.refusals)
    units, undeclared = [], []
    for unit in catalogue.units:
        if only and unit.id not in only:
            continue
        if unit.declaration is None:
            if not any(refusal.unit == unit.id for refusal in refusals):
                undeclared.append({"id": unit.id, "kind": unit.kind, "task": unit.task, "where": unit.source})
            continue
        try:
            inputs = resolver.unit(unit)
        except Refused as refusal:
            refusals.append(refusal)
            continue
        tools = [tool_version(name, catalogue.root, environment, cache) if versions else {"name": name}
                 for name in sorted(inputs.tools)]
        units.append({
            "id": unit.id, "kind": unit.kind, "task": unit.task, "files": unit.files,
            "declared_in": unit.source,
            "inputs": [{"path": path, "committed": committed} for path, committed in inputs.files.items()],
            "products": inputs.products, "tools": tools,
        })
    products = []
    for name in sorted(catalogue.products):
        try:
            inputs = resolver.product(name, f"product {name}")
        except Refused as refusal:
            if not any(r.unit == refusal.unit and r.entry == refusal.entry for r in refusals):
                refusals.append(refusal)
            continue
        products.append({"name": name, "declared_in": catalogue.products[name].source,
                         "inputs": [{"path": path, "committed": committed}
                                    for path, committed in sorted(inputs.files.items())],
                         "products": inputs.products, "tools": sorted(inputs.tools)})
    seen, unique = set(), []
    for refusal in refusals:
        key = (refusal.unit, refusal.entry, refusal.reason)
        if key not in seen:
            seen.add(key)
            unique.append(refusal)
    return {"units": units, "undeclared": undeclared, "products": products,
            "refusals": [refusal.record() for refusal in unique]}


def inputs_of(root: str, unit_id: str) -> Dict[str, bool]:
    """One unit's inputs, each marked True when read from the last commit; KeyError for a unit nothing
    discovers, Refused for one whose declaration is missing or refused."""
    catalogue = discover(root, modules={unit_id})
    for unit in catalogue.units:
        if unit.id == unit_id:
            if unit.declaration is None:
                raise Refused(unit_id, MODULE_VALUE, "the unit declares nothing it reads")
            return Resolver(catalogue).unit(unit).files
    raise KeyError(unit_id)


def union(catalogue: Catalogue, tasks: Sequence[str]) -> Tuple[List[str], List[dict]]:
    """The inputs of every unit run by one of the tasks, read from the working tree, and the refusals met.

    A unit with no declaration, or one whose declaration is refused, is reported as
    a refusal, since a union missing its reads is not the union of the declared inputs.
    """
    resolver = Resolver(catalogue)
    found: Set[str] = set()
    refusals = [refusal.record() for refusal in catalogue.refusals]
    for unit in catalogue.units:
        if unit.task not in tasks:
            continue
        if unit.declaration is None:
            refusals.append({"unit": unit.id, "entry": MODULE_VALUE, "reason": "the unit declares nothing it reads"})
            continue
        try:
            found |= set(resolver.unit(unit).files)
        except Refused as refusal:
            refusals.append(refusal.record())
    return sorted(found), refusals


def _text(answer: dict) -> str:
    lines = []
    for unit in answer["units"]:
        lines.append(f"UNIT | {unit['id']} | {unit['kind']} | task {unit['task'] or '(none)'} | "
                     f"{len(unit['inputs'])} input(s)")
        for item in unit["inputs"]:
            lines.append(f"    {item['path']}" + ("  (read from the last commit)" if item["committed"] else ""))
        for product in unit["products"]:
            lines.append(f"    product {product}")
        for tool in unit["tools"]:
            state = tool.get("state")
            version = tool.get("version") if state == "present" else ("absent" if state else "")
            lines.append(f"    tool {tool['name']}" + (f" {version}" if version else ""))
    for unit in answer["undeclared"]:
        lines.append(f"UNDECLARED | {unit['id']} | {unit['kind']} | declares nothing it reads ({unit['where']})")
    for refusal in answer["refusals"]:
        lines.append(f"REFUSED | {refusal['unit']} | {refusal['entry']} | {refusal['reason']}")
    lines.append(f"{len(answer['units'])} unit(s) read, {len(answer['undeclared'])} undeclared, "
                 f"{len(answer['refusals'])} refused")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the repository root (default: here)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--unit", action="append", default=[], help="list only this unit (repeatable)")
    arguments = parser.parse_args(argv)
    catalogue = discover(arguments.root)
    answer = listing(catalogue, arguments.unit)
    if arguments.format == "json":
        json.dump(answer, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        print(_text(answer))
    return 1 if answer["refusals"] else 0


if __name__ == "__main__":
    sys.exit(main())
