# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""run-verification.ps1 is the file whose sentence a person acts on, so it is tested too.

Every test here works on a throwaway copy of the folder, or on a hand-built run
folder, so nothing launches the game and nothing writes into the delivered tree.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gozvi_verify import logparse, report

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
PY = sys.executable
PS = "powershell"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", GOZVI_VERIFY_NONINTERACTIVE="1")

GOOD = [
    {"path": f"shots/{n:03d}_w-hold_1000{n}.png", "stage": "w-hold", "ok": True,
     "flat": False, "size": [3840, 2160], "method": "printwindow"}
    for n in (1, 2, 3)
]


def wrapper(tree: Path, *args: str, env: dict | None = None, timeout: float = 240.0):
    return subprocess.run(
        [PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tree / "run-verification.ps1"),
         *args, "-NoOpen", "-NoPrompt"],
        cwd=str(tree),
        env=ENV if env is None else env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def text_of(proc) -> str:
    return (proc.stdout or "") + (proc.stderr or "")


def build_run(
    directory: Path,
    fixture: str,
    *,
    expect_folder: str | None = None,
    require_folder: bool = False,
    captures: list[dict] | None = None,
    min_captures: int = 0,
) -> Path:
    """A run folder shaped exactly like the rig's own, judged from a stored fixture."""
    console = logparse.ConsoleFeed()
    for line in (FIXTURES / fixture).read_text(encoding="utf-8").splitlines():
        console.feed(line)
    judgement = logparse.judge(
        console,
        expect_folder=expect_folder,
        require_folder=require_folder,
        captures=captures,
        min_captures=min_captures,
    )
    data = report.build(
        label="wrapper-test",
        inputs={"replace_dir": expect_folder, "game_exe": "game.exe", "started_at": "2026-12-23T10:00:00"},
        judgement=judgement,
        console={"log": "console.log", "lines": console.lines},
        stages=[{"type": "hold", "stage": "w-hold", "status": "ok", "seconds": 4.6}],
        captures=captures or [],
        runner={"command_line": "larp.exe run game.exe --console series-s --execute --"},
        exit_reason="stages-complete",
        notes=[],
        conditions={"resolution": "3840x2160", "refresh_hz": 240, "windows_build": "10.0.26100"},
    )
    report.write(data, directory)
    return directory


class TheWrapperSaysPassOnlyForEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gozvi-wrap-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_a_complete_pass_is_printed_as_pass(self):
        run = build_run(
            self.tmp / "pass",
            "pass.log",
            expect_folder="C:\\GozVI\\shaders\\replace",
            captures=GOOD,
            min_captures=3,
        )
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        output = text_of(proc)
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("PASS - 111 replacement shaders loaded", output)
        self.assertIn("3 W-hold frame(s) captured", output)
        self.assertIn("rounds this figure to whole numbers", output)
        self.assertNotIn("FAIL", output)

    def test_the_old_blocker_can_no_longer_print_pass(self):
        # exactly the report IMP-108 reproduced: clean console, no folder, no shots
        run = build_run(self.tmp / "nofolder", "pass.log")
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        output = text_of(proc)
        self.assertEqual(proc.returncode, 1, output)
        self.assertNotIn("PASS", output)
        self.assertIn("no replacement shaders were loaded", output)

    def test_a_folder_that_was_required_but_not_named_never_passes(self):
        run = build_run(self.tmp / "required", "pass.log", require_folder=True)
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        self.assertEqual(proc.returncode, 1, text_of(proc))
        self.assertIn("this check requires one", text_of(proc))

    def test_a_clean_console_with_no_frames_never_passes(self):
        run = build_run(
            self.tmp / "nocaps", "pass.log",
            expect_folder="C:\\GozVI\\shaders\\replace", captures=[], min_captures=3,
        )
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        self.assertEqual(proc.returncode, 1, text_of(proc))
        self.assertIn("visual check produced nothing usable", text_of(proc))

    def test_all_flat_frames_never_pass(self):
        flat = [dict(item, flat=True) for item in GOOD]
        run = build_run(
            self.tmp / "flat", "pass.log",
            expect_folder="C:\\GozVI\\shaders\\replace", captures=flat, min_captures=3,
        )
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        self.assertEqual(proc.returncode, 1, text_of(proc))
        self.assertIn("flat/black", text_of(proc))

    def test_a_refusal_is_a_fail_naming_the_hash(self):
        run = build_run(self.tmp / "refused", "fail_refused.log", expect_folder="C:\\GozVI\\shaders\\replace")
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        output = text_of(proc)
        self.assertEqual(proc.returncode, 1, output)
        self.assertIn("3f9a1c0d77be2a41", output)
        self.assertIn("refused", output)

    def test_a_folder_with_no_usable_shader_is_a_fail(self):
        run = build_run(self.tmp / "empty", "fail_folder_empty.log", expect_folder="C:\\GozVI\\shaders\\replace")
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(run))
        self.assertEqual(proc.returncode, 1, text_of(proc))
        self.assertIn("shader folder was not usable", text_of(proc))

    def test_a_run_folder_without_a_report_is_a_fail(self):
        empty = self.tmp / "empty-run"
        empty.mkdir()
        proc = wrapper(ROOT, "-JudgeOnly", "-RunDir", str(empty))
        self.assertEqual(proc.returncode, 1, text_of(proc))
        self.assertIn("no report.json", text_of(proc))


class TheMachineCheckRefusesToStartWithoutShaders(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gozvi-wrap-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def copy_tree(self) -> Path:
        tree = self.tmp / "copy" / "verify"
        shutil.copytree(
            ROOT, tree,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".runs", "runs", "shots", "*.png"),
        )
        return tree

    def test_a_missing_build_stops_before_the_game_starts(self):
        tree = self.copy_tree()
        env = dict(ENV, GOZVI_VERIFY_RUNNER=str(self.tmp / "no build" / "larp.exe"),
                   GOZVI_VERIFY_GAME_EXE=PY, GOZVI_VERIFY_REPLACE=str(FIXTURES))
        proc = wrapper(tree, "-DoctorOnly", env=env)
        output = text_of(proc)
        self.assertEqual(proc.returncode, 2, output)
        self.assertIn("The GozVI build was not found", output)
        self.assertIn("Not starting the game", output)

    def test_a_missing_shader_folder_stops_the_machine_check(self):
        tree = self.copy_tree()
        env = dict(ENV, GOZVI_VERIFY_RUNNER=PY, GOZVI_VERIFY_GAME_EXE=PY)
        env.pop("GOZVI_VERIFY_REPLACE", None)
        proc = wrapper(tree, "-DoctorOnly", env=env)
        output = text_of(proc)
        self.assertEqual(proc.returncode, 2, output)
        self.assertIn("No replacement shader folder was found", output)
        self.assertNotIn("The machine check passed", output)
        self.assertIn("Not starting the game", output)

    def test_the_shipped_config_pins_no_local_path(self):
        config = json.loads((ROOT / "run-verification.json").read_text(encoding="utf-8"))
        for key in ("runner", "replace"):
            self.assertEqual(config[key], "", f"{key} must stay empty until a person sets it")
        text = (ROOT / "run-verification.json").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"[A-Za-z]:\\Users")

    def test_the_real_pair_passes_the_machine_check(self):
        """On the shipped folder: the merged build and the shader slice beside it, nothing else."""
        proc = wrapper(ROOT, "-DoctorOnly")
        output = text_of(proc)
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("The machine check passed", output)
        self.assertIn("gozvi-runtime-", output)
        self.assertIn("shader-replace", output)
        self.assertNotIn(".capy\work", output.lower())  # no pre-rename staged binary

    def test_a_python_run_from_the_tree_writes_no_pyc(self):
        tree = self.copy_tree()
        shaders = self.tmp / "shaders"
        shaders.mkdir()
        (shaders / "3f9a1c0d77be2a41.pixel.dxil").write_bytes(b"DXIL")
        env = dict(ENV, GOZVI_VERIFY_RUNNER=PY, GOZVI_VERIFY_GAME_EXE=PY,
                   GOZVI_VERIFY_REPLACE=str(shaders))
        env.pop("PYTHONDONTWRITEBYTECODE", None)  # the wrapper must set it itself
        proc = wrapper(tree, "-DoctorOnly", env=env)
        self.assertEqual(proc.returncode, 0, text_of(proc))
        leftovers = [p for p in tree.rglob("*.pyc")] + [p for p in tree.rglob("__pycache__")]
        self.assertEqual(leftovers, [], f"bytecode written into the tree: {leftovers}")


class TheWrapperRunsTheRigEndToEnd(unittest.TestCase):
    """A whole PASS and a whole FAIL through the wrapper, on the fake runner."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gozvi-wrap-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tree = self.tmp / "copy" / "verify"
        shutil.copytree(
            ROOT, self.tree,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".runs", "runs", "shots"),
        )
        self.shaders = self.tmp / "shader-replace"
        self.shaders.mkdir()
        (self.shaders / "3f9a1c0d77be2a41.pixel.dxil").write_bytes(b"DXIL")

    def run_through(self, mode: str):
        extra = f"--plan-file plans/smoke.json --no-capture --max-seconds 90 --out {self.tree / '.runs'}"
        env = dict(ENV,
                   GOZVI_VERIFY_RUNNER=f'"{PY}" "{FIXTURES / "fake_runner.py"}" --mode {mode} --pace 0.1',
                   GOZVI_VERIFY_GAME_EXE=PY,
                   GOZVI_VERIFY_REPLACE=str(self.shaders),
                   GOZVI_VERIFY_EXTRA=extra)
        return wrapper(self.tree, env=env)

    def test_a_pass_run_exits_zero(self):
        proc = self.run_through("pass")
        output = text_of(proc)
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("PASS - 111 replacement shaders loaded", output)
        # --no-capture is the only way past the frame requirement, and the PASS
        # line then says so instead of implying a visual check happened.
        self.assertIn("capture step was switched off", output)

    def test_a_failing_run_exits_one(self):
        proc = self.run_through("fail")
        output = text_of(proc)
        self.assertEqual(proc.returncode, 1, output)
        self.assertIn("FAIL", output)
        self.assertIn("kept dropping draws", output)

    def test_the_wrapper_leaves_the_run_card_and_the_report(self):
        proc = self.run_through("pass")
        self.assertEqual(proc.returncode, 0, text_of(proc))
        runs = [p for p in (self.tree / ".runs").iterdir() if p.is_dir()]
        self.assertEqual(len(runs), 1, runs)
        for name in ("report.json", "summary.md", "report.html", "console.log"):
            self.assertTrue((runs[0] / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
