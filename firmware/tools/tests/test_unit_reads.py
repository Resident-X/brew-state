"""The reader of verification units' declarations, on synthetic repositories.

Each test writes a small repository of its own (task file, tier declaration
files, test modules with their UNIT_READS) and reads it with unit_reads, through
its command line in text and JSON where the answer is what a consumer sees.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import unit_reads  # noqa: E402

UNIT_READS = {
    "paths": ["Taskfile.yml", "hardware/cad-environment.txt", "taskfiles/"],
    "tools": ["python", "git"],
}

GIT_ENVIRONMENT = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Synthetic",
    "GIT_AUTHOR_EMAIL": "synthetic@example.invalid",
    "GIT_COMMITTER_NAME": "Synthetic",
    "GIT_COMMITTER_EMAIL": "synthetic@example.invalid",
}

TASKFILE = textwrap.dedent("""\
    version: "3"
    tasks:
      t:test:
        cmds:
          - python3 run.py
      t:build:
        cmds:
          - "pio run -e alpha"
          - "pio run -e beta"
      t:check:
        dir: "{{.ROOT_DIR}}"
        cmds:
          - python3 tools/check_one.py data/one.txt
    """)

TIER = textwrap.dedent("""\
    suites:
      - tests: suite
        task: t:test
    """)


class Repository:
    """A synthetic repository in a temporary folder, a git repository with one commit."""

    def __init__(self, files: dict[str, str], commit: bool = True):
        self.directory = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.directory.name)
        for path, content in files.items():
            self.write(path, content)
        if commit:
            self.git("init", "-q")
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "synthetic")

    def write(self, path: str, content: str) -> None:
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def git(self, *arguments: str) -> None:
        subprocess.run(["git", "-C", self.root, *arguments], capture_output=True, check=True, env=GIT_ENVIRONMENT)

    def read(self, *units: str, environment: dict | None = None) -> dict:
        return unit_reads.listing(unit_reads.discover(self.root), units, environment=environment)

    def cli(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, os.path.join(TOOLS, "unit_reads.py"), "--root", self.root, *arguments],
                              capture_output=True, text=True, check=False)


def base(**files: str) -> dict[str, str]:
    return {"Taskfile.yml": TASKFILE, "verification-units.yaml": TIER, **files}


def unit(answer: dict, identifier: str) -> dict:
    (found,) = [item for item in answer["units"] if item["id"] == identifier]
    return found


def inputs(answer: dict, identifier: str) -> dict[str, bool]:
    return {item["path"]: item["committed"] for item in unit(answer, identifier)["inputs"]}


def refusal(answer: dict) -> tuple[str, str, str]:
    (found,) = answer["refusals"]
    return found["unit"], found["entry"], found["reason"]


class TheImportsAUnitLoadsAreFollowed(unittest.TestCase):
    def setting(self, files: dict[str, str]) -> Repository:
        repository = Repository(base(**files))
        self.addCleanup(repository.directory.cleanup)
        return repository

    def test_a_module_importing_a_helper_that_imports_another_lists_both(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = self.setting({
            "suite/test_alpha.py": "import helper\nUNIT_READS = {}\n",
            "suite/helper.py": "import deeper\n",
            "suite/deeper.py": "VALUE = 1\n",
            "suite/unrelated.py": "VALUE = 2\n",
        })
        found = inputs(repository.read(), "suite/test_alpha.py")
        self.assertEqual({"suite/test_alpha.py", "suite/helper.py", "suite/deeper.py"}, set(found))

    def test_an_import_inside_a_function_or_a_condition_is_followed(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = self.setting({
            "suite/test_alpha.py": textwrap.dedent("""\
                import importlib
                UNIT_READS = {}
                def later():
                    import inner
                    from package import part
                if False:
                    import guarded
                importlib.import_module("dynamic")
                """),
            "suite/inner.py": "",
            "suite/guarded.py": "",
            "suite/dynamic.py": "",
            "suite/package/__init__.py": "",
            "suite/package/part.py": "",
        })
        found = inputs(repository.read(), "suite/test_alpha.py")
        for path in ("suite/inner.py", "suite/guarded.py", "suite/dynamic.py",
                     "suite/package/__init__.py", "suite/package/part.py"):
            self.assertIn(path, found)

    def test_a_module_found_through_a_folder_the_unit_adds_to_the_import_path_is_followed(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = self.setting({
            "suite/test_alpha.py": textwrap.dedent("""\
                import os, sys
                HERE = os.path.dirname(os.path.abspath(__file__))
                TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
                sys.path.insert(0, TOOLS)
                import tool
                UNIT_READS = {}
                """),
            "tools/tool.py": "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), 'lib'))\nimport libmod\n",
            "tools/lib/libmod.py": "",
            "suite/tool.py": "SHADOW = True\n",
        })
        found = inputs(repository.read(), "suite/test_alpha.py")
        self.assertIn("tools/tool.py", found)
        self.assertIn("tools/lib/libmod.py", found)
        # The folder the unit put first wins over its own folder, as Python's import does.
        self.assertNotIn("suite/tool.py", found)

    def test_an_import_of_a_module_outside_the_repository_is_not_listed(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        with tempfile.TemporaryDirectory() as outside:
            with open(os.path.join(outside, "foreign.py"), "w", encoding="utf-8") as handle:
                handle.write("")
            repository = self.setting({
                "suite/test_alpha.py": f"import json, sys\nsys.path.insert(0, {outside!r})\nimport foreign\nUNIT_READS = {{}}\n",
            })
            found = inputs(repository.read(), "suite/test_alpha.py")
        self.assertEqual({"suite/test_alpha.py"}, set(found))

    def test_a_script_the_unit_declares_brings_its_own_imports_into_the_units_inputs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = self.setting({
            "suite/test_alpha.py": "UNIT_READS = {'paths': ['tools/tool.py', 'docs/']}\n",
            "tools/tool.py": "import helper\n",
            "tools/helper.py": "import deeper\n",
            "tools/deeper.py": "VALUE = 1\n",
            "tools/unrelated.py": "VALUE = 2\n",
            "docs/notes.py": "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))\n"
                             "import unrelated\n",
        })
        found = inputs(repository.read(), "suite/test_alpha.py")
        # The started script's imports are inputs; a .py file inside a declared folder is data, not a started script.
        self.assertEqual({"suite/test_alpha.py", "tools/tool.py", "tools/helper.py", "tools/deeper.py",
                          "docs/notes.py"}, set(found))
        listed = repository.cli("--unit", "suite/test_alpha.py")
        self.assertEqual(0, listed.returncode, listed.stdout + listed.stderr)
        self.assertIn("    tools/helper.py", listed.stdout.splitlines())

    def test_a_module_the_unit_loads_that_cannot_be_parsed_refuses_the_unit_naming_the_module(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        for owner, files in (
                ("imported", {"suite/test_alpha.py": "import helper\nUNIT_READS = {}\n"}),
                ("started", {"suite/test_alpha.py": "UNIT_READS = {'paths': ['tools/tool.py']}\n",
                             "tools/tool.py": "import helper\n"})):
            with self.subTest(owner=owner):
                where = "suite" if owner == "imported" else "tools"
                repository = self.setting({**files, f"{where}/helper.py": "def broken(:\n"})
                result = repository.cli("--format", "json")
                answer = json.loads(result.stdout)
                self.assertEqual(1, result.returncode)
                unit_id, entry, reason = refusal(answer)
                self.assertEqual(("suite/test_alpha.py", f"{where}/helper.py"), (unit_id, entry))
                self.assertIn("cannot be parsed", reason)
                self.assertEqual([], answer["units"])
                text = repository.cli()
                self.assertEqual(1, text.returncode)
                self.assertIn(f"{where}/helper.py", text.stdout)


class TheDeclaredPathsAreExpanded(unittest.TestCase):
    def setUp(self):
        self.repository = Repository(base(**{
            "suite/test_alpha.py": "UNIT_READS = {'paths': ['data/', 'docs/*.md', 'records/**/*.yaml', 'one.txt']}\n",
            "data/a.txt": "a", "data/deep/b.txt": "b", "datum.txt": "not in data/",
            "docs/one.md": "", "docs/two.md": "", "docs/three.txt": "", "docs/sub/four.md": "",
            "records/x.yaml": "", "records/m/y.yaml": "", "records/m/z.json": "",
            "one.txt": "", "one.txt.orig": "",
        }))
        self.addCleanup(self.repository.directory.cleanup)

    def test_a_declared_folder_is_taken_whole_and_nothing_beside_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        found = inputs(self.repository.read(), "suite/test_alpha.py")
        self.assertIn("data/a.txt", found)
        self.assertIn("data/deep/b.txt", found)
        self.assertNotIn("datum.txt", found)
        self.assertIn("one.txt", found)
        self.assertNotIn("one.txt.orig", found)

    def test_a_glob_takes_only_the_files_it_matches(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        found = inputs(self.repository.read(), "suite/test_alpha.py")
        self.assertIn("docs/one.md", found)
        self.assertIn("docs/two.md", found)
        self.assertNotIn("docs/three.txt", found)
        self.assertNotIn("docs/sub/four.md", found)
        self.assertIn("records/x.yaml", found)
        self.assertIn("records/m/y.yaml", found)
        self.assertNotIn("records/m/z.json", found)

    def test_the_listing_reads_the_same_in_json_and_in_text(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        as_json = self.repository.cli("--format", "json")
        self.assertEqual(0, as_json.returncode, as_json.stderr)
        answer = json.loads(as_json.stdout)
        self.assertIn("data/deep/b.txt", inputs(answer, "suite/test_alpha.py"))
        as_text = self.repository.cli()
        self.assertEqual(0, as_text.returncode, as_text.stderr)
        self.assertIn("UNIT | suite/test_alpha.py | test-module | task t:test |", as_text.stdout)
        self.assertIn("\n    data/deep/b.txt\n", as_text.stdout)


class ProductsAreInheritedTransitively(unittest.TestCase):
    def test_a_unit_naming_a_product_that_consumes_a_product_inherits_both(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = Repository(base(**{
            "verification-units.yaml": TIER + textwrap.dedent("""\
                products:
                  run:
                    files: [tools/runner.py]
                    paths: [scripts/]
                    products: [build]
                    tools: [emulator]
                  build:
                    paths: [src/]
                    tools: [cc, platformio]
                """),
            "suite/test_alpha.py": "UNIT_READS = {'products': ['run'], 'tools': ['python']}\n",
            "tools/runner.py": "import helper\n", "tools/helper.py": "",
            "scripts/s.py": "", "src/main.c": "", "other/o.txt": "",
        }))
        self.addCleanup(repository.directory.cleanup)
        answer = repository.read()
        found = inputs(answer, "suite/test_alpha.py")
        for path in ("tools/runner.py", "tools/helper.py", "scripts/s.py", "src/main.c"):
            self.assertIn(path, found)
        self.assertNotIn("other/o.txt", found)
        self.assertEqual(["run", "build"], unit(answer, "suite/test_alpha.py")["products"])
        self.assertEqual(["cc", "emulator", "platformio", "python"],
                         [tool["name"] for tool in unit(answer, "suite/test_alpha.py")["tools"]])


class AnInputReadFromTheLastCommitCarriesItsMark(unittest.TestCase):
    def test_a_committed_input_is_listed_with_the_mark_and_a_working_one_without(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = Repository(base(**{
            "suite/test_alpha.py": "UNIT_READS = {'paths': ['live.txt'], 'committed': ['designs/']}\n",
            "live.txt": "", "designs/board.kicad_pcb": "", "designs/plan.md": "",
        }))
        self.addCleanup(repository.directory.cleanup)
        # A file only the last commit holds is still read from it; one only the working tree holds is not.
        os.remove(os.path.join(repository.root, "designs", "plan.md"))
        repository.write("designs/new.md", "")
        found = inputs(repository.read(), "suite/test_alpha.py")
        self.assertIs(True, found["designs/board.kicad_pcb"])
        self.assertIs(True, found["designs/plan.md"])
        self.assertNotIn("designs/new.md", found)
        self.assertIs(False, found["live.txt"])
        text = repository.cli().stdout
        self.assertIn("    designs/plan.md  (read from the last commit)\n", text)
        self.assertIn("    live.txt\n", text)


class ADeclarationThatCannotBeReadIsRefusedNamingTheUnitAndTheEntry(unittest.TestCase):
    def refused(self, files: dict[str, str]) -> tuple[subprocess.CompletedProcess, dict]:
        repository = Repository(base(**files))
        self.addCleanup(repository.directory.cleanup)
        result = repository.cli("--format", "json")
        return result, json.loads(result.stdout)

    def test_a_path_matching_no_file_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        for entry in ("gone.txt", "gone/", "docs/*.md"):
            with self.subTest(entry=entry):
                result, answer = self.refused({"suite/test_alpha.py": f"UNIT_READS = {{'paths': [{entry!r}]}}\n",
                                               "docs/a.txt": ""})
                self.assertEqual(1, result.returncode)
                self.assertEqual(("suite/test_alpha.py", entry), refusal(answer)[:2])
                self.assertIn("matching no file", refusal(answer)[2])
                self.assertEqual([], answer["units"])

    def test_an_unknown_product_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        result, answer = self.refused({"suite/test_alpha.py": "UNIT_READS = {'products': ['nowhere']}\n"})
        self.assertEqual(1, result.returncode)
        self.assertEqual(("suite/test_alpha.py", "nowhere", "names no declared product"), refusal(answer))

    def test_an_unknown_tool_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        result, answer = self.refused({"suite/test_alpha.py": "UNIT_READS = {'tools': ['python', 'hammer']}\n"})
        self.assertEqual(1, result.returncode)
        self.assertEqual(("suite/test_alpha.py", "hammer"), refusal(answer)[:2])
        self.assertIn("closed list", refusal(answer)[2])

    def test_a_cycle_among_products_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        result, answer = self.refused({
            "verification-units.yaml": TIER + "products:\n  first: {products: [second]}\n  second: {products: [first]}\n",
            "suite/test_alpha.py": "UNIT_READS = {'products': ['first']}\n",
        })
        self.assertEqual(1, result.returncode)
        refused = [item for item in answer["refusals"] if "cycle" in item["reason"]]
        self.assertTrue(refused, answer["refusals"])
        self.assertTrue(any(item["unit"] == "suite/test_alpha.py" for item in refused), refused)
        self.assertIn("first -> second -> first", refused[0]["reason"])

    def test_the_text_form_names_the_unit_and_the_entry(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = Repository(base(**{"suite/test_alpha.py": "UNIT_READS = {'tools': ['hammer']}\n"}))
        self.addCleanup(repository.directory.cleanup)
        result = repository.cli()
        self.assertEqual(1, result.returncode)
        self.assertIn("REFUSED | suite/test_alpha.py | hammer | is not a tool on the closed list", result.stdout)


class UnitsDeclaredInATiersFile(unittest.TestCase):
    TIER_UNITS = TIER + textwrap.dedent("""\
        discover:
          - task: t:build
            kind: build
            pattern: 'run -e (\\S+)$'
          - task: t:check
            kind: check
            pattern: '^python3 tools/(.+)$'
        products:
          build:alpha: {paths: [src/], tools: [cc]}
        units:
          - id: build:alpha
            products: [build:alpha]
          - id: "check:check_one.py data/one.txt"
            files: [tools/check_one.py]
            paths: [data/one.txt]
            tools: [python]
        """)

    def setUp(self):
        self.repository = Repository(base(**{
            "verification-units.yaml": self.TIER_UNITS,
            "suite/test_alpha.py": "UNIT_READS = {}\n",
            "tools/check_one.py": "import shared\n", "tools/shared.py": "",
            "data/one.txt": "", "src/main.c": "",
        }))
        self.addCleanup(self.repository.directory.cleanup)

    def test_a_build_and_a_check_found_from_their_tasks_are_listed_with_their_inputs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        answer = self.repository.read()
        self.assertEqual({"src/main.c"}, set(inputs(answer, "build:alpha")))
        self.assertEqual("t:build", unit(answer, "build:alpha")["task"])
        self.assertEqual({"tools/check_one.py", "tools/shared.py", "data/one.txt"},
                         set(inputs(answer, "check:check_one.py data/one.txt")))
        self.assertEqual("t:check", unit(answer, "check:check_one.py data/one.txt")["task"])

    def test_a_build_the_task_runs_and_no_declaration_names_is_undeclared(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        answer = self.repository.read()
        self.assertEqual([{"id": "build:beta", "kind": "build", "task": "t:build", "where": "verification-units.yaml"}],
                         answer["undeclared"])
        self.assertNotIn("build:beta", [item["id"] for item in answer["units"]])

    def test_a_declared_unit_no_rule_discovers_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        self.repository.write("verification-units.yaml", self.TIER_UNITS + "  - id: build:gamma\n    tools: [cc]\n")
        answer = self.repository.read()
        self.assertIn(("build:gamma", "verification-units.yaml"),
                      [(item["unit"], item["entry"]) for item in answer["refusals"]])

    def test_a_task_is_resolved_whichever_task_file_defines_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        # The checks' task moves into an included task file under a namespace, and its
        # name is unchanged, so the declaration naming it is unchanged too.
        self.repository.write("Taskfile.yml", textwrap.dedent("""\
            version: "3"
            includes:
              t:
                taskfile: ./firmware/Tasks.yml
            tasks:
              t:test:
                cmds: [python3 run.py]
            """))
        self.repository.write("firmware/Tasks.yml", textwrap.dedent("""\
            version: "3"
            tasks:
              build:
                cmds: ["pio run -e alpha"]
              check:
                cmds: ["python3 tools/check_one.py data/one.txt"]
            """))
        answer = self.repository.read()
        self.assertEqual([], answer["refusals"])
        self.assertEqual("t:check", unit(answer, "check:check_one.py data/one.txt")["task"])
        self.assertEqual({"src/main.c"}, set(inputs(answer, "build:alpha")))
        # A name no task file defines is refused.
        self.repository.write("firmware/Tasks.yml", "version: '3'\ntasks:\n  build:\n    cmds: ['pio run -e alpha']\n")
        answer = self.repository.read()
        self.assertTrue(any("t:check" in item["reason"] for item in answer["refusals"]), answer["refusals"])


class AUnitWithNoDeclarationIsListedUndeclared(unittest.TestCase):
    def test_a_test_module_with_no_declaration_is_undeclared_not_given_empty_inputs(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = Repository(base(**{
            "suite/test_alpha.py": "UNIT_READS = {}\n",
            "suite/test_bare.py": "import unittest\n",
        }))
        self.addCleanup(repository.directory.cleanup)
        answer = json.loads(repository.cli("--format", "json").stdout)
        self.assertEqual(["suite/test_bare.py"], [item["id"] for item in answer["undeclared"]])
        self.assertEqual(["suite/test_alpha.py"], [item["id"] for item in answer["units"]])
        self.assertIn("UNDECLARED | suite/test_bare.py | test-module", repository.cli().stdout)

    def test_a_declaration_that_is_not_a_literal_is_refused_rather_than_run(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        repository = Repository(base(**{"suite/test_alpha.py": "UNIT_READS = dict(paths=['x'])\n"}))
        self.addCleanup(repository.directory.cleanup)
        answer = repository.read()
        self.assertEqual(("suite/test_alpha.py", "UNIT_READS"), refusal(answer)[:2])


class DiscoveryThatFindsNoUnitIsRefused(unittest.TestCase):
    def test_a_repository_with_no_unit_is_refused(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        for files in ({"Taskfile.yml": TASKFILE}, base(**{"suite/helper.py": ""})):
            with self.subTest(files=sorted(files)):
                repository = Repository(files)
                self.addCleanup(repository.directory.cleanup)
                result = repository.cli("--format", "json")
                self.assertEqual(1, result.returncode)
                answer = json.loads(result.stdout)
                self.assertEqual("(discovery)", refusal(answer)[0])
                self.assertIn("no verification unit was found", refusal(answer)[2])
                self.assertIn("REFUSED | (discovery)", repository.cli().stdout)


def executable(folder: str, name: str, output: str) -> str:
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"#!/bin/sh\necho '{output}'\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


class EveryToolOnTheClosedListIsAskedItsVersion(unittest.TestCase):
    def test_each_tool_gives_the_version_its_query_reads_and_an_absent_tool_says_absent(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        with tempfile.TemporaryDirectory() as folder:
            core = os.path.join(folder, "core")
            for platform, version in (("native", "1.2.3"), ("ststm32", "19.4.0")):
                os.makedirs(os.path.join(core, "platforms", platform))
                with open(os.path.join(core, "platforms", platform, "platform.json"), "w", encoding="utf-8") as handle:
                    json.dump({"version": version}, handle)
            environment = {
                "PATH": os.environ.get("PATH", ""), "HOME": folder,
                "CC": executable(folder, "cc", "Apple clang version 17.0.0 (clang-1700)"),
                "PIO": executable(folder, "pio", "PlatformIO Core, version 6.1.19"),
                "PLATFORMIO_CORE_DIR": core,
                "KICAD_CLI": executable(folder, "kicad-cli", "10.0.8"),
                "RESVG": executable(folder, "resvg", "0.47.0"),
                "GERBONARA_PYTHON": executable(folder, "gpython", "1.6.3"),
                "RENODE": executable(folder, "renode", "Renode v1.16.1.12345"),
                "BLENDER": executable(folder, "blender", "Blender 5.3.0"),
                "NODE": executable(folder, "node", "v24.14.0"),
                "CAD_PYTHON": executable(folder, "cadpython", "unused"),
            }
            repository = Repository(base(**{
                "suite/test_alpha.py": f"UNIT_READS = {{'tools': {sorted(unit_reads.TOOLS)!r}}}\n",
                unit_reads.CAD_PINS: "# pins\npython==3.13\nbuild123d==0.13.0\npytest==9.2.0\n",
            }))
            self.addCleanup(repository.directory.cleanup)
            tools = {tool["name"]: tool for tool in unit(repository.read(environment=environment), "suite/test_alpha.py")["tools"]}
            self.assertEqual(sorted(unit_reads.TOOLS), sorted(tools))
            expected = {
                "cc": "17.0.0", "platformio": "6.1.19", "platformio-native": "1.2.3", "platformio-ststm32": "19.4.0",
                "kicad": "10.0.8", "resvg": "0.47.0", "gerbonara": "1.6.3", "emulator": "1.16.1.12345",
                "blender": "5.3.0", "node": "24.14.0",
                "python": ".".join(str(part) for part in sys.version_info[:3]),
                "cad-python": "python==3.13 build123d==0.13.0 pytest==9.2.0",
            }
            for name, version in expected.items():
                with self.subTest(tool=name):
                    self.assertEqual(("present", version), (tools[name]["state"], tools[name]["version"]))
            self.assertEqual("present", tools["git"]["state"])
            self.assertRegex(tools["git"]["version"], r"^\d+\.\d+")

            # Each tool absent: a stated result, not an error, and the rest of the listing stands.
            missing = os.path.join(folder, "missing")
            absent = {**{key: missing for key in ("CC", "PIO", "KICAD_CLI", "RESVG", "GERBONARA_PYTHON", "RENODE",
                                                  "BLENDER", "NODE", "CAD_PYTHON")},
                      "PLATFORMIO_CORE_DIR": missing, "PATH": "", "HOME": folder}
            answer = repository.read(environment=absent)
            tools = {tool["name"]: tool for tool in unit(answer, "suite/test_alpha.py")["tools"]}
            for name in ("cc", "platformio", "platformio-native", "platformio-ststm32", "kicad", "resvg",
                         "gerbonara", "emulator", "blender", "node", "cad-python"):
                with self.subTest(absent=name):
                    self.assertEqual(("absent", None), (tools[name]["state"], tools[name]["version"]))
                    self.assertTrue(tools[name]["why"])
            self.assertEqual([], answer["refusals"])

    def test_the_cad_environments_version_is_the_pin_files_and_changes_with_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        with tempfile.TemporaryDirectory() as folder:
            environment = {"HOME": folder, "PATH": "", "CAD_PYTHON": executable(folder, "cadpython", "Python 3.12.0")}
            repository = Repository(base(**{
                "suite/test_alpha.py": "UNIT_READS = {'tools': ['cad-python']}\n",
                unit_reads.CAD_PINS: "python==3.13\nbuild123d==0.13.0\n",
            }))
            self.addCleanup(repository.directory.cleanup)
            (tool,) = unit(repository.read(environment=environment), "suite/test_alpha.py")["tools"]
            self.assertEqual("python==3.13 build123d==0.13.0", tool["version"])
            repository.write(unit_reads.CAD_PINS, "python==3.13\nbuild123d==0.14.0\n")
            (tool,) = unit(repository.read(environment=environment), "suite/test_alpha.py")["tools"]
            self.assertEqual("python==3.13 build123d==0.14.0", tool["version"])
            repository.write(unit_reads.CAD_PINS, "build123d==0.14.0\n")
            (tool,) = unit(repository.read(environment=environment), "suite/test_alpha.py")["tools"]
            self.assertEqual("absent", tool["state"])
            self.assertIn("python", tool["why"])


class TheRepositorysOwnCadPinsAreTheOnesTheSetupInstallsAndReadsBack(unittest.TestCase):
    def test_the_setup_task_installs_from_the_pin_file_and_reads_back_against_it(self):
        # SOL-VERIFY-UNIT-READS-DECLARED-AND-PROVEN.C1: A reader of declarations lists every unit of every kind the solution names. For each unit it gives the unit's inputs and tools: - its own file or files; - the repository modules it imports, followed transitively. This includes function-level and conditional imports, and modules found through a folder the unit adds to the import path. - its declared paths, expanded against the working tree: a file, a folder taken whole, or a glob; - the inputs and tools of every product it names, followed transitively through products that consume products; - the tools it names, each with a version the reader obtains by a query for that tool on the closed list. The printed case's CAD environment takes its version from the single pin file, and a tool that is absent gives a stated result of absent, not an error. A declared input may be marked as read from the last commit rather than the working tree, and the listing carries that mark. The reader refuses, naming the unit and the entry: - a declaration that names a path matching no file; - an unknown product; - an unknown tool; - a cycle among products. It lists a discovered unit with no declaration as undeclared, rather than giving it empty inputs, and refuses a discovery that finds no unit. Tests over a synthetic repository drive each of these cases, and each test fails if the listed inputs, tools, marks or refusal are wrong: - a module importing a helper that imports another; - an import inside a function; - a module found through an added import path; - an import of a module outside the repository; - a declared folder; - a glob; - a product consuming a product; - an input marked as read from the last commit; - a missing path; - an unknown product; - an unknown tool; - a product cycle; - a build or check declared in a tier's declaration file; - a test module with no declaration; - a version query for each tool on the closed list, the CAD environment's version read from the pin file, and an absent tool; - a tier's declaration naming a task, resolved whichever task file defines it; - discovery that finds no unit, which is refused. Out of scope: deciding which units a round runs, and the nightly's judgement of the declarations.
        import yaml  # noqa: PLC0415

        root = os.path.dirname(os.path.dirname(TOOLS))
        tasks = unit_reads.task_definitions(root, yaml)
        commands = "\n".join(tasks["hw:cad"]["cmds"])
        self.assertIn("hardware/cad-environment.txt", commands.replace("{{.HW_DIR}}", "hardware"))
        pins = dict(unit_reads.cad_pins(root))
        # No version is written anywhere in the task but the pin file.
        for name, version in pins.items():
            if name != "python":
                self.assertNotIn(f"{name}=={version}", commands)
        self.assertIn("python", pins)


if __name__ == "__main__":
    unittest.main()
