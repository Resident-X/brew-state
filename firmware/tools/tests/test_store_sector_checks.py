"""The build-time check that the store's sectors -- the calibration record's, the
fault log's two and the start log's two -- share no flash bank with the image, and
that the image carries the calibration write function.

The check reads a linked ELF image, so the cases here are synthetic images,
written byte by byte into a temporary directory: one laid out as the target's
linker script lays it out, which passes, and that same image with one thing
moved or taken away for each way the check exists to fail. The image this
project's build produces is not read here; the check runs against it in
`task fw:check`.
"""

from __future__ import annotations

import os
import struct
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

from plant_check_fixtures import run_check  # noqa: E402

SCRIPT = "check_store_sector.py"

SHF_WRITE, SHF_ALLOC, SHF_EXECINSTR = 0x1, 0x2, 0x4
SHT_PROGBITS, SHT_SYMTAB, SHT_STRTAB, SHT_NOBITS = 1, 2, 3, 8
STT_OBJECT, STT_FUNC, STT_NOTYPE = 1, 2, 0
SHN_ABS = 0xFFF1

BANK1 = 0x08000000
BANK2 = 0x08100000


UNIT_READS = {
    "paths": ["firmware/tools/check_store_sector.py"],
    "tools": ["python"],
}


def image(sections=None, segments=None, symbols=None):
    """The image as the target's linker script lays it out, with any part replaced.

    sections: [(name, type, flags, address, size)]
    segments: [(vaddr, paddr, filesz, memsz)]
    symbols:  [(name, value, size, type, section name or "ABS" or None)]
    """
    if sections is None:
        sections = [
            (".isr_vector", SHT_PROGBITS, SHF_ALLOC, BANK1, 0x298),
            (".text", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, BANK1 + 0x298, 0xC000),
            (".rodata", SHT_PROGBITS, SHF_ALLOC, BANK1 + 0xC298, 0xB000),
            (".data", SHT_PROGBITS, SHF_ALLOC | SHF_WRITE, 0x24000000, 0x200),
            (".bss", SHT_NOBITS, SHF_ALLOC | SHF_WRITE, 0x24000200, 0x1000),
        ]
    if segments is None:
        segments = [
            (BANK1, BANK1, 0x17298, 0x17298),
            (0x24000000, BANK1 + 0x17298, 0x200, 0x1200),
        ]
    if symbols is None:
        symbols = [
            ("__calibration_store_start", BANK2, 0, STT_NOTYPE, "ABS"),
            ("__calibration_store_end", BANK2 + 0x20000, 0, STT_NOTYPE, "ABS"),
            ("__fault_log_start", BANK2 + 0x20000, 0, STT_NOTYPE, "ABS"),
            ("__fault_log_end", BANK2 + 0x60000, 0, STT_NOTYPE, "ABS"),
            ("__start_log_start", BANK2 + 0x60000, 0, STT_NOTYPE, "ABS"),
            ("__start_log_end", BANK2 + 0xA0000, 0, STT_NOTYPE, "ABS"),
            ("mains_calibration_write", BANK1 + 0x1000 + 1, 0x80, STT_FUNC, ".text"),
        ]
    return build(sections, segments, symbols)


def build(sections, segments, symbols):
    names = [""] + [name for name, *_ in sections] + [".symtab", ".strtab", ".shstrtab"]
    shstrtab = b""
    name_at = {}
    for name in names:
        name_at[name] = len(shstrtab)
        shstrtab += name.encode() + b"\0"

    strtab = b"\0"
    index_of = {name: i + 1 for i, (name, *_) in enumerate(sections)}
    symtab = b"\0" * 16
    for name, value, size, kind, home in symbols:
        at = len(strtab)
        strtab += name.encode() + b"\0"
        shndx = SHN_ABS if home == "ABS" else (0 if home is None else index_of[home])
        symtab += struct.pack("<IIIBBH", at, value, size, (1 << 4) | kind, 0, shndx)

    header_size, ph_size, sh_size = 52, 32, 40
    phoff = header_size
    body_at = phoff + ph_size * len(segments)
    body = symtab + strtab + shstrtab
    symtab_at, strtab_at, shstrtab_at = body_at, body_at + len(symtab), body_at + len(symtab) + len(strtab)
    shoff = body_at + len(body)
    shoff += (-shoff) % 4

    count = len(sections) + 4
    header = b"\x7fELF" + bytes([1, 1, 1]) + b"\0" * 9
    header += struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, 0, phoff, shoff, 0, header_size, ph_size,
                          len(segments), sh_size, count, count - 1)

    program = b"".join(struct.pack("<IIIIIIII", 1, 0, v, p, f, m, 7, 4)
                       for v, p, f, m in segments)

    table = b"\0" * sh_size
    for name, kind, flags, address, size in sections:
        table += struct.pack("<IIIIIIIIII", name_at[name], kind, flags, address, 0, size, 0, 0, 4, 0)
    symtab_index = len(sections) + 1
    table += struct.pack("<IIIIIIIIII", name_at[".symtab"], SHT_SYMTAB, 0, 0, symtab_at,
                         len(symtab), symtab_index + 1, 1, 4, 16)
    table += struct.pack("<IIIIIIIIII", name_at[".strtab"], SHT_STRTAB, 0, 0, strtab_at,
                         len(strtab), 0, 0, 1, 0)
    table += struct.pack("<IIIIIIIIII", name_at[".shstrtab"], SHT_STRTAB, 0, 0, shstrtab_at,
                         len(shstrtab), 0, 0, 1, 0)

    blob = header + program + body
    blob += b"\0" * (shoff - len(blob))
    return blob + table


def regions(**replaced):
    """The default image's symbols with the named ones replaced by (value) or dropped (None)."""
    symbols = [
        ("__calibration_store_start", BANK2), ("__calibration_store_end", BANK2 + 0x20000),
        ("__fault_log_start", BANK2 + 0x20000), ("__fault_log_end", BANK2 + 0x60000),
        ("__start_log_start", BANK2 + 0x60000), ("__start_log_end", BANK2 + 0xA0000),
    ]
    given = [(name, replaced.get(name, value)) for name, value in symbols]
    return [(name, value, 0, STT_NOTYPE, "ABS") for name, value in given if value is not None] + [
        ("mains_calibration_write", BANK1 + 0x1001, 0x80, STT_FUNC, ".text")]


class StoreSectorCheck(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def check(self, blob):
        path = os.path.join(self.directory.name, "image.elf")
        with open(path, "wb") as handle:
            handle.write(blob)
        return run_check(SCRIPT, "--elf", path)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C5: A build-time check of the linked target image fails if the flash sector the store uses lies in a flash bank that holds any section of the image, or if the image does not contain the calibration write function the bring-up calls over the debug probe. Out of scope: the debug probe and its commands, which the bring-up carries.
    def test_an_image_in_bank_1_with_its_store_in_bank_2_and_the_write_function_passes(self):
        result = self.check(image())
        self.assertEqual(0, result.returncode, result.stderr)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C5: A build-time check of the linked target image fails if the flash sector the store uses lies in a flash bank that holds any section of the image, or if the image does not contain the calibration write function the bring-up calls over the debug probe. Out of scope: the debug probe and its commands, which the bring-up carries.
    def test_a_store_in_the_bank_the_image_is_in_fails(self):
        symbols = [
            ("__calibration_store_start", BANK1 + 0xE0000, 0, STT_NOTYPE, "ABS"),
            ("__calibration_store_end", BANK1 + 0x100000, 0, STT_NOTYPE, "ABS"),
            ("mains_calibration_write", BANK1 + 0x1001, 0x80, STT_FUNC, ".text"),
        ]
        result = self.check(image(symbols=symbols))
        self.assertEqual(1, result.returncode)
        self.assertIn("section .isr_vector", result.stderr)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C5: A build-time check of the linked target image fails if the flash sector the store uses lies in a flash bank that holds any section of the image, or if the image does not contain the calibration write function the bring-up calls over the debug probe. Out of scope: the debug probe and its commands, which the bring-up carries.
    def test_a_section_anywhere_in_the_stores_bank_fails_even_away_from_the_store(self):
        sections = [
            (".isr_vector", SHT_PROGBITS, SHF_ALLOC, BANK1, 0x298),
            (".text", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, BANK1 + 0x298, 0xC000),
            (".rodata", SHT_PROGBITS, SHF_ALLOC, BANK2 + 0x40000, 0x100),
        ]
        result = self.check(image(sections=sections))
        self.assertEqual(1, result.returncode)
        self.assertIn("section .rodata at 0x08140000", result.stderr)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C5: A build-time check of the linked target image fails if the flash sector the store uses lies in a flash bank that holds any section of the image, or if the image does not contain the calibration write function the bring-up calls over the debug probe. Out of scope: the debug probe and its commands, which the bring-up carries.
    def test_data_loaded_from_the_stores_bank_fails_though_it_runs_from_ram(self):
        segments = [
            (BANK1, BANK1, 0x17298, 0x17298),
            (0x24000000, BANK2 + 0x30000, 0x200, 0x1200),
        ]
        result = self.check(image(segments=segments))
        self.assertEqual(1, result.returncode)
        self.assertIn("segment loaded at 0x08130000", result.stderr)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C5: A build-time check of the linked target image fails if the flash sector the store uses lies in a flash bank that holds any section of the image, or if the image does not contain the calibration write function the bring-up calls over the debug probe. Out of scope: the debug probe and its commands, which the bring-up carries.
    def test_an_image_without_the_calibration_write_function_fails(self):
        symbols = [
            ("__calibration_store_start", BANK2, 0, STT_NOTYPE, "ABS"),
            ("__calibration_store_end", BANK2 + 0x20000, 0, STT_NOTYPE, "ABS"),
        ]
        result = self.check(image(symbols=symbols))
        self.assertEqual(1, result.returncode)
        self.assertIn("does not carry mains_calibration_write", result.stderr)

        # Named only as an undefined reference, or as data, it is not carried either.
        for entry in [("mains_calibration_write", 0, 0, STT_FUNC, None),
                      ("mains_calibration_write", 0x24000010, 4, STT_OBJECT, ".data"),
                      ("mains_calibration_write", BANK1 + 0x1001, 0, STT_FUNC, ".text")]:
            result = self.check(image(symbols=symbols + [entry]))
            self.assertEqual(1, result.returncode, entry)
            self.assertIn("mains_calibration_write", result.stderr)

    # SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C5: A build-time check of the linked target image fails if the flash sector the store uses lies in a flash bank that holds any section of the image, or if the image does not contain the calibration write function the bring-up calls over the debug probe. Out of scope: the debug probe and its commands, which the bring-up carries.
    def test_an_image_that_does_not_say_where_its_store_is_or_one_not_a_whole_sector_fails(self):
        write = ("mains_calibration_write", BANK1 + 0x1001, 0x80, STT_FUNC, ".text")
        result = self.check(image(symbols=[write]))
        self.assertEqual(1, result.returncode)
        self.assertIn("__calibration_store_start", result.stderr)

        half = [("__calibration_store_start", BANK2, 0, STT_NOTYPE, "ABS"),
                ("__calibration_store_end", BANK2 + 0x10000, 0, STT_NOTYPE, "ABS"), write]
        result = self.check(image(symbols=half))
        self.assertEqual(1, result.returncode)
        self.assertIn("not one whole 128 Kbyte sector", result.stderr)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log.
    def test_a_log_symbol_the_image_does_not_give_fails_naming_it(self):
        for name in ("__fault_log_start", "__fault_log_end", "__start_log_start",
                     "__start_log_end"):
            with self.subTest(name=name):
                result = self.check(image(symbols=regions(**{name: None})))
                self.assertEqual(1, result.returncode)
                self.assertIn("gives no %s" % name, result.stderr)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log.
    def test_a_log_that_is_not_two_whole_sectors_fails(self):
        for replaced, expected in (
                ({"__fault_log_end": BANK2 + 0x40000}, "fault log 0x08120000..0x08140000 is not 2 whole 128 Kbyte sectors"),
                ({"__start_log_end": BANK2 + 0xE0000}, "start log 0x08160000..0x081E0000 is not 2 whole 128 Kbyte sectors"),
                ({"__fault_log_start": BANK2 + 0x30000, "__fault_log_end": BANK2 + 0x70000,
                  "__start_log_start": BANK2 + 0x70000, "__start_log_end": BANK2 + 0xB0000},
                 "is not 2 whole 128 Kbyte sectors")):
            with self.subTest(expected=expected):
                result = self.check(image(symbols=regions(**replaced)))
                self.assertEqual(1, result.returncode)
                self.assertIn(expected, result.stderr)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log.
    def test_regions_that_overlap_or_lie_in_different_banks_fail(self):
        result = self.check(image(symbols=regions(__start_log_start=BANK2 + 0x40000,
                                                  __start_log_end=BANK2 + 0x80000)))
        self.assertEqual(1, result.returncode)
        self.assertIn("start log 0x08140000..0x08180000 overlaps the fault log", result.stderr)

        result = self.check(image(symbols=regions(__fault_log_start=BANK1 + 0xC0000,
                                                  __fault_log_end=BANK1 + 0x100000)))
        self.assertEqual(1, result.returncode)
        self.assertIn("not all in one flash bank", result.stderr)

    # SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log.
    def test_a_section_inside_a_log_sector_fails(self):
        for address in (BANK2 + 0x20000, BANK2 + 0x7F000, BANK2 + 0x9FFE0):
            with self.subTest(address=hex(address)):
                sections = [
                    (".isr_vector", SHT_PROGBITS, SHF_ALLOC, BANK1, 0x298),
                    (".text", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, BANK1 + 0x298, 0xC000),
                    (".rodata", SHT_PROGBITS, SHF_ALLOC, address, 0x20),
                ]
                result = self.check(image(sections=sections))
                self.assertEqual(1, result.returncode)
                self.assertIn("section .rodata at 0x%08X" % address, result.stderr)

    def test_a_file_that_is_not_an_elf_image_cannot_be_inspected(self):
        result = self.check(b"not an image")
        self.assertEqual(2, result.returncode)


if __name__ == "__main__":
    unittest.main()
