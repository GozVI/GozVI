# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

import unittest

from gozvi import profile, settings_io
from tests.fixtures import FixtureTest


def make_profile(name="test"):
    return profile.from_document({
        "schema": 1,
        "name": name,
        "runner": "vodka",
        "display": {"frame_rate": 120, "hdr": "on"},
        "upscaling": {"upscaler": "dlss", "upscaler_quality": "quality",
                      "ray_reconstruction": "on"},
        "streaming": {"frame_pacing": "off", "hitch_ms": 100},
        "env": {"LARP_EXTRA_THING": "1"},
    })


class RoundTrip(FixtureTest):
    def test_save_load_round_trip_is_lossless(self):
        original = make_profile()
        path = profile.save(original)
        self.assertTrue(path.is_file())
        reloaded = profile.load(path)
        self.assertEqual(profile.to_document(original), profile.to_document(reloaded))
        self.assertEqual(reloaded.values["display"]["frame_rate"], 120)
        self.assertEqual(reloaded.values["upscaling"]["ray_reconstruction"], True)
        self.assertEqual(reloaded.values["streaming"]["frame_pacing"], False)
        self.assertEqual(reloaded.env, {"LARP_EXTRA_THING": "1"})
        self.assertEqual(reloaded.option_count(), 7)

    def test_saved_file_is_valid_toml_with_banner(self):
        path = profile.save(make_profile("banner"))
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# GozVI profile"))
        self.assertIn('[display]', text)
        self.assertIn('frame_rate = 120', text)

    def test_layout_table_survives_a_save(self):
        doc = {
            "schema": 1, "name": "layout", "display": {"frame_rate": 60},
            "layout": {"frame_rate": "display"},
        }
        saved = profile.save(profile.from_document(doc))
        reloaded = profile.load(saved)
        self.assertEqual(reloaded.layout, {"frame_rate": "display"})

    def test_listing_reports_broken_profiles(self):
        profile.save(make_profile("good"))
        bad = self.home / "profiles" / "broken.toml"
        bad.write_text("schema = 1\nname = 'broken'\n[display]\nframe_rate = 'fast'\n", encoding="utf-8")
        entries = {entry["name"]: entry for entry in profile.listing()}
        self.assertEqual(entries["good"]["runner"], "vodka")
        self.assertIn("error", entries["broken"])


class Validation(FixtureTest):
    def test_unknown_key_is_rejected(self):
        with self.assertRaises(profile.ProfileError) as caught:
            profile.from_document({"schema": 1, "name": "x", "display": {"nope": 1}})
        self.assertIn("unknown GozVI key", str(caught.exception))

    def test_wrong_group_is_rejected(self):
        with self.assertRaises(profile.ProfileError) as caught:
            profile.from_document({"schema": 1, "name": "x", "graphics": {"frame_rate": 60}})
        self.assertIn("belongs in [display]", str(caught.exception))

    def test_out_of_range_value_is_rejected(self):
        with self.assertRaises(profile.ProfileError) as caught:
            profile.from_document({"schema": 1, "name": "x", "display": {"frame_rate": 100000}})
        self.assertIn("above the maximum", str(caught.exception))

    def test_bad_choice_lists_the_options(self):
        with self.assertRaises(profile.ProfileError) as caught:
            profile.from_document({"schema": 1, "name": "x", "upscaling": {"upscaler": "magic"}})
        self.assertIn("is not one of", str(caught.exception))

    def test_wrong_schema_version_is_rejected(self):
        with self.assertRaises(profile.ProfileError):
            profile.from_document({"schema": 99, "name": "x"})

    def test_env_keys_must_be_larp_variables(self):
        with self.assertRaises(profile.ProfileError) as caught:
            profile.from_document({"schema": 1, "name": "x", "env": {"PATH": "/tmp"}})
        self.assertIn("must start with LARP_", str(caught.exception))

    def test_missing_profile_names_the_path(self):
        with self.assertRaises(profile.ProfileError) as caught:
            profile.load("does-not-exist")
        self.assertIn("does-not-exist", str(caught.exception))


class IniEditing(FixtureTest):
    def test_set_keeps_comments_order_and_untouched_keys(self):
        path = self.root / "settings.ini"
        path.write_text(
            "; header comment\n[picture]\n\n; frame rate doc\nframe_rate = 60\nvignette = on\n",
            encoding="utf-8")
        ini = settings_io.IniFile.load(path)
        existed = ini.set("picture", "frame_rate", "120")
        added = ini.set("picture", "color_filter", "10")
        ini.set("picture", "vignette", "off")
        ini.save()
        text = path.read_text(encoding="utf-8")
        self.assertTrue(existed)
        self.assertFalse(added)
        self.assertIn("; header comment", text)
        self.assertIn("; frame rate doc", text)
        self.assertIn("frame_rate = 120", text)
        self.assertIn("color_filter = 10", text)
        self.assertIn("vignette = off", text)
        self.assertLess(text.index("frame_rate"), text.index("color_filter"))

    def test_crlf_line_endings_survive_an_edit(self):
        crlf = bytes([13, 10])
        path = self.root / "settings.ini"
        path.write_bytes(b"; comment" + crlf + b"[picture]" + crlf + b"frame_rate = 60" + crlf)
        ini = settings_io.IniFile.load(path)
        ini.set("picture", "frame_rate", "120")
        ini.save()
        self.assertEqual(path.read_bytes(),
                         b"; comment" + crlf + b"[picture]" + crlf + b"frame_rate = 120" + crlf)

    def test_a_new_key_uses_the_files_line_ending(self):
        crlf = bytes([13, 10])
        path = self.root / "settings.ini"
        path.write_bytes(b"[picture]" + crlf + b"frame_rate = 60" + crlf)
        ini = settings_io.IniFile.load(path)
        ini.set("picture", "color_filter", "10")
        ini.save()
        self.assertEqual(path.read_bytes(),
                         b"[picture]" + crlf + b"frame_rate = 60" + crlf 
                         + b"color_filter = 10" + crlf)

    def test_values_are_read_per_section(self):
        path = self.root / "settings.ini"
        path.write_text("[a]\nk = 1\n[b]\nk = 2\n", encoding="utf-8")
        ini = settings_io.IniFile.load(path)
        self.assertEqual(ini.get("a", "k"), "1")
        self.assertEqual(ini.get("b", "k"), "2")
        self.assertIsNone(ini.get("a", "missing"))
        self.assertEqual(ini.sections(), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
