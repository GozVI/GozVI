# GozVI shader bridge — upstream 0.9.1 shader pack into base 0.8.1

Thread IMP-56. Everything below was measured on the two shipped builds staged under
`project-all-sessions/GTA GozVI/` and on the live installs read-only. Nothing in either
build was modified. Artefacts in this folder:

| file | what it is |
|---|---|
| `inventory.json` | every upstream layer shader: hash, stage, size, sha256, DXIL container, parsed sidecar metadata, tier |
| `translate.py` | the converter (parse → validate → emit `MANIFEST.json` + staged payload, `--check` mode) |
| `out/MANIFEST.json` | the populated ledger for the base project, 97 entries |
| `out/shader-replace/` | the payload staged exactly as the base project's `bin/shader-replace/` wants it (98 `.dxil` + 86 sidecars) |

---

## 0. Headline, before the details

1. **The 98-shader port is not a format translation.** Both projects load the *same folder contract*:
   `<16 hex>.<stage>.dxil` plus optional `.views/.interface/.cbvs/.srvs/.tsrvs/.tuavs` sidecars, plus an
   optional `nvidia-od/` variant folder. I proved the base project's runtime has that loader by reading its strings;
   I proved it does **not** read `MANIFEST.json` (that file appears nowhere in `bin/larp.exe`). The
   manifest is the *launcher's* ownership ledger. So the bridge is a verified file copy plus one JSON.
2. **It ran clean: 97 programs, 0 blocked, 87 portable, 10 need eyeballs in game.** See §3.
3. **But it is the second route, not the first.** The upstream layer's look comes from ReShade-level addons, and the base project's
   launcher already supports exactly that pattern. §1 says do that first — it is a five-minute copy.

---

## 1. Fast route first: the ReShade addon path (do this before touching shaders)

### 1.1 What is actually driving the upstream layer's look

Read from the live upstream install, not assumed:

| artefact | evidence |
|---|---|
| `dxgi.dll` (5,593,088 B) = ReShade **6.8.0.23** | `ReShade.log`: `Initializing crosire's ReShade version '6.8.0.23' (64-bit) loaded from '[user]\AppData\Local\vodka\dxgi.dll' into '...\vodka.exe'` |
| `dlss5-nr.addon64` (25,754,112 B) = RenoDX **DLSS5 NR v15.6.80** | `ReShade.log`: `Registered add-on "DLSS5 NR" v15.6.80.3000 using ReShade API version 18`, and `NR-HOST v1 event=build version=v15.6.80 ... built=2026-12-22` |
| `renodx-mfgunlock.addon64` (12,398,080 B) = RenoDX multi-frame-gen unlock | present next to the exe; ReShade's addon scan picks up both (`Searching for add-ons (*.addon, *.addon64) in '...\vodka'`) |
| `ReShade.ini` with `[RenoDX.DLSS5]` (`NRPreset=2`, `NRStyle=1`, `NRPasses=1`, `NRVramBuffering=1`, …) and `[ADDON] DisabledAddons=Generic Depth, Effect Runtime Sync` | the addon's stored configuration — this is the *shape* of the look, and it travels with the ini |

The ReShade addon scan is relative to the folder the proxy DLL sits in — the same folder as the game
executable. That is the whole reason this port is easy: for the base project that folder is `bin\`.

### 1.2 the base project already has first-class support for it

Strings inside `larp-launcher.exe` (proved, not guessed):

- the mod router accepts `.addon64` on drag-and-drop: `Drop .zip, .luau, .lua, .asi, .dll, .addon64, ReShade preset .ini, or RAGE9 stream assets.`
- it owns the proxy slot: `bin/dxgi.dll`, `bin/d3d12.dll`, `bin\dxgi.dll is already in use`, `installed ReShade as safe alias bin\d3d12.dll`
- it patches the addon switch: `bin/ReShade.ini` → `LoadFromDllMain=`
- it has a doctor check for the half-configured state: `mods.addon_needs_reshade` →
  *"ReShade add-on needs ReShade DX12 — Drop ReShade's dxgi.dll (or d3d12.dll) onto the launcher so your .addon64 add-on can load."*

### 1.3 What to copy where

From `%LOCALAPPDATA%\vodka\` → into the base project's install, `bin\`:

| from | to | required |
|---|---|---|
| `dxgi.dll` | `bin\dxgi.dll` | yes — or `bin\d3d12.dll` if `dxgi.dll` is taken (§1.4) |
| `dlss5-nr.addon64` | `bin\dlss5-nr.addon64` | yes — this is the look |
| `renodx-mfgunlock.addon64` | `bin\` | only if you want RenoDX's MFG unlock instead of the base project's (§1.4) |
| `ReShade.ini` | merge into `bin\ReShade.ini` | yes — the `[RenoDX.DLSS5]`, `[ADDON] DisabledAddons`, `[INPUT]` keys |
| `dlss\nvngx_dlss.dll` | `bin\dlss\nvngx_dlss.dll` | likely: The base project's `bin\dlss\` ships only `nvngx_dlssd.dll`; the upstream layer ships both |

### 1.4 The three real conflicts

1. **Proxy slot.** The base project's own router prefers `bin\dxgi.dll` but knows the alias: *"Moving ReShade from
   bin\dxgi.dll to bin\d3d12.dll avoids PandaMart phone freezes and OptiScaler clashes."* If any other
   proxy already owns `bin\dxgi.dll`, use `bin\d3d12.dll` and rename nothing else.
2. **MFG unlocker pairing.** The base project has a built-in one (`settings.mfg_unlocker`, DLLs in `bin\mfg\` —
   *"No MFG Unlocker DLL found in bin\mfg"*). RenoDX's `renodx-mfgunlock.addon64` does the same job from
   the ReShade side. The base project's router warns about the shape of this conflict generally: *"Two MFG proxies
   installed. Keep one DLL to avoid loading both."* Pick one — the base project's, or RenoDX's with the base project's set to Auto/off.
   Do not run both and then blame the shaders.
3. **`ReShade.ini` ownership.** The launcher rewrites `bin\ReShade.ini` when it installs ReShade (to set
   `[ADDON] LoadFromDllMain=`). So install the addons/ReShade **through the launcher first**, then merge
   The upstream layer's `[RenoDX.DLSS5]` / `[RenoDX.MFGUnlock]` / `DisabledAddons` keys in. Copying the upstream layer's whole
   `ReShade.ini` over the base project's can silently drop the `LoadFromDllMain` switch and the addons then never load
   — which is precisely the state the base project's doctor is built to catch.

### 1.5 Five-minute manual procedure

1. Close the game and the base project's launcher.
2. `mkdir <the base project>\bin\` if needed; copy `dlss5-nr.addon64` into `<the base project>\bin\`.
3. Copy `dxgi.dll` to `<the base project>\bin\dxgi.dll`. If that file exists and is not ReShade, copy it to
   `<the base project>\bin\d3d12.dll` instead.
4. If `<the base project>\bin\ReShade.ini` exists, add the `[RenoDX.DLSS5]` and `[RenoDX.MFGUnlock]` sections from
   The upstream layer's, and set `[ADDON] DisabledAddons=Generic Depth, Effect Runtime Sync`. Ensure the `[ADDON]`
   section contains `LoadFromDllMain=1`. If the file does not exist, copy the upstream layer's and add
   `LoadFromDllMain=1` to `[ADDON]`.
5. Copy `nvngx_dlss.dll` into `<the base project>\bin\dlss\` if it is missing.
6. Launch the base project, confirm the ReShade overlay opens (`Home`), confirm "DLSS5 NR" is listed as a loaded addon,
   confirm the look, then run the IMP-47 parity harness for the fps/VRAM numbers.

Cheaper equivalent: drag the two `.addon64` files and the ReShade proxy onto the launcher and let its
router place them, then fix up `ReShade.ini` per step 4.

### 1.6 Honest limits of this route

- **Proved:** ReShade 6.8.0.23 and both RenoDX addons load into the upstream layer's process; the base project's launcher and doctor
  support the same addon slot; the upstream layer runs its ReShade stack *and* a 97-shader replacement pack at the same
  time, so the two mechanisms are not mutually exclusive.
- **Not proved (needs a run):** that the visual result matches the upstream layer frame-for-frame. The upstream layer's own
  `settings.ini` has `neural_rendering` off, so the DLSS5 look really is the addon's — but base 0.8.1 also
  ships *native* DLSS-NR hooks (`dlss_nr`, `bin\dlssnr\`, `nvngx_dlssnr.dll`), and two NR implementations
  driving one NGX context is exactly the kind of thing that either composes or fights. Check the DLSS-NR
  settings in the base project are Off before judging the addon's output.
- **Rank:** if this gives the look, it is 90 % of the merge's value in 5 minutes and the shader port drops
  to stage two. It does **not** give you the upstream layer's per-program fixes (striped car paint, decal placement,
  shadow-tile correctness) — those are shader-side and live in §3–§5.

---

## 2. What a base-project `MANIFEST.json` entry is — proved vs inferred

The shipped file is the whole schema skeleton:

```json
{"schema": 1, "release": "0.8.1", "version": "0.8.1", "compat_version": "v0.8.1", "files": {}}
```

Everything below comes from `bin/larp.exe` and `larp-launcher.exe` string tables plus the shipped files.

| claim | status | evidence |
|---|---|---|
| `schema` is an integer, currently `1` | **proved** (shipped file) | `bin/shader-replace/MANIFEST.json` |
| `release` and `version` are strings of the producing release | **proved** | shipped file; launcher references the same names adjacent: `releaseversioncompat_version` |
| `compat_version` is the `v`-prefixed release family and is **checked** | **proved** | launcher: `bin/shader-replace/MANIFEST.json targets '` … `' instead of '` — i.e. a mismatch is reported, not ignored |
| `files` is a JSON **object** and is required | **proved** | launcher: `bin/shader-replace/MANIFEST.json is missing a 'files' object.` |
| `files` is **keyed by the `.dxil` file name** | **proved** | launcher counts `.dxil` files present on disk that the ledger does not name: `Found … unlisted .dxil file(s) in bin/shader-replace (e.g. ` |
| a pack may ship `.dxil` files with no manifest at all, it just gets flagged | **proved** | `Found … .dxil shader override(s) without a MANIFEST.json (likely left over from an older release).` |
| the **runtime** (`bin/larp.exe`) never opens `MANIFEST.json` | **proved** | the string `MANIFEST.json` does not occur in `bin/larp.exe` at all (the only manifest-ish hits are `VICMAN1` translation manifests and `gpu/snapshots/manifest.json`); `compat_version` is absent too |
| the ledger's purpose is stale-pack quarantine | **inferred** (strong) | README: *"quarantines any stale shaders from older releases"*; launcher siblings `shader-replace.old-`, `shader-replace.displaced-`, `Quarantined stale shader-replace to` |
| `files` **values** | **inferred — not proved** | nothing in the launcher's strings mentions a digest for these entries; observed behaviour needs only the key set. This script defaults to a sha256 hex string per entry (`--files-shape sha256`) and can emit `{"sha256","bytes","stage","sidecars"}` objects (`--files-shape object`). If the launcher ever rejects the ledger as invalid JSON, flip the flag — that is the one open variable |

Practical consequence: the manifest is **bookkeeping, not a load descriptor**. Getting it slightly wrong
costs you a warning or a quarantine, not a silently wrong render. The payload is what matters.

Runtime-side contract (also proved from `bin/larp.exe` strings, module `crates/larp-gpu/src/shader_replace.rs`):
file name must be `<16 lower-case hex digits>.<vertex|pixel|compute|mesh>.dxil`; sidecars are optional;
`nvidia-od/` is an optional variant folder; a replacement whose name is not that shape is dropped
(`shader replacements: left out, its name gives no program hash`).

---

## 3. Coverage — the real run

`python translate.py --check` on `Vodka/Build-0.9.1/shader-replace`:

```
MANIFEST shape
  schema          ok
  release         ok
  version         ok
  compat_version  ok
  files           ok

coverage
  programs            97
  dxil files          98 (1 variant copy alongside the program)
  staged variants     ['nvidia-od/191ecaed66eea3b1.compute.dxil']
  listed in manifest  97
  portable            87
  needs hand work     10
  blocked             0
  loadable            100.0%  (nothing in the set is refused by the base project's loader)
  by stage            {'pixel': 3, 'compute': 94}
  with sidecars       {'views': 64, 'interface': 6, 'cbvs': 4, 'srvs': 4, 'tsrvs': 4, 'tuavs': 4}

verdict: PASS
```

**The brief said 98 shaders; the number is 98 `.dxil` files = 97 programs.** 94 compute + 3 pixel, plus one
`nvidia-od/191ecaed66eea3b1.compute.dxil` variant of a program already in the set. 86 sidecar files
(64 `.views`, 6 `.interface`, 4 each of `.cbvs/.srvs/.tsrvs/.tuavs`). 28 programs carry no sidecars at all.

Every one of the 98 containers parses identically: `DXBC`, chunk set
`SFI0 ISG1 OSG1 PSV0 HASH DXIL`, **DXIL 1.6 → Shader Model 6.6**, no compression, no RDAT. That uniformity
is why the port is mechanical.

The 10 that get a hand-work flag (they still load — the flag means *verify in game*, not *refused*):

| shader | why it is flagged |
|---|---|
| `002e93a6cc2aa355`, `07c93bfb77fecebb`, `0e64f14fae060d04`, `96ccb14ef981fd85`, `dbdbf36298727135` | ship a `.interface` **and** ask for the heap copy of a structure view. The console program does not translate, so the bindings are authored against the upstream layer's console layout (1 user-data group base, the strides pool, 1–2 literal samplers) and must line up with what the base project's translator lays out for the same console hash |
| `e4a9f58e3acfcf7b` | ships a `.interface` (1 group base, strides, 1 sampler) |
| `7c649c422f6208e4`, `c3f65a5eb6b8cbb3`, `d4f7cbbbf181e452` | pixel programs: The base project carries a signature guard the upstream layer of this era does not (`LARP_REPLACE_SIG_GUARD`, `OSG1/ISG1/PSG1`), and these replacements must agree with the translation's signature |
| `191ecaed66eea3b1` | carries the `nvidia-od` variant; only used on NVIDIA Blackwell with driver 616–620 |

The 87 "portable" ones are compute programs with at most a `.views` structure-view declaration — a
straight drop.

---

## 4. Stage compatibility and fork-specific features

### 4.1 Loader feature parity (strings in both executables)

| loader capability | upstream 0.9.1 | base 0.8.1 |
|---|---|---|
| `shader_replace.rs` module | yes (19 refs) | yes (36 refs) |
| structure views (`.views`) | yes | yes |
| heap structures (`heap` line) | yes | yes |
| `.interface` (user data / strides / literal samplers) | yes | yes |
| `.cbvs/.srvs/.tsrvs/.tuavs` table sidecars | yes | yes |
| `nvidia-od/` variant folder | yes | yes |
| `packed_shifts.txt` / `quad_fallback.txt` / `v1_table_abi.txt` override lists | **no** | yes |
| `LARP_REPLACE_SIG_GUARD` (OSG1/ISG1/PSG1 check) | **no** | yes |
| `sm 6.10wide` path | no | yes |
| `LARP_SHADER_REPLACE_NVIDIA` per-adapter control | no | yes |

Reading: **base 0.8.1 is the stricter, newer-featured loader.** Nothing in the upstream layer's pack needs a capability
The base project lacks. The optional `.txt` lists are ignored for replacements that have structure views, heap
structures or an interface (the base project's own message), which covers all 64 `.views` shaders here.

### 4.2 What is the upstream layer-only, and what it costs

- **Nothing structural.** The pack uses only sidecar vocabulary both loaders share.
- **Behaviour, not format:** The upstream layer's exe *embeds* the sidecar text for four hashes
  (`2dc364df5d3278b8`, `34fb51b8a0312e82`, `940c2635dc1312f4`, `f0c91b4d2578f5bf`) as compiled-in
  defaults, and names `191ecaed66eea3b1` for its Blackwell-616-620 fallback and `a1bf269d5b19f025`
  (CS_SortRayTiles family). Those per-hash policy hooks do not exist in the base project. The *files* port fine; the
  *special cases around them* have to be re-expressed as config.
- **`1f1fbd86759b3da2`** is the HDR/vignette composite exclusion, and it collides conceptually with the
  addon route: The base project's message is *"shader replacements: composites the native HDR and vignette join owns are
  left to it, so the F10 HDR and vignette settings apply"*. The upstream layer ships and runs this shader **alongside**
  RenoDX, so the combination is known-good on the upstream layer — but on the base project it must be tested *with the addon path on*,
  not in isolation.
- **Ray Reconstruction / raw reflections:** present in *both* binaries (`Ray Reconstruction` 29 refs the upstream layer /
  35 the base project, `LARP_RR_*` 35 / 51). The pack itself carries no RR-only sidecar vocabulary, so RR guides are not
  a blocker for the shader port. They are a *runtime feature* question for the config merge (IMP-52's
  territory), not a shader-port question.

---

## 5. Ordered list of what must land first

1. **Addon route** (§1) — 5 minutes, reversible, likely carries the look. Decide the MFG pairing here.
2. **The payload + ledger** (`out/shader-replace/` ≈ `bin\shader-replace\`) — drop-in, reversible,
   zero conflicts with §1.
3. **`nvidia-od` policy** — keep `nvidia-od/191ecaed66eea3b1.compute.dxil` and set
   `LARP_NVIDIA_SHADOW_REPLACE=auto`; without it, Blackwell 616–620 users get the compiler OOM the variant
   exists to dodge.
4. **The 6 `.interface` shaders** — first in-game check, because they are the ones whose bindings are
   authored by hand against the console layout. A miss here is a black or corrupted pass, not a crash.
5. **The 3 pixel shaders** — watch for `shader replacement refused: signature component type or mask differs
   from active translator (OSG1/ISG1/PSG1)`. If that appears, the replacement is simply skipped and the
   translation is used: graceful, and the base project's log names it.
6. **`1f1fbd86759b3da2` + HDR/vignette with the addon stack on** — the one interaction that can look
   right in isolation and wrong in combination.
7. **Everything else** (87 compute shaders with at most a structure view) — bulk copy, expect no drama.

---

## 6. Verdict

**The bridge works, and it is cheaper than the brief assumed.** Not a recompile, not a format translation:
The base project's loader was already built to read this exact folder, with a *superset* of the sidecar features the upstream layer's
pack uses. The converter produces a 97-entry ledger and a staged payload that validates against the only
shape the launcher can prove, with 0 blocked programs and 100 % loadable.

Three honest caveats, in order of how likely they are to bite:

1. **The manifest's `files` value shape is inferred, not proved.** Keys are proved to matter; values are
   not. A wrong value shape shows up as `MANIFEST.json is invalid JSON` in the launcher, not as a bad
   render, so it is cheap to fix — `--files-shape object` is the other candidate.
2. **The 10 flagged shaders are where the merge can be visually wrong while loading perfectly.** Six
   interfaces and three pixel signature guards are the per-shader hand work; nothing in the pack is
   fundamentally incompatible.
3. **The look may arrive without any of this.** If the addon route reproduces the upstream layer's image on the base project, then
   the 98-shader port is about the upstream layer's *correctness* fixes (decals, car paint, shadows, rain), not about
   its look — and that changes which of the two stages deserves the effort. Test that first.
