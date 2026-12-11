"""What the bridge's test modules share: the documented quality keys, a stand-in simulation, and
serve.main() run on a free port in a thread, every server it starts shut down on request."""

import http.client
import json
import os
import socket
import sys
import tempfile
import textwrap
import threading
import time

import serve

ALLOWED_QUALITY_KEYS = {
    "temperature.coffee", "temperature.steam", "temperature.brew_outlet", "pressure.brew",
    "pressure.steam", "flow.coffee", "switch.steam", "switch.hot_water",
    "actuator.pump_coffee", "actuator.pump_steam", "actuator.heater_coffee",
    "actuator.heater_steam", "delivery.volume", "delivery.time", "machine.state", "ready.coffee",
    "ready.steam",
}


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
