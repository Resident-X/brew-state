"""Have the compiler write, beside each object, the files of the project it was compiled from.

`-MMD` makes the compiler write a `.d` file next to each object it builds,
listing every header and source that object depended on outside the system's
own. The complete verification holds that list to what each build is declared to
read (firmware/tools/unit_reads_check.py), so a build that started including a
file nothing declares fails the night it is merged. It changes no object the
compiler writes.

It is added here rather than to the shared build flags because those flags are
read and reused by checks and tests that compile single files to nowhere, where
a dependency file would have nowhere to go.
"""

Import("env")  # noqa: F821 -- injected by SCons

env.Append(CCFLAGS=["-MMD"])  # noqa: F821
