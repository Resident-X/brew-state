"""The verification units of this repository are narrow: what the restructuring made true stays true.

These read the repository's own test tree, through the reader of declarations
(unit_reads) and the modules' source, never by running a unit: no unit imports
another test module, no test module starts a simulation run outside the classes
that use it, and every product a unit consumes is built as that product, by the
products step, before the units that consume it run.
"""

from __future__ import annotations

import ast
import os
import re
import sys
import textwrap
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)

import unit_reads  # noqa: E402

UNIT_READS = {
    "paths": [
        "**/verification-units.yaml",
        "Taskfile.yml",
        "firmware/emulation/tests/",
        "firmware/emulation/tools/",
        "firmware/test/",
        "firmware/tools/generate_component_docs.py",
        "firmware/tools/record_tests/",
        "firmware/tools/run_host_artefacts.py",
        "firmware/tools/run_host_tests.py",
        "firmware/tools/tests/",
        "hardware/sunbeam-em7000/heater-wall-board/case/tests/",
        "hardware/tools/board_check.py",
        "hardware/tools/board_history.py",
        "hardware/tools/tests/",
        "taskfiles/",
        "twin/bridge/",
        "twin/model/tests/",
        "twin/web/test/",
        "firmware/emulation/peripherals/*.py",
        "firmware/tools/*.py",
        "hardware/sunbeam-em7000/heater-wall-board/case/*.py",
        "hardware/tools/*.py",
        "hardware/tools/review_kit/*.py",
        "twin/tools.py",
    ],
    "products": [
        "unit-declarations",
    ],
    "tools": [
        "python",
        "git",
    ],
}

#: The calls that start a simulation run, on a module of the emulation suite's tools or the
#: products' own modules; `obtain` starts one when it names a simulation product.
STARTS = ("run_once", "run", "run_analysis", "host_library", "obtain")

#: The tools' functions that hand a test module a build, which they must obtain as its product.
BUILDS = ("build_host", "build_target")

#: The modules a test module could start one through, besides the emulation suite's tools.
PRODUCT_MODULES = ("unit_products", "shared_product")

EMULATION_TOOLS = os.path.join(REPOSITORY, "firmware", "emulation", "tools")


def tool_aliases(tree: ast.Module) -> set[str]:
    """The names a module binds to the emulation suite's tool modules and the products' modules."""
    tools = {name[:-3] for name in os.listdir(EMULATION_TOOLS) if name.endswith(".py")} | set(PRODUCT_MODULES)
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in tools:
                    aliases.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in tools:
            aliases.update(alias.asname or alias.name for alias in node.names)
    return aliases


HELPER_EXEMPT = ("setUp", "tearDown", "setUpClass", "tearDownClass", "setUpModule", "tearDownModule")


def starting_functions(tree: ast.Module, aliases: set[str]) -> set[str]:
    """The names of the module's own functions, and of the non-test methods of its classes, that start a run,
    directly or through others of them."""
    functions: dict[str, list[ast.AST]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name not in HELPER_EXEMPT:
            functions.setdefault(node.name, []).append(node)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and not item.name.startswith("test") \
                        and item.name not in HELPER_EXEMPT:
                    functions.setdefault(item.name, []).append(item)
    starting: set[str] = set()
    changed = True
    while changed:
        changed = False
        for name, nodes in functions.items():
            if name not in starting and any(isinstance(call, ast.Call) and starts(call, aliases, starting)
                                            for node in nodes for call in ast.walk(node)):
                starting.add(name)
                changed = True
    return starting


def starts(call: ast.Call, aliases: set[str], starting: set[str]) -> bool:
    """Whether a call starts a run, itself or through a function or method of the module that does."""
    function = call.func
    if starts_a_run(call, aliases):
        return True
    if isinstance(function, ast.Name):
        return function.id in starting
    return isinstance(function, ast.Attribute) and function.attr in starting and isinstance(function.value, (ast.Name, ast.Call))


def starts_a_run(call: ast.Call, aliases: set[str]) -> bool:
    """Whether a call starts a simulation run through the emulation suite's tools or the products' modules."""
    function = call.func
    if isinstance(function, ast.Attribute) and function.attr in STARTS:
        if function.attr == "obtain" and not (
                call.args and isinstance(call.args[0], ast.Constant)
                and str(call.args[0].value).startswith("simulation:")):
            return False
        base = function.value
        while isinstance(base, ast.Attribute):
            base = base.value
        return isinstance(base, ast.Name) and base.id in aliases
    return isinstance(function, ast.Name) and function.id in STARTS and function.id in aliases


MUTATORS = ("clear", "update", "setdefault", "pop", "popitem")


def misplaced_runs(source: str, aliases: set[str] | None = None) -> list[str]:
    """Every place a simulation run is started or referred to where none is allowed, each as `line: where: name`.

    A run is started by a call that starts one, itself or through a function or method of the module that does,
    and any other mention of such a function (passed as a value, assigned, a default argument, a decorator, in a
    lambda) is held to the same rule. A mention is allowed in exactly two places: in the body of a test method
    (or of a function of the module that itself starts a run, which is judged through its mentions), and as the
    whole right-hand side of a store in a setUpClass: `cls.X = call`, `NAME = call` for a name the method
    declares global, `NAME[key] = call`, or `NAME.update(call)` on a module-level container. A store is allowed
    only when a test of the storing class, or of a class inheriting from it, reads that exact attribute, name or
    key, directly or through the functions and methods it calls; a container read only by a mutator such as
    `NAME.clear()`, by a function no test calls, or by another class's tests does not count. Everything else
    fails: module scope, setUpModule, a wrapped or bare call, a call that is not the whole right-hand side, a class
    given to a helper, a result no test reads. The `if __name__ == "__main__"` block is not run by the unit and is
    left out.
    """
    tree = ast.parse(source)
    aliases = tool_aliases(tree) if aliases is None else aliases
    starting = starting_functions(tree, aliases)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    functions: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.setdefault(node.name, []).append(node)

    def lineage(node: ast.ClassDef, seen: tuple = ()) -> list[ast.ClassDef]:
        chain = [node]
        for base in node.bases:
            if isinstance(base, ast.Name) and base.id in classes and base.id not in seen + (node.name,):
                chain += lineage(classes[base.id], seen + (node.name,))
        return chain

    def tests_of(owner: ast.ClassDef) -> list[ast.AST]:
        """The test methods of the owner and of every class inheriting from it."""
        return [item for user in classes.values() if owner in lineage(user) for chain_class in lineage(user)
                for item in chain_class.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test")]

    def reached(owner: ast.ClassDef) -> list[ast.AST]:
        """The tests of the owner and every function or method they call, transitively."""
        found, pending = [], list(tests_of(owner))
        while pending:
            node = pending.pop()
            if node in found:
                continue
            found.append(node)
            for call in ast.walk(node):
                if isinstance(call, ast.Call):
                    name = call.func.id if isinstance(call.func, ast.Name) else (
                        call.func.attr if isinstance(call.func, ast.Attribute) else None)
                    pending += [item for item in functions.get(name, []) if item not in found]
        return found

    def reads(owner: ast.ClassDef, kind: str, name: str, key=None) -> bool:
        """Whether what the owner's tests reach read the attribute `name` (kind "attribute"), the module name
        (kind "name") or the container item `name[key]` (kind "item", the whole container when key is None)."""
        for node in reached(owner):
            for use in ast.walk(node):
                parent = parents.get(use)
                if kind == "attribute" and isinstance(use, ast.Attribute) and use.attr == name \
                        and isinstance(use.ctx, ast.Load) and isinstance(use.value, ast.Name) \
                        and use.value.id in ("self", "cls"):
                    return True
                if kind == "name" and isinstance(use, ast.Name) and use.id == name and isinstance(use.ctx, ast.Load):
                    return True
                if kind == "item" and isinstance(use, ast.Name) and use.id == name and isinstance(use.ctx, ast.Load):
                    if isinstance(parent, ast.Attribute) and parent.attr in MUTATORS:
                        continue
                    if isinstance(parent, ast.Subscript) and parent.value is use and key is not None:
                        index = parent.slice
                        if isinstance(index, ast.Constant) and index.value != key:
                            continue
                    if isinstance(parent, ast.Attribute) and parent.attr == "get" and key is not None:
                        call = parents.get(parent)
                        if isinstance(call, ast.Call) and call.args and isinstance(call.args[0], ast.Constant) \
                                and call.args[0].value != key:
                            continue
                    return True
        return False

    def function_of(node: ast.AST) -> list[ast.AST]:
        """The functions whose body holds the node, innermost first (a default or a decorator is not in the body)."""
        found, child, parent = [], node, parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)) and child in parent.body:
                found.append(parent)
            child, parent = parent, parents.get(parent)
        return found

    def class_of(function: ast.AST) -> ast.ClassDef | None:
        parent = parents.get(function)
        return parent if isinstance(parent, ast.ClassDef) else None

    def in_main_guard(node: ast.AST) -> bool:
        while node in parents:
            node = parents[node]
            if isinstance(node, ast.If) and isinstance(parents.get(node), ast.Module) and "__main__" in ast.unparse(node.test):
                return True
        return False

    def stored_for_tests(site: ast.Call) -> bool | None:
        """None when the site is not a store in a setUpClass, else whether the tests read what it stores."""
        enclosing = function_of(site)
        setup = next((f for f in enclosing if f.name == "setUpClass" and class_of(f) is not None), None)
        if setup is None:
            return None
        owner = class_of(setup)
        parent = parents.get(site)
        globals_here = {name for statement in ast.walk(setup) if isinstance(statement, ast.Global) for name in statement.names}
        if isinstance(parent, ast.Assign) and parent.value is site:
            outcomes = []
            for target in parent.targets:
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "cls":
                    outcomes.append(reads(owner, "attribute", target.attr))
                elif isinstance(target, ast.Name) and target.id in globals_here:
                    outcomes.append(reads(owner, "name", target.id))
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) \
                        and target.value.id not in {a.arg for a in setup.args.args}:
                    key = target.slice.value if isinstance(target.slice, ast.Constant) else None
                    outcomes.append(reads(owner, "item", target.value.id, key))
                else:
                    outcomes.append(False)
            return bool(outcomes) and all(outcomes)
        if isinstance(parent, ast.Call) and parent.args == [site] and not parent.keywords \
                and isinstance(parent.func, ast.Attribute) and parent.func.attr == "update" \
                and isinstance(parent.func.value, ast.Name) and isinstance(parents.get(parent), ast.Expr):
            return reads(owner, "item", parent.func.value.id)
        return None

    sites: list[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and starts(node, aliases, starting):
            sites.append(node)
        elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(getattr(node, "ctx", None), ast.Load):
            name = node.id if isinstance(node, ast.Name) else node.attr
            parent = parents.get(node)
            if name in starting and not (isinstance(parent, ast.Call) and parent.func is node):
                if isinstance(node, ast.Attribute) and not isinstance(node.value, (ast.Name, ast.Call)):
                    continue
                sites.append(node)
    found = []
    for site in sites:
        if in_main_guard(site):
            continue
        enclosing = function_of(site)
        if any(f.name in starting and not f.name.startswith("test") and f.name not in HELPER_EXEMPT for f in enclosing):
            continue  # inside a helper: judged through its mentions
        if any(class_of(f) is not None and f.name.startswith("test") for f in enclosing):
            continue
        stored = stored_for_tests(site) if isinstance(site, ast.Call) else None
        if stored:
            continue
        label = ast.unparse(site.func if isinstance(site, ast.Call) else site)
        setup = next((f for f in enclosing if class_of(f) is not None), None)
        if stored is False:
            where = f"{class_of(next(f for f in enclosing if f.name == 'setUpClass')).name}.setUpClass result no test reads"
        elif setup is not None:
            where = f"{class_of(setup).name}.{setup.name}"
        elif enclosing:
            where = enclosing[-1].name if enclosing[-1].name == "setUpModule" else "module function"
        else:
            holder = next((p for p in (parents.get(site),) if isinstance(p, ast.ClassDef)), None)
            where = "module"
            node = site
            while node in parents:
                node = parents[node]
                if isinstance(node, ast.ClassDef):
                    where = f"class {node.name} body"
                    break
        found.append(f"{site.lineno}: {where}: {label}")
    return sorted(set(found), key=lambda item: (int(item.split(":")[0]), item))


def catalogue() -> unit_reads.Catalogue:
    return unit_reads.discover(REPOSITORY)


def is_test_module(path: str) -> bool:
    return re.match(r"test.*\.py$", os.path.basename(path)) is not None


class NoUnitImportsAnotherTestModule(unittest.TestCase):
    def test_no_units_import_closure_contains_another_test_module(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        units = [unit for unit in catalogue().units if unit.files]
        self.assertTrue(any(unit.kind == "test-module" for unit in units), "no test module was found to judge")
        offending = []
        for unit in units:
            for path in unit_reads.import_closure(unit.files, REPOSITORY, unit.search):
                if is_test_module(path) and path not in unit.files:
                    offending.append(f"{unit.id} imports {path}")
        self.assertEqual([], offending)

    def test_the_closure_would_show_a_test_module_imported_by_another(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        import tempfile  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "suite"))
            for name, source in (("test_a.py", "import fixtures\n"), ("fixtures.py", "def later():\n    import test_b\n"),
                                 ("test_b.py", "")):
                with open(os.path.join(root, "suite", name), "w", encoding="utf-8") as handle:
                    handle.write(source)
            closure = unit_reads.import_closure(["suite/test_a.py"], root)
        self.assertEqual(["suite/test_b.py"], [path for path in closure if is_test_module(path)])


class NoTestModuleStartsASimulationOutsideTheClassesThatUseIt(unittest.TestCase):
    def test_no_test_module_starts_a_run_at_import_or_in_its_module_setup(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        units = [unit for unit in catalogue().units if unit.kind == "test-module"]
        emulation = [unit for unit in units if unit.id.startswith("firmware/emulation/tests/")]
        self.assertTrue(emulation, "no emulation module was found to judge")
        offending = []
        for unit in units:
            with open(os.path.join(REPOSITORY, unit.id), encoding="utf-8") as handle:
                offending += [f"{unit.id}:{line}" for line in misplaced_runs(handle.read())]
        self.assertEqual([], offending)

    def test_no_test_class_stores_a_run_in_its_setup_that_none_of_its_tests_reads(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        units = [unit for unit in catalogue().units if unit.kind == "test-module"]
        offending = []
        for unit in units:
            with open(os.path.join(REPOSITORY, unit.id), encoding="utf-8") as handle:
                offending += [f"{unit.id}:{line}" for line in misplaced_runs(handle.read())]
        self.assertEqual([], offending)

    def test_a_run_is_allowed_only_in_a_test_or_stored_for_the_tests_of_the_class_that_read_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        head = ("import run_parameter_sweep as sweep\nimport shared_product\n"
                "def prepare():\n    return sweep.run_once()\n"
                "def outer():\n    return prepare()\n")
        cases = {
            # where the run is started, its source after the head, and the verdicts it must get
            "in a test method": ("class T(unittest.TestCase):\n    def test_it(self):\n        sweep.run_once()\n", []),
            "in a test method through a helper, and through two": (
                "class T(unittest.TestCase):\n    def test_it(self):\n        prepare()\n        outer()\n", []),
            "in a test method through a method of the class": (
                "class T(unittest.TestCase):\n    def _go(self):\n        return sweep.run_once()\n"
                "    def test_it(self):\n        self._go()\n", []),
            "a method of the class called from setUpModule": (
                "class T(unittest.TestCase):\n    @classmethod\n    def of(cls):\n        return sweep.run_once()\n"
                "def setUpModule():\n    T.of()\n", ["6: setUpModule: T.of"]),
            "at import": ("RESULT = sweep.run_once()\n", ["1: module: sweep.run_once"]),
            "at import through a helper": ("RESULT = prepare()\n", ["1: module: prepare"]),
            "at import through two helpers": ("RESULT = outer()\n", ["1: module: outer"]),
            "in setUpModule": ("def setUpModule():\n    sweep.run_once()\n", ["2: setUpModule: sweep.run_once"]),
            "in setUpModule through a helper": ("def setUpModule():\n    prepare()\n", ["2: setUpModule: prepare"]),
            "in the main guard, which no test runs": ('if __name__ == "__main__":\n    sweep.run()\n', []),
            "a simulation product obtained at import": (
                "X = shared_product.obtain('simulation:x', f, {})\n", ["1: module: shared_product.obtain"]),
            "a build product obtained at import, which starts no run": (
                "X = shared_product.obtain('build:y', f, {})\n", []),
            "in the class body": ("class T:\n    X = sweep.run_once()\n", ["2: class T body: sweep.run_once"]),
            "stored for a test that reads it": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        cls.found = sweep.run_once()\n    def test_it(self):\n        self.assertTrue(self.found)\n", []),
            "stored through a helper for a test that reads it": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        cls.found = prepare()\n    def test_it(self):\n        self.assertTrue(self.found)\n", []),
            "stored for a test of the base that reads it": (
                "class B:\n    @classmethod\n    def setUpClass(cls):\n        cls.shared = sweep.run_once()\n"
                "class T(B, unittest.TestCase):\n    def test_it(self):\n        self.assertTrue(self.shared)\n", []),
            "stored but read by no test": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        cls.found = sweep.run_once()\n    def test_it(self):\n        self.assertTrue(True)\n",
                ["4: T.setUpClass result no test reads: sweep.run_once"]),
            "stored for a name only a method that is no test reads": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        cls.found = sweep.run_once()\n    def helper(self):\n        return self.found\n"
                "    def test_it(self):\n        pass\n",
                ["4: T.setUpClass result no test reads: sweep.run_once"]),
            "bare in setUpClass": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n        sweep.run_once()\n"
                "    def test_it(self):\n        pass\n", ["4: T.setUpClass: sweep.run_once"]),
            "bound to a local in setUpClass": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        ignored = sweep.run_once()\n    def test_it(self):\n        pass\n",
                ["4: T.setUpClass result no test reads: sweep.run_once"]),
            "a class given to a helper that stores nothing": (
                "def prepare_for(cls):\n    sweep.run_once()\nclass T(unittest.TestCase):\n    @classmethod\n"
                "    def setUpClass(cls):\n        prepare_for(cls)\n    def test_it(self):\n        pass\n",
                ["6: T.setUpClass: prepare_for"]),
            "a class given to a helper that stores an attribute no test reads": (
                "def prepare_for(cls):\n    cls.other = sweep.run_once()\nclass T(unittest.TestCase):\n    @classmethod\n"
                "    def setUpClass(cls):\n        prepare_for(cls)\n    def test_it(self):\n        pass\n",
                ["6: T.setUpClass: prepare_for"]),
            "wrapped in print": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        print(sweep.run_once())\n    def test_it(self):\n        pass\n",
                ["4: T.setUpClass: sweep.run_once"]),
            "wrapped in list through a helper": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        list(prepare())\n    def test_it(self):\n        pass\n", ["4: T.setUpClass: prepare"]),
            "stored but only part of the right-hand side": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        cls.found = list(sweep.run_once())\n    def test_it(self):\n        self.assertTrue(self.found)\n",
                ["4: T.setUpClass: sweep.run_once"]),
            "stored in a global the module reads": (
                "FOUND = None\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        global FOUND\n        FOUND = sweep.run_once()\n    def test_it(self):\n        self.assertTrue(FOUND)\n", []),
            "stored in a global nothing reads": (
                "FOUND = None\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        global FOUND\n        FOUND = sweep.run_once()\n    def test_it(self):\n        pass\n",
                ["6: T.setUpClass result no test reads: sweep.run_once"]),
            "stored once in a module container the tests read": (
                "FOUND = {}\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        if not FOUND:\n            FOUND.update(sweep.run_once())\n"
                "    def test_it(self):\n        self.assertTrue(FOUND)\n", []),
            "a global read only by a function no test calls": (
                "FOUND = None\ndef unused():\n    return FOUND\nclass T(unittest.TestCase):\n    @classmethod\n"
                "    def setUpClass(cls):\n        global FOUND\n        FOUND = sweep.run_once()\n"
                "    def test_it(self):\n        pass\n", ["8: T.setUpClass result no test reads: sweep.run_once"]),
            "a global read by a function a test calls": (
                "FOUND = None\ndef used():\n    return FOUND\nclass T(unittest.TestCase):\n    @classmethod\n"
                "    def setUpClass(cls):\n        global FOUND\n        FOUND = sweep.run_once()\n"
                "    def test_it(self):\n        used()\n", []),
            "an item read only by clear": (
                "RUNS = {}\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        RUNS['x'] = sweep.run_once()\n    def test_it(self):\n        RUNS.clear()\n",
                ["5: T.setUpClass result no test reads: sweep.run_once"]),
            "an item a test of the class reads by its key": (
                "RUNS = {}\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        RUNS['x'] = sweep.run_once()\n    def test_it(self):\n        self.assertTrue(RUNS['x'])\n", []),
            "an item read by another class's tests under another key": (
                "RUNS = {}\nclass A(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        RUNS['a'] = sweep.run_once()\n    def test_it(self):\n        pass\n"
                "class B(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        RUNS['b'] = sweep.run_once()\n    def test_it(self):\n        self.assertTrue(RUNS['b'])\n",
                ["5: A.setUpClass result no test reads: sweep.run_once"]),
            "an item stored under a computed key and read through the container": (
                "RUNS = {}\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        RUNS[cls.__name__] = sweep.run_once()\n    def test_it(self):\n        self.assertTrue(RUNS[self.id()])\n", []),
            "a computed key the tests never read the container for": (
                "RUNS = {}\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        RUNS[cls.__name__] = sweep.run_once()\n    def test_it(self):\n        RUNS.clear()\n",
                ["5: T.setUpClass result no test reads: sweep.run_once"]),
            "a default argument": ("def f(r=sweep.run_once()):\n    return r\n", ["1: module: sweep.run_once"]),
            "a default argument of a test method": (
                "class T(unittest.TestCase):\n    def test_it(self, r=prepare()):\n        pass\n", ["2: class T body: prepare"]),
            "a decorator": ("@register(sweep.run_once())\ndef f():\n    pass\n", ["1: module: sweep.run_once"]),
            "a helper passed as a value": ("register(prepare)\n", ["1: module: prepare"]),
            "a helper bound to the module setup": ("setUpModule = prepare\n", ["1: module: prepare"]),
            "a lambda at module scope": ("later = lambda: prepare()\n", ["1: module: prepare"]),
            "a comprehension at import": ("ALL = [prepare() for _ in range(2)]\n", ["1: module: prepare"]),
            "a keyword value in a setUpClass call": (
                "class T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        configure(item=prepare())\n    def test_it(self):\n        pass\n", ["4: T.setUpClass: prepare"]),
            "a helper's own body is judged through its mentions": (
                "def helper():\n    return prepare()\nclass T(unittest.TestCase):\n    def test_it(self):\n        helper()\n", []),
            "in a method that is no test": (
                "class T(unittest.TestCase):\n    def setUp(self):\n        sweep.run_once()\n"
                "    def test_it(self):\n        pass\n", ["3: T.setUp: sweep.run_once"]),
        }
        for name, (body, expected) in cases.items():
            with self.subTest(name):
                shifted = [f"{int(line.split(':')[0]) + head.count(chr(10))}:{line.split(':', 1)[1]}" for line in expected]
                self.assertEqual(shifted, misplaced_runs(head + body))


def consumed_products(found, names) -> set:
    """The products named and every product those consume, read from the declarations alone: expanding a unit's
    paths would need each file it names, and this host test also runs in a tree holding only the host units' files."""
    consumed = set()
    for name in names:
        consumed |= {name} | consumed_products(found, found.products[name].declaration.products)
    return consumed


class EveryProductIsBuiltAsThatProduct(unittest.TestCase):
    def test_every_product_an_emulation_unit_consumes_has_a_build_the_products_step_runs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        found = catalogue()
        consumed = set()
        for unit in found.units:
            if unit.id.startswith("firmware/emulation/tests/") and unit.declaration is not None:
                consumed |= consumed_products(found, unit.declaration.products)
        self.assertTrue(consumed, "no emulation unit consumes a product")
        for name in sorted(consumed):
            with self.subTest(product=name):
                build = found.products[name].build
                self.assertIsInstance(build, dict, f"{name} declares no build, so the products step cannot build it")
                module = os.path.join(REPOSITORY, build["module"])
                with open(module, encoding="utf-8") as handle:
                    defined = {node.name for node in ast.parse(handle.read()).body if isinstance(node, ast.FunctionDef)}
                self.assertIn(build["call"], defined)

    def test_every_run_a_tool_shares_is_obtained_as_a_declared_product(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        found = catalogue()
        named = []
        for name in sorted(os.listdir(EMULATION_TOOLS)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(EMULATION_TOOLS, name), encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for function in (node for node in tree.body
                             if isinstance(node, ast.FunctionDef) and node.name in ("run_once",) + BUILDS):
                calls = [call for call in ast.walk(function) if isinstance(call, ast.Call)
                         and isinstance(call.func, ast.Attribute) and call.func.attr == "obtain"]
                with self.subTest(tool=name):
                    self.assertTrue(calls, f"{name}: {function.name} makes its run or build without obtaining the product")
                    for call in calls:
                        self.assertIsInstance(call.args[0], ast.Constant)
                        self.assertIn(call.args[0].value, found.products)
                        self.assertIsNotNone(found.products[call.args[0].value].build)
                        named.append(call.args[0].value)
        self.assertTrue(named, "no tool shares a run through a product")

    def test_the_emulation_suite_builds_its_products_before_its_modules(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        import yaml  # noqa: PLC0415

        (command,) = unit_reads.task_definitions(REPOSITORY, yaml)["fw:emulate"]["cmds"]
        self.assertIn("tools/run_tool_tests.py --tests emulation/tests", command)
        self.assertIn("--products", command.split())


if __name__ == "__main__":
    unittest.main()
