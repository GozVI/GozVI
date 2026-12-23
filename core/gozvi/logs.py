# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""`gozvi status`: what the last run of each runner actually did, from the
logs the installs already write. Nothing is started, nothing is written; when
there is no log to read, this says so instead of guessing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .detect import Install

STAMP_RE = re.compile(r"^\[?(\d{2}):(\d{2}):(\d{2})(?:[.:](\d{1,3}))?\]?")
SESSION_RE = re.compile(
    r"Session: process (?P<pid>\d+) started (?P<started>[\d\-]+ [\d:.]+) local \(UTC(?P<utc>[+-][\d:]+)\)")
SYSTEM_RE = re.compile(r"^\[[\d:.]+\] System: (?P<system>.+)$")
ADAPTER_RE = re.compile(r"^\[[\d:.]+\] Display adapter: (?P<adapter>.+)$")
CONTROL_RE = re.compile(r"Initial control: mode=(?P<mode>\S+) multiplier=(?P<mult>\S+)")
END_RE = re.compile(r"^\[\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?\]\s+Session end", re.MULTILINE | re.IGNORECASE)


def last_stamp(text: str) -> str | None:
    """Timestamp of the last log line that has one (HH:MM:SS.mmm)."""
    for line in reversed(text.splitlines()):
        match = STAMP_RE.match(line.strip())
        if match:
            hh, mm, ss, ms = match.groups()
            return f"{hh}:{mm}:{ss}" + (f".{ms}" if ms else "")
    return None


def first_stamp(text: str) -> str | None:
    for line in text.splitlines():
        match = STAMP_RE.match(line.strip())
        if match:
            hh, mm, ss, ms = match.groups()
            return f"{hh}:{mm}:{ss}" + (f".{ms}" if ms else "")
    return None


def parse_kv_list(line: str) -> dict[str, str]:
    """Flatten `k=v k=v` pairs out of a single log line (last wins)."""
    out: dict[str, str] = {}
    for match in re.finditer(r"([A-Za-z_][\w.]*)=(\S+)", line):
        out[match.group(1)] = match.group(2)
    return out


@dataclass
class Heartbeat:
    stamp: str | None = None
    route: str | None = None
    ready: str | None = None
    control: str | None = None
    multiplier: str | None = None
    presented: str | None = None
    menu_state: str | None = None
    presents: str | None = None
    latency_mean_ms: str | None = None
    latency_p99_ms: str | None = None


def parse_mfg_log(text: str) -> dict[str, Any]:
    """Parse an RTXMFG-<exe>-<hash>.log written by the MFG-Unlocker proxy."""
    out: dict[str, Any] = {}
    session = SESSION_RE.search(text)
    if session:
        out["pid"] = session.group("pid")
        out["started"] = session.group("started")
        out["utc_offset"] = session.group("utc")
    for line in text.splitlines():
        if "System:" in line:
            system = SYSTEM_RE.search(line.strip())
            if system:
                out["system"] = system.group("system")
            continue
        adapter = ADAPTER_RE.match(line.strip())
        if adapter:
            out.setdefault("adapters", []).append(adapter.group("adapter"))
            continue
        control = CONTROL_RE.search(line)
        if control:
            out["control"] = control.group("mode")
            out["multiplier"] = control.group("mult")
            continue
        if "Latency monitor:" in line:
            pairs = parse_kv_list(line.split("Latency monitor:", 1)[1])
            for key, target in (("mean", "latency_mean_ms"), ("1%high", "latency_p99_ms")):
                if key in pairs and pairs[key] not in ("0.0",):
                    out[target] = pairs[key]
    out["log_open"] = first_stamp(text)
    out["last_stamp"] = last_stamp(text)
    out["clean_end"] = bool(END_RE.search(text))
    out["line_count"] = text.count("\n") + (1 if text else 0)
    return out


_NR_EXP_RE = re.compile(r"\[DLSS5 NR\] NR-EXP v1 (?P<body>.*)")
_NR_VRAM_RE = re.compile(r"\[DLSS5 NR\] NR-VRAM v2 (?P<body>.*)")
_NR_RAM_RE = re.compile(r"\[DLSS5 NR\] NR-RAM v1 (?P<body>.*)")
_NR_LOG_RE = re.compile(r"\[DLSS5 NR\] NR-LOG v1 (?P<body>.*)")


def parse_reshade_log(text: str) -> dict[str, Any]:
    """Parse ReShade.log (RenoDX DLSS-RR addon lines)."""
    out: dict[str, Any] = {}
    exp: dict[str, str] = {}
    for line in text.splitlines():
        for pattern, bucket in ((_NR_EXP_RE, "exp"), (_NR_VRAM_RE, "vram"),
                                (_NR_RAM_RE, "ram"), (_NR_LOG_RE, "log")):
            match = pattern.search(line)
            if match:
                pairs = parse_kv_list(match.group("body"))
                if bucket == "exp":
                    exp = pairs
                else:
                    out[bucket] = pairs
    if exp:
        out["exp"] = exp
        gap = exp.get("gap_mean_us")
        if gap and gap.isdigit() and int(gap) > 0:
            out["present_interval_ms"] = round(int(gap) / 1000.0, 2)
            out["derived_present_hz"] = round(1_000_000 / int(gap), 1)
    out["first_stamp"] = first_stamp(text)
    out["last_stamp"] = last_stamp(text)
    return out


def read_vram_observed(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def count_crashes(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    entries = [block for block in text.split("\n\n") if block.strip()]
    last_message = None
    for line in reversed(text.splitlines()):
        if line.startswith("larp:"):
            last_message = line.strip()
            break
    out: dict[str, Any] = {"entries": len(entries), "bytes": len(text)}
    if last_message:
        out["last"] = last_message[:280]
    return out


def _newest(folder: Path, pattern: str) -> Path | None:
    files = [p for p in folder.glob(pattern) if p.is_file()]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def status_vodka(install: Install) -> dict[str, Any]:
    root = Path(install.root)
    out: dict[str, Any] = {"runner": "vodka", "root": str(root), "sources": [], "notes": []}
    if not root.is_dir():
        out["notes"].append("upstream layer folder not found; nothing to read")
        return out

    mfg = _newest(root, "RTXMFG-vodka-*.log")
    if mfg:
        info = parse_mfg_log(mfg.read_text(encoding="utf-8", errors="replace"))
        out["mfg_log"] = {"file": str(mfg), "modified": _mtime(mfg), **info}
        out["sources"].append(f"RTXMFG proxy log ({mfg.name})")
    else:
        out["notes"].append("no RTXMFG-vodka-*.log: the MFG-Unlocker proxy has not run here")

    reshade = root / "ReShade.log"
    if reshade.is_file():
        info = parse_reshade_log(_tail(reshade, 400_000))
        out["reshade_log"] = {"file": str(reshade), "modified": _mtime(reshade), **info}
        out["sources"].append("ReShade.log (RenoDX DLSS-RR addon)")
    else:
        out["notes"].append("no ReShade.log")

    data_dir = Path(install.data_dir) if install.data_dir else None
    if data_dir:
        observed = read_vram_observed(data_dir / "vram-observed.json")
        if observed:
            out["vram_observed"] = {
                "file": str(data_dir / "vram-observed.json"),
                "modified": _mtime(data_dir / "vram-observed.json"),
                "gpu": observed.get("gpu"),
                "driver": observed.get("driverVersion"),
                "console": observed.get("console"),
                "resolution": observed.get("resolution"),
                "upscaler": observed.get("upscaler"),
                "upscaler_mode": observed.get("upscalerMode"),
                "frame_generation": observed.get("frameGeneration"),
                "ray_reconstruction": observed.get("rayReconstruction"),
                "peak_used_mb": observed.get("peakUsedMb"),
                "median_used_mb": observed.get("medianUsedMb"),
                "median_budget_mb": observed.get("medianBudgetMb"),
                "samples": observed.get("totalSamples"),
            }
            out["sources"].append("vram-observed.json")
        crashes = data_dir / "crashes.log"
        if crashes.is_file():
            out["crashes"] = {"file": str(crashes), "modified": _mtime(crashes),
                              **count_crashes(crashes)}
            out["sources"].append("crashes.log")
        stalls = data_dir / "stalls.log"
        if stalls.is_file() and stalls.stat().st_size:
            out["stalls"] = {"file": str(stalls), "modified": _mtime(stalls),
                             "bytes": stalls.stat().st_size}
            out["sources"].append("stalls.log")
    return out


def status_lmb(install: Install) -> dict[str, Any]:
    root = Path(install.root)
    out: dict[str, Any] = {"runner": "lmb", "root": str(root), "sources": [], "notes": []}
    if not root.is_dir():
        out["notes"].append("base project folder not found; nothing to read")
        return out
    if install.kind != "full":
        out["notes"].append(
            "no larp-launcher.exe here, so there is no lmb.toml, no logs\\ folder and no run to "
            "summarise; this folder is the shared larp data directory")
    logs = [p for p in root.rglob("*.log") if p.is_file()] if install.kind == "full" else []
    for log in sorted(logs, key=lambda p: p.stat().st_mtime, reverse=True)[:5]:
        out.setdefault("files", []).append(
            {"file": str(log), "modified": _mtime(log), "bytes": log.stat().st_size,
             "tail": _tail(log, 4000).strip().splitlines()[-3:]})
        out["sources"].append(log.name)
    achievements = root / "achievements" / "achievements.log"
    if achievements.is_file():
        out["achievements"] = {"file": str(achievements), "modified": _mtime(achievements),
                              "lines": len(_tail(achievements, 100_000).splitlines())}
    return out


def _mtime(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return "?"


def _tail(path: Path, limit: int) -> str:
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > limit:
                handle.seek(size - limit)
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def collect(vodka: Install, lmb: Install) -> dict[str, Any]:
    return {"vodka": status_vodka(vodka), "lmb": status_lmb(lmb)}


def render_human(report: dict[str, Any]) -> str:
    lines: list[str] = ["GozVI status", "=" * 15]
    for name in ("vodka", "lmb"):
        section = report[name]
        lines.append("")
        lines.append(section["runner"].upper())
        lines.append(f"  folder   {section['root']}")
        if section["sources"]:
            lines.append(f"  read     {', '.join(section['sources'])}")
        else:
            lines.append("  read     nothing")
        for note in section.get("notes", []):
            lines.append(f"  note     {note}")

        mfg = section.get("mfg_log")
        if mfg:
            lines.append("")
            lines.append("  last run (MFG-Unlocker proxy)")
            if mfg.get("started"):
                lines.append(f"    started     {mfg['started']} local (UTC{mfg.get('utc_offset')}), pid {mfg.get('pid')}")
            if mfg.get("last_stamp"):
                lines.append(f"    last line   {mfg['last_stamp']}")
            lines.append(f"    session end {'written' if mfg.get('clean_end') else 'NOT written (stopped abruptly)'}")
            if mfg.get("system"):
                lines.append(f"    host        {mfg['system']}")
            for adapter in mfg.get("adapters", []):
                lines.append(f"    adapter     {adapter}")
            if mfg.get("control"):
                lines.append(f"    FG control  mode={mfg['control']} multiplier={mfg.get('multiplier')}")
            if mfg.get("latency_mean_ms"):
                lines.append(f"    latency     mean {mfg['latency_mean_ms']} ms, 1% high {mfg.get('latency_p99_ms')} ms")

        reshade = section.get("reshade_log")
        if reshade:
            exp = reshade.get("exp", {})
            lines.append("")
            lines.append("  DLSS Ray Reconstruction (ReShade addon)")
            if exp:
                lines.append(
                    f"    frames      presents={exp.get('presents')} served={exp.get('served')} "
                    f"verdict={exp.get('verdict')} busy={exp.get('busy')}")
                if reshade.get("present_interval_ms"):
                    lines.append(
                        f"    pacing      {reshade['present_interval_ms']} ms between presents "
                        f"(~{reshade['derived_present_hz']} Hz derived)")
            vram = reshade.get("vram", {})
            if vram.get("live_total"):
                mb = int(vram["live_total"]) / (1024 * 1024)
                budget = int(vram.get("budget", 0)) / (1024 * 1024)
                lines.append(f"    VRAM live   {mb:,.0f} MB of {budget:,.0f} MB budget")

        observed = section.get("vram_observed")
        if observed:
            lines.append("")
            lines.append("  last run (the upstream layer's own VRAM report)")
            lines.append(f"    picture     {observed.get('resolution')} / {observed.get('upscaler')} "
                         f"{observed.get('upscaler_mode')} / FG {observed.get('frame_generation')}")
            if observed.get("peak_used_mb"):
                lines.append(f"    VRAM peak   {observed['peak_used_mb']:,} MB "
                             f"(median {observed.get('median_used_mb', 0):,} MB, "
                             f"budget {observed.get('median_budget_mb', 0):,} MB)")
            if observed.get("samples"):
                lines.append(f"    samples     {observed['samples']:,}")

        crashes = section.get("crashes")
        if crashes and crashes.get("entries"):
            lines.append("")
            lines.append(f"  crashes log {crashes['entries']} entr(y/ies), last write {crashes.get('modified')}")
            if crashes.get("last"):
                lines.append(f"    last      {crashes['last']}")
        for fileinfo in section.get("files", [])[:3]:
            lines.append("")
            lines.append(f"  log         {fileinfo['file']}")
            for tail_line in fileinfo.get("tail", []):
                lines.append(f"    | {tail_line}")
    return "\n".join(lines)


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=False)
