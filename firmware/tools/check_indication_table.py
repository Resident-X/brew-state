#!/usr/bin/env python3
"""Refuse an indication table the loader the machine runs would refuse.

The indication table is text, so no compile-time assertion can hold it, and a
second reader of it written here would sooner or later admit a slightly
different table than the one the machine loads. So this reads it with no
reader of its own: it compiles the one C loader, src/panel/indication_declaration.c,
for the host, beside a few lines of C that hand it the file and print what it
says, and runs that on the table. Whatever the loader refuses, this refuses,
for the reason the loader gives.

It runs inside every build that embeds the table, before anything is compiled
(pio_embed_description.py runs it for each embedding that names it), so a
builder who edits the table and builds or uploads is stopped by the build
itself, with the reason printed, rather than by a machine that halts at
start-up saying nothing anybody can read.

A host C compiler is already needed by every build here: the seam checks
compile the hardware seam's header with it. When none is found the build is
refused, naming the compiler looked for, rather than the check being skipped:
a check that steps aside when it cannot run is a table that reaches the
machine unread.

Usage: check_indication_table.py --table <file> [--cc clang]

--file is accepted for --table: it is how the embedding script hands any
content check the file it embeds.

Exits 0 when the loader admits the table, 1 when it refuses it (printing the
reason), 2 when the table cannot be read or the loader cannot be compiled or
run (printing why).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

#: The firmware project this script belongs to, found from the script itself
#: rather than from the build that runs it, so the loader compiled is always
#: this project's own, whichever project directory the build was started in.
FIRMWARE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

#: The loader. The one parser of the table.
LOADER = os.path.join(FIRMWARE, "src", "panel", "indication_declaration.c")

#: Where its header and the headers it includes are.
INCLUDE = os.path.join(FIRMWARE, "include")

#: What this prints before the loader's own reason, so a build log says which
#: check stopped it.
PREFIX = "check_indication_table"

#: The few lines handing the loader a file. Nothing in it reads the table.
DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>

#include "indication_declaration.h"

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: driver <table>\n");
        return 2;
    }
    FILE *handle = fopen(argv[1], "rb");
    if (handle == NULL) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 2;
    }
    if (fseek(handle, 0L, SEEK_END) != 0) {
        fclose(handle);
        return 2;
    }
    const long size = ftell(handle);
    if (size < 0L || fseek(handle, 0L, SEEK_SET) != 0) {
        fclose(handle);
        return 2;
    }
    char *text = malloc((size_t)size + 1u);
    if (text == NULL) {
        fclose(handle);
        return 2;
    }
    const size_t length = fread(text, 1u, (size_t)size, handle);
    fclose(handle);
    text[length] = '\0';

    static indication_table_t table;
    indication_declaration_error_t error;
    const int admitted = indication_declaration_load(text, length, &table, &error);
    free(text);

    char reason[512];
    indication_declaration_describe(&error, reason, sizeof(reason));
    if (!admitted) {
        printf("%s\n", reason);
        return 1;
    }
    return 0;
}
"""


def check(table: str, compiler: str) -> tuple[int, str]:
    """(exit status, what to print) for one table."""
    if not os.path.isfile(table):
        return 2, f"{PREFIX}: no indication table at {table}"

    found = shutil.which(compiler)
    if found is None:
        return 2, (
            f"{PREFIX}: no host C compiler '{compiler}' was found (set CC to one), so the "
            f"indication table {table} cannot be read by the loader the machine runs and the "
            "build is refused rather than built unchecked"
        )

    loader = LOADER
    if not os.path.isfile(loader):
        return 2, f"{PREFIX}: no loader at {loader}, so the indication table cannot be read"

    with tempfile.TemporaryDirectory() as scratch:
        driver = os.path.join(scratch, "driver.c")
        with open(driver, "w", encoding="utf-8") as handle:
            handle.write(DRIVER)
        program = os.path.join(scratch, "driver")
        compiled = subprocess.run(
            [
                found,
                "-std=c11",
                "-I",
                INCLUDE,
                driver,
                loader,
                "-o",
                program,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if compiled.returncode != 0:
            return 2, (
                f"{PREFIX}: {compiler} could not compile the indication table's loader for the "
                f"host, so {table} cannot be read and the build is refused:\n"
                f"{(compiled.stderr or compiled.stdout).strip()}"
            )

        ran = subprocess.run([program, table], capture_output=True, text=True, check=False)

    said = (ran.stdout or ran.stderr).strip()
    if ran.returncode == 0:
        return 0, f"{PREFIX}: {table} is admitted by the loader the machine runs"
    if ran.returncode == 1 and said:
        return 1, f"{PREFIX}: {table}: {said}"
    return 2, (
        f"{PREFIX}: the loader stopped on {table} without saying why (exit {ran.returncode})"
        + (f": {said}" if said else "")
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--table", "--file", dest="table", required=True, help="the indication table to read"
    )
    parser.add_argument("--cc", default=os.environ.get("CC", "clang"), help="host C compiler")
    args = parser.parse_args(argv)

    status, message = check(args.table, args.cc)
    print(message, file=sys.stdout if status == 0 else sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
