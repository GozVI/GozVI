<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Copyright (C) 2026 GozVI -->

# What is deliberately absent from every GozVI archive

**No GozVI archive contains a shader pack. That is on purpose, and here is why.**

GozVI's rendering behaviour depends on a set of replacement shaders. No GozVI archive contains them, and this
file exists so that the absence is explained rather than discovered.

Everything below is stated in this file rather than cited from a working document, because a working document
is not carried by the archive. Where a count appears, it comes from the project's own per-file tally of VODKA's
shader sources; that tally stays with the project and is not shipped.

## Where the shaders come from

The replacement shaders are VODKA's work: 111 `.hlsl` sources in VODKA v0.9.1 (commit
`b97d1a94dc5a3dd8f063efb51b03c734fbf9af59`, GPL-3.0-or-later), compiled by VODKA's own build script. They are
not GozVI's.

Their headers are candid about how they were written, counted one row per file:

- 71 mention decompilation,
- 38 state that a translated program was "turned into HLSL",
- 86 reference "the translation" of the console program they replace,
- 11 call themselves hand-written,
- 24 carry no origin note at all.

A file can appear in more than one of those counts.

That means a large part of the pack starts from a decompiled translation of the title's own console shader
programs. Whether that makes them derivative works of the title is a legal question this project does not answer
by assertion; it is recorded as an open question for a lawyer, and it is the reason no pack is conveyed. Building
a shader on your own machine for your own use is a different act from shipping a binary to other people, and this
project takes the second act seriously.

## So what do you get instead

- **Every GozVI archive**: the tooling, the launcher UI, the configuration model and the documentation — and no
  shader pack.
- **No optional pack is published.** If one is ever published it will be a separate download carrying VODKA's
  attribution, its commit, the derivation note above stated on the pack itself, and a pointer to VODKA's
  corresponding source. It does not exist today, in any archive or download, and it is held until the legal
  question above is answered. Until then, a pack comes from you — see below.

What GozVI does ship is the bookkeeping: its inventory records 97 replacement programs, the 98 compiled shader
files built from them (one is an nvidia-od variant) and 86 sidecars, and its translator writes the manifest that
tells LMB's launcher which files a pack put there. The compiled files are generated output, excluded from source
control and from every archive for exactly that reason: never committed, never conveyed.

## Building the pack yourself

You do not have to take anyone's pack. VODKA is free software; its shaders ship as source and its own build
compiles them:

```
git clone https://git.gtahub.st/skuza/vodka.git
cd vodka && git checkout v0.9.1
cargo build            # compiles the replacement shaders; -j 1 serialises the four DXC workers
```

VODKA's own README says to keep the resulting `shader-replace` folder beside VODKA's executable, and that
`LARP_SHADER_REPLACE` can point at a compiled shader folder you keep elsewhere.

GozVI's translator reads a compiled replacement folder and the sidecars beside it, proves each file is something
LMB's loader accepts, and writes the ownership manifest its launcher expects — the same folder
`gozvi_verify run --replace <folder>` takes.

## What is never in an archive

No game files, no game assets, no Rockstar artwork, no fonts, no GDK/SDK or vendor redistributables, and no
upstream runtime DLLs. VODKA and LarpMoreBetter each bring their own runtime components; a pack is shaders and
sidecars only.

*GozVI is an independent compatibility-research project. It is not affiliated with, endorsed by, or sponsored by
Rockstar Games or Take-Two Interactive. You must supply your own copy of the title. Full terms: `LICENSE`.
Full attribution: the four lines under Licence and attribution in this archive's README.*
