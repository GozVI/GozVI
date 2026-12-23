# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""--runner takes an executable or a command line, and a Windows profile path
such as %USERPROFILE%\\My Docs\\... has spaces in it.

Reading the value with shlex alone split that path at the first space, so the
rig looked for %USERPROFILE%\\S and reported "runner not found". An argument that
names a file on disk is now that one path; a real command line still splits.
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gozvi_verify.cli import _split_command

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def rig(*args: str, timeout: float = 180.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, "-m", "gozvi_verify", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


class SplitCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gozvi-cli-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.spaced = self.tmp / "space test" / "bin" / "larp.exe"
        self.spaced.parent.mkdir(parents=True)
        self.spaced.write_bytes(b"MZ")
        self.plain = self.tmp / "plain" / "larp.exe"
        self.plain.parent.mkdir()
        self.plain.write_bytes(b"MZ")

    def test_existing_path_with_spaces_is_one_path(self):
        self.assertEqual(_split_command(str(self.spaced)), [str(self.spaced)])

    def test_existing_path_without_spaces_is_one_path(self):
        self.assertEqual(_split_command(str(self.plain)), [str(self.plain)])

    def test_two_token_command_line_still_splits(self):
        self.assertEqual(
            _split_command(f'"{PY}" "{ROOT / "fixtures" / "fake_runner.py"}" --mode pass'),
            [PY, str(ROOT / "fixtures" / "fake_runner.py"), "--mode", "pass"],
        )

    def test_quoted_path_with_spaces_is_one_path(self):
        self.assertEqual(_split_command(f'"{self.spaced}"'), [str(self.spaced)])

    def test_unquoted_path_that_does_not_exist_falls_back_to_a_command_line(self):
        missing = self.tmp / "space test" / "gone.exe"
        parts = _split_command(str(missing))
        self.assertGreater(len(parts), 1)
        self.assertEqual(parts[0], str(self.tmp / "space"))
        self.assertEqual(parts[-1], "test\\gone.exe")


class RunnerResolution(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gozvi-cli-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.spaced = self.tmp / "space test" / "bin" / "larp.exe"
        self.spaced.parent.mkdir(parents=True)
        self.spaced.write_bytes(b"MZ")
        self.nowhere = self.tmp / "no title" / "game.exe"

    def test_run_accepts_a_runner_path_with_spaces(self):
        result = rig("run", "--runner", str(self.spaced), "--game-exe", str(self.nowhere), "--no-capture")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, output)
        self.assertNotIn("runner not found", output)
        self.assertIn("title executable not found", output)

    def test_missing_runner_is_named_as_typed(self):
        missing = self.tmp / "space test" / "gone.exe"
        result = rig("run", "--runner", str(missing), "--game-exe", str(self.nowhere), "--no-capture")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, output)
        self.assertIn(f"runner not found: {missing}", output)

    def test_doctor_accepts_a_runner_path_with_spaces(self):
        result = rig("doctor", "--runner", str(self.spaced), "--game-exe", PY)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn(f"runner: {self.spaced}", output)


if __name__ == "__main__":
    unittest.main()
