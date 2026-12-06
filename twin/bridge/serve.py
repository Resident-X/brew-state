#!/usr/bin/env python3
"""Serve the machine twin from the firmware's host simulation.  PROVISIONAL.

Starts the closed-loop simulation process (bridge.c, built by build.py), turns
each state line it prints into a state frame the viewer understands, and serves
on one port, so the viewer and the stream share an origin:

  GET  /state   Server-Sent Events; each event's data is one frame as JSON
  POST /panel   {"control": "<id>", "action": "press" | "turn", "value": ...}
  GET  /...     the static files of twin/web/

The line format between the simulation and this server, the panel mapping and
the choice of what a frame carries are stand-ins until the protocol increment
specifies how the firmware publishes its state and receives panel input.  What
should survive that increment is the frame and the two endpoints; what is
replaced is the simulation process.

Standard library only.  Python 3.9 or newer.
"""
import argparse
import http.server
import json
import math
import os
import queue
import shlex
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DEFAULT_WEB = os.path.join(ROOT, "twin", "web")
DEFAULT_SIM = os.path.join(HERE, "build", "bridge")
PARAMS = os.path.join(ROOT, "firmware", "params")

# ---------------------------------------------------------------------------
# What a frame may carry.  Nothing outside these keys is ever emitted.
# ---------------------------------------------------------------------------

FRAME_KEYS = ("actuators", "switches", "temperatures", "flows", "pressures", "delivery", "machine",
              "ready", "quality")
MACHINE_STATES = ("off", "heating", "ready", "brewing", "steaming", "hot_water", "needs_you",
                  "fault")
# (the viewer also knows weights, currents, confirms, gauges, indicators, buzzer: none is sensed here)
ACTUATOR_IDS = ("pump_coffee", "pump_steam", "heater_coffee", "heater_steam")

# How the machine knows each published value.  Plant truth no sensor reports is
# not here at all: a quantity with no entry cannot be published.
#   temperature.coffee/steam  the thermoblock casing temperatures read through the seam (measured)
#   temperature.brew_outlet   the estimator's reconstruction of the water leaving the block
#                             (estimated; the seam has no in-line probe channel)
#   flow.coffee               the rate the plant works out from the pump's drive, fed to the
#                             seam's flow channel (estimated; no meter model)
#   switches                the steam knob's contact is read by the steam law; the hot
#                           water knob is the panel input the simulation applies (a
#                           microswitch on the real machine)
#   actuators               the levels the control laws drove (commanded)
#   pressures               the brew-path and steam-path transducers the controller carries:
#                           the value the seam gave the law (the plant's pressure, ideal sensor)
#
#   delivery.*, machine.state, ready.*   worked out by the bridge, not by the firmware,
#                             and marked estimated: volume is the seam's flow integrated while
#                             a course runs and time the ticks it has run; machine.state comes
#                             from the control paths' own state (fault latch, delivery running,
#                             steam drawing) and from the commands the bridge issued (power,
#                             which delivery point); ready.* is warm-up progress from the
#                             power-on value towards thresholds the firmware holds
#
# Not published, because the simulation has no sensed or estimated value for them:
# temperature.milk, temperature.steam_outlet, flow.steam, weight.* (no load cell is
# fitted), current.mains, confirm.*, switch.tank_low, the valve actuators, gauges,
# indicators, buzzer.


def _number(value, low=None, high=None):
    """A finite float, or None when value is not a plain finite number in range."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value):
        return None
    if (low is not None and value < low) or (high is not None and value > high):
        return None
    return value


def frame_from_state(state):
    """The frame for one simulation state line, from `seen` and `cmd` only.

    A field that is missing, null or not the right kind is left out of the frame
    and of the quality map; a frame is never padded.  Only `seen`, `cmd`, `derived`
    and the estimator's brew figure in `est` are read; `truth` is plant state no
    instrument reports and is never read.
    """
    seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
    cmd = state.get("cmd") if isinstance(state.get("cmd"), dict) else {}
    frame = {"actuators": {}, "switches": {}, "temperatures": {}, "flows": {},
             "pressures": {}, "delivery": {}, "machine": {}, "ready": {},
             "quality": {}}
    quality = frame["quality"]

    for key, name in (("brew_c", "coffee"), ("steam_c", "steam")):
        value = _number(seen.get(key), -50.0, 400.0)
        if value is not None:
            frame["temperatures"][name] = value
            quality["temperature." + name] = "measured"

    # The brew outlet temperature is what the estimator reconstructs; the seam has
    # no in-line probe channel, so it is an estimate and is marked as one.  The plant's
    # true outlet temperature is not read.
    est = state.get("est") if isinstance(state.get("est"), dict) else {}
    value = _number(est.get("brew_c"), -50.0, 400.0)
    if value is not None:
        frame["temperatures"]["brew_outlet"] = value
        quality["temperature.brew_outlet"] = "estimated"

    # The simulation has no flow meter model: the seam's flow reading is the rate the
    # plant works out from the pump's drive, so it is marked estimated.
    value = _number(seen.get("flow_ml_s"), -50.0, 100.0)
    if value is not None:
        frame["flows"]["coffee"] = value
        quality["flow.coffee"] = "estimated"

    for key, name in (("brew_bar", "brew"), ("steam_bar", "steam")):
        value = _number(seen.get(key), -5.0, 100.0)
        if value is not None:
            frame["pressures"][name] = value
            quality["pressure." + name] = "measured"

    derived = state.get("derived") if isinstance(state.get("derived"), dict) else {}
    delivery = derived.get("delivery") if isinstance(derived.get("delivery"), dict) else {}
    for key, name in (("volume_ml", "volume"), ("time_s", "time")):
        value = _number(delivery.get(key), 0.0, 100000.0)
        if value is not None:
            frame["delivery"][name] = value
            quality["delivery." + name] = "estimated"
    if derived.get("machine_state") in MACHINE_STATES:
        frame["machine"]["state"] = derived["machine_state"]
        quality["machine.state"] = "estimated"
    ready = derived.get("ready") if isinstance(derived.get("ready"), dict) else {}
    for name in ("coffee", "steam"):
        value = _number(ready.get(name), 0.0, 1.0)
        if value is not None:
            frame["ready"][name] = value
            quality["ready." + name] = "estimated"

    # The steam knob contact is read by the steam law through the seam: measured. The hot water
    # knob is the state the bridge applied from its own press handling and no firmware channel
    # reads it, so it is the bridge's own, marked estimated.
    for key, name, mark in (("steam_knob", "steam", "measured"), ("hot_water_knob", "hot_water", "estimated")):
        if isinstance(seen.get(key), bool):
            frame["switches"][name] = seen[key]
            quality["switch." + name] = mark

    for name in ACTUATOR_IDS:
        value = _number(cmd.get(name), 0.0, 1.0)
        if value is not None:
            frame["actuators"][name] = value
            quality["actuator." + name] = "commanded"

    # An empty group says nothing, so it is not sent.
    return {k: v for k, v in frame.items() if v}


def classify_line(line):
    """('state', state_dict) for a state line, ('event', dict) for an event, else ('bad', None)."""
    try:
        data = json.loads(line)
    except (ValueError, TypeError):
        return ("bad", None)
    if not isinstance(data, dict):
        return ("bad", None)
    if isinstance(data.get("event"), str):
        return ("event", data)
    if isinstance(data.get("seen"), dict) or isinstance(data.get("cmd"), dict):
        return ("state", data)
    return ("bad", None)


# ---------------------------------------------------------------------------
# Panel mapping.
#
#   press power                        power_on, or power_off when powered
#   press one_cup | two_cup | manual   brew_start, or brew_stop while a brew runs
#                                      (the simulation has one brew course; cup count and
#                                      manual hold are not modelled)
#   press program                      known control, nothing to do: no command
#   turn steam   value on|off          steam_on / steam_off
#   turn hot_water value on|off        hot_water_on / hot_water_off
#
# "on" is true or a number above zero; "off" is false or zero.
# ---------------------------------------------------------------------------

PRESS_CONTROLS = ("power", "one_cup", "two_cup", "manual", "program")
TURN_CONTROLS = ("steam", "hot_water")
BREW_KEYS = ("one_cup", "two_cup", "manual")


def panel_commands(body, state):
    """(http status, response dict, commands) for a POST /panel body (bytes)."""
    try:
        request = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return 400, {"ok": False, "error": "body is not JSON"}, []
    if not isinstance(request, dict):
        return 400, {"ok": False, "error": "body must be a JSON object"}, []
    control, action = request.get("control"), request.get("action")
    if not isinstance(control, str) or not isinstance(action, str):
        return 400, {"ok": False, "error": "control and action must be strings"}, []
    if action not in ("press", "turn"):
        return 400, {"ok": False, "error": "action must be press or turn"}, []
    if control not in PRESS_CONTROLS + TURN_CONTROLS:
        return 404, {"ok": False, "error": "unknown control %r" % control}, []

    state = state or {}
    if action == "press":
        if control not in PRESS_CONTROLS:
            return 400, {"ok": False, "error": "%s is turned, not pressed" % control}, []
        if control == "power":
            return 200, {"ok": True}, ["power_off" if state.get("powered") else "power_on"]
        if control in BREW_KEYS:
            return 200, {"ok": True}, ["brew_stop" if state.get("brewing") else "brew_start"]
        return 200, {"ok": True, "note": "not modelled"}, []

    if control not in TURN_CONTROLS:
        return 400, {"ok": False, "error": "%s is pressed, not turned" % control}, []
    value = request.get("value")
    if isinstance(value, bool):
        on = value
    elif _number(value) is not None:
        on = float(value) > 0.0
    else:
        return 400, {"ok": False, "error": "value must be a boolean or a number"}, []
    return 200, {"ok": True}, ["%s_%s" % (control, "on" if on else "off")]


# ---------------------------------------------------------------------------
# The simulation process and the broadcast of its frames.
# ---------------------------------------------------------------------------

class Hub:
    """Latest frame and any number of subscriber queues."""

    def __init__(self):
        self._lock = threading.Lock()
        self._subscribers = set()
        self.latest_frame = None
        self.latest_state = None
        self.last_events = []

    def subscribe(self):
        q = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.add(q)
            if self.latest_frame is not None:
                q.put_nowait(self.latest_frame)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._subscribers.discard(q)

    def publish(self, state, frame):
        data = json.dumps(frame, allow_nan=False, separators=(",", ":"))
        with self._lock:
            self.latest_state, self.latest_frame = state, data
            for q in self._subscribers:
                if q.full():  # a slow browser loses its oldest frame, never blocks the rest
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                q.put_nowait(data)

    def end(self):
        """Tell every subscriber the stream is over."""
        with self._lock:
            for q in self._subscribers:
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass

    def state(self):
        with self._lock:
            return self.latest_state


class Simulation:
    """The child process: one state line out per interval, one command line in."""

    def __init__(self, argv, hub, log=sys.stderr):
        self.hub, self.log, self.argv = hub, log, argv
        self.process = None
        self.exited = threading.Event()
        self.returncode = None
        self.bad_lines = 0
        self._write_lock = threading.Lock()

    def start(self):
        self.process = subprocess.Popen(
            self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            kind, data = classify_line(line)
            if kind == "state":
                self.hub.publish(data, frame_from_state(data))
            elif kind == "event":
                self.hub.last_events = (self.hub.last_events + [data])[-20:]
                print("simulation: %s" % line.strip(), file=self.log, flush=True)
            else:
                self.bad_lines += 1
                if self.bad_lines <= 3:
                    print("simulation: unreadable line dropped: %.80r" % line, file=self.log,
                          flush=True)
        self.returncode = self.process.wait()
        for pipe in (self.process.stdout, self.process.stdin):
            try:
                pipe.close()
            except (OSError, ValueError):
                pass
        self.exited.set()
        self.hub.end()

    def send(self, command):
        """Send one command line; False when the process is gone."""
        if self.exited.is_set() or self.process is None:
            return False
        try:
            with self._write_lock:
                self.process.stdin.write(command + "\n")
                self.process.stdin.flush()
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False

    def stop(self):
        if self.process is None or self.exited.is_set():
            return
        self.send("quit")
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()


# ---------------------------------------------------------------------------
# HTTP.
# ---------------------------------------------------------------------------

HEARTBEAT_S = 5.0
MAX_BODY = 4096


def make_handler(hub, sim, web_dir):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=web_dir, **kwargs)

        def log_message(self, fmt, *args):  # quiet: the stream would flood the console
            pass

        def _json(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.split("?", 1)[0] == "/state":
                return self._stream()
            return super().do_GET()

        def do_HEAD(self):
            if self.path.split("?", 1)[0] in ("/state", "/panel"):
                self.send_error(405)
                return
            return super().do_HEAD()

        def _stream(self):
            q = hub.subscribe()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b"retry: 1000\n\n")
                self.wfile.flush()
                while True:
                    try:
                        data = q.get(timeout=HEARTBEAT_S)
                    except queue.Empty:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        continue
                    if data is None:
                        return
                    self.wfile.write(("data: %s\n\n" % data).encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass  # the browser went away
            finally:
                hub.unsubscribe(q)

        def do_POST(self):
            if self.path.split("?", 1)[0] != "/panel":
                return self._json(404, {"ok": False, "error": "no such endpoint"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                return self._json(400, {"ok": False, "error": "bad body length"})
            body = self.rfile.read(length)
            status, payload, commands = panel_commands(body, hub.state())
            if status == 200 and commands:
                for command in commands:
                    if not sim.send(command):
                        return self._json(503, {"ok": False, "error": "simulation not running"})
                payload["commands"] = commands
            return self._json(status, payload)

    return Handler


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def default_sim_command(args):
    command = [DEFAULT_SIM,
               os.path.join(PARAMS, "thermoblock.params"), os.path.join(PARAMS, "thermoblock.limits"),
               os.path.join(PARAMS, "tolerance.declaration"),
               os.path.join(PARAMS, "pump_trim.declaration"),
               os.path.join(PARAMS, "steam_control.declaration"),
               "--speed", str(args.speed)]
    if args.warm:
        command += ["--settle", str(args.warm)]
    elif args.on:
        command += ["--start-on"]
    return command


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8140, help="0 picks a free port")
    parser.add_argument("--web", default=DEFAULT_WEB, help="folder of static files to serve")
    parser.add_argument("--sim-command", help="command that starts the simulation process "
                        "(default: the built bridge on the thermoblock description)")
    parser.add_argument("--speed", type=float, default=1.0, help="simulated seconds per second")
    parser.add_argument("--on", action="store_true", help="start the machine powered on")
    parser.add_argument("--warm", type=float, default=0.0, metavar="SECONDS",
                        help="start powered on, after SECONDS of simulated warm-up run unpaced")
    args = parser.parse_args(argv)

    argv_sim = shlex.split(args.sim_command) if args.sim_command else default_sim_command(args)
    if not args.sim_command and not os.path.exists(DEFAULT_SIM):
        print("serve: %s is not built; run: python3 twin/bridge/build.py" % DEFAULT_SIM,
              file=sys.stderr)
        return 2
    if not os.path.isdir(args.web):
        print("serve: no such folder: %s" % args.web, file=sys.stderr)
        return 2

    hub = Hub()
    sim = Simulation(argv_sim, hub)
    try:
        sim.start()
    except OSError as error:
        print("serve: cannot start the simulation: %s" % error, file=sys.stderr)
        return 2
    try:
        server = Server((args.host, args.port), make_handler(hub, sim, args.web))
    except OSError as error:
        print("serve: cannot listen on %s:%s: %s" % (args.host, args.port, error), file=sys.stderr)
        sim.stop()
        return 2

    code = {"value": 0}

    def watch_simulation():
        sim.exited.wait()
        if not stopping.is_set():
            print("serve: the simulation exited (status %s); stopping" % sim.returncode,
                  file=sys.stderr, flush=True)
            code["value"] = 3
            time.sleep(0.2)  # let the stream's end reach the browsers
            server.shutdown()

    stopping = threading.Event()
    threading.Thread(target=watch_simulation, daemon=True).start()

    def interrupt(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)

    host, port = server.server_address[:2]
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    print("Machine twin, driven by the host simulation (provisional).", flush=True)
    print("Open  http://%s:%d/?source=live" % (shown, port), flush=True)
    print("Press Ctrl-C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nserve: stopping", file=sys.stderr, flush=True)
    finally:
        stopping.set()
        hub.end()
        server.server_close()
        sim.stop()
    return code["value"]


if __name__ == "__main__":
    sys.exit(main())
