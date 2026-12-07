"""What the analysis records and their generators say about the steam side's
horizon is stated against the flash-generator relations, not the retired
affine pressure relation.

Nothing here runs an analysis. It reads the committed records and the
generators' text, so it costs nothing and can be run on its own.
"""

import glob
import os
import re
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
    r"deficit",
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
)

# The files that describe the thermoblock's steam side in prose, beside the
# records and their generators. The boiler's files keep a model of their own and
# are deliberately not among them.
DESCRIBING = (
    ("params", "thermoblock.md"),
    ("params", "thermoblock.params"),
    ("params", "steam_control.declaration"),
    ("src", "plant", "thermoblock", "plant_structure.c"),
    ("src", "plant", "thermoblock", "plant_structure.h"),
    ("include", "plant_budget.h"),
    ("include", "plant_model.h"),
    ("include", "plant_origin.h"),
    ("include", "plant_types.h"),
    ("include", "steam_control_declaration.h"),
    ("src", "control", "steam_control.c"),
    ("src", "control", "steam_control.h"),
    ("src", "app", "native", "main.c"),
    ("src", "app", "native", "steam_draw.c"),
    ("test", "test_steam_control", "test_steam_control.c"),
)


def _documents():
    records = [os.path.join(REPOSITORY_DIR, "docs", name) for name in (
        "protection-margin.md", "parameter-dominance.md", "parameter-stability.md",
        "parameter-identifiability.md", "casting-peak.md")]
    generators = sorted(glob.glob(
        os.path.join(FIRMWARE_DIR, "emulation", "tools", "run_*.py")))
    description = [os.path.join(FIRMWARE_DIR, *parts) for parts in DESCRIBING]
    return records + generators + description


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _flat(path):
    """A document as running text. A generator writes its prose as adjacent
    string literals, and comments carry a leading marker on every line, so the
    literals are joined, the markers dropped and the line breaks collapsed before
    a wording is looked for."""
    text = re.sub(r'"\s*\n\s*"', "", _read(path))
    text = re.sub(r"^\s*(#:?|/\*|\*)\s?", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text)


class NoRecordOrGeneratorExplainsTheSteamHorizonByTheRetiredModel(unittest.TestCase):

    # SOL-PLANT-STEAM-FLASH-GENERATOR-DESCRIBED.C3: Every result, horizon and
    # explanation a record or its generator states is reported against the
    # flash-generator relations, with none stating the retired affine slope or a
    # pressure deficit that climbs the block.
    # SOL-PLANT-STEAM-FLASH-GENERATOR-DESCRIBED.C1: The description no longer
    # states the affine pressure relation or the pressure-deficit state for this
    # structure.
    def test_no_record_or_generator_states_the_retired_slope_or_a_climbing_deficit(self):
        for path in _documents():
            text = _flat(path)
            self.assertTrue(text.strip(), "%s is empty" % path)
            for pattern in RETIRED:
                with self.subTest(document=os.path.relpath(path, REPOSITORY_DIR),
                                  retired=pattern):
                    found = re.search(pattern, text, re.IGNORECASE)
                    self.assertIsNone(
                        found,
                        "%s still explains itself by the retired steam model: %r"
                        % (os.path.relpath(path, REPOSITORY_DIR),
                           found.group(0) if found else None))

    # SOL-PLANT-STEAM-FLASH-GENERATOR-DESCRIBED.C3: the stability record's steam
    # horizon is explained by what holds pressure and block under a draw -- the
    # feed holding the pressure, and the heater holding the casting at the ready
    # target with the superheat setpoint as a floor -- in the generator and in
    # the record it writes alike.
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
