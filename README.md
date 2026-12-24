<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Copyright (C) 2026 GozVI -->

![GozVI — independent compatibility research](branding/gozvi-readme-banner.png)

# GozVI

A free-software compatibility layer for the Xbox Series build of a title you own. GozVI brings two upstream
compatibility projects — VODKA (skuza) and LarpMoreBetter — into one source tree with a single configuration
model, a launcher prototype and a verification workflow.

**Tooling preview · no runtime binary · no shader pack**

**AI Fun Project · built with Capy AI · non-profit · GPL-3.0-or-later**

| Build | Verification | Shaders |
| :--- | :--- | :--- |
| Source and tooling only; nothing here renders a frame | Verifier and fixtures present; live-run outcome pending | Bridge documentation and translator only; no compiled pack |

**GozVI is an independent compatibility-research project. It is not affiliated with, endorsed by, or sponsored
by Rockstar Games or Take-Two Interactive.**

## Version 0.1.7 status

- The public release remains tooling-only, not a playable runtime. The redesigned website and responsive launcher prototype improve information hierarchy, readability and navigation; the verification tooling and fixtures remain available.
- A separate local 0.1.7 candidate integrates a unified settings and diagnostics UI. Typography and menu navigation are more consistent, and the advanced settings remain accessible during native pause. It is withheld from public distribution pending corresponding-source/provenance review and live verification.
- The candidate exposes Series S, Series X and PS5 Pro-inspired emulation (using the Series X backend, not native PS5 execution). Its experimental neural enhancement Delta is a postfilter, not additional neural inference. Model A/B/C are style choices; the implemented hook is after upscaling. Before Upscaling and Present are unavailable.
- The local candidate addresses a 4K depth-of-field dispatch truncation using an output-resolution-aware split; automated regression checks pass, but the affected gameplay scene has not been retested.
- Neither the public tools nor these candidate controls establish that a signed, supported neural runtime is available on any particular GPU. No verified gameplay, neural rendering, performance or compatibility claim is made.

## What is in this archive

Every path in this table is a top-level entry of the GozVI source archive, so a reader who unpacks it can open
each one.

| Path | What it is |
| --- | --- |
| `branding/` | the mark, the tokens, the icons and the scripts that generate them |
| `core/` | the `gozvi` command line: detect installed runners, build and apply a profile, report status, launch |
| `launcher/` | the launcher UI prototype, one self-contained HTML file |
| `spec/` | the configuration schema, its validator, its migrator and the fixtures they are checked against |
| `tools/` | the packaging pipeline that built this archive |
| `verify/` | the in-game check as tooling: launch, assert the console, screenshot, pass or fail |
| `DISCLAIMER.txt` | what this project is not |
| `LICENSE` | the GNU General Public License, version 3 |
| `LICENSE-VODKA` | VODKA's own copy of the licence it was taken under |
| `LICENSE-LMB` | LarpMoreBetter's own copy of the licence it was taken under |
| `LICENSE-LARP-FRONTIER` | larp-frontier's own copy of the licence it was taken under |
| `NOTICE` | every upstream project this code derives from, its revision and its licence |
| `VERSION` | the version this archive is named after |

GozVI is cut two ways. This document describes the source archive; the build-only archive carries the
configuration template and the empty replacement slot instead of the tooling, and it describes its own
contents in its own README.

## What this archive does not carry

- **No runtime binary.** A local 0.1.7 UI/runtime candidate exists, but its source-provenance and distribution review is not complete. Neither public archive contains the candidate or runs it.
- **No shader pack**, and none in any GozVI archive. The replacement shaders are VODKA's work, compiled by
  VODKA's own build; a large part of that pack starts from a translated decompilation of the title's own
  console programs, and whether that makes it a derivative work of the title is a question this project does
  not answer by assertion. Until it is answered, no pack is conveyed and none is published.
- **No game files, game assets, Rockstar artwork, fonts, GDK/SDK redistributables or vendor runtime
  binaries.** You supply your own copy of the title.

## Requirements

- **Python 3.12** for the tooling — standard library only, nothing to install.
- **Windows** for any command that reads or launches an installed runner; the paths it inspects are Windows.
- An installed **VODKA v0.9.1** or **LarpMoreBetter v0.8.1** runner for `profile apply --commit` and `launch`.
- A browser for the launcher prototype.
- **Your own copy of the title** — an Xbox Series (GDK) build you have purchased and installed. GozVI contains
  no game files and cannot run without one.
- GozVI does not bypass, disable, or alter any purchase, entitlement, licence or account check.

Hardware requirements are inherited, not measured here: the upstream layers ask for Windows 10/11 x64, an
NVIDIA RTX or AMD Radeon RX 6000+ GPU with 8 GB or more VRAM, and — in LarpMoreBetter's own words — an NVIDIA
driver 621.01 or newer. The 0.1.7 candidate has not completed live GPU verification, so this project states no GPU, VRAM or
driver result of its own.

## Run it

```
cd core
python -m gozvi --help
python -m gozvi detect                       # what the installed runners and the title are here, read-only
python -m gozvi profile save NAME --set key=value
python -m gozvi profile apply NAME           # prints the env vars and file edits, writes nothing
```

`detect` and `profile apply` without `--commit` write nothing anywhere. `--commit` needs an installed runner.

```
cd verify
python -m gozvi_verify selftest              # judges the bundled console fixtures
```

`selftest` needs nothing but Python. A live run needs an installed runner, the title and a desktop session;
[verify/USER-STEPS.md](verify/USER-STEPS.md) walks through it.

## Configuration, launcher, packaging

- **Config:** [schema](spec/gozvi.schema.json), [example](spec/example.gozvi.toml),
  [migration guide](spec/migration.md).
- **Launcher:** open [GozVI-Launcher.html](launcher/GozVI-Launcher.html) in a browser. The launch sequence is
  simulated; there is no process behind the button.
- **A shader pack:** none is here. `gozvi_verify doctor --replace <folder>` and `run --replace <folder>` take a
  folder you built yourself from VODKA's sources under the GPL.
- **Archives:** `tools/package.py` builds both cuts from this tree. Neither is a playable runtime.

## Verify you got the right bytes

The SHA-256 of this archive is published beside it, in the release that carries it. Compare it with
`certutil -hashfile <archive> SHA256` before you run anything.

## Licence and attribution

GozVI is free software under the **GNU GPL, version 3 or later**, with attribution to VODKA (skuza),
LarpMoreBetter and larp-frontier retained. Full terms: `LICENSE`. Full attribution, project by project with
the revision taken and the licence text each was taken under: `NOTICE`. The credit itself is these four
lines, stated here as well so no reader has to follow a pointer:

- GozVI — GPL-3.0-or-later, `Copyright (C) 2026 GozVI`.
- VODKA by skuza, revision `b97d1a94` (GPL-3.0-or-later).
- LarpMoreBetter, revision `82a3657` (GPL-3.0-or-later).
- larp-frontier by CuddlyBlanket, revision `2d1a3881` (GPL-3.0-or-later).

Every upstream project this archive's code derives from is named above with the revision taken. None of them
endorses GozVI: the GPL is the only relationship.

## Disclaimer

[This archive's disclaimer](DISCLAIMER.txt) states what GozVI is not, in full. In short: independent research
project, no affiliation with Rockstar Games or Take-Two Interactive, no game files, nothing that bypasses a
purchase or entitlement check, and no monetisation of any kind — no donation link, sponsor, affiliate code or
paid tier.

## Built with AI — said plainly

GozVI is a non-commercial, open-source fun project built with AI assistance — specifically **Capy AI** for
orchestration, research, tooling and documentation.

- **AI-authored:** the CLI, the verification rig, the schema and migrator, the packaging pipeline, the
  documentation and the prose in this README.
- **Human-decided:** what the project is for, which upstream is the merge base, every architectural ruling, the
  no-monetisation stance, the shipping rulings (no shader pack in a main archive; no game files, ever), and
  every acceptance call on what ships.
- **Generated imagery:** the GozVI mark and lockups are drawn by the project's own generator scripts, not
  traced from anyone's logo. No fonts are redistributed.

A number without its conditions is not a number, so no in-game frame-rate, VRAM or latency figure for GozVI
appears anywhere yet.
