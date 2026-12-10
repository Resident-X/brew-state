"""The real bridge, built from the firmware's own host sources, serving frames that carry only documented keys.

A firmware change that breaks the bridge's link, or makes it publish something
outside the documented frame, fails here. Needs PlatformIO (PIO, as the firmware's
host tier does) and the C compiler the firmware's host environment names; without
PlatformIO the module stops with a `CANNOT RUN | ...` line.

Run from twin/bridge:  python3 -m unittest test_bridge_build
"""
import ast
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

import serve
from bridge_fixtures import ALLOWED_QUALITY_KEYS, Running, stop_all_servers

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = os.path.join(os.path.dirname(HERE), "model", "common.py")
BUILT = {}


UNIT_READS = {
    "paths": ["firmware/params/pump_trim.declaration", "firmware/params/steam_control.declaration", "firmware/params/thermoblock.limits", "firmware/params/thermoblock.params", "firmware/params/tolerance.declaration", "twin/bridge/build.py", "twin/model/common.py", "firmware/src/", "firmware/include/", "firmware/platformio.ini", "twin/bridge/bridge.c"],
    # It builds the firmware's host environment through PlatformIO, which reads the project and runs the build's checks.
    "products": ["build-sources"],
    "tools": ["python", "platformio", "platformio-native", "cc"],
}


def setUpModule():
    BUILT["dir"] = tempfile.TemporaryDirectory(prefix="twin-bridge-")
    done = subprocess.run([sys.executable, os.path.join(HERE, "build.py"), "--out", BUILT["dir"].name],
                          capture_output=True, text=True, timeout=900)
    if done.returncode != 0:
        sys.stderr.write(done.stderr)
        raise RuntimeError(f"the bridge did not build from the firmware's host sources (exit {done.returncode})")
    BUILT["bridge"] = os.path.join(BUILT["dir"].name, "bridge")


def tearDownModule():
    stop_all_servers()
    BUILT["dir"].cleanup()


def contract_inputs():
    with open(COMMON, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "CONTRACT" for t in node.targets):
            return ast.literal_eval(node.value)["inputs"]
    raise AssertionError("common.py assigns no CONTRACT literal")


def published_inputs(frame):
    group_of = {"actuators": "actuator", "switches": "switch", "temperatures": "temperature", "flows": "flow",
                "pressures": "pressure", "delivery": "delivery", "machine": "machine", "ready": "ready"}
    return {f"{group_of[g]}.{i}" for g, part in frame.items() if g != "quality" for i in part}


class TheRealBridgeServesDocumentedFrames(unittest.TestCase):

    def tearDown(self):
        stop_all_servers()

    def test_frames_from_the_bridge_built_from_the_firmware_carry_only_documented_keys(self):
        # SOL-TWIN-MACHINE-MODEL-AND-RENDERER-BUILT-AHEAD-OF-THE-STATE-STREAM.C11: The firmware's host simulation drives the twin live through a state source and a bridge
        command = serve.default_sim_command(type("Args", (), {"speed": 20.0, "warm": 300.0, "on": False}))
        command[0] = BUILT["bridge"]
        inputs = contract_inputs()
        with Running(sim_command=shlex.join(command)) as run:
            frames = run.frames(5, timeout=20)
            self.assertEqual(len(frames), 5)
            for frame in frames:
                self.assertLessEqual(set(frame), set(serve.FRAME_KEYS))
                self.assertLessEqual(set(frame["quality"]), ALLOWED_QUALITY_KEYS)
                self.assertLessEqual(published_inputs(frame), set(inputs))
                # every published value carries its mark, and nothing is marked that is not published
                self.assertEqual(set(frame["quality"]), published_inputs(frame))
                self.assertIn(frame["machine"]["state"], serve.MACHINE_STATES)
                self.assertNotIn("truth", json.dumps(frame))
            self.assertEqual(frames[-1]["machine"]["state"], "ready")
            # a cup key asks the firmware's control law for a course, which it admits and drives the pump through
            status, payload = run.post({"control": "one_cup", "action": "press", "value": True})
            self.assertEqual((status, payload["commands"]), (200, ["brew_start"]))
            deadline, brewing = time.time() + 20, None
            while time.time() < deadline and brewing is None:
                brewing = next((f for f in run.frames(3, timeout=5) if f["machine"]["state"] == "brewing"
                                and f["actuators"]["pump_coffee"] > 0), None)
            self.assertIsNotNone(brewing, "the firmware's control law never drove the pump for the course")
            self.assertEqual(brewing["quality"]["delivery.volume"], "estimated")
            self.assertLessEqual(set(brewing), set(serve.FRAME_KEYS))


if __name__ == "__main__":
    unittest.main()
