# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""A stand-in runner: the console lines the layer really writes, on a timer.

Used by the tests and by anyone who wants to prove the rig end to end without
starting the game.  It also writes ``LARP_LOG_FILE`` when set, so the mirror
path is exercised the same way the real layer exercises it.

    python fixtures/fake_runner.py --mode pass|fail|refused|crash|silent
"""

from __future__ import annotations

import argparse
import os
import sys
import time

FOLDER = r"C:\GozVI\shaders\replace"

FOLDER_READ = (
    "shader replacements: folder read folder=" + FOLDER
    + " usable=111 with_structure_views=64 with_interface=6 packed_shifts_listed=41"
    " with_packed_shifts=41 quad_fallback_listed=0 with_quad_fallback=0"
    " v1_table_abi_listed=0 with_v1_table_abi=0 refused={refused}"
)

TICK = (
    "{fps:.1f} fps, {ms:.1f} ms/frame (8.0 ms preparing: copies 1.0 ms 11.2 MB; 8.4 ms on the GPU; "
    "0.7 ms copying back 0.0 MB), 3408 draws/frame; dropped per frame: {dropped} without a host "
    "pipeline ({making} being made), 0 indirect executions; the card about 96% busy"
)


def line(level: str, target: str, message: str) -> str:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + f".{int(time.time() * 1e6) % 1000000:06d}Z"
    return f"{stamp} {level:>5} {target}: {message}\n"


class Out:
    def __init__(self) -> None:
        self.path = os.environ.get("LARP_LOG_FILE") or ""
        self.file = open(self.path, "w", encoding="utf-8", newline="\n") if self.path else None

    def __call__(self, text: str) -> None:
        sys.stderr.write(text)
        sys.stderr.flush()
        if self.file is not None:
            self.file.write(text)
            self.file.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="pass",
                        choices=["pass", "fail", "refused", "crash", "silent"])
    parser.add_argument("--pace", type=float, default=0.25, help="seconds between ticks")
    # The rig appends the runner's own arguments ("run <exe> --console ...").
    args, _ignored = parser.parse_known_args(argv)
    out = Out()

    out(line("INFO", "larp_loader", "title: game_scarlett_master.exe"))
    if args.mode == "silent":
        out(line("INFO", "larp", "waiting for the title's first present"))
        time.sleep(1.0)
        return 0

    refused = "1" if args.mode == "refused" else "0"
    out(line("INFO", "larp_gpu::shader_replace", FOLDER_READ.format(refused=refused)))
    if args.mode == "refused":
        out(
            line(
                "WARN",
                "larp_gpu::shader_replace",
                "shader replacement refused: the container is not DXIL; the translation is used "
                f"file={FOLDER}\\3f9a1c0d77be2a41.pixel.dxil",
            )
        )

    series = {
        "pass": [412, 96, 12, 0, 0, 0],
        "fail": [30, 12, 4, 2, 1, 1],
        "refused": [401, 0, 0, 0],
        "crash": [400, 0, 0],
    }[args.mode]

    for dropped in series:
        time.sleep(args.pace)
        fps = 58.4 if dropped == 0 else 12.0
        same = 0
        out(line("INFO", "larp_gpu::host", TICK.format(fps=fps, ms=1000.0 / fps, dropped=dropped, making=same)))

    if args.mode == "crash":
        time.sleep(args.pace)
        out(line("ERROR", "larp_gpu", "present: 0x887A0005 DXGI_ERROR_DEVICE_REMOVED (the device was lost)"))
        out(line("ERROR", "larp", "thread 'larp-main' panicked at crates\\larp-gpu\\src\\host.rs:27300"))
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
