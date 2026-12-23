# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""Capture integration: a real window, real pixels, the same code the rig uses."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "win_fixture.py"
TITLE = "GozVI verify capture test"

sys.path.insert(0, str(ROOT))

from gozvi_verify import screen  # noqa: E402


def gui_available() -> bool:
    if os.environ.get("GOZVI_SKIP_GUI"):
        return False
    if os.name != "nt":
        return False
    try:
        import PIL  # noqa: F401
        import tkinter  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


@unittest.skipUnless(gui_available(), "needs Windows + Pillow + tkinter")
class Capture(unittest.TestCase):
    def test_window_is_found_by_title_and_captured_non_flat(self):
        proc = subprocess.Popen(
            [sys.executable, str(FIXTURE), "--seconds", "8", "--title", TITLE],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            window = None
            for _ in range(40):
                window = screen.find_window(title=TITLE, min_area=320 * 200)
                if window is not None:
                    break
                time.sleep(0.15)
            self.assertIsNotNone(window, "the fixture window never appeared")
            self.assertGreaterEqual(window.width, 600)

            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "shot.png"
                # A window that has just appeared has not painted yet and comes
                # back as one colour, so give it a moment rather than asserting
                # against the race. The requirement itself is unchanged.
                for _ in range(20):
                    result = screen.capture(window, out)
                    if result["ok"] and not result["flat"] and not result.get("blank"):
                        break
                    time.sleep(0.15)
                self.assertTrue(result["ok"], result)
                self.assertTrue(out.is_file())
                self.assertFalse(result["flat"], f"capture came out flat: {result}")
                self.assertFalse(result.get("blank"), f"capture came out blank: {result}")
                self.assertGreaterEqual(result["size"][0], 600)

                from PIL import Image

                image = Image.open(out)
                self.assertEqual(image.format, "PNG")
                colours = image.convert("RGB").getcolors(maxcolors=1 << 20)
                self.assertIsNotNone(colours)
                self.assertGreater(len(colours), 50, "the frame holds almost no detail")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            if proc.stdout is not None:
                proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
