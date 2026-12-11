"""Run the source-level seam checks as part of every build, in every environment.

Making these build steps rather than review steps is what turns the seams'
properties from things someone has to remember to look for into things the
toolchain asserts. They run before anything is compiled, so a violation stops
the build rather than being reported after an artefact exists.

Each is the standalone script the task runner invokes, so there is one
implementation of each check rather than two. The checks that need a linked
executable or a second environment cannot run here and belong to the gate.

Paths are resolved from PROJECT_DIR rather than the working directory, which is
not guaranteed.
"""

import os
import subprocess
import sys

Import("env")  # noqa: F821 -- injected by SCons

project_dir = env.subst("$PROJECT_DIR")  # noqa: F821
tools_dir = os.path.join(project_dir, "tools")
include_dir = os.path.join(project_dir, "include")
source_dir = os.path.join(project_dir, "src")
plant_root = os.path.join(source_dir, "plant")

# The filter this environment actually resolved to, rather than what the build
# file appears to say: interpolation and `extends` are what decide which
# directories are compiled, so the check has to see the result of both.
source_filter = env.subst("$SRC_FILTER")  # noqa: F821
environment_name = env.subst("$PIOENV")  # noqa: F821
if not source_filter.strip():
    # An unreadable filter must not read as "this environment compiles no plant
    # source". The selection check refuses an empty one for the same reason,
    # and this stops the build before it gets there.
    sys.stderr.write(
        f"pio_seam_checks: no source filter resolved for '{environment_name}', so which "
        "plant structure it selects cannot be established\n"
    )
    env.Exit(2)  # noqa: F821

CHECKS = (
    # The control logic and the estimator it drives from reach hardware only
    # through the hardware seam. The estimator is named alongside the control
    # logic because it reads the seam directly rather than through it, so a
    # vendor header included there would go unreported by a check scoped to the
    # control sources alone. Its header is named too: it cannot be inspected by
    # check_header_neutral, which requires a header to compile against nothing,
    # and this one names the plant seam's neutral types by design.
    [
        os.path.join(tools_dir, "check_encapsulation.py"),
        os.path.join(source_dir, "control"),
        os.path.join(source_dir, "estimator"),
        os.path.join(include_dir, "estimator.h"),
    ],
    # The hardware seam itself names no vendor type and stands alone.
    [
        os.path.join(tools_dir, "check_header_neutral.py"),
        os.path.join(include_dir, "hw_interface.h"),
    ],
    # Wherever the control logic is compiled, the estimator it drives from is
    # compiled beside it. Which environments those are is discovered, so one
    # added later is covered without a line here naming it.
    [
        os.path.join(tools_dir, "check_estimator_compiled.py"),
        "--project",
        project_dir,
    ],
    # The plant seam names no structure and compiles against every one of them.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "plant_model.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
    ],
    # And neither does the estimator seam, which is what lets a control law
    # include it without taking on the equations behind whichever structure the
    # build selected.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "estimator.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
    ],
    # And so does the vocabulary it is expressed in. Inspecting only the header
    # that declares the operations would let this one clear itself of anything
    # it did, since the neutral vocabulary is read out of both.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "plant_types.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--vocabulary-only",
    ],
    # And so does the vocabulary the machine's actuation channels are drawn
    # from. Both seams include it, so a structure name reaching it would reach
    # every consumer of either seam rather than of one.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "machine_actuation.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--vocabulary-only",
    ],
    # Every structure in the tree states which of those channels it answers,
    # over the whole tree for the same reason the support status is: a structure
    # nobody compiles is exactly the one that would sit there unanswered.
    [
        os.path.join(tools_dir, "check_actuation_declaration.py"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
    ],
    # Nothing outside the structures reaches a structure's own symbols. The
    # tests are inspected alongside the sources: a test that reaches around the
    # seam is a test that would not survive a second structure either.
    [
        os.path.join(tools_dir, "check_plant_encapsulation.py"),
        source_dir,
        os.path.join(project_dir, "test"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
    ],
    # And so does the vocabulary the support status is drawn from. Every
    # structure header includes it, so a structure name reaching it would reach
    # every consumer of the seam, and the claim that it names none is the
    # toolchain's to establish rather than a reader's to take on trust.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "plant_support.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--vocabulary-only",
    ],
    # Every structure in the tree says whether hardware has verified it, and
    # the documentation says the same thing its sources do. Over the whole
    # tree rather than the selected structure: one nobody compiles is exactly
    # the one that would otherwise sit there unanswered.
    [
        os.path.join(tools_dir, "check_support_status.py"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--documentation",
        os.path.join(project_dir, "README.md"),
    ],
    # And so does the vocabulary a structure says whether its equations describe
    # a machine from. Every structure header includes it, on the same terms as
    # the support vocabulary above.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "plant_machine_claim.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--vocabulary-only",
    ],
    # Every structure in the tree says whether its equations describe a machine.
    # Inside the build rather than in the check task alone, and for a reason the
    # support status does not have: what this claim decides is which structures
    # the mutation sweep draws mutants from, so a structure that reached a
    # compiler without one would be a structure whose arithmetic is swept or not
    # according to nothing the tree states.
    [
        os.path.join(tools_dir, "check_machine_claim.py"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
    ],
    # And so does the vocabulary a value's origin is recorded in. The loader
    # every structure's descriptions are read through includes it, so a
    # structure name reaching it would reach all of them at once.
    [
        os.path.join(tools_dir, "check_plant_header.py"),
        os.path.join(include_dir, "plant_origin.h"),
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--vocabulary-only",
    ],
    # Every value in a description that claims a machine accounts for itself,
    # and the statement of what those values represent still names all of them.
    # Over every description in the tree rather than the one this environment
    # runs against: a description nothing runs is exactly the one whose
    # provenance would rot unnoticed.
    [
        os.path.join(tools_dir, "check_parameter_origins.py"),
        "--project",
        project_dir,
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
        "--params-dir",
        os.path.join(project_dir, "params"),
    ],
    # A build that compiles the plant model names exactly one structure.
    [
        os.path.join(tools_dir, "check_structure_selection.py"),
        "--filter",
        source_filter,
        "--plant-root",
        plant_root,
        "--env",
        environment_name,
    ],
    # And a build for a machine compiles the model under the settings it applies
    # to the control logic already there, rather than through a relaxation of
    # them. Inside the build because the artefact it would produce is the one
    # that gets energised, and outside a build nobody would be reading the
    # settings at all.
    [
        os.path.join(tools_dir, "check_machine_build_settings.py"),
        "--project",
        project_dir,
        "--plant-root",
        plant_root,
    ],
    # And a build for a machine names one whose equations describe a machine.
    # Counting reaches only half of it: the fixture structure would satisfy a
    # count of one while leaving the machine running equations that say they
    # describe nothing. Over every environment that builds for a machine rather
    # than the one being built, because a target nobody has built yet is exactly
    # the one that would sit there carrying the wrong equations unnoticed.
    [
        os.path.join(tools_dir, "check_machine_structure_selected.py"),
        "--project",
        project_dir,
        "--plant-root",
        plant_root,
        "--include-dir",
        include_dir,
    ],
)

for check in CHECKS:
    result = subprocess.run([sys.executable] + check, check=False)
    if result.returncode != 0:
        env.Exit(result.returncode)  # noqa: F821

# The one figure the control logic takes from a declaration rather than from the
# source is the load-draw trip, written as a header into the build directory for
# the same reason the embedded files are: it is derived, and never checked in.
# The script that writes it refuses a declaration the build must not carry. It
# is done here because every environment runs this script.
generated_directory = os.path.join(env.subst("$BUILD_DIR"), "generated")  # noqa: F821
result = subprocess.run(
    [
        sys.executable,
        os.path.join(tools_dir, "check_load_draw_declaration.py"),
        "--include-dir",
        include_dir,
        "--declaration",
        os.path.join(project_dir, "params", "load_draw.declaration"),
        "--header",
        os.path.join(generated_directory, "load_draw_trip.h"),
    ],
    check=False,
)
if result.returncode != 0:
    env.Exit(result.returncode)  # noqa: F821
env.Prepend(CPPPATH=[generated_directory])  # noqa: F821
