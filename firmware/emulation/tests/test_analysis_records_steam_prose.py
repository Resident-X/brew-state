"""What any tracked file says about the thermoblock's steam side is stated
against the flash-generator plant and control, not the retired model.

Nothing here runs an analysis. It reads the committed text, so it costs nothing
and can be run on its own.
"""

import os
import re
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
REPOSITORY_DIR = os.path.abspath(os.path.join(FIRMWARE_DIR, ".."))

# Wordings by which the retired steam model explained itself: a pressure that
# was an affine function of casting temperature, so that a standing pressure
# deficit was answered by a block that climbed, and a saturation slope local to
# the boiling point that gave a fraction of the true pressure at the top. With
# them, wordings that misstate what the heater holds under a draw, what the
# steam control is built from, or what the block does under a long draw.
RETIRED = (
    # A heater current short of its command is a deficit too, and not this one.
    r"deficit(?! is the same [\d.]+ A\b)",
    r"saturation slope",
    r"(a )?(quarter|fraction) of the true pressure",
    r"climbs? for as long as",
    r"affine",
    r"(?<!trapped )pressure follows the (block|casting)('s)? temperature",
    r"bar per kelvin",
    r"follows the dryness",
    r"holds the steam dry",
    r"pressure a draw costs",
    r"draw is taking pressure out",
    r"loses in pressure",
    r"pressure fall for steam",
    r"insensitive to it across the range",
    r"behind the no-draw conduction constant alone",
    r"about what the (steam )?element can boil",
    r"steam loop controls pressure",
    r"no description of a casting",
    r"casting keeps rising",
    r"margin the first steam is made",
    r"margin-building",
    r"drives from no model",
    r"costs the path in pressure",
    r"gains pressure under a draw",
    r"told is leaving as steam",
    r"path that sags",
    r"steam (control|loop) reads no description",
    r"built from no description",
    r"heater holds (a |the )?(declared )?superheat",
    r"outlet superheat while a draw is fed",
    r"heater answers superheat and nothing else",
    r"nothing the heater does reaches the feed",
    r"steam is still made dry",
    r"heater is what sets dryness",
    r"holds dryness",
    r"outlet has gone wet",
    r"loop steps no model",
    r"it steps none",
    r"approaches its setpoint from above",
    r"superheat loop",
    # The ceiling caps the reported figure and nothing holds anything to it, and
    # a course states what the wand asks for rather than what leaves.
    r"holds? (the )?trapped pressure (to|at|under|below)",
    r"(how fast|the rate) steam is leaving the machine",
    r"wand (is|can be) passing",
    r"wand passing nothing",
    r"held an order hotter",
    # The shut block's pressure is the casting's saturation, read off the run;
    # the open wand asks for a rate and the feed decides what is made; and the
    # count of unweighed coefficients is the run's, not a fixed two.
    r"reaches a bar and a half",
    r"wand opened at \S+ millilitres a second",
    r"Two of them are the coefficients the dominance",
    r"does not carry to the machine's delivered state",
)

# What is searched, by rule: every tracked file under these roots whose name
# ends in one of these suffixes -- the text kinds this repository holds prose
# in. Under hardware/ the notes are searched and the board tooling's code is
# not. Files of any other kind (images, board designs, binary records) are not
# read.
ROOTS = ("firmware", "docs", "hardware", "twin", "README.md", "Taskfile.yml", "taskfiles")
SUFFIXES = (".md", ".py", ".c", ".h", ".params", ".declaration", ".limits",
            ".tmpl", ".yml", ".yaml", ".csv", ".js", ".mjs", ".json", ".txt")

# What the rule leaves out, as path prefixes, each with its reason. The graph
# (specs/) and thoughts/ (marked historical) lie outside ROOTS.
EXCLUDED = (
    ("firmware/params/boiler", "boiler structure keeps its own steam model"),
    ("firmware/src/plant/boiler/", "boiler structure keeps its own steam model"),
    ("firmware/test/test_plant_boiler/", "boiler structure keeps its own steam model"),
    ("firmware/tools/check_steam_declaration_origins.py",
     "lists the retired wordings in order to refuse them"),
    ("firmware/tools/tests/test_steam_declaration_origins.py",
     "feeds the retired wordings to that refusal"),
    ("docs/sunbeam-em7000/controller-design/controller-io.md",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/component-specification.md",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/controller-io-bom.csv",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/control-board-electrical-requirements.csv",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/system-design.md",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/decisions.md",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/open-items.md",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/pcb-plan.md",
     "its folder README marks it history of the module design"),
    ("docs/sunbeam-em7000/controller-design/_carry-forward/",
     "its folder README marks it a change record"),
    ("firmware/emulation/tests/test_analysis_records_steam_prose.py",
     "this file spells out the retired wordings"),
)

# Exact sentences that name a retired relation to say it is gone, or quote the
# criterion that said so. Only these words are set aside, not their files.
ALLOWED = (
    "SOL-PLANT-STEAM-DRAW-ENERGY.C4: ...the affine relation",
    "the old affine slope",
    "The affine relation, the integrated pressure-deficit state and the "
    "pressure-fall coefficient that fed it are removed",
)

# Directories a filesystem walk meets that git does not track.
UNTRACKED_DIRECTORIES = {".git", ".pio", "__pycache__", "node_modules", "build", "out"}


UNIT_READS = {
    "paths": [
        "README.md",
        "Taskfile.yml",
        "docs/",
        "firmware/",
        "hardware/**/*.md",
        "taskfiles/",
        "twin/",
    ],
    "tools": [
        "python",
        "git",
    ],
}


def _listed():
    try:
        listing = subprocess.run(
            ["git", "ls-files", "-z", "--", *ROOTS], cwd=REPOSITORY_DIR,
            capture_output=True, check=True, text=True).stdout
        names = [name for name in listing.split("\0") if name]
        if names:
            return names
    except (OSError, subprocess.CalledProcessError):
        pass
    names = [name for name in ROOTS
             if os.path.isfile(os.path.join(REPOSITORY_DIR, name))]
    for root in ROOTS:
        for folder, folders, files in os.walk(os.path.join(REPOSITORY_DIR, root)):
            folders[:] = [f for f in folders if f not in UNTRACKED_DIRECTORIES]
            names += [os.path.relpath(os.path.join(folder, f), REPOSITORY_DIR)
                      .replace(os.sep, "/") for f in files]
    return names


def _documents():
    prefixes = tuple(prefix for prefix, _ in EXCLUDED)
    return [os.path.join(REPOSITORY_DIR, name) for name in sorted(_listed())
            if name.endswith(SUFFIXES) and not name.startswith(prefixes)
            and (not name.startswith("hardware/") or name.endswith(".md"))]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _flat(path):
    """A document as running text. A generator writes its prose as adjacent
    string literals, and comments carry a leading marker on every line, so the
    literals are joined, the markers dropped and the line breaks collapsed before
    a wording is looked for."""
    text = re.sub(r'"\s*\n\s*"', "", _read(path))
    text = re.sub(r"^\s*(#:?|//[/!]?|/\*|\*)\s?", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text)


class NoRecordOrGeneratorExplainsTheSteamHorizonByTheRetiredModel(unittest.TestCase):

    # SOL-PLANT-STEAM-FLASH-GENERATOR-DESCRIBED.C3: Every statement about how
    # the thermoblock structure's steam side behaves, made by any tracked file
    # outside the requirement graph, is true of the flash-generator plant and
    # control as built [...] This covers what the steam control reads from the
    # description it is given; none states the retired affine slope, a pressure
    # deficit that climbs the block, a draw that costs the steam path pressure,
    # or a steam control that reads no description.
    # SOL-PLANT-STEAM-FLASH-GENERATOR-DESCRIBED.C1: The description no longer
    # states the affine pressure relation or the pressure-deficit state for this
    # structure.
    def test_no_record_or_generator_states_the_retired_slope_or_a_climbing_deficit(self):
        documents = _documents()
        names = {os.path.relpath(path, REPOSITORY_DIR).replace(os.sep, "/")
                 for path in documents}
        # A rule that silently stopped reaching a tree would pass on nothing.
        for member in ("firmware/params/thermoblock.md",
                       "firmware/test/test_plant/test_plant.c",
                       "firmware/test/test_steam_control/test_steam_control.c",
                       "docs/parameter-stability.md",
                       "docs/sunbeam-em7000/templates/controller-io.md.tmpl",
                       "firmware/README.md", "README.md"):
            self.assertIn(member, names)
        for path in documents:
            text = _flat(path)
            for sentence in ALLOWED:
                text = text.replace(sentence, "")
            for pattern in RETIRED:
                with self.subTest(document=os.path.relpath(path, REPOSITORY_DIR),
                                  retired=pattern):
                    found = re.search(pattern, text, re.IGNORECASE)
                    self.assertIsNone(
                        found,
                        "%s still explains itself by the retired steam model: %r"
                        % (os.path.relpath(path, REPOSITORY_DIR),
                           found.group(0) if found else None))

    # SOL-PLANT-STEAM-FLASH-GENERATOR-DESCRIBED.C3: Every statement about how
    # the thermoblock structure's steam side behaves, made by any tracked file
    # outside the requirement graph, is true of the flash-generator plant and
    # control as built
    def test_the_steam_horizon_is_explained_by_the_flash_generator_control_law(self):
        documents = (
            ("the generator", os.path.join(FIRMWARE_DIR, "emulation", "tools",
                                           "run_parameter_stability.py")),
            ("the record", os.path.join(REPOSITORY_DIR, "docs", "parameter-stability.md")),
        )
        for name, path in documents:
            flat = _flat(path)
            for clause in ("the feed holds the pressure",
                           "heater holds the casting at the ready target",
                           "superheat setpoint as a floor"):
                with self.subTest(document=name, clause=clause):
                    self.assertIn(clause, flat)


if __name__ == "__main__":
    unittest.main()
