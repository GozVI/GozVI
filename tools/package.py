#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI
"""GozVI packaging pipeline: two archives, one hash file, and a refusal to lie.

    python tools/package.py                        build dist/gozvi-<v>-standalone.zip and
                                                   dist/gozvi-<v>-build-only.zip + SHA256SUMS.txt
    python tools/package.py --clean                build from a throwaway copy of the tree
    python tools/package.py --verify [DIR]         re-hash every artefact and compare with SHA256SUMS.txt
    python tools/package.py --require-runtime      make a runtime artefact mandatory (the v0.2.0 gate)
    python tools/package.py --include-shader-pack  test hook: must fail, proving the pack assertion fires

Exit codes
    0  built and verified
    1  --verify found a missing file or a hash mismatch
    2  a runtime artefact is required and is missing, incomplete, or does not match its manifest
    3  an archive contained a shader pack or a vendor binary; the archive was deleted
    4  an archive carried a machine path, a user profile segment or a repack tag; or its documents
       named a path the archive does not carry, described machinery the archive does not carry,
       disagreed with its file list, or did not carry `LICENSE` and the four-line attribution.
       No archive was written.

What "honest" means here
    No GozVI runtime binary is conveyed in the current public release. This script therefore builds a developers' preview,
    writes a RUN.md whose first paragraph says exactly that, and prints a warning line naming what is
    absent. It does not stub a runtime, and it does not write an archive that looks complete. The day
    runtime/manifest.json exists, `--require-runtime` makes its absence a hard error, so v0.2.0 cannot
    ship by accident without it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

# Pinned so two builds of one tree produce byte-identical archives and therefore one hash.
RELEASE_DATE = (2026, 12, 23, 0, 0, 0)
FILE_MODE = 0o644

SHADER_SUFFIXES = (".dxil", ".hlsl", ".hlsli", ".cbvs", ".srvs", ".tuavs", ".tsrvs", ".views",
                   ".interface")

# Never scanned for local paths: they are not text, and a hit in one would be a false positive.
BINARY_SUFFIXES = {".zip", ".png", ".jpg", ".jpeg", ".ico", ".webp", ".gif", ".pdf", ".dll",
                   ".exe", ".ttf", ".otf", ".woff", ".woff2", ".dxil", ".pak", ".rpf", ".dds"}
SHADER_SLOT_ALLOWED = {"readme.md", ".gitkeep"}

VENDOR_BINARIES = {
    "d3d12core.dll", "nvngx_dlss.dll", "nvngx_dlssg.dll", "nvngx_dlssd.dll", "sl.common.dll",
    "sl.dlss.dll", "sl.dlss_g.dll", "sl.interposer.dll", "sl.pcl.dll", "sl.reflex.dll",
    "amd_fidelityfx_upscaler_dx12.dll", "amd_fidelityfx_framegeneration_dx12.dll",
    "amd_fidelityfx_loader_dx12.dll", "libxess.dll", "libxell.dll", "libxess_fg.dll",
    "msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "sdl3.dll",
}

SKIP_PARTS = {".git", "__pycache__", ".venv", "venv", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
SKIP_PREFIXES = ("dist", "shaders/out", "verify/runs", "runtime",
                 "verify/run-verification.json", "branding/brand-sheet.html")

STANDALONE_ROOT_FILES = ["VERSION", "README.md", "LICENSE", "DISCLAIMER.txt", "NOTICE",
                         "LICENSE-VODKA", "LICENSE-LMB", "LICENSE-LARP-FRONTIER"]
STANDALONE_DIRS = ["core", "verify", "spec", "launcher", "branding", "tools"]

# Shipped, not just recorded. The ruling of 16:18Z reversed the lean cut: an archive conveys NOTICE
# and each upstream project's own copy of the licence beside `LICENSE`, and the tree must still carry
# them before a cut can be staged. Losing one is refused, never quietly dropped.
ATTRIBUTION_FILES = ["NOTICE", "LICENSE-VODKA", "LICENSE-LMB", "LICENSE-LARP-FRONTIER"]
SHIPPED_LICENCE = "LICENSE"
GPL3_MARKERS = ("GNU GENERAL PUBLIC LICENSE", "Version 3")

# The attribution an archive must carry inline, because no NOTICE and no upstream licence copy
# travels with it. Each line names one project, its revision and its licence; losing a line would
# mean the archive no longer says what it derives from, so a cut is refused instead.
ATTRIBUTION_LINES = (
    "- GozVI — GPL-3.0-or-later, `Copyright (C) 2026 GozVI`.",
    "- VODKA by skuza, revision `b97d1a94` (GPL-3.0-or-later).",
    "- LarpMoreBetter, revision `82a3657` (GPL-3.0-or-later).",
    "- larp-frontier by CuddlyBlanket, revision `2d1a3881` (GPL-3.0-or-later).",
)
ATTRIBUTION_NOTE = ("- No affiliation with, endorsement by or sponsorship from Rockstar Games or "
                    "Take-Two Interactive; no game files, artwork or SDK redistributables are "
                    "included — you supply your own copy of the title.")


# ------------------------------------------------------------------ helpers

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def human(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    for unit in ("KB", "MB", "GB"):
        size /= 1024.0
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
    return f"{size} B"


def version_of(root: Path) -> str:
    text = (root / "VERSION").read_text(encoding="utf-8").strip()
    if not text or any(ch not in "0123456789." for ch in text):
        raise SystemExit(f"VERSION holds {text!r}; expected something like 0.1.4")
    return text


def skipped(rel: Path) -> bool:
    if set(rel.parts) & SKIP_PARTS:
        return True
    posix = rel.as_posix()
    if any(posix == p or posix.startswith(p + "/") for p in SKIP_PREFIXES):
        return True
    return rel.suffix.lower() in {".pyc", ".pyo"}


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def copy_tree(root: Path, rel_dir: str, staging: Path) -> int:
    """Copy one directory of the tree into the staging area, skipping non-shipping paths."""
    src_root = root / rel_dir
    if not src_root.is_dir():
        raise SystemExit(f"missing directory: {rel_dir}/")
    count = 0
    for src in sorted(src_root.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(root)
        if skipped(rel):
            continue
        copy_file(src, staging / rel)
        count += 1
    return count


def make_zip(staging: Path, out: Path, top: str) -> None:
    """Write a zip deterministically: sorted members, pinned timestamp, normalised mode."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(p for p in staging.rglob("*") if p.is_file()):
            arc = f"{top}/{path.relative_to(staging).as_posix()}"
            info = zipfile.ZipInfo(arc, date_time=RELEASE_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (FILE_MODE << 16)
            info.create_system = 3
            zf.writestr(info, path.read_bytes())


def assert_attribution(root: Path) -> None:
    """Refuse to build a cut on a tree that cannot name what it derives from.

    The archives carry code derived from three GPL-3.0-or-later projects. `NOTICE` names them with
    their revisions and the three `LICENSE-*` files are the licence each was taken under. Those
    files are record: they stay in the tree and do not ship. A tree that has lost them has lost the
    only place the derivation is written down at length, and is the place `tools/package.py` reads
    to answer "what is this built from", so this fails before anything is staged.
    """
    problems: list[str] = []
    for name in ATTRIBUTION_FILES:
        path = root / name
        if not path.is_file():
            problems.append(f"{name}: not in the tree")
        elif path.stat().st_size == 0:
            problems.append(f"{name}: empty")
        elif name.startswith("LICENSE-"):
            text = path.read_text(encoding="utf-8", errors="replace")
            if not all(marker in text for marker in GPL3_MARKERS):
                problems.append(f"{name}: does not carry the GNU GPL version 3 text")
    if problems:
        print("\nATTRIBUTION ASSERTION FAILED; no archive was written.", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        print("  A cut carries GPL-3.0 code from VODKA, LarpMoreBetter and larp-frontier. These "
              "files are record, not shipped: the archive conveys LICENSE and the four-line "
              "attribution inline, and this tree is where that attribution is maintained. Restore "
              "them in the tree being packaged.", file=sys.stderr)
        raise SystemExit(4)


# ------------------------------------------------------------------ the runtime contract

def load_runtime(root: Path, require: bool) -> dict | None:
    """Read runtime/ and its manifest. Returns None for the developers' preview."""
    folder = root / "runtime"
    manifest_path = folder / "manifest.json"
    problems: list[str] = []

    if not folder.is_dir():
        problems.append("runtime/ does not exist")
    else:
        files = [p for p in folder.rglob("*") if p.is_file()]
        if not files:
            problems.append("runtime/ is empty")
        if not manifest_path.is_file():
            problems.append("runtime/manifest.json is missing")
        else:
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                problems.append(f"runtime/manifest.json is not valid JSON: {exc}")
                manifest = {}
            entry = manifest.get("entry")
            if not entry:
                problems.append("manifest has no 'entry' (the runtime executable)")
            elif not (folder / entry).is_file():
                problems.append(f"manifest entry {entry!r} is not in runtime/")
            declared = manifest.get("files", [])
            if not isinstance(declared, list):
                problems.append("manifest 'files' must be a list")
                declared = []
            for item in declared:
                name = item if isinstance(item, str) else item.get("path", "")
                target = folder / name
                if not name or not target.is_file():
                    problems.append(f"manifest names {name!r}, which is not in runtime/")
                    continue
                want = item.get("sha256") if isinstance(item, dict) else None
                if want and sha256_file(target) != want.lower():
                    problems.append(f"{name}: sha256 does not match the manifest")
            for name in sorted(p.name.lower() for p in files):
                if name in VENDOR_BINARIES:
                    problems.append(f"{name}: a vendor runtime is fetched by the runtime itself, "
                                    "never bundled")

    if problems:
        if require:
            print("\nRUNTIME GATE FAILED (-2). The standalone archive will not be built.",
                  file=sys.stderr)
            for p in problems:
                print(f"  - {p}", file=sys.stderr)
            print("  Either supply a complete runtime/ (manifest.json + entry) or drop "
                  "--require-runtime.", file=sys.stderr)
            raise SystemExit(2)
        print(f"WARNING no runtime artefact: {'; '.join(problems)}", flush=True)
        print("WARNING this build is a developers' preview and contains no GozVI runtime.")
        return None

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = [p for p in sorted(folder.rglob("*")) if p.is_file()]
    return {
        "version": str(manifest.get("version", "unknown")),
        "entry": str(manifest["entry"]),
        "manifest": manifest,
        "files": [{"path": p.relative_to(folder).as_posix(), "bytes": p.stat().st_size,
                   "sha256": sha256_file(p)} for p in files],
        "source": folder,
    }


def install_runtime(runtime: dict, staging: Path) -> int:
    """Copy the runtime into an archive's staging tree and record what was copied."""
    dest = staging / "runtime"
    src = runtime["source"]
    for item in runtime["files"]:
        copy_file(src / item["path"], dest / item["path"])
    record = {"version": runtime["version"], "entry": runtime["entry"],
              "files": runtime["files"], "conveyed_by": "tools/package.py"}
    (dest / "RUNTIME.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return len(runtime["files"])


# ------------------------------------------------------------------ generated front matter

DISCLAIMER = """GozVI is an independent compatibility-research project. It is not affiliated with, endorsed by, or
sponsored by Rockstar Games or Take-Two Interactive. You must supply your own copy of the title. GozVI
contains no game files and no third-party artwork.

Official downloads are the GitHub release for this tag and the project's own site. No third-party site is
official. Verify the SHA-256 in SHA256SUMS.txt before you run anything. There is no donation link,
sponsor, affiliate code or paid tier anywhere in GozVI."""


def write_run_md(staging: Path, version: str, runtime: dict | None) -> None:
    if runtime:
        state = f"""This archive **contains the GozVI runtime**, version {runtime['version']}
(`runtime/{runtime['entry']}`). Start with `launcher/GozVI-Launcher.html` or run
`runtime/{runtime['entry']}` directly. The hashes of every runtime file are in `runtime/RUNTIME.json`."""
        honest = """The runtime is present and hashed. The launcher reads its state; the CLI can inspect,
profile and launch it; the verification rig can assert a run. Nothing here is published until it has been
verified on the authoring machine."""
    else:
        state = f"""This archive **contains no GozVI runtime binary**, because no reviewed runtime is conveyed. Version {version} is a
developers' preview: the tooling, the specification, the identity and the launcher UI prototype. The
launcher's Launch button has nothing behind it: it is a UI prototype, and its run sequence is simulated."""
        honest = """The merge is at the shader-slice stage. What you can do with this archive today is
everything except render a frame: inspect an installed runner, build and inspect a profile, validate and
migrate configuration, and verify a shader-replacement folder."""

    text = f"""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Copyright (C) 2026 GozVI -->

# GozVI {version} — how to run this archive

{DISCLOSURE}

## First: what this is, and what it is not

{state}

{honest}

## What works in this archive

| command | what it does | needs |
| --- | --- | --- |
| `cd core` then `python -m gozvi detect` | reports what the installed runners and the title are on this machine, read-only | nothing; Windows paths are the useful case |
| `python -m gozvi profile save NAME --set key=value` | builds a profile in the GozVI namespace | nothing |
| `python -m gozvi profile apply NAME` | prints the exact environment variables and file edits, writes nothing | nothing |
| `python -m gozvi profile apply NAME --commit` | backs each target file up, then applies | an installed runner |
| `python -m gozvi launch --runner vodka\\|lmb` | starts an installed runner with a profile applied | an installed runner |
| `cd verify` then `python -m gozvi_verify selftest` | judges the bundled console fixtures | nothing |
| `python -m gozvi_verify run --replace <folder>` | launches, asserts, screenshots, writes pass/fail | a runner, the title, a desktop |
| `cd spec` then `python validate.py FILE` | validates a `gozvi.toml` | nothing |
| `python migrate.py roundtrip` | mirrors every fixture through both directions | nothing |
| open `launcher/GozVI-Launcher.html` | the UI prototype | a browser |

## What does not work

- **No runtime, no frames.** There is no GozVI renderer in this archive.
- **No shader pack.** It is not here by design; see `README.md` for what is absent and why.
- The launcher cannot start a run; it renders state and settings only.
- `gozvi_verify run` needs a real desktop session; on CI its capture tests skip with a named reason.

## Requirements

Python 3.12 for the tooling (standard library only — nothing to install). A browser for the launcher.
Windows for anything that talks to an installed runner.

## Verify you got the right bytes

`SHA256SUMS.txt`, published beside this archive in the release, covers it. Compare with
`certutil -hashfile <archive> SHA256`, or run `tools/package.py` with `--verify` pointed at the folder
that holds `SHA256SUMS.txt`.

## Licence

GPL-3.0-or-later, `Copyright (C) 2026 GozVI`. Derived from VODKA (skuza, `b97d1a94`), LarpMoreBetter
(`82a3657`) and larp-frontier (CuddlyBlanket, `2d1a3881`), each GPL-3.0-or-later. Full text: `LICENSE`.
Not affiliated with, endorsed by or sponsored by Rockstar Games or Take-Two Interactive; no game files are
included.

## Disclaimer

{DISCLAIMER}
"""
    (staging / "RUN.md").write_text(text, encoding="utf-8")


def write_install_md(staging: Path, version: str, runtime: dict | None) -> None:
    payload = """This archive carries the runtime payload in `runtime/`. Point the launcher's shader-replace
slot and its runner path at that folder, and its config path at `gozvi.toml`.""" if runtime else """**This archive carries no runtime payload.** It is the slot, the template and the instructions, so the
integration can be laid out and reviewed before a runtime is conveyed. Do not expect a launcher pointed at
this folder to start a session today."""

    if (staging / "spec" / "validate.py").is_file():
        validate = "validate it with `spec/validate.py`"
        documented = "the project's `spec/`"
        loud = "reported loudly by `spec/validate.py`, not silently defaulted."
    else:
        validate = "validate it with the specification archive's validator"
        documented = "the project's specification, a separate source archive"
        loud = "reported loudly by that validator, not silently defaulted."

    names = staged_names(staging)
    width = max(len(name) for name in names) + 2 if names else 20
    layout = "\n".join(f"{name.ljust(width)}{entry_note(name, staging)}" for name in names)

    text = f"""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# GozVI {version} — build-only payload

## Read this first

{payload}

## What is in the archive

Generated from the staged file list when this archive was built, so it describes this archive and not
the repository: every entry below is in the folder you unpacked.

```
{layout}
```

`gozvi.toml` is the configuration template ({validate}); it is the same file the project ships as
its example configuration, so it validates against the same schema and fixtures.

The slot is empty on purpose. GozVI does not convey a shader pack; `README.md` explains why. Files a launcher puts in
`shader-replace/` are supplied by that launcher or by you.

## Pointing an external launcher at this folder

1. Unpack beside the launcher's own payload directory (Americas Launcher and similar), or unpack anywhere
   and add it as an extra payload root.
2. **Config:** point the launcher's config path at `gozvi.toml`. Every key it uses is documented in the
   {documented}; keys the launcher does not know are ignored, and unknown keys are {loud}
3. **Shaders:** point the launcher's shader-replace root at `shader-replace/`. The expected layout is
   `<program-hash>.<stage>.dxil` plus its sidecar (`.views`, `.interface`, `.cbvs`, `.srvs`, `.tuavs`,
   `.tsrvs`) alongside.
4. **Runner:** point the launcher's runner executable at its own runtime. GozVI is not a runtime here.
5. Never copy this folder into a game install's own directory. It belongs beside a launcher, not inside a
   title.

## Ground rules

- Read-only on a live install: change files through the launcher or `gozvi profile apply`, which backs up
  first.
- No game files, no vendor DLLs, no GDK/SDK redistributables travel in this archive.
- Verify the archive's SHA-256 against `SHA256SUMS.txt` before use.

## Disclaimer

{DISCLAIMER}
"""
    (staging / "INSTALL.md").write_text(text, encoding="utf-8")


def write_toml_template(staging: Path, root: Path) -> None:
    example = (root / "spec" / "example.gozvi.toml").read_text(encoding="utf-8")
    marker = "schema = 1"
    if marker in example:
        example = example[example.index(marker):]
    if (staging / "spec" / "validate.py").is_file():
        validate = "# Validate it with:  python spec/validate.py gozvi.toml"
    else:
        validate = ("# The validator is not in this archive: run it from the project's specification\n"
                    "# archive, or point an external launcher at this file and let it report unknown keys.")
    head = f"""# gozvi.toml — GozVI build-only template.
#
# This is the same example configuration the project publishes, unedited, so it validates
# against the same schema and the same fixtures. Edit the profile block you need; keep `schema = 1`.
{validate}
# Keys you do not use can be deleted; unknown keys are reported, never silently defaulted.
# [overrides] at the bottom accepts raw runner settings and wins over everything else.
"""
    body = example
    (staging / "gozvi.toml").write_text(head + "\n" + body, encoding="utf-8")

    slot = staging / "shader-replace"
    slot.mkdir(parents=True, exist_ok=True)
    (slot / "README.md").write_text("""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# shader-replace slot

This folder is the slot a third-party launcher points at. It is empty by design.

Expected file names inside it, supplied by the launcher or by the person:

```
<16-hex program id>.ps.dxil      compiled replacement pixel shader
<16-hex program id>.vs.dxil      compiled replacement vertex shader
<16-hex program id>.cs.dxil      compiled replacement compute shader
<16-hex program id>.views        binding view table
<16-hex program id>.interface    input/output signature
<16-hex program id>.cbvs         constant buffer layout
<16-hex program id>.srvs         shader resource binding layout
<16-hex program id>.tuavs        UAV binding layout
<16-hex program id>.tsrvs        tier-3 SRV binding layout
```

GozVI's main archives never contain these files. `README.md` in the project explains why, and how a pack
is built from the upstream layer's sources under the GPL.
""", encoding="utf-8")


ATTRIBUTION = "\n".join(ATTRIBUTION_LINES) + "\n" + ATTRIBUTION_NOTE

DISCLOSURE = "AI Fun Project · built with Capy AI · non-profit · GPL-3.0-or-later"

ARCHIVE_DIR_NOTES = {
    "core": "the `gozvi` CLI: detect installs, build and apply a profile, launch a runner",
    "verify": "the in-game check as tooling: launch, assert the console, screenshot, pass or fail",
    "spec": "the `gozvi.toml` schema, validator, migrator and its fixtures",
    "launcher": "the launcher UI prototype, one self-contained HTML file",
    "branding": "the mark, tokens, icons and the scripts that generate them",
    "tools": "the packaging pipeline that built this archive",
    "runtime": "the runtime payload, hashed file by file in `runtime/RUNTIME.json`",
    "shader-replace": "the empty replacement slot an external launcher points at",
}

ARCHIVE_FILE_NOTES = {
    "VERSION": "the version this archive is named after",
    "LICENSE": "the GNU General Public License, version 3",
    "NOTICE": "every upstream project this code derives from, its revision and its licence",
    "LICENSE-VODKA": "VODKA's own licence text, beside the code taken from it",
    "LICENSE-LMB": "LarpMoreBetter's own licence text, beside the code taken from it",
    "LICENSE-LARP-FRONTIER": "larp-frontier's own licence text, the branch both projects come from",
    "DISCLAIMER.txt": "what this project is not",
    "gozvi.toml": "a configuration template in the GozVI key namespace",
    "README.md": "the archive's own contents, commands and attribution",
    "INSTALL.md": "how to point an external launcher at this folder",
    "RUN.md": "what works in this archive today, and what does not",
}

DOC_FILES = ("README.md", "RUN.md", "INSTALL.md")


def staged_names(staging: Path) -> list[str]:
    """Every top-level entry of the staging tree, as the archive will name it.

    One source of truth for the archive's own documents: the README's layout table, INSTALL's
    layout list and the document scan all read this, so no document can describe a tree that was
    not staged.
    """
    return sorted(child.name + "/" if child.is_dir() else child.name for child in staging.iterdir())


def entry_note(name: str, staging: Path) -> str:
    """One line describing a staged top-level entry, counted from the staging tree itself."""
    if name.endswith("/"):
        count = sum(1 for p in (staging / name).rglob("*") if p.is_file())
        note = ARCHIVE_DIR_NOTES.get(name[:-1], "a directory of this archive")
        return f"{note} ({count} files)" if count > 1 else note
    return ARCHIVE_FILE_NOTES.get(name, "a file of this archive")


def verify_hint(staging: Path) -> str:
    """How to check this archive's bytes, naming only tools this archive actually carries."""
    text = ("`SHA256SUMS.txt`, published beside this archive in the release, covers it. Compare with "
            "`certutil -hashfile <archive> SHA256`.")
    if (staging / "tools" / "package.py").is_file():
        text += ("\n\nOr, from a checkout of this tree, run `tools/package.py` with `--verify` pointed "
                 "at the folder that holds `SHA256SUMS.txt`.")
    return text


def write_archive_readme(staging: Path, version: str, kind: str, runtime: dict | None) -> None:
    """Write the archive's README from the files actually staged, never by copying the repository's.

    A README copied from the source tree documents directories the archive does not carry: a
    stranger unpacks, reads the layout, and finds neither of them. The table below is generated
    here and re-checked against the staging tree by `assert_readme_manifest`.
    """
    rows: list[str] = []
    for key in staged_names(staging):
        if key in DOC_FILES:
            continue
        if key.endswith("/"):
            count = sum(1 for p in (staging / key).rglob("*") if p.is_file())
            rows.append(f"| `{key}` | {count} | {ARCHIVE_DIR_NOTES.get(key[:-1], 'a directory of '
                                                                             'this archive')} |")
        else:
            rows.append(f"| `{key}` | 1 | {ARCHIVE_FILE_NOTES.get(key, 'a file of this archive')} |")

    if runtime:
        state = f"""This archive carries the GozVI runtime, version {runtime['version']}, in `runtime/`.
The table below is what it also contains."""
    elif kind == "build-only":
        state = """**This archive carries no runtime payload.** It is the configuration template and the
replacement slot, so an external launcher's integration can be laid out and reviewed. Nothing here
starts a session."""
    else:
        state = f"""**Developers' preview: no runtime binary and no shader pack.** Version {version} is the
source and the tooling. Nothing here renders a frame."""

    commands = ""
    if (staging / "core").is_dir():
        commands = """## Try it

```
cd core
python -m gozvi detect                       # what the installed runners and the title are here, read-only
python -m gozvi profile save NAME --set key=value
python -m gozvi profile apply NAME           # prints the env vars and file edits, writes nothing
```

`python -m gozvi detect` and `profile apply` without `--commit` write nothing anywhere.

```
cd verify
python -m gozvi_verify selftest              # judges the bundled console fixtures
```

`selftest` needs nothing but Python. A live run (`python -m gozvi_verify run`) needs an installed
runner, the title and a desktop session; `verify/USER-STEPS.md` walks through it.
"""

    if kind == "build-only":
        slot = """## The replacement slot

`shader-replace/` is empty on purpose: GozVI conveys no shader pack in any archive, and this one is no
exception. The folder's own `README.md` names the file names a launcher expects in it, and
`INSTALL.md` explains how to point a launcher at this folder.
"""
    else:
        slot = """## The replacement slot

No shader pack is in this archive, and none is in any main archive. `gozvi_verify doctor --replace
<folder>` and `run --replace <folder>` take the folder you supply; a pack is built separately from the
upstream layer's sources (named under Attribution) under the GPL, and this project does not ship one.
"""

    text = f"""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Copyright (C) 2026 GozVI -->

# GozVI {version} — what is in this archive

{state}

{DISCLOSURE}

## What is in this archive

Generated from the staged file list when this archive was built, so it describes this archive and not
the repository: every path below is in the folder you unpacked.

| path | files | what it is |
| --- | --- | --- |
{chr(10).join(rows)}

{commands}
{slot}
## Verify you got the right bytes

{verify_hint(staging)}

## Licence and attribution

GPL-3.0-or-later, `Copyright (C) 2026 GozVI`. Full text: `LICENSE`, beside this file, and each upstream
project's own copy of that text beside it — `LICENSE-VODKA`, `LICENSE-LMB`, `LICENSE-LARP-FRONTIER`. The
revisions taken and the terms are in `NOTICE`, and the lines below name every project this code derives
from, so nothing outside the archive is needed to read them.

{ATTRIBUTION}

## Disclaimer

{DISCLAIMER}
"""
    (staging / "README.md").write_text(text, encoding="utf-8")


def assert_readme_manifest(staging: Path, label: str) -> None:
    """Refuse an archive whose README documents a path the archive does not carry, or omits one.

    This is the check that would have caught a README copied from the source tree: the layout table
    and the staged files must name the same things.
    """
    text = (staging / "README.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `([^`]+)` \|", text, re.M))
    present = {child.name + "/" if child.is_dir() else child.name for child in staging.iterdir()}
    ignored = {"README.md", "RUN.md", "INSTALL.md"}
    missing = sorted(p for p in documented if p not in present)
    omitted = sorted(p for p in present - ignored if p not in documented)
    if missing or omitted:
        print(f"\nARCHIVE-README ASSERTION FAILED ({label}); no archive was written.", file=sys.stderr)
        for p in missing:
            print(f"  - documented but not in the archive: {p}", file=sys.stderr)
        for p in omitted:
            print(f"  - in the archive but not documented: {p}", file=sys.stderr)
        print("  The archive README is generated from the staged file list; a mismatch means the "
              "generator and the staging rules disagree.", file=sys.stderr)
        raise SystemExit(4)


# Named by the documents but published beside the archive, never inside it.
DOC_EXTERNAL_OK = {"SHA256SUMS.txt"}
# Bare file names a document may point at. A closed set, because a bare name in prose ("a
# `gozvi.toml` you write") is not a layout claim. The record files are in it on purpose: naming one
# inside an archive is exactly the dangling reference this gate refuses.
DOC_NAMED_FILES = ("README.md", "RUN.md", "INSTALL.md", "LICENSE", "NOTICE", "VERSION",
                   "DISCLAIMER.txt", "LICENSE-VODKA", "LICENSE-LMB", "LICENSE-LARP-FRONTIER")
# Documents this script writes itself. They are never exempt: every path they name is a claim.
GENERATED_DOCS = ("README.md", "RUN.md", "INSTALL.md", "shader-replace/README.md", "gozvi.toml")
DOC_TEXT_SUFFIXES = {".md", ".txt"}
# Documents a reader is given that carry no suffix, so a suffix filter alone would skip them.
DOC_EXTENSIONLESS = {"NOTICE", "DISCLAIMER", "README", "LICENSE"}
DOC_ALLOW_FILE = "package-doc-allow.txt"
# A claim carries a directory component; a bare name is prose unless it is one of DOC_NAMED_FILES,
# or the document is one where a bare filename is a path claim by nature (BARE_NAME_DOCS below).
BARE_NAME_DOCS = {"spec/migration.md"}
BARE_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:ini|toml|json|exe|dll|ps1|sh|txt|md|"
                          r"cfg|yaml|yml|xml|rpf|dds|dxil)$", re.I)
REF_REJECT = set('<>{}*"\'`|%$~')
TOKEN_RE = re.compile(r'"[^"]*"|\'[^\']*\'|[^\s]+')
FETCH_RE = re.compile(
    r"(?i)(?:^|[\s;&|(`])(pip3?|npm|npx|yarn|pnpm|winget|choco|scoop|curl|wget|invoke-webrequest|"
    r"iwr|invoke-restmethod|bitsadmin|aria2c|downloadstring|git\s+clone)(?=$|[\s;&|)`,])")
FETCH_PROSE_RE = re.compile(
    r"(?i)\b(?:fetches|fetched|downloads|downloaded|retrieves|retrieved|pulls down|phones home)\b"
    r"[^.\n]{0,90}?\b(?:on first run|first launch|on launch|on startup|at startup|automatically)\b")
PY_LAUNCHERS = {"python", "python3", "py"}
# A line in a code block is read as a command only when it starts with one of these. A layout
# listing or a block of sample output is prose about files, not an instruction to run anything.
COMMAND_HEADS = PY_LAUNCHERS | {"cd", "set", "export", "certutil", "powershell", "pwsh"}


def shipped_docs(staging: Path) -> list[Path]:
    """Every prose document the archive carries, not only the ones this script writes.

    The exemption list itself is not a document a reader is given: it is the table of references
    this gate has already been told about, so scanning it would only find its own entries.
    """
    return sorted(p for p in staging.rglob("*")
                  if p.is_file()
                  and (p.suffix.lower() in DOC_TEXT_SUFFIXES or p.name in DOC_EXTENSIONLESS)
                  and p.relative_to(staging).as_posix() != f"tools/{DOC_ALLOW_FILE}")


def load_doc_allowlist(root: Path) -> dict[str, str]:
    """References a shipped document may make to paths this archive does not carry.

    Same shape and same bias as tools/package-allow.txt: one `<entry>  # <reason>` per line, a
    trailing `/` making it a folder prefix, no file meaning no exemptions. A blank reason is a
    configuration error, because an exemption nobody explained is what this gate exists to stop.
    """
    path = root / "tools" / DOC_ALLOW_FILE
    if not path.is_file():
        return {}
    entries: dict[str, str] = {}
    problems: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        entry, _, reason = line.partition("#")
        entry, reason = entry.strip(), reason.strip()
        if not entry:
            continue
        if not reason:
            problems.append(f"{entry}: an exemption without a reason")
            continue
        entries[entry.replace("\\", "/")] = reason
    if problems:
        print("\nDOCUMENT ALLOW-LIST FAILED; no archive was written.", file=sys.stderr)
        for p in problems:
            print(f"  - tools/{DOC_ALLOW_FILE}: {p}", file=sys.stderr)
        print("  Each line exempts a shipped document from naming a path this archive carries. "
              "State what the reference is and why it is not this archive's to carry.",
              file=sys.stderr)
        raise SystemExit(4)
    return entries


def doc_exempt(target: str, allow: dict[str, str]) -> bool:
    """True when a shipped-document reference is allow-listed, exactly or by folder prefix."""
    if target in allow or target + "/" in allow:
        return True
    return any(entry.endswith("/") and target.startswith(entry) for entry in allow)


def as_archive_path(raw: str, doc_rel: str) -> str | None:
    """The archive-relative path a reference names, or None when it is not a path claim."""
    token = raw.strip().strip("`").strip("\"'").rstrip(".,;:)")
    if not token or " " in token or token in DOC_EXTERNAL_OK:
        return None
    if any(ch in token for ch in REF_REJECT) or "=" in token:
        return None
    if "/" not in token and "\\" not in token:
        return None
    if token.startswith(("/", "\\")) or ABS_PATH_RE.search(token):
        return None
    parts = [part for part in token.replace("\\", "/").split("/") if part]
    if not parts or any(set(part) == {"."} and len(part) > 2 for part in parts):
        return None
    if all(part.isdigit() for part in parts):
        return None
    if not any(len(part) >= 4 or "." in part for part in parts):
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(doc_rel), token.replace("\\", "/")))


def doc_references(path: Path, doc_rel: str) -> list[tuple[int, str, str]]:
    """(line, text as written, archive path) for every path a document points at.

    Reads prose spans only: a name inside a fenced command block is not a claim about this archive
    (the phantom-machinery gate reads those blocks, for commands and tools). Resolves `..` and
    Windows separators against the document's own folder, so a prose mention of
    `..\\shaders\\out\\shader-replace` is a claim on `shaders/out/shader-replace` at the root.
    """
    found: list[tuple[int, str, str]] = []
    seen: set[tuple[int, str]] = set()
    fenced = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        spans = re.findall(r"`([^`\n]+)`", line)
        for span in spans:
            for token in TOKEN_RE.findall(span):
                written = token.strip().strip("`").strip("\"'").rstrip(".,;:)")
                bare = written in DOC_NAMED_FILES or (doc_rel in BARE_NAME_DOCS
                                                     and BARE_NAME_RE.match(written))
                claim = written if bare else as_archive_path(token, doc_rel)
                if claim and (number, claim) not in seen:
                    seen.add((number, claim))
                    found.append((number, written, claim))
    return found


def assert_doc_references(staging: Path, root: Path, label: str) -> None:
    """Refuse an archive whose documents name a path the archive does not carry.

    `assert_readme_manifest` checks the generated layout table. This reads
    every prose document the archive carries — the
    generated README, RUN, INSTALL and slot README, and the spec's and the rig's own notes — so
    prose that reaches for a shader-pack folder, a `NOTICE` that stays in the source tree, or a
    `spec/validate.py` the archive does not hold is a build failure now, not something a stranger
    discovers after unpacking.

    A document describing another project's folders (the migration map names the upstream runner's
    `bin\\larp.exe`) says so once, by path, in tools/package-doc-allow.txt. That list is fail-closed:
    an unexplained reference stops the cut.
    """
    allow = load_doc_allowlist(root)
    present_names = {p.name for p in staging.rglob("*") if p.is_file()}
    problems: list[str] = []
    scanned = 0
    for doc in shipped_docs(staging):
        rel = doc.relative_to(staging).as_posix()
        scanned += 1
        for number, written, target in doc_references(doc, rel):
            present = (target in present_names or (staging / target.rstrip("/")).exists()
                       if "/" not in target else (staging / target.rstrip("/")).exists())
            if present:
                continue
            if doc_exempt(written.replace("\\", "/"), allow) or doc_exempt(target, allow):
                continue
            where = ("which resolves outside the archive" if target.startswith("../")
                     else "which is not in this archive")
            problems.append(f"{rel}:{number}: names {written!r}, {where} (resolves to {target!r})")
    allowance = ", ".join(f"{target} ({reason})" for target, reason in sorted(allow.items()))
    if problems:
        print(f"\nARCHIVE-DOCUMENT ASSERTION FAILED ({label}); no archive was written.", file=sys.stderr)
        for p in problems[:40]:
            print(f"  - {p}", file=sys.stderr)
        print(f"  {len(problems)} dangling name(s) in {scanned} document(s). An archive's documents "
              "may only name paths the archive carries. Generate the sentence from the staged tree, "
              "ship the file, or list the reference with its reason in "
              f"tools/{DOC_ALLOW_FILE} (allowance today: {allowance or 'none'}).", file=sys.stderr)
        raise SystemExit(4)
    print(f"dangling references ({label}): 0 in {scanned} document(s), "
          f"{len(allow)} allowed: {allowance or 'none'}")


def python_target(argv: list[str]) -> tuple[str | None, str | None]:
    """The script or module a `python ...` command line runs."""
    args = argv[1:]
    if "-m" in args:
        index = args.index("-m")
        return None, args[index + 1] if index + 1 < len(args) else None
    for arg in args:
        if not arg.startswith("-"):
            return arg, None
    return None, None


def resolves(base_dirs: tuple[Path, ...], cwd: str, rel: str) -> bool:
    """Whether a reference resolves in the archive or in the tree the archive was built from."""
    for base in base_dirs:
        for prefix in ([cwd] if cwd else []) + [""]:
            if (base / posixpath.normpath(posixpath.join(prefix, rel))).exists():
                return True
    return False


def assert_no_phantom_machinery(staging: Path, root: Path, label: str) -> None:
    """Refuse an archive whose documents send a reader to machinery that is not there.

    Two shapes of wall, both found by following the instructions instead of reading them:

    - a first-run fetch: an install, download or clone step. The project ships no fetcher, and an
      archive that tells a reader to install something is not the archive its README describes.
    - a command whose tool is absent: `cd core` into a folder the archive does not carry, or
      `python -m gozvi` with no `core/`. Each is resolved against the archive first, then against
      the tree it was built from, so a sentence that says plainly "from a checkout of this tree"
      still passes.
    """
    problems: list[str] = []
    scanned = 0
    for doc in shipped_docs(staging):
        rel = doc.relative_to(staging).as_posix()
        scanned += 1
        cwd = ""
        fenced = False
        for number, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("```"):
                fenced = not fenced
                continue
            for chunk in ([line] if fenced else re.findall(r"`([^`\n]+)`", line)):
                argv = [a.strip("\"'").rstrip(".,;:") for a in TOKEN_RE.findall(chunk)]
                if not argv:
                    continue
                if FETCH_RE.search(chunk):
                    problems.append(f"{rel}:{number}: a first-run fetch step: {chunk.strip()[:100]!r}")
                    continue
                head = argv[0]
                if head == "cd" and len(argv) > 1 and "<" not in argv[1]:
                    into = posixpath.normpath(posixpath.join(cwd, argv[1].replace("\\", "/")))
                    at_root = posixpath.normpath(argv[1].replace("\\", "/"))
                    if resolves((staging, root), "", into):
                        cwd = into
                    elif resolves((staging, root), "", at_root):
                        cwd = at_root
                    else:
                        problems.append(f"{rel}:{number}: tells the reader to cd into {argv[1]!r}, "
                                        f"which is not in this archive ({label}) or the shipped tree")
                    continue
                if head not in PY_LAUNCHERS:
                    continue
                script, module = python_target(argv)
                wanted = script if script else module
                if not wanted or any(ch in wanted for ch in "<>%$*"):
                    continue
                hits = ([module.replace(".", "/") + ".py",
                         module.replace(".", "/") + "/__init__.py"] if module else [script])
                ok = False
                for base in (cwd, posixpath.dirname(rel)):
                    if any(resolves((staging, root), base, hit) for hit in hits):
                        ok = True
                        break
                if not ok:
                    what = f"the module {module!r}" if module else f"{script!r}"
                    problems.append(f"{rel}:{number}: invokes {chunk.strip()[:90]!r}, whose tool "
                                    f"{what} is not in this archive ({label}) or the shipped tree")
            if FETCH_PROSE_RE.search(line):
                problems.append(f"{rel}:{number}: says it fetches something: {line.strip()[:100]!r}")
    if problems:
        print(f"\nPHANTOM-MACHINERY ASSERTION FAILED ({label}); no archive was written.",
              file=sys.stderr)
        for p in problems[:40]:
            print(f"  - {p}", file=sys.stderr)
        print(f"  Scanned {scanned} document(s). A reader who follows an archive's instructions "
              "must not hit a wall: name only tools the archive carries, or say plainly that the "
              "tool lives in the source tree.", file=sys.stderr)
        raise SystemExit(4)


def assert_attribution_shipped(staging: Path, label: str) -> None:
    """Refuse an archive that cannot state its licence and provenance from inside itself.

    A cut conveys `NOTICE`, `LICENSE` and each upstream project's own copy of the licence text, plus
    the four-line attribution written into its own README — one line per project, with its revision
    and its licence. Every one of those is required: a reader holding only the archive must be able
    to learn what it derives from and read the licence each part came under.
    """
    problems: list[str] = []
    licence = staging / SHIPPED_LICENCE
    if not licence.is_file():
        problems.append(f"{SHIPPED_LICENCE}: not in the archive")
    else:
        text = licence.read_text(encoding="utf-8", errors="replace")
        missing = [marker for marker in GPL3_MARKERS if marker not in text]
        if missing:
            problems.append(f"{SHIPPED_LICENCE}: does not carry the GNU GPL version 3 text "
                            f"(no {missing[0]!r})")
    readme = staging / "README.md"
    if not readme.is_file():
        problems.append("README.md: not in the archive, so the attribution has nowhere to live")
    else:
        text = readme.read_text(encoding="utf-8")
        for line in ATTRIBUTION_LINES:
            if line not in text:
                problems.append(f"README.md: the attribution line {line!r} is missing")
        if ATTRIBUTION_NOTE not in text:
            problems.append("README.md: the no-affiliation line is missing")
    for name in ATTRIBUTION_FILES:
        shipped = staging / name
        if not shipped.is_file():
            problems.append(f"{name}: not in the archive")
        elif name.startswith("LICENSE-"):
            missing = [m for m in GPL3_MARKERS
                       if m not in shipped.read_text(encoding="utf-8", errors="replace")]
            if missing:
                problems.append(f"{name}: does not carry the GNU GPL version 3 text "
                                f"(no {missing[0]!r})")
        elif shipped.stat().st_size == 0:
            problems.append(f"{name}: empty")
    if problems:
        print(f"\nATTRIBUTION ASSERTION FAILED ({label}); no archive was written.", file=sys.stderr)
        for p in problems[:40]:
            print(f"  - {p}", file=sys.stderr)
        print("  A cut ships `NOTICE` and each upstream project's licence text beside `LICENSE`, "
              "and states its attribution in its own README. Restore the file; do not ship leaner.",
              file=sys.stderr)
        raise SystemExit(4)


# ------------------------------------------------------------------ enforcement

def assert_clean(zip_path: Path, label: str) -> list[str]:
    """Re-open the archive and refuse it if it carries a shader pack or a vendor binary."""
    problems: list[str] = []
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            lower = name.lower()
            base = lower.rsplit("/", 1)[-1]
            if lower.endswith(SHADER_SUFFIXES):
                problems.append(f"shader artefact: {name}")
            elif "/shader-replace/" in lower and base not in SHADER_SLOT_ALLOWED:
                problems.append(f"file in the shader slot: {name}")
            elif base in VENDOR_BINARIES:
                problems.append(f"vendor binary: {name}")
    if problems:
        zip_path.unlink(missing_ok=True)
        print(f"\nSHADER-PACK ASSERTION FAILED ({label}); {zip_path.name} was deleted.", file=sys.stderr)
        for p in problems[:10]:
            print(f"  - {p}", file=sys.stderr)
        print("  The project's ruling is that a main archive conveys no shader pack and no vendor "
              "binary. There is no supported way to ship one from this script.", file=sys.stderr)
        raise SystemExit(3)
    return problems


LOCAL_PATH_RE = re.compile(r"\.capy[\\/]+work[\\/]+([^\s\\/'\"`)<>,;]+)")
ABS_PATH_RE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]")
USERS_SEGMENT_RE = re.compile(r"(?i)(?:^|[\\/])Users[\\/]([^\\/\s'\"`)<>,;]+)")
REPACK_TAG_RE = re.compile(r"(?i)insaneramzes|fitgirl|elamigos|dodirepack|dodi-repack")
LOCAL_PATH_SUFFIXES = {".ps1", ".cmd", ".bat", ".sh", ".py", ".json", ".toml", ".md", ".txt",
                       ".html", ".ini", ".css", ".xml", ".yml", ".yaml"}
ALLOW_FILE = "package-allow.txt"


def load_allowlist(root: Path) -> set[str]:
    """Lines in tools/package-allow.txt that are permitted to name a machine layout.

    One entry per line, matched as a substring of the line being checked, `#` starts a comment.
    Empty when the file is absent: the default is to refuse, not to permit.
    """
    path = root / "tools" / ALLOW_FILE
    if not path.is_file():
        return set()
    entries: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            entries.add(text)
    return entries


def assert_no_machine_layout(staging: Path, label: str, allow: set[str]) -> None:
    """Refuse an archive whose staged files carry somebody's machine layout or a repack tag.

    Three checks, all of them things a stranger's `grep` finds first:

    - a scratch directory under `~/.capy/work` that does not exist here. A rename sweep that
      matches the wrong escaping turns `cybervi-slice1-run` into `gozvi-slice1-run`: a path that
      looks right and resolves nowhere.
    - any absolute Windows path: a drive letter followed by a colon and a separator. A published
      source file naming somebody's games folder is the authoring machine's disk in a release.
    - a `Users\\<name>` segment, and a repack group's tag. The second one is what a storefront or a
      reporter greps for on a project whose disclaimer promises no entitlement bypass.

    Anything genuinely needed — a default system directory, say — goes in tools/package-allow.txt.
    """
    work = Path.home() / ".capy" / "work"
    problems: list[str] = []
    for path in sorted(p for p in staging.rglob("*") if p.is_file()):
        if path.suffix.lower() not in LOCAL_PATH_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = path.relative_to(staging).as_posix()
        for name in sorted(set(LOCAL_PATH_RE.findall(text))):
            if name.rstrip(".") in allow:
                continue
            if not (work / name.rstrip(".")).exists():
                problems.append(f"{rel}: names {name!r}, which is not under {work}")
        for number, line in enumerate(text.splitlines(), 1):
            if any(entry in line for entry in allow):
                continue
            if ABS_PATH_RE.search(line):
                problems.append(f"{rel}:{number}: absolute Windows path: {line.strip()[:100]!r}")
            user = USERS_SEGMENT_RE.search(line)
            if user:
                problems.append(f"{rel}:{number}: names a user profile: Users\\"
                                f"{user.group(1)[:40]!r}")
            tag = REPACK_TAG_RE.search(line)
            if tag:
                problems.append(f"{rel}:{number}: carries a repack tag: {tag.group(0)!r}")
    if problems:
        print(f"\nMACHINE-LAYOUT ASSERTION FAILED ({label}); no archive was written.",
              file=sys.stderr)
        for p in problems[:10]:
            print(f"  - {p}", file=sys.stderr)
        print("  Nothing machine-specific belongs in a published archive. Resolve the value at "
              "runtime, use a documented placeholder, or add the exact text to "
              f"tools/{ALLOW_FILE} if it is genuinely needed.", file=sys.stderr)
        raise SystemExit(4)


# ------------------------------------------------------------------ build

def build(root: Path, out_dir: Path, require_runtime: bool, include_shader_pack: bool) -> list[Path]:
    version = version_of(root)
    assert_attribution(root)
    runtime = load_runtime(root, require_runtime)
    allow = load_allowlist(root)
    out_dir.mkdir(parents=True, exist_ok=True)
    produced: list[Path] = []

    staging_base = Path(tempfile.mkdtemp(prefix="gozvi-pkg-"))
    try:
        # Both trees are staged and asserted before either archive is written: a guard that fires on
        # the second archive must not leave the first one sitting in dist/ looking like a cut.
        # -- standalone
        stand = staging_base / "standalone"
        stand.mkdir()
        for name in STANDALONE_ROOT_FILES:
            src = root / name
            if not src.is_file():
                raise SystemExit(f"missing release file: {name}")
            copy_file(src, stand / name)
        for rel in STANDALONE_DIRS:
            copy_tree(root, rel, stand)
        write_run_md(stand, version, runtime)
        if runtime:
            install_runtime(runtime, stand)
        write_archive_readme(stand, version, "standalone", runtime)
        assert_readme_manifest(stand, "standalone")
        assert_attribution_shipped(stand, "standalone")
        assert_doc_references(stand, root, "standalone")
        assert_no_phantom_machinery(stand, root, "standalone")
        assert_no_machine_layout(stand, "standalone", allow)

        # -- build-only
        build_only = staging_base / "build-only"
        build_only.mkdir()
        for name_ in ("VERSION", "LICENSE", "DISCLAIMER.txt", *ATTRIBUTION_FILES):
            copy_file(root / name_, build_only / name_)
        if runtime:
            install_runtime(runtime, build_only)
        write_toml_template(build_only, root)
        write_install_md(build_only, version, runtime)
        write_archive_readme(build_only, version, "build-only", runtime)
        assert_readme_manifest(build_only, "build-only")
        assert_attribution_shipped(build_only, "build-only")
        assert_doc_references(build_only, root, "build-only")
        assert_no_phantom_machinery(build_only, root, "build-only")
        assert_no_machine_layout(build_only, "build-only", allow)

        for staging, top, suffix, label in ((stand, f"gozvi-{version}", "standalone", "standalone"),
                                            (build_only, f"gozvi-{version}-build-only",
                                             "build-only", "build-only")):
            if include_shader_pack:
                inject_pack(root, staging)
            name = f"gozvi-{version}-{suffix}.zip"
            zip_path = out_dir / name
            make_zip(staging, zip_path, top)
            assert_clean(zip_path, label)
            produced.append(zip_path)
            count = sum(1 for p in staging.rglob("*") if p.is_file())
            print(f"built  {name:38} {human(zip_path.stat().st_size):>9}  {count} files")
    finally:
        shutil.rmtree(staging_base, ignore_errors=True)

    write_sums(out_dir, produced)
    return produced


def inject_pack(root: Path, staging: Path) -> int:
    """The test hook: put a shader artefact in the staging tree so the assertion has something to catch."""
    pack = root / "shaders" / "out" / "shader-replace"
    added = 0
    if pack.is_dir():
        for src in sorted(pack.rglob("*")):
            if src.is_file():
                copy_file(src, staging / "shader-replace" / src.name)
                added += 1
    if not added:
        probe = staging / "shader-replace" / "probe.dxil"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"probe: this file exists only to make the assertion fire\n")
        added = 1
    print(f"TEST HOOK --include-shader-pack: put {added} shader artefact(s) into the staging tree; "
          "the assertion must refuse the archive.")
    return added


def write_sums(out_dir: Path, files: list[Path]) -> Path:
    sums = out_dir / "SHA256SUMS.txt"
    lines = [f"{sha256_file(p)}  {p.name}\n" for p in sorted(files)]
    # LF only, whatever the platform: `sha256sum -c` on Linux/WSL reads a CRLF list as a
    # filename with a trailing \r and fails to open the file.
    sums.write_bytes("".join(lines).encode("utf-8"))
    print(f"wrote  {'SHA256SUMS.txt':38} {human(sums.stat().st_size):>9}  {len(lines)} line(s)")
    for p in sorted(files):
        print(f"  {sha256_file(p)}  {p.name}")
    return sums


# ------------------------------------------------------------------ verify

def verify(target: Path) -> int:
    sums = target / "SHA256SUMS.txt"
    if not sums.is_file():
        print(f"no SHA256SUMS.txt in {target}", file=sys.stderr)
        return 1
    bad = 0
    checked = 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, _, name = line.partition("  ")
        path = target / name
        if not path.is_file():
            print(f"  MISSING  {name}")
            bad += 1
            continue
        actual = sha256_file(path)
        checked += 1
        if actual.lower() == digest.lower():
            print(f"  ok       {name:38} {actual[:12]}  {human(path.stat().st_size):>9}")
        else:
            print(f"  MISMATCH {name:38} {actual[:12]}  expected {digest[:12]}")
            bad += 1
    print(f"{checked} artefact(s) verified, {bad} problem(s)")
    return 1 if bad else 0


def clean_copy(root: Path) -> Path:
    temp = Path(tempfile.mkdtemp(prefix="gozvi-clean-"))
    dest = temp / "gozvi"
    for src in sorted(root.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(root)
        if skipped(rel):
            continue
        copy_file(src, dest / rel)
    print(f"clean copy: {dest} ({sum(1 for _ in dest.rglob('*') if _.is_file())} files)")
    return dest


# ------------------------------------------------------------------ main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="package.py",
        description="Build the GozVI release archives, hash them, and verify them.",
        epilog="exit codes: 0 ok, 1 verify failed, 2 runtime gate failed, 3 shader-pack assertion fired")
    ap.add_argument("--root", metavar="DIR", help="tree to package (default: the repository root)")
    ap.add_argument("--out", metavar="DIR", help="output directory (default: <root>/dist)")
    ap.add_argument("--clean", action="store_true", help="build from a throwaway copy of the tree")
    ap.add_argument("--require-runtime", action="store_true",
                    help="fail if no runtime artefact is present (the v0.2.0 gate)")
    ap.add_argument("--include-shader-pack", action="store_true",
                    help="test hook: proves the shader-pack assertion fires; the build always fails")
    ap.add_argument("--verify", nargs="?", const="", metavar="DIR",
                    help="verify SHA256SUMS.txt in DIR (default: <root>/dist) and exit")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    out_dir = Path(args.out).resolve() if args.out else root / "dist"

    if args.verify is not None:
        return verify(Path(args.verify).resolve() if args.verify else out_dir)

    if args.clean:
        root = clean_copy(root)
        if not args.out:
            out_dir = root / "dist"

    print(f"GozVI packaging -- {root}")
    print(f"version {version_of(root)}; runtime gate "
          f"{'required' if args.require_runtime else 'not required'}\n", flush=True)
    produced = build(root, out_dir, args.require_runtime, args.include_shader_pack)
    print(f"\n{len(produced)} archive(s) in {out_dir}")
    print("next: python tools/package.py --verify " + str(out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
