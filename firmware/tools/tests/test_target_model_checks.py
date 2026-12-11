"""The gates that keep a machine from being built carrying the wrong model.

Two questions are asked here that the host tier never has to ask. A host build
that names a structure describing nothing is a legitimate analysis build; a
build that will be energised carrying those equations is a machine predicting
nothing about itself. And a host build opens the description it is exercised
against, so what it read is answerable afterwards; a target carries the bytes
compiled in, where the one thing that cannot be read back off the running
machine is which description they were.

Both failures are silent on the machine. Predictions that stop matching
observation look exactly like a machine that has drifted, which is the state
the estimator exists to tell apart -- so these are driven against trees that
are wrong in each way rather than reasoned about.

Run with: python3 -m unittest discover -s firmware/tools/tests
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import embedded_description  # noqa: E402
from plant_check_fixtures import (  # noqa: E402
    TOOLS,
    ClaimTree,
    declare_environments,
    run_check,
    write,
)

#: A description in the language the loader accepts. Its content is never
#: parsed here -- these gates compare bytes -- but a description that reads like
#: one keeps the fixtures honest about what is being carried.
DESCRIPTION = (
    "# A synthetic description.\n"
    "alpha.coefficient = 1.5 ~ 0.1 @estimated From nothing in particular.\n"
)

#: A second description of the same structure, of the kind a tree acquires when
#: a variant is added beside the one the design was established against.
VARIANT = (
    "# A synthetic variant description.\n"
    "alpha.coefficient = 2.5 ~ 0.1 @estimated From nothing in particular either.\n"
)

#: The declaration that travels beside the description: what a reading off the
#: machine may plausibly be. Its content is no more parsed here than the
#: description's is, and it reads like one for the same reason.
LIMITS = (
    "# A synthetic limits declaration.\n"
    "some-channel = -1000 .. 250000 @estimated From nothing in particular.\n"
)

#: A second declaration, for the tree that has acquired one beside the intended
#: one.
LIMITS_VARIANT = (
    "# A synthetic variant limits declaration.\n"
    "some-channel = -2000 .. 300000 @estimated From nothing in particular either.\n"
)


#: The declaration that travels beside both: how far from the temperature it was
#: asked for a delivery may sit. Unlike the two above it says nothing about a
#: machine, which is why the fixture writes it under a name carrying no
#: structure's.
TOLERANCE = (
    "# A synthetic tolerance declaration.\n"
    "some-band-milli-c = 2000 @document From nothing in particular.\n"
)

#: A second band, for the tree that has acquired one beside the intended one.
TOLERANCE_VARIANT = (
    "# A synthetic variant tolerance declaration.\n"
    "some-band-milli-c = 3000 @document From nothing in particular either.\n"
)


#: The fourth thing an artefact carries: the pump trim's own gains. Unlike the
#: other three it is neither a fact about the machine nor about the drink --
#: it is a control-tuning policy, on the same footing the tolerance band's own
#: fixture is here, and it travels the same way for the same want of a
#: filesystem on the target.
PUMP_TRIM = (
    "# A synthetic pump trim declaration.\n"
    "some-gain-milli = 4000 @estimated From nothing in particular.\n"
)

#: A second declaration, for the tree that has acquired one beside the intended one.
PUMP_TRIM_VARIANT = (
    "# A synthetic variant pump trim declaration.\n"
    "some-gain-milli = 5000 @estimated From nothing in particular either.\n"
)


#: The fifth thing an artefact carries: how each condition is shown on the
#: panel. Unlike the others its content is read as it is embedded -- by the
#: loader the machine runs -- so the synthetic table is one that loader admits.
#: The condition, key, class and sound words are the loader's own vocabulary;
#: every rhythm name and figure is made up.
INDICATION = "# A synthetic indication table.\n" + "".join(
    f"rhythm.r{index}.on = {on} ms @estimated synthetic\n"
    f"rhythm.r{index}.off = {off} ms @estimated synthetic\n"
    for index, (on, off) in enumerate(((100, 100), (200, 200), (300, 0)))
) + "".join(
    f"sound.{sound}.beeps = {beeps} beeps @estimated synthetic\n"
    f"sound.{sound}.on = 100 ms @estimated synthetic\n"
    f"sound.{sound}.off = 100 ms @estimated synthetic\n"
    f"sound.{sound}.repeat = once\n"
    for beeps, sound in enumerate(("ready", "finished", "needs-you", "fault", "disconnect"), 1)
) + "".join(
    f"entry.{condition}.rank = {rank}\n"
    f"entry.{condition}.class = {kind}\n"
    f"entry.{condition}.keys = {keys}\n"
    f"entry.{condition}.rhythm = {rhythm}\n"
    f"entry.{condition}.sound = none\n"
    f"entry.{condition}.dials = rest\n"
    for rank, (condition, kind, keys, rhythm) in enumerate(
        (
            ("checking-or-retrying", "wait", "ONE", "r0"),
            ("ready", "ready", "ONE", "r1"),
            ("load-power-not-confirmed", "needs-you", "TWO", "r0"),
            ("checks-cannot-run", "needs-you", "TWO", "r1"),
            ("load-draws-while-off", "needs-you", "ONE, TWO", "r2"),
            ("contact-welded", "disconnect", "PWR, MAN, ONE, TWO, PRG", "r0"),
        ),
        1,
    )
)

#: The same table with two entries made to look alike on the keys: the loader
#: refuses it naming the pair.
INDICATION_REFUSED = INDICATION.replace(
    "entry.ready.rhythm = r1\n", "entry.ready.rhythm = r0\n"
)

#: What the loader says about INDICATION_REFUSED.
INDICATION_REFUSAL = (
    "two entries light the same keys with the same timings: checking-or-retrying, ready"
)


UNIT_READS = {
    "paths": ["firmware/include/", "firmware/src/panel/indication_declaration.c", "firmware/tools/check_embedded_description.py", "firmware/tools/check_indication_table.py", "firmware/tools/check_machine_build_settings.py", "firmware/tools/check_machine_structure_selected.py", "firmware/tools/check_selection_refused.py", "firmware/tools/check_target_carries_model.py", "firmware/tools/pio_embed_description.py"],
    "tools": ["python", "cc"],
}


def target_environment(structure: str | None = None, **options):
    """One environment building for a board, as the build file would declare it."""
    terms = ["+<control/>", "+<plant/common/>", "+<hw/board/>", "+<app/board/>"]
    if structure is not None:
        terms.append(f"+<plant/{structure}/>")
    declared = {"platform": "ststm32", "build_src_filter": " ".join(terms)}
    declared.update(options)
    return declared


def carrying_environment(structure: str | None = None, **options):
    """A board environment declaring everything an artefact carries.

    The whole set is what a build is entitled to declare, so the fixture
    declares the whole set. A test about one of them overrides that one, which
    is what makes the tests that leave one out visibly about leaving it out.
    """
    declared = {
        "custom_embedded_description": "params/thermoblock.params",
        "custom_embedded_limits": "params/thermoblock.limits",
        "custom_embedded_tolerance": "params/tolerance.declaration",
        "custom_embedded_pump_trim": "params/pump_trim.declaration",
        "custom_embedded_indication": "params/indication.declaration",
    }
    declared.update(options)
    return target_environment(structure, **declared)


def host_test_environment(
    structure: str,
    description: str,
    limits: str = "params/thermoblock.limits",
    tolerance: str = "params/tolerance.declaration",
    pump_trim: str = "params/pump_trim.declaration",
    indication: str = "params/indication.declaration",
    **options,
):
    """The host environment that pins the tier to a description, as the build file has it.

    It pins the limits declaration, the tolerance declaration and the pump trim
    declaration on the same terms and in the same place, because that is where
    the build states them: each is named separately so that a build pinning
    some and forgetting one is a state a gate can see. Each is defaulted and
    each can be emptied, which is how a test asks about exactly one omission at
    a time.
    """
    declared = {
        "platform": "native",
        "build_src_filter": f"+<control/> +<plant/common/> +<plant/{structure}/> +<app/native/>",
        "build_flags": f"-O1 -D REFERENCE_DESCRIPTION_PATH='\"$PROJECT_DIR/{description}\"'"
        + (f" -D REFERENCE_LIMITS_PATH='\"$PROJECT_DIR/{limits}\"'" if limits else "")
        + (
            f" -D REFERENCE_TOLERANCE_PATH='\"$PROJECT_DIR/{tolerance}\"'"
            if tolerance
            else ""
        )
        + (
            f" -D REFERENCE_PUMP_TRIM_PATH='\"$PROJECT_DIR/{pump_trim}\"'"
            if pump_trim
            else ""
        )
        + (
            f" -D REFERENCE_INDICATION_PATH='\"$PROJECT_DIR/{indication}\"'"
            if indication
            else ""
        ),
        "test_build_src": "yes",
    }
    declared.update(options)
    return declared


class TargetModelTree:
    """A tree with structures, descriptions, and a build file naming environments."""

    def __init__(self):
        self.tree = ClaimTree(structures=("thermoblock",))
        self.tree.structure("fixture", "PLANT_DESCRIBES_NO_MACHINE")
        self.root = self.tree.root.name
        self.params = os.path.join(self.root, "params")
        os.makedirs(self.params, exist_ok=True)
        self.describe("thermoblock.params", DESCRIPTION)
        self.describe("thermoblock.limits", LIMITS)
        self.describe("tolerance.declaration", TOLERANCE)
        self.describe("pump_trim.declaration", PUMP_TRIM)
        self.describe("indication.declaration", INDICATION)
        # The directory every structure shares. It carries no structure header,
        # which is what makes it shared rather than a structure, and the real
        # tree keeps the parameter loader in it.
        os.makedirs(os.path.join(self.tree.plant, "common"), exist_ok=True)
        write(os.path.join(self.tree.plant, "common", "plant_parameters.c"), "/* shared */\n")

    def describe(self, name: str, content: str) -> str:
        path = os.path.join(self.params, name)
        write(path, content)
        return path

    def declare(self, environments) -> str:
        return declare_environments(self.root, environments)

    def generated(self, environment: str) -> str:
        """The directory this environment's build renders into."""
        directory = os.path.join(self.root, ".pio", "build", environment, "generated")
        os.makedirs(directory, exist_ok=True)
        return directory

    def render(
        self,
        environment: str,
        embedding: embedded_description.Embedding,
        source: str,
        data: bytes | None = None,
    ) -> str:
        """Render one embedding the way the build's own script renders it.

        `data` overrides what is carried, so an embedding that has fallen out of
        step with the file it names can be written as one would be found rather
        than described.
        """
        path = os.path.join(self.generated(environment), embedding.generated_name)
        if data is None:
            with open(os.path.join(self.root, source), "rb") as handle:
                data = handle.read()
        write(path, embedded_description.render(source, data, embedding))
        return path

    def generate(
        self,
        environment: str,
        source: str = "params/thermoblock.params",
        data: bytes | None = None,
        limits_source: str = "params/thermoblock.limits",
        limits_data: bytes | None = None,
        tolerance_source: str = "params/tolerance.declaration",
        tolerance_data: bytes | None = None,
        pump_trim_source: str = "params/pump_trim.declaration",
        pump_trim_data: bytes | None = None,
        indication_source: str = "params/indication.declaration",
        indication_data: bytes | None = None,
    ) -> str:
        """Render every embedding and answer the directory they went into.

        Every one, because a build renders every one and a fixture rendering
        some would be exercising the gate against a state no build produces. The
        directory is what the gate is offered, so it is what this hands back.
        """
        self.render(environment, embedded_description.DESCRIPTION, source, data)
        self.render(environment, embedded_description.LIMITS, limits_source, limits_data)
        self.render(
            environment, embedded_description.TOLERANCE, tolerance_source, tolerance_data
        )
        self.render(
            environment, embedded_description.PUMP_TRIM, pump_trim_source, pump_trim_data
        )
        self.render(
            environment, embedded_description.INDICATION, indication_source, indication_data
        )
        return self.generated(environment)

    def cleanup(self) -> None:
        self.tree.cleanup()


class TargetModelCase(unittest.TestCase):
    def setUp(self):
        self.tree = TargetModelTree()
        self.addCleanup(self.tree.cleanup)


# --- a machine build required to be refused ---------------------------------


class AMachineBuildIsDrivenToBeRefused(TargetModelCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C2: a target build naming no plant structure, or more than one, fails rather than choosing.

    The host environments already drive this refusal, and this is not a second
    copy of it. What is established here is that an environment building for a
    machine is in scope on the same terms -- picked up because it declares
    itself refused and not because of what it is called -- and that one nothing
    drives fails the gate rather than sitting there declared and unexercised.
    """

    def fake_pio(self, body: str) -> str:
        path = os.path.join(self.tree.root, "pio")
        write(path, "#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return path

    def declare(self, *refused: str):
        self.tree.declare(
            [("board", target_environment("thermoblock"))]
            + [
                (name, target_environment(custom_must_not_build="it names no structure"))
                for name in refused
            ]
        )

    def check(self, pio: str, *envs: str):
        arguments = ["--project", self.tree.root, "--pio", pio]
        for env in envs:
            arguments.extend(["--env", env])
        return run_check("check_selection_refused.py", *arguments)

    def test_a_machine_build_stopping_on_the_selection_check_passes(self):
        self.declare("board_no_structure")
        result = self.check(
            self.fake_pio('echo "check_structure_selection: names no structure"\nexit 1\n'),
            "board_no_structure",
        )
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_machine_build_that_succeeds_fails_the_check(self):
        """A target that builds carrying no model is the case with no symptom."""
        self.declare("board_no_structure")
        result = self.check(
            self.fake_pio('echo "check_structure_selection: ok"\nexit 0\n'), "board_no_structure"
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("succeeded rather than refusing", result.stderr)

    def test_a_machine_build_stopping_for_another_reason_fails_the_check(self):
        self.declare("board_no_structure")
        result = self.check(
            self.fake_pio('echo "error: something else entirely"\nexit 1\n'), "board_no_structure"
        )
        self.assertEqual(1, result.returncode)

    def test_a_declared_machine_refusal_nobody_drives_fails_the_check(self):
        """Declared and unexercised is the state this gate exists to end."""
        self.declare("board_no_structure", "board_two_structures")
        result = self.check(
            self.fake_pio('echo "check_structure_selection: names no structure"\nexit 1\n'),
            "board_no_structure",
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("board_two_structures", result.stderr)


# --- check_machine_build_settings -------------------------------------------


class AMachineBuildKeepsItsSettings(TargetModelCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C6: the plant sources added to a machine build are compiled under that build's own settings.

    The gate that asks this of the host builds covers only those, by design --
    it is about an analysis the host tier runs. Without this the one artefact
    that gets energised is the one nothing asks it of, and the relaxation would
    be a line in a build file nobody reads twice.
    """

    def check(self):
        return run_check(
            "check_machine_build_settings.py",
            "--project",
            self.tree.root,
            "--plant-root",
            self.tree.tree.plant,
        )

    def declare(self, options=None):
        declared = target_environment("thermoblock", build_src_flags="-Werror")
        declared.update(options or {})
        self.tree.declare([("board", declared)])

    def test_a_machine_build_compiling_the_shared_sources_under_settings_passes(self):
        self.declare()
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_machine_build_with_no_settings_for_our_own_sources_fails(self):
        self.declare({"build_src_flags": ""})
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("applies no settings", result.stderr)

    def test_a_machine_build_declaring_no_settings_at_all_fails(self):
        declared = target_environment("thermoblock")
        self.tree.declare([("board", declared)])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("applies no settings", result.stderr)

    def test_a_machine_build_claiming_the_host_exemption_fails(self):
        """The exemption is for a build compiling sources that are not ours."""
        self.declare({"custom_strict_flags_exemption": "it would be convenient"})
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("turning the settings off", result.stderr)

    def test_a_machine_build_not_compiling_the_shared_sources_fails(self):
        declared = target_environment("thermoblock", build_src_flags="-Werror")
        declared["build_src_filter"] = declared["build_src_filter"].replace(
            "+<plant/common/> ", ""
        )
        self.tree.declare([("board", declared)])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("plant/common", result.stderr)

    def test_shared_sources_taken_back_out_by_a_later_term_fails(self):
        """A filter is what every term leaves, not what one of them adds."""
        declared = target_environment("thermoblock", build_src_flags="-Werror")
        declared["build_src_filter"] += " -<plant/common/>"
        self.tree.declare([("board", declared)])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("plant/common", result.stderr)

    def test_a_shared_directory_named_from_outside_the_root_is_not_read_as_inside_it(self):
        """SOL-FILTER-TERM-READ-IN-ONE-PLACE.C1: this gate reads a term like every other reader does.

        `../plant/common/` is a different directory from `plant/common/`. Read
        as the same one, a machine build compiling none of the shared sources
        is reported as compiling them under its settings. This gate arrived
        carrying its own reading, and this is what holds it to the shared one.
        """
        self.declare(
            {
                "build_src_filter": target_environment("thermoblock")[
                    "build_src_filter"
                ].replace("+<plant/common/>", "+<../plant/common/>")
            }
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("plant/common", result.stderr)

    def test_a_host_build_is_not_asked(self):
        """Host environments have their own gate, and one of them holds an exemption."""
        self.tree.declare(
            [
                ("board", target_environment("thermoblock", build_src_flags="-Werror")),
                (
                    "native_test",
                    dict(
                        host_test_environment("thermoblock", "params/thermoblock.params"),
                        build_src_flags="",
                        custom_strict_flags_exemption="the runner's generated support file",
                    ),
                ),
            ]
        )
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_machine_build_required_to_be_refused_is_not_asked(self):
        self.tree.declare(
            [
                ("board", target_environment("thermoblock", build_src_flags="-Werror")),
                (
                    "board_no_structure",
                    target_environment(custom_must_not_build="it names no structure"),
                ),
            ]
        )
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_second_board_is_covered_without_the_invocation_changing(self):
        self.tree.declare(
            [
                ("board", target_environment("thermoblock", build_src_flags="-Werror")),
                ("second_board", target_environment("thermoblock")),
            ]
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("second_board", result.stderr)

    def test_a_tree_with_no_machine_build_fails_rather_than_passing_vacuously(self):
        self.tree.declare(
            [("native_test", host_test_environment("thermoblock", "params/thermoblock.params"))]
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing to cover", result.stderr)


# --- check_machine_structure_selected ---------------------------------------


class ABuildForAMachineCarriesAMachinesEquations(TargetModelCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C1: a machine build compiles one structure, and one describing a machine.

    The count of structures is not the whole question a machine build faces."""

    def check(self):
        return run_check(
            "check_machine_structure_selected.py",
            "--project",
            self.tree.root,
            "--plant-root",
            self.tree.tree.plant,
            "--include-dir",
            self.tree.tree.include,
        )

    def test_a_machine_describing_structure_passes(self):
        self.tree.declare([("board", target_environment("thermoblock"))])
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("board", result.stdout)

    def test_a_structure_describing_no_machine_fails_the_count_it_would_satisfy(self):
        self.tree.declare([("board", target_environment("fixture"))])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("fixture", result.stderr)
        self.assertIn("PLANT_DESCRIBES_A_MACHINE", result.stderr)

    def test_a_machine_build_naming_no_structure_fails(self):
        self.tree.declare([("board", target_environment())])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no single plant structure", result.stderr)

    def test_a_machine_build_naming_two_structures_fails(self):
        both = target_environment("thermoblock")
        both["build_src_filter"] += " +<plant/fixture/>"
        self.tree.declare([("board", both)])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no single plant structure", result.stderr)

    def test_a_host_build_against_a_structure_describing_no_machine_is_not_asked(self):
        """The fixture exists to be built on the host; only a machine is refused it."""
        self.tree.declare(
            [
                ("board", target_environment("thermoblock")),
                (
                    "native_fixture",
                    {
                        "platform": "native",
                        "build_src_filter": "+<control/> +<plant/fixture/> +<app/native/>",
                    },
                ),
            ]
        )
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_machine_build_required_to_be_refused_is_not_asked(self):
        """A build that must fail is not an artefact anybody is energising."""
        self.tree.declare(
            [
                ("board", target_environment("thermoblock")),
                (
                    "board_no_structure",
                    target_environment(custom_must_not_build="it names no structure"),
                ),
            ]
        )
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_second_board_is_covered_without_the_invocation_changing(self):
        self.tree.declare(
            [
                ("board", target_environment("thermoblock")),
                ("second_board", target_environment("fixture")),
            ]
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("second_board", result.stderr)

    def test_a_tree_with_no_machine_build_fails_rather_than_passing_vacuously(self):
        self.tree.declare(
            [
                (
                    "native",
                    {
                        "platform": "native",
                        "build_src_filter": "+<control/> +<plant/thermoblock/> +<app/native/>",
                    },
                )
            ]
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing to cover", result.stderr)

    def test_a_structure_whose_claim_is_unreadable_fails_rather_than_being_left_out(self):
        """An unreadable claim must not read as a structure describing nothing."""
        self.tree.tree.structure("thermoblock", None)
        self.tree.declare([("board", target_environment("thermoblock"))])
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("PLANT_STRUCTURE_MACHINE_CLAIM", result.stderr)


# --- check_embedded_description ---------------------------------------------


class AMachineCarriesTheVerifiedDescription(TargetModelCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C5: a target build embedding a description other than the verified one fails.

    SOL-ONBOARD-PLANT-MODEL-IDENTITY.C3: the description travels in the artefact rather than being read from a path.

    Each way an artefact's bytes can diverge from what the tier verified, asked
    of every one of the things an artefact carries. They are the same mechanism
    repeated, and the reason each refusal is driven for each of them is that a
    later one acquiring fewer refusals than the first is exactly what a shared
    implementation is supposed to prevent and would not announce.
    """

    def setUp(self):
        super().setUp()
        self.pinned = host_test_environment("thermoblock", "params/thermoblock.params")

    def check(self, *generated: str):
        arguments = ["--project", self.tree.root]
        for entry in generated:
            arguments.extend(["--generated", entry])
        return run_check("check_embedded_description.py", *arguments)

    def declare(self, board_options=None):
        options = carrying_environment("thermoblock")
        options.update(board_options or {})
        self.tree.declare([("board", options), ("native_test", self.pinned)])

    def test_every_embedding_matching_what_is_pinned_passes(self):
        self.declare()
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("byte for byte", result.stdout)

    def test_the_success_line_names_every_one_of_the_things_it_inspected(self):
        """A line naming two while having compared three would misreport its own coverage."""
        self.declare()
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("board's parameter description", result.stdout)
        self.assertIn("board's limits declaration", result.stdout)
        self.assertIn("board's tolerance declaration", result.stdout)
        self.assertIn("board's pump trim declaration", result.stdout)

    def test_a_build_declaring_a_different_description_fails(self):
        """The first divergence: a build naming a description the tier never saw."""
        self.tree.describe("thermoblock-variant.params", VARIANT)
        self.declare({"custom_embedded_description": "params/thermoblock-variant.params"})
        generated = self.tree.generate("board", source="params/thermoblock-variant.params")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("thermoblock-variant.params", result.stderr)
        self.assertIn("parameter description the tier never verified", result.stderr)

    def test_a_build_declaring_a_different_limits_declaration_fails(self):
        self.tree.describe("thermoblock-variant.limits", LIMITS_VARIANT)
        self.declare({"custom_embedded_limits": "params/thermoblock-variant.limits"})
        generated = self.tree.generate(
            "board", limits_source="params/thermoblock-variant.limits"
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("thermoblock-variant.limits", result.stderr)
        self.assertIn("limits declaration the tier never verified", result.stderr)

    def test_a_build_declaring_a_different_tolerance_declaration_fails(self):
        """A machine held to a band the tier never saw is a machine whose only
        evidence of being wrong ends up in the cup."""
        self.tree.describe("tolerance-variant.declaration", TOLERANCE_VARIANT)
        self.declare({"custom_embedded_tolerance": "params/tolerance-variant.declaration"})
        generated = self.tree.generate(
            "board", tolerance_source="params/tolerance-variant.declaration"
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("tolerance-variant.declaration", result.stderr)
        self.assertIn("tolerance declaration the tier never verified", result.stderr)

    def test_a_build_declaring_a_different_pump_trim_declaration_fails(self):
        """The fourth divergence: a build naming gains the tier never saw."""
        self.tree.describe("pump-trim-variant.declaration", PUMP_TRIM_VARIANT)
        self.declare({"custom_embedded_pump_trim": "params/pump-trim-variant.declaration"})
        generated = self.tree.generate(
            "board", pump_trim_source="params/pump-trim-variant.declaration"
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("pump-trim-variant.declaration", result.stderr)
        self.assertIn("pump trim declaration the tier never verified", result.stderr)

    def test_an_embedding_left_stale_by_an_incremental_build_fails(self):
        """The second: the description moved on and the rendered bytes did not."""
        self.declare()
        generated = self.tree.generate("board", data=DESCRIPTION.encode("utf-8"))
        self.tree.describe("thermoblock.params", DESCRIPTION + "alpha.extra = 3.0\n")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of parameter description", result.stderr)
        self.assertIn("disagree about what the machine is", result.stderr)

    def test_limits_left_stale_by_an_incremental_build_fail(self):
        """The same divergence on the other file, which has no symptom either."""
        self.declare()
        generated = self.tree.generate("board", limits_data=LIMITS.encode("utf-8"))
        self.tree.describe("thermoblock.limits", LIMITS + "other-channel = 0 .. 1\n")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of limits declaration", result.stderr)
        self.assertIn("disagree about what the machine is", result.stderr)

    def test_a_tolerance_left_stale_by_an_incremental_build_fails(self):
        """The band was narrowed and the artefact went on carrying the old one."""
        self.declare()
        generated = self.tree.generate("board", tolerance_data=TOLERANCE.encode("utf-8"))
        self.tree.describe("tolerance.declaration", TOLERANCE_VARIANT)
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of tolerance declaration", result.stderr)

    def test_a_pump_trim_left_stale_by_an_incremental_build_fails(self):
        """The gains were retuned and the artefact went on carrying the old ones."""
        self.declare()
        generated = self.tree.generate("board", pump_trim_data=PUMP_TRIM.encode("utf-8"))
        self.tree.describe("pump_trim.declaration", PUMP_TRIM_VARIANT)
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of pump trim declaration", result.stderr)

    def test_an_embedding_rendered_from_a_second_description_fails(self):
        """The third: a variant sitting beside the intended one is what got carried."""
        self.tree.describe("thermoblock-variant.params", VARIANT)
        self.declare()
        generated = self.tree.generate("board", source="params/thermoblock-variant.params")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("generated from params/thermoblock-variant.params", result.stderr)

    def test_limits_rendered_from_a_second_declaration_fail(self):
        self.tree.describe("thermoblock-variant.limits", LIMITS_VARIANT)
        self.declare()
        generated = self.tree.generate(
            "board", limits_source="params/thermoblock-variant.limits"
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("generated from params/thermoblock-variant.limits", result.stderr)
        self.assertIn("pinned limits declaration", result.stderr)

    def test_a_tolerance_rendered_from_a_second_declaration_fails(self):
        self.tree.describe("tolerance-variant.declaration", TOLERANCE_VARIANT)
        self.declare()
        generated = self.tree.generate(
            "board", tolerance_source="params/tolerance-variant.declaration"
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("generated from params/tolerance-variant.declaration", result.stderr)
        self.assertIn("pinned tolerance declaration", result.stderr)

    def test_a_pump_trim_rendered_from_a_second_declaration_fails(self):
        self.tree.describe("pump-trim-variant.declaration", PUMP_TRIM_VARIANT)
        self.declare()
        generated = self.tree.generate(
            "board", pump_trim_source="params/pump-trim-variant.declaration"
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("generated from params/pump-trim-variant.declaration", result.stderr)
        self.assertIn("pinned pump trim declaration", result.stderr)

    def test_an_embedding_carrying_two_descriptions_fails(self):
        """Two definitions leave which one the machine carries to the compiler."""
        self.declare()
        generated = self.tree.generate("board")
        rendered = os.path.join(
            generated, embedded_description.DESCRIPTION.generated_name
        )
        with open(rendered, "a", encoding="utf-8") as handle:
            handle.write(
                embedded_description.render("params/thermoblock.params", b"other")
            )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("defined more than once", result.stderr)

    def test_a_machine_build_declaring_no_description_fails(self):
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_tolerance="params/tolerance.declaration",
                        custom_embedded_pump_trim="params/pump_trim.declaration",
                        custom_embedded_indication="params/indication.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("custom_embedded_description", result.stderr)

    def test_a_machine_build_declaring_no_limits_fails(self):
        """A machine believing every reading is as unstated as one with no model."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_tolerance="params/tolerance.declaration",
                        custom_embedded_pump_trim="params/pump_trim.declaration",
                        custom_embedded_indication="params/indication.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("custom_embedded_limits", result.stderr)
        self.assertIn("limits declaration its artefact carries", result.stderr)

    def test_a_machine_build_declaring_no_tolerance_fails(self):
        """A control path with no band holds every delivery to nothing, and says so
        nowhere: the machine comes up, drives, and reports success."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_pump_trim="params/pump_trim.declaration",
                        custom_embedded_indication="params/indication.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("custom_embedded_tolerance", result.stderr)
        self.assertIn("tolerance declaration its artefact carries", result.stderr)

    def test_a_machine_build_declaring_no_pump_trim_fails(self):
        """A control path refuses to come up at all without the trim's own
        gains, which is a louder failure than the other three but the same
        omission underneath it."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_tolerance="params/tolerance.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("custom_embedded_pump_trim", result.stderr)
        self.assertIn("pump trim declaration its artefact carries", result.stderr)

    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_a_machine_build_declaring_no_indication_table_fails(self):
        """A machine carrying everything but the table showing its conditions."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_tolerance="params/tolerance.declaration",
                        custom_embedded_pump_trim="params/pump_trim.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("custom_embedded_indication", result.stderr)
        self.assertIn("indication table its artefact carries", result.stderr)

    def test_a_build_pinning_no_description_fails(self):
        """A tier pinned to nothing has verified against nothing in particular."""
        self.tree.declare([("board", carrying_environment("thermoblock"))])
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("REFERENCE_DESCRIPTION_PATH", result.stderr)

    def test_a_build_pinning_no_limits_fails(self):
        """The same omission on the other file, which is why it is read separately."""
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                (
                    "native_test",
                    host_test_environment(
                        "thermoblock", "params/thermoblock.params", limits=""
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("REFERENCE_LIMITS_PATH", result.stderr)
        self.assertIn("no limits declaration the verification tier is pinned to", result.stderr)

    def test_a_build_pinning_no_tolerance_fails(self):
        """A tier that pins the machine's files and forgets the band verifies its
        deliveries against nothing in particular."""
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                (
                    "native_test",
                    host_test_environment(
                        "thermoblock", "params/thermoblock.params", tolerance=""
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("REFERENCE_TOLERANCE_PATH", result.stderr)
        self.assertIn(
            "no tolerance declaration the verification tier is pinned to", result.stderr
        )

    def test_a_build_pinning_no_pump_trim_fails(self):
        """A tier pinning the machine's files and the drink's tolerance but
        forgetting the trim never exercised the actual gains the target
        carries."""
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                (
                    "native_test",
                    host_test_environment(
                        "thermoblock", "params/thermoblock.params", pump_trim=""
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("REFERENCE_PUMP_TRIM_PATH", result.stderr)
        self.assertIn(
            "no pump trim declaration the verification tier is pinned to", result.stderr
        )

    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_a_build_pinning_no_indication_table_fails(self):
        """Host tests that never loaded the table the target carries."""
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                (
                    "native_test",
                    host_test_environment(
                        "thermoblock", "params/thermoblock.params", indication=""
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("REFERENCE_INDICATION_PATH", result.stderr)
        self.assertIn(
            "no indication table the verification tier is pinned to", result.stderr
        )

    def test_a_build_pinning_two_descriptions_fails(self):
        self.tree.describe("thermoblock-variant.params", VARIANT)
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                ("native_test", self.pinned),
                (
                    "other_test",
                    host_test_environment(
                        "thermoblock", "params/thermoblock-variant.params"
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("more than one description is named", result.stderr)
        self.assertIn("not settled", result.stderr)

    def test_a_build_pinning_two_limits_declarations_fails(self):
        """Two answers to what a reading may be is no answer at all."""
        self.tree.describe("thermoblock-variant.limits", LIMITS_VARIANT)
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                ("native_test", self.pinned),
                (
                    "other_test",
                    host_test_environment(
                        "thermoblock",
                        "params/thermoblock.params",
                        limits="params/thermoblock-variant.limits",
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("more than one limits declaration is named", result.stderr)
        self.assertIn("thermoblock-variant.limits by other_test", result.stderr)

    def test_a_build_pinning_two_tolerance_declarations_fails(self):
        """Two bands is not a wider band; it is two answers to what the drink demands."""
        self.tree.describe("tolerance-variant.declaration", TOLERANCE_VARIANT)
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                ("native_test", self.pinned),
                (
                    "other_test",
                    host_test_environment(
                        "thermoblock",
                        "params/thermoblock.params",
                        tolerance="params/tolerance-variant.declaration",
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("more than one tolerance declaration is named", result.stderr)
        self.assertIn("tolerance-variant.declaration by other_test", result.stderr)

    def test_a_build_pinning_two_pump_trim_declarations_fails(self):
        """Two answers to how hard the trim corrects is no answer at all."""
        self.tree.describe("pump-trim-variant.declaration", PUMP_TRIM_VARIANT)
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                ("native_test", self.pinned),
                (
                    "other_test",
                    host_test_environment(
                        "thermoblock",
                        "params/thermoblock.params",
                        pump_trim="params/pump-trim-variant.declaration",
                    ),
                ),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("more than one pump trim declaration is named", result.stderr)
        self.assertIn("pump-trim-variant.declaration by other_test", result.stderr)

    def test_a_pinned_description_that_is_not_there_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        os.remove(os.path.join(self.tree.root, "params", "thermoblock.params"))
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing for an artefact to be compared against", result.stderr)

    def test_a_pinned_limits_declaration_that_is_not_there_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        os.remove(os.path.join(self.tree.root, "params", "thermoblock.limits"))
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("pinned to the limits declaration", result.stderr)
        self.assertIn("nothing for an artefact to be compared against", result.stderr)

    def test_a_pinned_tolerance_declaration_that_is_not_there_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        os.remove(os.path.join(self.tree.root, "params", "tolerance.declaration"))
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("pinned to the tolerance declaration", result.stderr)
        self.assertIn("nothing for an artefact to be compared against", result.stderr)

    def test_a_pinned_pump_trim_declaration_that_is_not_there_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        os.remove(os.path.join(self.tree.root, "params", "pump_trim.declaration"))
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("pinned to the pump trim declaration", result.stderr)
        self.assertIn("nothing for an artefact to be compared against", result.stderr)

    def test_an_embedding_offered_for_something_that_is_not_a_machine_build_fails(self):
        self.declare()
        generated = self.tree.generate("native_test")
        result = self.check(f"native_test={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("does not build an artefact for a machine", result.stderr)

    def test_offering_nothing_reads_every_machine_build_from_its_own_build_directory(self):
        """Naming none is how the gate outside the build covers a board nobody named."""
        self.declare()
        self.tree.generate("board")
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("board", result.stdout)

    def test_a_machine_build_whose_embedding_was_never_rendered_fails(self):
        """Comparing no bytes must not report that the bytes compared."""
        self.declare()
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no generated embedding of the parameter description", result.stderr)
        self.assertIn("no generated embedding of the limits declaration", result.stderr)
        self.assertIn("no generated embedding of the tolerance declaration", result.stderr)
        self.assertIn("no generated embedding of the pump trim declaration", result.stderr)

    def test_a_machine_build_whose_limits_alone_were_never_rendered_fails(self):
        """Half a rendering is the state an added embedding arrives through."""
        self.declare()
        self.tree.generate("board")
        os.remove(
            os.path.join(
                self.tree.generated("board"), embedded_description.LIMITS.generated_name
            )
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no generated embedding of the limits declaration", result.stderr)

    def test_a_machine_build_whose_tolerance_alone_was_never_rendered_fails(self):
        """The state an embedding added later arrives through, on the newest one."""
        self.declare()
        self.tree.generate("board")
        os.remove(
            os.path.join(
                self.tree.generated("board"),
                embedded_description.TOLERANCE.generated_name,
            )
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no generated embedding of the tolerance declaration", result.stderr)

    def test_a_machine_build_whose_pump_trim_alone_was_never_rendered_fails(self):
        """The state the newest embedding of all arrives through."""
        self.declare()
        self.tree.generate("board")
        os.remove(
            os.path.join(
                self.tree.generated("board"),
                embedded_description.PUMP_TRIM.generated_name,
            )
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no generated embedding of the pump trim declaration", result.stderr)

    def test_a_generated_directory_inside_the_source_tree_is_refused(self):
        """A rendered file kept in the tree is the second copy this exists to prevent."""
        self.declare()
        inside = os.path.join(self.tree.root, "src", "generated")
        os.makedirs(inside, exist_ok=True)
        for embedding in embedded_description.EMBEDDINGS:
            write(
                os.path.join(inside, embedding.generated_name),
                embedded_description.render(
                    "params/thermoblock.params", b"whatever", embedding
                ),
            )
        result = self.check(f"board={inside}")
        self.assertEqual(1, result.returncode)
        self.assertIn("is inside the source tree", result.stderr)

    def test_a_second_board_is_compared_without_being_named(self):
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                ("second_board", carrying_environment("thermoblock")),
                ("native_test", self.pinned),
            ]
        )
        self.tree.generate("board")
        self.tree.generate("second_board", data=b"# something else entirely\n")
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("second_board", result.stderr)

    def test_a_generated_file_that_is_not_an_embedding_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        write(
            os.path.join(generated, embedded_description.DESCRIPTION.generated_name),
            "const char reference_description[] = { 0x00 };\n",
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("description-source:", result.stderr)
        self.assertIn("parameter description", result.stderr)

    def test_a_generated_limits_file_that_is_not_an_embedding_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        write(
            os.path.join(generated, embedded_description.LIMITS.generated_name),
            "const char reference_limits[] = { 0x00 };\n",
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("limits declaration", result.stderr)
        self.assertIn("description-source:", result.stderr)

    def test_a_generated_tolerance_file_that_is_not_an_embedding_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        write(
            os.path.join(generated, embedded_description.TOLERANCE.generated_name),
            "const char reference_tolerance[] = { 0x00 };\n",
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("tolerance declaration", result.stderr)
        self.assertIn("description-source:", result.stderr)

    def test_a_generated_pump_trim_file_that_is_not_an_embedding_fails(self):
        self.declare()
        generated = self.tree.generate("board")
        write(
            os.path.join(generated, embedded_description.PUMP_TRIM.generated_name),
            "const char reference_pump_trim[] = { 0x00 };\n",
        )
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("pump trim declaration", result.stderr)
        self.assertIn("description-source:", result.stderr)

    def test_a_second_board_declaring_the_wrong_description_is_caught(self):
        self.tree.describe("thermoblock-variant.params", VARIANT)
        self.tree.declare(
            [
                ("board", carrying_environment("thermoblock")),
                (
                    "second_board",
                    carrying_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock-variant.params",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        generated = self.tree.generate("board")
        result = self.check(f"board={generated}")
        self.assertEqual(1, result.returncode)
        self.assertIn("second_board", result.stderr)

    def test_the_generated_argument_wants_a_directory_and_says_so(self):
        self.declare()
        result = self.check("board")
        self.assertEqual(2, result.returncode)
        self.assertIn("--generated wants ENV=DIR", result.stderr)


# --- check_target_carries_model ---------------------------------------------


class TheArtefactCarriesTheModel(TargetModelCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C8: the artefact a machine would run retains the plant model's operations.

    SOL-ONBOARD-PLANT-MODEL-IDENTITY.C3: the description travels in the artefact, read back out of the artefact itself.

    Everything the artefact carries is asked about, not the description alone.
    The linker treats them all the same way, and a file that reached the artefact
    through this mechanism after the gate was written would otherwise be the one
    thing nothing established had survived.

    SOL-ONBOARD-PLANT-MODEL-IDENTITY.C7: the target build links the maths the plant sources call into. That criterion is
    established by the build itself, as its own text says -- but only while the
    equations calling into the maths are still in what gets linked. This is what
    keeps that from becoming a question nobody asks: an artefact they were
    dropped from links cleanly whether the maths could be resolved or not.

    What survives the linker, asked of the artefact rather than of the build.

    Everything else here is established before an artefact exists. The linker
    discards what nothing reaches, and nothing on the machine drives the model
    yet, so an artefact that dropped the equations is the state every earlier
    check passes on.
    """

    @classmethod
    def setUpClass(cls):
        cls.compiler = os.environ.get("CC", "clang")
        if subprocess.run(
            [cls.compiler, "--version"], capture_output=True, check=False
        ).returncode:
            raise unittest.SkipTest(f"{cls.compiler} is not available on this host")

    def check(self):
        return run_check(
            "check_target_carries_model.py",
            "--project",
            self.tree.root,
            "--include-dir",
            self.tree.tree.include,
            "--params-dir",
            "params",
        )

    def declare(self, *names: str):
        environments = [(name, carrying_environment("thermoblock")) for name in names]
        environments.append(("native_test", host_test_environment("thermoblock", "params/thermoblock.params")))
        self.tree.declare(environments)

    def link(self, environment: str, *, operations=("plant_model_init", "plant_model_step"),
             descriptions=("params/thermoblock.params",),
             limits=("params/thermoblock.limits",),
             tolerances=("params/tolerance.declaration",),
             pump_trims=("params/pump_trim.declaration",),
             indications=("params/indication.declaration",)):
        """Link an artefact defining the given operations and carrying the given bytes.

        Each file goes in through the same rendering the build uses, so what a
        real artefact would carry is what is compiled here rather than a
        restatement of it. Each is given as a list because carrying none and
        carrying two are both states an artefact can be in, and they are the two
        this gate exists to report.

        Every array is referred to from `main`, because a linker discards what
        nothing reaches -- which is the failure the gate is about, and a fixture
        that let it happen by accident would be exercising the gate against
        something other than what it claims to have built.
        """
        directory = os.path.join(self.tree.root, ".pio", "build", environment)
        os.makedirs(directory, exist_ok=True)
        artefact = os.path.join(directory, "firmware.elf")

        parts = []
        symbols = []
        for embedding, carried in (
            (embedded_description.DESCRIPTION, descriptions),
            (embedded_description.LIMITS, limits),
            (embedded_description.TOLERANCE, tolerances),
            (embedded_description.PUMP_TRIM, pump_trims),
            (embedded_description.INDICATION, indications),
        ):
            for index, path in enumerate(carried):
                with open(os.path.join(self.tree.root, path), "rb") as handle:
                    rendered = embedded_description.render(path, handle.read(), embedding)
                symbol = f"{embedding.symbol}_{index}"
                symbols.append(symbol)
                parts.append(
                    rendered.replace(
                        f"const char {embedding.symbol}[]", f"const char {symbol}[]"
                    )
                )
        parts.extend(f"int {name}(void) {{ return 0; }}\n" for name in operations)
        used = "".join(f"    total += {name}();\n" for name in operations)
        used += "".join(f"    total += {symbol}[0];\n" for symbol in symbols)
        parts.append(f"int main(void) {{\n    int total = 0;\n{used}    return total;\n}}\n")

        source = os.path.join(self.tree.root, f"{environment}.c")
        write(source, "\n".join(parts))
        subprocess.run([self.compiler, "-o", artefact, source], check=True)
        return artefact

    def test_an_artefact_carrying_the_model_and_the_description_passes(self):
        self.declare("board")
        self.link("board")
        result = self.check()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_an_artefact_the_model_was_discarded_from_fails(self):
        """The regression with no symptom: the build succeeds, the model is gone."""
        self.declare("board")
        self.link("board", operations=("plant_model_init",))
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("plant_model_step", result.stderr)
        self.assertIn("discarded", result.stderr)

    def test_an_artefact_carrying_no_description_fails(self):
        self.declare("board")
        self.link("board", descriptions=())
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("0 time(s)", result.stderr)

    def test_an_artefact_carrying_no_limits_fails(self):
        """Bounds the linker dropped leave the estimator correcting against
        whatever a broken channel reports, which looks like drift."""
        self.declare("board")
        self.link("board", limits=())
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of the limits declaration", result.stderr)
        self.assertIn("0 time(s)", result.stderr)

    def test_an_artefact_carrying_no_tolerance_fails(self):
        """A band the linker dropped is not a wider band. It is a machine that
        makes coffee and holds it to nothing, reporting success throughout."""
        self.declare("board")
        self.link("board", tolerances=())
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of the tolerance declaration", result.stderr)
        self.assertIn("0 time(s)", result.stderr)

    def test_an_artefact_carrying_no_pump_trim_fails(self):
        """Gains the linker dropped leave the control path with nothing to
        satisfy control_init's own refusal -- a symptom this gate finds before
        the machine ever tries to come up."""
        self.declare("board")
        self.link("board", pump_trims=())
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of the pump trim declaration", result.stderr)
        self.assertIn("0 time(s)", result.stderr)

    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_an_artefact_carrying_no_indication_table_fails(self):
        """A table the linker dropped is a table the target never checked."""
        self.declare("board")
        self.link("board", indications=())
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of the indication table", result.stderr)
        self.assertIn("0 time(s)", result.stderr)

    def test_an_artefact_carrying_the_band_twice_fails(self):
        """Two copies leave which one the running machine is held to unanswerable
        from the artefact, which is the one place it can still be asked."""
        self.declare("board")
        self.link(
            "board",
            tolerances=("params/tolerance.declaration", "params/tolerance.declaration"),
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of the tolerance declaration", result.stderr)
        self.assertIn("2 time(s)", result.stderr)

    def test_an_artefact_carrying_the_pump_trim_twice_fails(self):
        """Two copies of the trim's own gains is the same ambiguity again."""
        self.declare("board")
        self.link(
            "board",
            pump_trims=("params/pump_trim.declaration", "params/pump_trim.declaration"),
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("bytes of the pump trim declaration", result.stderr)
        self.assertIn("2 time(s)", result.stderr)

    def test_an_artefact_carrying_a_second_limits_declaration_fails(self):
        """Another machine's bounds beside the intended ones is the same
        ambiguity a second description is, and just as quiet."""
        self.tree.describe("thermoblock-variant.limits", LIMITS_VARIANT)
        self.declare("board")
        self.link(
            "board",
            limits=("params/thermoblock.limits", "params/thermoblock-variant.limits"),
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("thermoblock-variant.limits", result.stderr)
        self.assertIn("limits declaration the machine is running on", result.stderr)

    def test_a_declaration_nothing_meant_to_embed_reaching_the_artefact_is_caught(self):
        """Nothing in the tree puts the cadence declaration into an image. One
        that arrives there is a build that has begun embedding files nobody
        decided to embed, and it is found by the same search that would find a
        rival band -- which is why that search covers the whole suffix rather
        than being given up because the suffix is shared."""
        self.tree.describe("cadence.declaration", "# Another declaration entirely.\n")
        self.declare("board")
        self.link(
            "board",
            tolerances=("params/tolerance.declaration", "params/cadence.declaration"),
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("cadence.declaration", result.stderr)
        self.assertIn("tolerance declaration the machine is running on", result.stderr)

    def test_an_artefact_carrying_a_second_description_fails(self):
        """Two descriptions in one image leaves the machine's numbers unsettled."""
        self.tree.describe("thermoblock-variant.params", VARIANT)
        self.declare("board")
        self.link(
            "board",
            descriptions=("params/thermoblock.params", "params/thermoblock-variant.params"),
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("thermoblock-variant.params", result.stderr)
        self.assertIn("description the machine is running on", result.stderr)

    def test_an_artefact_that_has_not_been_built_fails(self):
        self.declare("board")
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("no artefact at", result.stderr)

    def test_a_second_board_is_covered_without_the_invocation_changing(self):
        self.declare("board", "second_board")
        self.link("board")
        self.link("second_board", operations=("plant_model_init",))
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("second_board", result.stderr)

    def test_a_tree_with_no_machine_build_fails_rather_than_passing_vacuously(self):
        self.tree.declare(
            [("native_test", host_test_environment("thermoblock", "params/thermoblock.params"))]
        )
        result = self.check()
        self.assertEqual(1, result.returncode)
        self.assertIn("nothing to cover", result.stderr)

    def test_a_seam_declaring_no_operations_is_an_error_rather_than_a_pass(self):
        """An empty list would look for nothing and find it."""
        self.declare("board")
        self.link("board")
        write(os.path.join(self.tree.tree.include, "plant_model.h"), "/* nothing here */\n")
        result = self.check()
        self.assertEqual(2, result.returncode)
        self.assertIn("declares no operations", result.stderr)


# --- pio_embed_description --------------------------------------------------


#: A stand-in for the build system, so the script that renders into an artefact
#: can be driven on a host that has no PlatformIO installed.
#:
#: It answers the three substitutions the script makes and turns Exit into the
#: process exit SCons's own Exit is, which is what makes a refusal observable
#: here as an exit status rather than as a description of one. Anything the
#: script does beyond that -- what it puts on the include path -- is printed, so
#: a test can assert on it rather than reach into the script's variables.
PIO_DRIVER = '''import sys

project_dir, build_dir, environment_name, script = sys.argv[1:5]


class BuildEnvironment:
    def subst(self, token):
        return {
            "$PROJECT_DIR": project_dir,
            "$BUILD_DIR": build_dir,
            "$PIOENV": environment_name,
        }[token]

    def Exit(self, code):
        sys.exit(code)

    def Prepend(self, **values):
        for name, entries in values.items():
            for entry in entries:
                print(f"prepend {name} {entry}")


namespace = {"__name__": "__main__", "Import": lambda *names: None, "env": BuildEnvironment()}
with open(script, "r", encoding="utf-8") as handle:
    exec(compile(handle.read(), script, "exec"), namespace)
'''


class TheArtefactIsGivenWhatItCarries(TargetModelCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C3: what an artefact carries is rendered into it by the build rather than read from a path.

    The renderer is driven rather than reasoned about, because the state it
    exists to refuse -- an artefact carrying a description of a machine and no
    statement of what a reading off it may plausibly be -- compiles cleanly and
    reports nothing on the running machine.
    """

    def setUp(self):
        super().setUp()
        self.pinned = host_test_environment("thermoblock", "params/thermoblock.params")

    def declare(self, board_options=None):
        options = carrying_environment("thermoblock")
        options.update(board_options or {})
        self.tree.declare([("board", options), ("native_test", self.pinned)])

    def embed(self, environment: str = "board", compiler: str | None = None):
        # The script resolves its own imports and the check it runs from
        # PROJECT_DIR, because the working directory a build runs it from is not
        # guaranteed. A synthetic project therefore has to have those tools where
        # the script looks for them, and linking rather than copying keeps this
        # driving the scripts as they are rather than a snapshot of them.
        linked = os.path.join(self.tree.root, "tools")
        if not os.path.exists(linked):
            os.symlink(TOOLS, linked)

        driver = os.path.join(self.tree.root, "drive_extra_script.py")
        write(driver, PIO_DRIVER)
        environ = dict(os.environ)
        if compiler is not None:
            environ["CC"] = compiler
        return subprocess.run(
            [
                sys.executable,
                driver,
                self.tree.root,
                os.path.join(self.tree.root, ".pio", "build", environment),
                environment,
                os.path.join(TOOLS, "pio_embed_description.py"),
            ],
            capture_output=True,
            text=True,
            check=False,
            env=environ,
        )

    def rendered(self, embedding, environment: str = "board") -> str:
        return os.path.join(
            self.tree.root, ".pio", "build", environment, "generated", embedding.generated_name
        )

    def test_every_embedding_is_rendered(self):
        self.declare()
        result = self.embed()
        self.assertEqual(0, result.returncode, result.stderr)
        for embedding, content, named in (
            (embedded_description.DESCRIPTION, DESCRIPTION, "params/thermoblock"),
            (embedded_description.LIMITS, LIMITS, "params/thermoblock"),
            (embedded_description.TOLERANCE, TOLERANCE, "params/tolerance"),
            (embedded_description.PUMP_TRIM, PUMP_TRIM, "params/pump_trim"),
            (embedded_description.INDICATION, INDICATION, "params/indication"),
        ):
            with open(self.rendered(embedding), "r", encoding="utf-8") as handle:
                source, carried = embedded_description.decode(handle.read(), embedding)
            self.assertEqual(content.encode("utf-8"), carried)
            self.assertIn(named, source)

    def test_the_generated_directory_goes_on_the_include_path_once(self):
        """Twice would be the same answer on the path twice, and one of them
        could later be a different one."""
        self.declare()
        result = self.embed()
        self.assertEqual(0, result.returncode, result.stderr)
        prepends = [line for line in result.stdout.splitlines() if line.startswith("prepend ")]
        self.assertEqual(1, len(prepends), result.stdout)
        self.assertTrue(prepends[0].endswith("generated"), prepends[0])

    def test_a_build_declaring_a_description_and_no_limits_is_refused(self):
        """Half a declaration: the artefact would believe every reading."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("custom_embedded_limits", result.stderr)
        self.assertIn("believe every reading or believe none", result.stderr)
        self.assertFalse(os.path.exists(self.rendered(embedded_description.DESCRIPTION)))

    def test_a_build_declaring_limits_and_no_description_is_refused(self):
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_tolerance="params/tolerance.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("custom_embedded_description", result.stderr)

    def test_a_build_declaring_neither_is_refused(self):
        self.tree.declare(
            [("board", target_environment("thermoblock")), ("native_test", self.pinned)]
        )
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("declares neither", result.stderr)

    def test_a_build_declaring_the_machines_files_and_no_band_is_refused(self):
        """The artefact would come up with a control law holding its deliveries to
        nothing, which is one of the two omissions of the four that let the
        machine come up wrong rather than not at all."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_pump_trim="params/pump_trim.declaration",
                        custom_embedded_indication="params/indication.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("custom_embedded_tolerance", result.stderr)
        self.assertFalse(os.path.exists(self.rendered(embedded_description.DESCRIPTION)))

    def test_a_build_declaring_the_machines_files_and_the_band_and_no_pump_trim_is_refused(self):
        """The artefact would come up with no control path at all: control_init
        refuses a null trim on the same terms it refuses a null band, which is
        a louder failure than the other three omissions but the same one
        underneath."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_tolerance="params/tolerance.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("custom_embedded_pump_trim", result.stderr)
        self.assertFalse(os.path.exists(self.rendered(embedded_description.DESCRIPTION)))

    # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
    def test_a_build_declaring_everything_but_the_indication_table_is_refused(self):
        """The artefact would come up unable to show the operator its conditions."""
        self.tree.declare(
            [
                (
                    "board",
                    target_environment(
                        "thermoblock",
                        custom_embedded_description="params/thermoblock.params",
                        custom_embedded_limits="params/thermoblock.limits",
                        custom_embedded_tolerance="params/tolerance.declaration",
                        custom_embedded_pump_trim="params/pump_trim.declaration",
                    ),
                ),
                ("native_test", self.pinned),
            ]
        )
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("custom_embedded_indication", result.stderr)
        self.assertFalse(os.path.exists(self.rendered(embedded_description.DESCRIPTION)))

    def test_a_refused_indication_table_stops_the_build_printing_the_loaders_reason(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
        """The builder who edits the table builds or uploads; they do not run the
        host tests. So the build itself stops, before anything is rendered or
        compiled, saying what the loader the machine runs says."""
        self.tree.describe("indication-refused.declaration", INDICATION_REFUSED)
        self.declare({"custom_embedded_indication": "params/indication-refused.declaration"})
        result = self.embed()
        self.assertNotEqual(0, result.returncode)
        self.assertIn(INDICATION_REFUSAL, result.stderr)
        self.assertIn("indication-refused.declaration", result.stderr)
        self.assertIn("check_indication_table.py refuses", result.stderr)
        # Refused before rendering, and before the byte comparison could stop
        # it for that comparison's reason instead.
        self.assertFalse(os.path.exists(self.rendered(embedded_description.INDICATION)))
        self.assertNotIn("verification tier", result.stderr)

    def test_an_admitted_indication_table_is_built(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        """The other side of the refusal: the check is not one that stops every
        build."""
        self.declare()
        result = self.embed()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(os.path.exists(self.rendered(embedded_description.INDICATION)))

    def test_a_missing_host_compiler_refuses_the_build_naming_it(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        """The table is never let through unread because the loader could not
        be compiled to read it."""
        self.declare()
        result = self.embed(compiler="no-such-host-compiler")
        self.assertEqual(2, result.returncode)
        self.assertIn("no host C compiler 'no-such-host-compiler'", result.stderr)
        self.assertIn("refused", result.stderr)
        self.assertFalse(os.path.exists(self.rendered(embedded_description.INDICATION)))

    def test_every_embedding_naming_a_content_check_names_one_that_exists(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        """The indication table is the embedding whose content the build must
        refuse, so it names its check, and a check named is one that is there:
        a misspelt name would stop every build for the wrong reason."""
        self.assertEqual(
            "check_indication_table.py", embedded_description.INDICATION.content_check
        )
        for embedding in embedded_description.EMBEDDINGS:
            if embedding.content_check:
                self.assertTrue(
                    os.path.isfile(os.path.join(TOOLS, embedding.content_check)),
                    embedding.content_check,
                )

    def test_a_declared_limits_file_that_is_not_there_is_refused(self):
        self.declare({"custom_embedded_limits": "params/nowhere.limits"})
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("no limits declaration at", result.stderr)

    def test_a_declared_tolerance_file_that_is_not_there_is_refused(self):
        self.declare({"custom_embedded_tolerance": "params/nowhere.declaration"})
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("no tolerance declaration at", result.stderr)

    def test_a_declared_pump_trim_file_that_is_not_there_is_refused(self):
        self.declare({"custom_embedded_pump_trim": "params/nowhere.declaration"})
        result = self.embed()
        self.assertEqual(2, result.returncode)
        self.assertIn("no pump trim declaration at", result.stderr)

    def test_an_unchanged_declaration_is_not_rewritten(self):
        """Restamping the rendered file would rebuild the translation unit that
        includes it on every build."""
        self.declare()
        self.assertEqual(0, self.embed().returncode)
        stamps = {
            embedding.generated_name: os.stat(self.rendered(embedding)).st_mtime_ns
            for embedding in embedded_description.EMBEDDINGS
        }
        self.assertEqual(0, self.embed().returncode)
        for embedding in embedded_description.EMBEDDINGS:
            self.assertEqual(
                stamps[embedding.generated_name],
                os.stat(self.rendered(embedding)).st_mtime_ns,
            )

    def test_what_was_rendered_is_compared_before_anything_is_compiled(self):
        """The renderer is not on its own an argument that the bytes are right."""
        self.tree.describe("thermoblock-variant.limits", LIMITS_VARIANT)
        self.declare({"custom_embedded_limits": "params/thermoblock-variant.limits"})
        result = self.embed()
        self.assertEqual(1, result.returncode)
        self.assertIn("thermoblock-variant.limits", result.stderr)


# --- check_indication_table -------------------------------------------------


class TheIndicationTableIsReadByTheLoaderTheMachineRuns(unittest.TestCase):
    """The build's check of the indication table, driven directly."""

    def setUp(self):
        import tempfile

        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)

    def table(self, text: str) -> str:
        path = os.path.join(self.scratch.name, "table.declaration")
        write(path, text)
        return path

    def run_check(self, *arguments: str, compiler: str | None = None):
        environ = dict(os.environ)
        if compiler is not None:
            environ["CC"] = compiler
        return subprocess.run(
            [sys.executable, os.path.join(TOOLS, "check_indication_table.py"), *arguments],
            capture_output=True,
            text=True,
            check=False,
            env=environ,
        )

    def test_an_admitted_table_passes(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        result = self.run_check("--table", self.table(INDICATION))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("admitted", result.stdout)

    def test_a_refused_table_fails_printing_the_loaders_reason(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
        result = self.run_check("--file", self.table(INDICATION_REFUSED))
        self.assertEqual(1, result.returncode)
        self.assertIn("indication table refused: " + INDICATION_REFUSAL, result.stderr)

    def test_a_table_two_sounds_of_which_are_heard_alike_fails_naming_the_pair(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        """Two beeps with no gap played once are one tone twice as long."""
        alike = INDICATION.replace(
            "sound.ready.on = 100 ms", "sound.ready.on = 200 ms"
        ).replace(
            "sound.finished.off = 100 ms", "sound.finished.off = 0 ms"
        )
        result = self.run_check("--table", self.table(alike))
        self.assertEqual(1, result.returncode)
        self.assertIn("two sounds are heard alike: ready, finished", result.stderr)

    def test_a_missing_host_compiler_fails_naming_it_rather_than_passing(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        result = self.run_check(
            "--table", self.table(INDICATION), compiler="no-such-host-compiler"
        )
        self.assertEqual(2, result.returncode)
        self.assertIn("no host C compiler 'no-such-host-compiler'", result.stderr)

    def test_a_table_that_is_not_there_fails_naming_it(self):
        # SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
        missing = os.path.join(self.scratch.name, "nowhere.declaration")
        result = self.run_check("--table", missing)
        self.assertEqual(2, result.returncode)
        self.assertIn("no indication table at", result.stderr)
        self.assertIn("nowhere.declaration", result.stderr)


# --- the form the description travels in ------------------------------------


class TheEmbeddedFormSurvivesBeingReadBack(unittest.TestCase):
    """SOL-ONBOARD-PLANT-MODEL-IDENTITY.C3: the bytes rendered into the artefact are the description's own, whatever they are.

    Rendering and reading are two halves of one format, so they are driven
    together, and every file the format carries is driven through both halves.
    """

    def test_every_byte_value_round_trips(self):
        data = bytes(range(256))
        source, carried = embedded_description.decode(
            embedded_description.render("params/x.params", data)
        )
        self.assertEqual("params/x.params", source)
        self.assertEqual(data, carried)

    def test_every_embedding_round_trips_under_its_own_symbol(self):
        """Several embeddings, one format. A second symbol reading back through
        the first would decode whichever file happened to be looked at."""
        data = bytes(range(256))
        for embedding in embedded_description.EMBEDDINGS:
            rendered = embedded_description.render("params/x", data, embedding)
            self.assertIn(f"const char {embedding.symbol}[]", rendered)
            source, carried = embedded_description.decode(rendered, embedding)
            self.assertEqual("params/x", source)
            self.assertEqual(data, carried)

    def test_one_embedding_is_not_read_back_as_another(self):
        """Reading one file through another's symbol would find no definition,
        which is the refusal that keeps them from being swapped. Every pair is
        driven, because a symbol that happened to be a prefix of another would be
        found by the reader looking for the shorter one and nothing else would
        say so."""
        for rendered_as in embedded_description.EMBEDDINGS:
            rendered = embedded_description.render("params/x", b"data", rendered_as)
            for read_as in embedded_description.EMBEDDINGS:
                if read_as is rendered_as:
                    continue
                with self.assertRaises(embedded_description.MalformedEmbedding) as raised:
                    embedded_description.decode(rendered, read_as)
                self.assertIn(read_as.symbol, str(raised.exception))

    def test_an_empty_description_is_refused_rather_than_rendered(self):
        """An empty initialiser is not C every compiler accepts, and an empty
        description is not a smaller description of the machine."""
        with self.assertRaises(embedded_description.MalformedEmbedding):
            embedded_description.render("params/x.params", b"")

    def test_the_bytes_are_an_initialiser_rather_than_a_string_literal(self):
        """A literal would put the description under C11's 4095-character limit."""
        rendered = embedded_description.render("params/x.params", b"# a description\n")
        definition = rendered[rendered.index(f"const char {embedded_description.DESCRIPTION.symbol}") :]
        self.assertNotIn('"', definition)
        self.assertIn("(char)0x23u", definition)

    def test_no_line_is_long_enough_to_trouble_a_compiler(self):
        rendered = embedded_description.render("params/x.params", bytes(4096))
        self.assertLess(max(len(line) for line in rendered.splitlines()), 4095)

    def test_a_file_recording_no_source_is_refused(self):
        rendered = embedded_description.render("params/x.params", b"data")
        without = rendered.replace(embedded_description.SOURCE_MARKER, "made-from:")
        with self.assertRaises(embedded_description.MalformedEmbedding):
            embedded_description.decode(without)

    def test_a_file_defining_nothing_is_refused(self):
        with self.assertRaises(embedded_description.MalformedEmbedding):
            embedded_description.decode(f"/* {embedded_description.SOURCE_MARKER} params/x */\n")

    def test_a_definition_that_is_not_terminated_is_refused(self):
        rendered = embedded_description.render("params/x.params", b"data")
        with self.assertRaises(embedded_description.MalformedEmbedding):
            embedded_description.decode(rendered.replace("};", ""))

    def test_something_other_than_bytes_in_the_definition_is_refused(self):
        """A name in the initialiser would carry a value this cannot read."""
        rendered = embedded_description.render("params/x.params", b"data")
        tampered = rendered.replace("(char)0x64u,", "(char)0x64u, SOME_MACRO,")
        with self.assertRaises(embedded_description.MalformedEmbedding) as raised:
            embedded_description.decode(tampered)
        self.assertIn("SOME_MACRO", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
