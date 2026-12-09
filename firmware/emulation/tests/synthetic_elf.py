"""A small artefact of a test's own making, for the checks on what an artefact loads."""

import os
import re
import shutil
import subprocess
import tempfile
from unittest import mock


def synthetic_elf(test, segments):
    """A little-endian 32-bit ELF file with these (address, bytes) loadable segments."""
    header = bytearray(52)
    header[:6] = b"\x7fELF\x01\x01"
    header[0x1C:0x20] = (52).to_bytes(4, "little")
    header[0x2A:0x2C] = (32).to_bytes(2, "little")
    header[0x2C:0x2E] = len(segments).to_bytes(2, "little")
    offset = 52 + 32 * len(segments)
    table, body = b"", b""
    for address, contents in segments:
        words = (1, offset + len(body), address, address, len(contents), len(contents), 0, 1)
        table += b"".join(word.to_bytes(4, "little") for word in words)
        body += contents
    handle, path = tempfile.mkstemp(suffix=".elf")
    test.addCleanup(os.unlink, path)
    with os.fdopen(handle, "wb") as out:
        out.write(bytes(header) + table + body)
    return path


def run_over_a_large_artefact(test, tool, base, reads=None):
    """`tool.run` over an artefact larger than 128 KiB, with a stand-in emulator.

    The stand-in reports the image over the length the emulator script it is
    handed defines, or over `reads` bytes when given. Returns (findings, the artefact's bytes).
    """
    contents = b"\x5a" * 0x20000 + b"\x01\x02\x03\x04"
    path = synthetic_elf(test, [(base.FLASH_BASE, contents)])
    directory = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, directory, True)

    def emulator(command, **arguments):
        with open(command[-1], encoding="utf-8") as handle:
            defined = re.search(r'^python "IMAGE_LENGTH = (\d+)"$', handle.read(), re.M)
        length = reads or int(defined.group(1))
        return subprocess.CompletedProcess(command, 0, "EMU image %d %d %d\nEMU done\n" % (
            base.FLASH_BASE, length, base.fnv1a64(contents[:length])), "")

    tooling = {"emulator": "stand-in", "svd": "none"}
    with mock.patch.object(base, "BUILD_DIR", directory), \
            mock.patch.object(base, "TARGET_ARTEFACT", path), \
            mock.patch.object(base.provision, "ensure", return_value=tooling), \
            mock.patch.object(base.subprocess, "run", emulator):
        return tool.run(build=False), contents
