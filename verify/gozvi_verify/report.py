# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""Assemble and write the pass/fail report: one JSON, one readable summary."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import SCHEMA, __version__, card


def build(
    *,
    label: str,
    inputs: dict,
    judgement: dict,
    console: dict,
    stages: list[dict],
    captures: list[dict],
    runner: dict,
    exit_reason: str,
    notes: list[str] | None = None,
    conditions: dict | None = None,
) -> dict:
    started = inputs.get("started_at")
    finished = time.strftime("%Y-%m-%dT%H:%M:%S")
    duration = None
    if inputs.get("started_monotonic"):
        duration = round(time.monotonic() - inputs["started_monotonic"], 2)
    return {
        "schema": SCHEMA,
        "rig": f"gozvi-verify {__version__}",
        "label": label,
        "verdict": judgement["verdict"],
        "exit_reason": exit_reason,
        "started_at": started,
        "finished_at": finished,
        "duration_s": duration,
        "inputs": {k: v for k, v in inputs.items() if k != "started_monotonic"},
        "runner": runner,
        "assertions": judgement["assertions"],
        "console": console,
        "stages": stages,
        "captures": captures,
        "conditions": conditions or {},
        "notes": notes or [],
    }


def _mark(status: str) -> str:
    return {"pass": "PASS", "fail": "FAIL", "skip": "SKIP", "ok": "ok"}.get(status, status)


def _mark_pending(value) -> str:
    if value is None or value == "":
        return "pending"
    return str(value)


def summary_markdown(report: dict) -> str:
    drops = report["assertions"]["drops"]
    refusals = report["assertions"]["refusals"]
    folder = report["assertions"]["folder"]
    signals = report["assertions"]["signals"]

    lines = [
        f"# GozVI verify - {report['label']}",
        "",
        f"**Verdict: {report['verdict'].upper()}**  ({report['exit_reason']}, "
        f"{report['duration_s']} s)",
        "",
        f"- runner: `{report['runner'].get('command_line', '')}`",
        f"- replacement folder: `{report['inputs'].get('replace_dir') or '(none)'}`",
        f"- console log: `{report['console'].get('log')}` ({report['console'].get('lines')} lines)",
        "",
        "## Assertions",
        "",
        f"- drops: **{_mark(drops['status'])}** - {drops.get('reason') or 'settled at 0'} "
        f"(converged at tick {drops.get('converged_at_tick')}, final run {drops.get('final_run')}, "
        f"{drops.get('tick_count')} ticks)",
        f"- shader refusals: **{_mark(refusals['status'])}** - {refusals['count']} line(s)"
        + (f", hashes {', '.join(refusals['hashes'])}" if refusals["hashes"] else ""),
        f"- replacement folder: **{_mark(folder['status'])}** - {folder.get('reason') or 'read'}",
        f"- fatal signals: **{_mark(signals['status'])}**"
        + (f" - {', '.join(signals['fatal'])}" if signals["fatal"] else " - none"),
    ]
    shots = report["assertions"].get("captures")
    if shots:
        lines.append(
            f"- visual check: **{_mark(shots['status'])}** - {shots['usable']} usable "
            f"{shots['stage']} frame(s) of {shots['captured']} captured"
            + (f", {shots['flat']} flat/black" if shots["flat"] else "")
            + (f", {shots['failed']} failed" if shots["failed"] else "")
            + ("" if not shots["required"] else f"; {shots['required']} required")
        )
    budget = report["assertions"].get("budget")
    if budget and budget.get("status") == "fail":
        lines.append(f"- time budget: **FAIL** - {budget['reason']}")
    lines.append("")

    cond = report.get("conditions") or {}
    if cond:
        lines += ["## Conditions", "", "| field | value |", "| --- | --- |"]
        for key, value in cond.items():
            if isinstance(value, dict):
                value = " ".join(f"{k}={v}" for k, v in value.items())
            lines.append(f"| {key} | {_mark_pending(value)} |")
        lines.append("")

    ticks = drops.get("ticks") or []
    if ticks:
        lines += [
            "## Tick series",
            "",
            f"Dropped draws are whole numbers: the layer formats this meter with `{{:.0}}` over a "
            f"float, so `{drops.get('dropped_precision', '')}`.",
            "",
            "| tick | dropped | making | fps |",
            "| --- | --- | --- | --- |",
        ]
        for tick in ticks:
            fps = "" if tick["fps"] is None else f"{tick['fps']:.1f}"
            lines.append(f"| {tick['index']} | {tick['dropped']:.0f} | {tick['making']} | {fps} |")
        lines.append("")

    if refusals["items"]:
        lines += ["## Refusals", ""]
        for item in refusals["items"]:
            lines.append(
                f"- hash `{item['hash']}` stage `{item['stage']}`: {item['reason']}"
            )
        lines.append("")

    notes = signals.get("notes") or {}
    if notes:
        lines += ["## Watchlist (not fatal)", ""]
        for kind, entry in sorted(notes.items()):
            sample = entry["samples"][0] if entry["samples"] else ""
            lines.append(f"- {kind} x{entry['count']}: {sample}")
        lines.append("")

    if report["captures"]:
        lines += ["## Captures", "", "| file | stage | method | size | flat |", "| --- | --- | --- | --- | --- |"]
        for shot in report["captures"]:
            size = shot.get("size") or []
            lines.append(
                f"| {Path(shot['path']).name} | {shot.get('stage')} | {shot.get('method')} | "
                f"{'x'.join(str(s) for s in size)} | {shot.get('flat')} |"
            )
        lines.append("")

    if report["notes"]:
        lines += ["## Notes", ""] + [f"- {note}" for note in report["notes"]] + [""]

    return "\n".join(lines)


def write(report: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    md_path = out_dir / "summary.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(summary_markdown(report), encoding="utf-8")
    card.write(report, out_dir)
    return json_path, md_path


def print_summary(report: dict) -> None:
    drops = report["assertions"]["drops"]
    refusals = report["assertions"]["refusals"]
    print("")
    print(f"verdict: {report['verdict'].upper()}  ({report['exit_reason']}, {report['duration_s']} s)")
    print(
        f"  drops      {_mark(drops['status']):4}  {drops.get('reason') or 'settled at 0'} "
        f"[ticks {drops['tick_count']}, converged at {drops['converged_at_tick']}]"
    )
    print(f"  refusals   {_mark(refusals['status']):4}  {refusals['count']} line(s)")
    for item in refusals["items"][:10]:
        print(f"             hash {item['hash']} stage {item['stage']}: {item['reason']}")
    folder = report["assertions"]["folder"]
    print(f"  folder     {_mark(folder['status']):4}  {folder.get('reason') or 'read'}")
    signals = report["assertions"]["signals"]
    if signals["fatal"]:
        print(f"  signals    FAIL  {', '.join(signals['fatal'])}")
    for kind, entry in sorted((signals.get("notes") or {}).items()):
        print(f"  watchlist  {kind} x{entry['count']}")
    shots = report["assertions"].get("captures")
    if shots:
        print(
            f"  captures   {_mark(shots['status']):4}  {shots['usable']} usable {shots['stage']} "
            f"frame(s) of {shots['captured']}"
            + (f", {shots['flat']} flat/black" if shots["flat"] else "")
            + (f"; {shots['required']} required" if shots["required"] else "")
        )
    budget = report["assertions"].get("budget")
    if budget and budget.get("status") == "fail":
        print(f"  budget     FAIL  {budget['reason']}")
