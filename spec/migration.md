# GozVI config migration map

How every setting the two forks ship today maps into the one `gozvi.toml`, where the two
disagree, and what a GozVI build must keep doing at the process boundary so a fork's existing
setup and muscle memory survive the merge.

Sources for every row (read-only, nothing here is guessed):

- upstream 0.9.1 — `README.md`, `CHANGELOG.md`, the live install's
  `%LOCALAPPDATA%\vodka\data\7952987A\settings.ini` (113 keys with their own commentary) and
  `%LOCALAPPDATA%\vodka\bindings.ini`.
- base 0.8.1 — `README.txt`, `bin/version.json`, `bin/presets/{classic,default,vodka}.ini`, and the
  run-v1 manifest embedded in `bin/larp-launcher.exe`: 154 option keys with their validation
  regexes, 65 shipped defaults, 52 key → `LARP_*` mappings and a 107-name passthrough table.

Two keys in this document are marked *(unverified spelling)*: The base project's own file spelling for
`frame_generation` is not visible in the binary, so the shared engine spelling is used.

## 1. What GozVI owns

| File | Who writes it | Who reads it |
| --- | --- | --- |
| `gozvi.toml` | the person, the launcher, the in-game menu | the launcher, then the runtime at start-up |
| `settings.ini` | GozVI, into the active data directory | a upstream-derived runtime |
| `lmb.toml` | GozVI, beside the launcher | an base-derived runtime |
| environment | GozVI, for direct `exe` launches and for the child process | either runtime |

`gozvi.toml` is the only file a person edits. The other two are generated from it at launch by
`migrate.py` (which is what the launcher does internally), so no setting can drift between the two
renderers. Schema: **256 keys** — 154 modelled across `[runtime] [graphics] [frame] [memory]
[shaders] [input] [mods] [compat]`, 102 under `[graphics.title]` (81 canonical title ids plus the 21
newer-schema aliases), plus `[profiles.*]` and `[overrides]`. Every key also carries a `tier`
(basic/advanced), a `group`, a `maturity` mark and, where one exists, its aliases (§7-§10).

## 2. Precedence

1. `[overrides]` — raw `LARP_*` entries, exported last, never validated beyond the name.
2. `gozvi.toml` section keys (which include whatever a quality preset wrote into them, §8).
3. `[profiles.<name>]` — layered over the sections, key by key (`profile` picks one).
4. Inherited environment — only when `runtime.clear_inherited_env = false`.
5. Aliases (§10) are accepted wherever a canonical key is, and never outrank it.

## 3. Where each project keeps the same setting today

| Concept | upstream 0.9.1 | base 0.8.1 | GozVI |
| --- | --- | --- | --- |
| Layer options | `settings.ini` `[picture]` (31 keys) | `lmb.toml` `[graphics]` / `[display]` / `[controls]` | `[graphics]`, `[frame]`, `[memory]`, `[shaders]`, `[input]`, `[mods]` |
| Title quality | `settings.ini` `[untested]` (82 keys) | `lmb.toml` `[graphics.game]` | `[graphics.title]` |
| Key bindings | `bindings.ini`, flat, hot-reloaded | `[controls]` prefixed keys + `controls.bindings.*`, presets in `bin/presets/*.ini` | `[input]` + `[input.buttons]` + `[input.actions]` |
| Raw env escape hatch | set the variable by hand before the launcher | `[overrides]` in `lmb.toml` | `[overrides]` |
| Runtime handshake | launcher sets env, then starts `vodka.exe` | `lmb.toml` + env, then `bin/larp.exe` | same variable set, either runtime |
| Frame rate | `settings.ini` `[picture]` `frame_rate`, `LARP_FRAME_RATE` wins | `lmb.toml` `display.frame_rate` + `LARP_FRAME_PACING_FPS` for pacing | `frame.rate` (cap) + `frame.pacing_fps` (pacing target) |

**The documented data path is not where the settings are.** The upstream layer's README says data and cache
default to `%LOCALAPPDATA%\larp\data` and `%LOCALAPPDATA%\larp\cache`, but the live install keeps
its data, cache and `settings.ini` under `%LOCALAPPDATA%odka\data\<title_id>\`. The two forks
already write into each other's tree, so any "apply settings" path has to resolve the real location
(`vodka.exe config` prints the active paths, and a `data\` or `cache\` folder beside the executable
beats both answers) instead of trusting the documented default. `runtime.data_dir` exists for exactly
this: set it once and the ambiguity is gone.

## 4. Conflicts resolved, and why

1. **Frame pacing.** The upstream layer: one boolean (`LARP_FRAME_PACING=0` turns smooth pacing off; on by
   default, adds a little input delay). The base project: `frame_pacing = smooth | static | cap`, shipped as
   `cap`. GozVI keeps `off | smooth | static` and drops `cap`, because in the base project `cap` means "let the
   frame-rate cap do the pacing", which GozVI already expresses as `frame.rate` plus
   `pacing = "off"`. `migrate.py` converts `cap` → `off` and says so. The upstream layer's boolean maps to
   `smooth`/`off`.
2. **Aim sensitivity scale.** The same idea in both projects, but the upstream layer's live install runs
   `Sensitivity = 0.135` and the base project's presets ship `sensitivity = 1.000`. There is no defensible
   conversion factor, so GozVI keeps one number (`input.sensitivity`, default `1.0`) and
   `migrate.py` carries the upstream layer's value verbatim with a warning to re-tune once. Inventing a scaling
   multiplier would silently change how the game aims.
3. **Frame generation.** The upstream layer has one multiplier (`off | 2x | 3x | 4x`) plus a generator choice.
   The base project splits it into `graphics.frame_generation`, a separate `fg_multiplier`, `mvfg`, and
   `xess_fg`. GozVI keeps the upstream layer's shape (`frame.generation`, `frame.generator`) and adds
   `frame.xess_fg` for the Intel path, because a single multiplier is what both runtimes ultimately
   consume.
4. **`LARP_MFG_UNLOCKER` means two things.** The upstream layer uses it as a **DLL path**
   (`$env:LARP_MFG_UNLOCKER = ...\MFGUnlocker.dll`); the base project uses it as a **switch**
   (`auto | on | off`). GozVI splits it: `frame.mfg_unlocker` (switch) and
   `frame.mfg_unlocker_dll` (path, exported as `LARP_MFG_UNLOCKER_DLL`, which the base project already reads).
5. **`LARP_SHADER_REPLACE` means two things.** The upstream layer: a folder path to a compiled shader set
   (`LARP_SHADER_REPLACE=...`). The base project: `auto | on | off`. GozVI splits it into
   `shaders.replace` (switch) and `shaders.replace_dir` (path). Export rule: when `replace_dir` is
   set the path is exported, otherwise `1`/`0`.
6. **Where the title's quality keys live.** Same engine setting ids, two homes: The upstream layer
   `settings.ini [untested]`, the base project `lmb.toml [graphics.game]`. GozVI adopts `[graphics.title]` and
   writes each runtime's native home from it. Adopting either project's own location would have meant
   one renderer writing into the other's file for no gain.
7. **HDR defaults and HDR knobs.** The upstream layer's `hdr` defaults to "leave the title's value" (this
   install runs `on`) and it exposes the title's own `hdr_peak_brightness`, `hdr_black_level`,
   `hdr_brightness` plus `hdr_paper_white`. The base project ships `hdr = off` with `hdr_auto = on` and adds
   `hdr_tonemap` / `hdr_max_nits`. GozVI keeps all of them: `graphics.hdr` (schema default `default`, the example pins `on`; see §13),
   `hdr_auto`, `hdr_paper_white`, `hdr_max_nits`, `hdr_tonemap`, and the three title keys
   `hdr_peak_brightness` / `hdr_black_level` / `hdr_brightness`.
8. **Reflex values.** The upstream layer: `off | on | boost`. The base project: `reflex2 = off | native | ngx | on`. GozVI
   keeps the upstream layer's four values because `boost` is a real behaviour (card held at its highest clock);
   The base project's `native`/`ngx` name which backend drives Reflex and are listed in §13 as an open gap rather
   than silently collapsed into `on`.
9. **Vsync.** The base project has `display.vsync` and `display.no_tearing`. The upstream layer has neither, only the title's
   `sync_interval` (1–4) and `frame_warp`. GozVI keeps all three as separate keys, because they
   act at different layers: swap interval (title), vsync (presentation), tearing-free presentation
   (driver).
10. **Keyboard/mouse default.** The upstream layer is a mouse-and-keyboard layer first — `bindings.ini` is
    always live. The base project ships `kbm_controls = off`. GozVI defaults `input.keyboard_mouse = true`
    (the upstream layer's stance) and `migrate.py` carries the base project's `off` through if that is what the file says.
11. **Frame warp.** The upstream layer ships `frame_warp = on`, the base project `frame_warp = off`. GozVI defaults `off`:
    it is frame-generation extrapolation, and both projects agree it is the riskier half.
12. **Environment clearing.** The upstream layer's Windows launcher **clears** six documented `LARP_*`
    variables before launch so a stale shell value cannot beat the saved setting; the base project's does not.
    GozVI reproduces the upstream layer's behaviour (`runtime.clear_inherited_env`, default `true`) because
    otherwise a forgotten `LARP_FRAME_PACING=0` in a shell profile silently wins over the file.
    See §6.
13. **VRAM budgeting.** The base project exposes `card_budget` (MiB) and `vram_limit` (percent); the upstream layer sizes its
    heaps from the card and exposes neither. GozVI keeps both (`memory.card_budget`,
    `memory.vram_limit`) and defaults them to "runtime decides", so upstream-derived behaviour is the
    default and the base project users can still cap.
14. **Frame-rate cap vs pacing target.** The upstream layer has one frame-rate key (`frame_rate` in
    `settings.ini`, overridden by `LARP_FRAME_RATE`). The base project keeps a title cap
    (`display.frame_rate`) **and** a separate pacing target (`LARP_FRAME_PACING_FPS`, whose
    `pacing_fps` ships as `auto`). They are not the same thing: the cap limits presented frames,
    the pacing target is where the pacing logic aims inside that cap. GozVI keeps them apart as
    `frame.rate` and `frame.pacing_fps`; collapsing them would silently retime the title. GozVI
    additionally adds `frame.lock_frame_rate` (the cap is authoritative and the launcher may not
    substitute auto/panel values) and `frame.desired_frame_rate` (the title's `desired_fps` slot,
    which has **no reader in either project** — see §13).
15. **Bindings file shape.** The upstream layer's `bindings.ini` is flat with hot-reload and live hotkeys
    (`F5` mode, `F6` cursor lock, `F8` auto-center, `[`/`]` aim sensitivity). The base project stores bindings
    under `[controls]` with `bindings.`-prefixed keys and ships three presets
    (`classic`, `default`, `vodka`). GozVI normalises both into `[input]` scalars plus
    `[input.buttons]` / `[input.actions]` tables and writes each runtime's own shape back.

## 5. Defaults where the two forks disagree

| Setting | upstream 0.9.1 | base 0.8.1 | GozVI | Note |
| --- | --- | --- | --- | --- |
| Frame pacing | on (`smooth`) | `cap` | `smooth` | §4.1; the cap itself is `frame.rate` |
| Frame generation | whatever settings.ini holds (`4x` in this install) | no single key (`frame_generation` + multiplier + backend) | `2x` shipped, `4x` in the example | `2x` works on every card; 3x/4x need the MFG Unlocker. The example mirrors this install's `4x`. |
| HDR | "default" = title's own value (`on` in this install) | `off`, with `hdr_auto = on` | `default` (title's own) | shipped default stays conservative; the example profile pins `on` because that install runs HDR |
| DLSS preset | driver decides | `k` | `k` | a named preset is reproducible |
| Keyboard and mouse | always on | `kbm_controls = off` | `on` | §4.10 |
| Frame warp | `on` | `off` | `off` | §4.11 |
| Vignette / depth of field / dark edges / aim vignette / heat haze | documented `on` (this install has several `off`) | `on` | `on` | the install's `off` values are carried, not adopted as defaults |
| VRAM cap | none | `vram_limit = menu` (ask in the menu) | `off` | §4.13 |
| Resolution | launcher choice, `Auto` | `display.resolution = default` | `auto` | 16:9 output, so ultrawide fixes stay off |
| Shader replacement | 98 hand-written `.dxil` files shipped, loaded automatically | `shader_replace = auto` with an **empty** `MANIFEST.json` | `auto` | the merge's main graphics win: ship the upstream layer's shader set under the base project's loader |
| Tree tessellation | `off` | `off` (launcher warns if carried over as `on`) | `off` | both agree |
| View distance | title key `lod_scale` (`default`) | `view_distance = 1.00` | `1.0` | The base project's multiplier drives the same title scope |
| Reflex | `boost` in this install, `on` by default | `reflex2 = off` | `on` | §4.8 |
| Frame-rate cap | whatever `settings.ini` holds (`120` here); the shipped comment admits only `20/30/40/60` | `display.frame_rate = "menu"` | `120`, with presets 30/60/120/240/360/480/600/720 and 0 = uncapped | the comment is stale, not the engine — see §4.14 |
| Upscaler / mode / sharpening | `dlss`, `quality`, `0.8`, sharpener `default` | same keys under `[graphics]` | `dlss`, `quality`, `0.8`, `default` | the example mirrors this install exactly |

## 6. The `LARP_*` compatibility layer

Both runtimes are configured by environment variables at process start. That list is the real API
of the merge: a GozVI build that renames, drops or repurposes one of these breaks drop-in
behaviour, and a build that lets a stale one through breaks reproducibility. Three rules, all
machine-readable in the schema under `x-gozvi`.

### 6.1 Variables GozVI itself exports

111 of the 150 modelled keys carry an `x-env`, so they are exported for both runtimes. Booleans
export `1`/`0`, numbers as decimal text, everything else verbatim; `[overrides]` entries are
exported last so they win. `python migrate.py env gozvi.toml` prints the exact block:

```powershell
$env:LARP_DATA_DIR = "$env:LOCALAPPDATA\larp\data"
$env:LARP_CACHE_DIR = "$env:LOCALAPPDATA\larp\cache"
$env:LARP_DLSS_PATH = "dlss"
...
$env:LARP_RR_HOLD_FRAMES = "8"          # from [overrides]
```

### 6.2 The six variables the upstream layer's launcher clears

`LARP_FRAME_PACING`, `LARP_HDR_PAPER_WHITE`, `LARP_RR_RAW`, `LARP_ANISO_16`,
`LARP_FULL_REFLECTIONS`, `LARP_SECONDARY_MIP_BIAS`.

The upstream layer documents each of these as "while set, the variable wins, but the Windows launcher clears
it". GozVI keeps that contract (`runtime.clear_inherited_env = true`): it clears exactly these six
before exporting its own values, so `gozvi.toml` is authoritative and a direct `exe` launch still
honours them. Setting the flag to `false` restores "shell wins", and the validator warns when you
do.

### 6.3 The 140 names that must pass through untouched

Union of the 107 names the base project's launcher hands straight through (its run-v1 `inherit` table) and the
33 `LARP_*` names the upstream layer's README documents for troubleshooting. GozVI must accept, forward and
never clear, rewrite or reject any of them — including the ones it does not model. This is the
safety valve that keeps every `LARP_*` trick from either project working on day one.

```text
LARP_ADAPTIVE_MIP_LIMITS LARP_ANISO_16 LARP_ASYNC_RESIDENT LARP_AUDIO_LOGICAL_CAP LARP_AUDIO_MIXER_DEMOTE
LARP_AUDIO_PACER_HIRES LARP_AUDIO_PRIO LARP_AUDIO_SPATIAL_PCM LARP_AUDIO_TELEMETRY LARP_AUDIO_TIMING
LARP_BG_ECORES LARP_BOOST_CAP LARP_BUDGET_ZERO_AT_CLOSE LARP_BUFFER_SEQ_ISOLATE LARP_CACHE_DIR
LARP_CARD_CLOCK LARP_CONTROLS LARP_COPY_MEMO LARP_COPY_SLABS_MB LARP_CORES LARP_CS_SPIN_FLOOR
LARP_D3D12_BG_MODE LARP_DEEP_BARRIERS LARP_DEFERRED_DRAIN LARP_DESC_WAIT_ON_ADDR LARP_DISCARD_ZERO
LARP_DLSS_KEEP_SR LARP_DLSS_RR_SCALE LARP_DOF LARP_DRAW_BORROW_FED LARP_DSTORAGE_BARRIER_PRIO
LARP_DSTORAGE_FAST_EMPTY_PROBE LARP_DSTORAGE_LOW_IO_PRIO LARP_DSTORAGE_SHIELD
LARP_DSTORAGE_SKIP_EMPTY_WAKE LARP_FG_BACKEND LARP_FILL_AT_CLOSE LARP_FIXUP_MISS_REPORT
LARP_FIX_BOUND_SPLIT_RENDER_RES LARP_FRAME_CAP LARP_FRAME_GENERATOR LARP_FRAME_PACING
LARP_FRAME_PACING_FPS LARP_FULL_REFLECTIONS LARP_GPU_UNTILE_SW4KB LARP_GUEST_LARGE_PAGES LARP_HDR
LARP_HDR_AUTO LARP_HDR_MAX_NITS LARP_HDR_PAPER_WHITE LARP_HDR_SHOTS LARP_HDR_TONEMAP
LARP_HDR_VIGNETTE LARP_HELPER_AT_ENTRY LARP_HITCH_MS LARP_HOST_BOUNDED_REAP LARP_HOST_OFFLOCK_PREP
LARP_HOST_RAM_FLOOR_MB LARP_INFLATE_CACHE_MB LARP_IN_WORLD_PIPELINE_WORKERS LARP_JOINWAKE_5DF640
LARP_JOIN_WAKE LARP_KEEP_DRAWN_PIPELINES LARP_KEEP_GRAPHICS_PIPELINES LARP_KEEP_LASTING_PIPELINES
LARP_LAZY_PIPELINES LARP_LIGHTING_SPLIT_4WAY LARP_LOG_HITCH_DETAIL LARP_MAIN_PRIO LARP_MESH_DRAIN
LARP_MFG_UNLOCKER LARP_MFG_UNLOCKER_DLL LARP_MIPS_FAST_EMPTY_DRAIN LARP_MIXED_INPUT
LARP_NATIVE_FENCE_WAIT LARP_OWNED LARP_PACKFILE_CACHE LARP_PAD_PARTIAL_TRIGGER LARP_PHASE_AWARE_SPIN
LARP_PIPELINE_BANNER LARP_PLACE_VALUES LARP_PLANE_MAIN_HEAP LARP_PREWARM_TIER LARP_PSO_IDLE_HYDRATE
LARP_RAM_TRIM LARP_READONLY_EXTENT_CACHE LARP_RECOMP LARP_RECOMP_TUPDATE_OPT LARP_RECORDER_WORKERS
LARP_REFLEX_CPU_SLEEP LARP_REGIONS_SEQLOCK LARP_RESET_TARGET_VIEWS LARP_RESOLUTION LARP_RR_CHECK
LARP_RR_HOLD_FRAMES LARP_RR_IN_ORDER LARP_RR_PREWARM_SR LARP_RR_RAW LARP_RR_SPECULAR_MOTION
LARP_RT_OWN_COMPACTION LARP_S3_FAST_CLEAR LARP_SCRIPT_GUARD LARP_SECONDARY_MIP_BIAS LARP_SENDPREP
LARP_SHADER_DENSE_USER_DATA LARP_SHADER_REPLACE LARP_SHADER_TUNE_JSON LARP_SHED_DXIL
LARP_SKIP_PIPELINES LARP_SLOW_SUBMIT_MS LARP_SMT_POLICY LARP_SNAPSHOT_SCATTER LARP_SNAPSHOT_WIPE
LARP_STACKS_AT_KILL LARP_STREAM_SCORE LARP_STREAM_SPEED_RULE LARP_SUBMIT_PHASE_CLOCKS
LARP_SUBRENDER_CAP LARP_SUBRENDER_UNLOCK_WAKE LARP_SUBRENDER_WORKERS LARP_SYSDEP_EXACT_WAKE
LARP_SYSDEP_LINKED_RECHECK LARP_TABLE_MEMO LARP_TEXEVENTS_OURS_ASYNC LARP_TEXTURE_BIAS
LARP_TEX_UPLOAD_BOUND_MB LARP_THIN_PRIORITY LARP_TITLE_WATCHDOG LARP_TTAS_SPINFIX
LARP_TUPDATE_JOB_TRACE LARP_V2_ALLOC_RECYCLE LARP_V2_BIND_DEDUP LARP_V2_DESC_FAST
LARP_V2_NARROW_RT_BARRIERS LARP_W4_GUEST_READ_FAST LARP_W4_PLACED_SRV_CACHE LARP_W4_STAGE_ELIDE
LARP_WCDEMAND_FAST LARP_WC_KEEP LARP_XMEM_LAZY_COMMIT
```

### 6.4 What a GozVI runtime must never do

- Never rename or repurpose a `LARP_*` name, including the two overloaded ones in §4.4 and §4.5.
- Never export an empty string to mean "off" — both runtimes treat `0`/`off` as off and a missing
  variable as "use the runtime default".
- Never clear a name outside the six in §6.2.
- Never write `settings.ini` or `lmb.toml` while the game is running; both projects reload those files
  and the base project's launcher refuses to save into a running game.
- Never let `gozvi.toml` and the generated file disagree: `gozvi.toml` is the source, the other
  two are output.
- Never treat `LARP_FRAME_RATE` and `LARP_FRAME_PACING_FPS` as one setting. The first caps
  presented frames, the second is the pacing target inside that cap; a build that writes one into
  the other changes the title's timing silently (§4.14).
- Never treat the frame-rate cap as a render rate. It is the presented-frame target: with 4x frame
  generation a 240 cap means the title renders 60 fps and the rest is generated (§8 and the validator's `INFO` line).
- Never write `settings.ini` at the documented default path. The upstream layer's live settings sit under
  `%LOCALAPPDATA%odka\data\<title_id>\settings.ini` while its README documents
  `%LOCALAPPDATA%\larp\data` — resolve the active folder first (see §3).

## 7. Two-tier settings model

Every key carries `x-tier` (`basic` | `advanced`) and `x-group`, as metadata only — no key was
renamed to fit the taxonomy. The launcher's Basic page is `x-tier = basic`, everything else is
Advanced, grouped so related options sit together:

| Group | Covers |
| --- | --- |
| `output` | window mode, monitor, resolution, HDR family, scaling mode, TAA, gamma, ultrawide, overlays |
| `upscaling` | upscaler and its mode/sharpeners, DLSS preset and Neural Rendering, ray reconstruction and raw reflections, anisotropic filtering, texture sharpening, frame generation and the MFG Unlocker |
| `frame-pacing` | the frame-rate cap, lock, desired rate, pacing, Reflex family, vsync, tearing, background cap, swap chain |
| `lighting-shadows` | the title's shadow, GI, ray-tracing, volumetric and reflection quality ids |
| `geometry-streaming` | texture detail, view distance, the whole texture-distance and per-class texture-limit family |
| `world-density` | draw scale, crowd and traffic density, water/tree/grass/vehicle detail |
| `effects` | vignette family, depth of field, motion blur, rain and weather fixes, glass pre-pass, colour filter |
| `memory-budget` | card budget, residency, DXCache, prewarm, streaming, DirectStorage |
| `shaders-pipelines` | replacement shaders, preparation, pipeline workers and retention |
| `cpu-threads` | preload threads, pipeline workers, efficiency-core placement |
| `input`, `mods`, `runtime`, `presets`, `compat` | as named |

The Basic page is exactly this list (from `x-gozvi.basic_keys`): `display_mode`, `resolution`,
`hdr`, `upscaler`, `upscaler_mode`, `quality_preset`, `motion_blur`, `depth_of_field`, `vignette`,
`texture_detail`, and `frame.rate`, `lock_frame_rate`, `generation`, `vsync`.

## 8. The preset contract

`graphics.quality_preset` is one of `performance`, `balanced`, `quality`, `cinematic` or `custom`.
What each name means lives in one place, `x-gozvi.presets.quality.bundles`:

| Preset | Sets |
| --- | --- |
| `performance` | `upscaler_mode = performance`, `texture_detail = 1 level down`, crowd/traffic `75%`, `heat_haze = off`, `generation = 2x` |
| `balanced` | `upscaler_mode = balanced`, `texture_detail = full`, crowd/traffic `100%`, `heat_haze = on`, `generation = 2x` |
| `quality` | `upscaler_mode = quality`, `texture_detail = full`, crowd/traffic `150%`, `heat_haze = on`, `generation = 2x` |
| `cinematic` | `upscaler_mode = native`, `texture_detail = full`, crowd/traffic `150%`, `heat_haze = on`, `generation = off` |

Rules, enforced rather than described:

1. Applying a preset writes every key in its bundle, then sets `quality_preset` to that name.
2. Any manual change to a key that appears in **any** bundle sets `quality_preset = custom`.
3. A file that names a preset but disagrees with its bundle is an **error**, not a silent
   override — that is how a "quality" profile with `upscaler_mode = native` gets caught.
4. The launcher and `python migrate.py apply-preset <name>` both read the same table; neither
   hard-codes a second copy. The example config is `custom` because it is hand-tuned, and the
   `benchmark` profile is left `custom` too.

## 9. Feature maturity

Each key carries `x-maturity` (`supported` | `unverified` | `inert`) and, when it is not
`supported`, an `x-maturity-note` saying why. Evidence from this machine:

| Key | Maturity | Why |
| --- | --- | --- |
| `frame.generation`, `frame.generator` | `unverified` | The install reads `frame_generation = 4x`, yet generation never engages: the driver refuses the MFG Unlocker's `nvngx_dlssg.dll`, so no generated frames are presented. |
| `frame.mfg_unlocker` | `unverified` | The unlocker is installed, but its `nvngx_dlssg.dll` is refused here, so unlocking changes nothing today. |
| `graphics.dlss_nr` | `unverified` | Needs an installed, signed model, and it is mutually exclusive with the MFG Unlocker (the unlocker owns the command-list vtable slots). |
| `frame.desired_frame_rate` | `inert` | No reader in either project; the upstream layer's own comment says so. |
| `graphics.title.texture_quality` | `inert` | Written by the launcher, read by nothing. |
| `graphics.title.graphics_quality_preset` | `inert` | The title's preset number; the upstream layer's comment: "no reader of it was found". |
| `graphics.title.sharpen_intensity` | `inert` | A second sharpening strength with no reader. |

The validator warns whenever an `inert` key is set to something other than its default, so
"it saved, so it must work" cannot happen silently.

Contradictions the validator now refuses outright:

- `generation = 3x | 4x | 5x | 6x` with `frame.mfg_unlocker = "off"` on a vendor generator —
  generation needs the unlocker there. Silent for `frame.generator = "mvfg"`, which reaches the
  same multiplier on any card without it.
- `frame.rate` or `frame.desired_frame_rate` above **720**, the capacity the person stated. 721 is
  an error naming the ceiling; it is never clamped down to 720, in the validator, the migrator, the
  CLI or the launcher. A value between the steps and below the ceiling (137, say) is legal with a
  note, because the steps are the UI's presets, not the range.
- `graphics.dlss_nr = true` with the unlocker not `off` — they are mutually exclusive.
- A named `quality_preset` whose bundled keys disagree with it.

And it warns when `rate × generation` exceeds the assumed panel refresh (`x-gozvi.assumed_panel_hz`,
240), because that combination is only safe if the cap really is the presented-frame target.

## 10. Aliases: the newer larp-lineage settings schema

A newer larp-lineage build writes a 105-key settings schema, and 21 of those keys exist in none of
The base project, the upstream layer or frontier (`runners/issues.json`, issue `runners-001`). A file carried over from such a
build loads today with **no error and 21 silent defaults** — exactly the failure class the spec
exists to prevent.

Ruling and implementation: **the base project's names stay canonical** (the merge base is the base project, so renaming would
churn every upstream diff); the newer names are aliases. On read every alias is accepted and mapped
to its canonical key. On write the canonical name is emitted, plus the alias when
`[compat] emit_alias_keys = true`, so a file GozVI produces also opens correctly in a newer build.
A genuinely unknown key is still a loud error, and an accepted alias is always reported — the
difference between a migration and a data loss.

| Canonical (kept) | Newer alias (accepted, emitted beside it) | Direction |
| --- | --- | --- |
| `lod_scale` | `object_detail_distance` | old → new |
| `tex_lod_scale_global` | `texture_distance_all` | old → new |
| `tex_lod_scale_mat_high` | `texture_distance_high_mat` | old → new |
| `tex_lod_scale_mat_med` | `texture_distance_medium_mat` | old → new |
| `tex_lod_scale_mat_low` | `texture_distance_low_mat` | old → new |
| `tex_lod_scale_slod1` | `texture_distance_far_1` | old → new |
| `tex_lod_scale_slod2` | `texture_distance_far_2` | old → new |
| `tex_lod_scale_slod3` | `texture_distance_far_3` | old → new |
| `tex_lod_scale_slod4` | `texture_distance_far_4` | old → new |
| `tex_lod_scale_lod` | `texture_distance_distant` | old → new |
| `tex_lod_scale_hd` | `texture_distance_hd_models` | old → new |
| `tex_lod_scale_orphan_hd` | `texture_distance_lone_hd` | old → new |
| `tex_lod_scale_buildings` | `texture_distance_buildings` | old → new |
| `tex_lod_scale_objects` | `texture_distance_objects` | old → new |
| `decoration_resolution_shift` | `decoration_texture_shift` | old → new |
| `manual_mip_bias` | `texture_level_bias` | old → new |
| `max_tex_upgrades_per_frame` | `texture_upgrades_a_frame` | old → new |
| `ped_max_texture_quality` | `people_texture_limit` | old → new |
| `ped_prop_max_texture_quality` | `people_props_texture_limit` | old → new |
| `vehicle_max_texture_quality` | `vehicle_texture_limit` | old → new |
| `weapon_max_texture_quality` | `weapon_texture_limit` | old → new |

Nineteen of those pairs are spelled out in `runners-001`; `tex_lod_scale_buildings` /
`tex_lod_scale_objects` follow the same systematic rule and complete the 21 that the issue counts.
All 21 new names were verified present in the live `CNF-Larp-Community` settings.ini
(`%LOCALAPPDATA%\CNF-Larp-Community\data\7952987A\settings.ini`), which is what
`fixtures/cnf-newer.settings.ini` is reduced from.

A strict reading of the newer schema is a **superset** of ours, not a competing dialect: it renamed
21 texture keys and kept the rest, so one alias table bridges them in both directions.

## 11. The tools

Three scripts live beside the schema. All standard library only — this machine has no
`jsonschema`, so `validate.py` implements the draft-2020-12 subset the schema uses and says so
instead of silently skipping checks.

| File | Purpose |
| --- | --- |
| `build_schema.py` | regenerates `gozvi.schema.json`; the field table, defaults, ranges, tiers, groups, preset bundles, maturity marks, aliases and fork mappings live there and nowhere else |
| `validate.py` | parses a `gozvi.toml`, checks it against the schema and against the rules JSON Schema cannot express (profiles, overrides, preset bundles, maturity, generation/unlocker/pacing contradictions); `--selftest` runs the contradiction fixtures |
| `migrate.py` | converts in and out of both projects, accepts the newer-schema aliases, applies presets, prints the environment block, round-trip tests itself |

### 11.1 Validator on the shipped example

```text
$ python validate.py
GozVI config validation
  file       example.gozvi.toml
  schema     gozvi.schema.json (draft 2020-12 subset, spec 1)
  sections   runtime, graphics, frame, memory, shaders, input, mods, profiles, compat, overrides
  keys       218 checked against the schema
  profiles   4 (rig, cinematic, benchmark, handheld)
  exports    107 LARP_* variables, 8 launcher-only keys, 43 runtime-file keys

  INFO  240 fps presented / 4x generation = 60.0 fps rendered; the cap is the presented-frame target, not the render rate
  WARN  frame.rate                   240 cap x 4x generation = 960, above the assumed 240 Hz panel; if `rate` were a render cap this could not be presented, and as a presented cap the pair is only safe while the panel keeps up
  WARN  graphics.title.graphics_quality_preset marked inert: The title's own commentary says no reader was found.
  WARN  graphics.title.texture_quality marked inert: The title's own commentary says no reader was found.

PASS: 0 error(s), 3 warning(s) - example.gozvi.toml
```

The three warnings are deliberate: the example mirrors this install's `4x`, and it carries two
title keys that nothing reads (mirrored from the same file rather than invented).

### 11.2 Migration and round trip

```text
$ python migrate.py roundtrip
  fixture: lmb -> gozvi            PASS  81 keys, 2 warnings, 0 not carried
      note: graphics.title.tree_tessellation_enabled: read from lmb key graphics.tree_tessellation_enabled (table differs from the schema's canonical graphics.game.tree_tessellation_enabled)
      note: frame.pacing: 'cap' -> 'off' (the base project's `cap` means the rate cap does the pacing; GozVI writes pacing off)
  lmb -> gozvi -> lmb -> gozvi   PASS  63 keys compared
  fixture: settings.ini -> gozvi   PASS  167 keys, 3 warnings, 0 not carried
      note: graphics.aim_vignette: settings.ini[picture].aim_vignette says 'default' (the title's own value); GozVI has no tri-state, so the key is left out
      note: graphics.heat_haze: settings.ini[picture].heat_haze says 'default' (the title's own value); GozVI has no tri-state, so the key is left out
      note: input.sensitivity: carried 0.135 unchanged from bindings.ini.Sensitivity, but the upstream layer's scale differs from the base project's (0.135 vs 1.000) - re-tune once after migrating
  settings.ini -> gozvi -> ... -> gozvi PASS  141 keys compared
  example -> lmb -> example          PASS  86 keys compared

ROUNDTRIP PASS
```

Every key the schema says is exactly convertible comes back identical (63 and 141 keys, plus 86
through the base project from the shipped example). Both fixtures carry **0 keys the schema could not place**.

### 11.3 The checks that catch contradictions (fixture per case)

```text
$ python validate.py --selftest
Validator selftest: 6 contradiction fixtures
  generation-without-unlocker.gozvi.toml PASS  1 error(s), 0 warning(s), 0 info  3x/4x needs the unlocker
      error   frame.generation                 4x generation needs the MFG Unlocker, but frame.mfg_unlocker is 'off'; set it to 'auto' or 'on', or drop to 2x
  nr-with-unlocker.gozvi.toml          PASS  1 error(s), 0 warning(s), 0 info  NR and the unlocker are exclusive
      error   graphics.dlss_nr                 Neural Rendering and the MFG Unlocker are mutually exclusive (the unlocker owns the command-list vtable slots); set frame.mfg_unlocker = 'off' or dlss_nr = false
  preset-mismatch.gozvi.toml           PASS  1 error(s), 0 warning(s), 0 info  named preset must match its bundle
      error   graphics.upscaler_mode           preset 'quality' sets graphics.upscaler_mode = 'quality' but this file has 'native'; any hand-tuned Advanced key means quality_preset = "custom"
  cap-times-multiplier.gozvi.toml      PASS  0 error(s), 1 warning(s), 1 info  cap x multiplier above the panel
      warning frame.rate                       240 cap x 4x generation = 960, above the assumed 240 Hz panel; if `rate` were a render cap this could not be presented, and as a presented cap the pair is only safe while the panel keeps up
  inert-key.gozvi.toml                 PASS  0 error(s), 1 warning(s), 0 info  inert key changes nothing
      warning graphics.title.texture_quality   marked inert: The title's own commentary says no reader was found.
  unknown-key.gozvi.toml               PASS  1 error(s), 0 warning(s), 0 info  unknown keys are loud
      error   graphics.texture_detail_mars     unknown key (not in the schema; put raw settings under [overrides])

SELFTEST PASS
```

### 11.4 Aliases are accepted, never silent

`fixtures/aliases.gozvi.toml` carries all 21 newer-schema names plus one genuinely unknown key:

```text
$ python validate.py fixtures/aliases.gozvi.toml
  ...
  INFO  graphics.title.object_detail_distance is the newer-schema alias for lod_scale; accepted and mapped
  INFO  graphics.title.texture_distance_all is the newer-schema alias for tex_lod_scale_global; accepted and mapped
  ... 19 more INFO lines, one per alias ...
  ERROR graphics.title.texture_distance_mars unknown key (not in the schema; put raw settings under [overrides])

FAIL: 1 error(s), 1 warning(s) - aliases.gozvi.toml
```

And the same 21 keys carried out of a real newer-schema file:

```text
$ python migrate.py vodka2toml fixtures/cnf-newer.settings.ini out.toml
  settings.ini -> gozvi.toml       PASS  29 keys, 21 warnings, 0 not carried
      note: graphics.title.lod_scale: read the newer-schema name object_detail_distance from settings.ini[untested].object_detail_distance
      ... 20 more, one per renamed key ...
aliases carried: 21 / 21   not carried: []
```

### 11.5 Commands

```text
python build_schema.py                                     # regenerate the schema
python validate.py [config.toml] [--schema other.json]     # 0 = valid, 1 = invalid
python validate.py --selftest                              # contradiction fixtures
python migrate.py lmb2toml    in.lmb.toml  out.toml
python migrate.py toml2lmb    in.toml      out.lmb.toml
python migrate.py vodka2toml  settings.ini out.toml --bindings bindings.ini
python migrate.py toml2vodka  in.toml      out_dir/
python migrate.py env         in.toml      env.ps1
python migrate.py presets                                  # the frame-rate steps
python migrate.py apply-preset quality in.toml out.toml     # preset bundle + quality_preset
python migrate.py roundtrip
```

## 12. Full mapping tables

Generated from `gozvi.schema.json` by the code in §11, so they cannot drift from the schema. "The upstream layer today" and "The base project today" name the exact file and key each project uses now; "-" means the project has no equivalent there. Paths and other launcher-only keys show "-" on both sides on purpose: neither project keeps them in a config file (the upstream layer asks in Settings → Launcher → Folders, the base project writes `game-dir.txt` and derives its data and cache folders from the install). "Scope" is what GozVI does with the value: `env` (exported as a `LARP_*` variable), `runtime-config` (written into the active runtime's own file) or `launcher` (never leaves the launcher).

### Modelled keys

| GozVI key | LARP_* export | The upstream layer today | The base project today | Default | Scope | Tier | Group | Maturity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `profile` | - | - | - | `rig` | launcher | - | - | - |
| `runtime.game_dir` | - | - | - | (none) | launcher | advanced | runtime | supported |
| `runtime.data_dir` | `LARP_DATA_DIR` | - | - | (none) | env | advanced | runtime | supported |
| `runtime.cache_dir` | `LARP_CACHE_DIR` | - | - | (none) | env | advanced | runtime | supported |
| `runtime.dlss_dir` | `LARP_DLSS_PATH` | - | - | `dlss` | env | advanced | runtime | supported |
| `runtime.fsr_dir` | `LARP_FSR_PATH` | - | - | `fsr` | env | advanced | runtime | supported |
| `runtime.streamline_dir` | `LARP_STREAMLINE_DIR` | - | - | `streamline` | env | advanced | runtime | supported |
| `runtime.xess_dir` | `LARP_XESS_PATH` | - | - | `xess` | env | advanced | runtime | supported |
| `runtime.log_file` | `LARP_LOG_FILE` | - | - | (none) | env | advanced | runtime | supported |
| `runtime.clear_inherited_env` | - | - | - | on | launcher | advanced | runtime | supported |
| `runtime.title_watchdog` | `LARP_TITLE_WATCHDOG` | - | - | on | env | advanced | runtime | supported |
| `runtime.script_guard` | `LARP_SCRIPT_GUARD` | - | - | on | env | advanced | runtime | supported |
| `runtime.dred` | `LARP_D3D12_DRED` | - | - | `off` | env | advanced | runtime | supported |
| `runtime.hitch_ms` | `LARP_HITCH_MS` | - | - | `65` | env | advanced | runtime | supported |
| `runtime.log_hitch_detail` | `LARP_LOG_HITCH_DETAIL` | - | - | off | env | advanced | runtime | supported |
| `runtime.bg_ecores` | `LARP_BG_ECORES` | - | - | on | env | advanced | cpu-threads | supported |
| `graphics.quality_preset` | - | - | - | `custom` | launcher | basic | presets | supported |
| `graphics.display_mode` | `LARP_DISPLAY_MODE` | `settings.ini[picture].display_mode` | `display.display_mode` | `borderless` | env | basic | output | supported |
| `graphics.monitor` | `LARP_MONITOR` | - | `display.monitor` | `primary` | env | advanced | output | supported |
| `graphics.resolution` | `LARP_RESOLUTION` | `settings.ini[picture].scaling_mode` | `display.resolution` | `auto` | env | basic | output | supported |
| `graphics.hdr` | `LARP_HDR` | `settings.ini[picture].hdr` | `graphics.hdr` | `default` | env | basic | output | supported |
| `graphics.hdr_auto` | `LARP_HDR_AUTO` | - | `graphics.hdr_auto` | on | env | advanced | output | supported |
| `graphics.hdr_paper_white` | `LARP_HDR_PAPER_WHITE` | `settings.ini[picture].hdr_paper_white` | `graphics.hdr_paper_white` | `150` | env | advanced | output | supported |
| `graphics.hdr_max_nits` | `LARP_HDR_MAX_NITS` | - | `graphics.hdr_max_nits` | `display` | env | advanced | output | supported |
| `graphics.hdr_peak_brightness` | - | `settings.ini[picture].hdr_peak_brightness` | - | `default` | runtime-config | advanced | output | supported |
| `graphics.hdr_black_level` | - | `settings.ini[picture].hdr_black_level` | - | `50` | runtime-config | advanced | output | supported |
| `graphics.hdr_brightness` | - | `settings.ini[picture].hdr_brightness` | - | `50` | runtime-config | advanced | output | supported |
| `graphics.hdr_tonemap` | `LARP_HDR_TONEMAP` | - | `graphics.hdr_tonemap` | `game` | env | advanced | output | supported |
| `graphics.upscaler` | `LARP_UPSCALER` | `settings.ini[picture].upscaler` | `graphics.upscaler` | `dlss` | env | basic | upscaling | supported |
| `graphics.upscaler_mode` | `LARP_UPSCALER_SCALE` | `settings.ini[picture].upscaler_mode` | `graphics.upscaler_mode` | `quality` | env | basic | upscaling | supported |
| `graphics.upscaler_sharpening` | `LARP_SHARPENING` | `settings.ini[picture].upscaler_sharpening` | - | `0.8` | env | advanced | upscaling | supported |
| `graphics.upscaler_sharpener` | `LARP_SHARPENER` | `settings.ini[picture].upscaler_sharpener` | - | `default` | env | advanced | upscaling | supported |
| `graphics.dlss_preset` | `LARP_DLSS_PRESET` | - | `graphics.dlss_preset` | `k` | env | advanced | upscaling | supported |
| `graphics.dlss_nr` | `LARP_DLSS_NR` | - | `graphics.dlss_nr` | off | env | advanced | upscaling | unverified |
| `graphics.dlss_nr_build` | - | - | `graphics.dlss_nr_build` | `standard` | runtime-config | advanced | upscaling | supported |
| `graphics.ray_reconstruction` | `LARP_RR` | `settings.ini[picture].ray_reconstruction` | `graphics.rr_mode` | `on` | env | advanced | upscaling | supported |
| `graphics.rr_raw` | `LARP_RR_RAW` | `env-only` | - | off | env | advanced | upscaling | supported |
| `graphics.rr_rt_blend` | `LARP_RR_RT_BLEND` | - | `graphics.rr_rt_blend` | `auto` | env | advanced | upscaling | supported |
| `graphics.aniso_16` | `LARP_ANISO_16` | - | `graphics.aniso_16` | on | env | advanced | upscaling | supported |
| `graphics.full_reflections` | `LARP_FULL_REFLECTIONS` | - | `graphics.full_reflections` | off | env | advanced | upscaling | supported |
| `graphics.secondary_mip_bias` | `LARP_SECONDARY_MIP_BIAS` | - | - | `sharp` | env | advanced | upscaling | supported |
| `graphics.texture_detail` | `LARP_TEXTURE_DETAIL` | `settings.ini[picture].texture_detail` | - | `full` | env | basic | geometry-streaming | supported |
| `graphics.manual_mip_bias` | `LARP_MIP_BIAS` | - | `graphics.manual_mip_bias` | `0.0` | env | advanced | upscaling | supported |
| `graphics.color_filter` | `LARP_COLOR_FILTER` | `settings.ini[picture].color_filter` | - | `0` | env | advanced | effects | supported |
| `graphics.vignette` | `LARP_VIGNETTE` | `settings.ini[picture].vignette` | `graphics.vignette` | on | env | basic | effects | supported |
| `graphics.aim_vignette` | `LARP_AIM_VIGNETTE` | `settings.ini[picture].aim_vignette` | `graphics.aim_vignette` | on | env | advanced | effects | supported |
| `graphics.dark_edges` | `LARP_DARK_EDGES` | `settings.ini[picture].dark_edges` | `graphics.dark_edges` | on | env | advanced | effects | supported |
| `graphics.heat_haze` | `LARP_HEAT_HAZE` | `settings.ini[picture].heat_haze` | `graphics.heat_haze` | on | env | advanced | effects | supported |
| `graphics.depth_of_field` | `LARP_DEPTH_OF_FIELD` | `settings.ini[picture].depth_of_field` | `graphics.depth_of_field` | on | env | basic | effects | supported |
| `graphics.motion_blur` | - | `settings.ini[picture].motion_blur` | - | on | runtime-config | basic | effects | supported |
| `graphics.rain_fix` | `LARP_RAIN_FIX` | `settings.ini[picture].rain_fix` | `graphics.rain_fix` | on | env | advanced | effects | supported |
| `graphics.weather_fix` | `LARP_WEATHER_FIX` | - | `graphics.weather_fix` | on | env | advanced | effects | supported |
| `graphics.hair_tile_shadows` | `LARP_HAIR_TILE_SHADOWS` | - | `graphics.hair_tile_shadows` | on | env | advanced | effects | supported |
| `graphics.amd_glass_prepass` | `LARP_AMD_GLASS_PREPASS` | - | - | `auto` | env | advanced | effects | supported |
| `graphics.draw_scale` | `LARP_DRAW_SCALE` | `settings.ini[picture].draw_scale` | - | `100%` | env | advanced | world-density | supported |
| `graphics.crowd_density` | `LARP_CROWD_DENSITY` | `settings.ini[picture].crowd_density` | - | `100%` | env | advanced | world-density | supported |
| `graphics.traffic_density` | `LARP_TRAFFIC_DENSITY` | `settings.ini[picture].traffic_density` | - | `100%` | env | advanced | world-density | supported |
| `graphics.scaling_mode` | - | `settings.ini[picture].scaling_mode` | - | `default` | runtime-config | advanced | output | supported |
| `graphics.taa` | - | `settings.ini[picture].taa` | - | `default` | runtime-config | advanced | output | supported |
| `graphics.gamma` | - | `settings.ini[picture].gamma` | - | `default` | runtime-config | advanced | output | supported |
| `graphics.ui_half` | - | - | `graphics.ui_half` | `default` | runtime-config | advanced | upscaling | supported |
| `graphics.view_distance` | `LARP_LOD_SCALE_DEFAULT` | - | `graphics.view_distance` | `1.0` | env | advanced | geometry-streaming | supported |
| `graphics.ultrawide` | `LARP_ULTRAWIDE` | - | - | off | env | advanced | output | supported |
| `graphics.uw_map` | `LARP_UW_MAP` | - | - | `default` | env | advanced | output | supported |
| `graphics.overlay` | `LARP_PERF_OVERLAY` | - | - | `off` | env | advanced | output | supported |
| `graphics.overlay_scale` | `LARP_PANEL_SCALE` | - | - | `100` | env | advanced | output | supported |
| `graphics.overlay_position` | `LARP_PANEL_POSITION` | - | - | `top-left` | env | advanced | output | supported |
| `graphics.overlay_opacity` | `LARP_OVERLAY_OPACITY` | - | - | `80` | env | advanced | output | supported |
| `frame.rate` | `LARP_FRAME_RATE` | `settings.ini[picture].frame_rate` | `display.frame_rate` | `120` | env | basic | frame-pacing | supported |
| `frame.lock_frame_rate` | - | - | - | on | launcher | basic | frame-pacing | supported |
| `frame.desired_frame_rate` | - | `settings.ini[untested].desired_fps` | `graphics.game.desired_fps` | `60` | runtime-config | advanced | frame-pacing | inert |
| `frame.pacing` | `LARP_FRAME_PACING` | `settings.ini[picture].frame_pacing` | `display.frame_pacing` | `smooth` | env | advanced | frame-pacing | supported |
| `frame.pacing_fps` | `LARP_FRAME_PACING_FPS` | - | `display.pacing_fps` | `auto` | env | advanced | frame-pacing | supported |
| `frame.generation` | `LARP_FRAME_GENERATION` | `settings.ini[picture].frame_generation` | `graphics.frame_generation` | `2x` | env | basic | upscaling | unverified |
| `frame.generator` | `LARP_FRAME_GENERATOR` | `settings.ini[picture].frame_generator` | `graphics.frame_generator` | `dlss` | env | advanced | upscaling | unverified |
| `frame.mfg_unlocker` | `LARP_MFG_UNLOCKER` | - | `graphics.mfg_unlocker` | `auto` | env | advanced | upscaling | unverified |
| `frame.mfg_unlocker_dll` | `LARP_MFG_UNLOCKER_DLL` | - | - | (none) | env | advanced | upscaling | supported |
| `frame.reflex` | `LARP_REFLEX` | `settings.ini[picture].reflex` | `graphics.reflex2` | `on` | env | advanced | frame-pacing | supported |
| `frame.reflex_cpu_sleep` | `LARP_REFLEX_CPU_SLEEP` | - | - | `auto` | env | advanced | frame-pacing | supported |
| `frame.sl_reflex_sleep` | `LARP_SL_REFLEX_SLEEP` | - | - | `auto` | env | advanced | frame-pacing | supported |
| `frame.sl_reflex_limit` | `LARP_SL_REFLEX_LIMIT` | - | - | `0` | env | advanced | frame-pacing | supported |
| `frame.reflex_with_xefg` | `LARP_REFLEX_WITH_XEFG` | - | - | off | env | advanced | frame-pacing | supported |
| `frame.vsync` | `LARP_VSYNC` | - | `display.vsync` | `off` | env | basic | frame-pacing | supported |
| `frame.no_tearing` | `LARP_NO_TEARING` | - | `display.no_tearing` | `default` | env | advanced | frame-pacing | supported |
| `frame.sync_interval` | - | `settings.ini[picture].sync_interval` | `display.sync_interval` | `1` | runtime-config | advanced | frame-pacing | supported |
| `frame.background_fps` | `LARP_UNFOCUSED_FPS` | - | `display.background_fps` | `off` | env | advanced | frame-pacing | supported |
| `frame.max_refresh` | - | - | `display.max_refresh` | `auto` | runtime-config | advanced | frame-pacing | supported |
| `frame.swapchain_buffers` | `LARP_SWAPCHAIN_BUFFERS` | - | - | `3` | env | advanced | frame-pacing | supported |
| `frame.frame_warp` | `LARP_FRAME_WARP` | `settings.ini[picture].frame_warp` | `graphics.frame_warp` | off | env | advanced | upscaling | supported |
| `frame.fg_hudless` | `LARP_FG_HUDLESS` | - | `graphics.fg_hudless` | `auto` | env | advanced | upscaling | supported |
| `frame.xess_fg` | `LARP_XESS_FG` | - | `graphics.xess_fg` | `off` | env | advanced | upscaling | supported |
| `memory.card_budget` | `LARP_CARD_BUDGET` | - | `graphics.card_budget` | `default` | env | advanced | memory-budget | supported |
| `memory.vram_limit` | - | - | `graphics.vram_limit` | `off` | runtime-config | advanced | memory-budget | supported |
| `memory.stream_budget` | - | - | `graphics.stream_budget` | `default` | runtime-config | advanced | memory-budget | supported |
| `memory.kept_textures` | `LARP_KEPT_MIPS_MB` | - | `graphics.kept_textures` | `default` | env | advanced | memory-budget | supported |
| `memory.arena_keep` | `LARP_ARENA_KEEP` | - | `graphics.arena_keep` | on | env | advanced | memory-budget | supported |
| `memory.budget_zero_at_close` | `LARP_BUDGET_ZERO_AT_CLOSE` | - | - | on | env | advanced | memory-budget | supported |
| `memory.residency_priority` | `LARP_RESIDENCY_PRIORITY` | - | `graphics.vram_priority` | `default` | env | advanced | memory-budget | supported |
| `memory.residency_idle_low` | `LARP_RESIDENCY_IDLE_LOW` | - | - | off | env | advanced | memory-budget | supported |
| `memory.host_ram_floor_mb` | `LARP_HOST_RAM_FLOOR_MB` | - | - | `0` | env | advanced | memory-budget | supported |
| `memory.dxcache_ws_trim` | `LARP_DXCACHE_WS_TRIM` | - | `graphics.drivercache_trim` | `once` | env | advanced | memory-budget | supported |
| `memory.dxcache_max_age_s` | `LARP_DXCACHE_MAX_AGE_S` | - | - | `95` | env | advanced | memory-budget | supported |
| `memory.driver_cache_warm` | `LARP_DRIVER_CACHE_WARM` | - | - | off | env | advanced | memory-budget | supported |
| `memory.low_memory` | - | - | `graphics.low_memory` | off | runtime-config | advanced | memory-budget | supported |
| `memory.prewarm_tier` | `LARP_PREWARM_TIER` | - | `graphics.prewarm_tier` | `full` | env | advanced | memory-budget | supported |
| `memory.filled_levels` | `LARP_FILLED_LEVELS` | - | - | off | env | advanced | memory-budget | supported |
| `memory.dstorage_shield` | `LARP_DSTORAGE_SHIELD` | - | - | on | env | advanced | memory-budget | supported |
| `memory.dstorage_barrier_prio` | `LARP_DSTORAGE_BARRIER_PRIO` | - | - | on | env | advanced | memory-budget | supported |
| `memory.preload_threads` | `LARP_PRELOAD_THREADS` | - | `graphics.compile_threads` | `default` | env | advanced | cpu-threads | supported |
| `memory.async_resident` | `LARP_ASYNC_RESIDENT` | - | - | on | env | advanced | memory-budget | supported |
| `memory.memory_saver` | - | - | `graphics.memory_saver` | on | runtime-config | advanced | memory-budget | supported |
| `shaders.replace` | `LARP_SHADER_REPLACE` | - | `graphics.shader_replace` | `auto` | env | advanced | shaders-pipelines | supported |
| `shaders.replace_dir` | - | - | - | `shader-replace` | runtime-config | advanced | shaders-pipelines | supported |
| `shaders.prepare_mode` | - | - | - | `full` | launcher | advanced | shaders-pipelines | supported |
| `shaders.prepare_pipelines` | - | - | - | on | launcher | advanced | shaders-pipelines | supported |
| `shaders.lazy_pipelines` | `LARP_LAZY_PIPELINES` | - | - | off | env | advanced | shaders-pipelines | supported |
| `shaders.keep_graphics_pipelines` | `LARP_KEEP_GRAPHICS_PIPELINES` | - | - | `off` | env | advanced | shaders-pipelines | supported |
| `shaders.pipeline_workers` | `LARP_PIPELINE_WORKERS` | - | - | `8` | env | advanced | cpu-threads | supported |
| `shaders.in_world_pipeline_workers` | `LARP_IN_WORLD_PIPELINE_WORKERS` | - | - | `0` | env | advanced | cpu-threads | supported |
| `shaders.pipeline_wait` | `LARP_PIPELINE_WAIT_MS` | - | `graphics.pipeline_wait` | `full` | env | advanced | shaders-pipelines | supported |
| `shaders.pipeline_hold` | `LARP_KEEP_LASTING_PIPELINES` | - | `graphics.pipeline_hold` | `all` | env | advanced | shaders-pipelines | supported |
| `shaders.pso_idle_hydrate` | `LARP_PSO_IDLE_HYDRATE` | - | - | on | env | advanced | shaders-pipelines | supported |
| `shaders.cut_pso_preload` | `LARP_CUT_PSO_PRELOAD` | - | - | off | env | advanced | shaders-pipelines | supported |
| `shaders.shader_loop_limit` | `LARP_SHADER_LOOP_LIMIT` | - | `graphics.shader_loop_limit` | `default` | env | advanced | shaders-pipelines | supported |
| `shaders.shader_tune_json` | `LARP_SHADER_TUNE_JSON` | - | - | (none) | env | advanced | shaders-pipelines | supported |
| `shaders.dxc` | - | - | - | (none) | launcher | advanced | shaders-pipelines | supported |
| `input.keyboard_mouse` | `LARP_CONTROLS` | `bindings.ini.enabled` | `controls.kbm_enabled` | on | env | advanced | input | supported |
| `input.sensitivity` | - | `bindings.ini.Sensitivity` | `controls.sensitivity` | `1.0` | runtime-config | advanced | input | supported |
| `input.aim_sensitivity` | - | `bindings.ini.AimSensitivity` | - | `0.0015` | runtime-config | advanced | input | supported |
| `input.invert_y` | - | `bindings.ini.InvertY` | `controls.invert_y` | off | runtime-config | advanced | input | supported |
| `input.native_aim` | - | `bindings.ini.NativeAim` | `controls.native_aim` | on | runtime-config | advanced | input | supported |
| `input.menu_mouse` | - | `bindings.ini.MenuMouse` | `controls.menu_mouse` | on | runtime-config | advanced | input | supported |
| `input.prompts` | `LARP_PROMPTS` | `bindings.ini.Prompts` | `controls.prompts` | `auto` | env | advanced | input | supported |
| `input.pad_hides_cursor` | `LARP_HIDE_PAD_CURSOR` | - | `controls.pad_hides_cursor` | on | env | advanced | input | supported |
| `input.mouse_raw_batch` | `LARP_MOUSE_RAW_BATCH` | - | - | off | env | advanced | input | supported |
| `input.mouse_raw_thread` | `LARP_MOUSE_RAW_THREAD` | - | - | off | env | advanced | input | supported |
| `input.mixed_input` | `LARP_MIXED_INPUT` | - | `controls.mixed_input` | on | env | advanced | input | supported |
| `input.keyboard_driving` | - | `bindings.ini.KeyboardDriving` | `controls.keyboard_driving` | on | runtime-config | advanced | input | supported |
| `input.vehicle_auto_center` | - | `bindings.ini.VehicleAutoCenter` | - | `auto` | runtime-config | advanced | input | supported |
| `input.vehicle_camera` | - | - | `controls.vehicle_camera` | `menu` | runtime-config | advanced | input | supported |
| `input.walk_scale` | - | `bindings.ini.WalkScale` | - | `0.3` | runtime-config | advanced | input | supported |
| `input.sprint_mode` | - | `bindings.ini.SprintMode` | - | `tap` | runtime-config | advanced | input | supported |
| `input.aircraft_tenkeyless` | - | `bindings.ini.AircraftTenkeyless` | - | off | runtime-config | advanced | input | supported |
| `input.wheel_weapon_switch` | - | `bindings.ini.WheelWeaponSwitch` | - | on | runtime-config | advanced | input | supported |
| `input.first_person` | `LARP_FIRST_PERSON` | `settings.ini[picture].first_person` | `controls.first_person` | off | env | advanced | input | supported |
| `input.first_person_fov` | - | - | `controls.first_person_fov` | `70` | runtime-config | advanced | input | supported |
| `input.buttons` | - | `bindings.ini[A-Za-z]+` | `controls.bindings` | `{}` | runtime-config | advanced | input | supported |
| `input.actions` | - | `bindings.ini[A-Z_]+` | `controls.bindings` | `{}` | runtime-config | advanced | input | supported |
| `mods.enabled` | `LARP_NO_MODS` | - | - | on | env | advanced | mods | supported |
| `mods.dir` | `LARP_MODS_DIR` | - | - | `mods` | env | advanced | mods | supported |
| `mods.dir_only` | `LARP_MODS_DIR_ONLY` | - | - | off | env | advanced | mods | supported |
| `mods.clean_launch` | - | - | `mods.clean_launch` | on | runtime-config | advanced | mods | supported |
| `mods.vise` | - | - | - | on | launcher | advanced | mods | supported |
| `compat.emit_alias_keys` | - | - | - | on | launcher | advanced | compat | supported |
| `profiles` | - | - | - | `{}` | - | - | - | - |
| `overrides` | - | - | - | `{}` | - | - | - | - |

### Title-quality keys (canonical, plus the 21 newer-schema aliases)

| Key | Allowed values | Default | Group | Maturity | Alias |
| --- | --- | --- | --- | --- | --- |
| `directional_shadow_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `global_illumination_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `graphics_quality_preset` | 0, 1, 2, 3 (or `default`) | `default` | title-quality | inert | - |
| `lighting_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `local_shadow_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `mirror_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `particle_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `reflection_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `subsurface_scatter_quality` | default, low, medium, high, ultra | `default` | title-quality | supported | - |
| `tessellation` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `texture_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | inert | - |
| `volumetrics_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `water_quality` | default, low, medium, high, ultra | `default` | world-density | supported | - |
| `async_compute_enabled` | default, off, on | `default` | effects | supported | - |
| `alpha_transmission` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `bvh_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `damage_models_enabled` | default, off, on | `default` | effects | supported | - |
| `decal_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `decoration_resolution_shift` | 0, 1, 2, 3 (or `default`) | `default` | effects | supported | `decoration_texture_shift` |
| `deepsurface_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `directional_screen_space_shadow_quality` | 0, 1, 2, 3 (or `default`) | `default` | lighting-shadows | supported | - |
| `fur_display_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `grass_lod` | 0.0 to 16.0 (or `default`) | `default` | geometry-streaming | supported | - |
| `hair_gpu_memory_budget` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `hair_simulation_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `lod_scale` | 0.0 to 16.0 (or `default`) | `default` | geometry-streaming | supported | `object_detail_distance` |
| `tex_lod_scale_global` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_all` |
| `tex_lod_scale_mat_high` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_high_mat` |
| `tex_lod_scale_mat_med` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_medium_mat` |
| `tex_lod_scale_mat_low` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_low_mat` |
| `tex_lod_scale_buildings` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_buildings` |
| `tex_lod_scale_objects` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_objects` |
| `tex_lod_scale_hd` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_hd_models` |
| `tex_lod_scale_orphan_hd` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_lone_hd` |
| `tex_lod_scale_lod` | 0.0 to 128.0 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_distant` |
| `tex_lod_scale_slod1` | 1, 2, 3, 4, 6, 8, 16 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_far_1` |
| `tex_lod_scale_slod2` | 2, 4, 6, 8, 12, 16, 32 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_far_2` |
| `tex_lod_scale_slod3` | 4, 8, 12, 16, 24, 32, 64 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_far_3` |
| `tex_lod_scale_slod4` | 8, 16, 24, 32, 48, 64, 128 (or `default`) | `default` | geometry-streaming | supported | `texture_distance_far_4` |
| `small_cull_threshold` | 0.0 to 1.0 (or `default`) | `default` | geometry-streaming | supported | - |
| `max_tex_upgrades_per_frame` | 1, 2, 5, 10, 20, 40 (or `default`) | `default` | geometry-streaming | supported | `texture_upgrades_a_frame` |
| `texture_streaming_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `lens_flares_screen_res_div_exponent` | 0 to 4 (or `default`) | `default` | effects | supported | - |
| `ped_max_texture_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | `people_texture_limit` |
| `ped_prop_max_texture_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | `people_props_texture_limit` |
| `pom_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `rt_directional_shadows` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `rt_local_shadows` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `rt_lod_light_shadows` | default, off, on | `default` | lighting-shadows | supported | - |
| `rt_dynamic_shadows` | default, off, on | `default` | lighting-shadows | supported | - |
| `shadow_alpha_shadow_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `shadow_alpha_tinted_shadows` | default, off, on | `default` | lighting-shadows | supported | - |
| `shadow_grass_shadows` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `shadow_long_shadows` | default, off, on | `default` | lighting-shadows | supported | - |
| `shadow_particle_shadows` | default, off, on | `default` | lighting-shadows | supported | - |
| `shadow_soft_shadows` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `sharpen_intensity` | 0.0 to 2.0 (or `default`) | `default` | effects | inert | - |
| `ssro_sample_count` | 1, 2, 4, 8 (or `default`) | `default` | title-quality | supported | - |
| `transfer_queues_enabled` | default, off, on | `default` | geometry-streaming | supported | - |
| `tree_quality` | default, low, medium, high, ultra | `default` | world-density | supported | - |
| `tree_tessellation_enabled` | default, off, on | `default` | geometry-streaming | supported | - |
| `imposter_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `vehicle_lod_bias` | -1.0 to 1.0 (or `default`) | `default` | geometry-streaming | supported | - |
| `vehicle_max_texture_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | `vehicle_texture_limit` |
| `vehicle_hd_count` | 0, 1, 2, 3, 4, 6, 8 (or `default`) | `default` | world-density | supported | - |
| `volumetrics_lighting_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `volumetrics_raymarch_resolution_unclamped` | default, off, on | `default` | lighting-shadows | supported | - |
| `water_lighting_quality` | default, low, medium, high, ultra | `default` | lighting-shadows | supported | - |
| `water_reflection_res_x` | 256, 512, 1024, 2048 (or `default`) | `default` | lighting-shadows | supported | - |
| `water_reflection_res_y` | 128, 256, 512, 1024 (or `default`) | `default` | lighting-shadows | supported | - |
| `water_reflection_ssr` | default, off, on | `default` | lighting-shadows | supported | - |
| `water_simulation_quality` | default, low, medium, high, ultra | `default` | world-density | supported | - |
| `water_surface_wave_sim_quality` | default, low, medium, high, ultra | `default` | world-density | supported | - |
| `water_tessellation_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | - |
| `weapon_max_texture_quality` | default, low, medium, high, ultra | `default` | geometry-streaming | supported | `weapon_texture_limit` |
| `world_height_shadow_quality` | 0, 1, 2, 3 (or `default`) | `default` | lighting-shadows | supported | - |
| `map_msaa` | default, off, on | `default` | effects | supported | - |
| `vrs_enabled` | default, off, on | `default` | effects | supported | - |
| `timecycle_quality` | default, low, medium, high, ultra | `default` | world-density | supported | - |
| `manual_mip_bias` | -2.0 to 1.0 (or `default`) | `default` | title-quality | supported | `texture_level_bias` |
| `frame_warp_reach` | any (or `default`) | `default` | geometry-streaming | supported | - |
| `object_detail_distance` | 0.0 to 16.0 (or `default`) | `-` | geometry-streaming | supported | alias of `lod_scale` |
| `texture_distance_all` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_global` |
| `texture_distance_high_mat` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_mat_high` |
| `texture_distance_medium_mat` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_mat_med` |
| `texture_distance_low_mat` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_mat_low` |
| `texture_distance_far_1` | 1, 2, 3, 4, 6, 8, 16 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_slod1` |
| `texture_distance_far_2` | 2, 4, 6, 8, 12, 16, 32 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_slod2` |
| `texture_distance_far_3` | 4, 8, 12, 16, 24, 32, 64 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_slod3` |
| `texture_distance_far_4` | 8, 16, 24, 32, 48, 64, 128 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_slod4` |
| `texture_distance_distant` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_lod` |
| `texture_distance_hd_models` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_hd` |
| `texture_distance_lone_hd` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_orphan_hd` |
| `texture_distance_buildings` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_buildings` |
| `texture_distance_objects` | 0.0 to 128.0 (or `default`) | `-` | geometry-streaming | supported | alias of `tex_lod_scale_objects` |
| `decoration_texture_shift` | 0, 1, 2, 3 (or `default`) | `-` | effects | supported | alias of `decoration_resolution_shift` |
| `texture_level_bias` | -2.0 to 1.0 (or `default`) | `-` | title-quality | supported | alias of `manual_mip_bias` |
| `texture_upgrades_a_frame` | 1, 2, 5, 10, 20, 40 (or `default`) | `-` | geometry-streaming | supported | alias of `max_tex_upgrades_per_frame` |
| `people_texture_limit` | default, low, medium, high, ultra | `-` | geometry-streaming | supported | alias of `ped_max_texture_quality` |
| `people_props_texture_limit` | default, low, medium, high, ultra | `-` | geometry-streaming | supported | alias of `ped_prop_max_texture_quality` |
| `vehicle_texture_limit` | default, low, medium, high, ultra | `-` | geometry-streaming | supported | alias of `vehicle_max_texture_quality` |
| `weapon_texture_limit` | default, low, medium, high, ultra | `-` | geometry-streaming | supported | alias of `weapon_max_texture_quality` |

## 13. Settled, and what is still open

Settled against this install's own `settings.ini` (not assumption):

- **HDR.** Schema default is `"default"` (the title's own value, conservative for any machine); the
  example profile pins `"on"` because that install runs `hdr = on`.
- **Frame generation.** Schema default is `2x` (works without the MFG Unlocker on any RTX
  generation and with FSR/XeSS); the example pins `4x` because that install runs
  `frame_generation = 4x` with `frame_generator = dlss`.
- **Output resolution.** 3840×2160, from `settings.ini` and `vram-observed.json`.
- **Frame-rate range.** `frame.rate` takes 0 (uncapped) up to 720, with the eight named presets
  30, 60, 120, 240, 360, 480, 600, 720 exposed as one list in the schema
  (`x-gozvi.frame_rate_presets`) so the UI and `python migrate.py presets` cannot disagree.
  His `settings.ini` holds `frame_rate = 120` while the comment beside it documents only
  "default, 20, 30, 40, 60": the comment is stale, the engine accepts more, and `LARP_FRAME_RATE`
  wins over the file.
- **Above the panel.** The reported panel is 240 Hz, so **360, 480, 600 and 720 are not presentable
  on this rig** — the launcher should show them as unavailable, not silently clamp. 240 is the
  ceiling that works; 30/60/120 are safe on any panel.
- **`desired_frame_rate` has no consumer.** The upstream layer's own commentary says "A frame rate the title
  keeps beside the cap; no reader of it was found"; the base project ships the same title key unused. GozVI
  defines the slot (default 60) and says so rather than dressing it up as a working throttle.
- **Two-tier model and presets.** Every key has a `tier` and a `group` (§7); preset bundles live in
  one table (§8) that the launcher and `migrate.py apply-preset` both read; a named preset that
  disagrees with its bundle is refused.
- **Maturity.** Seven keys are marked `unverified` or `inert` with the evidence (§9). The validator
  warns whenever an inert key is set, so nothing saves quietly and does nothing.
- **Aliases.** The 21 newer-schema keys are accepted on read, reported when used, and emitted beside
  the canonical names on write (`compat.emit_alias_keys`); a genuine unknown key stays a loud error
  (§10). All 21 were confirmed against the live CNF-Larp-Community file.

Still open:

1. **Panel refresh rate is not recorded anywhere on disk.** The example's `frame.rate = 240` is the
   reported panel figure; the install's own file holds `120`. If the panel is slower than reported,
   the cap must drop and 360/480/600/720 stay unavailable.
2. **the base project's `reflex2 = native | ngx`.** These name which backend drives Reflex. GozVI has no key for
   it yet, so the value is dropped with a warning. Either add `frame.reflex_backend` or accept that
   a base-project user loses that distinction on migration.
3. **Tri-state toggles.** The upstream layer lets eight effect toggles sit at `default` ("whatever the title
   does"); GozVI has no tri-state, so a migrated `default` becomes "key omitted, use the GozVI
   default". Accept, or add an explicit `"default"` member to those enums.

Known gaps, stated rather than hidden: The base project's `mvfg`, `fg_proxy`, `ds_*` controller extras,
`ui.overlay_style`, `mods.loader` and the NVIDIA-profile keys (`nv_*`) are the base project-specific with no
GozVI key yet; they stay reachable through `[overrides]` as raw `LARP_*` entries. The upstream layer's
`motion_blur_limit` / `motion_blur_scale` are likewise not modelled yet.
