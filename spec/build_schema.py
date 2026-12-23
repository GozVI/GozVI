# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Generate gozvi.schema.json, the single source of truth for gozvi.toml.

Run:  python build_schema.py
Writes gozvi.schema.json next to this file.

Every field carries machine-readable provenance so migrate.py and validate.py never
keep a second copy of the mapping:
  x-env     LARP_* environment variable the value is exported as (null: none)
  x-target  "env" (exported), "runtime-config" (written into the active runtime's own
            settings.ini / lmb.toml) or "launcher" (never leaves GozVI's launcher)
  x-vodka   canonical upstream-layer location, "settings.ini[picture].upscaler" style
  x-lmb     canonical base-project location, "graphics.upscaler" style
  x-encode  value translation when a fork spells the value differently
  x-note    the conflict note migration.md explains
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# --- title-quality keys -----------------------------------------------------
# key<TAB>documented values<TAB>one-line meaning, verbatim from the commentary in
# upstream 0.9.1 data/<title_id>/settings.ini [untested]. both projects carry these same
# engine setting ids (the base project keeps them under lmb.toml [graphics.game]).
TITLE_TSV = """
directional_shadow_quality\tdefault, low, medium, high, ultra\tSun shadow quality. Quality of the sun's shadows
global_illumination_quality\tdefault, low, medium, high, ultra\tGlobal illumination quality. Quality of the global illumination
graphics_quality_preset\tdefault, 0, 1, 2, 3\tGraphics quality preset. The title's graphics preset number; no reader of it was found
lighting_quality\tdefault, low, medium, high, ultra\tLighting quality. Quality of the lighting
local_shadow_quality\tdefault, low, medium, high, ultra\tLocal shadow quality. Quality of the shadows of local lights
mirror_quality\tdefault, low, medium, high, ultra\tMirror quality. Quality of mirror reflections
particle_quality\tdefault, low, medium, high, ultra\tParticle quality. Quality of particles
reflection_quality\tdefault, low, medium, high, ultra\tReflection quality. Quality of reflections
subsurface_scatter_quality\tdefault, low, medium, high, ultra\tSubsurface scattering. Quality of subsurface scattering (skin and the like)
tessellation\tdefault, low, medium, high, ultra\tTessellation. Tessellation level
texture_quality\tdefault, low, medium, high, ultra\tTexture quality. Texture quality; no reader of it was found
volumetrics_quality\tdefault, low, medium, high, ultra\tVolumetrics quality. Quality of volumetric effects (fog, light shafts)
water_quality\tdefault, low, medium, high, ultra\tWater quality. Quality of water
async_compute_enabled\tdefault, off, on\tAsynchronous compute. Lets the title run work on its asynchronous compute queue
alpha_transmission\tdefault, low, medium, high, ultra\tLight through thin surfaces. Quality of light through thin surfaces (leaves, cloth)
bvh_quality\tdefault, low, medium, high, ultra\tRay-tracing structure quality. Quality of the ray-tracing structures
damage_models_enabled\tdefault, off, on\tDamage models. Damage models of vehicles and objects
decal_quality\tdefault, low, medium, high, ultra\tDecal quality. Quality of decals
decoration_resolution_shift\tdefault, 0, 1, 2, 3\tDecoration texture shift. Resolution of decoration textures, as a power-of-two shift down
deepsurface_quality\tdefault, low, medium, high, ultra\tDeep surface quality. Quality of deep surfaces (snow, mud, sand that deforms)
directional_screen_space_shadow_quality\tdefault, 0, 1, 2, 3\tSun screen-space shadows. Quality of the sun's screen-space shadows
fur_display_quality\tdefault, low, medium, high, ultra\tFur display quality. Quality of fur
grass_lod\tdefault, 0\tGrass detail distance. Distance scale of grass detail
hair_gpu_memory_budget\tdefault, low, medium, high, ultra\tHair memory budget. Memory budget of hair on the card
hair_simulation_quality\tdefault, low, medium, high, ultra\tHair simulation quality. Quality of the hair simulation
lod_scale\tdefault, 0\tObject detail distance. Distance scale of object detail
tex_lod_scale_global\tdefault, 0\tTexture distance, all. Texture detail distance scale, all textures
tex_lod_scale_mat_high\tdefault, 0\tTexture distance, high materials. Texture detail distance scale, high-detail materials
tex_lod_scale_mat_med\tdefault, 0\tTexture distance, medium materials. Texture detail distance scale, medium-detail materials
tex_lod_scale_mat_low\tdefault, 0\tTexture distance, low materials. Texture detail distance scale, low-detail materials
tex_lod_scale_buildings\tdefault, 0\tTexture distance, buildings. Texture detail distance scale, buildings
tex_lod_scale_objects\tdefault, 0\tTexture distance, objects. Texture detail distance scale, objects
tex_lod_scale_hd\tdefault, 0\tTexture distance, HD models. Texture detail distance scale, high-detail models
tex_lod_scale_orphan_hd\tdefault, 0\tTexture distance, lone HD. Texture detail distance scale, high-detail models without a parent
tex_lod_scale_lod\tdefault, 0\tTexture distance, distant. Texture detail distance scale, distant models
tex_lod_scale_slod1\tdefault, 1, 2, 3, 4, 6, 8, 16\tTexture distance, far 1. Texture detail distance scale, far models, level 1
tex_lod_scale_slod2\tdefault, 2, 4, 6, 8, 12, 16, 32\tTexture distance, far 2. Texture detail distance scale, far models, level 2
tex_lod_scale_slod3\tdefault, 4, 8, 12, 16, 24, 32, 64\tTexture distance, far 3. Texture detail distance scale, far models, level 3
tex_lod_scale_slod4\tdefault, 8, 16, 24, 32, 48, 64, 128\tTexture distance, far 4. Texture detail distance scale, far models, level 4
small_cull_threshold\tdefault, 0, 0\tSmall object cull size. Size under which small objects are not drawn
max_tex_upgrades_per_frame\tdefault, 1, 2, 5, 10, 20, 40\tTexture upgrades a frame. Texture detail upgrades the streamer makes a frame at most
texture_streaming_quality\tdefault, low, medium, high, ultra\tTexture streaming quality. Quality of texture streaming
lens_flares_screen_res_div_exponent\tdefault, 0 to 4\tLens flare resolution shift. Resolution of lens flares, as a power-of-two division of the screen
ped_max_texture_quality\tdefault, low, medium, high, ultra\tPeople texture limit. Highest texture quality of people
ped_prop_max_texture_quality\tdefault, low, medium, high, ultra\tPeople props texture limit. Highest texture quality of people's props
pom_quality\tdefault, low, medium, high, ultra\tParallax occlusion quality. Quality of parallax occlusion mapping
rt_directional_shadows\tdefault, low, medium, high, ultra\tRay-traced sun shadows. Ray-traced shadows of the sun
rt_local_shadows\tdefault, low, medium, high, ultra\tRay-traced local shadows. Ray-traced shadows of local lights
rt_lod_light_shadows\tdefault, off, on\tRay-traced distant lights. Ray-traced shadows of distant lights
rt_dynamic_shadows\tdefault, off, on\tRay-traced moving shadows. Ray-traced shadows of moving objects
shadow_alpha_shadow_quality\tdefault, low, medium, high, ultra\tSee-through shadow quality. Quality of shadows of see-through surfaces
shadow_alpha_tinted_shadows\tdefault, off, on\tTinted see-through shadows. Tinted shadows of see-through surfaces
shadow_grass_shadows\tdefault, low, medium, high, ultra\tGrass shadows. Quality of grass shadows
shadow_long_shadows\tdefault, off, on\tLong shadows. Long shadows
shadow_particle_shadows\tdefault, off, on\tParticle shadows. Shadows of particles
shadow_soft_shadows\tdefault, low, medium, high, ultra\tSoft shadows. Soft shadows
sharpen_intensity\tdefault, 0, 0\tSharpening strength (advanced). A second sharpening strength, of the advanced part; no reader of it was found
ssro_sample_count\tdefault, 1, 2, 4, 8\tScreen-space samples. Samples of the screen-space reflection and occlusion
transfer_queues_enabled\tdefault, off, on\tTransfer queues. Lets the title use its transfer queues
tree_quality\tdefault, low, medium, high, ultra\tTree quality. Quality of trees
tree_tessellation_enabled\tdefault, off, on\tTree tessellation. Tessellation of trees
imposter_quality\tdefault, low, medium, high, ultra\tImposter quality. Quality of imposters (flat stand-ins for distant objects)
vehicle_lod_bias\tdefault, -1, -0\tVehicle detail bias. Detail bias of vehicles
vehicle_max_texture_quality\tdefault, low, medium, high, ultra\tVehicle texture limit. Highest texture quality of vehicles
vehicle_hd_count\tdefault, 0, 1, 2, 3, 4, 6, 8\tHigh-detail vehicles. Vehicles in high detail at once
volumetrics_lighting_quality\tdefault, low, medium, high, ultra\tVolumetric lighting quality. Quality of the lighting of volumetric effects
volumetrics_raymarch_resolution_unclamped\tdefault, off, on\tVolumetric full resolution. Ray marching of volumetric effects at an unclamped resolution
water_lighting_quality\tdefault, low, medium, high, ultra\tWater lighting quality. Quality of the lighting of water
water_reflection_res_x\tdefault, 256, 512, 1024, 2048\tWater reflection width. Width of the water reflection
water_reflection_res_y\tdefault, 128, 256, 512, 1024\tWater reflection height. Height of the water reflection
water_reflection_ssr\tdefault, off, on\tWater screen-space reflection. Screen-space reflections on water
water_simulation_quality\tdefault, low, medium, high, ultra\tWater simulation quality. Quality of the water simulation
water_surface_wave_sim_quality\tdefault, low, medium, high, ultra\tWater wave simulation. Quality of the water surface wave simulation
water_tessellation_quality\tdefault, low, medium, high, ultra\tWater tessellation. Tessellation of water
weapon_max_texture_quality\tdefault, low, medium, high, ultra\tWeapon texture limit. Highest texture quality of weapons
world_height_shadow_quality\tdefault, 0, 1, 2, 3\tHeight-map shadow quality. Quality of the world height-map shadows
map_msaa\tdefault, off, on\tMap multisampling. Multisampling of the map
vrs_enabled\tdefault, off, on\tVariable-rate shading. Variable-rate shading
timecycle_quality\tdefault, low, medium, high, ultra\tTime-of-day quality. Quality of the time-of-day effects
manual_mip_bias\tdefault, -2, -1, -0\tTexture level bias. Texture level bias added by hand (below 0 sharper, above 0 blurrier)
frame_warp_reach\t\tFrame-warp reach. Shipped with no documented value set
"""

# Documented value sets that the shipped settings.ini truncates at the decimal point.
RANGE_OVERRIDES = {
    "vehicle_lod_bias": (float, -1.0, 1.0),
    "manual_mip_bias": (float, -2.0, 1.0),
    "sharpen_intensity": (float, 0.0, 2.0),
    "small_cull_threshold": (float, 0.0, 1.0),
    "grass_lod": (float, 0.0, 16.0),
    "lod_scale": (float, 0.0, 16.0),
    "tex_lod_scale_global": (float, 0.0, 128.0),
    "tex_lod_scale_mat_high": (float, 0.0, 128.0),
    "tex_lod_scale_mat_med": (float, 0.0, 128.0),
    "tex_lod_scale_mat_low": (float, 0.0, 128.0),
    "tex_lod_scale_buildings": (float, 0.0, 128.0),
    "tex_lod_scale_objects": (float, 0.0, 128.0),
    "tex_lod_scale_hd": (float, 0.0, 128.0),
    "tex_lod_scale_orphan_hd": (float, 0.0, 128.0),
    "tex_lod_scale_lod": (float, 0.0, 128.0),
    "lens_flares_screen_res_div_exponent": (int, 0, 4),
}

# LARP_* variables a GozVI build must keep honouring untouched. Union of the 107
# names the base project's launcher hands straight through and every LARP_* row in the upstream layer's README
# troubleshooting table. GozVI must never clear, rewrite or reject these.
PASSTHROUGH = """LARP_ADAPTIVE_MIP_LIMITS LARP_ANISO_16 LARP_ASYNC_RESIDENT LARP_AUDIO_LOGICAL_CAP
LARP_AUDIO_MIXER_DEMOTE LARP_AUDIO_PACER_HIRES LARP_AUDIO_PRIO LARP_AUDIO_SPATIAL_PCM LARP_AUDIO_TELEMETRY
LARP_AUDIO_TIMING LARP_BG_ECORES LARP_BOOST_CAP LARP_BUDGET_ZERO_AT_CLOSE LARP_BUFFER_SEQ_ISOLATE
LARP_CACHE_DIR LARP_CARD_CLOCK LARP_CONTROLS LARP_COPY_MEMO LARP_COPY_SLABS_MB LARP_CORES LARP_CS_SPIN_FLOOR
LARP_D3D12_BG_MODE LARP_DEEP_BARRIERS LARP_DEFERRED_DRAIN LARP_DESC_WAIT_ON_ADDR LARP_DISCARD_ZERO
LARP_DLSS_KEEP_SR LARP_DLSS_RR_SCALE LARP_DOF LARP_DRAW_BORROW_FED LARP_DSTORAGE_BARRIER_PRIO
LARP_DSTORAGE_FAST_EMPTY_PROBE LARP_DSTORAGE_LOW_IO_PRIO LARP_DSTORAGE_SHIELD LARP_DSTORAGE_SKIP_EMPTY_WAKE
LARP_FG_BACKEND LARP_FILL_AT_CLOSE LARP_FIXUP_MISS_REPORT LARP_FIX_BOUND_SPLIT_RENDER_RES LARP_FRAME_CAP
LARP_FRAME_GENERATOR LARP_FRAME_PACING LARP_FRAME_PACING_FPS LARP_FULL_REFLECTIONS LARP_GPU_UNTILE_SW4KB
LARP_GUEST_LARGE_PAGES LARP_HDR LARP_HDR_AUTO LARP_HDR_MAX_NITS LARP_HDR_PAPER_WHITE LARP_HDR_SHOTS
LARP_HDR_TONEMAP LARP_HDR_VIGNETTE LARP_HELPER_AT_ENTRY LARP_HITCH_MS LARP_HOST_BOUNDED_REAP
LARP_HOST_OFFLOCK_PREP LARP_HOST_RAM_FLOOR_MB LARP_INFLATE_CACHE_MB LARP_IN_WORLD_PIPELINE_WORKERS
LARP_JOINWAKE_5DF640 LARP_JOIN_WAKE LARP_KEEP_DRAWN_PIPELINES LARP_KEEP_GRAPHICS_PIPELINES
LARP_KEEP_LASTING_PIPELINES LARP_LAZY_PIPELINES LARP_LIGHTING_SPLIT_4WAY LARP_LOG_HITCH_DETAIL
LARP_MAIN_PRIO LARP_MESH_DRAIN LARP_MFG_UNLOCKER LARP_MFG_UNLOCKER_DLL LARP_MIPS_FAST_EMPTY_DRAIN
LARP_MIXED_INPUT LARP_NATIVE_FENCE_WAIT LARP_OWNED LARP_PACKFILE_CACHE LARP_PAD_PARTIAL_TRIGGER
LARP_PHASE_AWARE_SPIN LARP_PIPELINE_BANNER LARP_PLACE_VALUES LARP_PLANE_MAIN_HEAP LARP_PREWARM_TIER
LARP_PSO_IDLE_HYDRATE LARP_RAM_TRIM LARP_READONLY_EXTENT_CACHE LARP_RECOMP LARP_RECOMP_TUPDATE_OPT
LARP_RECORDER_WORKERS LARP_REFLEX_CPU_SLEEP LARP_REGIONS_SEQLOCK LARP_RESET_TARGET_VIEWS LARP_RESOLUTION
LARP_RR_CHECK LARP_RR_HOLD_FRAMES LARP_RR_IN_ORDER LARP_RR_PREWARM_SR LARP_RR_RAW LARP_RR_SPECULAR_MOTION
LARP_RT_OWN_COMPACTION LARP_S3_FAST_CLEAR LARP_SCRIPT_GUARD LARP_SECONDARY_MIP_BIAS LARP_SENDPREP
LARP_SHADER_DENSE_USER_DATA LARP_SHADER_REPLACE LARP_SHADER_TUNE_JSON LARP_SHED_DXIL LARP_SKIP_PIPELINES
LARP_SLOW_SUBMIT_MS LARP_SMT_POLICY LARP_SNAPSHOT_SCATTER LARP_SNAPSHOT_WIPE LARP_STACKS_AT_KILL
LARP_STREAM_SCORE LARP_STREAM_SPEED_RULE LARP_SUBMIT_PHASE_CLOCKS LARP_SUBRENDER_CAP
LARP_SUBRENDER_UNLOCK_WAKE LARP_SUBRENDER_WORKERS LARP_SYSDEP_EXACT_WAKE LARP_SYSDEP_LINKED_RECHECK
LARP_TABLE_MEMO LARP_TEXEVENTS_OURS_ASYNC LARP_TEXTURE_BIAS LARP_TEX_UPLOAD_BOUND_MB LARP_THIN_PRIORITY
LARP_TITLE_WATCHDOG LARP_TTAS_SPINFIX LARP_TUPDATE_JOB_TRACE LARP_V2_ALLOC_RECYCLE LARP_V2_BIND_DEDUP
LARP_V2_DESC_FAST LARP_V2_NARROW_RT_BARRIERS LARP_W4_GUEST_READ_FAST LARP_W4_PLACED_SRV_CACHE
LARP_W4_STAGE_ELIDE LARP_WCDEMAND_FAST LARP_WC_KEEP LARP_XMEM_LAZY_COMMIT""".split()

# Frame-rate presets the launcher and the CLI must offer in this exact order. The shipped
# settings.ini comment only admits 20/30/40/60, which the live install already exceeds.
FRAME_RATE_PRESETS = [30, 60, 120, 240, 360, 480, 600, 720]
# Panel refresh this rig is assumed to have. Reported, never measured on disk: presets above it
# cannot be presented and exist for future panels and for testing.
ASSUMED_PANEL_HZ = 240
# The ceiling the person stated for both frame-rate keys. Above it a value is refused, never
# clamped down to 720: a tool that writes 720 for an ask of 721 is lying about the ask.
FRAME_RATE_CEILING = 720

# the upstream layer's Windows launcher clears these before launch, so a stale shell value cannot
# beat the saved setting. Source: upstream 0.9.1 README, "Optional environment variables".
CLEAR_LIST = [
    "LARP_FRAME_PACING",
    "LARP_HDR_PAPER_WHITE",
    "LARP_RR_RAW",
    "LARP_ANISO_16",
    "LARP_FULL_REFLECTIONS",
    "LARP_SECONDARY_MIP_BIAS",
]


# --- field helpers ----------------------------------------------------------

# --- two-tier settings model (metadata only; no key is renamed) --------------
GROUPS = [
    ("output", "Output and display"),
    ("upscaling", "Upscaling, frame generation and latency"),
    ("frame-pacing", "Frame pacing and the frame-rate cap"),
    ("lighting-shadows", "Lighting and shadows"),
    ("geometry-streaming", "Geometry and streaming"),
    ("world-density", "World density and detail"),
    ("effects", "Screen effects"),
    ("memory-budget", "Memory budget"),
    ("shaders-pipelines", "Shaders and pipelines"),
    ("cpu-threads", "CPU and threads"),
    ("input", "Input"),
    ("mods", "Mods"),
    ("runtime", "Paths and diagnostics"),
    ("presets", "Quality presets"),
    ("compat", "Alias output"),
    ("title-quality", "Title quality (advanced)"),
]

GROUP_BY_KEY = {
    "display_mode": "output", "monitor": "output", "resolution": "output", "hdr": "output",
    "hdr_auto": "output", "hdr_paper_white": "output", "hdr_max_nits": "output",
    "hdr_tonemap": "output", "hdr_peak_brightness": "output", "hdr_black_level": "output",
    "hdr_brightness": "output", "scaling_mode": "output", "taa": "output", "gamma": "output",
    "ultrawide": "output", "uw_map": "output", "overlay": "output", "overlay_scale": "output",
    "overlay_position": "output", "overlay_opacity": "output",
    "quality_preset": "presets",
    "upscaler": "upscaling", "upscaler_mode": "upscaling", "upscaler_sharpening": "upscaling",
    "upscaler_sharpener": "upscaling", "dlss_preset": "upscaling", "dlss_nr": "upscaling",
    "dlss_nr_build": "upscaling", "ray_reconstruction": "upscaling", "rr_raw": "upscaling",
    "rr_rt_blend": "upscaling", "aniso_16": "upscaling", "full_reflections": "upscaling",
    "secondary_mip_bias": "upscaling", "manual_mip_bias": "upscaling", "ui_half": "upscaling",
    "texture_detail": "geometry-streaming", "view_distance": "geometry-streaming",
    "color_filter": "effects", "vignette": "effects", "aim_vignette": "effects",
    "dark_edges": "effects", "heat_haze": "effects", "depth_of_field": "effects",
    "motion_blur": "effects", "rain_fix": "effects", "weather_fix": "effects",
    "hair_tile_shadows": "effects", "amd_glass_prepass": "effects",
    "draw_scale": "world-density", "crowd_density": "world-density", "traffic_density": "world-density",
    "rate": "frame-pacing", "lock_frame_rate": "frame-pacing", "desired_frame_rate": "frame-pacing",
    "pacing": "frame-pacing", "pacing_fps": "frame-pacing", "vsync": "frame-pacing",
    "no_tearing": "frame-pacing", "sync_interval": "frame-pacing", "background_fps": "frame-pacing",
    "max_refresh": "frame-pacing", "swapchain_buffers": "frame-pacing", "reflex": "frame-pacing",
    "reflex_cpu_sleep": "frame-pacing", "sl_reflex_sleep": "frame-pacing",
    "sl_reflex_limit": "frame-pacing", "reflex_with_xefg": "frame-pacing",
    "generation": "upscaling", "generator": "upscaling", "mfg_unlocker": "upscaling",
    "mfg_unlocker_dll": "upscaling", "xess_fg": "upscaling", "fg_hudless": "upscaling",
    "frame_warp": "upscaling",
    "preload_threads": "cpu-threads", "pipeline_workers": "cpu-threads",
    "in_world_pipeline_workers": "cpu-threads", "bg_ecores": "cpu-threads",
    "emit_alias_keys": "compat",
}

SECTION_GROUP = {"runtime": "runtime", "frame": "frame-pacing", "memory": "memory-budget",
                 "shaders": "shaders-pipelines", "input": "input", "mods": "mods", "compat": "compat"}

TITLE_GROUP_RULES = [
    ("lighting-shadows", ("shadow", "lighting", "_gi", "illumination", "bvh", "rt_", "volumetric",
                          "alpha_transmission", "pom", "decal", "mirror", "reflection", "height")),
    ("geometry-streaming", ("tex_", "texture", "lod", "distance", "stream", "imposter", "tessellation",
                            "deepsurface", "fur", "hair", "particle", "transfer", "cull", "warp")),
    ("world-density", ("water", "tree", "grass", "vehicle", "people", "ped_", "crowd", "traffic",
                       "timecycle")),
    ("effects", ("lens", "sharpen", "motion", "map_msaa", "vrs", "gamma", "taa", "async_compute",
                 "damage", "decoration")),
]

BASIC = {
    "graphics.display_mode", "graphics.resolution", "graphics.hdr", "graphics.upscaler",
    "graphics.upscaler_mode", "graphics.quality_preset", "graphics.motion_blur",
    "graphics.depth_of_field", "graphics.vignette", "graphics.texture_detail",
    "frame.rate", "frame.lock_frame_rate", "frame.generation", "frame.vsync",
}

PRESET_BUNDLES = {
    "performance": {
        "graphics.upscaler_mode": "performance",
        "graphics.texture_detail": "1 level down",
        "graphics.crowd_density": "75%",
        "graphics.traffic_density": "75%",
        "graphics.heat_haze": False,
        "frame.generation": "2x",
    },
    "balanced": {
        "graphics.upscaler_mode": "balanced",
        "graphics.texture_detail": "full",
        "graphics.crowd_density": "100%",
        "graphics.traffic_density": "100%",
        "graphics.heat_haze": True,
        "frame.generation": "2x",
    },
    "quality": {
        "graphics.upscaler_mode": "quality",
        "graphics.texture_detail": "full",
        "graphics.crowd_density": "150%",
        "graphics.traffic_density": "150%",
        "graphics.heat_haze": True,
        "frame.generation": "2x",
    },
    "cinematic": {
        "graphics.upscaler_mode": "native",
        "graphics.texture_detail": "full",
        "graphics.crowd_density": "150%",
        "graphics.traffic_density": "150%",
        "graphics.heat_haze": True,
        "frame.generation": "off",
    },
}

MATURITY = {
    "frame.generation": ("unverified",
                         "This install reads frame_generation = 4x yet generation never engages: the driver "
                         "refuses the MFG Unlocker's nvngx_dlssg.dll, so no generated frames are presented."),
    "frame.generator": ("unverified",
                        "dlss is selected, but the generated frames never arrive (see frame.generation)."),
    "frame.mfg_unlocker": ("unverified",
                           "The install carries the unlocker, but its nvngx_dlssg.dll is refused by the "
                           "driver on this machine, so unlocking changes nothing today."),
    "frame.desired_frame_rate": ("inert",
                                 "No reader in either project: The upstream layer's own commentary says 'no reader of it was "
                                 "found', and the base project ships the same title key unused."),
    "graphics.dlss_nr": ("unverified",
                         "DLSS 5 Neural Rendering needs an installed, signed model, and it is mutually "
                         "exclusive with the MFG Unlocker: the unlocker owns the command-list vtable slots."),
    "graphics.title.texture_quality": ("inert", "Written by the launcher, read by nothing."),
    "graphics.title.graphics_quality_preset": ("inert",
                                               "The title's preset number; the upstream layer's commentary: 'no reader of "
                                               "it was found'."),
    "graphics.title.sharpen_intensity": ("inert", "A second sharpening strength with no reader."),
    "graphics.quality_preset": ("supported",
                                "Launcher-side bundle; x-gozvi.presets.quality says exactly what it sets."),
}

# Newer larp-lineage builds (105-key settings schema) renamed 21 texture keys. The rename is 1:1
# and systematic; the 19 are spelled out in runners/issues.json issue runners-001, and
# texture_distance_buildings / texture_distance_objects follow the same rule and complete the 21
# that issue counts. Canonical names stay the older ones (the merge base is the base project); the new names
# are accepted as aliases on read and emitted beside the canonical name on write.
NEW_SCHEMA_ALIASES = {
    "lod_scale": "object_detail_distance",
    "tex_lod_scale_global": "texture_distance_all",
    "tex_lod_scale_mat_high": "texture_distance_high_mat",
    "tex_lod_scale_mat_med": "texture_distance_medium_mat",
    "tex_lod_scale_mat_low": "texture_distance_low_mat",
    "tex_lod_scale_slod1": "texture_distance_far_1",
    "tex_lod_scale_slod2": "texture_distance_far_2",
    "tex_lod_scale_slod3": "texture_distance_far_3",
    "tex_lod_scale_slod4": "texture_distance_far_4",
    "tex_lod_scale_lod": "texture_distance_distant",
    "tex_lod_scale_hd": "texture_distance_hd_models",
    "tex_lod_scale_orphan_hd": "texture_distance_lone_hd",
    "tex_lod_scale_buildings": "texture_distance_buildings",
    "tex_lod_scale_objects": "texture_distance_objects",
    "decoration_resolution_shift": "decoration_texture_shift",
    "manual_mip_bias": "texture_level_bias",
    "max_tex_upgrades_per_frame": "texture_upgrades_a_frame",
    "ped_max_texture_quality": "people_texture_limit",
    "ped_prop_max_texture_quality": "people_props_texture_limit",
    "vehicle_max_texture_quality": "vehicle_texture_limit",
    "weapon_max_texture_quality": "weapon_texture_limit",
}

def _f(js, desc, env=None, target=None, vodka=None, lmb=None, note=None,
       encode=None, roundtrip=True, doc=None, presets=None):
    meta = {
        "description": desc,
        "x-target": target or ("env" if env else "runtime-config"),
        "x-env": env,
        "x-vodka": vodka,
        "x-lmb": lmb,
    }
    if note:
        meta["x-note"] = note
    if encode:
        meta["x-encode"] = encode
    if doc:
        meta["x-doc"] = doc
    if presets:
        meta["x-presets"] = presets
    meta["x-roundtrip"] = bool(roundtrip and (vodka or lmb))
    node = dict(js)
    node.update(meta)
    return node


def B(default, desc, **kw):
    return _f({"type": "boolean", "default": default}, desc, **kw)


def I(lo, hi, default, desc, **kw):
    return _f({"type": "integer", "minimum": lo, "maximum": hi, "default": default}, desc, **kw)


def N(lo, hi, default, desc, **kw):
    return _f({"type": "number", "minimum": lo, "maximum": hi, "default": default}, desc, **kw)


def E(values, default, desc, **kw):
    return _f({"type": "string", "enum": values, "default": default}, desc, **kw)


def T(default, desc, pattern=None, **kw):
    js = {"type": "string", "default": default}
    if pattern:
        js["pattern"] = pattern
    return _f(js, desc, **kw)


def TN(desc, **kw):
    return _f({"type": ["string", "null"], "default": None}, desc, **kw)


def AI(nodes, default, desc, **kw):
    return _f({"anyOf": nodes, "default": default}, desc, **kw)


# --- sections ---------------------------------------------------------------
RUNTIME = {
    "game_dir": TN(
        "Root folder that holds the Xbox Series (GDK) game files; both runtimes start from this one path.",
        target="launcher",
        note="The upstream layer asks for it under Settings > Launcher > Folders; the base project keeps it in game-dir.txt.",
    ),
    "data_dir": TN(
        "Saves, crash logs and screenshots; null keeps the runtime default (%LOCALAPPDATA%\\larp\\data).",
        env="LARP_DATA_DIR",
    ),
    "cache_dir": TN(
        "Shader and pipeline cache; null keeps the runtime default (%LOCALAPPDATA%\\larp\\cache).",
        env="LARP_CACHE_DIR",
    ),
    "dlss_dir": T("dlss", "Folder holding nvngx_dlss.dll and nvngx_dlssd.dll.", env="LARP_DLSS_PATH"),
    "fsr_dir": T("fsr", "Folder holding the AMD FidelityFX upscaler and frame-generation DLLs.",
                 env="LARP_FSR_PATH"),
    "streamline_dir": T("streamline", "Folder holding NVIDIA Streamline (DLSS frame generation, Reflex).",
                        env="LARP_STREAMLINE_DIR"),
    "xess_dir": T("xess", "Folder holding libxess.dll and libxess_fg.dll.", env="LARP_XESS_PATH"),
    "log_file": TN("Explicit log path; null writes the rotating log beside the runtime.", env="LARP_LOG_FILE"),
    "clear_inherited_env": B(
        True,
        "Clear the upstream layer's six launcher-cleared LARP_* variables before launch so a stale shell value cannot override this file.",
        target="launcher",
        note="See x-gozvi.env_clear_list; disabling this makes inherited environment win over gozvi.toml.",
    ),
    "title_watchdog": B(True, "Restart the title's watchdog arbitration when it stalls.", env="LARP_TITLE_WATCHDOG"),
    "script_guard": B(True, "Recover from two known script crashes on game 1.0.2.1.", env="LARP_SCRIPT_GUARD",
                      note="The upstream layer only; set false only to reproduce a crash."),
    "dred": E(["off", "hw"], "off", "Direct3D 12 GPU crash breadcrumbs.", env="LARP_D3D12_DRED"),
    "hitch_ms": I(0, 10000, 65, "Log frames at or above this many milliseconds; 0 disables hitch reports.",
                  env="LARP_HITCH_MS"),
    "log_hitch_detail": B(False, "Add the per-stage submission breakdown to every hitch report.",
                          env="LARP_LOG_HITCH_DETAIL"),
    "bg_ecores": B(True, "Place background work on hybrid-CPU efficiency cores.", env="LARP_BG_ECORES"),
}

GRAPHICS = {
    "quality_preset": E(
        ["performance", "balanced", "quality", "cinematic", "custom"], "custom",
        "Which bundle of Advanced values the launcher applied; any hand-edited Advanced key makes this `custom`.",
        target="launcher",
        note="x-gozvi.presets.quality holds the exact bundle each name applies and is the only definition of "
             "it. The launcher applies the bundle and flips this to `custom` on any manual Advanced change; "
             "validate.py refuses a preset whose bundled keys disagree with it.",
    ),
    "display_mode": E(
        ["default", "borderless", "windowed", "fullscreen"], "borderless",
        "Window mode for the title's swap chain.",
        env="LARP_DISPLAY_MODE",
        vodka="settings.ini[picture].display_mode",
        lmb="display.display_mode",
        note="The upstream layer offers default/borderless/windowed; fullscreen is the base project's extra value and is accepted only by a base-project-derived runtime.",
    ),
    "monitor": T("primary", "Monitor to present on: primary, a 1-based index, or a \\\\.\\DISPLAYn path.",
                 pattern=r"^(primary|[1-9]|\\\\\.\\DISPLAY[0-9]+)$", env="LARP_MONITOR", lmb="display.monitor",
                 note="The upstream layer picks the display in the launcher only; the base project also takes LARP_MONITOR."),
    "resolution": T(
        "auto", "Output resolution, auto, or default (leave the title's own).",
        pattern=r"^(auto|default|monitor|[1-9][0-9]{2,4}x[1-9][0-9]{2,4})$",
        env="LARP_RESOLUTION",
        vodka="settings.ini[picture].scaling_mode",
        lmb="display.resolution",
        note="The upstream layer keeps the output size in the launcher; an explicit resolution wins over ultrawide\\uw-options.ini.",
    ),
    "hdr": E(
        ["default", "off", "on"], "default", "HDR10 output (BT.2020 PQ); needs Windows HDR on for the display.",
        env="LARP_HDR", vodka="settings.ini[picture].hdr", lmb="graphics.hdr",
        note="Defaults disagree: The upstream layer ships 'default' (the title's own value), the base project ships off. GozVI "
             "keeps the upstream layer's conservative default; the shipped example pins 'on' because that install runs HDR.",
    ),
    "hdr_auto": B(True, "Pick the HDR peak from the display's reported capabilities.", env="LARP_HDR_AUTO",
                  lmb="graphics.hdr_auto", note="The base project only."),
    "hdr_paper_white": I(80, 500, 150, "HUD, menu and overlay brightness in nits.", env="LARP_HDR_PAPER_WHITE",
                         vodka="settings.ini[picture].hdr_paper_white", lmb="graphics.hdr_paper_white",
                         note="The upstream layer's launcher clears LARP_HDR_PAPER_WHITE, so the exported value only survives a direct launch."),
    "hdr_max_nits": AI([{"const": "display"}, {"type": "integer", "minimum": 200, "maximum": 10000}], "display",
                       "Peak brightness the tone mapper targets; display follows the monitor.",
                       env="LARP_HDR_MAX_NITS", lmb="graphics.hdr_max_nits"),
    "hdr_peak_brightness": AI([{"type": "integer", "minimum": 400, "maximum": 4000}, {"const": "default"}],
                              "default", "Brightest highlights the title targets, in nits.",
                              vodka="settings.ini[picture].hdr_peak_brightness",
                              note="The upstream layer only: 400 to 2000 in steps of 100, or 2500/3000/4000; the game defaults to 1000."),
    "hdr_black_level": I(0, 100, 50, "Shadow depth; lower is deeper.",
                         vodka="settings.ini[picture].hdr_black_level", note="The upstream layer only."),
    "hdr_brightness": I(0, 100, 50, "Overall brightness within the peak limit.",
                        vodka="settings.ini[picture].hdr_brightness", note="The upstream layer only."),
    "hdr_tonemap": E(["renodrt", "renodx", "psychov", "aces", "dice", "reinhard", "game", "off"], "game",
                     "Tone mapper used when HDR is on.", env="LARP_HDR_TONEMAP", lmb="graphics.hdr_tonemap",
                     note="The base project only; the upstream layer has no tone-map switch."),
    "upscaler": E(["default", "off", "dlss", "fsr", "xess"], "dlss", "What upscales the picture.",
                  env="LARP_UPSCALER", vodka="settings.ini[picture].upscaler", lmb="graphics.upscaler"),
    "upscaler_mode": E(
        ["default", "native", "ultra quality", "quality", "balanced", "performance", "ultra performance"],
        "quality", "Render size while the upscaler runs, as a fraction of the output.",
        env="LARP_UPSCALER_SCALE", vodka="settings.ini[picture].upscaler_mode", lmb="graphics.upscaler_mode",
        encode={"ultra quality": "ultra-quality", "ultra performance": "ultra-perf"},
        note="The env spelling hyphenates the two-word modes; the upstream layer's settings.ini file keeps the space.",
    ),
    "upscaler_sharpening": N(0.0, 1.0, 0.8, "Sharpening strength applied after upscaling.",
                             env="LARP_SHARPENING", vodka="settings.ini[picture].upscaler_sharpening"),
    "upscaler_sharpener": E(["default", "rcas", "cas"], "default", "Sharpening filter used with DLSS.",
                            env="LARP_SHARPENER", vodka="settings.ini[picture].upscaler_sharpener"),
    "dlss_preset": E(["default", "j", "k", "l", "m"], "k", "DLSS model preset.",
                      env="LARP_DLSS_PRESET", lmb="graphics.dlss_preset",
                      note="The base project ships k; the upstream layer leaves the preset to the driver."),
    "dlss_nr": B(False, "DLSS 5 Neural Rendering.", env="LARP_DLSS_NR", lmb="graphics.dlss_nr",
                 note="The upstream layer installs the model under System > Runtimes and points LARP_DLSS_NR_PATH at it."),
    "dlss_nr_build": E(["standard", "fp16"], "standard", "Neural Rendering model build.", lmb="graphics.dlss_nr_build"),
    "ray_reconstruction": E(["default", "off", "on"], "on", "Use DLSS to denoise ray-traced reflections and shadows.",
                            env="LARP_RR", vodka="settings.ini[picture].ray_reconstruction", lmb="graphics.rr_mode"),
    "rr_raw": B(
        False,
        "Raw reflections: trace at the full render size and hand the result unfiltered to Ray Reconstruction.",
        env="LARP_RR_RAW", vodka="env-only",
        note="upstream 0.9.1 exposes this only as an env var and its launcher clears it; GozVI makes it a first-class key.",
    ),
    "rr_rt_blend": E(["auto", "off", "0", "0.5", "0.75", "raw", "bypass"], "auto",
                     "How much of the ray-traced result Ray Reconstruction blends back.", env="LARP_RR_RT_BLEND",
                     lmb="graphics.rr_rt_blend", note="The base project only; `raw` overlaps the upstream layer's rr_raw key."),
    "aniso_16": B(True, "Force 16x anisotropic filtering instead of the title's own.", env="LARP_ANISO_16",
                  lmb="graphics.aniso_16"),
    "full_reflections": B(False, "Trace reflections at full detail at every quality level.",
                          env="LARP_FULL_REFLECTIONS", lmb="graphics.full_reflections", note="The upstream layer only."),
    "secondary_mip_bias": E(["default", "sharp", "soft", "off"], "sharp", "Texture sharpness under upscaling.",
                            env="LARP_SECONDARY_MIP_BIAS", note="The upstream layer only."),
    "texture_detail": E(["default", "full", "1 level down", "2 levels down"], "full",
                        "Stream textures coarser than asked, at every distance.",
                        env="LARP_TEXTURE_DETAIL", vodka="settings.ini[picture].texture_detail"),
    "manual_mip_bias": N(-2.0, 1.0, 0.0, "Mip bias applied by hand (below 0 sharper, above 0 blurrier).",
                         env="LARP_MIP_BIAS", lmb="graphics.manual_mip_bias"),
    "color_filter": I(0, 100, 0, "Reduce the yellow cast of the rendered picture, in percent.",
                      env="LARP_COLOR_FILTER", vodka="settings.ini[picture].color_filter"),
    "vignette": B(True, "Darken the corners of the picture.", env="LARP_VIGNETTE",
                  vodka="settings.ini[picture].vignette", lmb="graphics.vignette",
                  note="both projects default on; this install has it off."),
    "aim_vignette": B(True, "Darken the corners and shift exposure while aiming or driving fast.",
                      env="LARP_AIM_VIGNETTE", vodka="settings.ini[picture].aim_vignette", lmb="graphics.aim_vignette"),
    "dark_edges": B(True, "Darken the borders of the picture.", env="LARP_DARK_EDGES",
                    vodka="settings.ini[picture].dark_edges", lmb="graphics.dark_edges"),
    "heat_haze": B(True, "Shimmer above hot surfaces.", env="LARP_HEAT_HAZE",
                   vodka="settings.ini[picture].heat_haze", lmb="graphics.heat_haze"),
    "depth_of_field": B(True, "Depth-of-field blur.", env="LARP_DEPTH_OF_FIELD",
                        vodka="settings.ini[picture].depth_of_field", lmb="graphics.depth_of_field"),
    "motion_blur": B(True, "Motion blur on camera and object movement.",
                     vodka="settings.ini[picture].motion_blur",
                     note="File-only in the upstream layer: no documented LARP_* variable."),
    "rain_fix": B(True, "Restore missing rain on game 1.0.2.1.", env="LARP_RAIN_FIX",
                  vodka="settings.ini[picture].rain_fix", lmb="graphics.rain_fix"),
    "weather_fix": B(True, "Weather and transition fixes.", env="LARP_WEATHER_FIX", lmb="graphics.weather_fix",
                     note="The base project only."),
    "hair_tile_shadows": B(True, "Tile-packed hair shadows.", env="LARP_HAIR_TILE_SHADOWS",
                           lmb="graphics.hair_tile_shadows", note="The base project only."),
    "amd_glass_prepass": E(["auto", "off", "on"], "auto", "Car-glass pre-pass shader.",
                           env="LARP_AMD_GLASS_PREPASS",
                           note="The upstream layer only, Radeon: auto enables it on selected RX 7000 cards."),
    "draw_scale": E(["default", "20%", "30%", "40%", "50%", "60%", "70%", "80%", "90%", "100%", "125%", "150%"],
                    "100%", "Draw-distance scale.",
                    env="LARP_DRAW_SCALE", vodka="settings.ini[picture].draw_scale", note="The upstream layer only."),
    "crowd_density": E(["default", "0%", "10%", "25%", "40%", "50%", "65%", "75%", "85%", "100%", "125%", "150%"],
                       "100%", "Pedestrian density.", env="LARP_CROWD_DENSITY",
                       vodka="settings.ini[picture].crowd_density", note="The upstream layer only."),
    "traffic_density": E(["default", "0%", "10%", "25%", "40%", "50%", "65%", "75%", "85%", "100%", "125%", "150%"],
                         "100%", "Traffic density.", env="LARP_TRAFFIC_DENSITY",
                         vodka="settings.ini[picture].traffic_density", note="The upstream layer only."),
    "scaling_mode": E(["default", "1/1", "1/2", "2/3", "3/4", "4/5", "5/6", "7/8", "9/10", "11/12", "14/15",
                       "29/30"], "default", "The title's own render scale, before any upscaler.",
                      vodka="settings.ini[picture].scaling_mode"),
    "taa": AI([{"type": "integer", "minimum": 0, "maximum": 2}, {"const": "default"}], "default",
              "The title's temporal anti-aliasing mode.", vodka="settings.ini[picture].taa"),
    "gamma": AI([{"type": "integer", "minimum": 0, "maximum": 30}, {"const": "default"}], "default",
                "Gamma offset applied by the title.", vodka="settings.ini[picture].gamma"),
    "ui_half": E(["default", "on", "off"], "default", "Draw the interface at half resolution.",
                 lmb="graphics.ui_half", note="The base project only."),
    "view_distance": N(0.0, 3.0, 1.0, "Object detail distance multiplier.",
                       env="LARP_LOD_SCALE_DEFAULT", lmb="graphics.view_distance",
                       note="The base project exposes it as view_distance; the title's own lod_scale stays in graphics.title."),
    "ultrawide": B(False, "Built-in VI-Ultrawide HUD and aspect fixes.", env="LARP_ULTRAWIDE",
                   note="Ignored when resolution is explicit."),
    "uw_map": E(["default", "plane"], "default", "Draw the interface into a separate buffer at HUD layout size.",
                env="LARP_UW_MAP", note="The upstream layer only, Series X at 3440x1440 or 2560x1080."),
    "overlay": E(["off", "simple", "full"], "off", "Performance overlay mode started at launch.",
                 env="LARP_PERF_OVERLAY", note="Cycling the overlay key still changes it for the session."),
    "overlay_scale": I(75, 200, 100, "Performance overlay scale, in percent.", env="LARP_PANEL_SCALE"),
    "overlay_position": E(["top-left", "top-right", "bottom-left", "bottom-right"], "top-left",
                          "Performance overlay corner.", env="LARP_PANEL_POSITION"),
    "overlay_opacity": I(40, 100, 80, "Overlay, menu and notice background opacity, in percent.",
                         env="LARP_OVERLAY_OPACITY"),
}

FRAME = {
    "rate": AI([{"type": "integer", "minimum": 0, "maximum": FRAME_RATE_CEILING},
                {"enum": ["menu", "auto", "unlimited"]}], 120,
               "Cap on presented frames per second; 0 (or `unlimited`) means uncapped.",
               env="LARP_FRAME_RATE", vodka="settings.ini[picture].frame_rate", lmb="display.frame_rate",
               presets=FRAME_RATE_PRESETS,
               note="The comment shipped next to frame_rate in the upstream layer's settings.ini lists only "
                    "'default, 20, 30, 40, 60', yet that install holds frame_rate = 120 and the runtime "
                    "accepts it: the documented value list is stale, and LARP_FRAME_RATE wins over the file. "
                    "The base project's own list is menu/auto/unlimited/30..300. This is the PRESENTED-frame target, not "
                    "the render rate: with frame generation on the internal rate is rate/multiplier, so 4x "
                    "at a 240 cap renders at 60. Nothing in the toolchain may treat the cap as a "
                    "render-rate target. The ceiling is 720, the capacity the person stated: 721 is "
                    "refused by the validator and the CLI, never clamped to 720. A value between the "
                    "steps below the ceiling (137, say) is accepted with a note: the steps are the "
                    "presets, not the range."),
    "lock_frame_rate": B(True, "Treat `rate` as authoritative: the launcher applies it verbatim and refuses to "
                               "substitute auto, unlimited or a panel-derived value for it.",
                         target="launcher",
                         note="GozVI owns this intent. neither project has a lock switch: The upstream layer keeps the cap in "
                              "settings.ini and lets LARP_FRAME_RATE override it, the base project keeps display.frame_rate beside "
                              "a separate pacing target. With lock off the launcher may follow the panel instead."),
    "desired_frame_rate": AI([{"type": "integer", "minimum": 0, "maximum": FRAME_RATE_CEILING},
                              {"const": "default"}], 60,
                             "Rate the title is told to aim for, kept beside the cap.",
                             vodka="settings.ini[untested].desired_fps", lmb="graphics.game.desired_fps",
                             note="No reader in either project today: The upstream layer's own commentary says 'A frame rate the "
                                  "title keeps beside the cap; no reader of it was found', and the base project ships desired_fps "
                                  "as a title key with no consumer. GozVI defines the slot and does not pretend "
                                  "it works; nothing here changes the cap. The ceiling is 720, the capacity the person "
                                  "stated; 721 is refused, never clamped to 720."),
    "pacing": E(["off", "smooth", "static"], "smooth", "Frame pacing when the game runs below the cap.",
                env="LARP_FRAME_PACING", vodka="settings.ini[picture].frame_pacing", lmb="display.frame_pacing",
                encode={"off": "0", "smooth": "1", "static": "static"},
                note="The upstream layer's value is a boolean (1/0); the base project's third value `cap` means 'let the cap do the pacing', which GozVI writes as pacing off."),
    "pacing_fps": AI([{"type": "number", "minimum": 1.0, "maximum": 999.0}, {"const": "auto"}], "auto",
                     "Explicit pacing rate when pacing is on.", env="LARP_FRAME_PACING_FPS", lmb="display.pacing_fps",
                     note="The base project only."),
    "generation": E(["off", "2x", "3x", "4x", "5x", "6x"], "2x", "Generated pictures between the title's frames.",
                    env="LARP_FRAME_GENERATION", vodka="settings.ini[picture].frame_generation",
                    lmb="graphics.frame_generation",
                    note="Shipped default is 2x: it works on every RTX generation plus FSR and XeSS, while 3x-6x "
                         "on the vendor paths need the MFG Unlocker on RTX 20/30/40. frame.generator = mvfg "
                         "reaches the same multiplier on any card without it. The shipped example pins 4x because that install "
                         "runs 4x with the unlocker. The base project also splits generation into fg_multiplier and xess_fg."),
    "generator": E(["default", "dlss", "fsr", "xess", "mvfg"], "dlss", "What generates the pictures between frames.",
                   env="LARP_FRAME_GENERATOR", vodka="settings.ini[picture].frame_generator",
                   lmb="graphics.frame_generator",
                   note="mvfg is the layer's own generator: it needs neither vendor's runtime, so it "
                        "runs on any card, and it makes up to 5 frames to each (6x). The other three "
                        "call NVIDIA's, AMD's or Intel's library, whose own count caps them."),
    "mfg_unlocker": E(["auto", "on", "off"], "auto", "Unlock native DLSS frame generation on RTX 20/30/40.",
                      env="LARP_MFG_UNLOCKER", lmb="graphics.mfg_unlocker",
                      note="The upstream layer puts the DLL path in this same variable; GozVI keeps the switch here and the path in mfg_unlocker_dll."),
    "mfg_unlocker_dll": TN("Path to MFGUnlocker.dll; null uses the copy the launcher installs.",
                           env="LARP_MFG_UNLOCKER_DLL"),
    "reflex": E(["default", "off", "on", "boost"], "on", "NVIDIA Reflex latency control.",
                env="LARP_REFLEX", vodka="settings.ini[picture].reflex", lmb="graphics.reflex2",
                note="The base project spells the same idea reflex2 (off/native/ngx/on); GozVI keeps the upstream layer's off/on/boost."),
    "reflex_cpu_sleep": E(["auto", "always", "never"], "auto", "Whether Reflex may delay the game tick.",
                          env="LARP_REFLEX_CPU_SLEEP", note="The upstream layer only; no effect while Reflex runs through Streamline."),
    "sl_reflex_sleep": E(["auto", "on", "off"], "auto", "Streamline-side Reflex sleep override.",
                         env="LARP_SL_REFLEX_SLEEP"),
    "sl_reflex_limit": I(0, 1000, 0, "Frame limit above which Streamline keeps the Reflex delay.", env="LARP_SL_REFLEX_LIMIT"),
    "reflex_with_xefg": B(False, "Keep Reflex running while XeSS frame generation is active.",
                          env="LARP_REFLEX_WITH_XEFG"),
    "vsync": E(["default", "off", "on"], "off", "Vertical sync.", env="LARP_VSYNC", lmb="display.vsync"),
    "no_tearing": E(["default", "off", "on"], "default", "Tearing-free presentation without vsync.",
                    env="LARP_NO_TEARING", lmb="display.no_tearing"),
    "sync_interval": AI([{"type": "integer", "minimum": 1, "maximum": 4}, {"const": "default"}], 1,
                        "Swap-chain sync interval.", vodka="settings.ini[picture].sync_interval",
                        lmb="display.sync_interval"),
    "background_fps": AI([{"type": "integer", "minimum": 0, "maximum": 999}, {"enum": ["off", "default"]}], "off",
                         "Cap while the game window is in the background.", env="LARP_UNFOCUSED_FPS",
                         lmb="display.background_fps", note="The base project only."),
    "max_refresh": AI([{"type": "integer", "minimum": 24, "maximum": 1000}, {"const": "auto"}], "auto",
                      "Highest refresh rate requested from the display.", lmb="display.max_refresh",
                      note="The base project only, launcher-side."),
    "swapchain_buffers": I(2, 4, 3, "Swap-chain buffer count.", env="LARP_SWAPCHAIN_BUFFERS"),
    "frame_warp": B(False, "Frame warp / motion-vector extrapolation for frame generation.", env="LARP_FRAME_WARP",
                    vodka="settings.ini[picture].frame_warp", lmb="graphics.frame_warp",
                    note="Defaults disagree: The upstream layer ships on, the base project off; GozVI takes off."),
    "fg_hudless": E(["auto", "off", "on"], "auto", "Generate frames without the HUD where the title allows it.",
                    env="LARP_FG_HUDLESS", lmb="graphics.fg_hudless"),
    "xess_fg": E(["off", "2", "3", "4"], "off", "XeSS frame generation multiplier.", env="LARP_XESS_FG",
                 lmb="graphics.xess_fg", note="The base project only."),
}

MEMORY = {
    "card_budget": AI([{"type": "integer", "minimum": 1000, "maximum": 131072}, {"const": "default"}], "default",
                      "Video-memory budget the runtime plans against, in MiB.",
                      env="LARP_CARD_BUDGET", lmb="graphics.card_budget",
                      note="The base project only; the upstream layer sizes heaps from the card itself."),
    "vram_limit": E(["menu", "off", "90", "85", "80", "75", "70", "65", "60", "55", "50"], "off",
                    "Hard cap as a percentage of VRAM.", lmb="graphics.vram_limit",
                    note="The base project only, and launcher-side: its default `menu` means 'offer it in the menu'."),
    "stream_budget": AI([{"type": "integer", "minimum": 1, "maximum": 9999999},
                         {"enum": ["default", "title"]}], "default", "Streaming memory budget in MiB.",
                        lmb="graphics.stream_budget",
                        note="The base project only; no documented env, so GozVI treats it as a runtime-config key."),
    "kept_textures": AI([{"type": "integer", "minimum": 100, "maximum": 99999}, {"const": "default"}], "default",
                        "Cap on retained texture memory, in MiB.", env="LARP_KEPT_MIPS_MB", lmb="graphics.kept_textures"),
    "arena_keep": B(True, "Keep the placement arena across resets.", env="LARP_ARENA_KEEP", lmb="graphics.arena_keep"),
    "budget_zero_at_close": B(True, "Zero the memory budget when a command list closes.", env="LARP_BUDGET_ZERO_AT_CLOSE"),
    "residency_priority": E(["default", "on", "off"], "default", "Residency-priority hints for streamed resources.",
                            env="LARP_RESIDENCY_PRIORITY", lmb="graphics.vram_priority"),
    "residency_idle_low": B(False, "Lower residency priority while idle.", env="LARP_RESIDENCY_IDLE_LOW"),
    "host_ram_floor_mb": I(0, 8192, 0, "Skip optional GPU copies below this much free system RAM; 0 disables.",
                           env="LARP_HOST_RAM_FLOOR_MB",
                           note="Off by default in the upstream layer, whose README suggests 768 for a 31 GB machine."),
    "dxcache_ws_trim": E(["off", "once", "always"], "once", "Trim the NVIDIA shader cache working set.",
                         env="LARP_DXCACHE_WS_TRIM", lmb="graphics.drivercache_trim"),
    "dxcache_max_age_s": I(0, 604800, 95, "Age after which a DXCache entry may be dropped, in seconds.",
                           env="LARP_DXCACHE_MAX_AGE_S"),
    "driver_cache_warm": B(False, "Warm the driver's shader cache before the world loads.",
                           env="LARP_DRIVER_CACHE_WARM", note="The upstream layer only."),
    "low_memory": B(False, "Low-memory profile for 8 GB cards.",
                    lmb="graphics.low_memory",
                    note="The base project fans this one key out to PREWARM_TIER, KEEP_DRAWN_PIPELINES, KEEP_LASTING_PIPELINES, SHED_DXIL, INFLATE_CACHE_MB, TEX_UPLOAD_BOUND_MB, COPY_SLABS_MB, WC_KEEP and MIMALLOC_PURGE_DELAY."),
    "prewarm_tier": E(["default", "full", "balanced", "fast"], "full",
                      "How much of the pipeline list is loaded at startup.",
                      env="LARP_PREWARM_TIER", lmb="graphics.prewarm_tier"),
    "filled_levels": B(False, "Pre-fill mip levels for streamed textures.", env="LARP_FILLED_LEVELS"),
    "dstorage_shield": B(True, "Temporary priority boost for urgent storage reads.", env="LARP_DSTORAGE_SHIELD"),
    "dstorage_barrier_prio": B(True, "FIFO realtime draining and polled synchronous packfile reads.",
                               env="LARP_DSTORAGE_BARRIER_PRIO"),
    "preload_threads": AI([{"type": "integer", "minimum": 1, "maximum": 256},
                           {"enum": ["default", "low", "medium", "high", "max"]}], "default",
                          "Pipeline preload worker count.", env="LARP_PRELOAD_THREADS", lmb="graphics.compile_threads"),
    "async_resident": B(True, "Queue texture residency asynchronously.", env="LARP_ASYNC_RESIDENT"),
    "memory_saver": B(True, "Release idle buffers early.", lmb="graphics.memory_saver", note="The base project only, launcher-side."),
}

SHADERS = {
    "replace": E(["auto", "on", "off"], "auto", "Load replacement shaders from replace_dir.",
                 env="LARP_SHADER_REPLACE", lmb="graphics.shader_replace",
                 note="The base project takes auto/on/off in this variable; the upstream layer takes a folder path. GozVI exports the path when replace_dir is set and 1/0 otherwise."),
    "replace_dir": T("shader-replace", "Folder holding the replacement .dxil files and their sidecars.",
                     note="The upstream layer ships 98 hand-written shaders here; the base project ships an empty MANIFEST.json until a shader pack is installed."),
    "prepare_mode": E(["full", "balanced", "fast"], "full", "How the launcher pre-translates shaders before launch.",
                      target="launcher",
                      note="The upstream layer: Settings > Advanced > Shader preparation, or --prepare-mode on the command line."),
    "prepare_pipelines": B(True, "Also prepare pipelines, not just translations (the upstream layer --pipelines).",
                           target="launcher"),
    "lazy_pipelines": B(False, "Skip replay of the full pipeline list at startup.", env="LARP_LAZY_PIPELINES"),
    "keep_graphics_pipelines": E(["off", "base", "all"], "off", "Keep extra graphics pipelines resident.",
                                 env="LARP_KEEP_GRAPHICS_PIPELINES"),
    "pipeline_workers": I(1, 32, 8, "Pipeline worker threads at startup.", env="LARP_PIPELINE_WORKERS"),
    "in_world_pipeline_workers": I(0, 32, 0, "Pipeline workers allowed after startup; 0 keeps the startup count.",
                                   env="LARP_IN_WORLD_PIPELINE_WORKERS"),
    "pipeline_wait": AI([{"type": "integer", "minimum": 1, "maximum": 99}, {"const": "full"}], "full",
                        "How long a draw waits for its pipeline.", env="LARP_PIPELINE_WAIT_MS", lmb="graphics.pipeline_wait"),
    "pipeline_hold": E(["all", "drawn"], "all", "Which lasting pipelines are retained.",
                       env="LARP_KEEP_LASTING_PIPELINES", lmb="graphics.pipeline_hold"),
    "pso_idle_hydrate": B(True, "Build pipelines during idle frames.", env="LARP_PSO_IDLE_HYDRATE"),
    "cut_pso_preload": B(False, "Skip the first-bind pipeline preload.", env="LARP_CUT_PSO_PRELOAD"),
    "shader_loop_limit": E(["default", "4096", "16384", "65536"], "default", "Loop unroll budget handed to DXC.",
                           env="LARP_SHADER_LOOP_LIMIT", lmb="graphics.shader_loop_limit"),
    "shader_tune_json": TN("Per-shader tuning table written by hand.", env="LARP_SHADER_TUNE_JSON"),
    "dxc": TN("dxcompiler to use when building replacement shaders.", target="launcher",
              note="The upstream layer's build honours a DXC environment variable; the launcher passes it through."),
}

INPUT = {
    "keyboard_mouse": B(True, "Native mouse and keyboard for the title's controller scheme.", env="LARP_CONTROLS",
                        encode={"true": "mnk", "false": "0"}, vodka="bindings.ini.enabled",
                        lmb="controls.kbm_enabled",
                        note="Defaults disagree: The upstream layer always runs keyboard support, the base project ships kbm_controls off."),
    "sensitivity": N(0.001, 10.0, 1.0, "Aim sensitivity for the mouse.",
                     vodka="bindings.ini.Sensitivity", lmb="controls.sensitivity",
                     note="Same key, different scales: The upstream layer's install runs 0.135, the base project's presets 1.000. GozVI keeps the base project's 1.000 scale and migrate.py rescales the upstream layer values."),
    "aim_sensitivity": N(0.0, 1.0, 0.0015, "Fine aim sensitivity applied while aiming.",
                         vodka="bindings.ini.AimSensitivity", note="The upstream layer only."),
    "invert_y": B(False, "Invert vertical look.", vodka="bindings.ini.InvertY", lmb="controls.invert_y"),
    "native_aim": B(True, "Use the title's native aim path rather than a mouse emulation curve.",
                    vodka="bindings.ini.NativeAim", lmb="controls.native_aim"),
    "menu_mouse": B(True, "Mouse drives the title's menus.", vodka="bindings.ini.MenuMouse", lmb="controls.menu_mouse"),
    "prompts": E(["auto", "xbox", "playstation", "keys"], "auto", "Button prompts drawn in game.",
                 env="LARP_PROMPTS", vodka="bindings.ini.Prompts", lmb="controls.prompts"),
    "pad_hides_cursor": B(True, "Hide the pointer on controller input until the mouse moves.",
                          env="LARP_HIDE_PAD_CURSOR", lmb="controls.pad_hides_cursor"),
    "mouse_raw_batch": B(False, "Combine queued raw mouse movement on the mouse thread (8 kHz polling).",
                         env="LARP_MOUSE_RAW_BATCH"),
    "mouse_raw_thread": B(False, "Read the mouse on a dedicated thread.", env="LARP_MOUSE_RAW_THREAD"),
    "mixed_input": B(True, "Accept pad and keyboard input at the same time.", env="LARP_MIXED_INPUT",
                     lmb="controls.mixed_input"),
    "keyboard_driving": B(True, "Keyboard controls vehicles, including aircraft.",
                          vodka="bindings.ini.KeyboardDriving", lmb="controls.keyboard_driving"),
    "vehicle_auto_center": E(["auto", "on", "off"], "auto", "Recentre the vehicle camera.",
                             vodka="bindings.ini.VehicleAutoCenter"),
    "vehicle_camera": E(["menu", "on", "auto", "off"], "menu", "Whether the mouse moves the vehicle camera.",
                        lmb="controls.vehicle_camera", note="The base project only."),
    "walk_scale": N(0.1, 1.0, 0.3, "Stick travel used by the slow-walk key.",
                    vodka="bindings.ini.WalkScale", note="The upstream layer only; values outside the range are clamped."),
    "sprint_mode": E(["tap", "hold"], "tap", "Sprint binding behaviour.", vodka="bindings.ini.SprintMode",
                     note="The upstream layer only."),
    "aircraft_tenkeyless": B(False, "Classic tenkeyless flight layout.",
                             vodka="bindings.ini.AircraftTenkeyless", note="The upstream layer only."),
    "wheel_weapon_switch": B(True, "Mouse wheel cycles weapons.", vodka="bindings.ini.WheelWeaponSwitch"),
    "first_person": B(False, "First-person camera on foot.", env="LARP_FIRST_PERSON",
                      vodka="settings.ini[picture].first_person", lmb="controls.first_person",
                      note="The upstream layer's default shortcut is F7."),
    "first_person_fov": I(40, 120, 70, "Field of view in first person.", lmb="controls.first_person_fov"),
    "buttons": _f(
        {
            "type": "object",
            "additionalProperties": {"type": "string", "pattern": r"^[A-Za-z0-9 ,@]+$"},
            "default": {},
        },
        "Controller button to key mapping, e.g. RT = \"Mouse1\". Empty keeps the runtime's own table.",
        vodka="bindings.ini[A-Za-z]+", lmb="controls.bindings",
        note="Both projects share the same button names; the base project stores them under [controls] with a bindings. prefix.",
    ),
    "actions": _f(
        {
            "type": "object",
            "additionalProperties": {"type": "string", "pattern": r"^[A-Za-z0-9 ,@_]+$"},
            "default": {},
        },
        "Game action to key mapping, e.g. INPUT_RELOAD = \"R\".",
        vodka="bindings.ini[A-Z_]+", lmb="controls.bindings",
        note="`none` clears a button, `@ INPUT_X` scopes the key to another action's context, Axis takes plus,minus.",
    ),
}

MODS = {
    "enabled": B(True, "Load native mods from dir.", env="LARP_NO_MODS",
                 encode={"true": "0", "false": "1"},
                 note="The upstream layer's variable is the inverse (LARP_NO_MODS=1 disables)."),
    "dir": T("mods", "Folder searched for .dll and .asi mods.", env="LARP_MODS_DIR",
             note="The upstream layer searches the mods folder beside vodka.exe first, then this one."),
    "dir_only": B(False, "Search only dir, never the folder beside the runtime.", env="LARP_MODS_DIR_ONLY"),
    "clean_launch": B(True, "Notify about proxy-DLL and loader conflicts before launch.", lmb="mods.clean_launch",
                      note="The base project only, launcher-side."),
    "vise": B(True, "Leave VISE and its Luau/ASI plugins enabled.", target="launcher",
              note="The upstream layer only: disabling native mods never disables VISE."),
}

COMPAT = {
    "emit_alias_keys": B(
        True,
        "When writing a runtime's own file, also emit the newer larp-lineage name beside the canonical one.",
        target="launcher",
        note="runners-001: 21 keys were renamed between settings schemas. Canonical names stay (the merge base "
             "is the base project); writing both means a file GozVI produces opens correctly in a newer build too, and "
             "never silently defaults a texture setting.",
    ),
}

SECTIONS = {
    "runtime": RUNTIME,
    "graphics": GRAPHICS,
    "frame": FRAME,
    "memory": MEMORY,
    "shaders": SHADERS,
    "input": INPUT,
    "mods": MODS,
    "compat": COMPAT,
}


def title_field(key, values, doc):
    vodka = "settings.ini[untested].%s" % key
    lmb = "graphics.game.%s" % key
    base = {
        "x-target": "runtime-config",
        "x-env": None,
        "x-vodka": vodka,
        "x-lmb": lmb,
        "x-doc": values,
        "x-roundtrip": True,
        "description": doc,
    }
    if key in RANGE_OVERRIDES:
        py, lo, hi = RANGE_OVERRIDES[key]
        node = {"anyOf": [{"type": "integer" if py is int else "number", "minimum": lo, "maximum": hi},
                          {"const": "default"}], "default": "default",
                "x-note": "Range from the setting's documentation; the shipped settings.ini truncates the list."}
        node.update(base)
        return node
    toks = [t.strip() for t in values.split(",") if t.strip()]
    if not toks:
        node = {"anyOf": [{"type": "string"}, {"type": "number"}], "default": "default"}
        node.update(base)
        node["x-note"] = "No documented value set; any value the title accepts is passed through."
        return node
    rest = [t for t in toks if t != "default"]
    ints, nums = [], []
    for t in rest:
        try:
            ints.append(int(t))
            nums.append(float(t))
        except ValueError:
            pass
    if len(ints) == len(rest) and rest:
        node = {"anyOf": [{"type": "integer", "enum": ints}, {"const": "default"}], "default": "default"}
    elif len(nums) == len(rest) and rest:
        node = {"anyOf": [{"type": "number", "enum": nums}, {"const": "default"}], "default": "default"}
    else:
        node = {"type": "string", "enum": toks, "default": "default"}
    node.update(base)
    return node



def apply_metadata(defs, title):
    """Attach tier / group / maturity / aliases to every field, in one place."""
    alias_by_canonical = NEW_SCHEMA_ALIASES

    def decorate(name, node, section, is_title=False):
        key = name if is_title else "%s.%s" % (section, name)
        node["x-tier"] = "basic" if key in BASIC else "advanced"
        if is_title:
            node["x-group"] = "title-quality"
            for group, needles in TITLE_GROUP_RULES:
                if any(needle in name for needle in needles):
                    node["x-group"] = group
                    break
            node["x-tier"] = "advanced"
        else:
            node["x-group"] = GROUP_BY_KEY.get(name) or SECTION_GROUP.get(section, section)
        status, why = MATURITY.get(key, ("supported", None))
        if status == "supported" and is_title and "no reader" in (node.get("description") or "").lower():
            status, why = "inert", "The title's own commentary says no reader was found."
        node["x-maturity"] = status
        if why:
            node["x-maturity-note"] = why
        if is_title and name in alias_by_canonical:
            node["x-aliases"] = [alias_by_canonical[name]]

    for section in ("runtime", "graphics", "frame", "memory", "shaders", "input", "mods", "compat"):
        for name, node in defs[section]["properties"].items():
            if section == "graphics" and name == "title":
                continue
            decorate(name, node, section)
    for name, node in title.items():
        decorate(name, node, "graphics", is_title=True)

    # Alias properties: the newer names are accepted in [graphics.title] and mapped to the canonical key.
    aliases = {}
    for canonical, alias in alias_by_canonical.items():
        if canonical not in title:
            continue
        props = defs["graphics_title"]["properties"]
        alias_node = json.loads(json.dumps(title[canonical]))
        alias_node.pop("default", None)
        alias_node["x-alias-of"] = canonical
        alias_node["description"] = "Alias of `%s` (newer larp-lineage name)." % canonical
        props[alias] = alias_node
        aliases[alias] = canonical
    return aliases

def build():
    props = {"schema": {"type": "integer", "const": 1, "default": 1,
                        "description": "Config format version. Bumped only when a key is renamed or removed."},
             "profile": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9-]*$", "default": "rig",
                         "description": "Profile from [profiles.*] layered over these values at launch.",
                         "x-target": "launcher", "x-env": None, "x-vodka": None, "x-lmb": None,
                         "x-roundtrip": False,
                         "x-note": "Not a port-specific concept: the base project's meta.launcher_preset names a console preset "
                                   "(series-x), not a set of overrides, so it is not carried."}}
    defs = {}
    for name, fields in SECTIONS.items():
        defs[name] = {
            "type": "object",
            "additionalProperties": False,
            "description": "%s settings." % name.capitalize(),
            "properties": fields,
        }

    title = {}
    for line in TITLE_TSV.strip().splitlines():
        parts = line.split("\t")
        key = parts[0].strip()
        values = parts[1].strip() if len(parts) > 1 else ""
        doc = parts[2].strip() if len(parts) > 2 else key
        if len(doc) > 150:
            doc = doc[:147].rsplit(" ", 1)[0] + "..."
        title[key] = title_field(key, values, doc)
    defs["graphics_title"] = {
        "type": "object",
        "additionalProperties": False,
        "description": "The title's own quality settings: the same engine ids both projects expose "
                       "(the upstream layer settings.ini [untested], the base project lmb.toml [graphics.game]).",
        "properties": title,
    }
    defs["graphics"]["properties"]["title"] = {"$ref": "#/$defs/graphics_title"}
    alias_map = apply_metadata(defs, title)

    kval = ["default", "off", "on", "low", "medium", "high", "ultra", "all", "none", "auto"]
    defs["overrides"] = {
        "type": "object",
        "description": "Raw LARP_* environment entries, exported verbatim after the section keys. "
                       "The escape hatch for anything this schema does not model.",
        "propertyNames": {"pattern": "^LARP_[A-Z0-9_]+$"},
        "additionalProperties": {"type": ["string", "integer", "number", "boolean"]},
        "default": {},
    }
    defs["profile"] = {
        "type": "object",
        "additionalProperties": False,
        "description": "A named overlay: only the keys present are replaced, everything else is inherited.",
        "properties": {
            "extends": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9-]*$"},
            "description": {"type": "string"},
            **{name: {"$ref": "#/$defs/%s" % name} for name in SECTIONS},
        },
    }

    for name in SECTIONS:
        props[name] = {"$ref": "#/$defs/%s" % name}
    props["profiles"] = {"type": "object", "propertyNames": {"pattern": "^[a-z0-9][a-z0-9-]*$"},
                         "additionalProperties": {"$ref": "#/$defs/profile"}, "default": {}}
    props["overrides"] = {"$ref": "#/$defs/overrides"}

    alias_by_canonical_out = {alias: canonical for canonical, alias in NEW_SCHEMA_ALIASES.items()}
    doc = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://gozvi.build/schema/gozvi-1.schema.json",
        "title": "GozVI configuration",
        "description": "One config file for both GozVI renderers: the upstream-derived path, the base-derived path, "
                       "and the launcher in front of them. Keys carry the LARP_* environment variable they are "
                       "exported as and the location each project keeps the same setting today.",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema"],
        "properties": props,
        "$defs": defs,
        "x-gozvi": {
            "spec_version": 1,
            "file_name": "gozvi.toml",
            "env_clear_list": CLEAR_LIST,
            "env_clear_source": "upstream 0.9.1 README, Optional environment variables: each row that says the "
                                "Windows launcher clears the variable.",
            "env_passthrough": PASSTHROUGH,
            "env_passthrough_source": "Union of the 107 LARP_* names the base project's launcher hands straight through "
                                      "(bin/larp-launcher.exe, run-v1 'inherit' table) and all 33 LARP_* rows in "
                                      "the upstream layer's README troubleshooting table.",
            "precedence": ["overrides", "sections", "profiles (layered over sections)", "inherited environment"],
            "precedence_note": "Inherited LARP_* values only win when runtime.clear_inherited_env is false; "
                               "an [overrides] entry always wins over a section key.",
            "title_keys": "graphics.title holds the %d title-quality ids both projects share." % len(title),
            "tiers": ["basic", "advanced"],
            "basic_keys": sorted(BASIC),
            "groups": [{"id": gid, "label": label} for gid, label in GROUPS],
            "presets": {
                "quality": {
                    "key": "graphics.quality_preset",
                    "values": ["performance", "balanced", "quality", "cinematic", "custom"],
                    "bundles": PRESET_BUNDLES,
                    "rule": "Applying a preset writes every key in its bundle, then sets quality_preset to that "
                            "name. Any later change to a key in any bundle sets quality_preset to custom. The "
                            "launcher and `migrate.py apply-preset` implement it from this table only, and "
                            "validate.py refuses a named preset whose bundled keys disagree with it.",
                }
            },
            "maturity_levels": {
                "supported": "works on this machine",
                "unverified": "no evidence it engages here; it may work elsewhere",
                "inert": "no reader at all; writing it changes nothing",
            },
            "aliases": {
                "policy": "Canonical names stay (the base project is the merge base). On read every alias is accepted and "
                          "mapped to its canonical key. On write the canonical name is emitted, plus the alias "
                          "when compat.emit_alias_keys is true.",
                "newer_schema_count": len(NEW_SCHEMA_ALIASES),
                "newer_schema": alias_by_canonical_out,
                "source": "GTA GozVI/runners/issues.json issue runners-001, verified against the live "
                          "CNF-Larp-Community settings.ini (105 keys, all 21 new names present).",
            },
            "frame_rate_presets": FRAME_RATE_PRESETS,
            "frame_rate_ceiling": FRAME_RATE_CEILING,
            "frame_rate_ceiling_source": "Stated by the person (handoff.md ruling 11): the frame-rate limit and "
                                         "the desired frame rate go up to 720. A value above it is an error in "
                                         "validate.py and a refusal in the CLI and the migrator, never a silent "
                                         "clamp to 720.",
            "frame_rate_uncapped": 0,
            "assumed_panel_hz": ASSUMED_PANEL_HZ,
            "assumed_panel_source": "Reported by the person's brief, not measured: no file on this machine "
                                    "records the panel's refresh rate. Presets above it (360, 480, 600, 720) "
                                    "cannot be presented on this rig and exist for future panels and testing.",
            "unmodelled_values": kval and "Anything not listed here belongs in [overrides] as a raw LARP_* entry.",
        },
    }
    out = HERE / "gozvi.schema.json"
    # newline="\n": the published schema is the same bytes on every platform, so a diff
    # against the committed file means a real change, not a Windows line ending.
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("wrote %s" % out.name)
    print("sections: %s" % ", ".join(SECTIONS))
    print("modelled keys: %d + %d title keys = %d"
          % (sum(len(s) for s in SECTIONS.values()), len(title),
             sum(len(s) for s in SECTIONS.values()) + len(title)))
    print("graphics.title keys: %d" % len(title))
    print("top-level properties: %d" % len(props))
    print("x-env mapped fields: %d"
          % sum(1 for s in list(SECTIONS.values()) + [title]
                for f in s.values() if f.get("x-env")))


if __name__ == "__main__":
    build()
