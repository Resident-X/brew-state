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
    "paths": ["**/verification-units.yaml", "Taskfile.yml", "firmware/test/", "firmware/emulation/tools/",
              "firmware/tools/tests/", "firmware/tools/record_tests/", "firmware/emulation/tests/",
              "hardware/tools/tests/", "hardware/sunbeam-em7000/heater-wall-board/case/tests/",
              "twin/model/tests/", "twin/bridge/", "twin/web/test/", "hardware/tools/board_check.py",
              "hardware/tools/board_history.py", "firmware/tools/generate_component_docs.py",
              "firmware/tools/run_host_artefacts.py", "firmware/tools/run_host_tests.py"],
    "tools": ["python", "git"],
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


def starts_outside_classes(source: str, aliases: set[str] | None = None) -> list[str]:
    """Every call that starts a run at import or in setUpModule, each as `line: call`."""
    tree = ast.parse(source)
    aliases = tool_aliases(tree) if aliases is None else aliases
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
            if not isinstance(call, ast.Call):
                continue
            function = call.func
            if isinstance(function, ast.Attribute) and function.attr in STARTS:
                if function.attr == "obtain" and not (
                        call.args and isinstance(call.args[0], ast.Constant)
                        and str(call.args[0].value).startswith("simulation:")):
                    continue
                base = function.value
                while isinstance(base, ast.Attribute):
                    base = base.value
                if isinstance(base, ast.Name) and base.id in aliases:
                    found.append(f"{call.lineno}: {ast.unparse(function)}")
            elif isinstance(function, ast.Name) and function.id in STARTS and function.id in aliases:
                found.append(f"{call.lineno}: {function.id}")
    return found


def catalogue() -> unit_reads.Catalogue:
    return unit_reads.discover(REPOSITORY)


def is_test_module(path: str) -> bool:
    return re.match(r"test.*\.py$", os.path.basename(path)) is not None


class NoUnitImportsAnotherTestModule(unittest.TestCase):
    def test_no_units_import_closure_contains_another_test_module(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
        units = [unit for unit in catalogue().units if unit.files]
        self.assertTrue(any(unit.kind == "test-module" for unit in units), "no test module was found to judge")
        offending = []
        for unit in units:
            for path in unit_reads.import_closure(unit.files, REPOSITORY, unit.search):
                if is_test_module(path) and path not in unit.files:
                    offending.append(f"{unit.id} imports {path}")
        self.assertEqual([], offending)

    def test_the_closure_would_show_a_test_module_imported_by_another(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
        units = [unit for unit in catalogue().units if unit.kind == "test-module"]
        emulation = [unit for unit in units if unit.id.startswith("firmware/emulation/tests/")]
        self.assertTrue(emulation, "no emulation module was found to judge")
        offending = []
        for unit in units:
            with open(os.path.join(REPOSITORY, unit.id), encoding="utf-8") as handle:
                offending += [f"{unit.id}:{line}" for line in starts_outside_classes(handle.read())]
        self.assertEqual([], offending)

    def test_the_check_sees_a_run_started_at_import_or_in_setup_and_not_one_in_a_class(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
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


class EveryProductIsBuiltAsThatProduct(unittest.TestCase):
    def test_every_product_an_emulation_unit_consumes_has_a_build_the_products_step_runs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
        found = catalogue()
        resolver = unit_reads.Resolver(found)
        consumed = set()
        for unit in found.units:
            if unit.id.startswith("firmware/emulation/tests/") and unit.declaration is not None:
                consumed |= set(resolver.unit(unit).products)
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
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
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C5: After the restructuring no unit imports another test module and no simulation starts outside the classes that use it
        import yaml  # noqa: PLC0415

        (command,) = unit_reads.task_definitions(REPOSITORY, yaml)["fw:emulate"]["cmds"]
        self.assertIn("tools/run_tool_tests.py --tests emulation/tests", command)
        self.assertIn("--products", command.split())


if __name__ == "__main__":
    unittest.main()
