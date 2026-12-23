# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Shared fixture builders: fake runner installs in a temp directory.

Nothing here touches %LOCALAPPDATA%\\vodka, %LOCALAPPDATA%\\larp, or the game
folder; every path is created under the test's own TemporaryDirectory.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

VODKA_SETTINGS = """\
; The compatibility layer's settings for this title.
; Unknown keys and values not listed are reported in the log and ignored.

[picture]

; Frame-rate cap. Frames a second the title aims for.
; Values: default, 20, 30, 40, 60. Takes effect at once. LARP_FRAME_RATE wins over it.
frame_rate = 60

; Vignette. Experimental. Off: the corners of the picture are not darkened.
; Values: default, off, on. Takes effect at the next start. LARP_VIGNETTE wins over it.
vignette = on

; Upscaler. What upscales the picture.
upscaler = dlss

[untested]

; Mirror quality.
mirror_quality = high
"""

MFG_LOG = """\
[10:54:56.256] MFG_PROXY_UI executable links D3D12 or Vulkan creation
[10:54:56.293] Session diagnostics (beta): every line carries local time; "Session end" closes a normal exit.
[10:54:56.306] Session: process 25324 started 2026-12-23 10:54:49.183 local (UTC+03:00); log opened 7.1 s later
[10:54:56.316] System: Windows 11 (10.0.26300.10253, 26H2), CPU Intel(R) Core(TM) Ultra 9 285K with 24 logical processors, RAM 31.3 GB (17.2 GB free)
[10:54:56.316] Display adapter: NVIDIA GeForce RTX 4090, driver 32.0.16.2147 (NVIDIA 621.47) dated 11-28-2026 by NVIDIA
[10:54:56.516] Initial control: mode=follow multiplier=2x dynamicTarget=0 FPS
[11:44:49.110] State heartbeat: route=pending ready=0 routeFailure=13 control=follow 2x gameFG=0 appliedFG=0 restart=0
[11:45:23.765] Latency monitor: state=4 frames=0 widened=0 mean=0.0 ms 1%high=0.0 ms real=0.0 ms
"""

RESHADE_LOG = """\
11:56:55:092 [31124] | INFO  | [DLSS5 NR] NR-FED v1 api=D3D12 swapchain=0x271f460d0b0 lane=2 presents=968 fg=game
11:56:56:098 [31124] | INFO  | [DLSS5 NR] NR-EXP v1 t_ms=3718447 span_ms=1005 presents=99 served=0 unserved=0 blinks=0 verdict=ok busy=1 gap99_us=14000 gap_mean_us=10149 cost_us=12
11:56:48:165 [31124] | INFO  | [DLSS5 NR] NR-VRAM v2 now live_total=2674616320 process_local=18106728448 budget=22285635584 mode=reduced relief=reduced tid=25516
11:56:48:165 [31124] | INFO  | [DLSS5 NR] NR-RAM v1 private=34346504192 working_set=3894304672 peak_working_set=14936997888 tid=25516
"""

VRAM_OBSERVED = {
    "schema": 1,
    "gpu": "NVIDIA GeForce RTX 4090",
    "driverVersion": "32.0.16.2147 (NVIDIA 621.47)",
    "console": "series-x",
    "resolution": "3840x2160",
    "upscaler": "dlss",
    "upscalerMode": "quality",
    "frameGeneration": "4x",
    "rayReconstruction": "on",
    "peakUsedMb": 17686,
    "medianUsedMb": 17267,
    "medianBudgetMb": 21263,
    "totalSamples": 226638,
}


def build_vodka(root: Path, version: str = "0.9.1") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".al-release.txt").write_text(
        f"tag=v{version}\nexe=vodka.exe\nasset=vodka-win64.zip\nprerelease=0\nactive=1\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## {version} - Test build\n\nText.\n\n## 0.9.0 - Older\n", encoding="utf-8")
    (root / "vodka.exe").write_bytes(b"MZ")
    (root / "vodka-launcher.exe").write_bytes(b"MZ")
    data = root / "data" / "ABC123"
    data.mkdir(parents=True)
    (data / "settings.ini").write_text(VODKA_SETTINGS, encoding="utf-8")
    import json
    (data / "vram-observed.json").write_text(json.dumps(VRAM_OBSERVED), encoding="utf-8")
    mods = root / "mods"
    mods.mkdir()
    for name in ("worldsmith.dll", "x3GPS.dll", "x3gps.ini", "x3gps.log", "VarIableWeather.state"):
        (mods / name).write_bytes(b"x")
    shaders = root / "shader-replace"
    shaders.mkdir()
    for name in ("a.compute.dxil", "a.compute.views", "b.compute.dxil"):
        (shaders / name).write_bytes(b"x")
    (root / "RTXMFG-vodka-DEADBEEF.log").write_text(MFG_LOG, encoding="utf-8")
    (root / "ReShade.log").write_text(RESHADE_LOG, encoding="utf-8")
    return root


def build_lmb(root: Path, version: str = "0.8.1") -> Path:
    install = root / f"LarpMoreBetter-{version}"
    (install / "bin").mkdir(parents=True, exist_ok=True)
    (install / "larp-launcher.exe").write_bytes(b"MZ")
    (install / "bin" / "larp.exe").write_bytes(b"MZ")
    (install / "bin" / "BUILD.txt").write_text(
        f"LarpMoreBetter {version} for Windows x64\nversion={version}\n"
        "build_date=2026-12-21T08:27:30Z\nconfig_schema=1\n", encoding="utf-8")
    mods = install / "mods"
    mods.mkdir()
    (mods / "sixm.dll").write_bytes(b"x")
    (mods / "sixm-host.log").write_bytes(b"x")
    (install / "lmb.toml").write_text(
        "[display]\nframe_rate = 60\n\n[overrides]\nLARP_RR_RAW = \"0\"\n", encoding="utf-8")
    return install


def build_game(root: Path) -> Path:
    game = root / "GTA.6.Recomp-Test"
    (game / "Game").mkdir(parents=True, exist_ok=True)
    (game / "Game" / "game_scarlett_master.exe").write_bytes(b"MZ" * 1024)
    (game / "Game" / "darner.exe").write_bytes(b"MZ")
    return game


class FixtureTest(unittest.TestCase):
    """Base class: a temp tree plus an isolated GOZVI_HOME."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "gozvi-home"
        self._saved_env = {k: os.environ.get(k) for k in
                           ("GOZVI_HOME", "GOZVI_VODKA_ROOT", "GOZVI_LMB_ROOT", "GOZVI_GAME_ROOT")}
        os.environ["GOZVI_HOME"] = str(self.home)

    def tearDown(self) -> None:
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()
