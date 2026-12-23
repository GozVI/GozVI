# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

import unittest
from pathlib import Path

from gozvi_verify import plan

ROOT = Path(__file__).resolve().parent.parent


class Plans(unittest.TestCase):
    def test_default_plan_validates(self):
        import copy

        data = plan.validate(copy.deepcopy(plan.DEFAULT_PLAN))
        self.assertEqual(data["name"], "manual-check")
        self.assertTrue(any(stage["type"] == "hold" for stage in data["stages"]))

    def test_bundled_plans_load(self):
        for path in sorted((ROOT / "plans").glob("*.json")):
            with self.subTest(plan=path.name):
                self.assertTrue(plan.load(path)["stages"])

    def test_unknown_stage_type_is_refused(self):
        with self.assertRaises(plan.PlanError):
            plan.validate({"stages": [{"type": "teleport"}]})

    def test_wait_marker_needs_a_regex(self):
        with self.assertRaises(plan.PlanError):
            plan.validate({"stages": [{"type": "wait_marker"}]})

    def test_settle_needs_seconds(self):
        with self.assertRaises(plan.PlanError):
            plan.validate({"stages": [{"type": "settle"}]})

    def test_empty_stage_list_is_refused(self):
        with self.assertRaises(plan.PlanError):
            plan.validate({"stages": []})

    def test_key_defaults_and_case(self):
        data = plan.validate({"stages": [{"type": "hold", "key": "w"}]})
        self.assertEqual(data["stages"][0]["key"], "W")

    def test_outline_covers_every_stage(self):
        import copy

        lines = plan.outline(plan.validate(copy.deepcopy(plan.DEFAULT_PLAN)))
        self.assertEqual(len(lines), 5)
        self.assertTrue(any("hold" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
