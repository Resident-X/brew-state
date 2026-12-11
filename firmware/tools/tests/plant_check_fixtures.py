"""Support for the plant checks' tests: synthetic project trees the checks are run against,
and the runner that invokes a check script as a subprocess. Shared by the tests of every
check that is held to a synthetic tree."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

NEUTRAL_TYPES = """
#ifndef PLANT_TYPES_H
#define PLANT_TYPES_H
#include <stdbool.h>
#include <stddef.h>
typedef struct {
    const char *name;
    double minimum;
    double maximum;
    size_t offset;
} plant_parameter_spec_t;
#endif
"""

NEUTRAL_ACTUATION = """
#ifndef MACHINE_ACTUATION_H
#define MACHINE_ACTUATION_H
#include <stdint.h>
typedef enum {
    ACTUATION_CHANNEL_HEATER = 0,
    ACTUATION_CHANNEL_PUMP,
    ACTUATION_CHANNEL_COUNT
} actuation_channel_t;
#define ACTUATION_FULL_SCALE 1000u
typedef uint32_t actuation_channel_set_t;
#define ACTUATION_CHANNEL_BIT(channel) ((actuation_channel_set_t)1u << (unsigned)(channel))
#endif
"""

NEUTRAL_MODEL = """
#ifndef PLANT_MODEL_H
#define PLANT_MODEL_H
#include "plant_types.h"
#include "plant_structure.h"
bool plant_model_init(plant_model_t *model, const plant_parameters_t *parameters);
bool plant_model_step(plant_model_t *model, double seconds);
#endif
"""


def write(path: str, content: str) -> None:
    """Write one synthetic file, creating nothing around it."""
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def structure_header(prefix: str) -> str:
    """A synthetic structure header owning names prefixed with `prefix`."""
    return f"""
#ifndef PLANT_STRUCTURE_H
#define PLANT_STRUCTURE_H
#include "plant_types.h"
#define PLANT_STRUCTURE_ACTUATION_CHANNELS ACTUATION_CHANNEL_BIT(ACTUATION_CHANNEL_HEATER)
typedef struct {{
    double {prefix}_coefficient;
}} plant_parameters_t;
typedef struct {{
    bool ready_flag;
    plant_parameters_t coefficients;
    double {prefix}_state;
}} plant_model_t;
const plant_parameter_spec_t *plant_structure_parameter_specs(size_t *count);
void {prefix}_advance(plant_model_t *model, double seconds);
#endif
"""


class SyntheticTree:
    """A temporary project with an include directory and two structures."""

    def __init__(self, structures=("alpha", "beta")):
        self.root = tempfile.TemporaryDirectory()
        self.include = os.path.join(self.root.name, "include")
        self.plant = os.path.join(self.root.name, "src", "plant")
        self.source = os.path.join(self.root.name, "src")
        os.makedirs(self.include)
        os.makedirs(self.plant)
        self._write(os.path.join(self.include, "machine_actuation.h"), NEUTRAL_ACTUATION)
        self._write(os.path.join(self.include, "plant_types.h"), NEUTRAL_TYPES)
        self._write(os.path.join(self.include, "plant_model.h"), NEUTRAL_MODEL)
        for name in structures:
            self.structure(name)

    @staticmethod
    def _write(path: str, content: str) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)

    def structure(self, name: str) -> str:
        """Add one more structure to the tree, as adding one to the real tree would."""
        directory = os.path.join(self.plant, name)
        os.makedirs(directory, exist_ok=True)
        self._write(os.path.join(directory, "plant_structure.h"), structure_header(name))
        return directory

    def suite(self, name: str) -> str:
        """Add one test suite, as a directory under the test root the way PlatformIO collects them."""
        directory = os.path.join(self.root.name, "test", name)
        os.makedirs(directory, exist_ok=True)
        self._write(os.path.join(directory, f"{name}.c"), "int main(void) { return 0; }\n")
        return directory

    def consumer(self, name: str, content: str) -> str:
        directory = os.path.join(self.source, "app")
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, name)
        self._write(path, content)
        return path

    def declare(self, environments) -> str:
        """Write the build file declaring the given environments, and only those.

        The gates read this rather than being told what to cover, so a test
        showing a subject is covered without being named puts it here and
        changes no invocation.
        """
        return declare_environments(self.root.name, environments)

    def build_directory(self, environment: str) -> str:
        directory = os.path.join(self.root.name, ".pio", "build", environment)
        os.makedirs(directory, exist_ok=True)
        return directory

    def artefact(self, environment: str) -> str:
        return os.path.join(self.build_directory(environment), "program")

    def cleanup(self) -> None:
        self.root.cleanup()


def host_environment(structure: str | None = None, *, entry_point: bool = True, **options):
    """One host environment's options, as the build file would declare them."""
    terms = ["+<control/>"]
    if structure is not None:
        terms.append(f"+<plant/{structure}/>")
    if entry_point:
        terms.append("+<app/native/>")
    declared = {"platform": "native", "build_src_filter": " ".join(terms)}
    declared.update(options)
    return declared


def declare_environments(project: str, environments) -> str:
    """Write a build file declaring `[(name, options), ...]` and nothing else."""
    lines: list[str] = []
    for name, options in environments:
        lines.append(f"[env:{name}]")
        lines.extend(f"{option} = {value}" for option, value in options.items())
        lines.append("")
    path = os.path.join(project, "platformio.ini")
    write(path, "\n".join(lines))
    return path


def run_check(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, os.path.join(TOOLS, script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


ORIGIN_VOCABULARY = """
#ifndef PLANT_ORIGIN_H
#define PLANT_ORIGIN_H
typedef enum {
    PLANT_ORIGIN_DOCUMENT = 0,
    PLANT_ORIGIN_ESTIMATED,
    PLANT_ORIGIN_MEASURED,
    PLANT_ORIGIN_KIND_COUNT
} plant_origin_kind_t;
#define PLANT_ORIGIN_DOCUMENT_WORD "document"
#define PLANT_ORIGIN_ESTIMATED_WORD "estimated"
#define PLANT_ORIGIN_MEASURED_WORD "measured"
#define PLANT_ORIGIN_MARKER '@'
#define PLANT_ORIGIN_NO_MACHINE_DECLARATION "describes-no-machine"
#endif
"""


MACHINE_CLAIM_VOCABULARY = """
#ifndef PLANT_MACHINE_CLAIM_H
#define PLANT_MACHINE_CLAIM_H
typedef enum {
    PLANT_DESCRIBES_NO_MACHINE = 0,
    PLANT_DESCRIBES_A_MACHINE
} plant_machine_claim_t;
#endif
"""


class ClaimTree:
    """A temporary tree of structures and the vocabulary their claims are drawn from."""

    def __init__(self, structures: tuple[str, ...] = ("alpha", "beta")):
        self.root = tempfile.TemporaryDirectory()
        self.include = os.path.join(self.root.name, "include")
        self.plant = os.path.join(self.root.name, "src", "plant")
        os.makedirs(self.include)
        os.makedirs(self.plant)
        write(os.path.join(self.include, "machine_actuation.h"), NEUTRAL_ACTUATION)
        write(os.path.join(self.include, "plant_types.h"), NEUTRAL_TYPES)
        write(os.path.join(self.include, "plant_model.h"), NEUTRAL_MODEL)
        write(os.path.join(self.include, "plant_machine_claim.h"), MACHINE_CLAIM_VOCABULARY)
        for name in structures:
            self.structure(name, "PLANT_DESCRIBES_A_MACHINE")

    def structure(self, name: str, claim: str | None, *, raw: str | None = None) -> str:
        """Write one structure, optionally claiming what its equations are about.

        `raw` replaces the declaration outright, so a claim the preprocessor
        never sees or one hidden in a comment can be written as a reader would
        find it rather than described.
        """
        directory = os.path.join(self.plant, name)
        os.makedirs(directory, exist_ok=True)
        declarations = raw if raw is not None else ""
        if claim is not None:
            declarations += f"#define PLANT_STRUCTURE_MACHINE_CLAIM {claim}\n"
        path = os.path.join(directory, "plant_structure.h")
        write(
            path,
            structure_header(name).replace(
                '#include "plant_types.h"\n',
                f'#include "plant_machine_claim.h"\n#include "plant_types.h"\n{declarations}',
            ),
        )
        return path

    def vocabulary(self, content: str) -> None:
        """Replace the shared vocabulary, so a tree without a usable one can be driven."""
        write(os.path.join(self.include, "plant_machine_claim.h"), content)

    def cleanup(self) -> None:
        self.root.cleanup()
