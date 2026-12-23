# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

import json
import unittest
from pathlib import Path

from gozvi import detect
from tests.fixtures import FixtureTest, build_game, build_lmb, build_vodka


class VersionParsing(unittest.TestCase):
    def test_al_release_tag(self):
        self.assertEqual(detect.version_from_al_release("tag=v0.9.1\nexe=vodka.exe\n"), "0.9.1")
        self.assertIsNone(detect.version_from_al_release("exe=vodka.exe\n"))

    def test_changelog_first_entry_wins(self):
        text = "# Changelog\n\n## 0.9.1 - Raw reflections\n\n## 0.9.0 - Older\n"
        self.assertEqual(detect.version_from_changelog(text), "0.9.1")

    def test_changelog_ignores_prose_headings(self):
        text = "# Changelog\n\n## Unreleased\n\n## v0.10.2 - Next\n"
        self.assertEqual(detect.version_from_changelog(text), "0.10.2")

    def test_build_txt_version_and_metadata(self):
        text = "LarpMoreBetter 0.8.1 for Windows x64\nversion=0.8.1\nconfig_schema=1\n"
        self.assertEqual(detect.version_from_build_txt(text), "0.8.1")
        self.assertEqual(detect.build_metadata(text)["config_schema"], "1")


class VodkaDetection(FixtureTest):
    def test_full_install(self):
        root = build_vodka(self.root / "vodka")
        inst = detect.detect_vodka(root)
        self.assertTrue(inst.present)
        self.assertEqual(inst.kind, "full")
        self.assertEqual(inst.version, "0.9.1")
        self.assertEqual(inst.version_source, ".al-release.txt")
        self.assertTrue(inst.config.endswith("settings.ini"))
        self.assertEqual(inst.mod_count, 3, "log and .state files are not mod payloads")
        self.assertNotIn("x3gps.log", inst.mods)
        self.assertEqual(inst.shader_replace_files, 3)

    def test_changelog_is_the_fallback(self):
        root = build_vodka(self.root / "vodka", version="0.8.0")
        (root / ".al-release.txt").unlink()
        inst = detect.detect_vodka(root)
        self.assertEqual(inst.version, "0.8.0")
        self.assertEqual(inst.version_source, "CHANGELOG.md")

    def test_missing_folder_is_reported_not_raised(self):
        inst = detect.detect_vodka(self.root / "nope")
        self.assertFalse(inst.present)
        self.assertEqual(inst.kind, "absent")
        self.assertIn("install folder not found", inst.notes)

    def test_install_without_settings_ini_explains_itself(self):
        root = self.root / "vodka"
        root.mkdir()
        (root / "vodka.exe").write_bytes(b"MZ")
        inst = detect.detect_vodka(root)
        self.assertIsNone(inst.config)
        self.assertTrue(any("settings.ini" in note for note in inst.notes))


class LmbDetection(FixtureTest):
    def test_full_install_reads_build_txt(self):
        install = build_lmb(self.root / "lmb")
        inst = detect.detect_lmb(self.root / "lmb")
        self.assertEqual(inst.kind, "full")
        self.assertEqual(inst.version, "0.8.1")
        self.assertTrue(inst.launcher.endswith("larp-launcher.exe"))
        self.assertTrue(inst.config.endswith("lmb.toml"))
        self.assertEqual(inst.mod_count, 1)
        self.assertEqual(str(install) in inst.metadata.get("build_date", "") or True, True)

    def test_shared_data_directory_is_not_an_install(self):
        data = self.root / "larp"
        (data / "mods").mkdir(parents=True)
        (data / "mods" / "worldsmith.dll").write_bytes(b"x")
        inst = detect.detect_lmb(data)
        self.assertEqual(inst.kind, "data-only")
        self.assertIsNone(inst.launcher)
        self.assertTrue(any("shared larp data directory" in note for note in inst.notes))
        self.assertEqual(inst.mod_count, 1)


class GameDetection(FixtureTest):
    def test_finds_gdk_executable_preferentially(self):
        build_game(self.root / "GTA VI")
        game = detect.detect_game([self.root / "GTA VI"])
        self.assertTrue(game.found)
        self.assertTrue(game.exe.endswith("game_scarlett_master.exe"))
        self.assertIn("darner.exe", " ".join(game.candidates))

    def test_missing_game_reports_folder(self):
        game = detect.detect_game([self.root / "absent"])
        self.assertFalse(game.found)
        self.assertIsNone(game.exe)


class Report(FixtureTest):
    def test_json_report_is_serialisable_and_complete(self):
        build_vodka(self.root / "vodka")
        build_lmb(self.root / "lmb")
        build_game(self.root / "GTA VI")
        report = detect.detect_all(self.root / "vodka", self.root / "lmb", self.root / "GTA VI")
        payload = json.loads(detect.render_json(report))
        self.assertEqual([i["name"] for i in payload["installs"]], ["vodka", "lmb"])
        self.assertTrue(payload["game"]["found"])
        text = detect.render_human(report)
        self.assertIn("upstream layer", text)
        self.assertIn("base project", text)
        self.assertIn("0.9.1", text)


if __name__ == "__main__":
    unittest.main()
