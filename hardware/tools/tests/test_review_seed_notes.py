"""The method's workmanship catalogue held to what the review seeding command seeds, with no KiCad run."""

from __future__ import annotations

import os
import re
import unittest


REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
METHOD = os.path.join(REPO, "docs", "board-design-method.md")


UNIT_READS = {
    "paths": [
        "docs/board-design-method.md",
    ],
    "tools": [
        "python",
    ],
}


class TheSeeds(unittest.TestCase):
    """SOL-BOARD-LAYOUT-REVIEW-SEEDED-PROOF.C1: Following the review step blind on a seeded copy of a proof design reports every seeded layout defect."""

    def test_the_catalogue_holds_work_11_as_a_cosmetic_judgement_item_that_says_why_it_is_not_a_measured_rule(self):
        # SOL-BOARD-LAYOUT-METHOD-CATALOGUE-HOLDS-WORK-11-NO-ZONE-OUTLINE-STEP.C1: docs/board-design-method.md holds the item WORK-11 in the workmanship area, in the catalogue's item form, judgement kind, cosmetic severity, asking that a zone outline carry no offset or step under 1 mm other than a chamfer at about 45 degrees at a corner or a neck, of any length. Its Source names the heater wall board's layout review, round 7, finding 7.2, and states that the item is not a measured rule because WORK-5's 1 mm is a track figure with no published source, and that a published guide on the edge steps of a copper pour would make it one. The item adds no check line.
        with open(METHOD, encoding="utf-8") as handle:
            method = handle.read()
        area = re.search(r"^### Workmanship \(WORK\)[ \t]*\n(.*?)(?=^### |^## |\Z)", method, re.M | re.S).group(1)
        items = re.findall(r"^#### (WORK-\d+)\. ", area, re.M)
        self.assertEqual(items[-2:], ["WORK-10", "WORK-11"], "WORK-11 follows WORK-10 in the workmanship area")
        item = re.search(r"^#### WORK-11\. (.*?)\n(.*?)(?=^#### |^Out of scope|\Z)", area, re.M | re.S)
        title, body = item.group(1), item.group(2)
        self.assertIn("zone outline", title)
        self.assertIn("1 mm", title)
        self.assertIn("chamfer", title)
        fields = re.findall(r"^- \*\*([A-Za-z ,]+):\*\*", body, re.M)
        self.assertEqual(fields, ["Applies when", "Asks", "Passes", "Fails, as the views show it", "Judged on", "Kind",
                                  "Source"], "the item is in the catalogue's item form")
        self.assertIn("- **Kind:** judgement. **Severity:** cosmetic.", body)
        asks = re.search(r"^- \*\*Asks:\*\* (.*)$", body, re.M).group(1)
        self.assertIn("offset or step under 1 mm", asks)
        passes = re.search(r"^- \*\*Passes:\*\* (.*)$", body, re.M).group(1)
        for words in ("45 degrees", "at a corner", "at a neck", "of any length"):
            self.assertIn(words, passes)
        judged = re.search(r"^- \*\*Judged on:\*\* (.*)$", body, re.M).group(1)
        self.assertIn("layer-<copper layer>", judged)
        self.assertNotIn("pre-order check", judged, "a judgement item is judged on the views, not a check line")
        source = re.search(r"^- \*\*Source:\*\* (.*)$", body, re.M).group(1)
        for words in ("hardware/sunbeam-em7000/heater-wall-board/layout-review.md", "round 7, finding 7.2",
                      "Not a measured rule", "adds no check line", "`WORK-5`'s 1 mm is a track figure with no published source",
                      "A published guide on the edge steps of a copper pour"):
            self.assertIn(words, source)
        rules = re.findall(r"`workmanship_[a-z_]+`", body)
        self.assertEqual(rules, [], "the item names no check rule")


if __name__ == "__main__":
    unittest.main()
