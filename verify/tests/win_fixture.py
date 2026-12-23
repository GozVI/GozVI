# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""A real window with known pixels, so capture can be proven without the game.

Run by tests/test_capture.py: opens a 640x360 window with a moving pattern,
then closes itself after --seconds.
"""

import argparse
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=6.0)
    parser.add_argument("--title", default="GozVI verify capture test")
    args = parser.parse_args(argv)
    try:
        import tkinter
    except Exception as exc:  # noqa: BLE001
        print(f"no tkinter: {exc}", file=sys.stderr)
        return 2

    root = tkinter.Tk()
    root.title(args.title)
    root.geometry("640x360+120+120")
    canvas = tkinter.Canvas(root, width=640, height=360, highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    for i in range(0, 640, 40):
        canvas.create_rectangle(i, 0, i + 20, 360, fill="#ff3e8c", outline="")
    for i in range(0, 360, 40):
        canvas.create_rectangle(0, i, 640, i + 20, fill="#7638e8", outline="")
    canvas.create_text(320, 180, text="GozVI verify", fill="#f3f1f7", font=("Segoe UI", 28))
    root.after(int(args.seconds * 1000), root.destroy)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
