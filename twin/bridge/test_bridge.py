"""Tests for the host-simulation bridge (provisional).  Standard library only.

Run from twin/bridge:  python3 -m unittest
"""
import configparser
import http.client
import json
import os
import re
import socket
import sys
import tempfile
import textwrap
import threading
import time
import unittest

import serve

FULL_LINE = {
    "t": 12.5, "powered": True, "brewing": True, "hot_water": False, "steam_drawing": False,
    "seen": {"brew_c": 93.4, "steam_c": 137.1, "brew_bar": 3.2, "steam_bar": 2.29,
             "flow_ml_s": 1.5, "steam_knob": False, "hot_water_knob": False},
    "est": {"brew_c": 92.8},
    "cmd": {"heater_coffee": 0.5, "heater_steam": 0.15, "pump_coffee": 0.21, "pump_steam": 0.0},
    "derived": {"machine_state": "brewing", "delivery": {"volume_ml": 12.5, "time_s": 8.0},
                "ready": {"coffee": 1.0, "steam": 0.5}},
    "truth": {"brew_c": 93.5, "steam_c": 137.2, "brew_bar": 3.3, "steam_bar": 2.3,
              "brew_flow_ml_s": 1.5, "steam_draw_ml_s": 0.0, "steam_superheat_k": 4.0},
}

ALLOWED_QUALITY_KEYS = {
    "temperature.coffee", "temperature.steam", "temperature.brew_outlet", "pressure.brew",
    "pressure.steam", "flow.coffee", "switch.steam", "switch.hot_water",
    "actuator.pump_coffee", "actuator.pump_steam", "actuator.heater_coffee",
    "actuator.heater_steam", "delivery.volume", "delivery.time", "machine.state", "ready.coffee",
    "ready.steam",
}


class FrameConversion(unittest.TestCase):
    def test_derived_group_is_published_and_marked_estimated(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        frame = serve.frame_from_state(FULL_LINE)
        self.assertEqual(frame["delivery"], {"volume": 12.5, "time": 8.0})
        self.assertEqual(frame["machine"], {"state": "brewing"})
        self.assertEqual(frame["ready"], {"coffee": 1.0, "steam": 0.5})
        for name in ("delivery.volume", "delivery.time", "machine.state", "ready.coffee",
                     "ready.steam"):
            self.assertEqual(frame["quality"][name], "estimated")

    def test_derived_group_omitted_when_absent_or_invalid(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        line = {"seen": {"brew_c": 90.0},
                "derived": {"machine_state": "dancing", "delivery": {"volume_ml": -1, "time_s": "x"},
                            "ready": {"coffee": 1.5, "steam": None}}}
        frame = serve.frame_from_state(line)
        for key in ("delivery", "machine", "ready"):
            self.assertNotIn(key, frame)
        self.assertEqual(set(frame["quality"]), {"temperature.coffee"})

    def test_full_line(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        frame = serve.frame_from_state(FULL_LINE)
        self.assertEqual(frame["temperatures"],
                         {"coffee": 93.4, "steam": 137.1, "brew_outlet": 92.8})
        self.assertEqual(frame["pressures"], {"brew": 3.2, "steam": 2.29})
        self.assertEqual(frame["flows"], {"coffee": 1.5})
        self.assertEqual(frame["switches"], {"steam": False, "hot_water": False})
        self.assertEqual(frame["actuators"]["pump_coffee"], 0.21)
        self.assertEqual(set(frame["actuators"]), set(serve.ACTUATOR_IDS))

    def test_no_key_outside_the_documented_frame(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        frame = serve.frame_from_state(FULL_LINE)
        self.assertLessEqual(set(frame), set(serve.FRAME_KEYS))
        self.assertLessEqual(set(frame["quality"]), ALLOWED_QUALITY_KEYS)
        # plant truth, the estimate group and bookkeeping never leak into a frame
        text = json.dumps(frame)
        for leaked in ("truth", "superheat", "powered", "\"brewing\":", "milk", "steam_outlet",
                       "volume_ml", "machine_state", "weights", "currents", "confirms", "gauges", "indicators", "buzzer",
                       "valve"):
            self.assertNotIn(leaked, text)
        self.assertNotIn("steam", frame["flows"])

    def test_plant_truth_is_never_the_published_value(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        line = json.loads(json.dumps(FULL_LINE))
        line["seen"] = {}
        line["est"] = {}
        frame = serve.frame_from_state(line)
        self.assertNotIn("temperatures", frame)
        self.assertNotIn("pressures", frame)
        self.assertNotIn("flows", frame)

    def test_quality_map_is_honest(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        q = serve.frame_from_state(FULL_LINE)["quality"]
        self.assertEqual(q["temperature.coffee"], "measured")
        self.assertEqual(q["temperature.steam"], "measured")
        self.assertEqual(q["pressure.brew"], "measured")
        self.assertEqual(q["pressure.steam"], "measured")
        self.assertEqual(q["temperature.brew_outlet"], "estimated")
        self.assertEqual(q["flow.coffee"], "estimated")
        # the steam contact is read by the firmware; the hot water knob is the bridge's own echo of a press it applied
        self.assertEqual(q["switch.steam"], "measured")
        self.assertEqual(q["switch.hot_water"], "estimated")
        for name in ("pump_coffee", "pump_steam", "heater_coffee", "heater_steam"):
            self.assertEqual(q["actuator." + name], "commanded")
        self.assertEqual(set(q), ALLOWED_QUALITY_KEYS)

    def test_missing_fields_are_omitted_not_invented(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        frame = serve.frame_from_state({"seen": {"brew_c": 90.0}, "cmd": {"pump_coffee": 0.3}})
        self.assertEqual(frame["temperatures"], {"coffee": 90.0})
        self.assertEqual(frame["actuators"], {"pump_coffee": 0.3})
        self.assertEqual(set(frame["quality"]),
                         {"temperature.coffee", "actuator.pump_coffee"})
        self.assertNotIn("pressures", frame)

    def test_bad_values_are_omitted(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        line = {"seen": {"brew_c": None, "steam_c": "hot", "brew_bar": True,
                         "steam_bar": float("inf"), "flow_ml_s": [1], "steam_knob": 1},
                "est": {"brew_c": float("nan")},
                "cmd": {"pump_coffee": 1.5, "heater_coffee": -0.1, "pump_steam": "x"}}
        self.assertEqual(serve.frame_from_state(line), {})

    def test_empty_state(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        self.assertEqual(serve.frame_from_state({}), {})

    def test_frame_is_valid_json_without_nan(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        json.dumps(serve.frame_from_state(FULL_LINE), allow_nan=False)


class LineClassification(unittest.TestCase):
    def test_state_line(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        kind, data = serve.classify_line(json.dumps(FULL_LINE))
        self.assertEqual(kind, "state")
        self.assertEqual(data["t"], 12.5)

    def test_event_line(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        self.assertEqual(serve.classify_line('{"event":"ack","ok":true}')[0], "event")

    def test_malformed_lines(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        for line in ("", "not json", "[1,2]", "{", "42", '{"t":1}', "null"):
            self.assertEqual(serve.classify_line(line), ("bad", None), line)


class PanelMapping(unittest.TestCase):
    def post(self, body, state=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        return serve.panel_commands(raw, state)

    def test_power_toggles_on_state(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        self.assertEqual(self.post({"control": "power", "action": "press"}, {"powered": False})[2],
                         ["power_on"])
        self.assertEqual(self.post({"control": "power", "action": "press"}, {"powered": True})[2],
                         ["power_off"])
        self.assertEqual(self.post({"control": "power", "action": "press"}, None)[2],
                         ["power_on"])

    def test_brew_keys_toggle_brew(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        for key in ("one_cup", "two_cup", "manual"):
            self.assertEqual(self.post({"control": key, "action": "press"}, {"brewing": False})[2],
                             ["brew_start"])
            self.assertEqual(self.post({"control": key, "action": "press"}, {"brewing": True})[2],
                             ["brew_stop"])

    def test_program_is_known_but_does_nothing(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        status, payload, commands = self.post({"control": "program", "action": "press"})
        self.assertEqual((status, commands), (200, []))
        self.assertTrue(payload["ok"])

    def test_knobs(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        for control in ("steam", "hot_water"):
            for value, suffix in ((True, "on"), (1, "on"), (0.5, "on"), (False, "off"), (0, "off")):
                status, _, commands = self.post({"control": control, "action": "turn",
                                                 "value": value})
                self.assertEqual((status, commands), (200, ["%s_%s" % (control, suffix)]))

    def test_unknown_control(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        status, payload, commands = self.post({"control": "flux", "action": "press"})
        self.assertEqual((status, commands, payload["ok"]), (404, [], False))

    def test_malformed_bodies(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        for body in (b"", b"{", b"\xff\xfe", b"[]", b'"x"', b"{}",
                     {"control": 5, "action": "press"}, {"control": "power"},
                     {"control": "power", "action": "kick"},
                     {"control": "steam", "action": "press"},
                     {"control": "power", "action": "turn", "value": 1},
                     {"control": "steam", "action": "turn"},
                     {"control": "steam", "action": "turn", "value": "on"},
                     {"control": "steam", "action": "turn", "value": float("nan")}):
            status, payload, commands = self.post(body)
            self.assertIn(status, (400, 404), body)
            self.assertEqual(commands, [], body)
            self.assertFalse(payload["ok"], body)


FAKE_SIM = textwrap.dedent('''
    import json, sys, threading, time
    exit_after = float(sys.argv[1]) if len(sys.argv) > 1 else None
    powered = False
    brewing = False
    lock = threading.Lock()
    def reader():
        global powered, brewing
        for line in sys.stdin:
            c = line.strip()
            with lock:
                if c == "power_on": powered = True
                if c == "power_off": powered = False
                if c == "brew_start": brewing = True
                if c == "brew_stop": brewing = False
                print(json.dumps({"event": "ack", "command": c, "ok": True, "note": ""}), flush=True)
            if c == "quit":
                sys.exit(0)
    threading.Thread(target=reader, daemon=True).start()
    start = time.time()
    n = 0
    while exit_after is None or time.time() - start < exit_after:
        with lock:
            state = {"t": n * 0.05, "powered": powered, "brewing": brewing,
                     "seen": {"brew_c": 90.0 + n * 0.01, "steam_c": 130.0, "brew_bar": 0.0,
                              "steam_bar": 2.0, "flow_ml_s": 1.5 if brewing else 0.0,
                              "steam_knob": False, "hot_water_knob": False},
                     "est": {"brew_c": 89.0},
                     "cmd": {"heater_coffee": 0.1, "heater_steam": 0.1,
                             "pump_coffee": 0.2 if brewing else 0.0, "pump_steam": 0.0},
                     "truth": {"brew_c": 999.0}}
        try:
            print(json.dumps(state), flush=True)
        except BrokenPipeError:
            sys.exit(0)
        n += 1
        time.sleep(0.05)
''')


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Running:
    """serve.main() on a free port in a thread, with the fake simulation or the given simulation command."""

    def __init__(self, sim_args="", sim_command=None):
        self.dir = tempfile.TemporaryDirectory()
        self.sim = os.path.join(self.dir.name, "fake_sim.py")
        with open(self.sim, "w") as f:
            f.write(FAKE_SIM)
        web = os.path.join(self.dir.name, "web")
        os.makedirs(web)
        with open(os.path.join(web, "index.html"), "w") as f:
            f.write("<title>fake viewer</title>")
        self.port = free_port()
        self.code = None
        argv = ["--port", str(self.port), "--web", web, "--sim-command",
                sim_command or "%s -u %s %s" % (sys.executable, self.sim, sim_args)]
        self.thread = threading.Thread(target=self._run, args=(argv,), daemon=True)

    def _run(self, argv):
        import signal
        original = signal.signal
        signal.signal = lambda *a, **k: None  # main() is off the main thread here
        try:
            self.code = serve.main(argv)
        finally:
            signal.signal = original

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return self
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("server did not start")

    def __exit__(self, *exc):
        self.stop()
        self.dir.cleanup()

    def stop(self):
        stop_all_servers()
        self.thread.join(5)

    def frames(self, count, timeout=5.0):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        conn.request("GET", "/state")
        response = conn.getresponse()
        self.last_headers = dict(response.getheaders())
        out, deadline = [], time.time() + timeout
        while len(out) < count and time.time() < deadline:
            line = response.fp.readline().decode()
            if line.startswith("data: "):
                out.append(json.loads(line[6:]))
        conn.close()
        return out

    def post(self, body):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        conn.request("POST", "/panel", body if isinstance(body, bytes) else json.dumps(body))
        response = conn.getresponse()
        return response.status, json.loads(response.read())


# The server runs in a thread; shut it down through the Server class's own shutdown.
_servers = []
_original_server_init = serve.Server.__init__


def _tracking_init(self, *a, **k):
    _original_server_init(self, *a, **k)
    _servers.append(self)


serve.Server.__init__ = _tracking_init


def stop_all_servers():
    while _servers:
        _servers.pop().shutdown()


class EndToEnd(unittest.TestCase):
    def tearDown(self):
        stop_all_servers()

    def test_stream_and_panel_with_fake_simulation(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        with Running() as run:
            frames = run.frames(5)
            self.assertEqual(len(frames), 5)
            self.assertEqual(run.last_headers.get("Content-Type"), "text/event-stream")
            for frame in frames:
                self.assertLessEqual(set(frame), set(serve.FRAME_KEYS))
                self.assertEqual(frame["actuators"]["pump_coffee"], 0.0)
                self.assertEqual(frame["temperatures"]["brew_outlet"], 89.0)
                self.assertNotIn("999", json.dumps(frame))  # plant truth never published

            # press a brew key: the fake sim echoes it and the pump command rises
            status, payload = run.post({"control": "one_cup", "action": "press", "value": True})
            self.assertEqual((status, payload["commands"]), (200, ["brew_start"]))
            deadline, seen_pump = time.time() + 5, False
            while time.time() < deadline and not seen_pump:
                seen_pump = any(f["actuators"]["pump_coffee"] > 0 for f in run.frames(3))
            self.assertTrue(seen_pump)
            # now brewing is known, so the same key stops it
            time.sleep(0.2)
            status, payload = run.post({"control": "two_cup", "action": "press"})
            self.assertEqual(payload["commands"], ["brew_stop"])

            self.assertEqual(run.post({"control": "nope", "action": "press"})[0], 404)
            self.assertEqual(run.post(b"{broken")[0], 400)

    def test_two_browsers_and_a_disconnect(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        with Running() as run:
            results = []
            threads = [threading.Thread(target=lambda: results.append(run.frames(3)))
                       for _ in range(2)]
            for t in threads:
                t.start()
            # a third browser that connects and leaves at once
            conn = http.client.HTTPConnection("127.0.0.1", run.port, timeout=1)
            conn.request("GET", "/state")
            conn.getresponse().read(10)
            conn.close()
            for t in threads:
                t.join(8)
            self.assertEqual([len(r) for r in results], [3, 3])
            self.assertEqual(len(run.frames(2)), 2)  # still serving after the disconnect

    def test_static_files_share_the_port(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        with Running() as run:
            conn = http.client.HTTPConnection("127.0.0.1", run.port, timeout=2)
            conn.request("GET", "/index.html")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn(b"fake viewer", response.read())

    def test_server_stops_when_the_simulation_exits(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        run = Running(sim_args="0.5")
        run.thread.start()
        run.thread.join(10)
        self.assertFalse(run.thread.is_alive())
        self.assertEqual(run.code, 3)
        run.dir.cleanup()


HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORMIO_INI = os.path.join(os.path.dirname(os.path.dirname(HERE)), "firmware", "platformio.ini")
BRIDGE_C = os.path.join(HERE, "bridge.c")
SHARED_FLAG_KEYS = (("common", "base_flags"), ("native_base", "build_flags"), ("native_base", "build_src_flags"))
NATIVE_ENV_FLAG_KEYS = ("build_flags", "build_src_flags")
FEATURE_MACRO_DEFINE = re.compile(r"^-D\s*_[A-Z0-9_]*_SOURCE(=.*)?$")


def expand_flags(ini_text, section, key):
    """The value of section.key with every ${section.key} reference expanded."""
    parser = configparser.RawConfigParser(interpolation=None)
    parser.read_string(ini_text)

    def expand(value, depth=0):
        if depth > 10:
            raise ValueError("reference loop in " + value)
        return re.sub(r"\$\{([^.}]+)\.([^}]+)\}",
                      lambda m: expand(parser.get(m.group(1), m.group(2), fallback=""), depth + 1), value)

    return " ".join(expand(parser.get(section, key, fallback="")).split())


def guarded_flag_keys(ini_text):
    """The shared keys plus build_flags and build_src_flags of every [env:native*] environment."""
    parser = configparser.RawConfigParser(interpolation=None)
    parser.read_string(ini_text)
    keys = list(SHARED_FLAG_KEYS)
    for section in parser.sections():
        if section.startswith("env:native"):
            keys.extend((section, key) for key in NATIVE_ENV_FLAG_KEYS if parser.has_option(section, key))
    return keys


def flag_violations(flags):
    """Flags naming a feature-test macro or a GNU language standard."""
    tokens = flags.split()
    found = []
    for i, token in enumerate(tokens):
        if token == "-D" and i + 1 < len(tokens):
            token = "-D " + tokens[i + 1]
        if FEATURE_MACRO_DEFINE.match(token) or token.startswith("-std=gnu"):
            found.append(token)
    return found


def posix_define_precedes_first_include(source):
    """True when `#define _POSIX_C_SOURCE` comes on a line before the first `#include`."""
    define = include = None
    for number, line in enumerate(source.splitlines()):
        if define is None and re.match(r"\s*#\s*define\s+_POSIX_C_SOURCE\b", line):
            define = number
        if include is None and re.match(r"\s*#\s*include\b", line):
            include = number
    return define is not None and include is not None and define < include


class StrictCStandardHeld(unittest.TestCase):
    def test_shared_native_flags_name_no_feature_macro_and_no_gnu_standard(self):
        # SOL-TWIN-BRIDGE-BUILDS-UNDER-GLIBC-STRICT-C.C1: The twin bridge compiles, links and passes its tests under GCC with glibc at the firmware's C standard
        with open(PLATFORMIO_INI) as handle:
            text = handle.read()
        flags = {}
        for section, key in guarded_flag_keys(text):
            flags[(section, key)] = expand_flags(text, section, key)
            self.assertEqual(flag_violations(flags[(section, key)]), [], (section, key))
        self.assertIn("-std=c11", flags[("native_base", "build_flags")])

    def test_flag_guard_reads_the_environment_the_bridge_builds_with(self):
        # SOL-TWIN-BRIDGE-BUILDS-UNDER-GLIBC-STRICT-C.C1: The twin bridge compiles, links and passes its tests under GCC with glibc at the firmware's C standard
        base = "[common]\nbase_flags = -std=c11\n[native_base]\nbuild_flags = -std=c11\n"
        for bad in ("-D_GNU_SOURCE", "-std=gnu11", "${common.base_flags} -D_DEFAULT_SOURCE=1"):
            for key in NATIVE_ENV_FLAG_KEYS:
                ini = base + "[env:native]\n" + key + " = " + bad + "\n[env:stm32]\nbuild_flags = -D_GNU_SOURCE\n"
                keys = guarded_flag_keys(ini)
                self.assertIn(("env:native", key), keys)
                self.assertNotIn(("env:stm32", "build_flags"), keys)
                hits = [k for k in keys if flag_violations(expand_flags(ini, *k))]
                self.assertEqual(hits, [("env:native", key)], bad)
        clean = base + "[env:native]\nbuild_flags = -O1\n[env:native_fixture]\nbuild_src_flags = -Wall\n"
        self.assertEqual([k for k in guarded_flag_keys(clean) if flag_violations(expand_flags(clean, *k))], [])
        self.assertIn(("env:native_fixture", "build_src_flags"), guarded_flag_keys(clean))

    def test_bridge_states_its_posix_level_before_its_first_include(self):
        # SOL-TWIN-BRIDGE-BUILDS-UNDER-GLIBC-STRICT-C.C1: The twin bridge compiles, links and passes its tests under GCC with glibc at the firmware's C standard
        with open(BRIDGE_C) as handle:
            self.assertTrue(posix_define_precedes_first_include(handle.read()))

    def test_flag_check_catches_feature_macros_and_gnu_standards(self):
        # SOL-TWIN-BRIDGE-BUILDS-UNDER-GLIBC-STRICT-C.C1: The twin bridge compiles, links and passes its tests under GCC with glibc at the firmware's C standard
        self.assertEqual(flag_violations("-std=c11 -O1 -Wall"), [])
        self.assertEqual(flag_violations("-std=c11 -D_GNU_SOURCE"), ["-D_GNU_SOURCE"])
        self.assertEqual(flag_violations("-D _POSIX_C_SOURCE=200809L -O1"), ["-D _POSIX_C_SOURCE=200809L"])
        self.assertEqual(flag_violations("-D_DEFAULT_SOURCE=1"), ["-D_DEFAULT_SOURCE=1"])
        self.assertEqual(flag_violations("-std=gnu11"), ["-std=gnu11"])
        self.assertEqual(flag_violations("-DNDEBUG -DUSE_SOURCE_MAP"), [])

    def test_flag_expansion_follows_references_so_a_hidden_macro_is_seen(self):
        # SOL-TWIN-BRIDGE-BUILDS-UNDER-GLIBC-STRICT-C.C1: The twin bridge compiles, links and passes its tests under GCC with glibc at the firmware's C standard
        ini = "[common]\nbase_flags = -std=c11 -D_GNU_SOURCE\n[native_base]\nbuild_flags = ${common.base_flags} -O1\n"
        self.assertEqual(expand_flags(ini, "native_base", "build_flags"), "-std=c11 -D_GNU_SOURCE -O1")
        self.assertEqual(flag_violations(expand_flags(ini, "native_base", "build_flags")), ["-D_GNU_SOURCE"])

    def test_source_check_catches_a_late_or_missing_define(self):
        # SOL-TWIN-BRIDGE-BUILDS-UNDER-GLIBC-STRICT-C.C1: The twin bridge compiles, links and passes its tests under GCC with glibc at the firmware's C standard
        good = "/* why */\n#define _POSIX_C_SOURCE 200809L\n\n#include <time.h>\n"
        late = "#include <time.h>\n#define _POSIX_C_SOURCE 200809L\n"
        missing = "/* none */\n#include <time.h>\n"
        self.assertTrue(posix_define_precedes_first_include(good))
        self.assertFalse(posix_define_precedes_first_include(late))
        self.assertFalse(posix_define_precedes_first_include(missing))
        self.assertFalse(posix_define_precedes_first_include(""))


if __name__ == "__main__":
    unittest.main()
