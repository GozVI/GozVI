# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""End to end: the rig launches a process, reads its console, judges, reports.

The process is fixtures/fake_runner.py, which writes the same lines the layer
writes, so this proves launch, streaming, the LARP_LOG_FILE mirror, the plan
runner, the verdict and the exit code without the game.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAKE = ROOT / "fixtures" / "fake_runner.py"
PY = sys.executable


def rig(*args: str, timeout: float = 180.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, "-m", "gozvi_verify", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def fake(mode: str) -> str:
    return f'"{PY}" "{FAKE}" --mode {mode} --pace 0.1'


def report_in(root: Path) -> tuple[Path, dict]:
    runs = [p for p in root.iterdir() if p.is_dir()]
    assert len(runs) == 1, runs
    return runs[0], json.loads((runs[0] / "report.json").read_text(encoding="utf-8"))


class EndToEnd(unittest.TestCase):
    def run_mode(self, mode: str) -> tuple[subprocess.CompletedProcess, Path, dict]:
        tmp = Path(tempfile.mkdtemp(prefix="gozvi-e2e-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        result = rig(
            "run",
            "--runner",
            fake(mode),
            "--game-exe",
            PY,
            "--plan-file",
            "plans/smoke.json",
            "--no-capture",
            "--out",
            str(tmp),
            "--label",
            f"e2e-{mode}",
            "--max-seconds",
            "120",
        )
        run_dir, report = report_in(tmp)
        self.assertTrue((run_dir / "console.log").stat().st_size > 0)
        return result, run_dir, report

    def test_pass_run_exits_zero(self):
        result, run_dir, report = self.run_mode("pass")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(report["exit_reason"], "runner-exit")
        drops = report["assertions"]["drops"]
        self.assertEqual(drops["converged_at_tick"], 3)
        self.assertEqual(drops["final_run"], 3)
        self.assertTrue((run_dir / "summary.md").is_file())
        mirror = run_dir / "runner-mirror.log"
        self.assertTrue(mirror.is_file(), "LARP_LOG_FILE was not passed through")
        self.assertIn("dropped per frame", mirror.read_text(encoding="utf-8"))

    def test_persistent_drops_exit_one(self):
        result, _run_dir, report = self.run_mode("fail")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["assertions"]["drops"]["status"], "fail")

    def test_refusal_exits_one_and_carries_the_hash(self):
        result, _run_dir, report = self.run_mode("refused")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(report["assertions"]["refusals"]["hashes"], ["3f9a1c0d77be2a41"])

    def test_crash_is_a_fatal_signal(self):
        result, _run_dir, report = self.run_mode("crash")
        self.assertEqual(result.returncode, 1)
        self.assertIn("panic", report["assertions"]["signals"]["fatal"])
        self.assertIn("device_lost", report["assertions"]["signals"]["fatal"])

    def test_console_only_log_can_be_parsed_again(self):
        _result, run_dir, report = self.run_mode("pass")
        out = run_dir / "reparsed"
        again = rig("parse", str(run_dir / "console.log"), "--out", str(out))
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        reparsed = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(reparsed["verdict"], report["verdict"])
        self.assertEqual(
            reparsed["assertions"]["drops"]["converged_at_tick"],
            report["assertions"]["drops"]["converged_at_tick"],
        )

    def test_selftest_command_passes(self):
        expected = json.loads((ROOT / "fixtures" / "expected.json").read_text(encoding="utf-8"))
        result = rig("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"{len(expected)}/{len(expected)} fixtures judged as expected", result.stdout)

    def test_doctor_runs(self):
        result = rig("doctor", "--game-exe", PY, "--runner", PY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("window enumeration", result.stdout)


if __name__ == "__main__":
    unittest.main()
