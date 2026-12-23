# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

import os
import sys
import unittest
from pathlib import Path

from gozvi import detect, launch, profile
from tests.fixtures import FixtureTest, build_lmb, build_vodka


def make_profile():
    return profile.from_document({
        "schema": 1, "name": "launch-test", "runner": "vodka",
        "display": {"frame_rate": 120},
        "streaming": {"frame_pacing": "on"},
    })


class Prepare(FixtureTest):
    def test_vodka_spec_points_at_the_launcher_and_install_folder(self):
        root = build_vodka(self.root / "vodka")
        install = detect.detect_vodka(root)
        spec = launch.prepare("vodka", install, make_profile())
        self.assertEqual(spec.exe, root / "vodka-launcher.exe")
        self.assertEqual(spec.cwd, root)
        self.assertEqual(spec.env["LARP_FRAME_RATE"], "120")
        self.assertEqual(spec.env["LARP_FRAME_PACING"], "1")
        self.assertEqual(len(spec.env), 2, "only GozVI's own variables are set")
        self.assertTrue(any("no documented command line" in note for note in spec.notes))

    def test_lmb_spec_adds_play_and_optional_profile(self):
        install = detect.detect_lmb(build_lmb(self.root / "lmb"))
        spec = launch.prepare("lmb", install, None)
        self.assertEqual(spec.args, ["--play"])
        spec = launch.prepare("lmb", install, None, lmb_profile="balanced")
        self.assertEqual(spec.args, ["--play", "--profile", "balanced"])

    def test_missing_launcher_is_a_clear_error(self):
        data_only = self.root / "larp"
        (data_only / "mods").mkdir(parents=True)
        install = detect.detect_lmb(data_only)
        with self.assertRaises(launch.LaunchError) as caught:
            launch.prepare("lmb", install, None)
        self.assertIn("no launcher executable", str(caught.exception))
        self.assertIn("--exe", str(caught.exception))

    def test_env_file_is_merged_over_the_profile(self):
        install = detect.detect_vodka(build_vodka(self.root / "vodka"))
        env_file = self.root / "extra.env"
        env_file.write_text("# comment\nLARP_FRAME_RATE=60\nLARP_EXTRA=yes\n", encoding="utf-8")
        spec = launch.prepare("vodka", install, make_profile(), env_file=env_file)
        self.assertEqual(spec.env["LARP_FRAME_RATE"], "60")
        self.assertEqual(spec.env["LARP_EXTRA"], "yes")

    def test_unknown_runner_is_rejected(self):
        with self.assertRaises(launch.LaunchError):
            launch.prepare("cnf-larp", detect.detect_vodka(self.root / "nope"), None)


class Run(FixtureTest):
    """Run a real child process (this interpreter) to prove env, cwd and tracking."""

    def setUp(self):
        super().setUp()
        self.vodka_root = build_vodka(self.root / "vodka")
        self.install = detect.detect_vodka(self.vodka_root)
        self.dump = self.root / "dump.py"
        self.dump.write_text(
            "import os, sys, pathlib\n"
            "pathlib.Path(sys.argv[1]).write_text(\n"
            "    str(pathlib.Path.cwd()) + '\\n' +\n"
            "    '\\n'.join(f'{k}={os.environ[k]}' for k in sorted(os.environ) if k.startswith('LARP_')))\n"
            "sys.exit(int(sys.argv[2]))\n", encoding="utf-8")
        self.out = self.root / "dump.txt"

    def test_child_gets_the_environment_cwd_and_exit_code_is_tracked(self):
        spec = launch.prepare("vodka", self.install, make_profile(), exe=Path(sys.executable),
                              extra_args=[str(self.dump), str(self.out), "7"])
        result = launch.run(spec)
        self.assertEqual(result.returncode, 7)
        self.assertGreater(result.pid, 0)
        self.assertGreaterEqual(result.seconds, 0)
        lines = self.out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(Path(lines[0]).resolve(), self.vodka_root.resolve(),
                         "cwd must be the install folder")
        self.assertIn("LARP_FRAME_RATE=120", lines)
        self.assertIn("LARP_FRAME_PACING=1", lines)

    def test_a_launch_is_recorded(self):
        spec = launch.prepare("vodka", self.install, None, exe=Path(sys.executable),
                              extra_args=[str(self.dump), str(self.out), "0"])
        launch.run(spec)
        record = self.home / "logs" / "launches.jsonl"
        self.assertTrue(record.is_file())
        text = record.read_text(encoding="utf-8")
        self.assertIn('"runner": "vodka"', text)
        self.assertIn('"returncode": 0', text)

    def test_detach_returns_without_waiting(self):
        spec = launch.prepare("vodka", self.install, None, exe=Path(sys.executable),
                              extra_args=[str(self.dump), str(self.out), "0"])
        result = launch.run(spec, detach=True)
        self.assertEqual(result.returncode, -1)
        self.assertIn("detached", launch.render_result(result))
        # Let the detached child finish so the temp tree can be removed.
        import time
        deadline = time.time() + 10
        while not self.out.exists() and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)

    def test_missing_executable_is_reported(self):
        spec = launch.prepare("vodka", self.install, None, exe=self.root / "nope.exe")
        with self.assertRaises(launch.LaunchError) as caught:
            launch.run(spec)
        self.assertIn("could not start", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
