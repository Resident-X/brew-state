#!/usr/bin/env python3
"""Fail when the linked target image shares a flash bank with its store sector,
or does not carry the calibration write function.

The hardware seam keeps its non-volatile records in one flash sector held back
from the image. Erasing a sector stalls reads of the whole bank it is in until
the erase ends, up to seconds, so the sector has to lie in a bank that holds no
part of the image: otherwise the control step, or an interrupt it relies on,
waits on the erase. And the builder calls the calibration write function over the
debug probe at bring-up, which nothing in the image calls, so an image the linker
had stripped it from would leave the bench with no way to store a calibration.

Both are read out of the linked image itself, an ELF file, with nothing but this
script: the store's bounds from the symbols the linker script gives it, the
image's placement from its allocated sections and its loadable segments --
segments by load address as well as run address, since initialised data runs
from RAM but is loaded from flash -- and the write function from the symbol
table.

Checked, each failure naming what it found:

  * the store's bounds are given, as the two symbols below, and are one whole
    sector of the part's flash, inside one bank;
  * no allocated section, and no loadable segment by run or load address, lies
    in any part of the bank the store is in;
  * the write function is a defined function of non-zero size inside an
    executable section of the image.

Exit status: 0 when the image passes, 1 when it does not, 2 when the file cannot
be read as a 32-bit little-endian ELF file.

Usage: check_store_sector.py --elf <path>
"""

from __future__ import annotations

import argparse
import struct
import sys

#: The part's flash: two banks of 1 Mbyte, in sectors of 128 Kbyte.
FLASH_BANKS = ((0x08000000, 0x08100000), (0x08100000, 0x08200000))
SECTOR_BYTES = 0x20000

#: The symbols the linker script gives the store's bounds as.
STORE_START = "__calibration_store_start"
STORE_END = "__calibration_store_end"

#: The function the builder calls over the debug probe.
WRITE_FUNCTION = "mains_calibration_write"

SHF_ALLOC = 0x2
SHF_EXECINSTR = 0x4
SHT_SYMTAB = 2
SHT_NOBITS = 8
PT_LOAD = 1
STT_FUNC = 2
SHN_UNDEF = 0
SHN_ABS = 0xFFF1


class Unreadable(Exception):
    """The file is not one this check can read."""


def read_elf(path):
    """{"sections": [...], "segments": [...], "symbols": {name: (value, size, type, section)}}."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as error:
        raise Unreadable("%s cannot be read: %s" % (path, error))
    if data[:4] != b"\x7fELF" or len(data) < 52:
        raise Unreadable("%s is not an ELF file" % path)
    if data[4] != 1 or data[5] != 1:
        raise Unreadable("%s is not a 32-bit little-endian ELF file" % path)

    (phoff, shoff) = struct.unpack_from("<II", data, 0x1C)
    (phentsize, phnum, shentsize, shnum, shstrndx) = struct.unpack_from("<HHHHH", data, 0x2A)

    def section(index):
        if shoff + (index + 1) * shentsize > len(data):
            raise Unreadable("%s: section header %d lies past the end of the file" % (path, index))
        name, kind, flags, address, offset, size, link, _, _, entsize = struct.unpack_from(
            "<IIIIIIIIII", data, shoff + index * shentsize)
        return {"name_offset": name, "type": kind, "flags": flags, "address": address,
                "offset": offset, "size": size, "link": link, "entsize": entsize}

    sections = [section(index) for index in range(shnum)]
    if shstrndx >= len(sections):
        raise Unreadable("%s names no section name table" % path)
    names = sections[shstrndx]

    def string(table, offset):
        start = table["offset"] + offset
        end = data.find(b"\0", start)
        if end < 0:
            raise Unreadable("%s: an unterminated name" % path)
        return data[start:end].decode("utf-8", "replace")

    for entry in sections:
        entry["name"] = string(names, entry["name_offset"])

    segments = []
    for index in range(phnum):
        kind, offset, vaddr, paddr, filesz, memsz, flags, _ = struct.unpack_from(
            "<IIIIIIII", data, phoff + index * phentsize)
        segments.append({"type": kind, "vaddr": vaddr, "paddr": paddr, "filesz": filesz,
                         "memsz": memsz})

    symbols = {}
    for table in sections:
        if table["type"] != SHT_SYMTAB or table["entsize"] == 0:
            continue
        strings = sections[table["link"]]
        for at in range(table["offset"], table["offset"] + table["size"], table["entsize"]):
            name, value, size, info, _, shndx = struct.unpack_from("<IIIBBH", data, at)
            symbols[string(strings, name)] = (value, size, info & 0xF, shndx)
    return {"sections": sections, "segments": segments, "symbols": symbols}


def bank_of(address):
    for bank in FLASH_BANKS:
        if bank[0] <= address < bank[1]:
            return bank
    return None


def overlaps(start, length, bank):
    return length > 0 and start < bank[1] and start + length > bank[0]


def findings(image):
    """Every way the image fails, as sentences; none when it passes."""
    found = []
    symbols = image["symbols"]

    bounds = []
    for name in (STORE_START, STORE_END):
        if name not in symbols or symbols[name][3] == SHN_UNDEF:
            found.append("the image gives no %s, so where its store is cannot be told" % name)
        else:
            bounds.append(symbols[name][0])

    bank = None
    if len(bounds) == 2:
        start, end = bounds
        bank = bank_of(start)
        if bank is None:
            found.append("the store at 0x%08X is not in the part's flash" % start)
        elif end - start != SECTOR_BYTES or (start - bank[0]) % SECTOR_BYTES != 0:
            found.append("the store 0x%08X..0x%08X is not one whole %d Kbyte sector"
                         % (start, end, SECTOR_BYTES // 1024))
            bank = bank if end <= bank[1] else None
        elif end > bank[1]:
            found.append("the store 0x%08X..0x%08X runs past the end of its bank" % (start, end))

    if bank is not None:
        for section in image["sections"]:
            if section["flags"] & SHF_ALLOC and overlaps(section["address"], section["size"], bank):
                found.append("section %s at 0x%08X lies in the flash bank 0x%08X..0x%08X the "
                             "store is in" % (section["name"], section["address"], *bank))
        for segment in image["segments"]:
            if segment["type"] != PT_LOAD:
                continue
            if overlaps(segment["paddr"], segment["filesz"], bank):
                found.append("a segment loaded at 0x%08X lies in the flash bank 0x%08X..0x%08X "
                             "the store is in" % (segment["paddr"], *bank))
            if overlaps(segment["vaddr"], segment["memsz"], bank):
                found.append("a segment running at 0x%08X lies in the flash bank "
                             "0x%08X..0x%08X the store is in" % (segment["vaddr"], *bank))

    function = symbols.get(WRITE_FUNCTION)
    if function is None or function[3] in (SHN_UNDEF, SHN_ABS):
        found.append("the image does not carry %s, which the builder calls over the debug probe"
                     % WRITE_FUNCTION)
    else:
        value, size, kind, shndx = function
        address = value & ~1
        sections = image["sections"]
        home = sections[shndx] if shndx < len(sections) else None
        if kind != STT_FUNC or size == 0:
            found.append("%s is in the image but is not a function with a body" % WRITE_FUNCTION)
        elif (home is None or not home["flags"] & SHF_EXECINSTR or home["type"] == SHT_NOBITS
              or not home["address"] <= address < home["address"] + home["size"]):
            found.append("%s is in the image but not inside its code" % WRITE_FUNCTION)
    return found


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--elf", required=True)
    arguments = parser.parse_args(argv)
    try:
        image = read_elf(arguments.elf)
    except Unreadable as error:
        print("check_store_sector: %s" % error, file=sys.stderr)
        return 2
    found = findings(image)
    for sentence in found:
        print("check_store_sector: %s: %s" % (arguments.elf, sentence), file=sys.stderr)
    if found:
        return 1
    print("check_store_sector: the store sector shares no bank with the image, and the image "
          "carries %s" % WRITE_FUNCTION)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
