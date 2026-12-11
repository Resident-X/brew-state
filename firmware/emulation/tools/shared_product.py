"""Read a run or a build the products step built beforehand, when asked for it as declared.

A simulation run or a build that several test modules consume is a product
(firmware/tools/unit_products.py): declared once, built once before the modules
that consume it run, and read from there. This is how the tools that make those
runs and builds ask for one: a call that matches the product's declared build,
that is every argument at its default, reads the product; a call with any other
argument is a different run and is made here, never answered with a product built
with other arguments.
"""

import inspect
import os
import sys

FIRMWARE_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(FIRMWARE_DIR, "tools"))

import unit_products  # noqa: E402


def is_declared_build(build, arguments):
    """Whether a call of `build` with these arguments is the call the product declares."""
    defaults = {name: parameter.default
                for name, parameter in inspect.signature(build).parameters.items()
                if parameter.default is not inspect.Parameter.empty}
    if set(arguments) - set(defaults):
        return False
    return all(arguments.get(name, value) == value for name, value in defaults.items())


def obtain(name, build, arguments):
    """`build(**arguments)`, read from the product `name` when that is the declared call."""
    if is_declared_build(build, arguments):
        return unit_products.obtain(name, build)
    return build(**arguments)
