# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""One verification run: launch, watch the console, capture, judge, report."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import logparse, plan as planmod, report as reportmod, screen
from .runner import Runner, RunnerSpec


@dataclass
class Config:
    runner_cmd: list[str]
    runner_cwd: Path
    env: dict
    out_dir: Path
    plan: dict
    label: str = "run"
    replace_dir: str | None = None
    game_exe: str | None = None
    capture: bool = True
    window_exe: str | None = None
    window_title: str | None = None
    consecutive: int = 2
    max_seconds: float = 900.0
    kill_on_finish: bool = True
    echo: str = "interesting"
    require_replace: bool = False
    min_captures: int = 0
    started_at: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))


class Session:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.feed = logparse.ConsoleFeed(consecutive_required=cfg.consecutive)
        self.runner: Runner | None = None
        self.captures: list[dict] = []
        self.stages: list[dict] = []
        self.notes: list[str] = []
        self.window = None
        self.exit_reason: str | None = None
        self.started_monotonic = time.monotonic()
        self.console_source: dict = {"source": "pipe", "mirror_lines": 0, "mirror_ticks": 0, "missing": 0}
        self.shots_dir = Path(cfg.out_dir) / "shots"
        self.manifest = Path(cfg.out_dir) / "captures.json"

    # -- helpers --------------------------------------------------------
    def _expired(self) -> bool:
        return time.monotonic() - self.started_monotonic > self.cfg.max_seconds

    def _window(self):
        if self.window is not None and self.window.pid and screen._process_alive(self.window.pid):
            return self.window
        exe = self.cfg.window_exe or (
            Path(self.cfg.game_exe).name if self.cfg.game_exe else None
        )
        for _ in range(3):
            found = screen.find_window(exe=exe, title=self.cfg.window_title, min_area=640 * 360)
            if found is not None:
                self.window = found
                return found
            time.sleep(0.5)
        return None

    def _shot(self, stage: str) -> dict | None:
        if not self.cfg.capture:
            return None
        window = self._window()
        if window is None:
            if not any("no game window" in n for n in self.notes):
                self.notes.append(
                    "no game window found: captures skipped (pass --window-exe/--window-title, "
                    "or check that the title is running)"
                )
            return None
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        name = f"{len(self.captures) + 1:03d}_{stage}_{time.strftime('%H%M%S')}.png"
        result = screen.capture(window, self.shots_dir / name, note=stage)
        result["stage"] = stage
        self.captures.append(result)
        self.manifest.write_text(json.dumps(self.captures, indent=2), encoding="utf-8")
        flag = " (flat/black)" if result.get("flat") else " (blank frame)" if result.get("blank") else ""
        print(f"  * shot {name} [{result.get('method')}]{flag}", flush=True)
        return result

    def _converged(self, feed: logparse.ConsoleFeed) -> bool:
        return feed.drops_status()["status"] == "pass"

    # -- stages ---------------------------------------------------------
    def _run_stage(self, stage: dict) -> dict:
        kind = stage["type"]
        started = time.monotonic()
        record: dict = {"type": kind, "stage": stage.get("stage", kind), "status": "ok"}
        feed = self.feed
        print(f"  -> {stage['type']}: {stage.get('prompt') or stage.get('text') or ''}".rstrip(), flush=True)

        if kind == "wait_enter":
            print(f"     {stage.get('prompt', 'press Enter here')}", flush=True)
            try:
                input("     [Enter when done] ")
            except EOFError:
                record["status"] = "no_person"
                self.notes.append("stdin gave no person: wait_enter skipped")
        elif kind == "wait_key":
            print(f"     press {stage['key']} in-game when ready (up to {stage.get('timeout', 300):.0f} s)", flush=True)
            ok = screen.wait_press(stage["key"], stage.get("timeout", 300), stop=self._stop)
            record["status"] = "ok" if ok else "timeout"
        elif kind == "wait_marker":
            hit = feed.wait_for_text(
                re.compile(stage["regex"], re.IGNORECASE), stage.get("timeout", 60)
            )
            record["status"] = "ok" if hit else "timeout"
            record["line"] = hit
        elif kind == "wait_ticks":
            ok = feed.wait_until(
                self._converged, stage.get("timeout", 120)
            )
            record["status"] = "ok" if ok else "timeout"
            drops = feed.drops_status()
            record["ticks"] = drops["tick_count"]
            record["converged_at_tick"] = drops["converged_at_tick"]
        elif kind == "settle":
            seconds = float(stage["seconds"])
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and not self._stop.is_set():
                time.sleep(0.1)
        elif kind == "hold":
            record.update(self._hold(stage))
        elif kind == "hotkey":
            print(f"     press {stage['key']} to capture", flush=True)
            if screen.wait_press(stage["key"], stage.get("timeout", 300), stop=self._stop):
                self._burst(stage)
                record["status"] = "ok"
            else:
                record["status"] = "timeout"
        elif kind == "burst":
            self._burst(stage)
        elif kind == "wait_exit":
            code = self.runner.wait_exit(stage.get("timeout", 120))
            record["status"] = "ok" if code is not None else "timeout"
            record["returncode"] = code
        elif kind == "note":
            pass

        record["seconds"] = round(time.monotonic() - started, 2)
        return record

    def _burst(self, stage: dict) -> None:
        shots = int(stage.get("shots", 4))
        interval = float(stage.get("interval_ms", 400)) / 1000.0
        for _ in range(shots):
            if self._stop.is_set():
                return
            self._shot(stage.get("stage", "burst"))
            deadline = time.monotonic() + interval
            while time.monotonic() < deadline:
                time.sleep(0.02)

    def _hold(self, stage: dict) -> dict:
        """Capture across the hold, keyed on the key itself, not on a timed guess."""
        key = stage.get("key", "W")
        interval = 1.0 / max(float(stage.get("fps", 3.0)), 0.5)
        min_hold = float(stage.get("min_hold_ms", 1200)) / 1000.0
        max_seconds = float(stage.get("max_seconds", 12.0))
        tail = float(stage.get("tail_ms", 400)) / 1000.0
        if stage.get("prompt"):
            print(f"     {stage['prompt']}", flush=True)

        if not screen.wait_press(key, stage.get("timeout", 300), stop=self._stop):
            return {"status": "timeout", "held_ms": 0, "shots": 0}

        first = 0
        start = time.monotonic()
        while time.monotonic() - start < max_seconds:
            if self._stop.is_set() or self._expired():
                break
            if not screen.key_down(key):
                break
            self._shot(stage.get("stage", "hold"))
            first += 1
            deadline = time.monotonic() + interval
            while time.monotonic() < deadline:
                time.sleep(0.01)
        held = time.monotonic() - start

        # A release lands a frame or two early; keep capturing past it.
        tail_end = time.monotonic() + tail
        while time.monotonic() < tail_end:
            self._shot(stage.get("stage", "hold"))
            time.sleep(interval)

        return {
            "status": "ok" if held >= min_hold else "short",
            "held_ms": round(held * 1000.0),
            "shots": first,
        }

    # -- the run --------------------------------------------------------
    def run(self) -> tuple[dict, int]:
        cfg = self.cfg
        Path(cfg.out_dir).mkdir(parents=True, exist_ok=True)
        self._stop = _StopFlag()

        print("plan:")
        for line in planmod.outline(cfg.plan):
            print(f"  {line}")
        print("")

        spec = RunnerSpec(
            cmd=cfg.runner_cmd,
            cwd=cfg.runner_cwd,
            env=cfg.env,
            log_path=Path(cfg.out_dir) / "console.log",
            mirror_path=Path(cfg.out_dir) / "runner-mirror.log",
            echo=cfg.echo,
        )
        self.runner = Runner(spec, self.feed)
        self.runner.start()
        print(f"started pid {self.runner.proc.pid}: {spec.cmd[0]}")
        print("")

        try:
            for stage in cfg.plan["stages"]:
                if self._expired():
                    self.exit_reason = "timeout"
                    break
                if not self.runner.alive():
                    self.notes.append("runner exited before the plan finished")
                    self.exit_reason = "runner-exit"
                    break
                record = self._run_stage(stage)
                self.stages.append(record)
                if record["status"] in ("timeout", "short", "no_person"):
                    self.notes.append(
                        f"stage {record['stage']} ({record['type']}) did not complete: {record['status']}"
                    )
        except KeyboardInterrupt:
            self.exit_reason = "interrupted"
            self._stop.set()
            print("\ninterrupted; writing what was captured")

        if self.exit_reason is None:
            self.exit_reason = "stages-complete" if self.runner.alive() else "runner-exit"

        self.runner.drain(1.5)
        stop_info = {"stopped": False, "reason": "left running"}
        if cfg.kill_on_finish and self.runner.alive():
            stop_info = self.runner.stop()
        elif not self.runner.alive():
            stop_info = {"stopped": False, "reason": f"exited {self.runner.returncode()}"}
        self.runner.join_reader(2.0)

        mirror = mirror_source(self.feed, spec.mirror_path)
        if mirror["source"] == "mirror":
            self.notes.append(
                "the console pipe captured no lines, so the layer's own mirror was judged "
                f"instead ({mirror['mirror_lines']} lines, {mirror['mirror_ticks']} ticks)"
            )
        elif mirror["missing"]:
            self.notes.append(
                f"the console pipe holds {mirror['missing']} line(s) fewer than the layer's "
                "mirror: the tick series may be short"
            )
        self.console_source = mirror

        over_budget = None
        if self.exit_reason == "timeout":
            over_budget = f"the run hit its {cfg.max_seconds:.0f} s time limit before the plan finished"
        judgement = logparse.judge(
            self.feed,
            expect_folder=cfg.replace_dir,
            require_folder=cfg.require_replace,
            captures=self.captures,
            min_captures=cfg.min_captures if cfg.capture else 0,
            over_budget=over_budget,
        )
        code = 0 if judgement["verdict"] == "pass" else 1
        if self.exit_reason == "interrupted":
            code = 3
        if not self.feed.ticks:
            self.notes.append("no status ticks: the title never reported a frame line")

        report = _report(self, judgement, cfg, stop_info)
        json_path, md_path = reportmod.write(report, Path(cfg.out_dir))
        reportmod.print_summary(report)
        print(f"\nreport: {json_path}")
        print(f"summary: {md_path}")
        return report, code


def mirror_source(feed: logparse.ConsoleFeed, mirror_path) -> dict:
    """Use the layer's own ``LARP_LOG_FILE`` copy when the pipe captured nothing.

    The mirror is a second copy the layer writes itself, so a pipe lost at
    startup still leaves a judgeable console.  It is only read when the pipe is
    empty, and the report records that the series came from it, so a recovered
    run is labelled rather than passed off as a normal one.
    """
    result = {"source": "pipe", "mirror_lines": 0, "mirror_ticks": 0, "missing": 0}
    if not mirror_path:
        return result
    path = Path(mirror_path)
    if not path.is_file():
        return result
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    result["mirror_lines"] = len(lines)
    if feed.lines == 0 and lines:
        for line in lines:
            feed.feed(line)
        result["source"] = "mirror"
        result["mirror_ticks"] = len(feed.ticks)
    elif feed.lines:
        result["missing"] = max(0, len(lines) - feed.lines)
    return result


def _file_identity(path_text: str | None) -> dict:
    """What build this run actually launched, by content, not by intent."""
    if not path_text:
        return {"path_name": None, "sha256": None, "bytes": None}
    path = Path(path_text)
    if not path.is_file():
        return {"path_name": path.name, "sha256": None, "bytes": None}
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return {"path_name": path.name, "sha256": None, "bytes": path.stat().st_size}
    return {"path_name": path.name, "sha256": digest.hexdigest(), "bytes": path.stat().st_size}


def conditions(cfg: Config, captures: list[dict]) -> dict:
    """Every number a reader needs to read the verdict: measured, or null.

    Nothing here is inferred from something else: the resolution is the size of
    a frame the rig actually captured, the refresh is the desktop mode the game
    presented into, and a fact the rig cannot see (driver version, upscaler,
    frame generation) stays null and prints as pending.
    """
    display = screen.display_mode()
    framed = [c for c in captures if c.get("ok") and c.get("size")]
    usable = [c for c in framed if not c.get("flat")]
    chosen = (usable or framed or [None])[0]
    build = _file_identity(cfg.runner_cmd[0] if cfg.runner_cmd else None)
    return {
        "build_hash": build["sha256"],
        "build_bytes": build["bytes"],
        "build_name": build["path_name"],
        "resolution": (
            f"{chosen['size'][0]}x{chosen['size'][1]}" if chosen and chosen.get("size") else None
        ),
        "resolution_source": "captured frame size" if chosen else None,
        "refresh_hz": display.get("refresh_hz") if display else None,
        "refresh_source": "desktop display mode the title presented into" if display else None,
        "desktop": display,
        "windows_build": platform.version(),
        "upscaler": None,
        "upscaler_mode": None,
        "frame_generation": None,
        "driver": None,
    }


class _StopFlag:
    def __init__(self) -> None:
        self._set = False

    def set(self) -> None:
        self._set = True

    def is_set(self) -> bool:
        return self._set


def _report(session: Session, judgement: dict, cfg: Config, stop_info: dict) -> dict:
    feed = session.feed
    runner_info = {
        "command_line": session.runner.command_line if session.runner else None,
        "cwd": str(cfg.runner_cwd),
        "pid": session.runner.proc.pid if session.runner and session.runner.proc else None,
        "returncode": session.runner.returncode() if session.runner else None,
        "stop": stop_info,
        "uptime_s": round(time.time() - session.runner.started_at, 2) if session.runner else None,
    }
    console = {
        "log": str(Path(cfg.out_dir) / "console.log"),
        "mirror": cfg.env.get("LARP_LOG_FILE"),
        "lines": feed.lines,
        "source": session.console_source.get("source", "pipe"),
        "mirror_lines": session.console_source.get("mirror_lines", 0),
    }
    console.update(
        {
            "first_line_s": feed.first_at,
            "last_line_s": feed.last_at,
            "line_span_s": (
                round(feed.last_at - feed.first_at, 3)
                if feed.first_at is not None and feed.last_at is not None
                else None
            ),
        }
    )
    return reportmod.build(
        label=cfg.label,
        inputs={
            "replace_dir": cfg.replace_dir,
            "game_exe": cfg.game_exe,
            "console_model": "series-s",
            "window_exe": cfg.window_exe,
            "window_title": cfg.window_title,
            "started_at": cfg.started_at,
            "started_monotonic": session.started_monotonic,
            "capture": cfg.capture,
        },
        judgement=judgement,
        console=console,
        stages=session.stages,
        captures=session.captures,
        runner=runner_info,
        exit_reason=session.exit_reason or "unknown",
        notes=session.notes,
        conditions=conditions(cfg, session.captures),
    )
