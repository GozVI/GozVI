# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""Screenshot-and-input stages, loaded from a JSON plan.

A plan is what the manual check used to be, written down: wait for the person
to load a save, wait for the console to settle, capture while W is held, look
again afterwards.  Stages never guess with a sleep where a signal exists.
"""

from __future__ import annotations

import json
from pathlib import Path

STAGE_TYPES = (
    "wait_enter",
    "wait_key",
    "wait_marker",
    "wait_ticks",
    "hold",
    "hotkey",
    "burst",
    "settle",
    "wait_exit",
    "note",
)

DEFAULT_PLAN = {"name": "manual-check", "description": "The five-line manual check, in order: load a save, console drops, W-hold captures, look again.", "stages": [{"type": "wait_key", "stage": "ready", "key": "F7", "timeout": 900.0, "prompt": "Load a save and stand still in-game, then press F7 (no alt-tab needed)."}, {"type": "wait_ticks", "stage": "stand-still", "timeout": 180.0}, {"type": "hold", "stage": "w-hold", "key": "W", "prompt": "Hold W for about 4.5 s now (walk forward, then stop).", "min_hold_ms": 4500, "max_seconds": 12.0, "fps": 3.0}, {"type": "wait_ticks", "stage": "after-move", "timeout": 90.0}, {"type": "burst", "stage": "after-move", "shots": 3, "interval_ms": 400}]}

SMOKE_PLAN = {
    "name": "smoke",
    "description": "No person needed: run, capture the console, judge it, stop.",
    "stages": [{"type": "wait_exit", "stage": "run", "timeout": 300.0}],
}


class PlanError(ValueError):
    pass


def load(path: str | Path) -> dict:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    return validate(data, source=str(path))


def validate(data: dict, source: str = "<plan>") -> dict:
    if not isinstance(data, dict):
        raise PlanError(f"{source}: a plan is an object with a 'stages' list")
    stages = data.get("stages")
    if not isinstance(stages, list) or not stages:
        raise PlanError(f"{source}: 'stages' must be a non-empty list")
    for index, stage in enumerate(stages):
        if not isinstance(stage, dict):
            raise PlanError(f"{source}: stage {index} is not an object")
        kind = stage.get("type")
        if kind not in STAGE_TYPES:
            raise PlanError(
                f"{source}: stage {index} has type {kind!r}; one of {', '.join(STAGE_TYPES)}"
            )
        if kind in ("wait_enter", "wait_key", "wait_marker", "hold", "hotkey", "burst", "note") and not stage.get(
            "stage"
        ):
            stage["stage"] = kind if kind != "wait_enter" else "wait"
        if kind in ("wait_key", "hold", "hotkey"):
            key = stage.get("key", "W")
            stage["key"] = str(key).upper()
        if kind == "wait_marker" and not stage.get("regex"):
            raise PlanError(f"{source}: stage {index} (wait_marker) needs a 'regex'")
        if kind == "settle" and not isinstance(stage.get("seconds"), (int, float)):
            raise PlanError(f"{source}: stage {index} (settle) needs 'seconds'")
    data.setdefault("name", Path(source).stem)
    return data


def describe(stage: dict) -> str:
    kind = stage["type"]
    if kind == "wait_enter":
        return f"wait_enter       {stage.get('prompt', 'press Enter')}"
    if kind == "wait_key":
        return f"wait_key         {stage['key']} (up to {stage.get('timeout', 300):.0f} s)"
    if kind == "wait_marker":
        return f"wait_marker      /{stage['regex']}/ (up to {stage.get('timeout', 60):.0f} s)"
    if kind == "wait_ticks":
        return (
            f"wait_ticks       until the console says the renderer settled "
            f"(up to {stage.get('timeout', 120):.0f} s)"
        )
    if kind == "hold":
        return (
            f"hold             {stage['key']} at {stage.get('fps', 3):.0f} shot/s "
            f"(min {stage.get('min_hold_ms', 0):.0f} ms, max {stage.get('max_seconds', 10):.0f} s)"
        )
    if kind == "hotkey":
        return f"hotkey           {stage['key']} -> {stage.get('shots', 4)} shots"
    if kind == "burst":
        return f"burst            {stage.get('shots', 4)} shots every {stage.get('interval_ms', 400):.0f} ms"
    if kind == "settle":
        return f"settle           {stage['seconds']:.1f} s (explicit wait, not a signal)"
    if kind == "wait_exit":
        return f"wait_exit        runner exit (up to {stage.get('timeout', 120):.0f} s)"
    return f"note             {stage.get('text', '')}"


def outline(plan: dict) -> list[str]:
    return [describe(stage) for stage in plan["stages"]]
