# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

import unittest
from pathlib import Path
from unittest import mock

from gozvi import detect, profile
from tests.fixtures import FixtureTest, build_lmb, build_vodka


def profile_for_apply():
    return profile.from_document({
        "schema": 1,
        "name": "apply-test",
        "runner": "vodka",
        "display": {"frame_rate": 120},
        "graphics": {"color_filter": 10, "vignette": "off"},
        "streaming": {"frame_pacing": "on"},
    })


class DryRun(FixtureTest):
    def setUp(self):
        super().setUp()
        self.vodka = detect.detect_vodka(build_vodka(self.root / "vodka"))
        self.lmb = detect.detect_lmb(self.root / "lmb-missing")
        self.settings = self.vodka.config

    def test_dry_run_writes_nothing_and_prints_the_plan(self):
        before = Path(self.settings).read_bytes()
        plan = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        rendered = plan.render()
        self.assertFalse(plan.written)
        self.assertEqual(Path(self.settings).read_bytes(), before, "dry run must not touch settings.ini")
        self.assertFalse((self.home / "backups").exists(), "dry run must not create backups")

        self.assertIn("Environment for the runner process (4):", rendered)
        self.assertIn("LARP_FRAME_RATE=120", rendered)
        self.assertIn("LARP_FRAME_PACING=1", rendered)
        self.assertIn("[picture] frame_rate: 60 -> 120", rendered)
        self.assertIn("+ [picture] color_filter = 10   (new key)", rendered)
        self.assertIn("[picture] vignette: on -> off", rendered)
        self.assertIn("Nothing was written", rendered)

    def test_unchanged_values_are_marked_unchanged(self):
        doc = {"schema": 1, "name": "same", "display": {"frame_rate": 60}}
        plan = profile.plan(profile.from_document(doc), self.vodka, self.lmb)
        self.assertIn("= [picture] frame_rate = 60   (unchanged)", plan.render())

    def test_options_without_ini_key_are_called_out(self):
        plan = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        notes = " ".join(plan.notes)
        self.assertIn("environment only", notes)
        self.assertIn("frame_pacing", notes)

    def test_missing_settings_ini_is_reported_not_crashed(self):
        (self.root / "vodka" / "data" / "ABC123" / "settings.ini").unlink()
        vodka = detect.detect_vodka(self.root / "vodka")
        plan = profile.plan(profile_for_apply(), vodka, self.lmb)
        self.assertEqual(plan.edits, [])
        self.assertIn("no settings.ini", " ".join(plan.notes))

    def test_lmb_runner_targets_lmb_toml(self):
        lmb = detect.detect_lmb(build_lmb(self.root / "lmb"))
        doc = profile.to_document(profile_for_apply())
        doc["runner"] = "lmb"
        plan = profile.plan(profile.from_document(doc), self.vodka, lmb)
        targets = {t["label"]: t["config"] for t in plan.targets}
        self.assertTrue(targets["lmb"].endswith("lmb.toml"))
        self.assertNotIn("vodka", targets, "an lmb-only profile must not plan upstream-layer edits")
        sections = {edit.section for edit in plan.edits}
        self.assertIn("(top level)", sections)
        self.assertIn("[overrides]", sections)


class Commit(FixtureTest):
    def setUp(self):
        super().setUp()
        self.vodka = detect.detect_vodka(build_vodka(self.root / "vodka"))
        self.lmb = detect.detect_lmb(self.root / "lmb-missing")
        self.settings = self.vodka.config

    def test_commit_backs_up_then_writes(self):
        plan = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        profile.commit(plan)
        self.assertTrue(plan.written)
        backups = list((self.home / "backups").rglob("settings.ini"))
        self.assertEqual(len(backups), 1)
        self.assertIn("frame_rate = 60", backups[0].read_text(encoding="utf-8"))
        text = Path(self.settings).read_text(encoding="utf-8")
        self.assertIn("frame_rate = 120", text)
        self.assertIn("color_filter = 10", text)
        self.assertIn("vignette = off", text)
        self.assertIn("; The compatibility layer's settings", text, "comments must survive")
        self.assertIn("mirror_quality = high", text, "untouched sections must survive")

    def test_second_apply_after_commit_finds_nothing_to_change(self):
        profile.commit(profile.plan(profile_for_apply(), self.vodka, self.lmb))
        again = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        text = again.render()
        self.assertNotIn("~ [picture]", text, "no value should still differ")
        self.assertNotIn("+ [picture]", text, "no key should still be missing")

    def test_commit_to_lmb_writes_overrides_and_native_keys(self):
        lmb = detect.detect_lmb(build_lmb(self.root / "lmb"))
        doc = profile.to_document(profile_for_apply())
        doc["runner"] = "lmb"
        plan = profile.plan(profile.from_document(doc), self.vodka, lmb)
        profile.commit(plan)
        import tomllib
        with open(lmb.config, "rb") as handle:
            written = tomllib.load(handle)
        self.assertEqual(written["display"]["frame_rate"], 120,
                         "the key is updated where lmb.toml already had it")
        self.assertEqual(written["overrides"]["LARP_FRAME_PACING"], "1")
        self.assertEqual(written["overrides"].get("LARP_RR_RAW", "0"), "0", "pre-existing overrides stay")


class BackupGuard(FixtureTest):
    def setUp(self):
        super().setUp()
        self.vodka = detect.detect_vodka(build_vodka(self.root / "vodka"))
        self.lmb = detect.detect_lmb(self.root / "lmb-missing")
        self.settings = self.vodka.config

    def test_refuses_when_a_backup_cannot_be_written(self):
        before = Path(self.settings).read_bytes()
        plan = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        with mock.patch("gozvi.profile.shutil.copy2", side_effect=OSError("disk is full")):
            with self.assertRaises(profile.ProfileError) as caught:
                profile.commit(plan)
        self.assertIn("refusing to apply: backup failed", str(caught.exception))
        self.assertEqual(Path(self.settings).read_bytes(), before, "nothing may be written")
        self.assertFalse(plan.written)

    def test_refuses_when_the_backup_folder_cannot_be_created(self):
        blocked = self.root / "blocked"
        blocked.write_text("this is a file, not a folder")
        before = Path(self.settings).read_bytes()
        plan = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        with self.assertRaises(profile.ProfileError):
            profile.commit(plan, blocked)
        self.assertEqual(Path(self.settings).read_bytes(), before)

    def test_refuses_when_the_target_itself_is_gone(self):
        plan = profile.plan(profile_for_apply(), self.vodka, self.lmb)
        self.settings_path = self.settings
        import os
        os.remove(self.settings)
        with self.assertRaises(profile.ProfileError) as caught:
            profile.commit(plan)
        self.assertIn("does not exist", str(caught.exception))

    def test_a_plan_without_edits_is_refused(self):
        doc = {"schema": 1, "name": "env-only", "streaming": {"frame_pacing": "on"}}
        plan = profile.plan(profile.from_document(doc), self.vodka, self.lmb)
        with self.assertRaises(profile.ProfileError):
            profile.commit(plan)


if __name__ == "__main__":
    unittest.main()
