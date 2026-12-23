# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""The gate has to bite: fail closed, and prove that every assertion is load-bearing.

Three kinds of test live here.

* **Fail closed.** A run that was asked for replacement shaders and for W-hold
  frames cannot pass without them. These are the two holes IMP-108 reproduced
  as a PASS on the person-facing path, so they get end-to-end tests, not only
  unit tests.
* **The threshold is enforced, not documented.** The clean-tick rule comes from
  the CLI default, and a test asserts that default: loosening it used to leave
  the whole suite green.
* **The meta-test.** For each assertion, the rig's own source is copied, that
  one assertion is disabled, and `selftest` must go red. A suite that stays
  green when an assertion is deleted documents intent; this one enforces it.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gozvi_verify import logparse
from gozvi_verify.cli import build_parser

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
PY = sys.executable
FAKE = FIXTURES / "fake_runner.py"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

WINDOW_TITLE = "GozVI verify verdict-capture"

GOOD = [
    {"path": f"shots/{n:03d}_w-hold_1000{n}.png", "stage": "w-hold", "ok": True,
     "flat": False, "size": [3840, 2160], "method": "printwindow"}
    for n in (1, 2, 3)
]
FLAT = [dict(item, flat=True) for item in GOOD]


def rig(*args: str, timeout: float = 180.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, "-m", "gozvi_verify", *args],
        cwd=str(ROOT),
        env=ENV,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def feed(name: str, consecutive: int = 2) -> logparse.ConsoleFeed:
    console = logparse.ConsoleFeed(consecutive_required=consecutive)
    for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines():
        console.feed(line)
    return console


class ThresholdIsEnforced(unittest.TestCase):
    """The number the release story quotes (two consecutive zeros) is the number the code uses."""

    def test_run_and_parse_default_to_two_consecutive_zeros(self):
        parser = build_parser()
        self.assertEqual(parser.parse_args(["run"]).consecutive, 2)
        self.assertEqual(parser.parse_args(["parse", "x.log"]).consecutive, 2)

    def test_selftest_reads_the_threshold_from_the_cli(self):
        result = rig("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("release threshold in force: 2 consecutive zero ticks", result.stdout)

    def test_parse_of_the_single_trailing_zero_fails_without_a_flag(self):
        result = rig("parse", str(FIXTURES / "fail_one_zero.log"))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("never 2 consecutive ticks at 0", result.stdout)


class FolderIsRequired(unittest.TestCase):
    """No replacement folder, no verdict about shaders."""

    def test_judge_fails_when_a_folder_is_required_and_none_was_named(self):
        judgement = logparse.judge(feed("pass.log"), expect_folder=None, require_folder=True)
        self.assertEqual(judgement["verdict"], "fail")
        folder = judgement["assertions"]["folder"]
        self.assertEqual(folder["status"], "fail")
        self.assertIn("nothing about the shaders was tested", folder["reason"])

    def test_judge_still_skips_when_nobody_asked_for_a_folder(self):
        folder = logparse.judge(feed("pass.log"))["assertions"]["folder"]
        self.assertEqual(folder["status"], "skip")

    def test_a_folder_read_without_usable_is_a_failure(self):
        judgement = logparse.judge(
            feed("fail_folder_usable_missing.log"), expect_folder="C:\\GozVI\\shaders\\replace"
        )
        self.assertEqual(judgement["verdict"], "fail")
        self.assertIn("did not report usable=", judgement["assertions"]["folder"]["reason"])

    def test_parse_refuses_a_log_that_named_no_folder(self):
        result = rig("parse", str(FIXTURES / "fail_folder_never_read.log"), "--require-replace")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no replacement folder", result.stdout)

    def test_run_refuses_to_launch_without_a_replacement_folder(self):
        result = rig(
            "run", "--runner", PY, "--game-exe", PY, "--require-replace", "--no-capture",
            "--out", tempfile.mkdtemp(prefix="gozvi-nofolder-"),
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, output)
        self.assertIn("no replacement folder: this check requires one", output)
        self.assertNotIn("started pid", output)

    def test_doctor_refuses_when_a_folder_is_required(self):
        result = rig("doctor", "--runner", PY, "--game-exe", PY, "--require-replace")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("replace folder: REQUIRED", output)


class CapturesFeedTheVerdict(unittest.TestCase):
    """A PASS says the visual check happened; so the visual check has to have happened."""

    def test_minimum_counts_only_non_flat_frames(self):
        self.assertEqual(logparse.captures_status(GOOD, minimum=3)["status"], "pass")
        self.assertEqual(logparse.captures_status(GOOD[:2], minimum=3)["status"], "fail")
        self.assertEqual(logparse.captures_status(FLAT, minimum=3)["status"], "fail")
        self.assertEqual(logparse.captures_status([], minimum=3)["status"], "fail")
        self.assertEqual(logparse.captures_status(None, minimum=0)["status"], "skip")

    def test_flat_frames_are_named_in_the_reason(self):
        status = logparse.captures_status(FLAT, minimum=3)
        self.assertIn("3 flat/black", status["reason"])

    def test_a_blank_frame_is_not_evidence(self):
        blank = [dict(item, blank=True) for item in GOOD]
        status = logparse.captures_status(blank, minimum=3)
        self.assertEqual(status["status"], "fail")
        self.assertEqual(status["usable"], 0)
        self.assertIn("3 blank", status["reason"])

    def test_frames_from_another_stage_do_not_count(self):
        other = [dict(item, stage="after-move") for item in GOOD]
        self.assertEqual(logparse.captures_status(other, minimum=3)["status"], "fail")

    def test_a_run_without_a_window_fails_its_capture_requirement(self):
        out = Path(tempfile.mkdtemp(prefix="gozvi-nocap-"))
        self.addCleanup(shutil.rmtree, out, True)
        result = rig(
            "run",
            "--runner", f'"{PY}" "{FAKE}" --mode pass --pace 0.1',
            "--game-exe", PY,
            "--plan-file", "plans/smoke.json",
            "--window-title", "no such window for this test",
            "--replace", str(FIXTURES),
            "--min-captures", "3",
            "--out", str(out),
            "--max-seconds", "90",
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        report = json.loads((next(out.iterdir()) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["assertions"]["captures"]["status"], "fail")
        self.assertIn("no w-hold screenshot was captured", report["assertions"]["captures"]["reason"])

    def test_a_real_window_supplies_the_frames_a_pass_needs(self):
        try:
            import PIL  # noqa: F401
            import tkinter  # noqa: F401
        except Exception:  # noqa: BLE001
            self.skipTest("needs Pillow and tkinter")
        if os.environ.get("GOZVI_SKIP_GUI") or os.name != "nt":
            self.skipTest("needs Windows with a desktop")
        out = Path(tempfile.mkdtemp(prefix="gozvi-caps-"))
        self.addCleanup(shutil.rmtree, out, True)
        plan = out / "burst-hold.json"
        plan.write_text(
            json.dumps({"stages": [{"type": "burst", "stage": "w-hold", "shots": 4, "interval_ms": 250}]}),
            encoding="utf-8",
        )
        window = subprocess.Popen(
            [PY, str(Path(__file__).resolve().parent / "win_fixture.py"), "--seconds", "25", "--title", WINDOW_TITLE],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        def close():
            window.terminate()
            try:
                window.wait(timeout=5)
            except subprocess.TimeoutExpired:
                window.kill()
        self.addCleanup(close)
        result = rig(
            "run",
            "--runner", f'"{PY}" "{FAKE}" --mode pass --pace 0.2',
            "--game-exe", PY,
            "--window-title", WINDOW_TITLE,
            "--plan-file", str(plan),
            "--replace", str(FIXTURES),
            "--min-captures", "3",
            "--out", str(out),
            "--max-seconds", "120",
        )
        output = result.stdout + result.stderr
        report = json.loads((next(p for p in out.iterdir() if p.is_dir()) / "report.json").read_text(encoding="utf-8"))
        captures = report["assertions"]["captures"]
        self.assertEqual(captures["status"], "pass", output + json.dumps(captures))
        self.assertGreaterEqual(captures["usable"], 3)
        self.assertEqual(report["verdict"], "pass", output)
        self.assertEqual(result.returncode, 0, output)


class TimeoutIsAFailure(unittest.TestCase):
    def test_a_run_that_runs_out_of_time_cannot_pass(self):
        self.assertEqual(
            logparse.judge(feed("pass.log"), over_budget="out of time")["verdict"], "fail"
        )

    def test_the_rig_exits_non_zero_when_the_watchdog_fires(self):
        out = Path(tempfile.mkdtemp(prefix="gozvi-timeout-"))
        self.addCleanup(shutil.rmtree, out, True)
        plan = out / "two-stages.json"
        plan.write_text(
            json.dumps({"stages": [
                {"type": "wait_exit", "stage": "run", "timeout": 60.0},
                {"type": "burst", "stage": "after", "shots": 1, "interval_ms": 10},
            ]}),
            encoding="utf-8",
        )
        result = rig(
            "run",
            "--runner", f'"{PY}" "{FAKE}" --mode pass --pace 1.5',
            "--game-exe", PY,
            "--plan-file", str(plan),
            "--no-capture",
            "--replace", str(FIXTURES),
            "--out", str(out),
            "--max-seconds", "2",
        )
        output = result.stdout + result.stderr
        report = json.loads((next(out.iterdir()) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["exit_reason"], "timeout", output)
        self.assertEqual(report["verdict"], "fail", output)
        self.assertEqual(result.returncode, 1, output)
        self.assertEqual(report["assertions"]["budget"]["status"], "fail")


class MirrorIsJudged(unittest.TestCase):
    """LARP_LOG_FILE is read when the pipe lost everything, and the report says so."""

    def test_the_mirror_is_used_when_the_pipe_captured_nothing(self):
        from gozvi_verify.session import mirror_source

        tmp = Path(tempfile.mkdtemp(prefix="gozvi-mirror-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        mirror = tmp / "runner-mirror.log"
        lines = [
            "2026-12-23T10:02:03Z  INFO larp_gpu::shader_replace: shader replacements: folder read "
            "folder=C:\\GozVI\\shaders\\replace usable=111 refused=0",
            "2026-12-23T10:02:24Z  INFO larp_gpu::host: 58.4 fps, 3408 draws/frame; dropped per frame: "
            "0 without a host pipeline (0 being made)",
            "2026-12-23T10:02:29Z  INFO larp_gpu::host: 58.9 fps, 3407 draws/frame; dropped per frame: "
            "0 without a host pipeline (0 being made)",
        ]
        mirror.write_text("\n".join(lines) + "\n", encoding="utf-8")
        console = logparse.ConsoleFeed()
        result = mirror_source(console, mirror)
        self.assertEqual(result["source"], "mirror")
        self.assertEqual(result["mirror_lines"], 3)
        self.assertEqual(result["mirror_ticks"], 2)
        self.assertEqual(console.lines, 3)

    def test_a_healthy_pipe_is_left_alone(self):
        from gozvi_verify.session import mirror_source

        tmp = Path(tempfile.mkdtemp(prefix="gozvi-mirror-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        mirror = tmp / "runner-mirror.log"
        mirror.write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
        console = logparse.ConsoleFeed()
        console.feed("one")
        console.feed("two")
        result = mirror_source(console, mirror)
        self.assertEqual(result["source"], "pipe")
        self.assertEqual(console.lines, 2)
        self.assertEqual(result["missing"], 2)


# -- the meta-test ---------------------------------------------------------

MUTATIONS = [
    # (what the mutation disables, file, exact source text, replacement)
    ("drops: two consecutive zeros become one", "gozvi_verify/logparse.py",
     "        need = self.consecutive_required", "        need = 1"),
    ("drops: converging and then regressing is allowed", "gozvi_verify/logparse.py",
     "        elif final_run < need:", "        elif False:"),
    ("refusals: a refusal line no longer fails", "gozvi_verify/logparse.py",
     '            "status": "pass" if not items else "fail",', '            "status": "pass",'),
    ("folder: a read with no usable= passes", "gozvi_verify/logparse.py",
     "        if usable is None:", "        if False:"),
    ("folder: a folder that was requested and never read passes", "gozvi_verify/logparse.py",
     "        if not self.folder_reads:\n            return {\n                \"status\": \"fail\",",
     "        if not self.folder_reads:\n            return {\n                \"status\": \"pass\","),
    ("folder: a required folder may be absent", "gozvi_verify/logparse.py",
     "            if require_folder:", "            if False:"),
    ("captures: nothing captured passes", "gozvi_verify/logparse.py",
     '        if not items:\n            status, reason = "fail", f"no {stage} screenshot was captured"',
     '        if not items:\n            status, reason = "pass", None'),
    ("captures: flat/black frames count as evidence", "gozvi_verify/logparse.py",
     '    usable = [c for c in items if c.get("ok") and not c.get("flat") and not c.get("blank")]',
     '    usable = [c for c in items if c.get("ok") and not c.get("blank")]'),
    ("captures: blank frames count as evidence", "gozvi_verify/logparse.py",
     '    usable = [c for c in items if c.get("ok") and not c.get("flat") and not c.get("blank")]',
     '    usable = [c for c in items if c.get("ok") and not c.get("flat")]'),
    ("signals: device loss and panic stop being fatal", "gozvi_verify/logparse.py",
     '        fatal = [k for k in ("panic", "device_lost") if k in self.signals]', "        fatal = []"),
    ("threshold: the CLI --consecutive default loosened 2 -> 1", "gozvi_verify/cli.py",
     'run.add_argument("--consecutive", type=int, default=2, help="zero ticks required (default 2)")',
     'run.add_argument("--consecutive", type=int, default=1, help="zero ticks required (default 2)")'),
]


class MetaTest(unittest.TestCase):
    """Disable one assertion at a time; `selftest` must go red for every one."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gozvi-meta-"))
        cls.pristine = cls.tmp / "pristine"
        shutil.copytree(
            ROOT, cls.pristine,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".runs", "runs", "shots"),
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def run_selftest(self, tree: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [PY, "-m", "gozvi_verify", "selftest"],
            cwd=str(tree), env=ENV, capture_output=True, text=True, timeout=120,
        )

    def test_the_pristine_copy_is_green(self):
        result = self.run_selftest(self.pristine)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_assertion_is_load_bearing(self):
        for name, relative, old, new in MUTATIONS:
            with self.subTest(mutation=name):
                tree = self.tmp / ("mut-" + name.split(":")[0].replace(" ", "-") + str(abs(hash(name)) % 10000))
                shutil.copytree(self.pristine, tree)
                self.addCleanup(shutil.rmtree, tree, True)
                target = tree / relative
                source = target.read_text(encoding="utf-8")
                self.assertIn(old, source, f"{name}: the mutation no longer applies to {relative}")
                target.write_text(source.replace(old, new, 1), encoding="utf-8")
                result = self.run_selftest(tree)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, f"{name}: selftest still passed with this assertion disabled\n{output}")
                self.assertIn("FAIL", output, f"{name}: selftest did not report which fixture broke\n{output}")


if __name__ == "__main__":
    unittest.main()
