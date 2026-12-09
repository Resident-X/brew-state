#!/usr/bin/env python3
"""Build the products verification units consume, once each, before the units that consume them run.

A product is a shared, expensive output that several units consume: a build, or a
simulation run the emulation modules read. It is declared once, in a tier's
declaration file (unit_reads), with its own reads and tools and with how it is
built, a function of a repository module:

    products:
      simulation:closed-loop:
        build: {module: firmware/emulation/tools/run_closed_loop_check.py, call: run}
        paths: [...]

A unit obtains a product through obtain(), never by building it itself. When the
runner that runs the units has built the products first, it names the folder it
kept them in, in UNIT_PRODUCTS_DIR, and obtain() reads the product from there, so
the time the product took counts to the product and not to the setup of whichever
unit happened to ask first. A unit run on its own, with no such folder, builds the
product in its own process, as it would have before products existed.

Usage: unit_products.py --root DIR --folder DIR [--unit ID ...] [--product NAME ...]
builds the products the named units consume (and those products consume, first),
or the products named, into the folder; with neither it builds nothing and says so.
Each product's build time is printed and, when UNIT_OBSERVE_DIR names an
observation folder, recorded there beside the units' own.
Exit status: 0 when every product was built, 1 when one failed or a name is unknown.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import pickle
import re
import sys
import time
from typing import Callable, Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unit_observe  # noqa: E402

#: The variable naming the folder the runner kept the products in.
PRODUCTS_DIR = "UNIT_PRODUCTS_DIR"
#: What a product's observation is named: its name after this, as the judge reads it.
PRODUCT_UNIT = "product:"


def product_file(folder: str, name: str) -> str:
    """Where a product is kept in the folder: its name made safe as a file name."""
    return os.path.join(folder, re.sub(r"[^A-Za-z0-9_.-]", "_", name) + ".pickle")


def obtain(name: str, build: Callable[[], object]):
    """The product: read from the runner's folder when it was built there, else built here.

    A product built here is kept in the folder when one is named, so a second unit
    asking for it reads it rather than building it again.
    """
    folder = os.environ.get(PRODUCTS_DIR)
    if folder:
        kept = product_file(folder, name)
        if os.path.isfile(kept):
            with open(kept, "rb") as handle:
                return pickle.load(handle)
    value = build()
    if folder:
        os.makedirs(folder, exist_ok=True)
        _keep(folder, name, value)
    return value


def _keep(folder: str, name: str, value) -> None:
    kept = product_file(folder, name)
    staging = kept + ".partial"
    with open(staging, "wb") as handle:
        pickle.dump(value, handle, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(staging, kept)


def _builder(root: str, name: str, build: dict) -> Callable[[], object]:
    module_path = os.path.join(root, str(build.get("module", "")))
    function = str(build.get("call", ""))
    if not os.path.isfile(module_path) or not function:
        raise ValueError(f"product {name}: its build names no module and function ({build!r})")
    spec = importlib.util.spec_from_file_location(f"_product_{re.sub(r'[^A-Za-z0-9_]', '_', name)}", module_path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(module_path))
    spec.loader.exec_module(module)
    target = getattr(module, function)
    arguments = dict(build.get("arguments") or {})
    return lambda: target(**arguments)


def _forget_imported(before: set, root: str) -> None:
    """Drop the repository modules imported since `before`, so a product's build imports its helpers afresh.

    A helper that reads a file as it is imported is observed only while it is imported; one left in
    sys.modules by a previous product's build would hide that read from the next product's log.
    """
    prefix = os.path.realpath(root) + os.sep
    for name in [name for name in sys.modules if name not in before]:
        file = getattr(sys.modules[name], "__file__", None)
        if file and os.path.realpath(file).startswith(prefix):
            del sys.modules[name]


def order(catalogue, wanted: Sequence[str]) -> List[str]:
    """The products to build, each after the products it consumes, every one once."""
    done: List[str] = []

    def visit(name: str, chain: tuple) -> None:
        if name in done:
            return
        if name in chain:
            raise ValueError("products consume each other in a cycle: " + " -> ".join(chain + (name,)))
        product = catalogue.products.get(name)
        if product is None:
            raise ValueError(f"{name} names no declared product")
        for inner in product.declaration.products:
            visit(inner, chain + (name,))
        done.append(name)

    for name in wanted:
        visit(name, ())
    return done


def build_products(root: str, folder: str, names: Sequence[str], out=sys.stdout) -> int:
    """Build each product into the folder, in order, timing each; the exit status."""
    import unit_reads  # noqa: PLC0415

    catalogue = unit_reads.discover(root)
    try:
        ordered = order(catalogue, names)
    except ValueError as error:
        print(f"unit_products: FAILED: {error}", file=out)
        return 1
    os.makedirs(folder, exist_ok=True)
    os.environ[PRODUCTS_DIR] = folder
    baseline = set(sys.modules)
    for name in ordered:
        product = catalogue.products[name]
        if not product.build:
            print(f"unit_products: {name} is built by the units' own tasks, not here", file=out, flush=True)
            continue
        _forget_imported(baseline, root)
        started = time.monotonic()
        try:
            with unit_observe.observe_into(os.environ.get(unit_observe.OBSERVE_DIR), PRODUCT_UNIT + name):
                _keep(folder, name, _builder(root, name, product.build)())
        except Exception as error:  # noqa: BLE001 - a product that fails is named, whatever failed
            print(f"unit_products: FAILED: {name} could not be built: {error.__class__.__name__}: {error}",
                  file=out, flush=True)
            return 1
        seconds = time.monotonic() - started
        unit_observe.record_duration(PRODUCT_UNIT + name, seconds)
        print(f"unit_products: built {name} in {seconds:.1f}s", file=out, flush=True)
    return 0


def products_of(root: str, units: Sequence[str]) -> List[str]:
    """The products the units name directly, in the order first named."""
    import unit_reads  # noqa: PLC0415

    catalogue = unit_reads.discover(root)
    wanted: List[str] = []
    for unit in catalogue.units:
        if unit.id in units and unit.declaration is not None:
            wanted += [name for name in unit.declaration.products if name not in wanted]
    return wanted


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the repository root")
    parser.add_argument("--folder", required=True, help="the folder the products are kept in")
    parser.add_argument("--unit", action="append", default=[], help="build what this unit consumes")
    parser.add_argument("--product", action="append", default=[], help="build this product")
    arguments = parser.parse_args(argv)
    names = list(arguments.product) + products_of(arguments.root, arguments.unit)
    if not names:
        print("unit_products: no product is consumed by the units named, so none was built")
        return 0
    return build_products(os.path.abspath(arguments.root), os.path.abspath(arguments.folder), names)


if __name__ == "__main__":
    sys.exit(main())
