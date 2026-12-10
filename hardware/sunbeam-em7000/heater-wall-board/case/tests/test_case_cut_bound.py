"""The lid's cutting stage runs under a stated wall-clock bound: a cut that does not finish is refused, naming the skin, the edge land and the bound."""

import math
import multiprocessing
import os
import signal
import stat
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
        "hardware/sunbeam-em7000/heater-wall-board/case/*",
        "hardware/sunbeam-em7000/heater-wall-board/case/tests/*",
        # The print files the build is held byte-identical to.
        "hardware/sunbeam-em7000/heater-wall-board/case/out/*.print.stl",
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


_WORKER_WAIT_S = 600


class _Sleeper(solids.Polyhedron):
    """A tool recipe whose unpickling, in the cutting child, sleeps: a cut that does not return."""

    def __reduce__(self):
        return (eval, ("__import__('time').sleep(600)",))


def _sleeper():
    return object.__new__(_Sleeper)


def _stuck_cut(bound_s):
    """Runs in a pool worker: a cut that never returns, under `bound_s`."""
    return solids.cut_bounded(solids.box(0, 10, 0, 10, 0, 10), [(False, [_sleeper()])], bound_s)


def _fake_python(tmp_path, body):
    script = tmp_path / "fake-python"
    script.write_text("#!/bin/sh\n" + body + "\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return str(script)


def _child_pids_of(parent):
    out = subprocess.run(["ps", "-axo", "pid=,ppid=,args="], capture_output=True, text=True, check=True).stdout
    found = []
    for line in out.splitlines():
        pid, ppid, args = line.split(None, 2)
        if int(ppid) == parent and "solids" in args:
            found.append(int(pid))
    return found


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
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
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
    assert "hosted Linux runner" in entry["source"], "the bound's source names the platform it was measured on"
    assert len(durations) == 1 and 0 < durations[0] < entry["value"]
    assert m.parts["lid_single"].volume > 0


def test_the_bounded_cut_returns_the_cut_shape_and_a_deadline_ends_its_child(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    cut = _small_cut(120.0)
    assert cut.volume == pytest.approx(1000 - 3.141592653589793 * 4 * 10 - 2 * 2 * 10 + 0.0, abs=2.0)
    assert len(children) == 1 and children[0].returncode == 0
    with pytest.raises(solids.CutDeadline) as caught:
        _small_cut(0.05)
    assert caught.value.bound_s == 0.05
    assert len(children) == 2 and children[1].returncode is not None and _gone(children[1].pid)


def test_a_lid_whose_cutting_passes_the_bound_is_refused_naming_the_skin_the_edge_land_and_the_bound(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    with pytest.raises(OutlineRefused) as caught:
        case.build({"lid.cut_bound_s": 0.5}, ("single",))
    text = str(caught.value)
    assert "flow skin" in text and "bound of 0.5 s" in text and "edge land at 1 mm" in text
    assert children and all(c.returncode is not None and _gone(c.pid) for c in children)


def test_the_bounded_build_works_from_inside_a_pool_worker():
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        kind, volume = pool.apply_async(_build_in_worker, ({},)).get(timeout=_WORKER_WAIT_S)
        refused_kind, text = pool.apply_async(_build_in_worker, ({"lid.cut_bound_s": 0.5},)).get(timeout=_WORKER_WAIT_S)
    assert kind == "built" and volume > 0
    assert refused_kind == "refused" and "bound of 0.5 s" in text


def test_a_bound_that_is_not_a_finite_positive_number_is_refused_naming_it_and_the_parameter(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    for bad in (None, math.inf, -math.inf, math.nan, 0, -3, 0.0, "60", True):
        with pytest.raises(OutlineRefused) as caught:
            _small_cut(bad)
        assert "lid.cut_bound_s" in str(caught.value) and repr(bad) in str(caught.value)
    assert children == []


def test_a_cutting_child_that_exits_with_a_failure_raises_naming_its_last_error_line(monkeypatch, tmp_path):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    monkeypatch.setattr(sys, "executable", _fake_python(tmp_path, "echo first >&2; echo kaboom >&2; exit 3"))
    with pytest.raises(RuntimeError, match=r"status 3: kaboom"):
        _small_cut(60)


def test_a_cutting_child_that_exits_cleanly_without_a_shape_raises_saying_it_produced_no_shape(monkeypatch, tmp_path):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    monkeypatch.setattr(sys, "executable", _fake_python(tmp_path, "exit 0"))
    with pytest.raises(RuntimeError, match="the cutting child produced no shape"):
        _small_cut(60)


def test_an_interrupted_wait_kills_and_reaps_the_cutting_child(monkeypatch):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    started = []

    class _Interrupted(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            started.append(self)
            self.raised = False

        def communicate(self, *args, **kwargs):
            if not self.raised:
                self.raised = True
                raise KeyboardInterrupt
            return super().communicate(*args, **kwargs)

    monkeypatch.setattr(solids.subprocess, "Popen", _Interrupted)
    with pytest.raises(KeyboardInterrupt):
        _stuck_cut(120)
    assert len(started) == 1 and started[0].returncode == -signal.SIGKILL and _gone(started[0].pid)


def test_a_cutting_child_ends_itself_within_the_bound_plus_grace_when_its_pool_worker_is_killed():
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    bound = 3
    ctx = multiprocessing.get_context("spawn")
    pool = ctx.Pool(1)
    try:
        worker = pool._pool[0].pid
        pool.apply_async(_stuck_cut, (bound,))
        deadline = time.monotonic() + 120
        kids = []
        while not kids and time.monotonic() < deadline:
            time.sleep(0.2)
            kids = _child_pids_of(worker)
        assert kids, "the cutting child never started"
        os.kill(worker, signal.SIGKILL)
        killed_at = time.monotonic()
        limit = killed_at + bound + solids.CHILD_GRACE_S + 5
        while not all(_gone(k) for k in kids) and time.monotonic() < limit:
            time.sleep(0.2)
        assert all(_gone(k) for k in kids), "the cutting child outlived its killed parent"
    finally:
        pool.terminate()
        for k in _child_pids_of(os.getpid()):
            os.kill(k, signal.SIGKILL)


@pytest.mark.heavy
def test_a_lid_at_the_long_edge_land_is_refused_at_the_bound_and_its_child_is_ended(children):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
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


def _build_into(out):
    """Builds the case's outputs through the shipped entry point, `python case.py --out <out>`."""
    subprocess.run([sys.executable, os.path.join(CASE_DIR, "case.py"), "--out", out], check=True, capture_output=True, text=True, cwd=CASE_DIR)
    return {name: open(os.path.join(out, name), "rb").read() for name in sorted(os.listdir(out))}


@pytest.fixture(scope="module")
def two_builds(tmp_path_factory):
    return _build_into(str(tmp_path_factory.mktemp("first"))), _build_into(str(tmp_path_factory.mktemp("second")))


def test_a_repeated_build_reproduces_the_lid_swap_file_and_the_3mf_files_byte_for_byte(two_builds):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    first, second = two_builds
    named = [n for n in first if n.endswith(".3mf") or n.startswith("lid_swap.")]
    assert {"case-single.3mf", "case-two.3mf", "lid_swap.stl"} <= set(named)
    assert set(first) == set(second)
    # STEP files carry the export's wall-clock second in their header and are not committed outputs
    assert [n for n in first if not n.endswith(".step") and first[n] != second[n]] == []


def test_the_print_files_of_a_build_are_byte_identical_to_the_committed_ones(two_builds):
# SOL-CASE-SKIN-FIT-STOPS-AT-A-STATED-BOUND.C1: The case build refuses, rather than running on, a lid whose solid cutting exceeds the wall-clock bound the case's parameters state with a source, and the refusal names the skin, the edge land in force and the bound. The cutting runs in a child process started with subprocess running a module entry point, under a deadline, so the bound holds against a native call that does not return and the build works from inside a pool worker. The bound is measured for the cutting stage, child start-up included, under the load of the suite's pool workers, on the hosted runner the nightly verification uses, and its source states the multiplier applied and the platform it was measured on. The bound is measured on the nominal build, and the nominal case builds within it, and an edge land of 4.17 mm, the far-end block's distance to the chamfer plus 0.5 mm, which ran for over eleven minutes before, is refused at the bound. No cutting child outlives the refusal, and a test shows the child ended. The refusal test at 4.17 mm carries the heavy marker, and the comment in the case test file that attributes the hang to a streamline fit search is corrected to the native lid-screw cut. A test covers the build from inside a pool worker, and the printed parts' outputs (the print files) are byte-identical to the committed ones. The slice summaries are regenerated from those print files and committed; they differ from the committed ones only in the input hashes they record and in the slicer's run-to-run variation in print time and support segment counts, and every printability figure they carry (layers, filament, support regions and lengths, critical faces supported, regions the record does not accept) is unchanged. The other generated outputs, the lid swap file and the 3MF files, are regenerated and committed; they differ only in triangulation, from a shape round trip of the order of 1e-13 mm, and a repeated build reproduces them byte for byte. Out of scope the choice of skin and the lid's flow area.
    first, _ = two_builds
    printed = [n for n in first if n.endswith(".print.stl")]
    assert sorted(printed) == ["lid_single.print.stl", "lid_two.print.stl", "tray.print.stl"]
    for name in printed:
        with open(os.path.join(CASE_DIR, "out", name), "rb") as f:
            assert first[name] == f.read(), name
