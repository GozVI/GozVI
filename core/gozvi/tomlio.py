# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Minimal TOML reader/writer pair (stdlib `tomllib` reads; nothing in the
standard library writes TOML, so this does).

The writer only handles what a GozVI profile or an lmb.toml needs: scalars,
arrays of scalars, and one level of tables. It refuses anything else rather
than silently emitting something a parser will reject.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


class TomlWriteError(ValueError):
    pass


def loads(text: str) -> dict[str, Any]:
    return tomllib.loads(text)


def load(path: Path) -> dict[str, Any]:
    with Path(path).open("rb") as handle:
        return tomllib.load(handle)


def _key(key: str) -> str:
    return key if _BARE_KEY.match(key) else json.dumps(key)


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value) if isinstance(value, float) else str(value)
    if isinstance(value, str):
        # json's escapes are a subset of TOML basic-string escapes.
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_scalar(item) for item in value) + "]"
    raise TomlWriteError(f"cannot write {type(value).__name__} as a TOML value: {value!r}")


def dumps(data: dict[str, Any], banner: str | None = None) -> str:
    lines: list[str] = []
    if banner:
        for line in banner.strip().splitlines():
            lines.append(f"# {line}")
        lines.append("")
    scalars = [(k, v) for k, v in data.items() if not isinstance(v, dict)]
    tables = [(k, v) for k, v in data.items() if isinstance(v, dict)]
    for key, value in scalars:
        lines.append(f"{_key(key)} = {_scalar(value)}")
    for key, table in tables:
        lines.append("")
        lines.append(f"[{_key(key)}]")
        for inner_key, inner_value in table.items():
            if isinstance(inner_value, dict):
                raise TomlWriteError(f"nested table [{key}.{inner_key}] is not supported")
            lines.append(f"{_key(inner_key)} = {_scalar(inner_value)}")
    return "\n".join(lines).rstrip() + "\n"


def write(path: Path, data: dict[str, Any], banner: str | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(data, banner), encoding="utf-8")
