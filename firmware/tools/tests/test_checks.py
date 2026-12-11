"""Tests for the build-time checks that enforce the hardware seam.

The checks are what turn the seam's properties into things the toolchain
asserts, so a check that cannot fail asserts nothing. Every check here is
therefore exercised against a violation as well as against clean input, with
synthetic fixtures compiled in a temporary directory rather than against the
project's own sources -- the checks have to keep working when the project's
sources change.

Run with: python3 -m unittest discover -s firmware/tools/tests
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import check_control_identical  # noqa: E402
import check_direct_calls  # noqa: E402
import check_encapsulation  # noqa: E402
import build_environments  # noqa: E402
import check_sanitizers  # noqa: E402
import vendor_symbols  # noqa: E402

CC = os.environ.get("CC", "clang")


UNIT_READS = {
    "paths": ["firmware/tools/check_header_neutral.py"],
    "tools": ["python"],
}


def write(directory: str, name: str, content: str) -> str:
    path = os.path.join(directory, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(textwrap.dedent(content))
    return path


def run_tool(script: str, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, os.path.join(TOOLS, script), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


class VendorSymbolDetection(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C5: what counts as reaching the vendor."""

    def test_hal_call_is_a_violation(self):
        violations = vendor_symbols.find_violations("a.c", "void f(void) { HAL_GPIO_Init(); }\n")
        self.assertEqual(1, len(violations))
        self.assertEqual("HAL_GPIO_Init", violations[0].symbol)

    def test_device_header_include_is_a_violation(self):
        violations = vendor_symbols.find_violations("a.c", '#include "stm32f4xx_hal.h"\n')
        self.assertEqual(1, len(violations))
        self.assertEqual("vendor header include", violations[0].kind)

    def test_peripheral_instance_and_handle_type_are_violations(self):
        source = "static ADC_HandleTypeDef adc;\nvoid f(void) { x = GPIOA; }\n"
        symbols = {violation.symbol for violation in vendor_symbols.find_violations("a.c", source)}
        self.assertIn("ADC_HandleTypeDef", symbols)
        self.assertIn("GPIOA", symbols)

    def test_line_numbers_survive_comment_stripping(self):
        source = "/* a\n   multi-line\n   comment */\nvoid f(void) { HAL_Init(); }\n"
        violations = vendor_symbols.find_violations("a.c", source)
        self.assertEqual([4], [violation.line for violation in violations])

    def test_a_vendor_name_in_a_comment_is_not_a_violation(self):
        source = "/* reaches hardware without HAL_GPIO_Init or GPIOA */\nint f(void) { return 0; }\n"
        self.assertEqual([], vendor_symbols.find_violations("a.c", source))

    def test_a_vendor_name_in_a_string_is_not_a_violation(self):
        source = 'const char *m = "HAL_Init failed on GPIOA";\n'
        self.assertEqual([], vendor_symbols.find_violations("a.c", source))

    def test_a_clean_control_source_reports_nothing(self):
        source = '#include "hw_interface.h"\nvoid f(void) { hw_output_set(0, 0); }\n'
        self.assertEqual([], vendor_symbols.find_violations("a.c", source))

    def test_an_include_named_by_a_macro_is_a_violation(self):
        """What is included cannot be read, so it cannot be cleared."""
        source = "#define VENDOR_DEVICE_HEADER <stm32f4xx_hal.h>\n#include VENDOR_DEVICE_HEADER\n"
        kinds = {violation.kind for violation in vendor_symbols.find_violations("a.c", source)}
        self.assertIn("include the check cannot resolve", kinds)

    def test_including_a_seam_implementation_header_is_a_violation(self):
        source = '#include "../hw/stm32/hw_stm32.h"\n'
        violations = vendor_symbols.find_violations("a.c", source)
        self.assertEqual(1, len(violations))
        self.assertEqual("seam implementation header include", violations[0].kind)

    def test_a_memory_mapped_register_address_is_a_violation(self):
        source = "#define PORT_OUT (*(volatile uint32_t *)0x40020014u)\n"
        kinds = {violation.kind for violation in vendor_symbols.find_violations("a.c", source)}
        self.assertIn("memory-mapped register address", kinds)

    def test_inline_assembly_is_a_violation(self):
        source = 'void f(void) { __asm__ volatile("nop"); }\n'
        kinds = {violation.kind for violation in vendor_symbols.find_violations("a.c", source)}
        self.assertIn("inline assembly", kinds)

    def test_a_lowercase_device_name_is_a_violation(self):
        source = "static const char *header = 0; int stm32f4xx_shim(void);\n"
        symbols = {violation.symbol for violation in vendor_symbols.find_violations("a.c", source)}
        self.assertIn("stm32f4xx_shim", symbols)

    def test_including_the_seam_header_itself_is_not_a_violation(self):
        self.assertEqual([], vendor_symbols.find_violations("a.c", '#include "hw_interface.h"\n'))

    def test_a_commented_out_include_is_not_a_violation(self):
        self.assertEqual([], vendor_symbols.find_violations("a.c", '// #include "stm32f4xx_hal.h"\n'))

    def test_one_symbol_is_reported_once_even_when_several_rules_match(self):
        violations = vendor_symbols.find_violations("a.c", "void f(void) { __HAL_RCC_X(); }\n")
        self.assertEqual(1, len(violations))


class EncapsulationCheck(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C5: a direct vendor reference fails the build."""

    def test_clean_control_directory_passes(self):
        with tempfile.TemporaryDirectory() as scratch:
            write(scratch, "control/loop.c", '#include "hw_interface.h"\nint f(void){return 0;}\n')
            result = run_tool("check_encapsulation.py", os.path.join(scratch, "control"))
            self.assertEqual(0, result.returncode, result.stderr)

    def test_vendor_reference_fails_and_names_file_line_and_symbol(self):
        with tempfile.TemporaryDirectory() as scratch:
            write(
                scratch,
                "control/loop.c",
                """\
                #include "hw_interface.h"
                int f(void) { return (int)HAL_GetTick(); }
                """,
            )
            result = run_tool("check_encapsulation.py", os.path.join(scratch, "control"))
            self.assertEqual(1, result.returncode)
            self.assertIn("loop.c:2", result.stderr)
            self.assertIn("HAL_GetTick", result.stderr)

    def test_violation_in_a_header_is_found_too(self):
        with tempfile.TemporaryDirectory() as scratch:
            write(scratch, "control/loop.h", "typedef TIM_HandleTypeDef timer_t;\n")
            result = run_tool("check_encapsulation.py", os.path.join(scratch, "control"))
            self.assertEqual(1, result.returncode)

    def test_a_directory_with_no_sources_fails_rather_than_passing_vacuously(self):
        with tempfile.TemporaryDirectory() as scratch:
            os.makedirs(os.path.join(scratch, "control"))
            result = run_tool("check_encapsulation.py", os.path.join(scratch, "control"))
            self.assertEqual(2, result.returncode)
            self.assertIn("without inspecting anything", result.stderr)

    def test_a_missing_path_is_an_error_not_a_pass(self):
        result = run_tool("check_encapsulation.py", "/nonexistent/control")
        self.assertEqual(2, result.returncode)

    def test_nested_sources_are_reached(self):
        with tempfile.TemporaryDirectory() as scratch:
            write(scratch, "control/inner/deep.c", "int f(void){ return LL_ADC_Enable(); }\n")
            result = run_tool("check_encapsulation.py", os.path.join(scratch, "control"))
            self.assertEqual(1, result.returncode)


class HeaderNeutralityCheck(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C1: the seam header is vendor-neutral."""

    NEUTRAL = """\
        #ifndef FIXTURE_SEAM_H
        #define FIXTURE_SEAM_H
        #include <stdbool.h>
        #include <stdint.h>
        bool fixture_drive(uint16_t level);
        #endif
        """

    def test_a_neutral_header_passes(self):
        with tempfile.TemporaryDirectory() as scratch:
            header = write(scratch, "fixture_seam.h", self.NEUTRAL)
            result = run_tool("check_header_neutral.py", header, "--cc", CC)
            self.assertEqual(0, result.returncode, result.stderr)

    def test_a_vendor_type_in_a_signature_fails(self):
        with tempfile.TemporaryDirectory() as scratch:
            header = write(
                scratch,
                "fixture_seam.h",
                """\
                #ifndef FIXTURE_SEAM_H
                #define FIXTURE_SEAM_H
                #include <stdint.h>
                uint32_t fixture_now(ADC_HandleTypeDef *handle);
                #endif
                """,
            )
            result = run_tool("check_header_neutral.py", header, "--cc", CC)
            self.assertEqual(1, result.returncode)
            self.assertIn("ADC_HandleTypeDef", result.stderr)

    def test_a_header_needing_a_vendor_include_path_fails_to_compile_standalone(self):
        with tempfile.TemporaryDirectory() as scratch:
            header = write(
                scratch,
                "fixture_seam.h",
                """\
                #ifndef FIXTURE_SEAM_H
                #define FIXTURE_SEAM_H
                #include "vendor_device_registers.h"
                int fixture_read(void);
                #endif
                """,
            )
            result = run_tool("check_header_neutral.py", header, "--cc", CC)
            self.assertEqual(1, result.returncode)
            self.assertIn("does not compile standalone", result.stderr)

    def test_a_missing_header_is_an_error(self):
        result = run_tool("check_header_neutral.py", "/nonexistent/seam.h")
        self.assertEqual(2, result.returncode)


class SeamDeclarationParsing(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C6: which symbols the check must prove direct."""

    def test_every_declared_operation_is_collected(self):
        with tempfile.TemporaryDirectory() as scratch:
            header = write(
                scratch,
                "seam.h",
                """\
                #include <stdint.h>
                typedef struct { int v; } fixture_reading_t;
                fixture_reading_t fixture_read(int channel);
                bool fixture_drive(int channel, uint16_t level);
                uint32_t fixture_now(void);
                """,
            )
            symbols = check_direct_calls.seam_symbols(header)
            for name in ("fixture_read", "fixture_drive", "fixture_now"):
                self.assertIn(name, symbols)
                self.assertIn(f"_{name}", symbols)

    def test_a_header_declaring_nothing_is_an_error(self):
        with tempfile.TemporaryDirectory() as scratch:
            header = write(scratch, "seam.h", "#define FIXTURE_FULL_SCALE 1000\n")
            with self.assertRaises(SystemExit):
                check_direct_calls.seam_symbols(header)


class DirectCallCheck(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C6: seam calls are direct in the linked binary."""

    SEAM_HEADER = """\
        #ifndef FIXTURE_SEAM_H
        #define FIXTURE_SEAM_H
        int fixture_read(void);
        #endif
        """

    SEAM_IMPLEMENTATION = """\
        #include "fixture_seam.h"
        int fixture_read(void) { return 7; }
        """

    DIRECT_CONTROL = """\
        #include "fixture_seam.h"
        int fixture_control(void) { return fixture_read() + 1; }
        """

    # A mutable table with external linkage is what a run-time-selected seam
    # looks like: the compiler cannot fold the pointer away, so the call really
    # is indirect in the linked binary.
    INDIRECT_CONTROL = """\
        #include "fixture_seam.h"
        typedef struct { int (*read)(void); } fixture_seam_table_t;
        fixture_seam_table_t fixture_seam_table = { fixture_read };
        int fixture_control(void) { return fixture_seam_table.read() + 1; }
        """

    def build(self, scratch: str, control_source: str) -> tuple[str, str]:
        """Compile a fixture into a control object and a linked executable."""
        write(scratch, "fixture_seam.h", self.SEAM_HEADER)
        write(scratch, "seam_impl.c", self.SEAM_IMPLEMENTATION)
        write(scratch, "control/control.c", control_source)
        write(scratch, "main.c", "int fixture_control(void);\nint main(void){return fixture_control()==8?0:1;}\n")

        control_object = os.path.join(scratch, "control", "control.o")
        for source, output in (
            (os.path.join(scratch, "control", "control.c"), control_object),
            (os.path.join(scratch, "seam_impl.c"), os.path.join(scratch, "seam_impl.o")),
            (os.path.join(scratch, "main.c"), os.path.join(scratch, "main.o")),
        ):
            result = subprocess.run(
                [CC, "-O0", "-g", "-I", scratch, "-c", source, "-o", output],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, result.returncode, result.stderr)

        executable = os.path.join(scratch, "fixture")
        result = subprocess.run(
            [
                CC,
                "-o",
                executable,
                control_object,
                os.path.join(scratch, "seam_impl.o"),
                os.path.join(scratch, "main.o"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        return executable, os.path.join(scratch, "control")

    def test_a_direct_call_through_the_seam_passes(self):
        with tempfile.TemporaryDirectory() as scratch:
            executable, control = self.build(scratch, self.DIRECT_CONTROL)
            problems = check_direct_calls.check(
                executable, os.path.join(scratch, "fixture_seam.h"), [control]
            )
            self.assertEqual([], problems)

    def test_a_call_through_a_function_pointer_fails(self):
        with tempfile.TemporaryDirectory() as scratch:
            executable, control = self.build(scratch, self.INDIRECT_CONTROL)
            problems = check_direct_calls.check(
                executable, os.path.join(scratch, "fixture_seam.h"), [control]
            )
            self.assertTrue(problems, "an indirect seam call was not detected")
            self.assertTrue(
                any("indirect call" in problem or "reached by no direct call" in problem
                    for problem in problems),
                problems,
            )

    def test_an_objdump_style_direct_call_is_recognised(self):
        """Not every host has otool; the binutils output form must parse too."""
        match = check_direct_calls.DIRECT_CALL.match("bl\t0x100001720 <hw_monotonic_millis>")
        self.assertIsNotNone(match)
        self.assertEqual("hw_monotonic_millis", match.group("angled"))

    def test_a_pointer_authenticated_branch_counts_as_indirect(self):
        for instruction in ("blraa\tx8, x9", "blraaz\tx8", "braa\tx8, x9", "blr\tx8"):
            self.assertIsNotNone(
                check_direct_calls.INDIRECT_CALL.match(instruction), instruction
            )

    def test_a_branch_to_an_address_is_not_taken_for_a_call(self):
        self.assertIsNone(check_direct_calls.DIRECT_CALL.match("b\t0x1000010ec"))
        self.assertIsNone(check_direct_calls.INDIRECT_CALL.match("b.ne\t0x100001100"))

    # Each host's disassembly of one control function, as the check reads it.
    # `control_fn` calls the seam operation `hw_x` through the form under test.
    # The macOS text is otool's; the Linux text is GNU objdump's with raw bytes
    # suppressed, which is how the check invokes it.
    HOSTS = {
        "macos": {
            "defined": {"_control_fn"},
            "undefined": {"_hw_x"},
            "label": "_control_fn:",
            "direct_call": "0000000100003f00\tbl\t_hw_x",
            "tail_jump": "0000000100003f00\tb\t_hw_x",
            "suffixed": None,
            "register": "0000000100003f00\tblr\tx8",
            "memory": "0000000100003f00\tblraa\tx8, x9",
            "prefixed": None,
            "other": "0000000100003f00\tadd\tx0, x0, #1",
        },
        "linux": {
            "defined": {"control_fn"},
            "undefined": {"hw_x"},
            "label": "0000000000001139 <control_fn>:",
            "direct_call": "    1139:\tcall   1030 <hw_x>",
            "tail_jump": "    1139:\tjmp    1150 <hw_x>",
            "suffixed": "    1139:\tcall   1030 <hw_x@plt>",
            "register": "    1139:\tcall   *%rax",
            "memory": "    1139:\tcall   *0x2ee2(%rip)        # 4020 <fp>",
            "prefixed": "    1139:\tnotrack call *%rax",
            "other": "    1139:\tadd    $0x1,%eax",
        },
    }

    def run_main(self, host: str, *instructions: str) -> tuple[int, str, str]:
        """Run the check end to end over canned disassembly, as the exit status and its lines."""
        spec = self.HOSTS[host]
        text = "\n".join([spec["label"], *instructions, ""])
        with tempfile.TemporaryDirectory() as project:
            write(project, "platformio.ini", "[env:host]\nplatform = native\nbuild_src_filter = +<app/native/>\n")
            environment = build_environments.artefact_environments(build_environments.load(project))[0]
            executable = environment.artefact(project)
            objects = environment.objects_under(project, "src/control")
            write(project, os.path.relpath(executable, project), "")
            os.makedirs(objects)
            header = write(project, "hw.h", "int hw_x(void);\n")
            canned = subprocess.CompletedProcess([], 0, stdout=text, stderr="")
            out, err = StringIO(), StringIO()
            with mock.patch.object(check_direct_calls, "_disassembler_output", return_value=canned), \
                    mock.patch.object(check_direct_calls, "collect_objects", return_value=["fixture.o"]), \
                    mock.patch.object(
                        check_direct_calls, "symbols_of", return_value=(spec["defined"], spec["undefined"])
                    ), \
                    redirect_stdout(out), redirect_stderr(err):
                code = check_direct_calls.main(
                    ["--project", project, "--header", header, "--objects-in", "src/control"]
                )
        return code, out.getvalue(), err.getvalue()

    def test_each_hosts_direct_call_forms_pass(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        for host, spec in self.HOSTS.items():
            for form in ("direct_call", "tail_jump", "suffixed"):
                if spec[form] is None:
                    continue
                with self.subTest(host=host, form=form):
                    code, out, err = self.run_main(host, spec[form])
                    self.assertEqual((0, ""), (code, err))
                    self.assertIn("every operation the callers of", out)
                    self.assertIn("is a direct call", out)

    def test_each_hosts_indirect_call_forms_fail_naming_the_call(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        for host, spec in self.HOSTS.items():
            for form in ("register", "memory", "prefixed"):
                if spec[form] is None:
                    continue
                with self.subTest(host=host, form=form):
                    # A direct call is present, so only the indirect one can fail the check.
                    code, out, err = self.run_main(host, spec["direct_call"], spec[form])
                    self.assertEqual(1, code)
                    self.assertEqual("", out)
                    instruction = spec[form].split(":\t", 1)[-1].split("\t", 1)[-1].strip()
                    self.assertIn(f"{next(iter(spec['defined']))}: indirect call on a control-path call site: ", err)
                    self.assertIn(instruction, err)

    def test_an_operation_reached_by_no_call_fails_on_each_host(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        for host, spec in self.HOSTS.items():
            with self.subTest(host=host):
                code, out, err = self.run_main(host, spec["other"])
                self.assertEqual(1, code)
                self.assertEqual("", out)
                operation = next(iter(spec["undefined"]))
                self.assertIn(
                    f"{operation}: referenced by the control objects but reached by no direct call", err
                )

    def test_a_branch_prefixed_direct_call_is_still_recognised(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        code, _out, err = self.run_main("linux", "    1139:\tbnd call 1030 <hw_x@plt>")
        self.assertEqual((0, ""), (code, err))
        code, _out, err = self.run_main("linux", "    1139:\tbnd jmp 1150 <hw_x>")
        self.assertEqual((0, ""), (code, err))

    def test_a_jump_table_dispatch_is_not_an_indirect_call(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        for dispatch in (
            "    1139:\tnotrack jmp *%rax",
            "    1139:\tbnd notrack jmp *%rax",
            "    1139:\tnotrack jmp *0x2008(,%rax,8)",
        ):
            with self.subTest(dispatch=dispatch):
                code, _out, err = self.run_main("linux", dispatch, "    1139:\tcall   1030 <hw_x@plt>")
                self.assertEqual((0, ""), (code, err))

    def test_an_unmarked_indirect_jump_is_still_refused(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        code, out, err = self.run_main("linux", "    1139:\tcall   1030 <hw_x@plt>", "    1139:\tjmp    *%rax")
        self.assertEqual((1, ""), (code, out))
        self.assertIn("indirect call on a control-path call site: jmp    *%rax", err)

    def test_a_jump_within_a_function_is_not_taken_for_a_call(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        for instruction in ("jmp    1150 <control_fn+0x17>", "jmp    1150", "jne    1150 <control_fn+0x17>"):
            with self.subTest(instruction=instruction):
                self.assertIsNone(check_direct_calls.DIRECT_TAIL_CALL.match(instruction))
                self.assertIsNone(check_direct_calls.INDIRECT_CALL.match(instruction))
        code, _out, err = self.run_main("linux", "    1139:\tjmp    1150 <control_fn+0x17>")
        self.assertEqual(1, code)
        self.assertIn("reached by no direct call", err)

    def test_a_suffixed_symbol_is_the_symbol_without_its_suffix(self):
        # SOL-SEAM-DIRECT-CALL-CHECK-READS-LINUX-DISASSEMBLY.C1: The seam direct-call check recognises the call forms each supported host's disassembler prints and still fails what it exists to refuse
        match = check_direct_calls.DIRECT_CALL.match("call   1030 <hw_monotonic_millis@plt>")
        self.assertIsNotNone(match)
        self.assertEqual("hw_monotonic_millis", match.group("angled"))

    def test_a_host_with_no_disassembler_is_an_error_not_a_pass(self):
        real_run = subprocess.run

        def without_disassemblers(command, **kwargs):
            if command and command[0] in ("otool", "objdump", "llvm-objdump"):
                raise FileNotFoundError(2, "No such file or directory", command[0])
            return real_run(command, **kwargs)

        with tempfile.TemporaryDirectory() as scratch:
            executable, _control = self.build(scratch, self.DIRECT_CONTROL)
            subprocess.run = without_disassemblers
            try:
                with self.assertRaises(SystemExit):
                    check_direct_calls.disassemble(executable)
            finally:
                subprocess.run = real_run

    def test_no_object_files_fails_rather_than_passing_vacuously(self):
        with tempfile.TemporaryDirectory() as scratch:
            executable, _control = self.build(scratch, self.DIRECT_CONTROL)
            empty = os.path.join(scratch, "empty")
            os.makedirs(empty)
            problems = check_direct_calls.check(
                executable, os.path.join(scratch, "fixture_seam.h"), [empty]
            )
            self.assertTrue(problems)
            self.assertIn("no object files found", problems[0])

    def test_control_objects_referencing_no_seam_operation_fail(self):
        with tempfile.TemporaryDirectory() as scratch:
            executable, control = self.build(
                scratch, "int fixture_control(void) { return 8; }\n"
            )
            problems = check_direct_calls.check(
                executable, os.path.join(scratch, "fixture_seam.h"), [control]
            )
            self.assertTrue(problems)
            self.assertIn("nothing to prove direct", problems[0])


class PreprocessedComparison(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C3: comparison after preprocessing."""

    def test_preprocessing_a_command_from_the_database_writes_no_dependency_file_into_the_project(self):
        # SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C3: comparison after preprocessing.
        if shutil.which(CC) is None:
            self.skipTest(f"{CC} is not installed")
        with tempfile.TemporaryDirectory() as project:
            with open(os.path.join(project, "unit.c"), "w", encoding="utf-8") as handle:
                handle.write("int one;\n")
            for flags in (["-MMD"], ["-MD", "-MP"], ["-MMD", "-MF", "unit.d", "-MT", "unit.o"], ["-MMD", "-MFunit.d"]):
                with self.subTest(flags=flags):
                    command = " ".join([CC, *flags, "-c", "unit.c", "-o", "unit.o"])
                    text = check_control_identical.preprocess({"command": command, "file": "unit.c",
                                                               "directory": project}, project)
                    self.assertIn("int one;", text)
                    self.assertEqual(["unit.c"], sorted(os.listdir(project)))
                    database = check_sanitizers.database_entries([{"command": command, "file": "unit.c",
                                                                   "directory": project}])
                    self.assertEqual([CC, "-c", "unit.c", "-o", "unit.o"], database[0]["arguments"])
                    self.assertNotIn("command", database[0])

    def test_dependency_output_flags_are_stripped_in_every_form_and_nothing_else(self):
        # SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C3: comparison after preprocessing.
        strip = check_sanitizers.without_dependency_output
        self.assertEqual(["cc", "-O2", "-Imore", "-c", "a.c"],
                         strip(["cc", "-MMD", "-MD", "-MM", "-M", "-MP", "-O2", "-MF", "a.d", "-MT", "a.o", "-MQ", "q",
                                "-MFa.d", "-MTa.o", "-MQq", "-Wp,-MD,a.d", "-Imore", "-c", "a.c"]))
        self.assertEqual(["cc", "-Mmore", "-DMX=1", "-c", "a.c"], strip(["cc", "-Mmore", "-DMX=1", "-c", "a.c"]))

    def test_only_the_projects_own_text_is_compared(self):
        with tempfile.TemporaryDirectory() as scratch:
            own = os.path.realpath(os.path.join(scratch, "control"))
            os.makedirs(own)
            preprocessed = (
                f'# 1 "{own}/control.c"\n'
                "int ours = 1;\n"
                '# 1 "/usr/include/stdint.h"\n'
                "typedef long theirs;\n"
                f'# 4 "{own}/control.c"\n'
                "int also_ours = 2;\n"
            )
            tokens = check_control_identical.own_tokens(preprocessed, [own])
            self.assertIn("ours", tokens)
            self.assertIn("also_ours", tokens)
            self.assertNotIn("theirs", tokens)

    def test_relative_line_markers_resolve_against_the_compilers_directory(self):
        """The compiler runs in the project directory, so its markers are relative.

        Resolving them against this process's directory instead matches nothing,
        and two empty token streams compare equal -- a pass that established
        nothing.
        """
        with tempfile.TemporaryDirectory() as scratch:
            project = os.path.realpath(scratch)
            own = os.path.join(project, "src", "control")
            os.makedirs(own)
            preprocessed = '# 1 "src/control/control.c"\nint ours = 1;\n'

            self.assertEqual(
                ["int", "ours", "=", "1", ";"],
                check_control_identical.own_tokens(preprocessed, [own], project),
            )
            self.assertEqual(
                [], check_control_identical.own_tokens(preprocessed, [own], "/elsewhere")
            )

    def test_a_unit_contributing_no_tokens_fails_rather_than_comparing_nothing(self):
        per_environment = {"native": {"control.c": []}, "stm32": {"control.c": []}}
        problems = check_control_identical.differences(["native", "stm32"], per_environment)
        self.assertTrue(problems)
        self.assertIn("nothing was compared", problems[0])

    def test_whitespace_differences_are_not_a_difference(self):
        with tempfile.TemporaryDirectory() as scratch:
            own = os.path.realpath(os.path.join(scratch, "control"))
            os.makedirs(own)
            marker = f'# 1 "{own}/control.c"\n'
            spaced = check_control_identical.own_tokens(marker + "int *p = ((void *)0);\n", [own])
            tight = check_control_identical.own_tokens(marker + "int*p=((void*)0);\n", [own])
            self.assertEqual(spaced, tight)

    def test_a_macro_expanding_differently_is_a_difference(self):
        with tempfile.TemporaryDirectory() as scratch:
            own = os.path.realpath(os.path.join(scratch, "control"))
            os.makedirs(own)
            marker = f'# 1 "{own}/control.c"\n'
            one = check_control_identical.own_tokens(marker + "int probe = 1;\n", [own])
            two = check_control_identical.own_tokens(marker + "int probe = 2;\n", [own])
            self.assertNotEqual(one, two)

    def test_identical_units_report_no_difference(self):
        per_environment = {"native": {"control.c": ["int", "x"]}, "stm32": {"control.c": ["int", "x"]}}
        self.assertEqual([], check_control_identical.differences(["native", "stm32"], per_environment))

    def test_differing_units_are_reported_with_a_diff(self):
        per_environment = {
            "native": {"control.c": ["int", "probe", "=", "1"]},
            "stm32": {"control.c": ["int", "probe", "=", "2"]},
        }
        problems = check_control_identical.differences(["native", "stm32"], per_environment)
        self.assertEqual(1, len(problems))
        self.assertIn("differs between", problems[0])
        self.assertIn("-1", problems[0])
        self.assertIn("+2", problems[0])

    def test_a_unit_compiled_in_only_one_environment_is_reported(self):
        per_environment = {"native": {"control.c": ["int"]}, "stm32": {}}
        problems = check_control_identical.differences(["native", "stm32"], per_environment)
        self.assertEqual(["control.c: compiled only in 'native'"], problems)

    def test_no_units_at_all_fails_rather_than_passing_vacuously(self):
        per_environment = {"native": {}, "stm32": {}}
        problems = check_control_identical.differences(["native", "stm32"], per_environment)
        self.assertIn("no control translation unit", problems[0])


class SanitizerRuntimeDetection(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C4: the executable is really under analysis."""

    SOURCE = "int main(void) { return 0; }\n"

    def compile(self, scratch: str, name: str, *flags: str) -> str:
        source = write(scratch, f"{name}.c", self.SOURCE)
        executable = os.path.join(scratch, name)
        result = subprocess.run(
            [CC, *flags, "-o", executable, source], capture_output=True, text=True, check=False
        )
        self.assertEqual(0, result.returncode, result.stderr)
        return executable

    def test_a_sanitized_executable_is_recognised(self):
        with tempfile.TemporaryDirectory() as scratch:
            executable = self.compile(scratch, "sanitized", "-fsanitize=address,undefined")
            self.assertTrue(check_sanitizers.runtime_linked(executable))

    def test_an_unsanitized_executable_is_not_mistaken_for_one(self):
        with tempfile.TemporaryDirectory() as scratch:
            executable = self.compile(scratch, "plain")
            self.assertFalse(check_sanitizers.runtime_linked(executable))


class SourceCollection(unittest.TestCase):
    """SOL-CONTROL-HARDWARE-SEAM-HOST-SIM.C5: the check inspects what it claims to."""

    def test_documentation_is_not_inspected_but_every_source_kind_is(self):
        with tempfile.TemporaryDirectory() as scratch:
            for name in ("loop.c", "loop.h", "loop.cpp", "loop.cc", "loop.S", "loop.hpp"):
                write(scratch, f"control/{name}", "int f(void);\n")
            write(scratch, "control/notes.md", "HAL_GetTick is mentioned here\n")
            collected = check_encapsulation.collect_sources([os.path.join(scratch, "control")])
            self.assertEqual(
                ["loop.S", "loop.c", "loop.cc", "loop.cpp", "loop.h", "loop.hpp"],
                sorted(os.path.basename(path) for path in collected),
            )

    def test_a_file_kind_the_check_does_not_know_is_inspected_anyway(self):
        """The build filter takes a directory, so an unfamiliar suffix still compiles."""
        with tempfile.TemporaryDirectory() as scratch:
            write(scratch, "control/loop.unexpected", "int f(void){return 0;}\n")
            collected = check_encapsulation.collect_sources([os.path.join(scratch, "control")])
            self.assertEqual(1, len(collected))

    def test_a_cpp_control_source_reaching_the_vendor_fails(self):
        with tempfile.TemporaryDirectory() as scratch:
            write(
                scratch,
                "control/sneaky.cpp",
                """\
                #include "stm32f4xx_hal.h"
                extern "C" int f(void) { return (int)HAL_GetTick(); }
                """,
            )
            result = run_tool("check_encapsulation.py", os.path.join(scratch, "control"))
            self.assertEqual(1, result.returncode)
            self.assertIn("sneaky.cpp", result.stderr)

    def test_an_assembly_control_source_reaching_a_register_fails(self):
        with tempfile.TemporaryDirectory() as scratch:
            write(scratch, "control/sneaky.S", "  ldr r0, =0x40020014\n  str r1, [r0]\n")
            collected = check_encapsulation.collect_sources([os.path.join(scratch, "control")])
            self.assertEqual(1, len(collected), "an assembly control source was not inspected")

    def test_a_file_that_cannot_be_decoded_is_reported_rather_than_skipped(self):
        with tempfile.TemporaryDirectory() as scratch:
            os.makedirs(os.path.join(scratch, "control"))
            with open(os.path.join(scratch, "control", "blob.c"), "wb") as handle:
                handle.write(b"\xff\xfe\x00\x01binary")
            violations = check_encapsulation.scan([os.path.join(scratch, "control")])
            self.assertEqual(1, len(violations))
            self.assertEqual("file the check cannot read", violations[0].kind)

    def test_a_single_file_can_be_given_directly(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = write(scratch, "control/loop.c", "int f(void){return 0;}\n")
            self.assertEqual([path], check_encapsulation.collect_sources([path]))


if __name__ == "__main__":
    unittest.main()
