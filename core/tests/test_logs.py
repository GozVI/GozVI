# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

import json
import unittest

from gozvi import detect, logs
from tests.fixtures import FixtureTest, build_lmb, build_vodka


class MfgLogParsing(unittest.TestCase):
    TEXT = (
        "[10:54:56.293] Session diagnostics (beta): every line carries local time; "
        '"Session end" closes a normal exit.\n'
        "[10:54:56.306] Session: process 25324 started 2026-12-23 10:54:49.183 local "
        "(UTC+03:00); log opened 7.1 s later\n"
        "[10:54:56.316] Display adapter: NVIDIA GeForce RTX 4090, driver 32.0.16.2147\n"
        "[10:54:56.516] Initial control: mode=follow multiplier=2x dynamicTarget=0 FPS\n"
        "[11:45:23.765] Latency monitor: state=4 frames=0 mean=3.5 ms 1%high=9.0 ms real=0.0 ms\n"
    )

    def test_header_fields(self):
        info = logs.parse_mfg_log(self.TEXT)
        self.assertEqual(info["pid"], "25324")
        self.assertEqual(info["started"], "2026-12-23 10:54:49.183")
        self.assertEqual(info["utc_offset"], "+03:00")
        self.assertEqual(info["adapters"], ["NVIDIA GeForce RTX 4090, driver 32.0.16.2147"])
        self.assertEqual(info["control"], "follow")
        self.assertEqual(info["multiplier"], "2x")
        self.assertEqual(info["last_stamp"], "11:45:23.765")
        self.assertEqual(info["latency_mean_ms"], "3.5")

    def test_the_diagnostics_header_is_not_a_session_end(self):
        info = logs.parse_mfg_log(self.TEXT)
        self.assertFalse(info["clean_end"], 'the words "Session end" in the header are not an exit')

    def test_an_actual_session_end_line_is_recognised(self):
        text = self.TEXT + "[11:59:01.500] Session end: exit code 0\n"
        self.assertTrue(logs.parse_mfg_log(text)["clean_end"])


class ReshadeLogParsing(unittest.TestCase):
    TEXT = (
        "11:56:48:165 [31124] | INFO  | [DLSS5 NR] NR-VRAM v2 now live_total=2674616320 "
        "process_local=18106728448 budget=22285635584 mode=reduced\n"
        "11:56:56:098 [31124] | INFO  | [DLSS5 NR] NR-EXP v1 t_ms=3718447 span_ms=1005 "
        "presents=99 served=0 verdict=ok busy=1 gap99_us=14000 gap_mean_us=10149 cost_us=12\n"
    )

    def test_present_pacing_is_derived_from_the_gap(self):
        info = logs.parse_reshade_log(self.TEXT)
        self.assertEqual(info["present_interval_ms"], 10.15)
        self.assertEqual(info["derived_present_hz"], 98.5)
        self.assertEqual(info["exp"]["presents"], "99")

    def test_vram_is_read(self):
        info = logs.parse_reshade_log(self.TEXT)
        self.assertEqual(info["vram"]["live_total"], "2674616320")
        self.assertEqual(info["vram"]["budget"], "22285635584")

    def test_zero_gap_does_not_divide_by_zero(self):
        text = "[DLSS5 NR] NR-EXP v1 presents=10 gap_mean_us=0\n"
        self.assertNotIn("present_interval_ms", logs.parse_reshade_log(text))


class Status(FixtureTest):
    def test_reports_sources_it_read(self):
        vodka = detect.detect_vodka(build_vodka(self.root / "vodka"))
        lmb = detect.detect_lmb(self.root / "lmb-missing")
        report = logs.collect(vodka, lmb)
        self.assertIn("RTXMFG proxy log", " ".join(report["vodka"]["sources"]))
        self.assertEqual(report["vodka"]["vram_observed"]["resolution"], "3840x2160")
        self.assertEqual(report["vodka"]["vram_observed"]["peak_used_mb"], 17686)

    def test_human_output_is_plain_about_a_missing_log(self):
        vodka = detect.detect_vodka(self.root / "absent")
        lmb = detect.detect_lmb(self.root / "absent")
        text = logs.render_human(logs.collect(vodka, lmb))
        self.assertIn("read     nothing", text)
        self.assertIn("upstream layer folder not found", text)

    def test_json_output_round_trips(self):
        vodka = detect.detect_vodka(build_vodka(self.root / "vodka"))
        lmb = detect.detect_lmb(self.root / "lmb-missing")
        payload = json.loads(logs.render_json(logs.collect(vodka, lmb)))
        self.assertIn("mfg_log", payload["vodka"])
        self.assertEqual(payload["lmb"]["sources"], [])

    def test_lmb_data_directory_says_there_is_nothing_to_read(self):
        data = self.root / "larp"
        (data / "mods").mkdir(parents=True)
        lmb = detect.detect_lmb(data)
        report = logs.status_lmb(lmb)
        self.assertEqual(report["sources"], [])
        self.assertIn("shared larp data directory", " ".join(report["notes"]))


if __name__ == "__main__":
    unittest.main()
