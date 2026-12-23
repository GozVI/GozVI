# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""`gozvi convert`: move a configuration between the base project's `lmb.toml`
and the GozVI profile format, in either direction.

The mapping is name-based and lossless: every GozVI option knows its
`lmb.toml` key and its `LARP_*` override name, so a key that has no GozVI
equivalent is carried across untouched (and reported) instead of being dropped.
"""

from __future__ import annotations

from typing import Any

from . import PROFILE_SCHEMA, schema, tomlio

NATIVE: dict[str, schema.Option] = {}
ENV: dict[str, schema.Option] = {}
for _option in schema.OPTIONS:
    if _option.lmb_key:
        NATIVE.setdefault(_option.lmb_key, _option)
    if _option.env:
        ENV.setdefault(_option.env, _option)
        # The base project writes raw overrides, but a plain native key
        # (frame_pacing) is still addressable by its lower-cased name.
        NATIVE.setdefault(_option.env[len("LARP_"):].lower(), _option)

FORMATS = {
    "lmb": "lmb",
    "lmb.toml": "lmb",
    "gozvi": "gozvi",
    "gozvi.toml": "gozvi",
    "profile": "gozvi",
}


def normalize_format(name: str) -> str:
    key = name.strip().lower()
    if key not in FORMATS:
        raise ValueError(f"unknown format {name!r} (expected one of {', '.join(sorted(FORMATS))})")
    return FORMATS[key]


def _flatten(doc: dict[str, Any], prefix: str = "") -> list[tuple[str, str, Any]]:
    out: list[tuple[str, str, Any]] = []
    for key, value in doc.items():
        if isinstance(value, dict):
            out.extend(_flatten(value, f"{prefix}{key}."))
        else:
            out.append((prefix, key, value))
    return out


def lmb_to_profile_doc(doc: dict[str, Any], name: str = "imported") -> tuple[dict[str, Any], list[str]]:
    """lmb.toml -> GozVI profile document."""
    warnings: list[str] = []
    values: dict[str, dict[str, Any]] = {}
    env: dict[str, str] = {}
    extras: dict[str, Any] = {}
    layout: dict[str, str] = {}
    overrides = doc.get("overrides") if isinstance(doc.get("overrides"), dict) else {}

    for section, key, value in _flatten({k: v for k, v in doc.items() if k != "overrides"}):
        option = NATIVE.get(key)
        if option is None:
            extras[f"{section}{key}"] = value
            warnings.append(f"{section}{key} has no GozVI equivalent; kept in [extras]")
            continue
        try:
            values.setdefault(option.group, {})[option.key] = schema.normalize(option, value)
            if section:
                layout[option.key] = section.rstrip(".")
        except ValueError as exc:
            warnings.append(f"dropped {section}{key}: {exc}")

    for key, value in overrides.items():
        option = ENV.get(key)
        if option is None:
            extras[key] = value
            warnings.append(f"{key} is not a GozVI option; kept in [extras]")
            continue
        try:
            values.setdefault(option.group, {})[option.key] = schema.normalize(option, value)
        except ValueError as exc:
            warnings.append(f"dropped override {key}: {exc}")

    profile_doc: dict[str, Any] = {"schema": PROFILE_SCHEMA, "name": name}
    for group in schema.GROUPS:
        if group in values:
            profile_doc[group] = {k: values[group][k] for k in values[group]}
    if env:
        profile_doc["env"] = env
    if extras:
        profile_doc["extras"] = extras
    if layout:
        profile_doc["layout"] = layout
    return profile_doc, warnings


def profile_doc_to_lmb(doc: dict[str, Any], name: str | None = None) -> tuple[dict[str, Any], list[str]]:
    """GozVI profile document -> lmb.toml document."""
    warnings: list[str] = []
    lmb: dict[str, Any] = {}
    overrides: dict[str, str] = {}

    layout = doc.get("layout") if isinstance(doc.get("layout"), dict) else {}
    for group, content in doc.items():
        if group in ("schema", "name", "description", "runner", "game_dir", "layout"):
            continue
        if group == "env":
            overrides.update({str(k): str(v) for k, v in content.items()})
            continue
        if group == "extras":
            for key, value in content.items():
                if key.startswith("LARP_"):
                    overrides[key] = schema.to_env_value(
                        ENV[key], value) if key in ENV else str(value)
                elif "." in key:
                    section, _, inner = key.partition(".")
                    lmb.setdefault(section, {})[inner] = value
                else:
                    lmb[key] = value
            continue
        if not isinstance(content, dict):
            warnings.append(f"skipped top-level {group!r}; not a table")
            continue
        for key, value in content.items():
            option = schema.BY_KEY.get(key)
            if option is None:
                warnings.append(f"{key} is not in the GozVI namespace; skipped")
                continue
            emitted = ("on" if value else "off") if option.kind == schema.SWITCH else value
            native = option.lmb_key or (option.env[len("LARP_"):].lower() if option.env else None)
            section = layout.get(option.key) or layout.get(option.lmb_key or "")
            if native and section:
                lmb.setdefault(section, {})[native] = emitted
            elif option.lmb_key:
                # lmb.toml mirrors the engine option vocabulary: switches are on/off
                # strings, not TOML booleans.
                lmb[option.lmb_key] = emitted
            elif option.env:
                overrides[option.env] = schema.to_env_value(option, value)
            else:
                warnings.append(f"{key} has no lmb.toml representation; skipped")
    if overrides:
        lmb["overrides"] = overrides
    if name:
        lmb.setdefault("name", name)
    return lmb, warnings


def convert_text(text: str, source: str, target: str, name: str = "imported") -> tuple[str, list[str]]:
    source_fmt = normalize_format(source)
    target_fmt = normalize_format(target)
    if source_fmt == target_fmt:
        raise ValueError("source and target format are the same; nothing to convert")
    doc = tomlio.loads(text)
    if source_fmt == "lmb":
        converted, warnings = lmb_to_profile_doc(doc, name)
        banner = (f"Converted from lmb.toml by `gozvi convert` on "
                  f"{_today()}. GozVI profile, schema {PROFILE_SCHEMA}.")
    else:
        converted, warnings = profile_doc_to_lmb(doc, name if name != "imported" else None)
        banner = f"Converted from a GozVI profile by `gozvi convert` on {_today()}."
    return tomlio.dumps(converted, banner), warnings


def _today() -> str:
    from datetime import date
    return date.today().isoformat()
