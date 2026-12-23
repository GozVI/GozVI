#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Move settings between GozVI and the two forks it merges.

    python migrate.py lmb2toml   fixtures/base.representative.toml out.gozvi.toml
    python migrate.py toml2lmb   example.gozvi.toml              out.lmb.toml
    python migrate.py vodka2toml fixtures/layer.settings.ini       out.gozvi.toml [--bindings fixtures/layer.bindings.ini]
    python migrate.py toml2vodka example.gozvi.toml              out_dir/
    python migrate.py env        example.gozvi.toml              [out.ps1]
    python migrate.py roundtrip                                    # every fixture, both directions

The mapping, defaults, value ranges and LARP_* export names all come from
gozvi.schema.json: this file carries no second copy of the table. Every emitted
gozvi.toml is checked with validate.py before it is written.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# A .pyc for the sibling module would record this folder's absolute path.
sys.dont_write_bytecode = True
import validate  # noqa: E402  (same directory)

SCHEMA_PATH = HERE / "gozvi.schema.json"

# Values a fork spells with a meaning GozVI expresses differently.
ALIASES = {
    "frame.pacing": {
        "cap": ("off", "The base project's `cap` means the rate cap does the pacing; GozVI writes pacing off"),
    },
}

# Keys a fork spells with a different NAME for the same setting. The base project's launcher
# writes the multiplier as `fg_multiplier` and the generator as `fg_backend` (both from its own
# registry, same LARP_FRAME_GENERATION / LARP_FG_BACKEND), so a file that carries them used to
# lose the ask: the key appeared only in "not carried" and the config fell back to the 2x default.
LMB_SPELLINGS = {
    "graphics.fg_multiplier": (
        "frame.generation", {},
        "the base project's fg_multiplier is the same ask under another name (same "
        "LARP_FRAME_GENERATION, same off/2x..6x list)"),
    "graphics.fg_backend": (
        "frame.generator", {"auto": "default", "dlss_streamline": "dlss", "dlss_ngx": "dlss"},
        "the base project's fg_backend names the generator"),
}

# Where a fork's own file spells a value differently from GozVI. The env spelling
# lives in the schema (x-encode); these are the file spellings.
FILE_SPELLING = {
    ("vodka", "frame.pacing"): {"off": "0", "smooth": "1", "static": "static"},
    ("lmb", "frame.pacing"): {"off": "off", "smooth": "smooth", "static": "static"},
}


# --------------------------------------------------------------------------- #
# schema index
# --------------------------------------------------------------------------- #
class Field:
    def __init__(self, path, node):
        self.path = path                    # ("graphics", "upscaler") / ("graphics","title","grass_lod")
        self.node = node
        self.env = node.get("x-env")
        self.target = node.get("x-target")
        self.vodka = node.get("x-vodka")
        self.lmb = node.get("x-lmb")
        self.encode = node.get("x-encode") or {}
        self.roundtrip = node.get("x-roundtrip", False)
        self.default = node.get("default")
        self.note = node.get("x-note")

    @property
    def toml_path(self):
        return ".".join(self.path)

    @property
    def leaf(self):
        return self.path[-1]


def load_schema():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    fields = []

    def walk(node, prefix):
        node = validate.resolve(node, schema)
        props = node.get("properties")
        if not props:
            return
        for name, child in props.items():
            child_resolved = validate.resolve(child, schema)
            if child_resolved.get("properties"):
                walk(child_resolved, prefix + (name,))
            else:
                fields.append(Field(prefix + (name,), child_resolved))

    walk(schema, ())
    return schema, fields


# --------------------------------------------------------------------------- #
# values
# --------------------------------------------------------------------------- #
def norm(text):
    return re.sub(r"[\s_-]+", " ", str(text).strip().lower())


def coerce(node, raw, schema):
    """Best-effort conversion of a fork's string value into the schema's own vocabulary."""
    node = validate.resolve(node, schema)
    if "anyOf" in node:
        for branch in node["anyOf"]:
            value, ok = coerce(branch, raw, schema)
            if ok:
                return value, True
        return raw, False
    if "oneOf" in node:
        for branch in node["oneOf"]:
            value, ok = coerce(branch, raw, schema)
            if ok:
                return value, True
        return raw, False
    if "const" in node:
        return node["const"], norm(raw) == norm(node["const"])
    if "enum" in node:
        for candidate in node["enum"]:
            if validate.same(candidate, raw) or norm(candidate) == norm(raw):
                return candidate, True
        return raw, False
    types = node.get("type")
    types = types if isinstance(types, list) else ([types] if types else [])
    if "boolean" in types:
        text = norm(raw)
        if text in ("1", "true", "on", "yes"):
            return True, True
        if text in ("0", "false", "off", "no"):
            return False, True
        return raw, False
    if "integer" in types and "number" not in types:
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            return raw, False
        lo, hi = node.get("minimum"), node.get("maximum")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            return value, False
        return value, True
    if "number" in types:
        try:
            value = float(str(raw).strip())
        except (TypeError, ValueError):
            return raw, False
        if value == int(value):
            value = int(value)
        lo, hi = node.get("minimum"), node.get("maximum")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            return value, False
        return value, True
    if "string" in types:
        return str(raw), True
    return raw, False


def why_out_of_range(node, raw):
    """Why a fork's value cannot be carried, naming the limit. Never clamps, never guesses."""
    branches = node.get("anyOf") or node.get("oneOf") or [node]
    try:
        number = float(str(raw).strip())
    except (TypeError, ValueError):
        number = None
    if number is not None:
        for branch in branches:
            lo, hi = branch.get("minimum"), branch.get("maximum")
            if hi is not None and number > hi:
                return "above the %s maximum" % hi
            if lo is not None and number < lo:
                return "below the %s minimum" % lo
    allowed = []
    for branch in branches:
        allowed.extend(branch.get("enum", []))
    if allowed:
        return "not one of %s" % ", ".join(map(str, allowed))
    return "not a value this key accepts"


def encode(node, value, fork):
    """GozVI value -> the string a fork's file holds."""
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, float):
        text = ("%f" % value).rstrip("0").rstrip(".")
        return text or "0"
    return str(value)


def get_path(doc, path):
    node = doc
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return None, False
        node = node[part]
    return node, True


def set_path(doc, path, value):
    node = doc
    for part in path[:-1]:
        node = node.setdefault(part, {})
    node[path[-1]] = value


def flatten(doc, prefix=()):
    out = {}
    for key, value in doc.items():
        path = prefix + (key,)
        if isinstance(value, dict):
            out.update(flatten(value, path))
        else:
            out[".".join(path)] = value
    return out


# --------------------------------------------------------------------------- #
# readers / writers
# --------------------------------------------------------------------------- #
def read_ini(path):
    """settings.ini / bindings.ini -> {"section": {key: value}} ('*' for a flat file)."""
    doc = {"*": {}}
    section = "*"
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith((";", "#")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            doc.setdefault(section, {})
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            doc.setdefault(section, {})[key.strip()] = value.strip()
    return doc


def write_ini(sections, header_lines):
    out = list(header_lines) + [""]
    for section, body in sections.items():
        if not body:
            continue
        if section != "*":
            out.append("[%s]" % section)
        for key, value in body.items():
            out.append("%s = %s" % (key, value))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def toml_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return '"%s"' % text


def toml_key(key):
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", str(key)) else '"%s"' % str(key).replace('"', '\\"')


def write_toml(doc, header_lines):
    """Minimal TOML writer: scalars first, then tables, tables sorted by depth."""
    out = list(header_lines) + [""]

    def emit(table, path):
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
        tables = {k: v for k, v in table.items() if isinstance(v, dict)}
        if path:
            out.append("[%s]" % ".".join(toml_key(part) for part in path))
        for key, value in scalars.items():
            out.append("%s = %s" % (toml_key(key), toml_scalar(value)))
        if path and (scalars or not tables):
            out.append("")
        for key, value in tables.items():
            emit(value, path + [key])

    root_scalars = {k: v for k, v in doc.items() if not isinstance(v, dict)}
    for key, value in root_scalars.items():
        out.append("%s = %s" % (toml_key(key), toml_scalar(value)))
    if root_scalars:
        out.append("")
    for key, value in doc.items():
        if isinstance(value, dict):
            emit(value, [key])
    return "\n".join(out).rstrip() + "\n"


# --------------------------------------------------------------------------- #
# conversions
# --------------------------------------------------------------------------- #
def from_lmb(lmb_path, schema, fields):
    doc = tomllib.loads(Path(lmb_path).read_text(encoding="utf-8"))
    flat = flatten(doc)
    out = {"schema": 1}
    notes, missing, consumed = [], [], set()
    for field in fields:
        if not field.lmb or field.leaf in ("buttons", "actions"):
            continue
        raw, found = flat.get(field.lmb), field.lmb in flat
        if found:
            consumed.add(field.lmb)
        else:
            hits = [k for k in flat if k.endswith("." + field.lmb.split(".")[-1])]
            if len(hits) == 1:
                raw, found = flat[hits[0]], True
                consumed.add(hits[0])
                notes.append("%s: read from lmb key %s (table differs from the schema's canonical %s)"
                             % (field.toml_path, hits[0], field.lmb))
        if not found:
            continue
        value, ok = coerce(field.node, raw, schema)
        if not ok and str(raw).strip().lower() == "default":
            notes.append("%s: %s says 'default' (whatever the runtime ships); GozVI has no "
                         "tri-state, so the key is left out" % (field.toml_path, field.lmb))
            continue
        if not ok:
            alias = ALIASES.get(field.toml_path, {}).get(str(raw).strip().lower())
            if alias:
                value, ok = coerce(field.node, alias[0], schema)
                notes.append("%s: %r -> %r (%s)" % (field.toml_path, raw, alias[0], alias[1]))
        if not ok:
            notes.append("refused: %s: %r from %s is %s; the key is left out, not clamped"
                         % (field.toml_path, raw, field.lmb, why_out_of_range(field.node, raw)))
            continue
        set_path(out, field.path, value)

    for spelled, (toml_path, value_map, why) in LMB_SPELLINGS.items():
        if spelled not in flat or spelled in consumed:
            continue
        field = next((f for f in fields if f.toml_path == toml_path), None)
        if field is None or get_path(out, field.path)[1]:
            continue
        raw = flat[spelled]
        consumed.add(spelled)
        if toml_path == "frame.generator" and str(raw).strip().lower() == "off":
            set_path(out, ("frame", "generation"), "off")
            notes.append("frame.generation: %s = 'off' means generation is off; generation set to 'off'"
                         % spelled.split(".")[-1])
            continue
        mapped = value_map.get(str(raw).strip().lower(), raw)
        value, ok = coerce(field.node, mapped, schema)
        if ok:
            set_path(out, field.path, value)
            notes.append("%s: read %s as %s (%s)" % (toml_path, spelled, mapped, why))
        else:
            notes.append("refused: %s: %r from %s is %s; the key is left out, not clamped"
                         % (toml_path, raw, spelled, why_out_of_range(field.node, raw)))

    alias_map = schema.get("x-gozvi", {}).get("aliases", {}).get("newer_schema", {})
    by_leaf = {f.leaf: f for f in fields}
    for key, raw in flat.items():
        if key in consumed:
            continue
        leaf = key.split(".")[-1]
        canonical = alias_map.get(leaf)
        if canonical and canonical in by_leaf:
            field = by_leaf[canonical]
            consumed.add(key)
            if get_path(out, field.path)[1]:
                continue
            value, ok = coerce(field.node, raw, schema)
            if ok:
                set_path(out, field.path, value)
                notes.append("%s: read the newer-schema name %s as %s"
                             % (field.toml_path, leaf, canonical))
            else:
                notes.append("refused: %s: newer-schema %s held %r, which is %s; the key is "
                             "left out, not clamped" % (field.toml_path, leaf, raw,
                                                        why_out_of_range(field.node, raw)))

    orphans = sorted(k for k in flat if k not in consumed
                     and not k.startswith(("meta.", "updates.", "achievements.", "launcher.", "overrides."))
                     and not re.match(r"^controls\.(ds_|bindings\.)", k)
                     and k not in ("mods.loader", "ui.overlay_style"))

    bindings = doc.get("controls", {}).get("bindings", {})
    if isinstance(bindings, dict) and bindings:
        for key, value in bindings.items():
            bucket = "actions" if re.match(r"^(INPUT_|Axis )", key) else "buttons"
            set_path(out, ("input", bucket, key), str(value))
    overrides = doc.get("overrides", {})
    if isinstance(overrides, dict) and overrides:
        out["overrides"] = {k: str(v) for k, v in overrides.items()}
    return out, notes, orphans


def to_lmb(doc, fields, schema):
    out = {"meta": {"config_schema": 1}}
    for field in fields:
        if not field.lmb:
            continue
        value, found = get_path(doc, field.path)
        if not found:
            continue
        if field.leaf in ("buttons", "actions"):
            continue
        spelling = FILE_SPELLING.get(("lmb", field.toml_path), {})
        text = spelling.get(str(value), encode(field.node, value, "lmb"))
        set_path(out, tuple(field.lmb.split(".")), text)
    for bucket, target in (("buttons", "buttons"), ("actions", "actions")):
        table = get_path(doc, ("input", bucket))[0]
        if isinstance(table, dict) and table:
            bindings = out.setdefault("controls", {}).setdefault("bindings", {})
            for key, value in table.items():
                bindings[key] = str(value)
    if isinstance(doc.get("overrides"), dict) and doc["overrides"]:
        out["overrides"] = {k: str(v) for k, v in doc["overrides"].items()}
    return out


def from_vodka(settings_path, bindings_path, schema, fields):
    ini = read_ini(settings_path)
    bind = read_ini(bindings_path)["*"] if bindings_path else {}
    out = {"schema": 1}
    notes, missing, consumed = [], [], set()
    for field in fields:
        if not field.vodka or field.vodka in ("env-only",) or re.search(r"\[[A-Za-z_\\^\\$:]+\]\Z", field.vodka):
            continue
        match = re.match(r"^settings\.ini\[([a-z]+)\]\.(.+)$", field.vodka)
        if not match:
            match = re.match(r"^bindings\.ini\.(.+)$", field.vodka)
            if not match:
                continue
            raw, found = bind.get(match.group(1)), match.group(1) in bind
            source = "bindings.ini." + match.group(1)
            if found:
                consumed.add(source)
        else:
            section, key = match.group(1), match.group(2)
            raw = ini.get(section, {}).get(key)
            found = key in ini.get(section, {})
            source = "settings.ini[%s].%s" % (section, key)
            if found:
                consumed.add(source)
        if not found:
            missing.append(source)
            continue
        value, ok = coerce(field.node, raw, schema)
        if not ok and str(raw).strip().lower() == "default":
            notes.append("%s: %s says 'default' (the title's own value); GozVI has no "
                         "tri-state, so the key is left out" % (field.toml_path, source))
            continue
        if not ok:
            notes.append("refused: %s: %r from %s is %s; the key is left out, not clamped"
                         % (field.toml_path, raw, source, why_out_of_range(field.node, raw)))
            continue
        set_path(out, field.path, value)
        if field.toml_path == "input.sensitivity":
            notes.append("input.sensitivity: carried %s unchanged from %s, but the upstream layer's scale "
                         "differs from the base project's (0.135 vs 1.000) - re-tune once after migrating"
                         % (raw, source))
    alias_map = schema.get("x-gozvi", {}).get("aliases", {}).get("newer_schema", {})
    by_leaf = {f.leaf: f for f in fields}
    for section in ("picture", "untested"):
        for key, raw in list(ini.get(section, {}).items()):
            source = "settings.ini[%s].%s" % (section, key)
            if source in consumed:
                continue
            canonical = alias_map.get(key)
            if canonical and canonical in by_leaf:
                field = by_leaf[canonical]
                consumed.add(source)
                if get_path(out, field.path)[1]:
                    continue
                value, ok = coerce(field.node, raw, schema)
                if ok:
                    set_path(out, field.path, value)
                    notes.append("%s: read the newer-schema name %s from %s"
                                 % (field.toml_path, key, source))
                else:
                    notes.append("refused: %s: newer-schema %s held %r, which is %s; the "
                                 "key is left out, not clamped" % (field.toml_path, key, raw,
                                                                     why_out_of_range(field.node, raw)))

    for key, value in bind.items():
        if "bindings.ini." + key in consumed:
            continue
        bucket = "actions" if re.match(r"^(INPUT_|Axis )", key) else "buttons"
        set_path(out, ("input", bucket, key), str(value))
        consumed.add("bindings.ini." + key)

    leftovers = []
    for section, body in ini.items():
        for key in body:
            source = "settings.ini[%s].%s" % (section, key) if section != "*" else "settings.ini.%s" % key
            if source not in consumed and section in ("picture", "untested"):
                leftovers.append(source)
    for key in bind:
        if "bindings.ini." + key not in consumed:
            leftovers.append("bindings.ini." + key)
    return out, notes, leftovers


def to_vodka(doc, fields, schema):
    settings = {"picture": {}, "untested": {}}
    bindings = {"*": {}}
    for field in fields:
        value, found = get_path(doc, field.path)
        if not found or not field.vodka or field.vodka == "env-only":
            continue
        if field.leaf in ("buttons", "actions"):
            for key, item in (value or {}).items():
                bindings["*"][key] = str(item)
            continue
        match = re.match(r"^settings\.ini\[([a-z]+)\]\.(.+)$", field.vodka)
        if match:
            spelling = FILE_SPELLING.get(("vodka", field.toml_path), {})
            settings.setdefault(match.group(1), {})[match.group(2)] = \
                spelling.get(str(value), encode(field.node, value, "vodka"))
            continue
        match = re.match(r"^bindings\.ini\.(.+)$", field.vodka)
        if match:
            bindings["*"][match.group(1)] = encode(field.node, value, "vodka")
    if (doc.get("compat", {}) or {}).get("emit_alias_keys", True):
        alias_of = {canonical: alias for alias, canonical
                    in schema.get("x-gozvi", {}).get("aliases", {}).get("newer_schema", {}).items()}
        for section in settings.values():
            for canonical, alias in alias_of.items():
                if canonical in section:
                    section[alias] = section[canonical]
    return settings, bindings


def env_export(doc, schema, fields, shell="powershell"):
    """The LARP_* block a direct launch needs, in the schema's precedence order."""
    exports = []
    for field in fields:
        if not field.env:
            continue
        value, found = get_path(doc, field.path)
        if not found:
            continue
        if isinstance(value, bool):
            text = field.encode.get(str(value).lower(), "1" if value else "0")
        elif isinstance(value, (int, float)):
            text = str(value)
        else:
            text = field.encode.get(value, value)
        exports.append((field.env, text))
    overrides = doc.get("overrides") or {}
    for key, value in overrides.items():
        exports = [e for e in exports if e[0] != key]
        exports.append((key, str(value)))
    if shell == "powershell":
        return "\n".join(['$env:%s = "%s"' % (k, v) for k, v in exports]) + "\n"
    return "\n".join(['export %s="%s"' % (k, v) for k, v in exports]) + "\n"


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
HEADER = "# Generated by migrate.py from {0}. Edit the GozVI config, not this file."


def check(doc, schema):
    checker = validate.Checker(schema)
    checker.validate(doc, schema, "")
    validate.cross_checks(doc, schema, checker)
    return checker


def report(label, doc, schema, notes, missing, out_path=None):
    checker = check(doc, schema)
    status = "PASS" if not checker.errors else "FAIL"
    refused = [n for n in notes if n.startswith("refused: ")]
    print("  %-34s %s  %d keys, %d warnings, %d not carried%s"
          % (label, status, checker.checked, len(notes), len(missing),
             ", %d REFUSED" % len(refused) if refused else ""))
    for note in notes:
        if note.startswith("refused: "):
            print("      REFUSED %s" % note[len("refused: "):])
        else:
            print("      note: %s" % note)
    for path, msg in checker.errors:
        print("      ERROR %s: %s" % (path, msg))
    if missing and len(missing) <= 12:
        print("      not carried: %s" % ", ".join(sorted(missing)))
    elif missing:
        print("      not carried: %d keys (see --verbose)" % len(missing))
    return not checker.errors


def cmd_lmb2toml(args, schema, fields):
    doc, notes, missing = from_lmb(args.source, schema, fields)
    ok = report("lmb.toml -> gozvi.toml", doc, schema, notes, missing)
    if ok and args.output:
        Path(args.output).write_text(
            write_toml(doc, [HEADER.format(Path(args.source).name)]), encoding="utf-8")
        print("  wrote %s" % args.output)
    return 0 if ok else 1


def cmd_toml2lmb(args, schema, fields):
    doc = tomllib.loads(Path(args.source).read_text(encoding="utf-8"))
    checker = check(doc, schema)
    if checker.errors:
        print("  input config has %d schema errors; fix it first" % len(checker.errors))
        return 1
    out = to_lmb(doc, fields, schema)
    text = write_toml(out, ["# Generated by migrate.py from %s." % Path(args.source).name])
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print("  wrote %s (%d keys)" % (args.output, sum(len(v) for v in out.values() if isinstance(v, dict))))
    else:
        print(text)
    return 0


def cmd_vodka2toml(args, schema, fields):
    doc, notes, missing = from_vodka(args.source, args.bindings, schema, fields)
    ok = report("settings.ini -> gozvi.toml", doc, schema, notes, missing)
    if ok and args.output:
        Path(args.output).write_text(
            write_toml(doc, [HEADER.format(Path(args.source).name)]), encoding="utf-8")
        print("  wrote %s" % args.output)
    return 0 if ok else 1


def cmd_toml2vodka(args, schema, fields):
    doc = tomllib.loads(Path(args.source).read_text(encoding="utf-8"))
    checker = check(doc, schema)
    if checker.errors:
        print("  input config has %d schema errors; fix it first" % len(checker.errors))
        return 1
    settings, bindings = to_vodka(doc, fields, schema)
    out_dir = Path(args.output or ".")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "settings.ini").write_text(
        write_ini(settings, ["; Generated by migrate.py from %s." % Path(args.source).name,
                             "; the upstream layer reads this from data/<title_id>/settings.ini."]),
        encoding="utf-8")
    (out_dir / "bindings.ini").write_text(
        write_ini(bindings, ["; Generated by migrate.py from %s." % Path(args.source).name,
                             "; Save while playing to reload, or use F10 -> Key bindings."]),
        encoding="utf-8")
    print("  wrote %s/settings.ini (%d keys) and %s/bindings.ini (%d keys)"
          % (out_dir, sum(len(v) for v in settings.values()), out_dir, len(bindings["*"])))
    return 0


def cmd_env(args, schema, fields):
    doc = tomllib.loads(Path(args.source).read_text(encoding="utf-8"))
    text = env_export(doc, schema, fields)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print("  wrote %s (%d exports)" % (args.output, text.count("=")))
    else:
        print(text, end="")
    return 0


def campaign(name, first_doc, second_doc, fields, keys, failures):
    """Compare two GozVI documents on the fields the project round trip covers."""
    for path in keys:
        a, ok_a = get_path(first_doc, path)
        b, ok_b = get_path(second_doc, path)
        if not (ok_a and ok_b):
            failures.append("%s: %s" % (name, ".".join(path)))
            continue
        if not validate.same(a, b):
            failures.append("%s: %s was %r, came back %r" % (name, ".".join(path), a, b))


def cmd_presets(args, schema, fields):
    root = schema.get("x-gozvi", {})
    presets = root.get("frame_rate_presets", [])
    panel = root.get("assumed_panel_hz")
    print("Frame-rate presets, in UI order (schema x-gozvi.frame_rate_presets)")
    print("  %-7s %-10s %s" % ("fps", "class", "note"))
    for value in presets:
        note = ""
        if panel and value > panel:
            note = "above the assumed %d Hz panel: not presentable on this rig" % panel
        elif panel and value == panel:
            note = "at the assumed panel refresh"
        print("  %-7d %-10s %s" % (value, "preset", note))
    print("  %-7d %-10s %s" % (root.get("frame_rate_uncapped", 0), "uncapped",
                               "0 disables the cap; `unlimited` is the same thing in words"))
    ceiling = root.get("frame_rate_ceiling")
    if ceiling:
        print("  ceiling: %d fps; a higher value is refused, never clamped to %d" % (ceiling, ceiling))
    print("  assumed panel: %s Hz (%s)" % (panel, root.get("assumed_panel_source", "reported, not measured")))
    return 0


def cmd_apply_preset(args, schema, fields):
    meta = schema.get("x-gozvi", {}).get("presets", {}).get("quality", {})
    bundles = meta.get("bundles", {})
    if args.name not in bundles:
        print("  unknown preset %r; choose from %s" % (args.name, ", ".join(bundles)))
        return 1
    doc = tomllib.loads(Path(args.source).read_text(encoding="utf-8"))
    for dotted, value in bundles[args.name].items():
        set_path(doc, tuple(dotted.split(".")), value)
    set_path(doc, ("graphics", "quality_preset"), args.name)
    checker = check(doc, schema)
    status = "PASS" if not checker.errors else "FAIL"
    print("  applied preset %r to %d keys -> %s" % (args.name, len(bundles[args.name]), status))
    for path, msg in checker.errors:
        print("      ERROR %s: %s" % (path, msg))
    if checker.errors:
        return 1
    text = write_toml(doc, ["# Preset %r applied by migrate.py from %s." % (args.name, Path(args.source).name)])
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print("  wrote %s" % args.output)
    else:
        print(text)
    return 0


def cmd_roundtrip(args, schema, fields):
    ok = True
    fixtures = HERE / "fixtures"

    lmb_fixture = fixtures / "base.representative.toml"
    doc_a, notes, missing = from_lmb(lmb_fixture, schema, fields)
    checker = check(doc_a, schema)
    ok &= report("fixture: lmb -> gozvi", doc_a, schema, notes, missing)
    lmb_back = to_lmb(doc_a, fields, schema)
    text_back = write_toml(lmb_back, ["# roundtrip"])
    tmp = HERE / ".roundtrip.lmb.toml"
    tmp.write_text(text_back, encoding="utf-8")
    doc_a2, notes2, _ = from_lmb(tmp, schema, fields)
    tmp.unlink()
    keys = [f.path for f in fields if f.lmb and f.roundtrip and get_path(doc_a, f.path)[1]]
    failures = []
    campaign("lmb roundtrip", doc_a, doc_a2, fields, keys, failures)
    print("  %-34s %s  %d keys compared"
          % ("lmb -> gozvi -> lmb -> gozvi", "PASS" if not failures else "FAIL", len(keys)))
    for f in failures[:10]:
        print("      MISMATCH %s" % f)
    ok &= not failures

    sin = fixtures / "layer.settings.ini"
    bin_ = fixtures / "layer.bindings.ini"
    doc_b, notes, missing = from_vodka(sin, bin_, schema, fields)
    ok &= report("fixture: settings.ini -> gozvi", doc_b, schema, notes, missing)
    settings, bindings = to_vodka(doc_b, fields, schema)
    tmp2 = HERE / ".roundtrip.settings.ini"
    tmp3 = HERE / ".roundtrip.bindings.ini"
    tmp2.write_text(write_ini(settings, ["; roundtrip"]), encoding="utf-8")
    tmp3.write_text(write_ini(bindings, ["; roundtrip"]), encoding="utf-8")
    doc_b2, _, _ = from_vodka(tmp2, tmp3, schema, fields)
    tmp2.unlink()
    tmp3.unlink()
    keys = [f.path for f in fields if f.vodka and f.roundtrip and get_path(doc_b, f.path)[1]]
    failures = []
    campaign("vodka roundtrip", doc_b, doc_b2, fields, keys, failures)
    print("  %-34s %s  %d keys compared"
          % ("settings.ini -> gozvi -> ... -> gozvi", "PASS" if not failures else "FAIL", len(keys)))
    for f in failures[:10]:
        print("      MISMATCH %s" % f)
    ok &= not failures

    example = HERE / "example.gozvi.toml"
    doc_c = tomllib.loads(example.read_text(encoding="utf-8"))
    keys = [f.path for f in fields if f.lmb and f.roundtrip and get_path(doc_c, f.path)[1]]
    tmp4 = HERE / ".roundtrip.example.toml"
    tmp4.write_text(write_toml(to_lmb(doc_c, fields, schema), ["# roundtrip"]), encoding="utf-8")
    doc_c2, _, _ = from_lmb(tmp4, schema, fields)
    tmp4.unlink()
    failures = []
    campaign("example roundtrip", doc_c, doc_c2, fields, keys, failures)
    print("  %-34s %s  %d keys compared"
          % ("example -> lmb -> example", "PASS" if not failures else "FAIL", len(keys)))
    for f in failures[:10]:
        print("      MISMATCH %s" % f)
    ok &= not failures

    print("\nROUNDTRIP %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("lmb2toml", help="lmb.toml -> gozvi.toml")
    p.add_argument("source")
    p.add_argument("output", nargs="?")
    p.set_defaults(func=cmd_lmb2toml)

    p = sub.add_parser("toml2lmb", help="gozvi.toml -> lmb.toml")
    p.add_argument("source")
    p.add_argument("output", nargs="?")
    p.set_defaults(func=cmd_toml2lmb)

    p = sub.add_parser("vodka2toml", help="settings.ini (+ bindings.ini) -> gozvi.toml")
    p.add_argument("source")
    p.add_argument("output", nargs="?")
    p.add_argument("--bindings", default=None)
    p.set_defaults(func=cmd_vodka2toml)

    p = sub.add_parser("toml2vodka", help="gozvi.toml -> settings.ini + bindings.ini")
    p.add_argument("source")
    p.add_argument("output", nargs="?")
    p.set_defaults(func=cmd_toml2vodka)

    p = sub.add_parser("env", help="print the LARP_* exports a direct launch needs")
    p.add_argument("source")
    p.add_argument("output", nargs="?")
    p.set_defaults(func=cmd_env)

    p = sub.add_parser("apply-preset", help="apply a quality preset bundle and mark the profile")
    p.add_argument("name")
    p.add_argument("source")
    p.add_argument("output", nargs="?")
    p.set_defaults(func=cmd_apply_preset)

    p = sub.add_parser("presets", help="print the frame-rate steps the UI and CLI share")
    p.set_defaults(func=cmd_presets)

    p = sub.add_parser("roundtrip", help="run every fixture through both directions")
    p.set_defaults(func=cmd_roundtrip)

    args = ap.parse_args(argv)
    if getattr(args, "bindings", None) is None and args.command == "vodka2toml":
        args.bindings = None
    schema, fields = load_schema()
    return args.func(args, schema, fields)


if __name__ == "__main__":
    sys.exit(main())
