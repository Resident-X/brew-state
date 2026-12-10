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


def starting_functions(tree: ast.Module, aliases: set[str]) -> set[str]:
    """The module's own functions that start a run, directly or through other functions of the module."""
    functions = {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    starting: set[str] = set()
    changed = True
    while changed:
        changed = False
        for name, node in functions.items():
            if name not in starting and any(isinstance(call, ast.Call) and starts(call, aliases, starting)
                                            for call in ast.walk(node)):
                starting.add(name)
                changed = True
    return starting


def starts(call: ast.Call, aliases: set[str], starting: set[str]) -> bool:
    """Whether a call starts a run, itself or through a function of the module that does."""
    return starts_a_run(call, aliases) or (isinstance(call.func, ast.Name) and call.func.id in starting)


def starts_outside_classes(source: str, aliases: set[str] | None = None) -> list[str]:
    """Every call that starts a run at import or in setUpModule, each as `line: call`; a call to a function of
    the module that starts a run, directly or through others, starts one."""
    tree = ast.parse(source)
    aliases = tool_aliases(tree) if aliases is None else aliases
    starting = starting_functions(tree, aliases)
    scopes = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "setUpModule":
                scopes.append(node)
        elif isinstance(node, ast.ClassDef):
            continue
        elif isinstance(node, ast.If) and "__main__" in ast.unparse(node.test):
            continue
        else:
            scopes.append(node)
    found = []
    for scope in scopes:
        for call in ast.walk(scope):
            if isinstance(call, ast.Call) and starts(call, aliases, starting):
                found.append(f"{call.lineno}: {ast.unparse(call.func)}")
    return found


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


def unread_setup_runs(source: str, aliases: set[str] | None = None) -> list[str]:
    """Every run a class's setUpClass (or an inherited base's, in the module) obtains and none of its tests reads.

    Each as `line: Class.attribute`, for a class that has tests; the run is a call that starts one,
    or a name bound to one, stored on the class, and a read is the attribute used by any other
    method of the class or of the bases it inherits from.
    """
    tree = ast.parse(source)
    aliases = tool_aliases(tree) if aliases is None else aliases
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    starting = starting_functions(tree, aliases)

    def lineage(node: ast.ClassDef, seen: tuple = ()) -> list[ast.ClassDef]:
        chain = [node]
        for base in node.bases:
            if isinstance(base, ast.Name) and base.id in classes and base.id not in seen + (node.name,):
                chain += lineage(classes[base.id], seen + (node.name,))
        return chain

    def methods(node: ast.ClassDef):
        return [item for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))]

    found = []
    for node in classes.values():
        chain = lineage(node)
        if not any(method.name.startswith("test") for owner in chain for method in methods(owner)):
            continue
        read = {use.attr for owner in chain for method in methods(owner)
                if method.name not in ("setUpClass", "tearDownClass")
                for use in ast.walk(method) if isinstance(use, ast.Attribute) and isinstance(use.ctx, ast.Load)}
        for owner in chain:
            for method in methods(owner):
                if method.name != "setUpClass":
                    continue
                bound = {target.id for statement in ast.walk(method) if isinstance(statement, ast.Assign)
                         and any(isinstance(call, ast.Call) and starts(call, aliases, starting)
                                 for call in ast.walk(statement.value))
                         for target in statement.targets if isinstance(target, ast.Name)}
                # A name the method binds is read by the method itself, or, declared global, by anything else
                # in the module, a helper a test calls among it.
                inside = {id(part) for part in ast.walk(method)}
                loaded = {use.id for use in ast.walk(tree) if isinstance(use, ast.Name) and isinstance(use.ctx, ast.Load)
                          and (id(use) in inside or any(isinstance(g, ast.Global) and use.id in g.names
                                                        for g in ast.walk(method)))}
                for statement in ast.walk(method):
                    if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call) \
                            and starts(statement.value, aliases, starting) \
                            and not any(isinstance(argument, ast.Name) and argument.id == "cls"
                                        for argument in statement.value.args):
                        # A run started and its result dropped: no test can read it.
                        found.append(f"{statement.lineno}: {node.name}.{ast.unparse(statement.value.func)}")
                    if not isinstance(statement, ast.Assign):
                        continue
                    obtains = any((isinstance(part, ast.Call) and starts(part, aliases, starting))
                                  or (isinstance(part, ast.Name) and part.id in bound)
                                  for part in ast.walk(statement.value))
                    for target in statement.targets:
                        if obtains and isinstance(target, ast.Attribute) and target.attr not in read:
                            found.append(f"{statement.lineno}: {node.name}.{target.attr}")
                        elif (obtains and isinstance(target, ast.Name) and target.id not in loaded
                              and any(isinstance(part, ast.Call) and starts(part, aliases, starting)
                                      for part in ast.walk(statement.value))):
                            found.append(f"{statement.lineno}: {node.name}.{target.id}")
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
                offending += [f"{unit.id}:{line}" for line in starts_outside_classes(handle.read())]
        self.assertEqual([], offending)

    def test_no_test_class_obtains_a_run_in_its_setup_that_none_of_its_tests_reads(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        units = [unit for unit in catalogue().units if unit.kind == "test-module"]
        offending = []
        for unit in units:
            with open(os.path.join(REPOSITORY, unit.id), encoding="utf-8") as handle:
                offending += [f"{unit.id}:{line}" for line in unread_setup_runs(handle.read())]
        self.assertEqual([], offending)

    def test_the_check_sees_a_setup_run_no_test_reads_in_a_class_or_through_its_base_and_not_one_a_test_reads(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        source = textwrap.dedent("""\
            import run_parameter_sweep as sweep
            class Unused(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    cls.findings = sweep.run_once()
                def test_it(self):
                    self.assertTrue(True)
            class Base:
                @classmethod
                def setUpClass(cls):
                    made = sweep.run_once()
                    cls.shared = made
            class Inherits(Base, unittest.TestCase):
                def test_it(self):
                    self.assertTrue(True)
            class Reads(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    cls.findings = sweep.run_once()
                def test_it(self):
                    self.assertTrue(self.findings)
            class ReadsThroughItsBase(Base, unittest.TestCase):
                def test_it(self):
                    self.assertTrue(self.shared)
            class NoTests:
                @classmethod
                def setUpClass(cls):
                    cls.findings = sweep.run_once()
            """)
        self.assertEqual(["5: Unused.findings", "12: Inherits.shared"], unread_setup_runs(source))
        self.assertEqual([], unread_setup_runs(source.replace("self.assertTrue(True)", "self.assertTrue(self.findings or self.shared)")))

    def test_the_check_sees_a_run_started_at_import_or_in_setup_and_not_one_in_a_class(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        source = textwrap.dedent("""\
            import run_parameter_sweep as sweep
            import run_closed_loop_check
            import shared_product
            FINDINGS = None
            BUILT = sweep.build_host()
            EARLY = run_closed_loop_check.run_once()
            def setUpModule():
                global FINDINGS
                FINDINGS = sweep.run_once()
            class Uses:
                @classmethod
                def setUpClass(cls):
                    cls.findings = sweep.run_once()
            if __name__ == "__main__":
                sweep.run()
            """)
        self.assertEqual(["6: run_closed_loop_check.run_once", "9: sweep.run_once"], starts_outside_classes(source))
        self.assertEqual(["2: shared_product.obtain"], starts_outside_classes(
            "import shared_product\nshared_product.obtain('simulation:x', f, {})\nshared_product.obtain('build:y', f, {})\n"))
        self.assertEqual([], starts_outside_classes(source.replace("EARLY = run_closed_loop_check.run_once()\n", "")
                                                    .replace("    FINDINGS = sweep.run_once()\n", "    pass\n")))

    def test_the_check_follows_a_helper_of_the_module_that_starts_a_run_and_a_setup_run_that_is_dropped(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring the units are narrow, and tests over the repository's own test tree show each of the following; each test fails if the property does not hold: - no unit's import closure contains another test module; - the document-check modules and the emulation modules start no simulation run outside the classes that use it; - a product a unit consumes is built as that product, so its build time counts to the product and not to the consuming unit's setup. Out of scope: the moves of individual tests, which the test-identifier record of the nightly check lists.
        helper = "import run_parameter_sweep as sweep\ndef prepare():\n    return sweep.run_once()\n"
        through_two = "import run_parameter_sweep as sweep\ndef inner():\n    return sweep.run_once()\ndef outer():\n    return inner()\n"
        # (a) a helper called from setUpModule, and (b) the same helper called at import, and through another helper
        self.assertEqual(["5: prepare"], starts_outside_classes(
            helper + "def setUpModule():\n    prepare()\n"))
        self.assertEqual(["4: prepare"], starts_outside_classes(helper + "RESULT = prepare()\n"))
        self.assertEqual(["6: outer"], starts_outside_classes(through_two + "BUILT = outer()\n"))
        self.assertEqual([], starts_outside_classes(helper + "def later():\n    prepare()\nclass T:\n    pass\n"))
        # (c) a bare run in setUpClass no test uses, or one bound to a name nothing reads
        bare = helper + textwrap.dedent("""\
            class Drops(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    sweep.run_once()
                    prepare()
                    ignored = sweep.run_once()
                    cls.kept = sweep.run_once()
                def test_it(self):
                    self.assertTrue(self.kept)
            """)
        self.assertEqual(["7: Drops.sweep.run_once", "8: Drops.prepare", "9: Drops.ignored"], unread_setup_runs(bare))
        # a helper given the class stores the result itself, and a result a test reads is kept
        self.assertEqual([], unread_setup_runs(helper + textwrap.dedent("""\
            class Keeps(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    prepare_for(cls)
                    cls.kept = prepare()
                def test_it(self):
                    self.assertTrue(self.kept)
            def prepare_for(cls):
                cls.other = sweep.run_once()
            """)))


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
