# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""GozVI profiles: one TOML document describing a full setup, plus the
plan/commit machinery that turns it into environment variables and config
edits for the installed runners.

`apply` is dry by design: it computes an exact plan and prints it. Only
`--commit` touches disk, and then only after every target file has been backed
up; if a single backup cannot be written nothing is changed.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import PROFILE_SCHEMA, paths, schema, settings_io, tomlio
from .detect import Install

BANNER = """GozVI profile, schema 1.
Edited by `gozvi profile save|apply`. Keys are the GozVI names; `gozvi
schema` shows how each one maps to a LARP_* environment variable, an upstream
settings.ini key and an lmb.toml key."""

RUNNERS = ("vodka", "lmb", "both")


class ProfileError(Exception):
    """A profile that cannot be read, validated, or applied."""


@dataclass
class Profile:
    path: Path | None
    name: str
    meta: dict[str, Any] = field(default_factory=dict)
    values: dict[str, dict[str, Any]] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    extras: dict[str, Any] = field(default_factory=dict)
    layout: dict[str, str] = field(default_factory=dict)

    @property
    def runner(self) -> str:
        return str(self.meta.get("runner") or "vodka")

    def option_count(self) -> int:
        return sum(len(values) for values in self.values.values())

    def flat(self) -> list[tuple[schema.Option, Any]]:
        out: list[tuple[schema.Option, Any]] = []
        for group, values in self.values.items():
            for key, value in values.items():
                out.append((schema.BY_KEY[key], value))
        return out


def profile_path(name: str, folder: Path | None = None) -> Path:
    folder = folder or paths.profiles_dir()
    return folder / f"{name}.toml"


def safe_name(name: str) -> str:
    if not name or any(ch in name for ch in '<>:"/\\|?*') or name.strip() != name:
        raise ProfileError(f"profile name {name!r} is not usable as a file name")
    return name


def from_document(doc: dict[str, Any], path: Path | None = None,
                  name: str | None = None) -> Profile:
    """Validate a parsed TOML document into a Profile."""
    if not isinstance(doc, dict):
        raise ProfileError("profile root must be a TOML table")
    doc = dict(doc)
    declared = doc.pop("schema", PROFILE_SCHEMA)
    if declared != PROFILE_SCHEMA:
        raise ProfileError(f"unsupported profile schema {declared!r} (this build reads schema {PROFILE_SCHEMA})")

    meta: dict[str, Any] = {}
    for key in ("name", "description", "runner", "game_dir"):
        if key in doc:
            meta[key] = doc.pop(key)
    profile_name = name or str(meta.get("name") or (path.stem if path else "profile"))
    runner = str(meta.get("runner", "vodka"))
    if runner not in RUNNERS:
        raise ProfileError(f"runner {runner!r} is not one of {', '.join(RUNNERS)}")

    values: dict[str, dict[str, Any]] = {}
    env: dict[str, str] = {}
    extras: dict[str, Any] = {}
    layout: dict[str, str] = {}
    problems: list[str] = []

    for table, content in doc.items():
        if not isinstance(content, dict):
            problems.append(f"top-level key {table!r} should be a table")
            continue
        if table == "layout":
            for key, section in content.items():
                if not isinstance(section, str):
                    problems.append(f"[layout] {key!r} must map to a section name")
                    continue
                layout[key] = section
            continue
        if table == "env":
            for key, value in content.items():
                if not key.startswith("LARP_"):
                    problems.append(f"[env] key {key!r} must start with LARP_")
                    continue
                env[key] = _env_text(value)
            continue
        for key, value in content.items():
            option = schema.BY_KEY.get(key)
            if option is None:
                problems.append(f"[{table}] unknown GozVI key {key!r} (run `gozvi schema` for the namespace)")
                continue
            if option.group != table:
                problems.append(f"{key!r} belongs in [{option.group}], not [{table}]")
                continue
            try:
                values.setdefault(table, {})[key] = schema.normalize(option, value)
            except ValueError as exc:
                problems.append(str(exc))

    if problems:
        raise ProfileError("invalid profile:\n  - " + "\n  - ".join(problems))

    return Profile(path=path, name=profile_name,
                   meta={"name": profile_name, **meta}, values=values, env=env, extras=extras,
                   layout=layout)


def _env_text(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def load(name_or_path: str | Path, folder: Path | None = None) -> Profile:
    candidate = Path(name_or_path)
    if candidate.suffix.lower() == ".toml" and candidate.is_file():
        path = candidate
    else:
        path = profile_path(str(name_or_path), folder)
        if not path.is_file():
            raise ProfileError(f"no profile named {name_or_path!r} at {path}")
    try:
        doc = tomlio.load(path)
    except OSError as exc:
        raise ProfileError(f"cannot read {path}: {exc}") from None
    except Exception as exc:  # tomllib.TOMLDecodeError
        raise ProfileError(f"{path} is not valid TOML: {exc}") from None
    return from_document(doc, path=path)


def to_document(profile: Profile) -> dict[str, Any]:
    doc: dict[str, Any] = {"schema": PROFILE_SCHEMA, "name": profile.name}
    for key in ("description", "runner", "game_dir"):
        if profile.meta.get(key):
            doc[key] = profile.meta[key]
    for group in schema.GROUPS:
        values = profile.values.get(group)
        if values:
            doc[group] = dict(values)
    if profile.env:
        doc["env"] = dict(profile.env)
    if profile.extras:
        doc["extras"] = dict(profile.extras)
    if profile.layout:
        doc["layout"] = dict(profile.layout)
    return doc


def save(profile: Profile, folder: Path | None = None) -> Path:
    folder = folder or paths.profiles_dir()
    safe_name(profile.name)
    path = profile_path(profile.name, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    tomlio.write(path, to_document(profile), BANNER)
    return path


def listing(folder: Path | None = None) -> list[dict[str, Any]]:
    folder = folder or paths.profiles_dir()
    if not folder.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.toml")):
        try:
            profile = load(path, folder)
        except ProfileError as exc:
            out.append({"name": path.stem, "path": str(path), "error": str(exc)})
            continue
        out.append({
            "name": profile.name,
            "path": str(path),
            "runner": profile.runner,
            "options": profile.option_count(),
            "env": len(profile.env),
            "modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
        })
    return out


# -- planning -------------------------------------------------------------

@dataclass
class Edit:
    path: Path
    section: str
    key: str
    old: str | None
    new: str
    existed: bool
    runner: str


@dataclass
class Plan:
    profile: Profile
    runner: str
    env: dict[str, str]
    edits: list[Edit]
    targets: list[dict[str, Any]]
    notes: list[str] = field(default_factory=list)
    backup_dir: Path | None = None
    written: list[str] = field(default_factory=list)

    def render(self) -> str:
        lines: list[str] = []
        lines.append(f'GozVI apply plan - profile "{self.profile.name}" -> runner {self.runner}')
        for target in self.targets:
            lines.append(f"  target  {target['label']}: {target['config'] or '(no config file, nothing to edit)'}")
        lines.append("")
        lines.append(f"Environment for the runner process ({len(self.env)}):")
        if self.env:
            for key in sorted(self.env):
                lines.append(f"  {key}={self.env[key]}")
        else:
            lines.append("  (none)")
        lines.append("")
        by_path: dict[Path, list[Edit]] = {}
        for edit in self.edits:
            by_path.setdefault(edit.path, []).append(edit)
        total = sum(len(v) for v in by_path.values())
        lines.append(f"File edits ({total}):")
        if not by_path:
            lines.append("  (none)")
        for path, edits in by_path.items():
            lines.append(f"  ~ {path}")
            for edit in edits:
                if not edit.existed:
                    lines.append(f"    + [{edit.section}] {edit.key} = {edit.new}   (new key)")
                elif edit.old == edit.new:
                    lines.append(f"    = [{edit.section}] {edit.key} = {edit.new}   (unchanged)")
                else:
                    lines.append(f"    ~ [{edit.section}] {edit.key}: {edit.old} -> {edit.new}")
        for note in self.notes:
            lines.append("")
            lines.append(f"note: {note}")
        lines.append("")
        if self.written:
            lines.append("Committed. Backups:")
            for item in self.written:
                lines.append(f"  {item}")
        else:
            lines.append("Nothing was written. Re-run with --commit to back up and apply.")
        return "\n".join(lines)


def _target_runner(runner: str) -> str:
    return runner if runner in RUNNERS else "vodka"


def plan(profile: Profile, vodka: Install, lmb: Install, runner: str | None = None) -> Plan:
    runner = _target_runner(runner or profile.runner)
    env: dict[str, str] = {}
    for option, value in profile.flat():
        if option.env:
            env[option.env] = schema.to_env_value(option, value)
    env.update(profile.env)

    edits: list[Edit] = []
    targets: list[dict[str, Any]] = []
    notes: list[str] = []

    if runner in ("vodka", "both"):
        config = Path(vodka.config) if vodka.config else None
        targets.append({"label": "vodka", "config": str(config) if config else None,
                        "kind": vodka.kind})
        if config and config.is_file():
            ini = settings_io.IniFile.load(config)
            for option, value in profile.flat():
                if not option.ini:
                    continue
                new = schema.to_ini_value(option, value)
                old = ini.get(option.ini_section, option.ini_key)
                edits.append(Edit(config, option.ini_section, option.ini_key, old, new,
                                  old is not None, "vodka"))
        elif config is None:
            notes.append("The upstream layer has no settings.ini yet; run vodka-launcher.exe once so it "
                         "creates one, or apply with runner=lmb")
        if any(not option.ini for option, _ in profile.flat()):
            keys = ", ".join(option.key for option, _ in profile.flat() if not option.ini)
            notes.append(f"environment only for the upstream layer (no settings.ini key): {keys}")

    if runner in ("lmb", "both"):
        config = Path(lmb.config) if lmb.config else (
            Path(lmb.root) / "lmb.toml" if lmb.kind == "full" else None)
        targets.append({"label": "lmb", "config": str(config) if config else None,
                        "kind": lmb.kind})
        if config is None:
            notes.append("The base project is not installed here (no larp-launcher.exe, no lmb.toml), so "
                         "there is nothing to edit for it")
        else:
            edits.extend(_lmb_edits(config, profile))

    return Plan(profile=profile, runner=runner, env=env, edits=edits, targets=targets, notes=notes)


def _lmb_locate(doc: dict[str, Any], key: str) -> tuple[str, Any]:
    """Where an lmb.toml key already lives: a named table, or the top level."""
    if key in doc and not isinstance(doc[key], dict):
        return "(top level)", doc[key]
    for section, content in doc.items():
        if isinstance(content, dict) and key in content:
            return section, content[key]
    return "(top level)", None


def _lmb_edits(config: Path, profile: Profile) -> list[Edit]:
    try:
        doc = tomlio.load(config) if config.is_file() else {}
    except Exception as exc:
        raise ProfileError(f"{config} is not valid TOML: {exc}") from None
    overrides = doc.get("overrides", {}) if isinstance(doc.get("overrides"), dict) else {}
    edits: list[Edit] = []
    for option, value in profile.flat():
        if option.lmb_key:
            new = schema.to_ini_value(option, value)
            section, old = _lmb_locate(doc, option.lmb_key)
            edits.append(Edit(config, section, option.lmb_key,
                              str(old) if old is not None else None, new, old is not None, "lmb"))
        if option.env:
            env_new = schema.to_env_value(option, value)
            env_old = overrides.get(option.env)
            edits.append(Edit(config, "[overrides]", option.env,
                              str(env_old) if env_old is not None else None, env_new,
                              env_old is not None, "lmb"))
    for key, value in profile.env.items():
        old = overrides.get(key)
        edits.append(Edit(config, "[overrides]", key,
                          str(old) if old is not None else None, str(value),
                          old is not None, "lmb"))
    return edits


# -- commit ---------------------------------------------------------------

def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def commit(plan_obj: Plan, backup_root: Path | None = None) -> Plan:
    """Back up every target file, then apply the plan. Refuses on backup failure."""
    backup_root = backup_root or paths.backups_dir()
    targets = sorted({edit.path for edit in plan_obj.edits})
    if not targets:
        raise ProfileError("plan has no file edits to commit (environment-only profile?)")

    stamp = _stamp()
    folder = backup_root / stamp
    made: list[Path] = []
    try:
        for path in targets:
            if not path.is_file():
                raise ProfileError(f"cannot back up {path}: file does not exist")
            destination = folder / path.name
            counter = 1
            while destination.exists():
                counter += 1
                destination = folder / f"{path.stem}-{counter}{path.suffix}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            made.append(destination)
    except (OSError, ProfileError) as exc:
        raise ProfileError(f"refusing to apply: backup failed ({exc}). Nothing was changed.") from None

    # Everything is backed up; now write. Each runner file is edited in one pass.
    by_path: dict[Path, list[Edit]] = {}
    for edit in plan_obj.edits:
        by_path.setdefault(edit.path, []).append(edit)

    written: list[str] = []
    for path, edits in by_path.items():
        if path.name.lower() == "settings.ini":
            ini = settings_io.IniFile.load(path)
            for edit in edits:
                ini.set(edit.section, edit.key, edit.new)
            _atomic_write(path, ini.text())
        else:
            doc = tomlio.load(path) if path.is_file() else {}
            overrides = doc.get("overrides")
            if not isinstance(overrides, dict):
                overrides = {}
            for edit in edits:
                if edit.section == "[overrides]":
                    overrides[edit.key] = edit.new
                elif edit.section == "(top level)":
                    doc[edit.key] = _coerce(doc.get(edit.key), edit.new)
                else:
                    table = doc.get(edit.section)
                    if not isinstance(table, dict):
                        table = {}
                        doc[edit.section] = table
                    table[edit.key] = _coerce(table.get(edit.key), edit.new)
            if overrides:
                doc["overrides"] = overrides
            _atomic_write(path, tomlio.dumps(doc, "Rewritten by gozvi apply."))
        written.append(str(path))

    for destination in made:
        written.append(f"backup {destination}")
    plan_obj.written = written
    plan_obj.backup_dir = folder
    return plan_obj


def _coerce(old: Any, new: str) -> Any:
    if isinstance(old, bool):
        return new.strip().lower() in ("1", "true", "on", "yes")
    if isinstance(old, int) and not isinstance(old, bool):
        try:
            return int(new)
        except ValueError:
            return new
    if isinstance(old, float):
        try:
            return float(new)
        except ValueError:
            return new
    return new


def _atomic_write(path: Path, text: str) -> None:
    temp = path.with_name(path.name + ".gozvi-tmp")
    with temp.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    os.replace(temp, path)
