# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

import json
import tempfile
import unittest
from pathlib import Path

from gozvi_verify import logparse, report

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def feed_file(name: str) -> logparse.ConsoleFeed:
    feed = logparse.ConsoleFeed()
    for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines():
        feed.feed(line)
    return feed


def build(name: str, expect: str | None = None) -> dict:
    feed = feed_file(name)
    return report.build(
        label="test",
        inputs={"replace_dir": expect, "game_exe": "x.exe", "started_at": "2026-12-23T10:00:00"},
        judgement=logparse.judge(feed, expect_folder=expect),
        console={"log": "console.log", "lines": feed.lines},
        stages=[],
        captures=[],
        runner={"command_line": "larp.exe run x.exe --console series-s --execute --"},
        exit_reason="stages-complete",
    )


class Report(unittest.TestCase):
    def test_pass_report_is_json_serialisable_and_says_pass(self):
        data = build("pass.log")
        text = json.dumps(data)
        self.assertIn('"verdict": "pass"', text)
        self.assertEqual(data["schema"], "gozvi.verify/1")
        self.assertEqual(data["assertions"]["drops"]["converged_at_tick"], 3)
        self.assertEqual(data["assertions"]["refusals"]["count"], 0)

    def test_fail_report_names_the_hash(self):
        data = build("fail_refused.log")
        self.assertEqual(data["verdict"], "fail")
        self.assertEqual(data["assertions"]["refusals"]["hashes"], ["3f9a1c0d77be2a41"])

    def test_summary_is_readable(self):
        text = report.summary_markdown(build("fail_refused.log"))
        self.assertIn("Verdict: FAIL", text)
        self.assertIn("shader refusals", text)
        self.assertIn("3f9a1c0d77be2a41", text)
        self.assertIn("| tick | dropped |", text)

    def test_write_makes_two_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            json_path, md_path = report.write(build("pass.log"), Path(tmp))
            self.assertTrue(json_path.is_file())
            self.assertTrue(md_path.is_file())
            self.assertIn("Verdict: PASS", md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
