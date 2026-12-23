# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

import json
import unittest
from pathlib import Path

from gozvi_verify import logparse

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def feed_file(name: str, consecutive: int = 2) -> logparse.ConsoleFeed:
    feed = logparse.ConsoleFeed(consecutive_required=consecutive)
    for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines():
        feed.feed(line)
    return feed


def feed_lines(lines: list[str], consecutive: int = 2) -> logparse.ConsoleFeed:
    feed = logparse.ConsoleFeed(consecutive_required=consecutive)
    for line in lines:
        feed.feed(line)
    return feed


TICK = (
    "2026-12-23T10:02:09.771204Z  INFO larp_gpu::host: 58.4 fps, 17.1 ms/frame "
    "(8.0 ms preparing: copies 1.0 ms 11.2 MB; 8.4 ms on the GPU; 0.7 ms copying back 0.0 MB), "
    "3408 draws/frame; dropped per frame: {n} without a host pipeline (0 being made), "
    "0 indirect executions; the card about 96% busy"
)


class Fixtures(unittest.TestCase):
    def test_every_fixture_is_judged_as_expected(self):
        expectations = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(expectations), 10)
        for item in expectations:
            with self.subTest(fixture=item["file"]):
                feed = feed_file(item["file"], item.get("consecutive", 2))
                judgement = logparse.judge(
                    feed,
                    expect_folder=item.get("expect_folder"),
                    require_folder=item.get("require_folder", False),
                    captures=item.get("captures"),
                    min_captures=item.get("min_captures", 0),
                )
                failing = sorted(k for k, v in judgement["assertions"].items() if v["status"] == "fail")
                self.assertEqual(judgement["verdict"], item["verdict"])
                self.assertEqual(failing, sorted(item.get("fails", [])))


class TickParsing(unittest.TestCase):
    def test_tick_fields(self):
        feed = feed_lines([TICK.format(n=7)])
        self.assertEqual(len(feed.ticks), 1)
        tick = feed.ticks[0]
        self.assertEqual(tick.dropped, 7.0)
        self.assertEqual(tick.making, 0)
        self.assertAlmostEqual(tick.fps, 58.4)
        self.assertAlmostEqual(tick.draws, 3408.0)

    def test_carriage_returns_and_ansi_are_stripped(self):
        line = "\x1b[2m" + TICK.format(n=0) + "\x1b[0m\r"
        feed = feed_lines([line])
        self.assertEqual(len(feed.ticks), 1)
        self.assertNotIn("\x1b", feed.ticks[0].line)

    def test_a_line_about_drops_without_a_tick_is_not_a_tick(self):
        feed = feed_lines(
            [
                "2026-12-23T10:02:09.7Z  WARN larp_gpu::pipeline: 3 draws dropped, no host pipeline "
                "for the bound pipeline",
                "2026-12-23T10:02:09.8Z  DEBUG larp_gpu::host: draws dropped without a host pipeline: "
                "1.2 a frame, the shader did not load",
            ]
        )
        self.assertEqual(feed.ticks, [])


class DropsRule(unittest.TestCase):
    def test_two_consecutive_zeros_pass(self):
        feed = feed_lines([TICK.format(n=n) for n in (40, 0, 0 , 3, 0, 0)])
        status = feed.drops_status()
        self.assertEqual(status["status"], "pass")
        self.assertEqual(status["converged_at_tick"], 1)
        self.assertEqual(status["final_run"], 2)

    def test_one_zero_is_not_enough(self):
        feed = feed_lines([TICK.format(n=n) for n in (40, 0, 3, 0)])
        status = feed.drops_status()
        self.assertEqual(status["status"], "fail")
        self.assertEqual(status["converged_at_tick"], None)
        self.assertEqual(status["reason"], "never 2 consecutive ticks at 0")

    def test_converging_then_regressing_fails(self):
        feed = feed_lines([TICK.format(n=n) for n in (0, 0, 1)])
        status = feed.drops_status()
        self.assertEqual(status["status"], "fail")
        self.assertEqual(status["converged_at_tick"], 0)
        self.assertIn("regressed", status["reason"])
        self.assertEqual(status["final_run"], 0)

    def test_three_zeros_required_when_asked(self):
        feed = feed_lines([TICK.format(n=n) for n in (5, 0, 0, 0)], consecutive=3)
        self.assertEqual(feed.drops_status()["status"], "pass")
        feed = feed_lines([TICK.format(n=n) for n in (0, 0, 5)], consecutive=3)
        self.assertEqual(feed.drops_status()["status"], "fail")

    def test_no_ticks_fails(self):
        feed = feed_lines(["2026-12-23T10:02:09.7Z  INFO larp: nothing here"])
        status = feed.drops_status()
        self.assertEqual(status["status"], "fail")
        self.assertEqual(status["tick_count"], 0)


class Refusals(unittest.TestCase):
    WARN = (
        "2026-12-23T10:02:03.2Z  WARN larp_gpu::shader_replace: shader replacement refused: {why}; "
        "the translation is used file=C:\\GozVI\\shaders\\replace\\{hash}.pixel.dxil"
    )
    INTERFACE = (
        "2026-12-23T10:02:03.2Z  WARN larp_gpu::shader_replace: shader replacement interface refused: "
        "{why} file=C:\\GozVI\\shaders\\replace\\{hash}.pixel.interface"
    )

    def test_hash_and_stage_from_the_file_name(self):
        feed = feed_lines([self.WARN.format(why="not DXIL", hash="3f9a1c0d77be2a41")])
        item = feed.refusals[0]
        self.assertEqual(item["hash"], "3f9a1c0d77be2a41")
        self.assertEqual(item["stage"], "pixel")
        self.assertEqual(item["reason"], "not DXIL")
        self.assertFalse(item["interface"])

    def test_variant_prefix_still_counts(self):
        line = self.WARN.format(why="signature mismatch", hash="a1b2c3d4e5f60718").replace(
            "shader replacement refused", "sm 6.10 shader replacement refused"
        )
        feed = feed_lines([line])
        self.assertEqual(len(feed.refusals), 1)
        self.assertEqual(feed.refusals[0]["hash"], "a1b2c3d4e5f60718")

    def test_interface_refusal_is_flagged(self):
        feed = feed_lines([self.INTERFACE.format(why="no dxil beside it", hash="0badc0de12ab34cd")])
        self.assertEqual(len(feed.refusals), 1)
        self.assertTrue(feed.refusals[0]["interface"])
        self.assertEqual(feed.refusals_status()["hashes"], ["0badc0de12ab34cd"])

    def test_a_missing_hash_is_still_a_failure(self):
        feed = feed_lines(
            ["2026-12-23T10:02:03.2Z  WARN larp_gpu::shader_replace: shader replacement refused: no name"]
        )
        status = feed.refusals_status()
        self.assertEqual(status["status"], "fail")
        self.assertEqual(status["hashes"], [])

    def test_a_left_out_line_is_not_a_refusal(self):
        feed = feed_lines(
            [
                "2026-12-23T10:02:03.2Z  INFO larp_gpu::shader_replace: shader replacement left out on "
                "an NVIDIA GPU: the fog pass; the translation is used hash=4c1f0a91bb2e77d3"
            ]
        )
        self.assertEqual(feed.refusals, [])
        self.assertEqual(feed.signals["left_out"]["count"], 1)


class Folder(unittest.TestCase):
    def test_usable_zero_fails_when_a_folder_was_asked_for(self):
        feed = feed_file("fail_folder_empty.log")
        self.assertEqual(feed.folder_status("shaders\\replace")["status"], "fail")
        self.assertEqual(
            feed.folder_status("shaders\\replace")["reason"], "the folder was read and held no usable replacement"
        )

    def test_no_folder_requested_is_a_skip(self):
        self.assertEqual(feed_file("pass.log").folder_status(None)["status"], "skip")

    def test_folder_read_fields(self):
        read = feed_file("pass.log").folder_reads[0]
        self.assertEqual(read["usable"], 111)
        self.assertEqual(read["refused"], 0)


class Signals(unittest.TestCase):
    def test_device_loss_and_panic_are_fatal(self):
        feed = feed_file("fail_crash.log")
        status = feed.signals_status()
        self.assertEqual(status["status"], "fail")
        self.assertIn("panic", status["fatal"])
        self.assertIn("device_lost", status["fatal"])

    def test_fallbacks_are_notes_not_failures(self):
        feed = feed_file("pass_with_notes.log")
        self.assertEqual(feed.signals_status()["status"], "pass")
        self.assertEqual(feed.signals["fallback"]["count"], 1)
        self.assertEqual(feed.signals["left_out"]["count"], 2)

    def test_wait_until_wakes_on_a_later_line(self):
        import threading
        import time

        feed = logparse.ConsoleFeed()
        threading.Timer(0.05, lambda: feed.feed(TICK.format(n=0))).start()
        started = time.monotonic()
        self.assertTrue(feed.wait_until(lambda f: bool(f.ticks), 2.0))
        self.assertLess(time.monotonic() - started, 1.5)


if __name__ == "__main__":
    unittest.main()
