# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Install detection: which runner builds are on this machine, at what version,
with how many mods, and where the game lives.

Read-only: every function here only stats and reads files.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from . import paths

LOG_SUFFIXES = (".log", ".old", ".bak", ".previous")


def _read_text(path: Path, limit: int = 2_000_000) -> str:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return ""


# -- version parsing (pure text in, version out; unit-tested) --------------

_TAG_RE = re.compile(r"^\s*tag\s*=\s*v?([0-9][0-9A-Za-z.\-+]*)", re.MULTILINE)
_CHANGELOG_RE = re.compile(r"^##\s+v?([0-9]+(?:\.[0-9]+)+[0-9A-Za-z.\-+]*)", re.MULTILINE)
_BUILD_VERSION_RE = re.compile(r"^\s*version\s*=\s*v?([0-9][0-9A-Za-z.\-+]*)", re.MULTILINE)


def version_from_al_release(text: str) -> str | None:
    match = _TAG_RE.search(text)
    return match.group(1) if match else None


def version_from_changelog(text: str) -> str | None:
    match = _CHANGELOG_RE.search(text)
    return match.group(1) if match else None


def version_from_build_txt(text: str) -> str | None:
    match = _BUILD_VERSION_RE.search(text)
    return match.group(1) if match else None


def build_metadata(text: str) -> dict[str, str]:
    """Parse `key=value` lines out of a BUILD.txt."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


# -- model ----------------------------------------------------------------

@dataclass
class Install:
    name: str                     # "vodka" | "lmb"
    label: str
    root: str
    kind: str                     # "full" | "data-only" | "reference" | "absent"
    present: bool = False
    version: str | None = None
    version_source: str | None = None
    launcher: str | None = None
    engine: str | None = None
    config: str | None = None
    data_dir: str | None = None
    cache_dir: str | None = None
    mod_count: int = 0
    mods: list[str] = field(default_factory=list)
    shader_replace_files: int = 0
    metadata: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Game:
    root: str
    found: bool = False
    exe: str | None = None
    exe_kind: str | None = None
    exe_size_mb: float | None = None
    candidates: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _count_mods(folder: Path) -> tuple[int, list[str]]:
    if not folder.is_dir():
        return 0, []
    payloads: list[str] = []
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            continue
        if entry.suffix.lower() in LOG_SUFFIXES or entry.suffix.lower() in (".state",):
            continue
        payloads.append(entry.name)
    return len(payloads), payloads


def _count_files(folder: Path) -> int:
    if not folder.is_dir():
        return 0
    return sum(1 for p in folder.rglob("*") if p.is_file())


def detect_vodka(root: Path | None = None) -> Install:
    root = Path(root) if root else paths.vodka_root()
    inst = Install("vodka", "upstream layer", str(root), "absent")
    al_release = root / ".al-release.txt"
    changelog = root / "CHANGELOG.md"
    launcher = root / "vodka-launcher.exe"
    engine = root / "vodka.exe"

    if not root.is_dir():
        inst.notes.append("install folder not found")
        return inst

    has_engine = engine.is_file()
    has_launcher = launcher.is_file()
    if has_engine or has_launcher or changelog.is_file():
        inst.present = True
        inst.kind = "full"

    if al_release.is_file():
        inst.version = version_from_al_release(_read_text(al_release))
        if inst.version:
            inst.version_source = ".al-release.txt"
    if not inst.version and changelog.is_file():
        inst.version = version_from_changelog(_read_text(changelog, 4000))
        if inst.version:
            inst.version_source = "CHANGELOG.md"
    if not inst.version:
        inst.notes.append("no version found in .al-release.txt or CHANGELOG.md")

    if has_launcher:
        inst.launcher = str(launcher)
    else:
        inst.notes.append("vodka-launcher.exe missing (launch this runner directly)")
    if has_engine:
        inst.engine = str(engine)

    data_root = root / "data"
    if data_root.is_dir():
        for child in sorted(data_root.iterdir()):
            candidate = child / "settings.ini"
            if candidate.is_file():
                inst.config = str(candidate)
                inst.data_dir = str(child)
                break
        if not inst.config:
            inst.data_dir = str(data_root)
    if inst.present and not inst.config:
        inst.notes.append(
            "no settings.ini yet: its launcher writes one on its first run")
    if (root / "cache").is_dir():
        inst.cache_dir = str(root / "cache")
    elif (root / "data" / "cache").is_dir():
        inst.cache_dir = str(root / "data" / "cache")

    count, names = _count_mods(root / "mods")
    inst.mod_count, inst.mods = count, names
    inst.shader_replace_files = _count_files(root / "shader-replace")
    return inst


def detect_lmb(root: Path | None = None) -> Install:
    root = Path(root) if root else paths.lmb_root()
    inst = Install("lmb", "base project", str(root), "absent")
    root = Path(root)
    if not root.is_dir():
        inst.notes.append("folder not found")
        return inst

    launcher = None
    build_txt = None
    for candidate in sorted(root.glob("*/larp-launcher.exe")) + [root / "larp-launcher.exe"]:
        if candidate.is_file():
            launcher = candidate
            break
    for candidate in sorted(root.glob("*/bin/BUILD.txt")) + [root / "bin/BUILD.txt"]:
        if candidate.is_file():
            build_txt = candidate
            break

    engine = None
    for candidate in sorted(root.glob("*/bin/larp.exe")) + [root / "bin/larp.exe"]:
        if candidate.is_file():
            engine = candidate
            break

    mods_dir = root / "mods"
    if not mods_dir.is_dir() and launcher:
        mods_dir = launcher.parent / "mods"

    config = None
    for candidate in sorted(root.glob("*/lmb.toml")) + [root / "lmb.toml"]:
        if candidate.is_file():
            config = candidate
            break

    data_dir = root / "data"
    if launcher:
        inst.kind = "full"
        inst.present = True
        inst.launcher = str(launcher)
    elif (root / "mods").is_dir() or (root / "mods-data").is_dir():
        inst.kind = "data-only"
        inst.present = True
        inst.notes.append(
            "this is the shared larp data directory, not an install: no larp-launcher.exe here")
    else:
        inst.notes.append("nothing recognisable in this folder")

    if engine:
        inst.engine = str(engine)
    if build_txt:
        meta = build_metadata(_read_text(build_txt, 200_000))
        inst.metadata = meta
        inst.version = meta.get("version")
        if inst.version:
            inst.version_source = str(build_txt.relative_to(root))
    elif build_txt is None and inst.kind == "full":
        inst.notes.append("bin/BUILD.txt not found, version unknown")
    if config:
        inst.config = str(config)
    if data_dir.is_dir():
        inst.data_dir = str(data_dir)

    count, names = _count_mods(mods_dir)
    inst.mod_count, inst.mods = count, names
    shader_dir = None
    if launcher:
        shader_dir = launcher.parent / "shader-replace"
    if shader_dir and shader_dir.is_dir():
        inst.shader_replace_files = _count_files(shader_dir)
    return inst


def detect_game(roots: list[Path] | None = None) -> Game:
    roots = roots if roots is not None else paths.game_roots()
    first = Game(str(roots[0]) if roots else "")
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        game = Game(str(root))
        found: list[Path] = []
        for name in paths.game_exe_names():
            for depth in range(0, 4):
                prefix = "/".join(["*"] * depth)
                for suffix in (f"Game/{name}", name):
                    pattern = f"{prefix}/{suffix}" if prefix else suffix
                    found.extend(sorted(root.glob(pattern)))
        for exe in found:
            game.candidates.append(str(exe))
        if game.candidates:
            # The GDK title executable is the interesting one; darner.exe is a wrapper.
            primary = game.candidates[0]
            for exe in game.candidates:
                if Path(exe).name == paths.game_exe_names()[0]:
                    primary = exe
                    break
            game.found = True
            game.exe = primary
            game.exe_kind = Path(primary).name
            try:
                game.exe_size_mb = round(Path(primary).stat().st_size / (1024 * 1024), 1)
            except OSError:
                pass
            return game
        return game
    return first


def detect_all(vodka_root: Path | None = None, lmb_root: Path | None = None,
               game_root: Path | None = None) -> dict[str, Any]:
    game_roots = [game_root] if game_root else None
    return {
        "gozvi": {"host": "windows"},
        "installs": [detect_vodka(vodka_root).to_dict(), detect_lmb(lmb_root).to_dict()],
        "game": detect_game(game_roots).to_dict(),
        "gozvi_home": str(paths.gozvi_home()),
        "profiles_dir": str(paths.profiles_dir()),
    }


def render_human(report: dict[str, Any]) -> str:
    lines: list[str] = []
    game = report["game"]
    lines.append("GozVI detect")
    lines.append("=" * 15)
    for inst in report["installs"]:
        state = {
            "full": "installed",
            "data-only": "data directory only",
            "reference": "reference build",
            "absent": "not found",
        }.get(inst["kind"], inst["kind"])
        lines.append("")
        lines.append(f"{inst['label']}  -  {state}")
        lines.append(f"  folder    {inst['root']}")
        if inst["version"]:
            lines.append(f"  version   {inst['version']}  (from {inst['version_source']})")
        else:
            lines.append("  version   unknown")
        if inst["launcher"]:
            lines.append(f"  launcher  {inst['launcher']}")
        if inst["engine"]:
            lines.append(f"  engine    {inst['engine']}")
        if inst["config"]:
            lines.append(f"  config    {inst['config']}")
        if inst["data_dir"]:
            lines.append(f"  data      {inst['data_dir']}")
        if inst["cache_dir"]:
            lines.append(f"  cache     {inst['cache_dir']}")
        lines.append(f"  mods      {inst['mod_count']}")
        for name in inst["mods"][:8]:
            lines.append(f"              {name}")
        if inst["mod_count"] > 8:
            lines.append(f"              ... {inst['mod_count'] - 8} more")
        if inst["shader_replace_files"]:
            lines.append(f"  shaders   {inst['shader_replace_files']} replacement files")
        for note in inst["notes"]:
            lines.append(f"  note      {note}")
    lines.append("")
    lines.append("Game")
    lines.append(f"  folder    {game['root']}")
    if game["found"]:
        lines.append(f"  exe       {game['exe']}")
        if game["exe_size_mb"] is not None:
            lines.append(f"  size      {game['exe_size_mb']} MB")
        if len(game["candidates"]) > 1:
            for extra in game["candidates"][1:]:
                lines.append(f"  also      {extra}")
    else:
        lines.append("  exe       not found in this folder")
    lines.append("")
    lines.append(f"GozVI home  {report['gozvi_home']}")
    return "\n".join(lines)


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=False)
