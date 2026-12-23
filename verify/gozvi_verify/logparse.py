# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""Turn the layer's console tail into the facts a verdict needs.

Pure: no I/O, no subprocesses.  The session feeds lines as they arrive and
asks for a snapshot when the run ends, so the same code judges a live run and
a stored log file.

Every assertion is fail-closed: a fact that was never established is a failure,
never a pass.  The two that used to be optional are the ones a release claim
rests on - was a replacement folder actually read, and were the W-hold frames
actually captured - so both are requested explicitly (``require_folder``,
``min_captures``) and a run that was asked for them and did not produce them
fails with the reason spelled out.

What is asserted, and why those two things (from the layer's own source):

* ``dropped per frame: N without a host pipeline`` - logged once per meter
  report by ``larp_gpu::host``.  A replacement shader that binds correctly
  leaves the title drawing through host pipelines, so N falls to 0 and stays
  there.  Pass needs N = 0 on two consecutive ticks, and the run has to *end*
  clean: converging early and spiking again is a regression, not a pass.
* ``shader replacement refused`` - one warn per unusable file in
  ``larp-gpu/src/shader_replace.rs``.  A single occurrence means that file
  was silently replaced by the translation, which is exactly the failure this
  lane exists to catch.  The program hash is in the file name
  (``<16 lower-case hex digits>.<stage>.<ext>``) and is reported with it.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

# larp_gpu::host's meter line: "58.4 fps, 17.1 ms/frame (...), 3120 draws/frame;
# dropped per frame: 0 without a host pipeline (0 being made), ..."
TICK_RE = re.compile(
    r"(?P<dropped>\d+(?:\.\d+)?)\s+without a host pipeline\s*\((?P<making>\d+)\s+being made\)"
)
FPS_RE = re.compile(r"(?P<fps>\d+(?:\.\d+)?)\s+fps,")
DRAWS_RE = re.compile(r"(?P<draws>\d+(?:\.\d+)?)\s+draws/frame")

# Covers "shader replacement refused", "shader replacement interface refused"
# and the variant prefixes ("sm 6.10 ", "wide ", "-Od ").
REFUSAL_RE = re.compile(r"\bshader replacement\b[^:]*\brefused\b")
INTERFACE_RE = re.compile(r"\bshader replacement interface\b[^:]*\brefused\b")
FOLDER_READ_RE = re.compile(r"\bshader replacements:\s+folder read\b")
USABLE_RE = re.compile(r"\busable=(\d+)\b")
REFUSED_FIELD_RE = re.compile(r"\brefused=(\d+)\b")
FOLDER_FIELD_RE = re.compile(r"\bfolder=(.+?)(?=\s+\w+=|$)")

HASH_FILE_RE = re.compile(r"\b([0-9a-f]{16})\.(vertex|pixel|compute|mesh)\b")
HASH_ANY_RE = re.compile(r"\b([0-9a-f]{16})\b")

# Anything that ends the run's usefulness even if the tick series looked fine.
FATAL_RES = (
    (re.compile(r"panicked at|thread '[^']*' panicked"), "panic"),
    (re.compile(r"0x887A0005|DXGI_ERROR_DEVICE_(?:REMOVED|HUNG|RESET)|device lost", re.I), "device_lost"),
)

# Everything else that hints at a fallback or a refusal: recorded, not fatal,
# so an unexpected regression ahead of the known ones is still visible.
SOFT_RES = (
    (re.compile(r"\bfalling back\b|\bfalls? back\b", re.I), "fallback"),
    (re.compile(r"\bleft out\b|\bleft to (?:it|the)\b", re.I), "left_out"),
    (re.compile(r"MISSING_SHADER_REPLACE", re.I), "missing_replacement"),
    (re.compile(r"\brefused\b", re.I), "refused_other"),
)


@dataclass
class Tick:
    index: int
    dropped: float
    making: int
    fps: float | None
    draws: float | None
    at: float
    line: str

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "dropped": self.dropped,
            "making": self.making,
            "fps": self.fps,
            "draws": self.draws,
            "at": round(self.at, 3),
            "line": self.line,
        }


def clean(line: str) -> str:
    """One console line: ANSI stripped, no line ending, right-trimmed."""
    return ANSI_RE.sub("", line).replace("\r", "").rstrip()


def refusal_hash(line: str) -> tuple[str | None, str | None]:
    """The program hash and stage a refusal line names, when it names them."""
    m = HASH_FILE_RE.search(line)
    if m:
        return m.group(1), m.group(2)
    m = HASH_ANY_RE.search(line)
    return (m.group(1), None) if m else (None, None)


def refusal_reason(line: str) -> str:
    """The ``why`` of a refusal: everything after "refused:" up to the trailing note."""
    at = line.find("refused:")
    if at < 0:
        return line
    why = line[at + len("refused:") :].strip()
    for tail in ("; the translation is used", " file="):
        cut = why.find(tail)
        if cut >= 0:
            why = why[:cut]
    return why.strip()


class ConsoleFeed:
    """Thread-safe accumulator over the runner's console tail."""

    def __init__(self, consecutive_required: int = 2) -> None:
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self.consecutive_required = consecutive_required
        self.opened = time.monotonic()
        self.lines = 0
        self.first_at: float | None = None
        self.last_at: float | None = None
        self.ticks: list[Tick] = []
        self.refusals: list[dict] = []
        self.folder_reads: list[dict] = []
        self.signals: dict[str, dict] = {}
        self.last_line: str = ""

    # -- ingest ---------------------------------------------------------
    def feed(self, raw: str) -> None:
        text = clean(raw)
        if not text.strip():
            return
        now = time.monotonic() - self.opened
        with self._cv:
            if self.first_at is None:
                self.first_at = now
            self.last_at = now
            self.lines += 1
            self.last_line = text
            self._classify(text, now)
            self._cv.notify_all()

    def _signal(self, kind: str, text: str) -> None:
        entry = self.signals.setdefault(kind, {"count": 0, "samples": []})
        entry["count"] += 1
        if len(entry["samples"]) < 3:
            entry["samples"].append(text[:400])

    def _classify(self, text: str, now: float) -> None:
        refusal = REFUSAL_RE.search(text)
        if refusal:
            program_hash, stage = refusal_hash(text)
            self.refusals.append(
                {
                    "hash": program_hash,
                    "stage": stage,
                    "interface": bool(INTERFACE_RE.search(text)),
                    "reason": refusal_reason(text),
                    "at": round(now, 3),
                    "line": text,
                }
            )
            return

        if FOLDER_READ_RE.search(text):
            usable = USABLE_RE.search(text)
            refused = REFUSED_FIELD_RE.search(text)
            folder = FOLDER_FIELD_RE.search(text)
            self.folder_reads.append(
                {
                    "folder": folder.group(1) if folder else None,
                    "usable": int(usable.group(1)) if usable else None,
                    "refused": int(refused.group(1)) if refused else None,
                    "at": round(now, 3),
                    "line": text,
                }
            )
            return

        tick = TICK_RE.search(text)
        if tick and "dropped per frame:" in text:
            fps = FPS_RE.search(text)
            draws = DRAWS_RE.search(text)
            self.ticks.append(
                Tick(
                    index=len(self.ticks),
                    dropped=float(tick.group("dropped")),
                    making=int(tick.group("making")),
                    fps=float(fps.group("fps")) if fps else None,
                    draws=float(draws.group("draws")) if draws else None,
                    at=now,
                    line=text,
                )
            )
            return

        for pattern, kind in FATAL_RES:
            if pattern.search(text):
                self._signal(kind, text)
                return
        for pattern, kind in SOFT_RES:
            if pattern.search(text):
                self._signal(kind, text)
                return

    # -- waiting --------------------------------------------------------
    def wait_until(self, predicate, timeout: float) -> bool:
        """Block until ``predicate(feed)`` holds or ``timeout`` passes."""
        deadline = time.monotonic() + timeout
        with self._cv:
            while True:
                if predicate(self):
                    return True
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._cv.wait(min(left, 0.5))

    def wait_for_text(self, regex: re.Pattern[str], timeout: float) -> str | None:
        hit: list[str] = []

        def predicate(_feed: ConsoleFeed) -> bool:
            if regex.search(self.last_line):
                hit.append(self.last_line)
                return True
            return False

        self.wait_until(predicate, timeout)
        return hit[0] if hit else None

    def wait_for_tick(self, timeout: float) -> bool:
        seen = len(self.ticks)
        return self.wait_until(lambda f: len(f.ticks) > seen, timeout)

    # -- verdicts -------------------------------------------------------
    def drop_runs(self) -> list[int]:
        """Lengths of consecutive runs of zero-drop ticks, in order."""
        runs: list[int] = []
        run = 0
        for tick in self.ticks:
            if tick.dropped == 0:
                run += 1
            elif run:
                runs.append(run)
                run = 0
        if run:
            runs.append(run)
        return runs

    def drops_status(self) -> dict:
        need = self.consecutive_required
        runs = self.drop_runs()

        # Walk the ticks again to locate each run's start index.
        starts: list[tuple[int, int]] = []
        run_start = None
        for tick in self.ticks:
            if tick.dropped == 0:
                if run_start is None:
                    run_start = tick.index
            elif run_start is not None:
                starts.append((run_start, tick.index - run_start))
                run_start = None
        if run_start is not None:
            starts.append((run_start, len(self.ticks) - run_start))

        qualifying = [s for s in starts if s[1] >= need]
        converged_at = qualifying[0][0] if qualifying else None
        final_run = 0
        for start, length in starts:
            if start + length - 1 == len(self.ticks) - 1:
                final_run = length
        if not self.ticks:
            status, reason = "fail", "no ticks in the console"
        elif converged_at is None:
            status, reason = "fail", f"never {need} consecutive ticks at 0"
        elif final_run < need:
            status, reason = "fail", f"converged at tick {converged_at} then regressed"
        else:
            status, reason = "pass", None

        return {
            "status": status,
            "reason": reason,
            "require_dropped": 0,
            "require_consecutive": need,
            # The layer formats this meter with {:.0} over an f64 (host.rs), so
            # the value judged here is already rounded: "0" means "rounds to 0".
            "dropped_precision": "whole numbers, rounded by the layer's {:.0} format",
            "tick_count": len(self.ticks),
            "converged_at_tick": converged_at,
            "runs": runs,
            "final_run": final_run,
            "last_tick": self.ticks[-1].as_dict() if self.ticks else None,
            "ticks": [t.as_dict() for t in self.ticks],
        }

    def refusals_status(self) -> dict:
        items = list(self.refusals)
        hashes = sorted({i["hash"] for i in items if i["hash"]})
        return {
            "status": "pass" if not items else "fail",
            "count": len(items),
            "hashes": hashes,
            "items": items,
        }

    def folder_status(self, expect_folder: str | None, require_folder: bool = False) -> dict:
        """Whether a replacement folder was actually read.

        With ``require_folder`` the absence of a folder is a failure: a shader
        test that ran with no shaders loaded has proved nothing about shaders,
        and printing PASS for it is what this assertion exists to stop.
        """
        if expect_folder is None:
            if require_folder:
                return {
                    "status": "fail",
                    "reason": "no replacement folder was named and this check requires one: "
                    "nothing was loaded, so nothing about the shaders was tested",
                    "reads": [],
                    "required": True,
                }
            return {
                "status": "skip",
                "reason": "no replacement folder requested",
                "reads": [],
                "required": False,
            }
        if not self.folder_reads:
            return {
                "status": "fail",
                "reason": "no 'shader replacements: folder read' line: the folder was never read",
                "reads": [],
            }
        last = self.folder_reads[-1]
        usable = last.get("usable")
        refused = last.get("refused")
        status, reason = "pass", None
        if usable is None:
            status, reason = "fail", (
                "the folder-read line did not report usable=, so how many shaders loaded is unknown"
            )
        elif usable == 0:
            status, reason = "fail", "the folder was read and held no usable replacement"
        if refused:
            status = "fail"
            reason = f"{refused} file(s) refused while reading the folder"
        return {"status": status, "reason": reason, "reads": self.folder_reads, "usable": usable}

    def signals_status(self) -> dict:
        fatal = [k for k in ("panic", "device_lost") if k in self.signals]
        return {
            "status": "fail" if fatal else "pass",
            "fatal": fatal,
            "all": self.signals,
            "notes": {
                k: v for k, v in self.signals.items() if k not in ("panic", "device_lost")
            },
        }

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "lines": self.lines,
                "first_line_at": round(self.first_at, 3) if self.first_at is not None else None,
                "last_line_at": round(self.last_at, 3) if self.last_at is not None else None,
                "line_span_s": (
                    round(self.last_at - self.first_at, 3)
                    if self.first_at is not None and self.last_at is not None
                    else None
                ),
                "ticks": [t.as_dict() for t in self.ticks],
                "refusals": list(self.refusals),
                "folder_reads": list(self.folder_reads),
                "signals": self.signals,
            }


def captures_status(
    captures: list[dict] | None, minimum: int = 0, stage: str = "w-hold"
) -> dict:
    """Whether the visual check actually happened: ``minimum`` usable frames.

    A frame counts only when it was written (``ok``), is not flat/black, and is
    not blank (a window that had not painted yet), so a run whose captures all
    came out black or empty is not evidence of anything.  With
    ``minimum`` at 0 the count is recorded and not required, which is the
    console-only path.
    """
    items = [c for c in (captures or []) if c.get("stage") == stage]
    usable = [c for c in items if c.get("ok") and not c.get("flat") and not c.get("blank")]
    flat = [c for c in items if c.get("ok") and c.get("flat")]
    blank = [c for c in items if c.get("ok") and c.get("blank")]
    failed = [c for c in items if not c.get("ok")]
    status, reason = "pass", None
    if minimum > 0:
        if not items:
            status, reason = "fail", f"no {stage} screenshot was captured"
        elif len(usable) < minimum:
            detail = []
            if flat:
                detail.append(f"{len(flat)} flat/black")
            if blank:
                detail.append(f"{len(blank)} blank")
            if failed:
                detail.append(f"{len(failed)} failed")
            extra = f" ({', '.join(detail)})" if detail else ""
            status, reason = "fail", (
                f"{len(usable)} usable {stage} screenshot(s), {minimum} required{extra}"
            )
    elif not items:
        status, reason = "skip", "screenshots were not required for this run"
    return {
        "status": status,
        "reason": reason,
        "stage": stage,
        "required": minimum,
        "captured": len(items),
        "usable": len(usable),
        "flat": len(flat),
        "blank": len(blank),
        "failed": len(failed),
    }


def judge(
    feed: ConsoleFeed,
    expect_folder: str | None = None,
    *,
    require_folder: bool = False,
    captures: list[dict] | None = None,
    min_captures: int = 0,
    over_budget: str | None = None,
) -> dict:
    """The assertions plus a single verdict.

    ``over_budget`` is the watchdog's reason when the run ran out of time; a
    run that did not finish cannot be a pass, whatever the console showed.
    """
    drops = feed.drops_status()
    refusals = feed.refusals_status()
    folder = feed.folder_status(expect_folder, require_folder=require_folder)
    signals = feed.signals_status()
    shots = captures_status(captures, minimum=min_captures)
    budget = {"status": "fail" if over_budget else "pass", "reason": over_budget}
    checks = [drops, refusals, folder, signals, shots, budget]
    failed = [c for c in checks if c["status"] == "fail"]
    return {
        "verdict": "pass" if not failed else "fail",
        "assertions": {
            "drops": drops,
            "refusals": refusals,
            "folder": folder,
            "signals": signals,
            "captures": shots,
            "budget": budget,
        },
    }
