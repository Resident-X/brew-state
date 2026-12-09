"""The lid's cutting stage runs under a stated wall-clock bound: a cut that does not finish is refused, naming the skin, the edge land and the bound."""

import multiprocessing
import os
import subprocess
import sys
import time

import pytest

CASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CASE_DIR)
import case  # noqa: E402,I001  (build123d before vtk)
import solids  # noqa: E402
from core import OutlineRefused  # noqa: E402

UNIT_READS = {
    "paths": [
        "hardware/sunbeam-em7000/heater-wall-board/case/params.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pcb",
        "hardware/sunbeam-em7000/heater-wall-board/heater-wall-board.kicad_pro",
        "hardware/sunbeam-em7000/heater-wall-board/separation-basis.yaml",
        "hardware/sunbeam-em7000/heater-wall-board/case/staircase-logo.svg",
        "hardware/sunbeam-em7000/heater-wall-board/case/board-model/heater-wall-board.step",
        "hardware/sunbeam-em7000/heater-wall-board/case/board-model/heater-wall-board.json",
        "hardware/tools/board_geometr?.py",
        "hardware/tools/sexp?.py",
    ],
    "tools": ["python", "cad-python"],
}


class _Spy(subprocess.Popen):
    """Popen that remembers every child started through it."""
    started = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _Spy.started.append(self)


@pytest.fixture
def children(monkeypatch):
    _Spy.started = []
    monkeypatch.setattr(solids.subprocess, "Popen", _Spy)
    return _Spy.started


def _gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _small_cut(bound_s):
    block = solids.box(0, 10, 0, 10, 0, 10)
    return solids.cut_bounded(block, [(False, [solids.cyl_z(5, 5, -1, 11, 2)]), (True, [solids.box(0, 2, 0, 2, -1, 11)])], bound_s)


def _build_in_worker(overrides):
    """Runs in a daemonic pool worker, as the checks' builds do."""
    try:
        m = case.build(overrides, ("single",))
    except OutlineRefused as exc:
        return "refused", str(exc)
    return "built", m.parts["lid_single"].volume


def test_the_nominal_lid_cuts_within_the_stated_bound_and_the_bound_carries_its_source(monkeypatch):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, and its source states the multiplier applied. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) and the slice summaries are byte-identical to the committed ones. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    durations = []
    real = case.cut_bounded

    def timed(shape, steps, bound_s):
        start = time.monotonic()
        try:
            return real(shape, steps, bound_s)
        finally:
            durations.append(time.monotonic() - start)

    monkeypatch.setattr(case, "cut_bounded", timed)
    m = case.build({}, ("single",))
    entry = m.P.entry("lid.cut_bound_s")
    assert isinstance(entry["source"], str) and "multiplier" in entry["source"] and "pool workers" in entry["source"]
    assert len(durations) == 1 and 0 < durations[0] < entry["value"]
    assert m.parts["lid_single"].volume > 0


def test_the_bounded_cut_returns_the_cut_shape_and_a_deadline_ends_its_child(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, and its source states the multiplier applied. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) and the slice summaries are byte-identical to the committed ones. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    cut = _small_cut(120.0)
    assert cut.volume == pytest.approx(1000 - 3.141592653589793 * 4 * 10 - 2 * 2 * 10 + 0.0, abs=2.0)
    assert len(children) == 1 and children[0].returncode == 0
    with pytest.raises(solids.CutDeadline) as caught:
        _small_cut(0.05)
    assert caught.value.bound_s == 0.05
    assert len(children) == 2 and children[1].returncode is not None and _gone(children[1].pid)


def test_a_lid_whose_cutting_passes_the_bound_is_refused_naming_the_skin_the_edge_land_and_the_bound(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, and its source states the multiplier applied. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) and the slice summaries are byte-identical to the committed ones. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    with pytest.raises(OutlineRefused) as caught:
        case.build({"lid.cut_bound_s": 0.5}, ("single",))
    text = str(caught.value)
    assert "flow skin" in text and "bound of 0.5 s" in text and "edge land at 1 mm" in text
    assert children and all(c.returncode is not None and _gone(c.pid) for c in children)


def test_the_bounded_build_works_from_inside_a_pool_worker():
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, and its source states the multiplier applied. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) and the slice summaries are byte-identical to the committed ones. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        kind, volume = pool.apply(_build_in_worker, ({},))
        refused_kind, text = pool.apply(_build_in_worker, ({"lid.cut_bound_s": 0.5},))
    assert kind == "built" and volume > 0
    assert refused_kind == "refused" and "bound of 0.5 s" in text


@pytest.mark.heavy
def test_a_lid_at_the_long_edge_land_is_refused_at_the_bound_and_its_child_is_ended(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, and its source states the multiplier applied. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) and the slice summaries are byte-identical to the committed ones. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    nominal = case.build({}, ("single",))
    long_land = nominal.skin.block(nominal.core)["to_chamfer_mm"] + 0.5
    assert 4.1 < long_land < 4.25
    bound = nominal.P("lid.cut_bound_s")
    children.clear()
    start = time.monotonic()
    with pytest.raises(OutlineRefused) as caught:
        case.build({"skins.flow.lines.edge_land_mm": long_land}, ("single",))
    elapsed = time.monotonic() - start
    text = str(caught.value)
    assert "flow skin" in text and f"bound of {bound:g} s" in text and f"edge land at {long_land:g} mm" in text
    assert elapsed < bound + 60
    assert len(children) == 1 and children[0].returncode is not None and _gone(children[0].pid)
