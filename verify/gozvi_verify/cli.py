# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""gozvi verify - command line.

    python -m gozvi_verify run       launch the runner, assert, screenshot, report
    python -m gozvi_verify parse     judge a console log already on disk
    python -m gozvi_verify probe     find the game window and take one shot
    python -m gozvi_verify doctor    check this machine's side of the rig
    python -m gozvi_verify selftest  judge the bundled fixtures
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import time
from pathlib import Path

from . import SCHEMA, __version__, logparse, plan as planmod, report as reportmod, screen

HERE = Path(__file__).resolve().parent.parent
DEFAULT_RUNNER = (
    HERE.parent
    / "LMB"
    / "Build-0.8.1"
    / "LarpMoreBetter-0.8.1"
    / "bin"
    / "larp.exe"
)
DEFAULT_GAME_EXE = None
OUT_ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "GozVI" / "verify" / "runs"


def _split_command(text: str) -> list[str]:
    """Split a command line, keeping Windows paths with spaces whole.

    --runner takes an executable or a command line, and a Windows profile path
    such as %USERPROFILE%\\My Docs\\... has spaces in it, so an argument that names
    a file on disk is that one path rather than a command line.
    """
    if Path(text).is_file():
        return [text]
    parts = shlex.split(text, posix=False)
    return [
        p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts
    ]


def _expand(text: str | None, default: Path | None = None) -> str | None:
    value = text if text else (str(default) if default else None)
    if value is None:
        return None
    return str(Path(os.path.expandvars(os.path.expanduser(value))))


def _run_dir(root: Path, label: str) -> Path:
    return Path(root) / f"{time.strftime('%Y%m%d-%H%M%S')}_{label}"


def cmd_run(args: argparse.Namespace) -> int:
    runner = _expand(args.runner, DEFAULT_RUNNER if DEFAULT_RUNNER.exists() else None)
    if not runner:
        print("no runner: pass --runner <larp.exe>", file=sys.stderr)
        return 2
    runner_cmd = _split_command(runner)
    exe = Path(runner_cmd[0])
    if not exe.exists():
        print(f"runner not found: {runner if len(runner_cmd) > 1 else exe}", file=sys.stderr)
        return 2

    game_exe = _expand(args.game_exe, DEFAULT_GAME_EXE)
    if not game_exe:
        print("no title executable: pass --game-exe <exe>", file=sys.stderr)
        return 2
    if not Path(game_exe).exists():
        print(f"title executable not found: {game_exe}", file=sys.stderr)
        return 2

    replace = _expand(args.replace) if args.replace else None
    if replace and not Path(replace).is_dir():
        print(f"replacement folder not found: {replace}", file=sys.stderr)
        return 2
    if args.require_replace and not replace:
        print(
            "no replacement folder: this check requires one (--replace <folder>), because a "
            "shader test that loads no shaders proves nothing about the shaders.",
            file=sys.stderr,
        )
        return 2

    out_dir = _run_dir(Path(args.out or OUT_ROOT).resolve(), args.label)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.plan_file:
        plan = planmod.load(args.plan_file)
    else:
        plan = planmod.validate(json.loads(json.dumps(planmod.DEFAULT_PLAN)))

    if args.ready:
        kind, _, value = args.ready.partition(":")
        if kind == "enter":
            prepend = [{"type": "wait_enter", "stage": "ready", "prompt": value or "load a save, then press Enter"}]
        elif kind == "marker":
            if not value:
                print("--ready marker:<regex> needs a regex", file=sys.stderr)
                return 2
            prepend = [{"type": "wait_marker", "stage": "ready", "regex": value, "timeout": 300}]
        elif kind == "ticks":
            prepend = [{"type": "wait_ticks", "stage": "ready", "timeout": 300}]
        else:
            print(f"unknown --ready {args.ready!r}: enter, marker:<re> or ticks", file=sys.stderr)
            return 2
        plan["stages"] = prepend + plan["stages"]

    cmd = runner_cmd + ["run", game_exe, "--console", args.console, "--execute", "--"]
    if args.title_args:
        cmd += _split_command(args.title_args)

    env = os.environ.copy()
    env["LARP_LOG"] = args.log_filter
    env["LARP_LOG_FILE"] = str(out_dir / "runner-mirror.log")
    if replace:
        env["LARP_SHADER_REPLACE"] = replace
    for item in args.env or []:
        key, _, value = item.partition("=")
        if not key:
            print(f"--env needs KEY=VALUE, got {item!r}", file=sys.stderr)
            return 2
        env[key.strip()] = value

    from .session import Config, Session

    cfg = Config(
        runner_cmd=cmd,
        runner_cwd=Path(args.cwd) if args.cwd else exe.parent,
        env=env,
        out_dir=out_dir,
        plan=plan,
        label=args.label,
        replace_dir=replace,
        game_exe=game_exe,
        capture=not args.no_capture,
        window_exe=args.window_exe,
        window_title=args.window_title,
        consecutive=args.consecutive,
        max_seconds=args.max_seconds,
        kill_on_finish=not args.leave_running,
        echo=args.echo,
        require_replace=args.require_replace,
        min_captures=args.min_captures,
    )

    print(f"gozvi verify {__version__} -> {out_dir}")
    print(f"runner: {exe}")
    print(f"title:  {game_exe}")
    print(f"replace folder: {replace or '(runner default)'}")
    print("")
    report, code = Session(cfg).run()
    del report
    return code


def cmd_parse(args: argparse.Namespace) -> int:
    log = Path(args.log)
    if not log.is_file():
        print(f"no such log: {log}", file=sys.stderr)
        return 2
    feed = logparse.ConsoleFeed(consecutive_required=args.consecutive)
    with log.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            feed.feed(line)
    expected = args.replace or (feed.folder_reads[-1]["folder"] if feed.folder_reads else None)
    judgement = logparse.judge(feed, expect_folder=expected, require_folder=args.require_replace)
    report = reportmod.build(
        label=args.label or log.stem,
        inputs={
            "replace_dir": expected,
            "game_exe": None,
            "console_model": None,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(log.stat().st_mtime)),
        },
        judgement=judgement,
        console={"log": str(log), "lines": feed.lines},
        stages=[],
        captures=[],
        runner={"command_line": None, "source": "log file"},
        exit_reason="log-parsed",
        notes=[],
    )
    reportmod.print_summary(report)
    if args.out:
        json_path, md_path = reportmod.write(report, Path(args.out))
        print(f"\nreport: {json_path}\nsummary: {md_path}")
    return 0 if judgement["verdict"] == "pass" else 1


def cmd_probe(args: argparse.Namespace) -> int:
    windows = screen.visible_windows()
    if args.list:
        for window in sorted(windows, key=lambda w: -w.area)[:20]:
            print(f"{window.area:>12}  {window.width}x{window.height}  {window.exe}  {window.title!r}")
        return 0
    window = screen.find_window(
        exe=args.window_exe, title=args.window_title, min_area=320 * 200
    )
    if window is None:
        print("no window matched; --list shows what is visible", file=sys.stderr)
        return 1
    out_dir = Path(args.out or OUT_ROOT) / f"probe_{time.strftime('%Y%m%d-%H%M%S')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    result = screen.capture(window, out_dir / "probe.png", note="probe")
    result["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    (out_dir / "probe.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "window"}, indent=2))
    print(f"window: {window.exe} {window.width}x{window.height} {window.title!r}")
    return 0 if result.get("ok") else 1


def cmd_doctor(args: argparse.Namespace) -> int:
    ok = True
    print(f"gozvi verify {__version__} doctor")
    print(f"python {sys.version.split()[0]} ({sys.executable})")
    try:
        import PIL

        print(f"pillow {PIL.__version__} (screenshots)")
    except Exception as exc:  # noqa: BLE001
        print(f"pillow missing: {exc} -> --no-capture only")
        ok = False

    runner = Path(_expand(args.runner, DEFAULT_RUNNER) or "")
    if runner.is_file():
        print(f"runner: {runner} ({runner.stat().st_size/1e6:.1f} MB)")
    else:
        print(f"runner: MISSING at {runner}")
        ok = False

    game = Path(_expand(args.game_exe, DEFAULT_GAME_EXE) or "")
    if game.is_file():
        print(f"title:  {game} ({game.stat().st_size/1e6:.1f} MB)")
    else:
        print(f"title:  MISSING at {game}")
        ok = False

    if args.replace:
        folder = Path(_expand(args.replace) or "")
        if folder.is_dir():
            dxil = len(list(folder.glob("*.dxil")))
            views = len(list(folder.glob("*.views")))
            sidecars = len(list(folder.glob("*.interface"))) + len(list(folder.glob("*.cbvs")))
            print(f"replace folder: {folder} ({dxil} .dxil, {views} .views, {sidecars} sidecars)")
            if not dxil:
                print("  warning: no .dxil in the folder")
                ok = False
        else:
            print(f"replace folder: MISSING at {folder}")
            ok = False
    elif args.require_replace:
        print("replace folder: REQUIRED but not given, so nothing about the shaders would be tested")
        ok = False
    else:
        print("replace folder: (none given; the runner's default is used)")

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    probe = OUT_ROOT / ".write-probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        print(f"output root writable: {OUT_ROOT}")
    except OSError as exc:
        print(f"output root NOT writable: {OUT_ROOT} ({exc})")
        ok = False

    windows = screen.visible_windows()
    print(f"window enumeration: {len(windows)} visible windows")
    for window in sorted(windows, key=lambda w: -w.area)[:3]:
        print(f"  {window.width}x{window.height} {window.exe} {window.title!r}")

    print("")
    print("command this rig would run:")
    print(
        f'  "{runner}" run "{game}" --console series-s --execute --'
    )
    print("  env: LARP_LOG=info LARP_SHADER_REPLACE=<folder> LARP_LOG_FILE=<run>\\runner-mirror.log")
    return 0 if ok else 1


FIXTURES = HERE / "fixtures"


def cmd_selftest(args: argparse.Namespace) -> int:
    expected_file = FIXTURES / "expected.json"
    expectations = json.loads(expected_file.read_text(encoding="utf-8"))
    # The release threshold, read from the command line itself rather than
    # written here again: loosening the CLI default then turns a fixture red
    # instead of quietly moving the bar the fixtures are measured against.
    threshold = build_parser().parse_args(["run"]).consecutive
    failures = 0
    for item in expectations:
        path = FIXTURES / item["file"]
        feed = logparse.ConsoleFeed(consecutive_required=item.get("consecutive", threshold))
        for line in path.read_text(encoding="utf-8").splitlines():
            feed.feed(line)
        judgement = logparse.judge(
            feed,
            expect_folder=item.get("expect_folder"),
            require_folder=item.get("require_folder", False),
            captures=item.get("captures"),
            min_captures=item.get("min_captures", 0),
        )
        failing = [k for k, v in judgement["assertions"].items() if v["status"] == "fail"]
        problems = []
        if judgement["verdict"] != item["verdict"]:
            problems.append(f"verdict {judgement['verdict']} != {item['verdict']}")
        if item.get("fails") and sorted(failing) != sorted(item["fails"]):
            problems.append(f"failing {failing} != {item['fails']}")
        status = "ok  " if not problems else "FAIL"
        label = item.get("label") or item["file"]
        print(f"{status} {label:<40} verdict={judgement['verdict']:<4} failing={failing}")
        for problem in problems:
            print(f"     {problem}")
        failures += 1 if problems else 0
    print(f"\n{len(expectations) - failures}/{len(expectations)} fixtures judged as expected")
    print(f"release threshold in force: {threshold} consecutive zero ticks (from the CLI default)")
    return 0 if not failures else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gozvi verify", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version=f"gozvi verify {__version__} ({SCHEMA})")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="launch the runner, assert on its console, screenshot, report")
    run.add_argument("--plan-file", help="JSON plan; default is the manual check")
    run.add_argument("--runner", help="larp.exe or a command line; default GOZVI_RUNNER or the LMB build")
    run.add_argument("--game-exe", help="the title executable")
    run.add_argument("--replace", help="LARP_SHADER_REPLACE folder")
    run.add_argument(
        "--require-replace",
        action="store_true",
        help="fail (exit 2) when no --replace folder is given instead of testing nothing",
    )
    run.add_argument(
        "--min-captures",
        type=int,
        default=0,
        help="usable (non-flat) W-hold screenshots a PASS needs; 0 records them without requiring any",
    )
    run.add_argument("--out", help="runs root; default %%LOCALAPPDATA%%\\GozVI\\verify\\runs")
    run.add_argument("--label", default="run")
    run.add_argument("--console", default="series-s", choices=["series-s", "series-x"])
    run.add_argument("--ready", help="prepend a readiness stage: enter, ticks, marker:<regex>")
    run.add_argument("--env", action="append", metavar="K=V", help="extra environment for the runner")
    run.add_argument("--log-filter", default="info", help="LARP_LOG value (default info)")
    run.add_argument("--consecutive", type=int, default=2, help="zero ticks required (default 2)")
    run.add_argument("--max-seconds", type=float, default=900.0, help="run watchdog")
    run.add_argument("--window-exe", help="process image to capture (default: --game-exe name)")
    run.add_argument("--window-title", help="window title substring, instead of the exe")
    run.add_argument("--no-capture", action="store_true", help="console only, no screenshots")
    run.add_argument("--leave-running", action="store_true", help="do not stop the runner at the end")
    run.add_argument("--echo", default="interesting", choices=["none", "interesting", "all"])
    run.add_argument("--cwd", help="working directory for the runner (default: its folder)")
    run.add_argument("--title-args", help="arguments after the runner's own --")
    run.set_defaults(func=cmd_run)

    parse = sub.add_parser("parse", help="judge a console log already on disk")
    parse.add_argument("log")
    parse.add_argument("--replace", help="the replacement folder the run used")
    parse.add_argument("--out", help="write report.json/summary.md here")
    parse.add_argument("--label")
    parse.add_argument("--consecutive", type=int, default=2)
    parse.add_argument(
        "--require-replace",
        action="store_true",
        help="fail when the log names no replacement folder (the folder read proves nothing)",
    )
    parse.set_defaults(func=cmd_parse)

    probe = sub.add_parser("probe", help="find the game window and take one screenshot")
    probe.add_argument("--window-exe")
    probe.add_argument("--window-title")
    probe.add_argument("--out")
    probe.add_argument("--list", action="store_true", help="list visible windows and stop")
    probe.set_defaults(func=cmd_probe)

    doctor = sub.add_parser("doctor", help="check this machine's side of the rig")
    doctor.add_argument("--runner")
    doctor.add_argument("--game-exe")
    doctor.add_argument("--replace")
    doctor.add_argument(
        "--require-replace",
        action="store_true",
        help="fail when no replacement folder is given (the one-click check always asks for this)",
    )
    doctor.set_defaults(func=cmd_doctor)

    selftest = sub.add_parser("selftest", help="judge the bundled console fixtures")
    selftest.set_defaults(func=cmd_selftest)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)
