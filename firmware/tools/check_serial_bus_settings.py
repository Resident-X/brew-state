#!/usr/bin/env python3
"""Hold what the serial port check judges with to what can be checked without the
target's binary: the published edge figures it quotes for a speed setting, each
citing its table, row and load; the crystal frequency it works the port's kernel
clock out from, which is the one the target build declares; and the pins it reads
the port and its chip selects on, which are the ones the main board's pin
allocation record gives them.

Whether the artefact applies settings that pass is not read from its source
here. The emulation tier observes what it applies and judges that
(emulation/tools/serial_bus_settings.py).

Prints its findings and exits 1 when there are any; prints that there are none
and exits 0 otherwise.
"""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
REPOSITORY = os.path.dirname(PROJECT)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PROJECT, "emulation", "tools"))

import check_converter_settings  # noqa: E402
import serial_bus_settings as judged  # noqa: E402

BUILD = check_converter_settings.BUILD
PIN_RECORD = os.path.join(
    REPOSITORY, "hardware", "sunbeam-em7000", "main-board", "pin-allocation.yaml")

#: The output speed settings the part offers, by the value of a pin's two bits.
SPEED_SETTINGS = (0, 1, 2, 3)

#: The pin allocation record's channel for each pin the check reads.
RECORD_CHANNELS = {
    "spi3_sck": judged.JUDGED_PINS["SCK"],
    "spi3_mosi": judged.JUDGED_PINS["MOSI"],
    "spi3_miso": judged.UNJUDGED_PINS["MISO"],
    "pt1_cs": judged.CHIP_SELECTS["PT1_CS"],
    "pt2_cs": judged.CHIP_SELECTS["PT2_CS"],
    "amc_cs": judged.CHIP_SELECTS["AMC_CS"],
}

#: What every figure's row states: the load, the supply range and the limit read.
ROW_STATES = ("C=10 pF", "2.7 V<=VDD<=3.6 V", "Max", "tr/tf")


def figure_findings(figures, datasheet, tables, title):
    """Every way the figures table fails to cover each speed setting with a cited
    figure, or orders its figures against the settings' speeds."""
    found = []
    if "DS12110 Rev 11" not in datasheet:
        found.append("figures: the datasheet cited is %r, not DS12110 Rev 11" % datasheet)
    for table in ("Table 53", "Table 150"):
        if not any(cited.startswith(table + " ") for cited in tables):
            found.append("figures: %s is not cited" % table)
    if title != "Output timing characteristics (HSLV OFF)":
        found.append("figures: the table cited is %r, not the one for the option off" % title)
    for setting in SPEED_SETTINGS:
        figure = figures.get(setting)
        if figure is None:
            found.append("figures: speed setting %d has no figure" % setting)
            continue
        edge = figure.get("max_edge_ns")
        if not isinstance(edge, (int, float)) or isinstance(edge, bool) or edge <= 0:
            found.append("figures: speed setting %d's figure %r is no edge time" % (setting, edge))
        row = figure.get("row", "")
        if not row.startswith("speed %s," % format(setting, "02b")):
            found.append("figures: speed setting %d's row does not name its speed bits" % setting)
        for stated in ROW_STATES:
            if stated not in row:
                found.append("figures: speed setting %d's row does not state %s" % (setting, stated))
    unknown = sorted(set(figures) - set(SPEED_SETTINGS))
    if unknown:
        found.append("figures: settings %s are not ones the part offers" % unknown)
    edges = [figures[s].get("max_edge_ns") for s in SPEED_SETTINGS if s in figures]
    if all(isinstance(e, (int, float)) for e in edges) and edges != sorted(edges, reverse=True):
        found.append("figures: a faster speed setting is given a slower edge")
    return found


def crystal_findings(build_path=BUILD):
    """A finding when the target build does not declare exactly one crystal
    frequency. The port check reads its crystal from that one declaration and from
    nowhere else, so there is no second figure to compare it with; the firmware
    holds its port clock and division to the same declaration at compile time."""
    declared = check_converter_settings.build_crystal_hz(build_path)
    if len(declared) != 1:
        return ["crystal: the target build declares %s crystal frequencies, not one"
                % (" and ".join(map(str, declared)) or "no")]
    return []


def _record_pins(record_path):
    import yaml

    with open(record_path, encoding="utf-8") as handle:
        record = yaml.safe_load(handle)
    pins = {}
    for entry in record.get("channels", []) or []:
        if isinstance(entry, dict) and "controller_pin" in entry:
            pins[entry.get("channel")] = entry["controller_pin"]
    return pins


def pin_findings(record_path=PIN_RECORD, channels=None):
    channels = RECORD_CHANNELS if channels is None else channels
    recorded = _record_pins(record_path)
    found = []
    for channel, (port, number) in sorted(channels.items()):
        read = "P%s%d" % (port, number)
        if channel not in recorded:
            found.append("pins: the pin allocation record has no %s, which the check reads on %s"
                         % (channel, read))
        elif not re.fullmatch(r"P[A-K](?:[0-9]|1[0-5])", str(recorded[channel])) \
                or recorded[channel] != read:
            found.append("pins: the check reads %s on %s, the pin allocation record gives %s"
                         % (channel, read, recorded[channel]))
    return found


def findings(build_path=BUILD, record_path=PIN_RECORD, figures=None):
    figures = judged.EDGE_FIGURES if figures is None else figures
    return (figure_findings(figures, judged.DATASHEET, judged.TABLES, judged.TABLE_TITLE)
            + crystal_findings(build_path) + pin_findings(record_path))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", default=BUILD, help="the build configuration to read")
    parser.add_argument("--record", default=PIN_RECORD, help="the pin allocation record to read")
    arguments = parser.parse_args(argv)
    found = findings(arguments.build, arguments.record)
    if not found:
        print("serial port check inputs: no finding")
        return 0
    print("serial port check inputs: %d findings" % len(found))
    for finding in found:
        print(finding)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
