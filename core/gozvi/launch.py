# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""`gozvi launch`: start a runner with a profile's LARP_* environment, in the
right working directory, and track the child process to its exit code.

Nothing here modifies an install: it sets the environment for one process and
waits for it.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import paths, schema
from .detect import Install
from .profile import Plan, Profile


class LaunchError(Exception):
    pass


@dataclass
class LaunchSpec:
    runner: str
    exe: Path
    args: list[str]
    cwd: Path
    env: dict[str, str]
    profile: str | None = None
    notes: list[str] = field(default_factory=list)

    def render(self) -> str:
        lines = [f"GozVI launch plan - runner {self.runner}"]
        lines.append(f"  exe       {self.exe}")
        lines.append(f"  args      {self.args if self.args else '(none)'}")
        lines.append(f"  cwd       {self.cwd}")
        if self.profile:
            lines.append(f"  profile   {self.profile}")
        lines.append(f"  env       {len(self.env)} LARP_* override(s) on top of the current environment")
        for key in sorted(self.env):
            lines.append(f"    {key}={self.env[key]}")
        for note in self.notes:
            lines.append(f"  note      {note}")
        return "\n".join(lines)


def child_env(profile: Profile | None, base: dict[str, str] | None = None) -> dict[str, str]:
    """Only the variables GozVI sets; the caller merges them over os.environ."""
    env: dict[str, str] = dict(base or {})
    if profile:
        for option, value in profile.flat():
            if option.env:
                env[option.env] = schema.to_env_value(option, value)
        env.update(profile.env)
    return env


def find_launcher(runner: str, install: Install) -> Path | None:
    if install.launcher:
        return Path(install.launcher)
    return None


def prepare(runner: str, install: Install, profile: Profile | None = None,
            exe: Path | None = None, extra_args: list[str] | None = None,
            lmb_profile: str | None = None, env_file: Path | None = None) -> LaunchSpec:
    runner = runner.lower()
    if runner not in ("vodka", "lmb"):
        raise LaunchError(f"unknown runner {runner!r} (expected vodka or lmb)")
    root = Path(install.root)
    if not root.is_dir():
        raise LaunchError(f"{runner} install folder not found: {root}")

    notes: list[str] = []
    if exe:
        target = Path(exe)
        notes.append("launcher binary overridden on the command line")
    else:
        target = find_launcher(runner, install)
        if target is None:
            raise LaunchError(
                f"{runner} has no launcher executable in {root}; pass --exe or install the "
                f"launcher (upstream layer: vodka-launcher.exe, base project: larp-launcher.exe)")
        if not target.is_file():
            raise LaunchError(f"launcher not found at {target}")

    args: list[str] = []
    if runner == "lmb" and not exe:
        args = ["--play"]
        if lmb_profile:
            args += ["--profile", lmb_profile]
    elif runner == "vodka" and not exe:
        notes.append("vodka-launcher.exe takes no documented command line; it resumes its "
                     "saved settings (the profile's env vars drive this run)")
    if extra_args:
        args = extra_args if exe else args + list(extra_args)

    env = child_env(profile)
    if env_file:
        for line in Path(env_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip()

    return LaunchSpec(runner=runner, exe=target, args=args, cwd=root, env=env,
                      profile=profile.name if profile else None, notes=notes)


@dataclass
class LaunchResult:
    spec: LaunchSpec
    pid: int
    started: str
    exited: str
    seconds: float
    returncode: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "runner": self.spec.runner,
            "exe": str(self.spec.exe),
            "args": self.spec.args,
            "cwd": str(self.spec.cwd),
            "profile": self.spec.profile,
            "pid": self.pid,
            "started": self.started,
            "exited": self.exited,
            "seconds": round(self.seconds, 3),
            "returncode": self.returncode,
        }


def run(spec: LaunchSpec, detach: bool = False, log_path: Path | None = None) -> LaunchResult:
    """Start the child with the profile environment and track it."""
    started_at = datetime.now(timezone.utc)
    command = [str(spec.exe)] + spec.args
    stdout = stdout_handle = None
    try:
        if log_path:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            stdout_handle = log_path.open("w", encoding="utf-8", errors="replace")
            stdout = stdout_handle
        full_env = dict(os.environ)
        full_env.update(spec.env)
        proc = subprocess.Popen(
            command,
            cwd=str(spec.cwd),
            env=full_env,
            stdout=stdout,
            stderr=subprocess.STDOUT if stdout is not None else None,
        )
    except OSError as exc:
        raise LaunchError(f"could not start {spec.exe}: {exc}") from None

    record = _record_dir()
    if detach:
        result = LaunchResult(spec, proc.pid, started_at.isoformat(timespec="seconds"),
                              "", 0.0, -1)
    else:
        try:
            code = proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            code = proc.wait()
        finally:
            if stdout_handle:
                stdout_handle.close()
        result = LaunchResult(spec, proc.pid, started_at.isoformat(timespec="seconds"),
                              datetime.now(timezone.utc).isoformat(timespec="seconds"),
                              (datetime.now(timezone.utc) - started_at).total_seconds(), code)
    _append_record(record, result)
    return result


def _record_dir() -> Path:
    folder = paths.gozvi_home() / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "launches.jsonl"


def _append_record(path: Path, result: LaunchResult) -> None:
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")
    except OSError:
        pass


def render_result(result: LaunchResult) -> str:
    lines = [f"started   {result.spec.runner} pid {result.pid} at {result.started}"]
    lines.append(f"          {result.spec.exe} {' '.join(result.spec.args)}".rstrip())
    lines.append(f"          cwd {result.spec.cwd}")
    if result.seconds:
        lines.append(f"exited    code {result.returncode} after {result.seconds:.2f}s "
                     f"({result.exited})")
    else:
        lines.append("detached  not waited for; see the launches log for the record")
    return "\n".join(lines)


def plan_from(plan_obj: Plan, install: Install) -> LaunchSpec:
    """Turn an apply plan's environment into a launch spec (env only; apply's
    file edits are separate and only matter to the launcher's own UI)."""
    target = find_launcher(plan_obj.runner if plan_obj.runner != "both" else "vodka", install)
    if target is None:
        raise LaunchError("no launcher executable to run")
    args = ["--play"] if plan_obj.runner == "lmb" else []
    return LaunchSpec(plan_obj.runner, target, args, Path(install.root), plan_obj.env,
                      plan_obj.profile.name)
