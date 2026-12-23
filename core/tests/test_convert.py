# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

import unittest

from gozvi import convert, tomlio

LMB_SAMPLE = """\
[display]
frame_rate = 120
hdr = "on"
upscaler = "dlss"
upscaler_mode = "quality"

[graphics]
texture_detail = "full"
dark_edges = "off"
lod_scale = 1.5

[streaming]
frame_pacing = "off"

[mods]
load_order = ["VarIableWeather", "x3GPS"]

[overrides]
LARP_RR_RAW = "1"
LARP_HITCH_MS = "150"
LARP_SOMETHING_NEW = "7"
"""


class FormatNames(unittest.TestCase):
    def test_accepts_file_names_and_bare_names(self):
        self.assertEqual(convert.normalize_format("lmb.toml"), "lmb")
        self.assertEqual(convert.normalize_format("LMB"), "lmb")
        self.assertEqual(convert.normalize_format("gozvi.toml"), "gozvi")

    def test_rejects_unknown_format(self):
        with self.assertRaises(ValueError):
            convert.normalize_format("yaml")

    def test_same_format_is_an_error(self):
        with self.assertRaises(ValueError):
            convert.convert_text(LMB_SAMPLE, "lmb", "lmb")


class LmbToGozvi(unittest.TestCase):
    def setUp(self):
        self.doc, self.warnings = convert.lmb_to_profile_doc(tomlio.loads(LMB_SAMPLE), "imported")

    def test_native_keys_land_in_their_group(self):
        self.assertEqual(self.doc["display"]["frame_rate"], 120)
        self.assertEqual(self.doc["display"]["hdr"], "on")
        self.assertEqual(self.doc["upscaling"]["upscaler_quality"], "quality")
        self.assertIs(self.doc["graphics"]["dark_edges"], False)

    def test_overrides_map_to_options(self):
        self.assertIs(self.doc["upscaling"]["raw_reflections"], True)
        self.assertEqual(self.doc["streaming"]["hitch_ms"], 150)
        self.assertIs(self.doc["streaming"]["frame_pacing"], False)

    def test_unknown_keys_are_kept_and_reported(self):
        self.assertEqual(self.doc["extras"]["graphics.lod_scale"], 1.5)
        self.assertEqual(self.doc["extras"]["mods.load_order"], ["VarIableWeather", "x3GPS"])
        self.assertEqual(self.doc["extras"]["LARP_SOMETHING_NEW"], "7")
        joined = " ".join(self.warnings)
        self.assertIn("graphics.lod_scale has no GozVI equivalent", joined)
        self.assertIn("LARP_SOMETHING_NEW", joined)
        self.assertEqual(len(self.warnings), 3)

    def test_layout_is_remembered(self):
        self.assertEqual(self.doc["layout"]["frame_rate"], "display")
        self.assertEqual(self.doc["layout"]["frame_pacing"], "streaming")
        self.assertNotIn("hitch_ms", self.doc["layout"], "override-only keys have no section")


class RoundTrip(unittest.TestCase):
    def test_lmb_there_and_back_is_identical(self):
        gozvi_text, _ = convert.convert_text(LMB_SAMPLE, "lmb", "gozvi", "rt")
        back_text, warnings = convert.convert_text(gozvi_text, "gozvi", "lmb")
        self.assertEqual(warnings, [])
        self.assertEqual(tomlio.loads(LMB_SAMPLE), tomlio.loads(back_text))

    def test_switches_are_written_as_on_off_strings(self):
        gozvi_text, _ = convert.convert_text(LMB_SAMPLE, "lmb", "gozvi")
        back_text, _ = convert.convert_text(gozvi_text, "gozvi", "lmb")
        self.assertIn('dark_edges = "off"', back_text)
        self.assertNotIn("dark_edges = false", back_text)

    def test_gozvi_profile_converts_with_env_only_keys_as_overrides(self):
        text = tomlio.dumps({
            "schema": 1, "name": "p",
            "display": {"frame_rate": 60},
            "streaming": {"frame_pacing": True, "storage_shield": False},
        })
        lmb_text, warnings = convert.convert_text(text, "gozvi", "lmb")
        doc = tomlio.loads(lmb_text)
        self.assertEqual(doc["frame_rate"], 60)
        self.assertEqual(doc["overrides"]["LARP_FRAME_PACING"], "1")
        self.assertEqual(doc["overrides"]["LARP_DSTORAGE_SHIELD"], "0")
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
