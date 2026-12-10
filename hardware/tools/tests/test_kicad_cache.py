"""The KiCad result cache, driven through board_check.run_kicad with a stand-in KiCad that records every run.

The stand-in is installed as KiCad is, a program with a template folder beside
it. It writes what the real one writes into the places the real one writes: a
report holding the rules' names and the folder it ran in, a netlist holding the
schematic's full path, a saved layout and a local settings file.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import board_check  # noqa: E402
import kicad_cache  # noqa: E402

FAKE = r'''#!@PYTHON@
import hashlib, json, os, re, signal, sys, time
args = sys.argv[1:]
if args == ["version"]:
    home = os.environ.get("KICAD_CONFIG_HOME")
    if home:
        os.makedirs(os.path.join(home, "10.0"), exist_ok=True)
    print("10.0.0")
    sys.exit(0)
with open(@LOG@, "a") as log:
    log.write(json.dumps(args) + "\n")
with open(@MODE@) as handle:
    mode = handle.read()
if mode == "sleep":
    time.sleep(30)
if mode == "kill":
    os.kill(os.getpid(), signal.SIGKILL)
out = args[args.index("-o") + 1]
target = os.path.abspath(args[args.index("-o") - 1])
rules = ""
for name in sorted(os.listdir(".")):
    if name.endswith(".kicad_dru"):
        with open(name) as handle:
            rules += handle.read()
if mode == "fail":
    sys.stdout.write("Loading " + target + "\n")
    sys.stderr.write("could not open " + target + " " + " ".join(re.findall(r"mark [0-9a-f]+", rules)) + " " + "x" * 400 + "\n")
    sys.exit(3)
if "--save-board" in args:
    with open(target, "a") as handle:
        handle.write("(saved)\n")
    with open(os.path.splitext(target)[0] + ".kicad_prl", "w") as handle:
        handle.write("settings\n")
with open(target, "rb") as handle:
    seen = hashlib.sha256(handle.read()).hexdigest()
if mode != "noreport":
    with open(out, "w") as handle:
        if "netlist" in args:
            handle.write('(export (source "%s") (real "%s"))' % (target, os.path.realpath(target)))
        else:
            json.dump({"at": os.getcwd(), "rules": re.findall(r"mark [0-9a-f]+", rules), "saw": seen,
                       "home": os.environ.get("KICAD_CONFIG_HOME")}, handle)
'''

DESIGN = {
    "d/b.kicad_pro": '{"project": 1}\n',
    "d/b.kicad_pcb": "(kicad_pcb)\n",
    "d/b.kicad_dru": "(version 1)\n",
    "d/b.kicad_sch": '(kicad_sch (sheet (property "Sheetfile" "sub/s.kicad_sch")))\n',
    "d/sub/s.kicad_sch": "(kicad_sch (text sub))\n",
    "d/lib.kicad_sym": "(kicad_symbol_lib)\n",
    "d/lib.pretty/f.kicad_mod": "(footprint f)\n",
    "d/sym-lib-table": '(sym_lib_table (lib (name "own")(type "KiCad")(uri "${KIPRJMOD}/lib.kicad_sym")))\n',
    "d/fp-lib-table": '(fp_lib_table (lib (name "own")(type "KiCad")(uri "${KIPRJMOD}/lib.pretty"))'
                      ' (lib (name "stock")(type "KiCad")(uri "${KICAD10_FOOTPRINT_DIR}/R.pretty")))\n',
    "d/separation-basis.yaml": "figure: 1\n",
    "d/pin-allocation.yaml": "pins: 1\n",
}

DRC = ["pcb", "drc", "--units", "mm", "--save-board", "b.kicad_pcb"]
ERC = ["sch", "erc", "--units", "mm", "b.kicad_sch"]
NETLIST = ["sch", "export", "netlist", "b.kicad_sch"]


UNIT_READS = {
    "paths": [
        "hardware/tools/*",
    ],
    "tools": [
        "python",
    ],
}


class Ran:
    """What one command gave, and the files it left."""

    def __init__(self, answer, folder):
        self.answer = answer
        self.files = {}
        for directory, _, names in os.walk(folder):
            for name in names:
                if os.path.islink(os.path.join(directory, name)):
                    continue
                with open(os.path.join(directory, name), encoding="utf-8") as handle:
                    self.files[os.path.relpath(os.path.join(directory, name), folder)] = handle.read()


class Bench(unittest.TestCase):
    """A stand-in KiCad, and design checks of a synthetic design, each in folders of its own."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="kicad-cache-test-")
        self.addCleanup(temporary.cleanup)
        self.top = temporary.name
        self.cache = os.path.join(self.top, "cache")
        os.makedirs(self.cache)
        self.log = os.path.join(self.top, "log")
        self.mode = os.path.join(self.top, "mode")
        self.say("")
        self.cli = self.install("install")
        self.count = 0
        patched = mock.patch.dict(os.environ)
        patched.start()
        self.addCleanup(patched.stop)
        os.environ.pop(kicad_cache.ENVIRONMENT, None)
        self.addCleanup(setattr, board_check, "KICAD_ENVIRONMENT", board_check.KICAD_ENVIRONMENT)

    def name_cache(self):
        os.environ[kicad_cache.ENVIRONMENT] = self.cache

    def install(self, name):
        bin_folder = os.path.join(self.top, name, "bin")
        os.makedirs(bin_folder)
        os.makedirs(os.path.join(self.top, name, "share", "kicad", "template"))
        path = os.path.join(bin_folder, "kicad-cli")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(FAKE.replace("@PYTHON@", sys.executable).replace("@LOG@", repr(self.log))
                         .replace("@MODE@", repr(self.mode)))
        os.chmod(path, 0o755)
        return path

    def say(self, mode):
        with open(self.mode, "w", encoding="utf-8") as handle:
            handle.write(mode)

    def runs(self):
        if not os.path.exists(self.log):
            return 0
        with open(self.log, encoding="utf-8") as handle:
            return len(handle.readlines())

    def stage(self, design=DESIGN):
        """A check's scratch folder holding the design, its KiCad home and a nonce, new each time."""
        self.count += 1
        scratch = os.path.join(self.top, f"scratch-{self.count:04d}")
        home = os.path.join(self.top, f"home-{self.count:04d}")
        os.makedirs(home)
        nonce = f"{self.count:016x}"
        replica = os.path.join(scratch, "repository")
        for path, text in design.items():
            target = os.path.join(replica, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(text.replace("(version 1)\n", f'(version 1)\n(rule "mark {nonce}")\n'))
        environment = board_check.isolate_kicad(self.cli, "10.0.0", home)
        return scratch, os.path.join(replica, "d"), environment, nonce

    @contextlib.contextmanager
    def checking(self, stage):
        scratch, folder, environment, nonce = stage
        board_check.KICAD_ENVIRONMENT = environment
        with kicad_cache.design_check(scratch, os.path.join(scratch, "repository"), nonce,
                                      board_check.DESIGN_RECORD_NAMES, board_check.KICAD_LIBRARY_VARIABLE):
            yield

    def command(self, arguments, folder, cli=None):
        output = "netlist.net" if "netlist" in arguments else "report.json"
        answer = board_check.run_kicad([cli or self.cli] + arguments, folder, output)
        return Ran(answer, folder)

    def run_once(self, arguments=DRC, stage=None, cli=None):
        stage = stage or self.stage()
        with self.checking(stage):
            return self.command(arguments, stage[1], cli)

    def entries(self):
        return sorted(os.listdir(self.cache))

    def edit(self, path, add=" "):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(add)


def moved(ran, before, after):
    """What `ran`, made in the stage `before`, should read as in the stage `after`."""
    def own(text):
        if text is None:
            return None
        for old, new in ((os.path.realpath(before[0]), os.path.realpath(after[0])), (before[0], after[0]),
                         (before[2].home, after[2].home), (before[3], after[3])):
            text = text.replace(old, new)
        return text
    return tuple(own(part) for part in ran.answer), {name: own(text) for name, text in ran.files.items()}


class AHitGivesWhatAMissWouldHave(Bench):
    def setUp(self):
        super().setUp()
        self.name_cache()

    def repeat(self, arguments):
        first, second = self.stage(), self.stage()
        filled = self.run_once(arguments, first)
        self.assertEqual(self.runs(), 1)
        hit = self.run_once(arguments, second)
        self.assertEqual(self.runs(), 1, "the identical command ran again")
        expected = moved(filled, first, second)
        self.assertEqual((hit.answer, hit.files), expected)
        return first, second, filled, hit

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_rules_check_that_saves_the_board_restores_the_report_the_board_and_the_settings_with_this_runs_words(self):
        first, second, filled, hit = self.repeat(DRC)
        self.assertIn("(saved)", hit.files["b.kicad_pcb"])
        self.assertEqual(hit.files["b.kicad_prl"], "settings\n")
        self.assertIn(second[3], hit.answer[0])
        self.assertNotIn(first[3], hit.answer[0])
        self.assertIn(os.path.realpath(second[1]), hit.answer[0])
        self.assertNotIn(os.path.basename(first[0]), hit.answer[0])
        self.assertIn(second[2].home, hit.answer[0])

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_netlist_restores_this_runs_schematic_path(self):
        first, second, _, hit = self.repeat(NETLIST)
        self.assertIn(os.path.join(second[1], "b.kicad_sch"), hit.files["netlist.net"])
        self.assertNotIn(os.path.basename(first[0]), hit.answer[0])

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_command_that_exits_non_zero_gives_the_same_reason_string_on_a_hit(self):
        self.say("fail")
        first, second, _, hit = self.repeat(DRC)
        self.assertIsNone(hit.answer[0])
        self.assertIn("KiCad could not open it (exit 3: ", hit.answer[1])
        os.environ.pop(kicad_cache.ENVIRONMENT)
        third = self.stage()
        miss = self.run_once(DRC, third)
        self.assertEqual(self.runs(), 2)
        self.assertEqual(moved(miss, third, second)[0], hit.answer)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_command_that_writes_no_report_gives_the_same_answer_on_a_hit(self):
        self.say("noreport")
        _, _, _, hit = self.repeat(ERC)
        self.assertEqual(hit.answer, (None, "KiCad could not open it (exit 0: )"))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_two_checks_differing_only_in_records_share_the_result(self):
        self.run_once()
        other = self.stage(dict(DESIGN, **{"d/separation-basis.yaml": "figure: 2\n", "d/pin-allocation.yaml": "pins: 2\n"}))
        self.run_once(DRC, other)
        self.assertEqual(self.runs(), 1)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_every_command_of_a_check_hits_after_the_netlist_and_settings_earlier_ones_wrote(self):
        for _ in range(2):
            stage = self.stage()
            with self.checking(stage):
                for arguments in (ERC, NETLIST, DRC, DRC):
                    self.command(arguments, stage[1])
        # the second DRC of a check reads the board the first saved, so it is a command of its own
        self.assertEqual(self.runs(), 4)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_rules_check_in_a_folder_of_the_checks_own_with_a_random_name_hits(self):
        for _ in range(2):
            stage = self.stage()
            work = tempfile.mkdtemp(prefix="classes-", dir=stage[0])
            with open(os.path.join(work, "classes.kicad_pcb"), "w", encoding="utf-8") as handle:
                handle.write("(kicad_pcb (classes))\n")
            with self.checking(stage):
                ran = self.command(["pcb", "drc", "classes.kicad_pcb"], work)
            self.assertIn(os.path.realpath(work), ran.answer[0])
        self.assertEqual(self.runs(), 1)


class AChangeToAnyKeyedInputMisses(Bench):
    def setUp(self):
        super().setUp()
        self.name_cache()
        self.run_once()
        self.run_once()
        self.assertEqual(self.runs(), 1, "the unchanged check must hit, or a miss below proves nothing")

    def assert_miss(self, stage=None, arguments=DRC, cli=None):
        before = self.runs()
        self.run_once(arguments, stage, cli)
        self.assertEqual(self.runs(), before + 1, "a changed input was answered from the cache")

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_one_byte_in_the_layout_rules_project_sheets_libraries_or_library_tables(self):
        for path in sorted(DESIGN):
            if path.endswith(".yaml"):
                continue
            with self.subTest(path=path):
                stage = self.stage()
                self.edit(os.path.join(stage[0], "repository", path))
                self.assert_miss(stage)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_file_added_to_or_taken_from_the_copy(self):
        added = self.stage()
        self.edit(os.path.join(added[1], "lib.pretty", "g.kicad_mod"), "(footprint g)")
        self.assert_miss(added)
        taken = self.stage()
        os.remove(os.path.join(taken[1], "lib.pretty", "f.kicad_mod"))
        self.assert_miss(taken)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_one_byte_in_a_library_table_of_the_configuration_home(self):
        for table in ("sym-lib-table", "fp-lib-table"):
            with self.subTest(table=table):
                stage = self.stage()
                self.edit(os.path.join(stage[2].home, "10.0", table))
                self.assert_miss(stage)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_the_command(self):
        for arguments in (DRC[:3] + ["in"] + DRC[4:], DRC[:-1] + ["--all-track-errors", "b.kicad_pcb"], ERC):
            with self.subTest(arguments=arguments):
                self.assert_miss(arguments=arguments)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_the_kicad_version(self):
        stage = self.stage()
        stage[2].version = "10.0.1"
        self.assert_miss(stage)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_another_installation_with_its_own_templates(self):
        self.assert_miss(cli=self.install("other"))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_the_same_program_with_its_templates_resolving_elsewhere(self):
        template = os.path.join(self.top, "install", "share", "kicad", "template")
        os.rmdir(template)
        os.makedirs(os.path.join(self.top, "elsewhere"))
        os.symlink(os.path.join(self.top, "elsewhere"), template)
        self.assert_miss()


class AKeyThatCannotBeComputedIsAMiss(Bench):
    def setUp(self):
        super().setUp()
        self.name_cache()

    def assert_never_reused(self, design=DESIGN, prepare=lambda stage: None):
        for _ in range(2):
            stage = self.stage(design)
            prepare(stage)
            with self.checking(stage):
                answer = self.command(ERC, stage[1]).answer
                self.command(ERC, stage[1])
            self.assertEqual(answer[1], "")
        self.assertEqual(self.runs(), 4)
        self.assertEqual(self.entries(), [])

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_project_table_naming_a_library_outside_the_copy(self):
        for uri, kind in (("/opt/libs/x.pretty", "KiCad"), ("${KIPRJMOD}/../../../x.pretty", "KiCad"),
                          ("${MY_LIBS}/x.pretty", "KiCad"), ("${KICAD10_3RD_PARTY}/x.pretty", "KiCad"),
                          ("${KICAD10_FOOTPRINT_DIR}/../../x.pretty", "KiCad"), ("${KIPRJMOD}/lib.pretty", "Table"),
                          ("~/x.pretty", "KiCad")):
            with self.subTest(uri=uri, kind=kind):
                if os.path.exists(self.log):
                    os.remove(self.log)
                table = f'(fp_lib_table (lib (name "x")(type "{kind}")(uri "{uri}")))\n'
                self.assert_never_reused(dict(DESIGN, **{"d/fp-lib-table": table}))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_library_table_that_cannot_be_read(self):
        for table in ("(fp_lib_table (lib", '(fp_lib_table (lib (name "x")))', ""):
            with self.subTest(table=table):
                if os.path.exists(self.log):
                    os.remove(self.log)
                self.assert_never_reused(dict(DESIGN, **{"d/fp-lib-table": table}))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_sheet_outside_the_copy_or_named_in_a_form_that_cannot_be_read(self):
        for sheet in ('"Sheetfile" "/opt/s.kicad_sch"', '"Sheetfile" "../../../s.kicad_sch"',
                      '"Sheet file" "${SHEETS}/s.kicad_sch"', '"Sheetfile" s.kicad_sch'):
            with self.subTest(sheet=sheet):
                if os.path.exists(self.log):
                    os.remove(self.log)
                self.assert_never_reused(dict(DESIGN, **{"d/b.kicad_sch": f"(kicad_sch (sheet (property {sheet})))\n"}))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_configuration_home_table_naming_a_library_of_this_machine(self):
        def machine_library(stage):
            with open(os.path.join(stage[2].home, "10.0", "fp-lib-table"), "w", encoding="utf-8") as handle:
                handle.write('(fp_lib_table (lib (name "x")(type "KiCad")(uri "/opt/x.pretty")))\n')

        self.assert_never_reused(prepare=machine_library)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_an_installation_with_no_template_folder(self):
        shutil.rmtree(os.path.join(self.top, "install", "share"))
        self.assert_never_reused()

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_file_of_the_copy_that_cannot_be_read(self):
        def broken_link(stage):
            os.symlink(os.path.join(self.top, "nowhere"), os.path.join(stage[1], "gone.kicad_mod"))

        self.assert_never_reused(prepare=broken_link)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_folder_that_is_not_the_checks_own(self):
        outside = os.path.join(self.top, "outside")
        os.makedirs(outside)
        self.edit(os.path.join(outside, "b.kicad_sch"), "(kicad_sch)")
        with self.checking(self.stage()):
            self.command(ERC, outside)
            self.command(ERC, outside)
        self.assertEqual((self.runs(), self.entries()), (2, []))


class AnEntryIsStoredWholeOrNotAtAll(Bench):
    def setUp(self):
        super().setUp()
        self.name_cache()

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_an_entry_that_cannot_be_read_whole_is_a_miss_and_is_written_again(self):
        self.run_once()
        (name,) = self.entries()
        path = os.path.join(self.cache, name)
        with open(path, "rb") as handle:
            whole = handle.read()

        def signed(body):
            return kicad_cache.digest(body).encode() + b"\n" + body

        damaged = {
            "empty": b"", "cut short": whole[:len(whole) // 2], "one byte short": whole[:-1],
            "one byte altered": whole.replace(b'"returncode": 0', b'"returncode": 1'), "garbage": b"\xff\x00garbage",
            "not an entry": signed(b"[]"), "no files": signed(b'{"returncode": 0, "stdout": "", "stderr": ""}'),
            "wrong type": signed(b'{"returncode": "0", "stdout": "", "stderr": "", "files": {}}'),
            "bad content": signed(b'{"returncode": 0, "stdout": "", "stderr": "", "files": {"a": "!!"}}'),
            "a path outside": signed(b'{"returncode": 0, "stdout": "", "stderr": "", "files": {"../../escaped": "eA=="}}'),
        }
        for count, (what, content) in enumerate(damaged.items(), start=2):
            with self.subTest(what=what):
                self.assertNotEqual(content, whole)
                with open(path, "wb") as handle:
                    handle.write(content)
                ran = self.run_once()
                self.assertEqual(self.runs(), count)
                self.assertEqual(ran.answer[1], "")
                self.assertIsNotNone(kicad_cache.load(self.cache, name))
        self.assertFalse(os.path.exists(os.path.join(self.top, "escaped")))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_command_that_timed_out_is_not_stored_and_runs_again(self):
        self.addCleanup(setattr, board_check, "KICAD_TIMEOUT_S", board_check.KICAD_TIMEOUT_S)
        board_check.KICAD_TIMEOUT_S = 1
        self.say("sleep")
        stage = self.stage()
        with self.checking(stage):
            for _ in range(2):
                self.assertEqual(self.command(ERC, stage[1]).answer, (None, "KiCad did not finish within 1 s"))
        self.assertEqual((self.runs(), self.entries()), (2, []))
        board_check.KICAD_TIMEOUT_S = 60
        self.say("")
        with self.checking(stage):
            self.assertEqual(self.command(ERC, stage[1]).answer[1], "")
        self.assertEqual(self.runs(), 3)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_command_killed_before_it_gave_an_exit_status_is_not_stored(self):
        self.say("kill")
        stage = self.stage()
        with self.checking(stage):
            for _ in range(2):
                self.assertIn("exit -9", self.command(ERC, stage[1]).answer[1])
        self.assertEqual((self.runs(), self.entries()), (2, []))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_a_command_that_could_not_start_is_not_stored(self):
        environment = kicad_cache.Environment({}, self.top, "10.0.0")
        os.makedirs(os.path.join(self.top, "s", "repository"))
        board_check.KICAD_ENVIRONMENT = environment
        with kicad_cache.design_check(os.path.join(self.top, "s"), os.path.join(self.top, "s", "repository"), "0" * 16,
                                      (), board_check.KICAD_LIBRARY_VARIABLE):
            with mock.patch.object(board_check.subprocess, "run", side_effect=OSError("cannot start")):
                with self.assertRaises(OSError):
                    board_check.run_kicad([self.cli, "version"], os.path.join(self.top, "s", "repository"))
        self.assertEqual((environment.results, self.entries()), ({}, []))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C1: Tests of the cache show a hit for a repeated board check whose KiCad commands and the files KiCad reads are identical apart from the run's paths and rule-marker nonce, restoring every file the command writes (the report or netlist, and a layout rewritten by --save-board) and its exit status with the current run's paths and nonce in them, and giving the same board check verdict as the first run; a hit for two checks that differ only in a record file KiCad does not read; and a miss for a one-byte change to the layout, the design rules, the project, the root schematic or a sub-sheet it reaches, a project library or library table, the command, or the KiCad version. A key that cannot be computed or an entry that cannot be read whole is a miss, a command that timed out is not stored, and two workers writing the same entry at once leave one whole entry. Out of scope: cache size limits.
    def test_workers_writing_one_entry_at_once_leave_one_whole_entry(self):
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import kicad_cache\n"
                  "entry = {'returncode': 0, 'stdout': sys.argv[3] * 2_000_000, 'stderr': '', 'files': {}}\n"
                  "for _ in range(40): kicad_cache.store(sys.argv[2], 'key', entry)\n")
        workers = [subprocess.Popen([sys.executable, "-c", script, TOOLS, self.cache, word]) for word in "abcd"]
        seen = 0
        try:
            while any(worker.poll() is None for worker in workers):
                if os.path.exists(os.path.join(self.cache, "key")):
                    self.assertIsNotNone(kicad_cache.load(self.cache, "key"), "a reader met a partial entry")
                    seen += 1
        finally:
            for worker in workers:
                worker.wait(timeout=120)
        self.assertEqual([worker.returncode for worker in workers], [0] * 4)
        self.assertGreater(seen, 0)
        self.assertEqual(self.entries(), ["key"])
        self.assertIn(set(kicad_cache.load(self.cache, "key")["stdout"]), [{word} for word in "abcd"])


class WithinOneRunAnIdenticalCommandRunsOnce(Bench):
    """One run is one KiCad environment, as board_check.run makes one for all its designs."""

    def twice(self, between=lambda stage: None, arguments=ERC, again=None):
        stage = self.stage()
        with self.checking(stage):
            first = self.command(arguments, stage[1])
            between(stage)
            second = self.command(again or arguments, stage[1])
        return first, second

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C3: Tests show that within one board check run a KiCad command whose command and inputs are byte-identical to one already run is not run again and its result is reused, with or without a cache directory, and that a command differing in any input is run. Out of scope: reuse across separate runs, which the cache covers.
    def test_with_no_cache_folder_and_with_one(self):
        for named in (False, True):
            with self.subTest(cache_named=named):
                if named:
                    self.name_cache()
                before = self.runs()
                first, second = self.twice()
                self.assertEqual(self.runs(), before + 1)
                self.assertEqual((second.answer, second.files), (first.answer, first.files))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C3: Tests show that within one board check run a KiCad command whose command and inputs are byte-identical to one already run is not run again and its result is reused, with or without a cache directory, and that a command differing in any input is run. Out of scope: reuse across separate runs, which the cache covers.
    def test_across_two_design_checks_of_the_run(self):
        stage = self.stage()
        other = self.stage()
        other = (other[0], other[1], stage[2], other[3])
        self.run_once(ERC, stage)
        self.run_once(ERC, other)
        self.assertEqual(self.runs(), 1)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C3: Tests show that within one board check run a KiCad command whose command and inputs are byte-identical to one already run is not run again and its result is reused, with or without a cache directory, and that a command differing in any input is run. Out of scope: reuse across separate runs, which the cache covers.
    def test_a_command_differing_in_any_input_is_run(self):
        changes = {name: (lambda name: lambda stage: self.edit(os.path.join(stage[1], name)))(name)
                   for name in ("b.kicad_pcb", "b.kicad_dru", "b.kicad_pro", "b.kicad_sch", "sub/s.kicad_sch",
                                "lib.kicad_sym", "fp-lib-table")}
        for what, change in changes.items():
            with self.subTest(changed=what):
                before = self.runs()
                self.twice(change)
                self.assertEqual(self.runs(), before + 2)
        before = self.runs()
        self.twice(again=ERC[:3] + ["in", "b.kicad_sch"])
        self.assertEqual(self.runs(), before + 2)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C3: Tests show that within one board check run a KiCad command whose command and inputs are byte-identical to one already run is not run again and its result is reused, with or without a cache directory, and that a command differing in any input is run. Out of scope: reuse across separate runs, which the cache covers.
    def test_a_second_run_with_no_cache_folder_runs_the_command_again(self):
        self.run_once()
        self.run_once()
        self.assertEqual(self.runs(), 2)


class OnlyANamedCacheFolderIsReadOrWritten(Bench):
    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C2: Tests show the board check reading and writing no cache when no cache directory is named, and the shared tool test runner's cache option creating one directory per run, named to its workers and removed at the end even when a worker fails. A test reading the task runner file, every task file it includes, and the nightly workflow shows exactly hw:test and hw:test:round passing that option and no other task or job naming a cache directory, so the pre-order check, the round's board check and the nightly's run with none. Out of scope: the firmware tooling's tests.
    def test_with_no_folder_named_nothing_is_read_or_written(self):
        for value in (None, ""):
            with self.subTest(value=value):
                if value is not None:
                    os.environ[kicad_cache.ENVIRONMENT] = value
                before = self.runs()
                with mock.patch.object(kicad_cache, "load") as load, mock.patch.object(kicad_cache, "store") as store:
                    self.run_once()
                    self.run_once()
                self.assertEqual(self.runs(), before + 2)
                load.assert_not_called()
                store.assert_not_called()


class OnlyTheBoardChecksOwnDesignChecksUseTheCache(Bench):
    def direct(self, stage):
        """The runner as another tool calls it: the check's isolated environment, and no design check."""
        board_check.KICAD_ENVIRONMENT = stage[2]
        return self.command(DRC, stage[1])

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C8: Tests show that a KiCad run by a caller of the board check's runner other than the board check's own design checks, the layout review views tool and the locked copper check included, reads and writes no cache entry and is not reused within a run while a cache directory is named, and gives the same result as with none. Out of scope: those tools' own verdicts.
    def test_another_callers_runs_are_neither_stored_answered_nor_reused_within_a_run(self):
        reference = self.stage()
        without = self.direct(reference)
        self.name_cache()
        self.run_once()
        held = self.entries()
        before = self.runs()
        with mock.patch.object(kicad_cache, "load") as load, mock.patch.object(kicad_cache, "store") as store:
            stage = self.stage()
            given = self.direct(stage)
            with open(os.path.join(stage[1], "b.kicad_pcb"), "w", encoding="utf-8") as handle:
                handle.write("(kicad_pcb)\n")
            again = self.direct(stage)
        self.assertEqual(self.runs(), before + 2)
        load.assert_not_called()
        store.assert_not_called()
        self.assertEqual(stage[2].results, {})
        self.assertEqual(self.entries(), held)
        self.assertEqual(given.answer[0] is None, without.answer[0] is None)
        self.assertEqual((given.answer, given.files), moved(without, reference, stage))
        self.assertEqual(again.answer, given.answer)

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C8: Tests show that a KiCad run by a caller of the board check's runner other than the board check's own design checks, the layout review views tool and the locked copper check included, reads and writes no cache entry and is not reused within a run while a cache directory is named, and gives the same result as with none. Out of scope: those tools' own verdicts.
    def test_a_caller_after_a_design_check_that_raised_is_not_cached(self):
        self.name_cache()
        stage = self.stage()
        with self.assertRaises(RuntimeError):
            with self.checking(stage):
                raise RuntimeError("the check failed")
        self.direct(stage)
        self.direct(stage)
        self.assertEqual((self.runs(), self.entries()), (2, []))

    # SOL-BOARD-TOOL-TESTS-REUSE-IDENTICAL-KICAD-RESULTS.C8: Tests show that a KiCad run by a caller of the board check's runner other than the board check's own design checks, the layout review views tool and the locked copper check included, reads and writes no cache entry and is not reused within a run while a cache directory is named, and gives the same result as with none. Out of scope: those tools' own verdicts.
    def test_a_design_check_given_an_environment_the_check_did_not_make_is_not_cached(self):
        self.name_cache()
        stage = self.stage()
        plain = (stage[0], stage[1], dict(stage[2]), stage[3])
        with self.checking(plain):
            self.command(ERC, stage[1])
            self.command(ERC, stage[1])
        self.assertEqual((self.runs(), self.entries()), (2, []))


if __name__ == "__main__":
    unittest.main()
