# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""Start the runner, stream its console to a log file, stop it again.

The layer logs to stderr, so stderr is merged into the captured pipe and every
line is written to the run's log as it arrives.  ``LARP_LOG_FILE`` is pointed
at a second file inside the same run folder: if the pipe is ever lost mid-run,
that mirror still holds the tail.
"""

from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RunnerSpec:
    cmd: list[str]
    cwd: Path
    env: dict[str, str]
    log_path: Path
    mirror_path: Path | None = None
    echo: str = "interesting"  # none | interesting | all


@dataclass
class Runner:
    spec: RunnerSpec
    feed: object
    proc: subprocess.Popen | None = None
    started_at: float = 0.0
    exited_at: float | None = None
    _reader: threading.Thread | None = None
    _reader_done: threading.Event = field(default_factory=threading.Event)
    _echoed: int = 0

    @property
    def command_line(self) -> str:
        return subprocess.list2cmdline(self.spec.cmd)

    def start(self) -> None:
        self.spec.log_path.parent.mkdir(parents=True, exist_ok=True)
        creation = 0
        if os.name == "nt":
            creation = subprocess.CREATE_NEW_PROCESS_GROUP
        self.proc = subprocess.Popen(
            self.spec.cmd,
            cwd=str(self.spec.cwd),
            env=self.spec.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            creationflags=creation,
        )
        self.started_at = time.time()
        self._reader = threading.Thread(target=self._pump, name="console-reader", daemon=True)
        self._reader.start()

    def _interesting(self, text: str) -> bool:
        if self.spec.echo == "all":
            return True
        if self.spec.echo == "none":
            return False
        lowered = text.lower()
        return any(
            marker in lowered
            for marker in (
                "dropped per frame",
                "refused",
                "folder read",
                "warn",
                "error",
                "panic",
                "falling back",
            )
        )

    def _pump(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        with open(self.spec.log_path, "wb") as log:
            while True:
                chunk = self.proc.stdout.readline()
                if not chunk:
                    break
                log.write(chunk)
                log.flush()
                text = chunk.decode("utf-8", "replace")
                try:
                    self.feed.feed(text)
                except Exception:  # noqa: BLE001 - a parser fault must not stop capture
                    pass
                if self._interesting(text):
                    self._echoed += 1
                    print(f"  | {text.rstrip()}", flush=True)
        self._reader_done.set()

    # -- state ----------------------------------------------------------
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def returncode(self) -> int | None:
        return None if self.proc is None else self.proc.poll()

    def wait_exit(self, timeout: float) -> int | None:
        deadline = time.monotonic() + timeout
        while self.proc is not None and self.proc.poll() is None:
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.1)
        return None if self.proc is None else self.proc.returncode

    def join_reader(self, timeout: float = 2.0) -> None:
        if self._reader is not None:
            self._reader.join(timeout)

    def stop(self, grace: float = 10.0) -> dict:
        """Close the runner and the title it started, the tree at once."""
        if self.proc is None:
            return {"stopped": False, "reason": "never started"}
        if self.proc.poll() is not None:
            return {"stopped": False, "reason": f"already exited ({self.proc.returncode})"}
        pid = self.proc.pid
        detail = {"stopped": True, "pid": pid}
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    timeout=grace,
                    check=False,
                )
                detail["method"] = "taskkill /T /F"
            except Exception as exc:  # noqa: BLE001
                detail["method"] = f"terminate ({type(exc).__name__})"
                self.proc.terminate()
        else:  # pragma: no cover - this rig targets Windows
            self.proc.terminate()
        try:
            self.proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.exited_at = time.time()
        return detail

    def drain(self, seconds: float = 1.0) -> None:
        """Let the last lines land before the report is written."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not self._reader_done.is_set():
            time.sleep(0.05)
