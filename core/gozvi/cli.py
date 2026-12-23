# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Command line surface for GozVI.

    gozvi detect                 find the installed runners and the game, with versions and mod counts
    gozvi status                 summarise what the last run actually did, from its logs
    gozvi profile save|list|show
    gozvi profile apply NAME     print the exact plan; --commit backs up then applies
    gozvi launch --runner vodka  run a runner with a profile's LARP_* environment
    gozvi convert --from lmb.toml --to gozvi.toml
    gozvi schema                 the GozVI key namespace and how it maps
    gozvi doctor                 proof of delivery: did each feature do anything at all?
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import PROFILE_SCHEMA, __version__, convert, detect, launch, logs, paths, profile, schema

EXAMPLES = """\
examples:
  gozvi detect --json
  gozvi status
  gozvi profile save qualified --runner vodka --set display.frame_rate=120 \\
      --set upscaling.frame_generation=4x --set streaming.frame_pacing=on
  gozvi profile apply qualified            # dry run: prints the exact edits
  gozvi profile apply qualified --commit   # writes backups, then applies
  gozvi launch --runner vodka --profile qualified
  gozvi convert --from lmb.toml --to gozvi.toml --input lmb.toml --output mine.toml
  gozvi doctor                # verdict per feature, read from the logs already on disk
  gozvi doctor --card         # the same verdicts as a shareable PNG
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gozvi",
        description=("GozVI: one profile for the compatibility layers it merges. "
                     "Reads installs and logs, writes only "
                     "config files it has just backed up."),
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"gozvi {__version__} (profile schema {PROFILE_SCHEMA})")
    sub = parser.add_subparsers(dest="command", metavar="command")

    def add_roots(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--vodka-root", metavar="DIR", help="override the upstream layer's folder (default: %%LOCALAPPDATA%%\\vodka)")
        sp.add_argument("--lmb-root", metavar="DIR", help="override the base project's folder (default: %%LOCALAPPDATA%%\\larp)")
        sp.add_argument("--game-root", metavar="DIR", help="override the game folder (default: scanned under <drive>:\\Games, or GOZVI_GAME_ROOT)")

    p_detect = sub.add_parser(
        "detect", help="find the runner installs and the game",
        description=("Report each runner's folder, version (from .al-release.txt, CHANGELOG.md or "
                     "bin/BUILD.txt), mod count, settings file and the game executable. Read-only."),
        epilog="example:\n  gozvi detect --json",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_detect.add_argument("--json", action="store_true", help="machine-readable output")
    add_roots(p_detect)
    p_detect.set_defaults(func=cmd_detect)

    p_status = sub.add_parser(
        "status", help="summarise the last run from the launchers' own logs",
        description=("Parse RTXMFG-*.log, ReShade.log, vram-observed.json and crashes.log from the "
                     "last run. Says plainly when there is nothing to read."),
        epilog="example:\n  gozvi status --json",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_status.add_argument("--json", action="store_true", help="machine-readable output")
    add_roots(p_status)
    p_status.set_defaults(func=cmd_status)

    p_profile = sub.add_parser("profile", help="manage GozVI profiles",
                              description="A profile is one TOML file in %LOCALAPPDATA%\\GozVI\\profiles.")
    p_profile_sub = p_profile.add_subparsers(dest="profile_command", metavar="action")

    p_save = p_profile_sub.add_parser(
        "save", help="write a profile",
        description=("Create or replace a profile. Values are given as group.key=value; "
                     "`gozvi schema` lists the namespace."),
        epilog=("examples:\n"
                "  gozvi profile save qualified --runner vodka --set display.frame_rate=120\n"
                "  gozvi profile save imported --from lmb.toml"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_save.add_argument("name", help="profile name (used as the file name)")
    p_save.add_argument("--runner", choices=profile.RUNNERS, help="runner this profile targets (default: vodka)")
    p_save.add_argument("--description", help="one line describing the profile")
    p_save.add_argument("--game-dir", help="game folder to record in the profile")
    p_save.add_argument("--from", dest="source", metavar="FILE",
                        help="base the profile on an existing gozvi.toml or lmb.toml")
    p_save.add_argument("--set", dest="assignments", action="append", default=[], metavar="KEY=VALUE",
                        help="set one option, e.g. --set graphics.color_filter=50")
    p_save.add_argument("--force", action="store_true", help="overwrite an existing profile")
    p_save.set_defaults(func=cmd_profile_save)

    p_list = p_profile_sub.add_parser("list", help="list profiles")
    p_list.add_argument("--json", action="store_true", help="machine-readable output")
    p_list.set_defaults(func=cmd_profile_list)

    p_show = p_profile_sub.add_parser("show", help="print one profile as normalised TOML")
    p_show.add_argument("name", help="profile name or path to a .toml file")
    p_show.set_defaults(func=cmd_profile_show)

    p_apply = p_profile_sub.add_parser(
        "apply", help="compute the edits a profile implies (dry run unless --commit)",
        description=("Prints the exact environment variables and file edits that would be made, "
                     "and writes nothing. --commit first copies every target file into "
                     "%LOCALAPPDATA%\\GozVI\\backups\\<timestamp>\\ and refuses to touch "
                     "anything if a backup cannot be written."),
        epilog=("examples:\n"
                "  gozvi profile apply qualified\n"
                "  gozvi profile apply qualified --commit"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_apply.add_argument("name", help="profile name or path to a .toml file")
    p_apply.add_argument("--runner", choices=profile.RUNNERS, help="override the profile's runner")
    p_apply.add_argument("--commit", action="store_true", help="back up, then write the edits")
    p_apply.add_argument("--dry-run", action="store_true", help="explicit no-op (dry run is the default)")
    p_apply.add_argument("--backup-dir", metavar="DIR", help="where to put backups (default: %%LOCALAPPDATA%%\\GozVI\\backups)")
    p_apply.add_argument("--json", action="store_true", help="machine-readable plan")
    p_apply.add_argument("--vodka-root", metavar="DIR", help="override the upstream layer's folder")
    p_apply.add_argument("--lmb-root", metavar="DIR", help="override the base project's folder")
    p_apply.set_defaults(func=cmd_profile_apply)

    p_launch = sub.add_parser(
        "launch", help="start a runner with a profile's environment",
        description=("Start the chosen runner's launcher with the profile's LARP_* variables, from "
                     "the install folder, and track the child process to its exit code."),
        epilog=("examples:\n"
                "  gozvi launch --runner vodka --profile qualified --dry-run\n"
                "  gozvi launch --runner vodka --profile qualified\n"
                "  gozvi launch --runner lmb --profile qualified -- --play"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_launch.add_argument("--runner", required=True, choices=("vodka", "lmb"), help="which runner to start")
    p_launch.add_argument("--profile", help="profile whose environment to apply")
    p_launch.add_argument("--exe", metavar="PATH", help="override the launcher executable (portable builds, testing)")
    p_launch.add_argument("--env-file", metavar="FILE", help="extra KEY=VALUE lines to merge into the environment")
    p_launch.add_argument("--lmb-profile", metavar="NAME", help="pass --profile NAME to larp-launcher.exe")
    p_launch.add_argument("--log", metavar="FILE", help="capture the child's output to this file")
    p_launch.add_argument("--detach", action="store_true", help="start and return without waiting")
    p_launch.add_argument("--dry-run", action="store_true", help="print the plan without starting anything")
    p_launch.add_argument("--json", action="store_true", help="machine-readable result")
    p_launch.add_argument("--vodka-root", metavar="DIR", help="override the upstream layer's folder")
    p_launch.add_argument("--lmb-root", metavar="DIR", help="override the base project's folder")
    p_launch.add_argument("child_args", nargs="*", help="arguments after -- are passed to the runner")
    p_launch.set_defaults(func=cmd_launch)

    p_convert = sub.add_parser(
        "convert", help="convert between lmb.toml and gozvi.toml",
        description=("Name-based, lossless conversion. Keys with no GozVI equivalent are kept "
                     "in [extras] and reported, so a round trip does not drop settings."),
        epilog=("examples:\n"
                "  gozvi convert --from lmb.toml --to gozvi.toml --input lmb.toml --output mine.toml\n"
                "  gozvi convert --from gozvi --to lmb --input mine.toml   # to stdout"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_convert.add_argument("--from", dest="source", required=True, metavar="FORMAT", help="lmb.toml or gozvi.toml")
    p_convert.add_argument("--to", dest="target", required=True, metavar="FORMAT", help="lmb.toml or gozvi.toml")
    p_convert.add_argument("--input", metavar="FILE", help="input file (default: the file named by --from if it exists, else stdin)")
    p_convert.add_argument("--output", metavar="FILE", help="output file (default: the file named by --to, else stdout)")
    p_convert.add_argument("--name", default="imported", help="profile name to embed (default: imported)")
    p_convert.set_defaults(func=cmd_convert)

    p_doctor = sub.add_parser(
        "doctor", help="proof of delivery: did each feature actually do anything?",
        description=("Read the logs and status files the layer already wrote and answer, per "
                     "feature, whether it delivered, was refused, or is a toggle that does "
                     "nothing. Read-only: nothing is launched and no install is written. "
                     "A feature that cannot be verified is reported as unverified, never as "
                     "working. Exit 0 when everything checked delivered, 1 when a setting is "
                     "lying, 2 when there is nothing to read."),
        epilog=("example:\n  gozvi doctor\n  gozvi doctor --json\n  gozvi doctor --card"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    add_roots(p_doctor)
    p_doctor.add_argument("--json", action="store_true", help="machine-readable report on stdout")
    p_doctor.add_argument("--card", nargs="?", const="", metavar="PATH",
                          help="write the shareable PNG (default: %%LOCALAPPDATA%%\\GozVI\\doctor)")
    p_doctor.add_argument("--no-card", action="store_true", help="skip the PNG")
    p_doctor.add_argument("--scale", type=int, default=2, help="card pixels per logical pixel (default 2)")
    p_doctor.add_argument("--only", help="comma-separated feature keys to report")
    p_doctor.set_defaults(func=cmd_doctor)

    p_schema = sub.add_parser(
        "schema", help="print the GozVI key namespace",
        description="Every option with its group, the LARP_* env var, the settings.ini key and the base project's key.",
        epilog="example:\n  gozvi schema --json",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p_schema.add_argument("--json", action="store_true", help="machine-readable output")
    p_schema.set_defaults(func=cmd_schema)

    return parser


# -- commands -------------------------------------------------------------

def _doctor_main():
    """The doctor lives in ../doctor; import it on first use so the rest of the CLI is
    unaffected when that folder is not installed."""
    root = Path(__file__).resolve().parents[2] / "doctor"
    if root.is_dir() and str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        from gozvi_doctor.cli import main as doctor_main
    except ImportError:
        return None
    return doctor_main


def cmd_doctor(args: argparse.Namespace) -> int:
    doctor_main = _doctor_main()
    if doctor_main is None:
        print("error: the doctor package is not installed (expected at ../doctor)", file=sys.stderr)
        return 2
    argv: list[str] = []
    if args.vodka_root:
        argv += ["--vodka", args.vodka_root]
    if args.lmb_root:
        argv += ["--larp", args.lmb_root]
    if args.game_root:
        argv += ["--game", args.game_root]
    if args.json:
        argv.append("--json")
    if args.no_card:
        argv.append("--no-card")
    elif args.card is not None:
        argv += ["--card", args.card]
    if args.scale:
        argv += ["--scale", str(args.scale)]
    if args.only:
        argv += ["--only", args.only]
    return doctor_main(argv)


def cmd_detect(args: argparse.Namespace) -> int:
    report = detect.detect_all(_path(args.vodka_root), _path(args.lmb_root), _path(args.game_root))
    print(detect.render_json(report) if args.json else detect.render_human(report))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    vodka = detect.detect_vodka(_path(args.vodka_root))
    lmb = detect.detect_lmb(_path(args.lmb_root))
    report = logs.collect(vodka, lmb)
    print(logs.render_json(report) if args.json else logs.render_human(report))
    return 0


def cmd_profile_save(args: argparse.Namespace) -> int:
    target = profile.profile_path(args.name)
    if target.exists() and not args.force:
        raise profile.ProfileError(f"{target} already exists; pass --force to replace it")

    document: dict = {"schema": PROFILE_SCHEMA, "name": args.name}
    if args.source:
        source = paths.as_path(args.source)
        if not source.is_file():
            raise profile.ProfileError(f"--from {source} does not exist")
        text = source.read_text(encoding="utf-8")
        parsed = None
        try:
            parsed = profile.from_document(convert.tomlio.loads(text), path=source)
        except Exception:
            parsed = None
        if parsed is not None and parsed.option_count():
            document = profile.to_document(parsed)
            document["name"] = args.name
        else:
            converted, warnings = convert.convert_text(text, "lmb", "gozvi", args.name)
            document = convert.tomlio.loads(converted)
            document["name"] = args.name
            for warning in warnings:
                print(f"note: {warning}", file=sys.stderr)

    if args.runner:
        document["runner"] = args.runner
    if args.description:
        document["description"] = args.description
    if args.game_dir:
        document["game_dir"] = args.game_dir

    for assignment in args.assignments:
        if "=" not in assignment:
            raise profile.ProfileError(f"--set {assignment!r} needs KEY=VALUE")
        key, _, value = assignment.partition("=")
        key = key.strip()
        group_hint = None
        if "." in key:
            group_hint, _, key = key.partition(".")
        option = schema.BY_KEY.get(key)
        if option is None:
            raise profile.ProfileError(f"unknown GozVI key {key!r}; run `gozvi schema`")
        if group_hint and group_hint != option.group:
            raise profile.ProfileError(
                f"{key!r} belongs to [{option.group}], not [{group_hint}]")
        try:
            document.setdefault(option.group, {})[key] = schema.normalize(option, value.strip())
        except ValueError as exc:
            raise profile.ProfileError(str(exc)) from None

    parsed_profile = profile.from_document(document, name=args.name)
    parsed_profile.meta.setdefault("runner", args.runner or "vodka")
    path = profile.save(parsed_profile)
    print(f'saved profile "{parsed_profile.name}" ({parsed_profile.option_count()} options, '
          f'{len(parsed_profile.env)} passthrough env)')
    print(f"  {path}")
    return 0


def cmd_profile_list(args: argparse.Namespace) -> int:
    entries = profile.listing()
    if args.json:
        print(json.dumps(entries, indent=2))
        return 0
    if not entries:
        print(f"no profiles yet in {paths.profiles_dir()}")
        print("create one: gozvi profile save qualified --set display.frame_rate=120")
        return 0
    print(f"profiles in {paths.profiles_dir()}")
    for entry in entries:
        if entry.get("error"):
            print(f"  {entry['name']:<24} INVALID  {entry['error']}")
        else:
            print(f"  {entry['name']:<24} runner={entry['runner']:<6} options={entry['options']:<3} "
                  f"env={entry['env']:<3} {entry['modified']}")
    return 0


def cmd_profile_show(args: argparse.Namespace) -> int:
    loaded = profile.load(args.name)
    sys.stdout.write(convert.tomlio.dumps(profile.to_document(loaded)))
    return 0


def cmd_profile_apply(args: argparse.Namespace) -> int:
    loaded = profile.load(args.name)
    vodka = detect.detect_vodka(_path(args.vodka_root))
    lmb = detect.detect_lmb(_path(args.lmb_root))
    plan = profile.plan(loaded, vodka, lmb, args.runner)
    if args.commit:
        profile.commit(plan, _path(args.backup_dir))
    if args.json:
        print(json.dumps({
            "profile": plan.profile.name,
            "runner": plan.runner,
            "env": plan.env,
            "targets": plan.targets,
            "edits": [
                {"path": str(e.path), "section": e.section, "key": e.key,
                 "old": e.old, "new": e.new, "existed": e.existed, "runner": e.runner}
                for e in plan.edits
            ],
            "notes": plan.notes,
            "committed": bool(plan.written),
            "written": plan.written,
        }, indent=2))
    else:
        print(plan.render())
    return 0


def cmd_launch(args: argparse.Namespace) -> int:
    loaded = profile.load(args.profile) if args.profile else None
    client = "vodka" if args.runner == "vodka" else "lmb"
    install = (detect.detect_vodka(_path(args.vodka_root)) if client == "vodka"
               else detect.detect_lmb(_path(args.lmb_root)))
    spec = launch.prepare(client, install, loaded, exe=_path(args.exe),
                          extra_args=args.child_args or None, lmb_profile=args.lmb_profile,
                          env_file=_path(args.env_file))
    if args.dry_run:
        print(spec.render())
        print("\nNothing was started. Re-run without --dry-run to launch.")
        return 0
    print(spec.render())
    print("")
    result = launch.run(spec, detach=args.detach, log_path=_path(args.log))
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(launch.render_result(result))
    return 0 if result.returncode in (0, -1) else result.returncode


def cmd_convert(args: argparse.Namespace) -> int:
    source_fmt = convert.normalize_format(args.source)
    target_fmt = convert.normalize_format(args.target)
    if args.input:
        input_path = paths.as_path(args.input)
        text = input_path.read_text(encoding="utf-8")
    else:
        candidate = paths.as_path(args.source)
        if candidate.is_file():
            text, input_path = candidate.read_text(encoding="utf-8"), candidate
        else:
            input_path = None
            text = sys.stdin.read()
    if not text.strip():
        raise profile.ProfileError("input is empty")

    output, warnings = convert.convert_text(text, source_fmt, target_fmt, args.name)
    for warning in warnings:
        print(f"note: {warning}", file=sys.stderr)

    if args.output:
        destination = paths.as_path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(output, encoding="utf-8")
        print(f"wrote {destination} ({source_fmt} -> {target_fmt}, {len(warnings)} note(s))")
    else:
        sys.stdout.write(output)
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    table = schema.describe_table()
    if args.json:
        print(json.dumps(table, indent=2))
        return 0
    width = max(len(row["key"]) for row in table)
    group = None
    for row in table:
        if row["group"] != group:
            group = row["group"]
            print(f"\n[{group}]")
        target = row["env"] or "-"
        ini = row["ini"] or "-"
        print(f"  {row['key']:<{width}}  {row['kind']:<8} {target:<28} {ini}")
    print("\nvalues:")
    for row in table:
        if row["values"]:
            shown = ", ".join(str(v) for v in row["values"][:10])
            more = "" if len(row["values"]) <= 10 else ", ..."
            print(f"  {row['key']}: {shown}{more}")
    return 0


def _path(value: str | None) -> Path | None:
    return paths.as_path(value) if value else None


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        if args.command == "profile":
            parser.parse_args(["profile", "--help"])
        parser.print_help()
        return 1
    try:
        return args.func(args)
    except profile.ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3 if "backup failed" in str(exc) else 2
    except launch.LaunchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
