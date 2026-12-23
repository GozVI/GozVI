# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""The GozVI key namespace and its bridge to each runner.

One `Option` per setting: the GozVI name (one style for the whole product),
the `LARP_*` environment variable that overrides it, the `settings.ini` section
and key the upstream launcher writes, and the `lmb.toml` key the base
project writes.

The environment variable names, ini keys, sections and value vocabularies here
are taken from the installed upstream README/CHANGELOG and from
`%LOCALAPPDATA%\\vodka\\data\\<id>\\settings.ini` on this machine, which
documents every option inline (name, values, and the env var that wins).
Nothing is invented: an option without a known ini key or env var simply has
that side set to None.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Value kinds
SWITCH = "switch"      # on/off -> "1"/"0" in env vars
CHOICE = "choice"      # one of `values`, emitted verbatim
INT = "int"
FLOAT = "float"
PERCENT = "percent"    # "150%" style strings
TEXT = "text"
PATH = "path"


@dataclass(frozen=True)
class Option:
    key: str
    group: str
    kind: str
    summary: str
    values: tuple[Any, ...] = ()
    env: str | None = None
    ini: tuple[str, str] | None = None
    lmb: str | None = None
    lo: float | None = None
    hi: float | None = None
    # `values` are the steps a UI offers. With off_preset the range lo..hi is what is accepted,
    # and a value between the steps (137 fps) is legal: the published schema accepts it with a
    # note, so refusing it here would be a limit the spec does not have.
    off_preset: bool = False

    @property
    def ini_section(self) -> str | None:
        return self.ini[0] if self.ini else None

    @property
    def ini_key(self) -> str | None:
        return self.ini[1] if self.ini else None

    @property
    def lmb_key(self) -> str | None:
        if self.lmb:
            return self.lmb
        return self.ini_key


OPTIONS: tuple[Option, ...] = (
    # -- display ---------------------------------------------------------
    Option("display_mode", "display", CHOICE,
           "Borderless (Direct Flip, instant Alt+Tab) or a framed window.",
           ("borderless", "windowed"),
           env="LARP_DISPLAY_MODE", ini=("picture", "display_mode")),
    Option("resolution", "display", TEXT,
           "Explicit output size such as 3840x2160, or auto to let the upstream layer detect it.",
           ("auto",),
           env="LARP_RESOLUTION"),
    Option("frame_rate", "display", INT,
           "Frame-rate cap the title aims for. 0 leaves it uncapped; the ceiling is 720.",
           (0, 20, 30, 40, 60, 120, 144, 165, 240, 360, 480, 600, 720),
           env="LARP_FRAME_RATE", ini=("picture", "frame_rate"), lo=0, hi=720, off_preset=True),
    Option("hdr", "display", CHOICE,
           "HDR10 output (BT.2020 PQ); needs Windows HDR on, else falls back to SDR.",
           ("off", "on"),
           env="LARP_HDR", ini=("picture", "hdr")),
    Option("sync_interval", "display", INT,
           "How many display refreshes a frame is held; only matters at an uncapped frame rate.",
           (1, 2, 3, 4),
           ini=("picture", "sync_interval"), lo=1, hi=4),
    Option("scaling_mode", "display", TEXT,
           "The title's own render scale (1/1, 2/3, ...); DLSS/FSR size wins while an upscaler runs.",
           env=None, ini=("picture", "scaling_mode")),

    # -- upscaling -------------------------------------------------------
    Option("upscaler", "upscaling", CHOICE,
           "What upscales the picture in place of the title's own.",
           ("off", "dlss", "fsr", "xess"),
           env="LARP_UPSCALER", ini=("picture", "upscaler")),
    Option("upscaler_quality", "upscaling", CHOICE,
           "Render size while upscaling, as a part of the output size.",
           ("native", "ultra quality", "quality", "balanced", "performance", "ultra performance"),
           env="LARP_UPSCALER_SCALE", ini=("picture", "upscaler_mode")),
    Option("upscaler_sharpening", "upscaling", FLOAT,
           "Sharpening strength for the upscaled picture, 0 to 1 (off is 0).",
           env="LARP_SHARPENING", ini=("picture", "upscaler_sharpening"), lo=0.0, hi=1.0),
    Option("upscaler_sharpener", "upscaling", CHOICE,
           "Sharpening filter under DLSS: RCAS (anti-ringing) or CAS (contrast adaptive).",
           ("rcas", "cas"),
           env="LARP_SHARPENER", ini=("picture", "upscaler_sharpener")),
    Option("ray_reconstruction", "upscaling", SWITCH,
           "DLSS denoises ray-traced reflections and shadows.",
           env="LARP_RR", ini=("picture", "ray_reconstruction")),
    Option("raw_reflections", "upscaling", SWITCH,
           "Trace reflections at full render size and hand them to Ray Reconstruction unfiltered.",
           env="LARP_RR_RAW"),
    Option("full_reflections", "upscaling", SWITCH,
           "Trace reflections at full detail at every quality level.",
           env="LARP_FULL_REFLECTIONS", ini=("picture", "full_reflections")),
    Option("frame_generation", "upscaling", CHOICE,
           "Generated pictures between the title's frames.",
           ("off", "2x", "3x", "4x", "5x", "6x"),
           env="LARP_FRAME_GENERATION", ini=("picture", "frame_generation")),
    Option("frame_generator", "upscaling", CHOICE,
           "Which frame generator runs (DLSS via Streamline, FSR, XeSS, or the layer's own MVFG).",
           ("dlss", "fsr", "xess", "mvfg"),
           env="LARP_FRAME_GENERATOR", ini=("picture", "frame_generator")),
    Option("reflex", "upscaling", CHOICE,
           "NVIDIA Reflex latency control, optionally with the card held at boost clocks.",
           ("off", "on", "boost"),
           env="LARP_REFLEX", ini=("picture", "reflex")),
    Option("frame_warp", "upscaling", SWITCH,
           "Frame warp (reprojection) companion to frame generation.",
           ini=("picture", "frame_warp")),
    Option("neural_rendering", "upscaling", SWITCH,
           "Experimental DLSS 5 neural rendering; needs a model under System -> Runtimes.",
           ini=("picture", "neural_rendering")),

    # -- graphics --------------------------------------------------------
    Option("texture_detail", "graphics", CHOICE,
           "Streamed texture detail: full, or one/two levels coarser to save VRAM.",
           ("full", "1 level down", "2 levels down"),
           env="LARP_TEXTURE_DETAIL", ini=("picture", "texture_detail")),
    Option("depth_of_field", "graphics", SWITCH,
           "Depth-of-field blur. Off keeps everything in focus.",
           env="LARP_DEPTH_OF_FIELD", ini=("picture", "depth_of_field")),
    Option("color_filter", "graphics", INT,
           "Strength of the yellow-cast correction, 0 to 100.",
           tuple(range(0, 101)),
           env="LARP_COLOR_FILTER", ini=("picture", "color_filter"), lo=0, hi=100),
    Option("vignette", "graphics", SWITCH,
           "Darkened picture corners.",
           env="LARP_VIGNETTE", ini=("picture", "vignette")),
    Option("aim_vignette", "graphics", SWITCH,
           "Darkened corners and exposure change while aiming or driving fast.",
           env="LARP_AIM_VIGNETTE", ini=("picture", "aim_vignette")),
    Option("dark_edges", "graphics", SWITCH,
           "Darkened screen borders.",
           env="LARP_DARK_EDGES", ini=("picture", "dark_edges")),
    Option("heat_haze", "graphics", SWITCH,
           "Heat shimmer above hot surfaces.",
           env="LARP_HEAT_HAZE", ini=("picture", "heat_haze")),
    Option("first_person", "graphics", SWITCH,
           "First-person view on foot and while driving (F7 also toggles it).",
           env="LARP_FIRST_PERSON", ini=("picture", "first_person")),
    Option("motion_blur", "graphics", SWITCH,
           "The title's own motion blur.",
           ini=("picture", "motion_blur")),
    Option("taa", "graphics", INT,
           "The title's temporal anti-aliasing (0 off, 1 the title's default).",
           (0, 1, 2),
           ini=("picture", "taa"), lo=0, hi=2),
    Option("draw_scale", "graphics", PERCENT,
           "Object and grass detail distance scale.",
           ("20%", "30%", "40%", "50%", "60%", "70%", "80%", "90%", "100%", "125%", "150%"),
           env="LARP_DRAW_SCALE", ini=("picture", "draw_scale")),
    Option("crowd_density", "graphics", PERCENT,
           "Ambient pedestrian spawn density.",
           ("0%", "10%", "25%", "40%", "50%", "65%", "75%", "85%", "100%", "125%", "150%"),
           env="LARP_CROWD_DENSITY", ini=("picture", "crowd_density")),
    Option("traffic_density", "graphics", PERCENT,
           "Road and parked vehicle spawn density.",
           ("0%", "10%", "25%", "40%", "50%", "65%", "75%", "85%", "100%", "125%", "150%"),
           env="LARP_TRAFFIC_DENSITY", ini=("picture", "traffic_density")),

    # -- streaming / performance ----------------------------------------
    Option("frame_pacing", "streaming", SWITCH,
           "Keep frames evenly spaced below the cap. Env only: the Windows launcher clears it.",
           env="LARP_FRAME_PACING"),
    Option("storage_shield", "streaming", SWITCH,
           "Priority boost for urgent storage reads.",
           env="LARP_DSTORAGE_SHIELD"),
    Option("storage_barrier_prio", "streaming", SWITCH,
           "FIFO draining of realtime texture rings and immediate polled sync reads.",
           env="LARP_DSTORAGE_BARRIER_PRIO"),
    Option("hitch_ms", "streaming", INT,
           "Log frames slower than this many milliseconds; 0 disables hitch reports.",
           env="LARP_HITCH_MS", lo=0, hi=10000),
    Option("log_hitch_detail", "streaming", SWITCH,
           "Add the submission breakdown line to each hitch report.",
           env="LARP_LOG_HITCH_DETAIL"),
    Option("host_ram_floor_mb", "streaming", INT,
           "System RAM floor below which streaming buffers are returned to the OS.",
           env="LARP_HOST_RAM_FLOOR_MB", lo=0, hi=131072),

    # -- paths -----------------------------------------------------------
    Option("data_dir", "paths", PATH,
           "Where settings, saves and screenshots live (default %LOCALAPPDATA%\\larp\\data).",
           env="LARP_DATA_DIR"),
    Option("cache_dir", "paths", PATH,
           "Shader cache location (default %LOCALAPPDATA%\\larp\\cache).",
           env="LARP_CACHE_DIR"),
    Option("mods_dir", "paths", PATH,
           "Extra native-mod search folder.",
           env="LARP_MODS_DIR"),
    Option("no_mods", "paths", SWITCH,
           "Disable native mod loading entirely.",
           env="LARP_NO_MODS"),
)

BY_KEY: dict[str, Option] = {o.key: o for o in OPTIONS}
GROUPS: tuple[str, ...] = tuple(dict.fromkeys(o.group for o in OPTIONS))

# Keys that are GozVI-only metadata, never bridged to a runner.
META_KEYS = ("schema", "name", "description", "runner", "game_dir")


class ValueError_(ValueError):
    pass


def normalize(option: Option, raw: Any) -> Any:
    """Validate and canonicalise one value for `option`."""
    if option.kind == SWITCH:
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("1", "true", "on", "yes"):
            return True
        if text in ("0", "false", "off", "no"):
            return False
        raise ValueError_(f"{option.key}: expected on/off, got {raw!r}")
    if option.kind == INT:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise ValueError_(f"{option.key}: expected an integer, got {raw!r}") from None
    elif option.kind == FLOAT:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError_(f"{option.key}: expected a number, got {raw!r}") from None
    elif option.kind == PERCENT:
        text = str(raw).strip()
        value = text if text.endswith("%") else f"{text}%"
        if option.values and value not in option.values:
            raise ValueError_(
                f"{option.key}: {value!r} is not one of {', '.join(map(str, option.values))}")
        return value
    elif option.kind == CHOICE:
        text = str(raw).strip()
        if option.values and text not in option.values:
            raise ValueError_(
                f"{option.key}: {text!r} is not one of {', '.join(map(str, option.values))}")
        return text
    elif option.kind == TEXT:
        return str(raw).strip()
    else:  # PATH
        return str(raw)
    if option.lo is not None and value < option.lo:
        raise ValueError_(f"{option.key}: {value} is below the minimum {option.lo}")
    if option.hi is not None and value > option.hi:
        raise ValueError_(f"{option.key}: {value} is above the maximum {option.hi}")
    if option.values and not option.off_preset and value not in option.values:
        raise ValueError_(
            f"{option.key}: {value} is not one of {', '.join(map(str, option.values))}")
    return value


def to_env_value(option: Option, value: Any) -> str:
    if option.kind == SWITCH:
        return "1" if value else "0"
    if option.kind == FLOAT:
        return ("%g" % float(value))
    if option.kind == INT:
        return str(int(value))
    return str(value)


def to_ini_value(option: Option, value: Any) -> str:
    if option.kind == SWITCH:
        return "on" if value else "off"
    if option.kind == FLOAT:
        return ("%g" % float(value))
    return str(value)


def from_ini_value(option: Option, text: str) -> Any:
    text = text.strip()
    if option.kind == SWITCH:
        low = text.lower()
        if low in ("on", "1", "true", "yes"):
            return True
        if low in ("off", "0", "false", "no"):
            return False
        return text
    if option.kind == INT:
        try:
            return int(text)
        except ValueError:
            return text
    if option.kind == FLOAT:
        try:
            return float(text)
        except ValueError:
            return text
    return text


def group_of(key: str) -> str:
    option = BY_KEY.get(key)
    if option:
        return option.group
    raise KeyError(key)


def describe_table() -> list[dict[str, Any]]:
    """Flat, JSON-friendly description of the namespace (used by --help extras
    and by the docs generator)."""
    return [
        {
            "key": o.key,
            "group": o.group,
            "kind": o.kind,
            "env": o.env,
            "ini": f"[{o.ini_section}] {o.ini_key}" if o.ini else None,
            "lmb": o.lmb_key,
            "values": list(o.values),
            "summary": o.summary,
        }
        for o in OPTIONS
    ]
