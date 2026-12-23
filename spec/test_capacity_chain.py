# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""The capacity the person stated, proved through the whole chain at once.

Frame generation goes to 6x; the frame-rate cap and the desired frame rate go to 720.
Above the ceiling a value is REFUSED - 721 is never clamped to 720 - and nothing in the chain
silently truncates, drops or rounds it. This test walks the chain in order: the generated
schema, the validator, the migrator (both forks and the alias layer), the CLI bridge and the
launcher's own list.

    python test_capacity_chain.py
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE.parent / "launcher" / "GozVI-Launcher.html"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "core"))

import migrate  # noqa: E402
import validate  # noqa: E402
from gozvi.schema import BY_KEY, normalize  # noqa: E402

SCHEMA_PATH = HERE / "gozvi.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def checker_for(doc):
    checker = validate.Checker(SCHEMA)
    checker.validate(doc, SCHEMA, "")
    validate.cross_checks(doc, SCHEMA, checker)
    return checker


def capacity_doc(rate=720, generation="6x", generator="mvfg"):
    return {"schema": 1, "frame": {"rate": rate, "desired_frame_rate": rate,
                                   "generation": generation, "generator": generator}}


class GeneratedSchemaTests(unittest.TestCase):
    def test_the_schema_is_the_generator_s_output(self):
        """A hand edit to gozvi.schema.json must not survive this test."""
        before = SCHEMA_PATH.read_bytes()
        subprocess.run([sys.executable, str(HERE / "build_schema.py")], cwd=str(HERE),
                       check=True, capture_output=True)
        self.assertEqual(before, SCHEMA_PATH.read_bytes(),
                         "gozvi.schema.json differs from what build_schema.py writes")

    def test_both_frame_rate_keys_stop_at_720(self):
        for key in ("rate", "desired_frame_rate"):
            maxima = [b["maximum"] for b in SCHEMA["$defs"]["frame"]["properties"][key]["anyOf"]
                      if "maximum" in b]
            self.assertEqual(maxima, [720], key)
        self.assertEqual(SCHEMA["x-gozvi"]["frame_rate_ceiling"], 720)

    def test_720_is_a_preset_and_6x_is_in_the_generation_enum(self):
        self.assertEqual(SCHEMA["$defs"]["frame"]["properties"]["rate"]["x-presets"][-1], 720)
        enum = SCHEMA["$defs"]["frame"]["properties"]["generation"]["enum"]
        self.assertEqual(enum, ["off", "2x", "3x", "4x", "5x", "6x"])
        self.assertIn("mvfg", SCHEMA["$defs"]["frame"]["properties"]["generator"]["enum"])


class ValidatorTests(unittest.TestCase):
    def test_720_and_6x_pass(self):
        checker = checker_for(capacity_doc())
        self.assertEqual(checker.errors, [])

    def test_721_is_refused_with_the_ceiling_named(self):
        checker = checker_for(capacity_doc(rate=721))
        messages = [m for p, m in checker.errors if p == "frame.rate"]
        self.assertTrue(messages, "721 must be an error, not a warning")
        self.assertIn("above the maximum 720", messages[0])
        self.assertFalse([w for p, w in checker.warnings if p == "frame.rate" and "is accepted" in w],
                         "an over-ceiling cap must not also be described as accepted")

    def test_desired_721_is_refused_too(self):
        doc = capacity_doc()
        doc["frame"]["desired_frame_rate"] = 721
        checker = checker_for(doc)
        self.assertTrue([e for p, e in checker.errors if p == "frame.desired_frame_rate"])

    def test_off_preset_below_the_ceiling_is_accepted_with_a_note(self):
        checker = checker_for(capacity_doc(rate=137))
        self.assertEqual(checker.errors, [])
        self.assertTrue([w for p, w in checker.warnings if p == "frame.rate" and "preset step" in w])

    def test_fixtures_agree_with_their_expectations(self):
        result = subprocess.run([sys.executable, str(HERE / "validate.py"), "--selftest"],
                                cwd=str(HERE), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("SELFTEST PASS", result.stdout)


class MigratorTests(unittest.TestCase):
    def _migrate_ini(self, body):
        schema, fields = migrate.load_schema()
        with tempfile.TemporaryDirectory() as tmp:
            ini = Path(tmp) / "settings.ini"
            ini.write_text(body, encoding="utf-8")
            return migrate.from_vodka(ini, None, schema, fields)

    def test_720_is_carried_verbatim(self):
        doc, notes, _ = self._migrate_ini("[picture]\nframe_rate = 720\nframe_generation = 6x\n"
                                          "frame_generator = mvfg\n")
        self.assertEqual(doc["frame"]["rate"], 720)
        self.assertEqual(doc["frame"]["generation"], "6x")
        self.assertEqual(doc["frame"]["generator"], "mvfg")
        self.assertFalse([n for n in notes if n.startswith("refused: ")])

    def test_721_is_refused_not_clamped(self):
        doc, notes, _ = self._migrate_ini("[picture]\nframe_rate = 721\n")
        self.assertNotIn("rate", doc.get("frame", {}), "721 must not appear in the output")
        self.assertNotEqual(doc.get("frame", {}).get("rate"), 720, "721 must not be clamped to 720")
        refused = [n for n in notes if n.startswith("refused: ")]
        self.assertTrue(refused, "the refusal must be reported, never silent")
        self.assertIn("above the 720 maximum", refused[0])

    def test_the_base_project_spellings_are_read_as_the_canonical_keys(self):
        """The alias layer: the base project spells the same ask fg_multiplier / fg_backend."""
        schema, fields = migrate.load_schema()
        body = ("[display]\nframe_rate = \"720\"\n"
                "[graphics]\nfg_multiplier = \"6x\"\nfg_backend = \"mvfg\"\n")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "lmb.toml"
            source.write_text(body, encoding="utf-8")
            doc, notes, missing = migrate.from_lmb(source, schema, fields)
        self.assertEqual(doc["frame"]["generation"], "6x")
        self.assertEqual(doc["frame"]["generator"], "mvfg")
        self.assertEqual(doc["frame"]["rate"], 720)
        self.assertNotIn("graphics.fg_multiplier", missing)
        self.assertNotIn("graphics.fg_backend", missing)

    def test_the_generated_toml_validates_and_round_trips(self):
        schema, fields = migrate.load_schema()
        body = "[picture]\nframe_rate = 720\nframe_generation = 6x\nframe_generator = mvfg\n"
        doc, _, _ = self._migrate_ini(body)
        self.assertEqual(checker_for(doc).errors, [])
        lmb = migrate.to_lmb(doc, fields, schema)
        self.assertEqual(lmb["graphics"]["frame_generation"], "6x")
        self.assertEqual(lmb["graphics"]["frame_generator"], "mvfg")
        self.assertEqual(lmb["display"]["frame_rate"], "720")


class CliTests(unittest.TestCase):
    def test_720_and_6x_are_accepted(self):
        self.assertEqual(normalize(BY_KEY["frame_rate"], 720), 720)
        self.assertEqual(normalize(BY_KEY["frame_generation"], "6x"), "6x")
        self.assertEqual(normalize(BY_KEY["frame_generator"], "mvfg"), "mvfg")

    def test_721_is_refused_by_the_cli_too(self):
        with self.assertRaisesRegex(ValueError, "above the maximum 720"):
            normalize(BY_KEY["frame_rate"], 721)

    def test_a_value_between_the_steps_is_accepted(self):
        self.assertEqual(normalize(BY_KEY["frame_rate"], 137), 137)


class LauncherTests(unittest.TestCase):
    """The launcher enforces the same ceiling; its steps come from the embedded catalogue."""

    def setUp(self):
        if not LAUNCHER.is_file():
            self.skipTest("launcher not beside the spec")
        self.html = LAUNCHER.read_text(encoding="utf-8")

    def _catalogue(self):
        block = re.search(r'<script id="settings-catalogue" type="application/json">(.*?)</script>',
                          self.html, re.S)
        self.assertIsNotNone(block, "the launcher carries no settings catalogue")
        return json.loads(block.group(1))

    def test_the_catalogue_is_the_current_schema(self):
        cat = self._catalogue()
        digest = hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()
        self.assertEqual(cat["schema_sha256"], digest, "launcher catalogue drifted from the schema")
        keys = {k["k"]: k for k in cat["keys"]}
        self.assertEqual(keys["frame.rate"]["mx"], 720)
        self.assertEqual(keys["frame.desired_frame_rate"]["mx"], 720)
        self.assertIn("6x", keys["frame.generation"]["en"])
        self.assertIn("mvfg", keys["frame.generator"]["en"])

    def test_the_ceiling_constant_and_inputs_are_720(self):
        self.assertIn("var FPS_MAX = 720;", self.html)
        self.assertEqual(self.html.count('id="inpFps" type="number" min="0" max="720"'), 1)
        self.assertEqual(self.html.count('id="inpFpsDesired" type="number" min="0" max="720"'), 1)

    def test_the_launcher_refuses_above_the_ceiling(self):
        self.assertEqual(self.html.count("v > FPS_MAX"), 2, "cap and desired must both refuse")
        self.assertIn("cap refuses 721", self.html)
        self.assertIn("desired refuses 721", self.html)
        self.assertNotIn("v > 1000", self.html)


if __name__ == "__main__":
    unittest.main()
