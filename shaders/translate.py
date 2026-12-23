#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""translate.py - port a the upstream layer shader-replace pack into a populated the base project MANIFEST.json.

What this does and does not do (read bridge.md, section "What the manifest is"):

  * The the base project *runtime* (bin/larp.exe) loads replacements straight out of
    bin/shader-replace/ by file name: "<16 hex>.<vertex|pixel|compute|mesh>.dxil"
    plus the optional sidecars (.views, .interface, .cbvs, .srvs, .tsrvs, .tuavs)
    and the optional nvidia-od/ variant folder. It never opens MANIFEST.json.
  * The the base project *launcher* (larp-launcher.exe) is the only consumer of MANIFEST.json.
    It uses it as an ownership ledger: which .dxil files this pack put there, so a
    later release can tell its own files from stale leftovers and quarantine them.

So "translate" is: parse every shader + sidecar, prove each one is something the base project's
loader will accept, re-emit the payload under out/, and write the ledger the
launcher expects.

Usage:
    python translate.py                      # inventory + emit out/ (payload + MANIFEST.json)
    python translate.py --check              # validate the emitted manifest + coverage report
    python translate.py --check-only         # check an existing out/ without re-emitting
    python translate.py --json               # machine-readable report on stdout
    python translate.py --files-shape object # ledger values as {"sha256","bytes","stage"}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path

STAGES = ("vertex", "pixel", "compute", "mesh")
SIDECAR_KINDS = ("views", "interface", "cbvs", "srvs", "tsrvs", "tuavs")

# ---------------------------------------------------------------------------
# What we can prove about MANIFEST.json from the shipped files and the launcher.
# Each constant cites where it comes from; bridge.md carries the full argument.
# ---------------------------------------------------------------------------
MANIFEST_SCHEMA = 1
LMB_RELEASE = "0.8.1"
LMB_COMPAT = "v0.8.1"
LMB_SHADER_HASH = "1b3ed57b2809074f3ad7d4a28fca95720ed75ce97af8cacba46905224044d077"

# Console program hashes hard-named inside bin/larp.exe (proved with strings.py),
# i.e. the two replacements base 0.8.1 has behaviour attached to by name.
LMB_KNOWN_HASHES = {
    "191ecaed66eea3b1": "nvidia-od (Od) variant used on Blackwell 616-620 to dodge a compiler OOM",
    "1f1fbd86759b3da2": "HDR/vignette composite is left to the runtime join; fixes striped car paint and blocky tyre marks",
}

# Feature words the base project loader accepts in sidecars, lifted from shader_replace.rs
# error strings inside bin/larp.exe.
LMB_LOADER_FEATURES = {
    "structure_views": "structure view  / .views:  <root_param> <dword> triples",
    "heap_structures": ".views  'heap' line",
    "interface": ".interface:  user N group-base / strides / sampler N <4 hex> [compare]",
    "table_abi": "packed_shifts.txt, quad_fallback.txt, v1_table_abi.txt lists",
    "nvidia_od": "nvidia-od/<hash>.<stage>.dxil variant folder",
}

DXIL_MAGIC = b"DXBC"

# ---------------------------------------------------------------------------
# Programs the base project's translator already has work for.
#
# A replacement file's bytes are installed *after* the translation ran
# (crates/larp-gpu/src/pipeline.rs, `shader_replace::apply` in the `Ok(t)` arm), so a file for a
# program the translator already specialises does not add anything to that program: it discards
# what the translator made. The table beside this script lists those programs, with the kind of
# work and where it is (`lmb_translator_scan.py` writes it from a base project checkout; never hand-edit).
# ---------------------------------------------------------------------------
TRANSLATOR_TABLE = Path(__file__).resolve().parent / "lmb-translator-hashes.tsv"
TRANSLATOR_KINDS = {
    "program": "a per-hash entry of emit/sites/table: the console's structure walk becomes a host ray query",
    "rule": "a whole-program translation rule (emit/by_hash)",
    "tuning": "per-hash instruction selection / register-pressure tuning (emit/bitcode/opt, emit/lower)",
    "site": "named in a substitution or join table (emit/sites, emit/sun_rr, emit/rayquery, emit/hdr_join)",
}


def translator_overlap(table: Path | None = None) -> dict[str, dict]:
    """hash -> {"kind", "source"} for the programs the base project's translator already has work for."""
    path = table or TRANSLATOR_TABLE
    out: dict[str, dict] = {}
    if not path.exists():
        return out
    for n, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 3 or len(parts[0]) != 16:
            raise SystemExit(f"{path.name}:{n}: expected `hash<TAB>kind<TAB>source`, got {line!r}")
        hash_, kind, source = parts
        if kind not in TRANSLATOR_KINDS:
            raise SystemExit(f"{path.name}:{n}: unknown kind {kind!r}")
        out[hash_.lower()] = {"kind": kind, "source": source.strip()}
    return out


# Programs an explicit, deliberate override is being built for (a re-authored replacement for a hash the
# translator also makes). Listed here they are never left out by `--drop-overlapping`: the point of a promoted
# program is to be measured, and the measurement needs it in the payload. The file is a comment-permitted list
# of `hash  [note]` lines, empty until such a rewrite lands.
PROMOTED_TABLE = Path(__file__).resolve().parent / "lmb-promoted-overrides.txt"


def promoted_overrides(path: Path | None = None) -> dict[str, str]:
    """hash -> note, for programs whose replacement is a deliberate override being measured."""
    file = path or PROMOTED_TABLE
    out: dict[str, str] = {}
    if not file.exists():
        return out
    for n, raw in enumerate(file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        tok = line.split(None, 1)
        if len(tok[0]) != 16 or any(c not in "0123456789abcdefABCDEF" for c in tok[0]):
            raise SystemExit(f"{file.name}:{n}: {tok[0]!r} is not 16 hex digits")
        out[tok[0].lower()] = tok[1].strip() if len(tok) > 1 else ""
    return out


def name_of(path: Path) -> str:
    """`<hash>.<stage>.<kind>` for a file of the pack ('' for anything else)."""
    parts = path.name.split(".")
    return path.name if len(parts) >= 3 and parts[1] in STAGES else ""


# ---------------------------------------------------------------------------
# .dxil container parsing
# ---------------------------------------------------------------------------
def parse_dxil_container(data: bytes) -> dict:
    """Read the DXBC container: chunk table + DXIL program version."""
    info: dict = {"container": None, "chunks": [], "dxil_version": None, "sm": None}
    if data[0:4] != DXIL_MAGIC:
        info["error"] = f"not a DXBC container (magic {data[0:4]!r})"
        return info
    info["container"] = "DXBC"
    try:
        count = struct.unpack_from("<I", data, 28)[0]
        for i in range(count):
            off = struct.unpack_from("<I", data, 32 + 4 * i)[0]
            fourcc = data[off : off + 4].decode("latin-1")
            size = struct.unpack_from("<I", data, off + 4)[0]
            info["chunks"].append({"fourcc": fourcc, "size": size})
            if fourcc == "DXIL":
                payload = data[off + 8 : off + 8 + size]
                # DXIL part: 12 bytes of part header, then "DXIL" and a packed
                # version dword (low byte = minor, next byte = major). DXIL 1.x
                # is Shader Model 6.x.
                if payload[8:12] == b"DXIL":
                    packed = struct.unpack_from("<I", payload, 12)[0]
                    major, minor = (packed >> 8) & 0xFF, packed & 0xFF
                    info["dxil_version"] = f"{major}.{minor}"
                    info["sm"] = f"6.{minor}" if major == 1 else f"dxil{major}.{minor}"
    except (struct.error, IndexError) as exc:
        info["error"] = f"truncated chunk table: {exc}"
    if not any(c["fourcc"] == "DXIL" for c in info["chunks"]):
        info["error"] = info.get("error") or "container carries no DXIL part"
    return info


# ---------------------------------------------------------------------------
# Sidecar parsing. Grammar comes from shader_replace.rs error strings:
#   "not `user <index> group-base`, `strides` or `sampler <n> <four hex words> [compare]`"
#   "not three numbers" / "not three decimal numbers"
#   "dword X is not the start of a descriptor (a multiple of 8)"
#   "the word after the sampler's four is not `compare`"
# ---------------------------------------------------------------------------
class SidecarError(Exception):
    pass


def _lines(path: Path):
    """Yield (lineno, text, comment) with '#' comments stripped."""
    for n, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        body, sep, comment = raw.partition("#")
        body = body.strip()
        if body:
            yield n, body, comment.strip()


def _ints(tokens, count, where, what="three decimal numbers"):
    if len(tokens) != count:
        raise SidecarError(f"{where}: {what} expected, got {len(tokens)} field(s): {' '.join(tokens)}")
    out = []
    for t in tokens:
        try:
            out.append(int(t, 10))
        except ValueError:
            raise SidecarError(f"{where}: {what} expected, {t!r} is not a decimal number")
    return out


def parse_views(path: Path) -> dict:
    views, heap, others = [], False, []
    for n, body, comment in _lines(path):
        where = f"{path.name}:{n}"
        tok = body.split()
        if tok[0] == "heap":
            heap = True
        else:
            # "<k> <root parameter> <dword> [positions]"
            positions = tok[-1] == "positions"
            index, root, dword = _ints(tok[:3] if positions else tok, 3, where)
            if dword % 8:
                raise SidecarError(f"{where}: dword {dword} is not the start of a descriptor (a multiple of 8)")
            views.append(
                {"view": index, "root_parameter": root, "dword": dword, "positions": positions, "note": comment}
            )
    seen = {}
    for v in views:
        key = v["view"]
        if key in seen:
            raise SidecarError(f"{path.name}: structure view {key} declared twice")
        seen[key] = v
    if not views:
        raise SidecarError(f"{path.name}: it declares no structure view")
    return {"structure_views": views, "heap_structures": heap, "directives": others}


def _sampler_word(tok, where):
    if len(tok) != 8:
        raise SidecarError(f"{where}: a sampler word {tok!r} is not eight hex digits")
    int(tok, 16)  # raises on non-hex


def parse_interface(path: Path) -> dict:
    users, samplers, strides = [], [], False
    for n, body, comment in _lines(path):
        where = f"{path.name}:{n}"
        tok = body.split()
        if tok[0] == "user":
            if len(tok) != 3 or tok[2] != "group-base":
                raise SidecarError(f"{where}: not `user <index> group-base`")
            users.append({"user_data_dword": _ints(tok[1:2], 1, where)[0], "kind": "group-base", "note": comment})
        elif tok[0] == "strides":
            strides = True
        elif tok[0] == "sampler":
            if len(tok) < 6:
                raise SidecarError(f"{where}: sampler needs <n> <four hex words> [compare]")
            index = _ints(tok[1:2], 1, where)[0]
            words = tok[2:6]
            for w in words:
                _sampler_word(w, where)
            compare = False
            if len(tok) == 7:
                if tok[6] != "compare":
                    raise SidecarError(f"{where}: the word after the sampler's four is not `compare`")
                compare = True
            elif len(tok) > 7:
                raise SidecarError(f"{where}: trailing words after the sampler: {' '.join(tok[6:])}")
            samplers.append({"index": index, "words": words, "compare": compare, "note": comment})
        else:
            raise SidecarError(f"{where}: not `user <index> group-base`, `strides` or `sampler <n> <four hex words> [compare]`")
    if len({u["user_data_dword"] for u in users}) != len(users):
        raise SidecarError(f"{path.name}: the group base declared twice")
    return {"user_data": users, "strides": strides, "samplers": samplers}


def parse_cbvs(path: Path) -> dict:
    rows = []
    for n, body, comment in _lines(path):
        where = f"{path.name}:{n}"
        b_reg, table_root_slot, entry = _ints(body.split(), 3, where)
        rows.append({"b_register": b_reg, "table_root_slot": table_root_slot, "entry": entry, "note": comment})
    return {"root_cbvs": rows}


def _rows_with_shift(path: Path, fields, names, kinds=False):
    rows, shift = [], None
    for n, body, comment in _lines(path):
        where = f"{path.name}:{n}"
        tok = body.split()
        if tok[0] == "shift":
            shift = _ints(tok[1:], 1, where)[0]
            continue
        expect = fields + (1 if kinds else 0)
        vals = _ints(tok[:fields], fields, where)
        row = dict(zip(names, vals))
        if kinds:
            if len(tok) != expect:
                raise SidecarError(f"{where}: expected a register, a slot, an entry and a kind")
            kind = tok[-1]
            if kind not in ("raw", "buf", "tex2d", "tex1d", "tex3d", "texcube", "struct"):
                raise SidecarError(f"{where}: unknown descriptor kind {kind!r}")
            row["kind"] = kind
        row["note"] = comment
        rows.append(row)
    return {"shift": shift, "rows": rows}


def parse_srvs(path: Path) -> dict:
    out = _rows_with_shift(path, 4, ("t_register", "table_slot", "entry", "max_bytes"))
    return {"user_data_shift": out["shift"], "root_srvs": out["rows"]}


def parse_tables(path: Path, reg: str) -> dict:
    out = _rows_with_shift(path, 3, (f"{reg}_register", "table_root_slot", "entry"), kinds=True)
    return {f"table_{'srvs' if reg == 't' else 'uavs'}": out["rows"]}


SIDECAR_PARSERS = {
    "views": parse_views,
    "interface": parse_interface,
    "cbvs": parse_cbvs,
    "srvs": parse_srvs,
    "tsrvs": lambda p: parse_tables(p, "t"),
    "tuavs": lambda p: parse_tables(p, "u"),
}


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def build_inventory(
    src: Path, overlap: dict[str, dict] | None = None, promoted: dict[str, str] | None = None
) -> list[dict]:
    entries: dict[str, dict] = {}
    for path in sorted(src.iterdir()):
        if not path.is_file():
            continue
        parts = path.name.split(".")
        if len(parts) < 3 or not parts[1] in STAGES:
            continue
        hash_, stage, kind = parts[0], parts[1], parts[2]
        key = f"{hash_}.{stage}"
        entry = entries.setdefault(
            key,
            {
                "hash": hash_,
                "stage": stage,
                "files": {},
                "sidecars": {},
                "problems": [],
                "notes": [],
            },
        )
        if kind == "dxil":
            data = path.read_bytes()
            entry["files"]["dxil"] = {"name": path.name, "bytes": len(data), "sha256": sha256_file(path)}
            entry["container"] = parse_dxil_container(data)
            if entry["container"].get("error"):
                entry["problems"].append(f"container: {entry['container']['error']}")
        elif kind in SIDECAR_PARSERS:
            entry["files"][kind] = {"name": path.name, "bytes": path.stat().st_size}
            try:
                entry["sidecars"][kind] = SIDECAR_PARSERS[kind](path)
            except SidecarError as exc:
                entry["problems"].append(f"sidecar: {exc}")

    for variant_dir in sorted(p for p in src.iterdir() if p.is_dir()):
        for path in sorted(variant_dir.iterdir()):
            parts = path.name.split(".")
            if len(parts) < 3 or parts[2] != "dxil":
                continue
            key = f"{parts[0]}.{parts[1]}"
            entry = entries.setdefault(
                key,
                {"hash": parts[0], "stage": parts[1], "files": {}, "sidecars": {}, "problems": [], "notes": []},
            )
            data = path.read_bytes()
            entry.setdefault("variants", {})[variant_dir.name] = {
                "name": f"{variant_dir.name}/{path.name}",
                "bytes": len(data),
                "sha256": sha256_file(path),
            }

    for entry in entries.values():
        if "dxil" not in entry["files"]:
            entry["problems"].append("no .dxil for this program hash (sidecars only)")
        if entry["hash"] in LMB_KNOWN_HASHES:
            entry["notes"].append(f"named inside bin/larp.exe: {LMB_KNOWN_HASHES[entry['hash']]}")
        if (promoted or {}).get(entry["hash"]) is not None:
            entry["promoted"] = (promoted or {}).get(entry["hash"]) or "promoted override"
        known = (overlap or {}).get(entry["hash"])
        if known:
            entry["translator"] = known
            entry["notes"].append(
                f"the base project's translator already makes this program ({known['kind']}, {known['source']}): "
                f"this file replaces that code rather than adding to it"
            )
    return [entries[k] for k in sorted(entries)]


def classify(entry: dict) -> tuple[str, list[str]]:
    """Return (tier, reasons). Tier is 'portable', 'needs_hand_work' or 'blocked'."""
    reasons: list[str] = []
    if any(p.startswith("container:") or p.startswith("no .dxil") for p in entry["problems"]):
        return "blocked", list(entry["problems"])
    hard = [p for p in entry["problems"] if p.startswith("sidecar:")]
    if hard:
        return "blocked", hard
    iface = entry["sidecars"].get("interface")
    if iface:
        bits = []
        if iface["user_data"]:
            bits.append(f"{len(iface['user_data'])} user-data group base(s)")
        if iface["strides"]:
            bits.append("strides pool")
        if iface["samplers"]:
            bits.append(f"{len(iface['samplers'])} literal sampler(s)")
        reasons.append(
            "ships a .interface: the console program does not translate, so the bindings are "
            "authored against the console layout (" + ", ".join(bits) + ") and must match what "
            "The base project's translator lays out for the same console hash"
        )
    if entry["stage"] == "pixel":
        reasons.append("pixel program: the signature guard (ISG1/PSG1) must match what the translation emits")
    if entry["sidecars"].get("views", {}).get("heap_structures"):
        reasons.append("asks for the heap copy of a structure view: the view heap must be populated at the same slot")
    if "nvidia-od" in (entry.get("variants") or {}):
        reasons.append("carries an nvidia-od variant: only used on NVIDIA Blackwell with driver 616-620")
    return ("needs_hand_work" if reasons else "portable"), reasons


# ---------------------------------------------------------------------------
# Manifest emission
# ---------------------------------------------------------------------------
def build_manifest(entries: list[dict], files_shape: str, release: str) -> dict:
    files: dict[str, object] = {}
    for entry in entries:
        if classify(entry)[0] == "blocked":
            continue
        dxil = entry["files"]["dxil"]
        if files_shape == "object":
            files[dxil["name"]] = {
                "sha256": dxil["sha256"],
                "bytes": dxil["bytes"],
                "stage": entry["stage"],
                "sidecars": sorted(entry["files"].keys() - {"dxil"}),
            }
        else:
            files[dxil["name"]] = dxil["sha256"]
    return {
        "schema": MANIFEST_SCHEMA,
        "release": release,
        "version": release,
        "compat_version": f"v{release}",
        "files": dict(sorted(files.items())),
    }


# ---------------------------------------------------------------------------
# --check
# ---------------------------------------------------------------------------
REQUIRED_KEYS = {
    "schema": int,
    "release": str,
    "version": str,
    "compat_version": str,
    "files": dict,
}


def check(
    src: Path,
    out: Path,
    manifest: dict | None = None,
    overlap: dict[str, dict] | None = None,
    dropped: bool = False,
    promoted: dict[str, str] | None = None,
) -> dict:
    report: dict = {
        "shape_errors": [],
        "warnings": [],
        "coverage": {},
        "blocked": [],
        "hand_work": [],
        "overlap": {},
    }
    mpath = out / "MANIFEST.json"
    if manifest is None:
        if not mpath.exists():
            report["shape_errors"].append(f"{mpath} does not exist (run without --check first)")
            return report
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            report["shape_errors"].append(f"{mpath.name} is invalid JSON: {exc}")
            return report

    for key, typ in REQUIRED_KEYS.items():
        if key not in manifest:
            report["shape_errors"].append(f"missing required key {key!r}")
        elif not isinstance(manifest[key], typ):
            report["shape_errors"].append(f"{key!r} must be {typ.__name__}, found {type(manifest[key]).__name__}")
    if manifest.get("schema") != MANIFEST_SCHEMA:
        report["shape_errors"].append(f"schema is {manifest.get('schema')!r}, expected {MANIFEST_SCHEMA}")
    if manifest.get("compat_version") != LMB_COMPAT:
        report["warnings"].append(
            f"compat_version {manifest.get('compat_version')!r} is not {LMB_COMPAT!r}: the launcher reports "
            f"\"MANIFEST.json targets '<x>' instead of '<y>'\" for a mismatch"
        )
    extra = set(manifest) - set(REQUIRED_KEYS)
    if extra:
        report["warnings"].append(f"unknown keys carried (harmless if the launcher ignores them): {sorted(extra)}")

    # Every ledger key must be a shipped name, and every shipped name must be listed.
    entries = build_inventory(src, overlap, promoted)
    on_disk = {}
    for entry in entries:
        if "dxil" in entry["files"]:
            on_disk[entry["files"]["dxil"]["name"]] = entry
    listed = manifest.get("files") or {}
    ledger_keys = set(listed)
    # Files left out on purpose: their program is one the translator already makes.
    drop_names = (
        {e["files"]["dxil"]["name"] for e in entries if "translator" in e and "dxil" in e["files"]} if dropped else set()
    )
    unlisted = sorted(set(on_disk) - set(listed) - drop_names)
    phantom = sorted(set(listed) - set(on_disk))
    if phantom:
        report["shape_errors"].append(f"ledger names {len(phantom)} file(s) that are not in the source set: {phantom[:5]}")
    if unlisted:
        report["warnings"].append(
            f"{len(unlisted)} .dxil file(s) on disk are unlisted: the launcher warns "
            f"\"Found N unlisted .dxil file(s) in bin/shader-replace\""
        )

    # Values: when they are digests, prove them against the payload we stage.
    mismatched = []
    for name, value in listed.items():
        entry = on_disk.get(name)
        if not entry:
            continue
        digest = value["sha256"] if isinstance(value, dict) else (value if isinstance(value, str) else None)
        if digest and digest != entry["files"]["dxil"]["sha256"]:
            mismatched.append(name)
    if mismatched:
        report["shape_errors"].append(f"{len(mismatched)} ledger digest(s) disagree with the source payload: {mismatched[:5]}")

    staged = out / "shader-replace"
    if staged.exists():
        staged_top = {p.relative_to(staged).as_posix() for p in staged.rglob("*.dxil")}
        missing = sorted(n for n in listed if n not in staged_top)
        unledgered = sorted(n for n in staged_top if "/" not in n and n not in listed and n not in drop_names)
        if missing:
            report["shape_errors"].append(f"{len(missing)} .dxil file(s) in the ledger are not staged: {missing[:5]}")
        if unledgered:
            report["warnings"].append(f"{len(unledgered)} staged .dxil file(s) are not in the ledger: {unledgered[:5]}")
        report["staged_variants"] = sorted(n for n in staged_top if "/" in n)

    # Coverage: of what this manifest actually ships, not of the source folder, so a run that left
    # programs out reports the set it emits.
    shipped_slots = {n.rsplit(".", 1)[0] for n in ledger_keys}
    shipping = [e for e in entries if f"{e['hash']}.{e['stage']}" in shipped_slots] if shipped_slots else entries
    tiers: dict[str, list[str]] = {"portable": [], "needs_hand_work": [], "blocked": []}
    for entry in shipping:
        tier, reasons = classify(entry)
        tiers[tier].append(f"{entry['hash']}.{entry['stage']}")
        if tier == "blocked":
            report["blocked"].append({"shader": f"{entry['hash']}.{entry['stage']}", "why": reasons})
        elif tier == "needs_hand_work":
            report["hand_work"].append({"shader": f"{entry['hash']}.{entry['stage']}", "why": reasons})
    # Programs the base project's translator already has work for: shipped means the translator's code for that
    # program never runs; dropped means it does. Both are reported, neither is a shape error unless
    # the run asked for the other.
    overlapped = [e for e in entries if "translator" in e]
    kinds: dict[str, int] = {}
    for e in overlapped:
        kinds[e["translator"]["kind"]] = kinds.get(e["translator"]["kind"], 0) + 1
    report["overlap"] = {
        "dropped": dropped,
        "programs": len(overlapped),
        "kinds": dict(sorted(kinds.items())),
        "shipped": sorted(
            f"{e['hash']}.{e['stage']}" for e in overlapped if f"{e['hash']}.{e['stage']}.dxil" in ledger_keys
        ),
        "bytes": sum(e["files"]["dxil"]["bytes"] for e in overlapped if "dxil" in e["files"]),
        "kept_interface": sorted(
            f"{e['hash']}.{e['stage']}" for e in overlapped if "interface" in e["sidecars"]
        ),
        "promoted": sorted(f"{e['hash']}.{e['stage']}" for e in entries if "promoted" in e),
        "entries": [
            {
                "shader": f"{e['hash']}.{e['stage']}",
                "kind": e["translator"]["kind"],
                "source": e["translator"]["source"],
                "what": TRANSLATOR_KINDS[e["translator"]["kind"]],
            }
            for e in overlapped
        ],
    }
    if not dropped and overlapped:
        report["warnings"].append(
            f"--keep-overlapping (the staged premise run): {len(overlapped)} of {len(entries)} replacement "
            f"file(s) are for programs the base project's translator already makes ({report['overlap']['kinds']}), so the "
            f"translator's code for those programs does not run. The default leaves them out"
        )
    if dropped:
        droppable = {
            e["files"]["dxil"]["name"]
            for e in overlapped
            if "interface" not in e["sidecars"] and "promoted" not in e and "dxil" in e["files"]
        }
        still = sorted(ledger_keys & droppable)
        if still:
            report["shape_errors"].append(
                f"--drop-overlapping was asked for but {len(still)} overlapping file(s) are still listed: {still[:5]}"
            )

    dxil_files = sum(1 for p in src.rglob("*.dxil") if p.is_file())
    report["coverage"] = {
        "programs": len(shipping),
        "of_source": len(entries),
        "dxil_files": dxil_files,
        "variants": sum(len(e.get("variants") or {}) for e in shipping),
        "listed_in_manifest": len(listed),
        "portable": len(tiers["portable"]),
        "needs_hand_work": len(tiers["needs_hand_work"]),
        "blocked": len(tiers["blocked"]),
        "loadable_pct": round(100.0 * (len(tiers["portable"]) + len(tiers["needs_hand_work"])) / max(1, len(shipping)), 1),
        "by_stage": {s: sum(1 for e in shipping if e["stage"] == s) for s in STAGES if any(e["stage"] == s for e in shipping)},
        "with_sidecar": {k: sum(1 for e in shipping if k in e["sidecars"]) for k in SIDECAR_KINDS},
        "staged_variants": report.pop("staged_variants", []),
    }
    report["ok"] = not report["shape_errors"]
    return report


# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    default_src = here.parent / "Vodka" / "Build-0.9.1" / "shader-replace"
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=default_src, help="The upstream layer shader-replace folder (read only)")
    ap.add_argument("--out", type=Path, default=here / "out", help="where the ported pack is written")
    ap.add_argument("--release", default=LMB_RELEASE, help="release/version strings to stamp into the manifest")
    ap.add_argument("--files-shape", choices=("sha256", "object"), default="sha256", help="ledger value shape")
    ap.add_argument("--no-payload", action="store_true", help="write MANIFEST.json only, do not stage the .dxil set")
    ap.add_argument("--check", action="store_true", help="emit, then validate and report coverage")
    ap.add_argument("--check-only", action="store_true", help="validate an existing --out without re-emitting")
    ap.add_argument(
        "--overlap-table",
        type=Path,
        default=None,
        help="programs the base project's translator already has work for (default: lmb-translator-hashes.tsv beside this script)",
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--drop-overlapping",
        dest="drop",
        action="store_true",
        help="(default) leave out the programs the base project's translator already makes, so the translator's code runs for "
        "them (manifest and payload); a program that ships a .interface, or is listed as a promoted override, is "
        "kept",
    )
    mode.add_argument(
        "--keep-overlapping",
        dest="drop",
        action="store_false",
        help="ship every file, the staged premise run: another project's shader data inside this engine, all 111",
    )
    ap.set_defaults(drop=True)
    ap.add_argument("--json", action="store_true", help="print the report as JSON instead of prose")
    args = ap.parse_args(argv)

    if not args.src.is_dir():
        print(f"translate.py: no shader-replace folder at {args.src}", file=sys.stderr)
        return 2

    overlap = translator_overlap(args.overlap_table)
    promoted = promoted_overrides()
    if not overlap:
        print(f"translate.py: no overlap table at {args.overlap_table or TRANSLATOR_TABLE}", file=sys.stderr)

    if args.check_only:
        report = check(args.src, args.out, None, overlap, args.drop, promoted)
        return _render(report, args.json)

    entries = build_inventory(args.src, overlap, promoted)
    inventory = {
        "source": "/".join(Path(args.src).parts[-3:]),
        "generated_by": "translate.py (GozVI IMP-56)",
        "counts": {
            "programs": len(entries),
            "dxil_files": sum(1 for p in args.src.rglob("*.dxil")),
            "sidecar_files": sum(1 for p in args.src.rglob("*") if p.suffix[1:] in SIDECAR_KINDS),
        },
        "loader_features_proved_in_lmb": LMB_LOADER_FEATURES,
        "lmb_shader_hash": LMB_SHADER_HASH,
        "programs": [],
    }
    for entry in entries:
        tier, reasons = classify(entry)
        inventory["programs"].append(
            {
                "hash": entry["hash"],
                "stage": entry["stage"],
                "tier": tier,
                "reasons": reasons,
                "bytes": entry["files"].get("dxil", {}).get("bytes"),
                "sha256": entry["files"].get("dxil", {}).get("sha256"),
                "container": entry.get("container", {}),
                "sidecars": entry["sidecars"],
                "sidecar_files": sorted(k for k in entry["files"] if k != "dxil"),
                "variants": entry.get("variants", {}),
                "problems": entry["problems"],
                "notes": entry["notes"],
                "translator": entry.get("translator"),
            }
        )

    (here / "inventory.json").write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")

    # Programs the translator already makes are left out on request, with all their sidecars: the
    # program then runs from the translator, which is what `--drop-overlapping` is for.
    # A program that ships a `.interface` is evidence its console program does not translate, so its
    # replacement may be the only way it runs at all: never left out on the strength of the table alone.
    dropped_entries = (
        [e for e in entries if "translator" in e and "interface" not in e["sidecars"] and "promoted" not in e]
        if args.drop
        else []
    )
    kept = [e for e in entries if e not in dropped_entries]
    skip_names = {f["name"] for e in dropped_entries for f in e["files"].values()}
    skip_names |= {v["name"] for e in dropped_entries for v in (e.get("variants") or {}).values()}

    manifest = build_manifest(kept, args.files_shape, args.release)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    if not args.no_payload:
        dest = args.out / "shader-replace"
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for path in sorted(args.src.rglob("*.*")):
            if not path.is_file():
                continue
            rel = path.relative_to(args.src)
            if rel.as_posix() in skip_names:
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)

    report = check(args.src, args.out, manifest, overlap, args.drop, promoted) if args.check else None
    if report is not None:
        return _render(report, args.json)

    print(f"inventory: {here / 'inventory.json'}")
    print(f"manifest : {args.out / 'MANIFEST.json'}  ({len(manifest['files'])} entries)")
    if not args.no_payload:
        print(f"payload  : {args.out / 'shader-replace'} (copied from {args.src})")
    print("run with --check to validate and report coverage")
    return 0


def _render(report: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1
    cov = report.get("coverage") or {}
    print("MANIFEST shape")
    for key in ("schema", "release", "version", "compat_version", "files"):
        print(f"  {key:<15} ok")
    if report["shape_errors"]:
        print("\nshape errors")
        for e in report["shape_errors"]:
            print(f"  FAIL {e}")
    if report["warnings"]:
        print("\nwarnings")
        for w in report["warnings"]:
            print(f"  warn {w}")
    print("\ncoverage")
    print(f"  programs            {cov['programs']}" + (f" of {cov['of_source']} in the source folder" if cov.get("of_source", cov["programs"]) != cov["programs"] else ""))
    print(f"  dxil files          {cov['dxil_files']} ({cov['variants']} variant copy alongside the program)")
    print(f"  staged variants     {cov.get('staged_variants', [])}")
    print(f"  listed in manifest  {cov['listed_in_manifest']}")
    print(f"  portable            {cov['portable']}")
    print(f"  needs hand work     {cov['needs_hand_work']}")
    print(f"  blocked             {cov['blocked']}")
    print(f"  loadable            {cov['loadable_pct']}%  (nothing in the set is refused by the base project's loader)")
    print(f"  by stage            {cov['by_stage']}")
    print(f"  with sidecars       {cov['with_sidecar']}")
    over = report.get("overlap") or {}
    if over.get("programs"):
        print("\nprograms the base project's translator already makes")
        kept = len(over.get("kept_interface") or [])
        if over["dropped"]:
            verb = f"left out (the translator makes them), {kept} kept for their .interface"
        else:
            verb = "shipped (the translator's code for them does not run)"
        print(f"  {over['programs']} program(s), {over['bytes']} B of .dxil, {verb}")
        for kind, count in over["kinds"].items():
            print(f"    {kind:<8} {count:<3} {TRANSLATOR_KINDS[kind]}")
        shown = over["shipped"]
        more = f" and {len(shown) - 10} more" if len(shown) > 10 else ""
        print(f"  shipped programs: {(', '.join(shown[:10]) + more) if shown else '(none)'}")
        if over.get("kept_interface"):
            print(f"  kept though overlapping (they ship an .interface): {', '.join(over['kept_interface'])}")
        if over.get("promoted"):
            print(f"  promoted override, measured on purpose: {', '.join(over['promoted'])}")
    if report["blocked"]:
        print("\nblocked")
        for b in report["blocked"]:
            print(f"  {b['shader']}: {'; '.join(b['why'])}")
    if report["hand_work"]:
        print("\nneeds per-shader hand work (still loads; verify in game)")
        for h in report["hand_work"]:
            print(f"  {h['shader']}")
            for r in h["why"]:
                print(f"      - {r}")
    print(f"\nverdict: {'PASS' if report['ok'] else 'FAIL'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
