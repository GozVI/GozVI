# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""The run's human-readable card: one self-contained HTML page per run.

The page is the design handoff's verification record with this run's own
``report.json`` embedded and its W-hold frames linked from the run folder, so a
double-click shows the verdict, the tick series against the threshold, every
refusal with its hash, the conditions and the screenshots - offline, no server.

Two things it deliberately never does: it does not compute a verdict (the card
renders ``verdict`` exactly as the rig wrote it), and it never treats a capture
as evidence of success (a flat, failed or missing frame renders as such, and
the visual check stays an outstanding manual task in the next-action line).

The page is a document that gets sent back, so it carries only what the card
renders: file names and folder-free figures, never the absolute paths the
report itself records.
"""

from __future__ import annotations

import json
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "card.html"
CARD_NAME = "report.html"


def view(report: dict) -> dict:
    """The report, reduced to what the card renders and stripped of local paths."""
    assertions = report.get("assertions") or {}
    drops = dict(assertions.get("drops") or {})
    drops["ticks"] = [
        {k: tick.get(k) for k in ("index", "dropped", "making", "fps", "draws")}
        for tick in drops.get("ticks") or []
    ]
    refusals = {
        k: (assertions.get("refusals") or {}).get(k)
        for k in ("status", "count", "hashes")
    }
    refusals["items"] = [
        {k: item.get(k) for k in ("hash", "stage", "interface", "reason")}
        for item in (assertions.get("refusals") or {}).get("items") or []
    ]
    folder = {
        k: (assertions.get("folder") or {}).get(k) for k in ("status", "reason", "usable", "required")
    }
    signals = {
        "status": (assertions.get("signals") or {}).get("status"),
        "fatal": (assertions.get("signals") or {}).get("fatal") or [],
        "notes": {
            kind: {"count": entry.get("count")}
            for kind, entry in ((assertions.get("signals") or {}).get("notes") or {}).items()
        },
    }
    shots_summary = assertions.get("captures") or {}
    budget = assertions.get("budget") or {}
    captures = [
        {
            "path": Path(shot.get("path") or "frame.png").name,
            "stage": shot.get("stage"),
            "method": shot.get("method"),
            "ok": shot.get("ok"),
            "flat": shot.get("flat"),
            "blank": shot.get("blank"),
            "size": shot.get("size"),
            "mean_luma": shot.get("mean_luma"),
        }
        for shot in report.get("captures") or []
    ]
    return {
        "schema": report.get("schema"),
        "rig": report.get("rig"),
        "label": Path(str(report.get("label") or "run")).name,
        "verdict": report.get("verdict"),
        "exit_reason": report.get("exit_reason"),
        "started_at": report.get("started_at"),
        "finished_at": report.get("finished_at"),
        "duration_s": report.get("duration_s"),
        "assertions": {
            "drops": drops,
            "refusals": refusals,
            "folder": folder,
            "signals": signals,
            "captures": {
                k: shots_summary.get(k)
                for k in ("status", "reason", "stage", "required", "captured", "usable", "flat", "failed")
            },
            "budget": budget,
        },
        "captures": captures,
        "conditions": report.get("conditions") or {},
        "console": {"lines": (report.get("console") or {}).get("lines")},
        "stages": [
            {k: stage.get(k) for k in ("type", "stage", "status", "seconds")}
            for stage in report.get("stages") or []
        ],
        "notes": report.get("notes") or [],
    }


def page(report: dict, out_dir: Path) -> str:
    """The card's HTML for one report, with that run's shots linked relatively."""
    template = TEMPLATE.read_text(encoding="utf-8")
    shots: dict[str, str] = {}
    for shot in report.get("captures") or []:
        if not shot.get("path"):
            continue
        name = Path(shot["path"]).name
        try:
            relative = Path(shot["path"]).resolve().relative_to(Path(out_dir).resolve())
        except (ValueError, OSError):
            relative = Path("shots") / name
        shots[name] = relative.as_posix()
    embedded = json.dumps(view(report), ensure_ascii=True).replace("</", "<\\/")
    return template.replace("/*EMBEDDED*/null", embedded).replace(
        "/*SHOTS*/{}", json.dumps(shots, ensure_ascii=True).replace("</", "<\\/")
    )


def write(report: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / CARD_NAME
    path.write_text(page(report, out_dir), encoding="utf-8")
    return path
