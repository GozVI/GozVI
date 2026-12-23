# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Filesystem locations. Every default is overridable by an environment
variable so the CLI can be pointed at portable builds, reference copies, or a
throwaway fixture tree without touching the real installs."""

from __future__ import annotations

import os
from pathlib import Path


_MSYS_RE = __import__("re").compile(r"^/([A-Za-z])(/.*)?$")


def as_path(text: str | "Path") -> Path:
    """Accept a Windows path or the /c/... form git-bash hands to argv."""
    raw = str(text)
    match = _MSYS_RE.match(raw)
    if match and len(raw) > 2:
        raw = f"{match.group(1).upper()}:{match.group(2) or '/'}"
    return Path(raw).expanduser()


def env_path(name: str) -> Path | None:
    raw = os.environ.get(name)
    return as_path(raw) if raw else None


def local_appdata() -> Path:
    return env_path("LOCALAPPDATA") or Path.home() / "AppData" / "Local"


def gozvi_home() -> Path:
    """Where GozVI keeps its own state. Never inside a game install."""
    return env_path("GOZVI_HOME") or local_appdata() / "GozVI"


def profiles_dir() -> Path:
    return gozvi_home() / "profiles"


def backups_dir() -> Path:
    return gozvi_home() / "backups"


def vodka_root() -> Path:
    return env_path("GOZVI_VODKA_ROOT") or local_appdata() / "vodka"


def lmb_root() -> Path:
    """The base project keeps its launcher in its own folder; %LOCALAPPDATA%\\larp is the
    shared larp data directory, which on its own is not a full install."""
    return env_path("GOZVI_LMB_ROOT") or local_appdata() / "larp"


def game_roots() -> list[Path]:
    """Where to look for the title: GOZVI_GAME_ROOT, or the `Games` folder on each fixed drive.

    No install layout is compiled in; detect_game searches a few levels deep from these roots for
    the title's own executable.
    """
    override = env_path("GOZVI_GAME_ROOT")
    if override:
        return [override]
    return [Path(f"{drive}:/Games") for drive in ("C", "D", "E")]


def game_exe_names() -> tuple[str, ...]:
    # The Xbox (GDK) title executable plus the fan launcher that wraps it.
    return ("game_scarlett_master.exe", "Game_x64.exe", "darner.exe")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
