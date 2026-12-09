"""The register description the emulation tier's register maps come from is the
maker's description of the selected part, held to a recorded content hash.

Nothing here runs the emulator. The refusal is shown by handing the runners a
copy of the provisioned description with one byte altered, with every route to
fetching or running anything closed off, so a runner that did not refuse would
fail here rather than quietly download its way past.
"""

import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "tools"))
sys.path.insert(0, TOOLS)

import provision  # noqa: E402
import register_map  # noqa: E402
import run_closed_loop_check  # noqa: E402
import run_emulation_check  # noqa: E402

PINS = provision.load_pins()


UNIT_READS = {
    "paths": [
        "firmware/emulation/tools/pins.json",
    ],
    "tools": [
        "python",
    ],
}


def setUpModule():
    provision.ensure(quiet=True)


class TheDescriptionIsTheMakersOfTheSelectedPartAndPinned(unittest.TestCase):
    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C2: The register maps for the modelled peripherals are generated from the manufacturer's register description of the selected part. The description's source address and content hash are recorded, and a test alters the stored description by one byte and asserts the emulation tier's check refuses to run on it. Out of scope: the peripheral models, which the next criterion holds, and the target-build leaf's changes.
    def test_the_pin_records_the_parts_description_by_source_commit_and_content_hash(self):
        svd = PINS["svd"]
        self.assertEqual(svd["device"], "STM32H743x")
        commit = re.search(r"\b[0-9a-f]{40}\b", svd["source"])
        self.assertIsNotNone(commit, "the source is not pinned to a commit")
        for key in ("url", "licence_url"):
            self.assertIn("/%s/data/STMicro/" % commit.group(0), svd[key],
                          "%s is not taken from the recorded commit" % key)
        self.assertTrue(svd["url"].endswith("/%s.svd" % svd["device"]))
        for key in ("sha256", "licence_sha256"):
            self.assertRegex(svd[key], r"^[0-9a-f]{64}$")

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C2: The register maps for the modelled peripherals are generated from the manufacturer's register description of the selected part. The description's source address and content hash are recorded, and a test alters the stored description by one byte and asserts the emulation tier's check refuses to run on it. Out of scope: the peripheral models, which the next criterion holds, and the target-build leaf's changes.
    def test_the_provisioned_description_carries_the_pinned_bytes_and_describes_the_part(self):
        path = provision.register_description_path(PINS)
        self.assertEqual(provision.digest_of(path), PINS["svd"]["sha256"])
        self.assertEqual(register_map.peripheral_map(path, "ADC1")[0], 0x40022000)
        self.assertEqual(register_map.peripheral_map(path, "GPIOA")[0], 0x58020000)


class AMissingOrChangedDescriptionIsRefused(unittest.TestCase):
    def setUp(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        stored = provision.register_description_path(PINS)
        os.makedirs(os.path.join(root, "svd"))
        self.copy = os.path.join(root, "svd", os.path.basename(stored))
        shutil.copyfile(stored, self.copy)
        self.patch(provision, "tooling_root", lambda: root)

        def nothing_may_happen(*arguments, **keywords):
            raise AssertionError("the runner went on past a changed register description")

        self.patch(provision, "fetch", nothing_may_happen)
        self.patch(run_emulation_check, "build_target", nothing_may_happen)
        self.patch(run_emulation_check.subprocess, "run", nothing_may_happen)

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def alter_one_byte(self):
        with open(self.copy, "r+b") as handle:
            handle.seek(os.path.getsize(self.copy) // 2)
            byte = handle.read(1)
            handle.seek(-1, os.SEEK_CUR)
            handle.write(bytes([byte[0] ^ 0x01]))
        with open(self.copy, "rb") as handle:
            return handle.read()

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C2: The register maps for the modelled peripherals are generated from the manufacturer's register description of the selected part. The description's source address and content hash are recorded, and a test alters the stored description by one byte and asserts the emulation tier's check refuses to run on it. Out of scope: the peripheral models, which the next criterion holds, and the target-build leaf's changes.
    def test_the_emulation_check_refuses_a_description_altered_by_one_byte(self):
        altered = self.alter_one_byte()
        with self.assertRaises(provision.RegisterDescriptionRefused) as refused:
            run_emulation_check.run()
        self.assertIn(PINS["svd"]["sha256"], str(refused.exception))
        with open(self.copy, "rb") as handle:
            self.assertEqual(handle.read(), altered, "the changed description was replaced")

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C2: The register maps for the modelled peripherals are generated from the manufacturer's register description of the selected part. The description's source address and content hash are recorded, and a test alters the stored description by one byte and asserts the emulation tier's check refuses to run on it. Out of scope: the peripheral models, which the next criterion holds, and the target-build leaf's changes.
    def test_the_closed_loop_run_refuses_it_too(self):
        self.alter_one_byte()
        with self.assertRaises(provision.RegisterDescriptionRefused):
            run_closed_loop_check.run()

    # Fetching is the provisioning step's alone: a runner finding no description
    # stored says how to provision one and goes no further.
    def test_both_runners_refuse_a_description_that_is_not_stored_and_fetch_nothing(self):
        os.unlink(self.copy)
        for run in (run_emulation_check.run, run_closed_loop_check.run):
            with self.subTest(runner=run.__module__):
                with self.assertRaises(provision.RegisterDescriptionRefused) as refused:
                    run()
                self.assertIn("task fw:emulate:provision", str(refused.exception))
                self.assertFalse(os.path.exists(self.copy))

    # SOL-EMULATION-TIER-ON-THE-SELECTED-CONTROLLER.C2: The register maps for the modelled peripherals are generated from the manufacturer's register description of the selected part. The description's source address and content hash are recorded, and a test alters the stored description by one byte and asserts the emulation tier's check refuses to run on it. Out of scope: the peripheral models, which the next criterion holds, and the target-build leaf's changes.
    def test_the_unaltered_copy_is_not_refused(self):
        """The refusal is evidence only if it is about the altered byte."""
        provision.require_pinned_register_description(PINS)


if __name__ == "__main__":
    unittest.main()
