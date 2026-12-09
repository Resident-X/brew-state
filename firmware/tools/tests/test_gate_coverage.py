#!/usr/bin/env python3
"""The gates guarding the seams discover their subjects rather than being given them.

Every case here is driven against a synthetic tree: a build file declaring
environments that exist nowhere, structures with no code behind them, and
artefacts that are shell scripts. That is deliberate. A gate that could only be
exercised by starting a real build could not be shown to fail, and these are
the gates whose whole purpose is to fail when something has been forgotten.

The cases fall into three groups: what the build file is read to say, that each
converted gate reaches a subject nobody named, and that each converted gate
stops rather than reporting success when it discovers nothing at all.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import build_environments  # noqa: E402
import check_sanitizers  # noqa: E402
import run_host_artefacts  # noqa: E402
from plant_check_fixtures import (  # noqa: E402
    SyntheticTree,
    declare_environments,
    host_environment,
    run_check,
)


UNIT_READS = {
    "paths": ["firmware/tools/check_direct_calls.py", "firmware/tools/check_estimator_compiled.py", "firmware/tools/check_structure_exclusive.py", "firmware/tools/run_host_tests.py"],
    "tools": ["python"],
}


def executable_script(path: str, body: str) -> str:
    """A file that runs, standing in for something the build would have produced."""
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n" + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


# --- What the build file is read to say -------------------------------------


class BuildFileResolution(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C2: what an environment declares, resolved as the build resolves it.

    A gate reading the build file has to agree with the build about what an
    environment says, or it covers something other than what is built. The
    inheritance and reference forms the real file uses are what is asserted
    here, along with refusing rather than guessing when a reference names
    something absent.
    """

    def setUp(self):
        self.project = tempfile.TemporaryDirectory()
        self.addCleanup(self.project.cleanup)

    def write(self, content: str) -> str:
        path = os.path.join(self.project.name, "platformio.ini")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return self.project.name

    def test_an_environment_inherits_what_it_extends(self):
        self.write(
            "[base]\nplatform = native\nbuild_src_filter = +<control/>\n\n"
            "[env:host]\nextends = base\n"
        )
        (environment,) = build_environments.load(self.project.name)
        self.assertEqual("native", environment.platform)
        self.assertEqual("+<control/>", environment.source_filter)

    def test_an_environments_own_value_wins_over_the_inherited_one(self):
        self.write(
            "[base]\nplatform = native\nbuild_src_filter = +<control/>\nbuild_src_flags = -Wall\n\n"
            "[env:host]\nextends = base\nbuild_src_flags = -Werror\n"
        )
        (environment,) = build_environments.load(self.project.name)
        self.assertEqual("-Werror", environment.source_flags)

    def test_a_reference_to_another_sections_value_is_substituted(self):
        self.write(
            "[common]\nsources = +<control/>\n\n"
            "[base]\nplatform = native\nbuild_src_filter = ${common.sources} +<hw/sim/>\n\n"
            "[env:host]\nextends = base\n"
            "build_src_filter = ${base.build_src_filter} +<plant/alpha/>\n"
        )
        (environment,) = build_environments.load(self.project.name)
        self.assertEqual("+<control/> +<hw/sim/> +<plant/alpha/>", environment.source_filter)

    def test_a_reference_to_the_section_it_is_written_in_is_substituted(self):
        self.write(
            "[env:host]\nplatform = native\nsources = +<control/>\n"
            "build_src_filter = ${this.sources} +<app/native/>\n"
        )
        (environment,) = build_environments.load(self.project.name)
        self.assertEqual("+<control/> +<app/native/>", environment.source_filter)

    def test_a_reference_to_something_absent_is_refused_rather_than_emptied(self):
        # Substituting nothing would silently drop a term of the filter, and a
        # filter missing a term is a build compiling something else. The message
        # is asserted too: one naming an inheritance that does not exist sends
        # the reader to the wrong line.
        self.write("[env:host]\nplatform = native\nbuild_src_filter = ${common.sources}\n")
        with self.assertRaisesRegex(
            build_environments.ConfigurationError, r"\$\{common\.sources\}.*not declared"
        ):
            build_environments.load(self.project.name)

    def test_a_host_environment_leaving_its_filter_to_the_default_is_refused(self):
        # PlatformIO would compile everything under src/. Reading the absence as
        # "compiles nothing" would drop the environment out of every set a gate
        # covers without a word, which is the silence all of this exists against.
        self.write("[env:host]\nplatform = native\n")
        with self.assertRaisesRegex(build_environments.ConfigurationError, "build_src_filter"):
            build_environments.load(self.project.name)

    def test_multiple_parents_are_inherited_in_order(self):
        self.write(
            "[first]\nplatform = native\nbuild_src_filter = +<a/>\nbuild_src_flags = -Wall\n\n"
            "[second]\nbuild_src_filter = +<b/>\n\n"
            "[env:host]\nextends = first, second\n"
        )
        (environment,) = build_environments.load(self.project.name)
        self.assertEqual("+<b/>", environment.source_filter)
        self.assertEqual("-Wall", environment.source_flags)

    def test_a_value_wrapped_over_several_lines_is_read_as_one(self):
        self.write(
            "[env:host]\nplatform = native\n"
            "build_src_filter =\n    +<control/>\n    +<app/native/>\n"
        )
        (environment,) = build_environments.load(self.project.name)
        self.assertEqual("+<control/> +<app/native/>", environment.source_filter)

    def test_extending_something_absent_is_refused(self):
        self.write("[env:host]\nextends = missing\n")
        with self.assertRaises(build_environments.ConfigurationError):
            build_environments.load(self.project.name)

    def test_an_inheritance_cycle_is_reported_rather_than_followed(self):
        self.write("[a]\nextends = b\n\n[b]\nextends = a\n\n[env:host]\nextends = a\n")
        with self.assertRaises(build_environments.ConfigurationError):
            build_environments.load(self.project.name)

    def test_a_missing_build_file_is_reported(self):
        with self.assertRaises(build_environments.ConfigurationError):
            build_environments.load(self.project.name)

    def test_sections_that_are_not_environments_are_not_environments(self):
        self.write(
            "[platformio]\ndefault_envs = host\n\n"
            "[env:host]\nplatform = native\nbuild_src_filter = +<control/>\n"
        )
        self.assertEqual(["host"], [e.name for e in build_environments.load(self.project.name)])


class EnvironmentClassification(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C2: which environments a gate finds, and which it leaves alone.

    SOL-FILTER-TERM-PREFIX-READING.C2: an environment linking a path outside the source root is not counted as producing a host artefact.

    Each set a gate covers is defined by a property the environment declares,
    so that adding an environment puts it in the right set without anybody
    editing a gate. The sets are asserted here against one tree carrying every
    shape the real build file carries.
    """

    def setUp(self):
        self.project = tempfile.TemporaryDirectory()
        self.addCleanup(self.project.cleanup)
        declare_environments(
            self.project.name,
            [
                ("host", host_environment("alpha")),
                ("host_second", host_environment("beta")),
                (
                    "host_refused",
                    host_environment(None, custom_must_not_build="it names no structure"),
                ),
                (
                    "host_test",
                    host_environment(
                        "alpha",
                        entry_point=False,
                        test_build_src="yes",
                        custom_strict_flags_exemption="the runner's support file comes through here",
                    ),
                ),
                ("target", {"platform": "ststm32", "build_src_filter": "+<control/>"}),
            ],
        )
        self.environments = build_environments.load(self.project.name)

    def named(self, environments):
        return [environment.name for environment in environments]

    def entry_point_written_as(self, term: str):
        """One host environment whose entry-point term is written as given.

        Declared here rather than in the shared tree, because the cases above
        assert that tree's membership exactly and an environment added to it
        for one question would change the answers to the others.
        """
        declare_environments(
            self.project.name,
            [
                (
                    "host_subject",
                    {
                        "platform": "native",
                        "build_src_filter": f"+<control/> +<plant/alpha/> +<{term}>",
                    },
                )
            ],
        )
        return self.named(
            build_environments.artefact_environments(
                build_environments.load(self.project.name)
            )
        )

    def test_an_entry_point_outside_the_source_root_is_not_this_projects(self):
        """`../app/native/` is a different directory from `app/native/`.

        Read as the same one, the gates that inspect artefacts are handed an
        environment that produces none of ours -- discovered, and wrong.
        """
        self.assertNotIn("host_subject", self.entry_point_written_as("../app/native/"))

    def test_the_entry_point_written_plainly_is_still_found(self):
        self.assertIn("host_subject", self.entry_point_written_as("app/native/"))

    def test_an_entry_point_written_relative_to_here_is_still_found(self):
        self.assertIn("host_subject", self.entry_point_written_as("./app/native/"))

    def test_the_target_build_is_not_a_host_environment(self):
        self.assertNotIn("target", self.named(build_environments.host_environments(self.environments)))

    def test_every_host_environment_is_covered_including_the_one_running_tests(self):
        self.assertEqual(
            ["host", "host_second", "host_test"],
            self.named(build_environments.host_environments(self.environments)),
        )

    def test_an_environment_required_to_be_refused_is_left_alone_with_its_reason(self):
        self.assertNotIn(
            "host_refused", self.named(build_environments.host_environments(self.environments))
        )
        (refused,) = build_environments.refused_environments(self.environments)
        self.assertEqual("host_refused", refused.name)
        self.assertIn("names no structure", refused.must_not_build_reason)

    def test_a_refused_environment_naming_no_marker_expects_the_structure_selection_ones(self):
        """SOL-TARGET-ACTUATION-CHANNEL-MAP-COMPLETE.C3: an environment declaring
        `custom_must_not_build` and nothing else about the marker is read as
        expecting the marker the structure-selection check has always printed --
        the environments already in the build file before this option existed
        never had to be revisited to name it themselves."""
        (refused,) = build_environments.refused_environments(self.environments)
        self.assertEqual(
            build_environments.DEFAULT_MUST_NOT_BUILD_MARKER, refused.must_not_build_marker
        )

    def test_a_refused_environment_naming_its_own_marker_is_read_as_declared(self):
        """SOL-TARGET-ACTUATION-CHANNEL-MAP-COMPLETE.C3: an environment's own
        declared marker is read back distinctly from a sibling's default one."""
        declare_environments(
            self.project.name,
            [
                (
                    "host_refused",
                    host_environment(None, custom_must_not_build="it names no structure"),
                ),
                (
                    "host_refused_elsewhere",
                    host_environment(
                        None,
                        custom_must_not_build="its own table is one entry short",
                        custom_must_not_build_marker="table_incomplete",
                    ),
                ),
            ],
        )
        environments = build_environments.load(self.project.name)
        by_name = {environment.name: environment for environment in environments}
        self.assertEqual("table_incomplete", by_name["host_refused_elsewhere"].must_not_build_marker)
        # The sibling declared with no marker of its own still falls back to the
        # shared default rather than picking up this one.
        self.assertEqual(
            build_environments.DEFAULT_MUST_NOT_BUILD_MARKER,
            by_name["host_refused"].must_not_build_marker,
        )

    def test_only_environments_linking_the_host_entry_point_produce_an_artefact(self):
        self.assertEqual(
            ["host", "host_second"],
            self.named(build_environments.artefact_environments(self.environments)),
        )

    def test_only_environments_compiling_the_sources_into_the_runner_run_tests(self):
        self.assertEqual(
            ["host_test"], self.named(build_environments.test_environments(self.environments))
        )

    def test_each_environment_reports_the_structure_it_selects(self):
        selected = {
            environment.name: environment.structure(["alpha", "beta"])
            for environment in self.environments
        }
        self.assertEqual("alpha", selected["host"])
        self.assertEqual("beta", selected["host_second"])
        self.assertIsNone(selected["host_refused"])
        self.assertIsNone(selected["target"])

    def test_a_filter_taking_a_directory_wholesale_includes_the_entry_point(self):
        environment = build_environments.Environment(
            name="host", options={"platform": "native", "build_src_filter": "+<app/>"}
        )
        self.assertTrue(environment.links_host_entry_point)

    def test_a_filter_taking_the_entry_point_back_out_does_not_link_it(self):
        # Reading only the additions would report an entry point the artefact
        # does not have, and the run task would then hand it a description it
        # cannot take.
        environment = build_environments.Environment(
            name="host",
            options={"platform": "native", "build_src_filter": "+<app/> -<app/native/>"},
        )
        self.assertFalse(environment.links_host_entry_point)

    def test_the_artefact_and_its_objects_are_where_the_build_puts_them(self):
        (host,) = [e for e in self.environments if e.name == "host"]
        self.assertEqual(
            os.path.join("p", ".pio", "build", "host", "program"), host.artefact("p")
        )
        self.assertEqual(
            os.path.join("p", ".pio", "build", "host", "src", "control"),
            host.objects_under("p", os.path.join("src", "control")),
        )


# --- The analysis gate ------------------------------------------------------


class AnalysisCoversEveryHostEnvironment(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C2: every environment producing a host artefact is verified.

    SOL-PLANT-SEAM-GATE-COVERAGE.C3: the strict warning settings are required where they can be scoped.

    The compilation database each environment would produce is supplied by a
    stand-in for the build system, so the gate's own judgement is exercised
    rather than the host's toolchain: what matters is which environments it
    asks about and what it demands of each.
    """

    def setUp(self):
        self.project = tempfile.TemporaryDirectory()
        self.addCleanup(self.project.cleanup)
        self.source_directory = os.path.join(self.project.name, "src", "control")
        os.makedirs(self.source_directory)
        self.source = os.path.join(self.source_directory, "control.c")
        with open(self.source, "w", encoding="utf-8") as handle:
            handle.write("int control;\n")

        self.databases = os.path.join(self.project.name, "databases")
        os.makedirs(self.databases)
        self.log = os.path.join(self.project.name, "asked.log")
        self.pio = executable_script(
            os.path.join(self.project.name, "pio"),
            f'echo "$3" >> "{self.log}"\n'
            f'cp "{self.databases}/$3.json" compile_commands.json\n',
        )

    def database(self, environment: str, flags) -> None:
        entries = [
            {
                "directory": self.project.name,
                "file": self.source,
                "arguments": ["cc", *flags, "-c", self.source],
            }
        ]
        with open(os.path.join(self.databases, f"{environment}.json"), "w", encoding="utf-8") as h:
            json.dump(entries, h)

    def check(self):
        return run_check(
            "check_sanitizers.py", "--project", self.project.name, "--pio", self.pio
        )

    def asked(self) -> list[str]:
        if not os.path.exists(self.log):
            return []
        with open(self.log, "r", encoding="utf-8") as handle:
            return handle.read().split()

    ANALYSED = check_sanitizers.SANITIZER_FLAGS + check_sanitizers.STRICT_FLAGS

    def test_every_host_environment_is_asked_about_without_being_named(self):
        declare_environments(
            self.project.name,
            [
                ("host", host_environment("alpha", entry_point=False)),
                ("host_second", host_environment("beta", entry_point=False)),
            ],
        )
        self.database("host", self.ANALYSED)
        self.database("host_second", self.ANALYSED)
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["host", "host_second"], self.asked())

    def test_an_environment_added_later_is_covered_with_no_change_to_the_invocation(self):
        # The failure this removes: an environment that drops the analysis
        # after the gate's invocation was written, and nothing notices.
        declare_environments(
            self.project.name,
            [
                ("host", host_environment("alpha", entry_point=False)),
                ("host_added_later", host_environment("beta", entry_point=False)),
            ],
        )
        self.database("host", self.ANALYSED)
        self.database("host_added_later", check_sanitizers.STRICT_FLAGS)
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("host_added_later", result.stderr)
        self.assertIn("-fsanitize=address,undefined", result.stderr)

    def test_an_environment_required_to_be_refused_is_not_required_to_build_cleanly(self):
        declare_environments(
            self.project.name,
            [
                ("host", host_environment("alpha", entry_point=False)),
                (
                    "host_refused",
                    host_environment(None, custom_must_not_build="it names no structure"),
                ),
            ],
        )
        self.database("host", self.ANALYSED)
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("host_refused", self.asked())
        self.assertIn("it names no structure", result.stdout)

    def test_an_environment_built_for_the_mutation_sweep_is_excused_and_says_so(self):
        # The gate builds what it covers, and this one is built by a toolchain
        # nobody is required to have. What must not happen is the exclusion
        # being silent: a gate naming what it covered while saying nothing about
        # what it skipped reads as though it covered everything.
        declare_environments(
            self.project.name,
            [
                ("host", host_environment("alpha", entry_point=False)),
                (
                    "host_mutation",
                    host_environment(
                        "alpha",
                        entry_point=False,
                        test_build_src="yes",
                        custom_mutation_sweep="it is compiled by a mutation toolchain the "
                        "ordinary gates do not require",
                    ),
                ),
            ],
        )
        self.database("host", self.ANALYSED)
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("host_mutation", self.asked())
        self.assertIn("is not covered", result.stdout)
        self.assertIn("mutation toolchain the ordinary gates do not require", result.stdout)

    def test_the_strict_settings_are_required_where_nothing_foreign_shares_the_path(self):
        declare_environments(
            self.project.name, [("host", host_environment("alpha", entry_point=False))]
        )
        self.database("host", check_sanitizers.SANITIZER_FLAGS)
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("-Werror", result.stderr)

    def test_an_environment_compiling_the_runners_sources_may_drop_them_with_a_reason(self):
        declare_environments(
            self.project.name,
            [
                (
                    "host_test",
                    host_environment(
                        "alpha",
                        entry_point=False,
                        test_build_src="yes",
                        custom_strict_flags_exemption="the runner's generated support file "
                        "is compiled through this path",
                    ),
                )
            ],
        )
        self.database("host_test", check_sanitizers.SANITIZER_FLAGS)
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_the_exemption_does_not_excuse_the_analysis_itself(self):
        declare_environments(
            self.project.name,
            [
                (
                    "host_test",
                    host_environment(
                        "alpha",
                        entry_point=False,
                        test_build_src="yes",
                        custom_strict_flags_exemption="the runner's support file comes through here",
                    ),
                )
            ],
        )
        self.database("host_test", check_sanitizers.STRICT_FLAGS)
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("-fsanitize=address,undefined", result.stderr)

    def test_an_exemption_on_an_environment_that_could_hold_them_is_refused(self):
        # Otherwise the exemption is a way of turning the settings off rather
        # than an admission that they cannot be held.
        declare_environments(
            self.project.name,
            [
                (
                    "host",
                    host_environment(
                        "alpha",
                        entry_point=False,
                        custom_strict_flags_exemption="they are inconvenient",
                    ),
                )
            ],
        )
        self.database("host", check_sanitizers.SANITIZER_FLAGS)
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("it can carry them", result.stderr)


class TheArtefactIsInspectedForTheRuntime(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C2: an artefact that links no sanitizer runtime is found.

    Instrumented compilation and a linked runtime are separate conditions and
    either can hold while the other does not, so the artefact of every
    environment that links one is inspected. The environment leaving its entry
    point to the test runner has no artefact of its own here, and is not
    required to produce one -- it is run, under the same analysis, by the task
    that runs the tests.
    """

    @classmethod
    def setUpClass(cls):
        cls.compiler = os.environ.get("CC", "clang")
        if subprocess.run([cls.compiler, "--version"], capture_output=True, check=False).returncode:
            raise unittest.SkipTest(f"{cls.compiler} is not available on this host")

    def setUp(self):
        self.project = tempfile.TemporaryDirectory()
        self.addCleanup(self.project.cleanup)
        self.source_directory = os.path.join(self.project.name, "src", "control")
        os.makedirs(self.source_directory)
        self.source = os.path.join(self.source_directory, "control.c")
        with open(self.source, "w", encoding="utf-8") as handle:
            handle.write("int main(void) { return 0; }\n")

        self.databases = os.path.join(self.project.name, "databases")
        os.makedirs(self.databases)
        self.pio = executable_script(
            os.path.join(self.project.name, "pio"),
            f'cp "{self.databases}/$3.json" compile_commands.json\n',
        )

    def database(self, environment: str) -> None:
        entries = [
            {
                "directory": self.project.name,
                "file": self.source,
                "arguments": [
                    "cc",
                    *check_sanitizers.SANITIZER_FLAGS,
                    *check_sanitizers.STRICT_FLAGS,
                    "-c",
                    self.source,
                ],
            }
        ]
        with open(os.path.join(self.databases, f"{environment}.json"), "w", encoding="utf-8") as h:
            json.dump(entries, h)

    def artefact(self, environment: str, *flags: str) -> str:
        directory = os.path.join(self.project.name, ".pio", "build", environment)
        os.makedirs(directory, exist_ok=True)
        binary = os.path.join(directory, "program")
        subprocess.run([self.compiler, *flags, "-o", binary, self.source], check=True)
        return binary

    def check(self):
        return run_check("check_sanitizers.py", "--project", self.project.name, "--pio", self.pio)

    def test_an_artefact_linking_the_runtime_passes(self):
        declare_environments(self.project.name, [("host", host_environment("alpha"))])
        self.database("host")
        self.artefact("host", "-fsanitize=address,undefined")
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_an_artefact_linking_no_runtime_is_found(self):
        # Compiled under the analysis and linked without it: the flags read
        # clean and nothing would be reported at run time.
        declare_environments(self.project.name, [("host", host_environment("alpha"))])
        self.database("host")
        self.artefact("host")
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("links no sanitizer runtime", result.stderr)

    def test_an_artefact_that_has_not_been_built_is_could_not_look_not_a_pass(self):
        # Distinct from a finding, and distinct from success: the gate has to
        # say it could not look, or a tree with no artefacts reads as clean.
        declare_environments(self.project.name, [("host", host_environment("alpha"))])
        self.database("host")
        result = self.check()
        self.assertEqual(2, result.returncode)
        self.assertIn("has not been built", result.stderr)

    def test_the_environment_leaving_its_entry_point_to_the_runner_needs_no_artefact(self):
        declare_environments(
            self.project.name,
            [("host_test", host_environment("alpha", entry_point=False, test_build_src="yes"))],
        )
        self.database("host_test")
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_build_database_that_cannot_be_produced_is_could_not_look(self):
        declare_environments(self.project.name, [("host", host_environment("alpha"))])
        self.artefact("host", "-fsanitize=address,undefined")
        result = self.check()
        self.assertEqual(2, result.returncode)
        self.assertIn("no compilation database", result.stderr)


# --- Running what was built -------------------------------------------------


class EveryHostArtefactIsExecuted(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C5, SOL-USABLE-ESTIMATE-EVERY-STEP.C1: an artefact built under the analysis is run under it, against everything it needs to run at all.

    A sanitizer reports nothing until the code runs, so the environments whose
    artefact takes a parameter description are discovered and each is run
    against every description its own structure ships.

    An artefact also reconstructs a state, which it cannot do without knowing
    what a reading off that machine may plausibly be, so each run is handed its
    structure's limits declaration as well. A structure shipping descriptions
    and no declaration is reported rather than run against a default, because
    an unbounded channel reads as covered to everybody who looks at it.
    """

    def setUp(self):
        self.tree = SyntheticTree()
        self.addCleanup(self.tree.cleanup)
        self.params = os.path.join(self.tree.root.name, "params")
        os.makedirs(self.params)
        self.log = os.path.join(self.tree.root.name, "ran.log")

    def description(self, name: str) -> str:
        path = os.path.join(self.params, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("coefficient = 1.0\n")
        return path

    def limits(self, name: str) -> str:
        """The declaration beside the descriptions, for the structure named in it.

        Its contents are never parsed here -- the runner hands the path over
        and the artefact reads it -- but it reads like one so the fixture stays
        honest about what is being handed across.
        """
        path = os.path.join(self.params, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("some-channel = -1000 .. 250000\n")
        return path

    def artefact(self, environment: str, body: str = "") -> str:
        # Both arguments are logged, so every run the gate makes records what
        # it was handed rather than only that it happened.
        return executable_script(
            self.tree.artefact(environment),
            f'echo "{environment} $1 $2" >> "{self.log}"\n' + body,
        )

    def ran(self) -> list[str]:
        if not os.path.exists(self.log):
            return []
        with open(self.log, "r", encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]

    def run_artefacts(self, *extra: str):
        return run_check(
            "run_host_artefacts.py",
            "--project",
            self.tree.root.name,
            "--plant-root",
            self.tree.plant,
            "--include-dir",
            self.tree.include,
            "--params-dir",
            self.params,
            *extra,
        )

    def test_only_the_environments_named_are_run_and_an_unknown_name_fails_naming_it(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        self.tree.declare([("host_alpha", host_environment("alpha")), ("host_beta", host_environment("beta"))])
        self.artefact("host_alpha")
        self.artefact("host_beta")
        alpha = self.description("alpha.params")
        beta = self.description("beta.params")
        alpha_limits = self.limits("alpha.limits")
        self.limits("beta.limits")
        result = self.run_artefacts("--environment", "host_alpha")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([f"host_alpha {alpha} {alpha_limits}"], self.ran())
        result = self.run_artefacts("--environment", "host_gamma")
        self.assertEqual(1, result.returncode)
        self.assertIn("no environment host_gamma builds a host artefact", result.stderr)
        self.assertEqual([f"host_alpha {alpha} {alpha_limits}"], self.ran())
        self.assertTrue(beta)

    def test_every_artefact_runs_against_every_description_its_structure_ships(self):
        self.tree.declare(
            [
                ("host_alpha", host_environment("alpha")),
                ("host_beta", host_environment("beta")),
            ]
        )
        self.artefact("host_alpha")
        self.artefact("host_beta")
        nominal = self.description("alpha.params")
        variant = self.description("alpha-variant.params")
        beta = self.description("beta.params")
        # One declaration per structure, which every variant of that structure
        # runs against: what varies between variants is what the machine is,
        # not what its sensors can report.
        alpha_limits = self.limits("alpha.limits")
        beta_limits = self.limits("beta.limits")

        result = self.run_artefacts()
        self.assertEqual(0, result.returncode, result.stderr)
        # In name order, which is the order the descriptions are discovered in.
        self.assertEqual(
            [
                f"host_alpha {variant} {alpha_limits}",
                f"host_alpha {nominal} {alpha_limits}",
                f"host_beta {beta} {beta_limits}",
            ],
            self.ran(),
        )

    def test_an_environment_added_later_is_run_with_no_change_to_the_invocation(self):
        self.tree.structure("gamma")
        self.tree.declare(
            [
                ("host_alpha", host_environment("alpha")),
                ("host_gamma", host_environment("gamma")),
            ]
        )
        self.artefact("host_alpha")
        self.artefact("host_gamma")
        self.description("alpha.params")
        self.description("gamma.params")
        self.limits("alpha.limits")
        self.limits("gamma.limits")

        result = self.run_artefacts()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("host_gamma", " ".join(self.ran()))

    def test_the_environment_leaving_its_entry_point_to_the_runner_is_not_run_here(self):
        # Its artefact takes no description, so there is nothing to hand it. It
        # is run, under the same analysis, by the task that runs the tests.
        self.tree.declare(
            [
                ("host_alpha", host_environment("alpha")),
                ("host_test", host_environment("alpha", entry_point=False, test_build_src="yes")),
            ]
        )
        self.artefact("host_alpha")
        self.artefact("host_test")
        self.description("alpha.params")
        self.limits("alpha.limits")

        result = self.run_artefacts()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(1, len(self.ran()))

    def test_a_structure_shipping_no_description_stops_rather_than_skipping_its_artefact(self):
        self.tree.declare([("host_alpha", host_environment("alpha"))])
        self.artefact("host_alpha")
        result = self.run_artefacts()
        self.assertEqual(2, result.returncode)
        self.assertIn("ships no parameter description", result.stderr)

    def test_an_artefact_that_has_not_been_built_stops_rather_than_being_skipped(self):
        self.tree.declare([("host_alpha", host_environment("alpha"))])
        self.description("alpha.params")
        result = self.run_artefacts()
        self.assertEqual(2, result.returncode)
        self.assertIn("has not been built", result.stderr)

    def test_a_structure_shipping_no_limits_declaration_is_reported_rather_than_run(self):
        # Reported rather than run against a default, for the reason a default
        # is refused everywhere else here: an unbounded channel reads as
        # covered to everybody who looks at it, and nothing about the run would
        # distinguish a channel nobody bounded from one somebody decided was
        # fine.
        self.tree.declare([("host_alpha", host_environment("alpha"))])
        self.artefact("host_alpha")
        self.description("alpha.params")
        result = self.run_artefacts()
        self.assertEqual(2, result.returncode)
        self.assertIn("ships no limits declaration", result.stderr)
        self.assertEqual([], self.ran())

    def test_the_limits_declaration_is_handed_to_the_artefact_as_its_second_argument(self):
        # The artefact is told which description to read and what a reading off
        # that machine may be, in that order. A gate that ran it against the
        # description alone would exercise the artefact's default rather than
        # what the structure declares.
        self.tree.declare([("host_alpha", host_environment("alpha"))])
        self.artefact("host_alpha")
        description = self.description("alpha.params")
        limits = self.limits("alpha.limits")
        result = self.run_artefacts()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([f"host_alpha {description} {limits}"], self.ran())

    def test_a_limits_declaration_belongs_to_the_whole_of_a_structures_name(self):
        # `thermo` must not inherit `thermoblock`'s declaration any more than
        # it inherits its descriptions, and it must not be handed one because a
        # variant of another structure happened to be named for it.
        self.limits("thermoblock.limits")
        self.limits("thermoblock-variant.limits")
        self.assertEqual("", run_host_artefacts.limits_for("thermo", self.params))
        self.assertEqual(
            os.path.join(self.params, "thermoblock.limits"),
            run_host_artefacts.limits_for("thermoblock", self.params),
        )

    def test_a_run_that_fails_fails_the_task(self):
        self.tree.declare([("host_alpha", host_environment("alpha"))])
        self.artefact("host_alpha", "exit 1\n")
        self.description("alpha.params")
        self.limits("alpha.limits")
        result = self.run_artefacts()
        self.assertEqual(1, result.returncode)
        self.assertIn("exited 1", result.stderr)

    def test_a_description_no_structure_claims_is_reported_rather_than_left_unrun(self):
        # Renaming a description out of the convention is how one drops out of
        # the analysis: it still looks like part of it and takes no part in it.
        self.tree.declare([("host_alpha", host_environment("alpha"))])
        self.artefact("host_alpha")
        self.description("alpha.params")
        self.description("alpha_variant.params")
        result = self.run_artefacts()
        self.assertEqual(1, result.returncode)
        self.assertIn("alpha_variant.params", result.stderr)
        self.assertIn("belong to no structure", result.stderr)

    def test_a_description_belongs_to_the_whole_of_a_structures_name(self):
        # `thermo` must not inherit `thermoblock`'s descriptions, which is what
        # a bare prefix match would give it.
        for name in ("thermo.params", "thermoblock.params", "thermoblock-variant.params"):
            self.description(name)
        self.assertEqual(
            ["thermo.params"],
            [os.path.basename(p) for p in run_host_artefacts.descriptions_for("thermo", self.params)],
        )
        self.assertEqual(
            ["thermoblock-variant.params", "thermoblock.params"],
            [
                os.path.basename(p)
                for p in run_host_artefacts.descriptions_for("thermoblock", self.params)
            ],
        )


class TheTestTaskDiscoversItsEnvironments(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C6: tests run because they exist, not because a line names them.

    A forgotten test environment leaves nothing behind to notice -- no missing
    artefact, no error, just tests that never ran. So the environments are
    discovered from the property the build file already carries.
    """

    def setUp(self):
        # A tree with structures in it, because which structures the discovered
        # environments have to cover is part of what this gate establishes.
        self.tree = SyntheticTree(structures=("alpha",))
        self.addCleanup(self.tree.cleanup)
        self.tree.suite("test_alpha")
        self.project = self.tree.root
        self.log = os.path.join(self.project.name, "ran.log")
        self.pio = executable_script(
            os.path.join(self.project.name, "pio"), f'echo "$3" >> "{self.log}"\n'
        )

    def ran(self) -> list[str]:
        if not os.path.exists(self.log):
            return []
        with open(self.log, "r", encoding="utf-8") as handle:
            return self.read_names(handle.read())

    @staticmethod
    def read_names(content: str) -> list[str]:
        return [line.strip() for line in content.splitlines() if line.strip()]

    def run_tests(self, pio: str | None = None, *extra: str):
        return run_check(
            "run_host_tests.py",
            "--project",
            self.project.name,
            "--pio",
            pio or self.pio,
            "--plant-root",
            self.tree.plant,
            "--include-dir",
            self.tree.include,
            *extra,
        )

    def test_named_suites_run_alone_and_the_every_suite_is_claimed_check_fails_only_the_full_run(self):
        # SOL-VERIFY-ROUND-RUNS-CHANGED-UNITS.C3: Each tier's runner runs exactly the units the round selected: the firmware tooling, the emulation suite, the board tooling stage, the firmware unit-test suites, the build-time checks, the builds, the host runs, the board check design by design, the twin's units, one per test file, with runners that take the selected files, the component-document check with its real-record tests, the frozen-pass check and the printed case's test units, which report under the board tier. The board tier runs, for each selected unit, the runner that the unit's kind declares, and the printed case's runner is the one SOL-HW-HEATER-WALL-BOARD-PRINTED-CASE-TESTS-RUN-IN-ROUND-AND-NIGHTLY declares. The frozen-pass check runs before any selected board unit that needs the CAD tool; it needs only git and the interpreter, so it reports even when the CAD tool is missing. A tier with no selected unit is not started. A failing tier stops the round, with later tiers and the sweep reported as not reached. A selected unit needing a missing or too-old tool stops the round naming the tool, and a round selecting no unit that needs a tool runs without it. An untracked board design file fails the round naming it. The exit status is the verdict. The closing lines state, for each tier, the units run, the units skipped with the time of the pass each relied on and the time saved from the per-unit durations file of the last nightly that ran in full, fetched by run id, and the units not reached. Each closing statement can be read on its own, naming the unit, what happened to it and why, with no knowledge of the selection code. Tests drive a tier with none selected, a failing unit, a missing tool needed and not needed, an untracked design and a mixed round, a board unit of a synthetic kind that brings its own runner, and each fails if the units run, the verdict or a closing statement is wrong. Out of scope: the order of tests within a unit. When the nightly's durations cannot be read, the closing line says the time saved is unknown and says why, and the round does not fail on it. The daily-status tool's run-history reading, which lists run-level fields only, is extended to fetch the durations file.
        # The subset mode the round uses runs only the suites named, each in every
        # environment that claims it; the check that every suite is claimed is a
        # check of the whole tree and fails the full run only.
        self.tree.suite("test_alpha_edges")
        self.tree.suite("test_forgotten")
        self.pio = executable_script(os.path.join(self.project.name, "pio"), f'echo "$@" >> "{self.log}"\n')
        declare_environments(
            self.project.name,
            [
                ("host_test", host_environment("alpha", entry_point=False, test_build_src="yes",
                                               test_filter="test_alpha*")),
                ("host_edges", host_environment("alpha", entry_point=False, test_build_src="yes",
                                                test_filter="test_alpha_edges")),
            ],
        )
        full = self.run_tests()
        self.assertEqual(1, full.returncode)
        self.assertIn("test_forgotten", full.stderr)
        self.assertIn("runs nowhere", full.stderr)
        self.assertEqual([], self.ran())
        subset = self.run_tests(None, "--suite", "test_alpha_edges")
        self.assertEqual(0, subset.returncode, subset.stderr)
        self.assertEqual(["test -e host_test -f test_alpha_edges", "test -e host_edges -f test_alpha_edges"], self.ran())
        os.remove(self.log)
        subset = self.run_tests(None, "--suite", "test_alpha")
        self.assertEqual(0, subset.returncode, subset.stderr)
        self.assertEqual(["test -e host_test -f test_alpha"], self.ran())
        for name, mention in (("test_forgotten", "runs nowhere"), ("test_missing", "no suite test_missing")):
            with self.subTest(suite=name):
                os.remove(self.log) if os.path.exists(self.log) else None
                named = self.run_tests(None, "--suite", name)
                self.assertEqual(1, named.returncode)
                self.assertIn(mention, named.stderr)
                self.assertEqual([], self.ran())

    def test_the_environment_carrying_tests_is_run(self):
        declare_environments(
            self.project.name,
            [
                ("host", host_environment("alpha")),
                ("host_test", host_environment("alpha", entry_point=False, test_build_src="yes")),
            ],
        )
        result = self.run_tests()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["host_test"], self.ran())

    def test_a_test_environment_added_later_runs_with_no_change_to_the_invocation(self):
        self.tree.structure("beta")
        self.tree.suite("test_beta")
        declare_environments(
            self.project.name,
            [
                ("host_test", host_environment("alpha", entry_point=False, test_build_src="yes")),
                (
                    "host_second_test",
                    host_environment("beta", entry_point=False, test_build_src="yes"),
                ),
            ],
        )
        result = self.run_tests()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["host_test", "host_second_test"], self.ran())

    def test_a_suite_no_environment_would_run_is_reported(self):
        # A filter is what confines an environment to its own suites once two
        # structures ship tests, and a suite no filter takes in runs nowhere
        # while the build stays green.
        self.tree.suite("test_forgotten")
        declare_environments(
            self.project.name,
            [
                (
                    "host_test",
                    host_environment(
                        "alpha", entry_point=False, test_build_src="yes", test_filter="test_alpha"
                    ),
                )
            ],
        )
        result = self.run_tests()
        self.assertEqual(1, result.returncode)
        self.assertIn("test_forgotten", result.stderr)
        self.assertIn("runs nowhere", result.stderr)

    def test_a_filter_naming_a_family_of_suites_claims_them(self):
        self.tree.suite("test_alpha_edges")
        declare_environments(
            self.project.name,
            [
                (
                    "host_test",
                    host_environment(
                        "alpha", entry_point=False, test_build_src="yes", test_filter="test_alpha*"
                    ),
                )
            ],
        )
        result = self.run_tests()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_an_environment_declaring_no_filter_runs_every_suite(self):
        self.tree.suite("test_second")
        declare_environments(
            self.project.name,
            [("host_test", host_environment("alpha", entry_point=False, test_build_src="yes"))],
        )
        result = self.run_tests()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_tree_with_no_suites_at_all_is_reported(self):
        bare = SyntheticTree(structures=("alpha",))
        self.addCleanup(bare.cleanup)
        declare_environments(
            bare.root.name,
            [("host_test", host_environment("alpha", entry_point=False, test_build_src="yes"))],
        )
        result = run_check(
            "run_host_tests.py",
            "--project",
            bare.root.name,
            "--pio",
            self.pio,
            "--plant-root",
            bare.plant,
            "--include-dir",
            bare.include,
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("no test suites", result.stderr)

    def test_a_structure_no_environment_runs_tests_against_is_reported(self):
        # The failure a count of environments cannot see: with more than one
        # test environment in the tree, one of them ceasing to run leaves the
        # others to report success on its behalf.
        self.tree.structure("beta")
        declare_environments(
            self.project.name,
            [("host_test", host_environment("alpha", entry_point=False, test_build_src="yes"))],
        )
        result = self.run_tests()
        self.assertEqual(1, result.returncode)
        self.assertIn("beta", result.stderr)
        self.assertIn("no environment runs tests against", result.stderr)

    def test_a_failing_suite_fails_the_task(self):
        declare_environments(
            self.project.name,
            [("host_test", host_environment("alpha", entry_point=False, test_build_src="yes"))],
        )
        failing = executable_script(os.path.join(self.project.name, "failing_pio"), "exit 1\n")
        result = self.run_tests(pio=failing)
        self.assertEqual(1, result.returncode)
        self.assertIn("host_test", result.stderr)


# --- Nothing to cover is a failure ------------------------------------------


class AGateWithNothingToCoverFails(unittest.TestCase):
    """SOL-PLANT-SEAM-GATE-COVERAGE.C4: a gate that discovers nothing stops rather than passing.

    A gate covering an empty set reports success in exactly the way a gate
    nobody ran does. Each converted gate is driven here against a tree with
    nothing in it for that gate to find, and none of them is allowed to report
    success.
    """

    def setUp(self):
        self.tree = SyntheticTree()
        self.addCleanup(self.tree.cleanup)
        self.params = os.path.join(self.tree.root.name, "params")
        os.makedirs(self.params)

    def declare_nothing(self) -> None:
        self.tree.declare([("target", {"platform": "ststm32", "build_src_filter": "+<control/>"})])

    def test_the_exclusivity_gate_finds_no_artefact_carrying_a_structure(self):
        self.declare_nothing()
        result = run_check(
            "check_structure_exclusive.py",
            "--project",
            self.tree.root.name,
            "--plant-root",
            self.tree.plant,
            "--include-dir",
            self.tree.include,
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing to cover", result.stderr)

    def test_the_direct_call_gate_finds_no_artefact(self):
        self.declare_nothing()
        result = run_check(
            "check_direct_calls.py",
            "--project",
            self.tree.root.name,
            "--header",
            os.path.join(self.tree.include, "plant_model.h"),
            "--objects-in",
            os.path.join("src", "app", "native"),
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing to cover", result.stderr)

    def test_the_analysis_gate_finds_no_host_environment(self):
        self.declare_nothing()
        result = run_check("check_sanitizers.py", "--project", self.tree.root.name)
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing to cover", result.stderr)

    def test_the_run_task_finds_no_artefact_to_run(self):
        self.declare_nothing()
        result = run_check(
            "run_host_artefacts.py",
            "--project",
            self.tree.root.name,
            "--plant-root",
            self.tree.plant,
            "--include-dir",
            self.tree.include,
            "--params-dir",
            self.params,
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing would be run", result.stderr)

    def test_the_test_task_finds_no_environment_carrying_tests(self):
        self.tree.declare([("host", host_environment("alpha"))])
        self.tree.suite("test_alpha")
        result = run_check(
            "run_host_tests.py",
            "--project",
            self.tree.root.name,
            "--plant-root",
            self.tree.plant,
            "--include-dir",
            self.tree.include,
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("no test would run", result.stderr)

    def test_the_test_task_finds_no_structure_to_have_run_tests_against(self):
        empty = SyntheticTree(structures=())
        self.addCleanup(empty.cleanup)
        empty.suite("test_alpha")
        empty.declare(
            [("host_test", host_environment(entry_point=False, test_build_src="yes"))]
        )
        result = run_check(
            "run_host_tests.py",
            "--project",
            empty.root.name,
            "--plant-root",
            empty.plant,
            "--include-dir",
            empty.include,
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("no structures under", result.stderr)

    def test_a_tree_with_no_structures_at_all_stops_the_exclusivity_gate(self):
        empty = SyntheticTree(structures=())
        self.addCleanup(empty.cleanup)
        empty.declare([("host", host_environment("alpha"))])
        result = run_check(
            "check_structure_exclusive.py",
            "--project",
            empty.root.name,
            "--plant-root",
            empty.plant,
            "--include-dir",
            empty.include,
        )
        self.assertEqual(2, result.returncode)
        self.assertIn("0 structure(s)", result.stderr)


class EstimatorCompiledBesideTheControlLogic(unittest.TestCase):
    """SOL-UNMEASURED-STATE-RECONSTRUCTION.C11: the estimator compiles into the
    target build alongside the control law.

    Driven against a synthetic build file rather than this project's, so the
    gate can be shown to fail. An environment that compiles the control logic
    without the estimator does not link, and the environment most likely to be
    left behind is the one nobody builds by hand.
    """

    def setUp(self):
        self.tree = SyntheticTree()
        self.addCleanup(self.tree.cleanup)

    def declare(self, environments):
        declare_environments(self.tree.root.name, environments)
        return run_check("check_estimator_compiled.py", "--project", self.tree.root.name)

    @staticmethod
    def with_estimator(**options):
        declared = host_environment("alpha", **options)
        declared["build_src_filter"] = declared["build_src_filter"] + " +<estimator/>"
        return declared

    def test_an_environment_compiling_both_passes(self):
        result = self.declare([("native", self.with_estimator())])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("compile the estimator beside it", result.stdout)

    def test_an_environment_compiling_the_control_logic_alone_fails(self):
        result = self.declare(
            [("native", self.with_estimator()), ("board", host_environment("alpha"))]
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("board", result.stderr)
        self.assertNotIn("\n  native\n", result.stderr)

    def test_an_environment_that_takes_the_estimator_back_out_is_caught(self):
        dropped = self.with_estimator()
        dropped["build_src_filter"] = dropped["build_src_filter"] + " -<estimator/>"
        result = self.declare([("native", dropped)])
        self.assertEqual(1, result.returncode)
        self.assertIn("native", result.stderr)

    def test_an_environment_required_to_be_refused_is_exempt(self):
        result = self.declare(
            [
                ("native", self.with_estimator()),
                ("broken", host_environment("alpha", custom_must_not_build="names no structure")),
            ]
        )
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_build_file_nothing_compiles_the_control_logic_in_is_refused(self):
        environment = host_environment("alpha")
        environment["build_src_filter"] = "+<plant/alpha/> +<app/native/>"
        result = self.declare([("native", environment)])
        self.assertEqual(2, result.returncode)
        self.assertIn("without inspecting anything", result.stderr)


if __name__ == "__main__":
    unittest.main()
