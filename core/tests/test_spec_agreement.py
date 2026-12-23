# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""The CLI's caps must agree with the published schema, in both directions.

A choice the code accepts but the schema refuses (or the reverse) is a silent limit: the
tool writes a value another tool then calls invalid, or refuses a value the schema promises.
The schema is generated from `spec/build_schema.py`; this test reads the generated file and
compares it with the options this package validates against, so the two cannot drift apart
again without a failure naming both.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from gozvi.schema import OPTIONS

SPEC = Path(__file__).resolve().parents[2] / "spec" / "gozvi.schema.json"


def _option(key: str):
    for option in OPTIONS:
        if option.key == key:
            return option
    raise AssertionError(f"no option {key!r} in the CLI's schema")


def _schema() -> dict:
    return json.loads(SPEC.read_text(encoding="utf-8"))


@unittest.skipUnless(SPEC.is_file(), "the published schema is not beside this package")
class SpecAgreementTests(unittest.TestCase):
    def test_every_generation_the_cli_accepts_is_in_the_published_enum(self):
        published = set(_schema()["$defs"]["frame"]["properties"]["generation"]["enum"])
        accepted = set(_option("frame_generation").values)
        self.assertEqual(accepted - published, set(), "the CLI accepts a multiplier the schema refuses")
        self.assertEqual(published - accepted, set(), "the schema publishes a multiplier the CLI refuses")

    def test_six_x_is_accepted_on_both_sides(self):
        """The ceiling the person states: generation to 6x, which needs 5x in the enum too."""
        self.assertIn("6x", _option("frame_generation").values)
        self.assertIn("6x", _schema()["$defs"]["frame"]["properties"]["generation"]["enum"])

    def test_every_generator_the_cli_accepts_is_in_the_published_enum(self):
        published = set(_schema()["$defs"]["frame"]["properties"]["generator"]["enum"])
        accepted = set(_option("frame_generator").values)
        self.assertEqual(accepted - published, set(), "the CLI accepts a generator the schema refuses")
        # The schema's `default` is the spec's "whatever the install uses", not a generator.
        self.assertEqual(published - accepted, {"default"})

    def test_the_frame_rate_cap_covers_every_published_preset(self):
        rate = _option("frame_rate")
        schema = _schema()
        presets = schema["$defs"]["frame"]["properties"]["rate"]["x-presets"]
        published_max = max(presets)
        self.assertIsNotNone(rate.hi)
        self.assertGreaterEqual(rate.hi, published_max, "the CLI's cap is below a published preset")
        missing = [p for p in presets if p not in rate.values]
        self.assertEqual(missing, [], "the CLI's preset list is missing published rates")
        self.assertIn(720, rate.values)
        self.assertIn(720, presets)

    def test_the_cli_accepts_720_and_6x_end_to_end(self):
        from gozvi.schema import normalize

        self.assertEqual(normalize(_option("frame_rate"), 720), 720)
        self.assertEqual(normalize(_option("frame_generation"), "6x"), "6x")
        self.assertEqual(normalize(_option("frame_generator"), "mvfg"), "mvfg")

    def test_the_frame_rate_ceiling_is_720_on_both_sides(self):
        """The stated capacity: both frame-rate keys stop at 720 in the schema and the CLI."""
        schema = _schema()
        for key in ("rate", "desired_frame_rate"):
            maxima = [b["maximum"] for b in schema["$defs"]["frame"]["properties"][key]["anyOf"]
                      if "maximum" in b]
            self.assertEqual(maxima, [720], "%s must stop at the stated 720" % key)
        self.assertEqual(schema["x-gozvi"]["frame_rate_ceiling"], 720)
        self.assertEqual(_option("frame_rate").hi, 720)

    def test_721_is_refused_not_clamped(self):
        from gozvi.schema import normalize

        with self.assertRaisesRegex(ValueError, "above the maximum 720"):
            normalize(_option("frame_rate"), 721)
        # A value between the steps is legal on both sides; the steps are the presets, not the range.
        self.assertEqual(normalize(_option("frame_rate"), 137), 137)


if __name__ == "__main__":
    unittest.main()
