#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Validate a gozvi.toml against gozvi.schema.json.

Standard library only (Python 3.11+ for tomllib): jsonschema is not installed on this
machine, so the draft-2020-12 subset this schema actually uses is implemented here —
type, const, enum, minimum, maximum, pattern, required, properties, additionalProperties,
propertyNames, items, minItems, anyOf, oneOf and local $ref.

    python validate.py                        # validates example.gozvi.toml
    python validate.py my.gozvi.toml        # any file
    python validate.py --schema other.json f  # explicit schema

Exit code 0 on pass, 1 on any error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent

TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def resolve(node, root):
    seen = 0
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            raise ValueError("only local $ref is supported: %s" % ref)
        target = root
        for part in ref[2:].split("/"):
            target = target[part]
        node = target
        seen += 1
        if seen > 20:
            raise ValueError("$ref loop at %s" % ref)
    return node


def same(a, b):
    """Equality that does not confuse True with 1."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b


class Checker:
    def __init__(self, schema):
        self.root = schema
        self.errors = []      # (path, message)
        self.warnings = []    # (path, message)
        self.checked = 0
        self.env_exports = {}  # env name -> path
        self.info = []
        self.launcher_only = []
        self.runtime_config_only = []

    # -- bookkeeping ---------------------------------------------------------
    def note_schema_meta(self, node, path):
        env = node.get("x-env")
        if env:
            self.env_exports.setdefault(env, path)
        target = node.get("x-target")
        if target == "launcher":
            self.launcher_only.append(path)
        elif target == "runtime-config" and not env:
            self.runtime_config_only.append(path)

    def err(self, path, msg):
        self.errors.append((path, msg))

    def warn(self, path, msg):
        self.warnings.append((path, msg))

    # -- validation ---------------------------------------------------------
    def validate(self, value, node, path):
        node = resolve(node, self.root)
        self.checked += 1

        if "anyOf" in node:
            branch_errors = []
            for branch in node["anyOf"]:
                sub = Checker(self.root)
                sub.validate(value, branch, path)
                if not sub.errors:
                    for e in sub.warnings:
                        self.warn(*e)
                    return
                branch_errors.append(sub.errors[0][1])
            self.err(path, "%r matches none of the allowed shapes (%s)"
                     % (value, "; ".join(branch_errors)))
            return
        if "oneOf" in node:
            hits = 0
            chosen = []
            for branch in node["oneOf"]:
                sub = Checker(self.root)
                sub.validate(value, branch, path)
                if not sub.errors:
                    hits += 1
                    chosen = sub
            if hits != 1:
                self.err(path, "must match exactly one of the oneOf branches, matched %d" % hits)
            else:
                for e in chosen.warnings:
                    self.warn(*e)
            return

        if "const" in node and not same(value, node["const"]):
            self.err(path, "must be %r, got %r" % (node["const"], value))

        if "enum" in node:
            if not any(same(value, v) for v in node["enum"]):
                self.err(path, "%r is not one of %s" % (value, node["enum"]))
                return

        if "type" in node:
            types = node["type"] if isinstance(node["type"], list) else [node["type"]]
            if not any(TYPE_CHECKS[t](value) for t in types):
                self.err(path, "expected %s, got %s (%r)"
                         % (" or ".join(types), type(value).__name__, value))
                return

        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in node and value < node["minimum"]:
                self.err(path, "%r is below the minimum %s" % (value, node["minimum"]))
            if "maximum" in node and value > node["maximum"]:
                self.err(path, "%r is above the maximum %s" % (value, node["maximum"]))

        if isinstance(value, str):
            if "minLength" in node and len(value) < node["minLength"]:
                self.err(path, "shorter than %d characters" % node["minLength"])
            if "maxLength" in node and len(value) > node["maxLength"]:
                self.err(path, "longer than %d characters" % node["maxLength"])
            if "pattern" in node and not re.search(node["pattern"], value):
                self.err(path, "%r does not match %s" % (value, node["pattern"]))

        if isinstance(value, dict):
            props = node.get("properties", {})
            for key in node.get("required", []):
                if key not in value:
                    self.err(path, "missing required key %r" % key)
            names = node.get("propertyNames")
            for key, sub_value in value.items():
                child = "%s.%s" % (path, key) if path else key
                if "pattern" in (names or {}) and not re.search(names["pattern"], key):
                    self.err(child, "key does not match %s" % names["pattern"])
                if key in props:
                    sub_node = resolve(props[key], self.root)
                    if sub_node.get("x-alias-of"):
                        self.info.append("%s is the newer-schema alias for %s; accepted and mapped"
                                         % (child, sub_node["x-alias-of"]))
                    self.note_schema_meta(sub_node, child)
                    self.validate(sub_value, sub_node, child)
                else:
                    extra = node.get("additionalProperties", True)
                    if extra is False:
                        self.err(child, "unknown key (not in the schema; "
                                        "put raw settings under [overrides])")
                    elif isinstance(extra, dict) and extra:
                        self.validate(sub_value, extra, child)

        if isinstance(value, list):
            if "minItems" in node and len(value) < node["minItems"]:
                self.err(path, "needs at least %d items" % node["minItems"])
            if "uniqueItems" in node and node["uniqueItems"] and len(set(map(str, value))) != len(value):
                self.err(path, "items must be unique")
            if "items" in node:
                for i, item in enumerate(value):
                    self.validate(item, node["items"], "%s[%d]" % (path, i))


def validate_same(a, b):
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b


def iter_fields(doc, schema):
    """Yield (dotted path, field node, value) for every modelled key present in doc."""

    def walk(node, prefix):
        node = resolve(node, schema)
        props = node.get("properties")
        if not props:
            return
        for name, child in props.items():
            child_resolved = resolve(child, schema)
            if child_resolved.get("properties"):
                for item in walk(child_resolved, prefix + (name,)):
                    yield item
            else:
                value = doc
                ok = True
                for part in prefix + (name,):
                    if isinstance(value, dict) and part in value:
                        value = value[part]
                    else:
                        ok = False
                        break
                if ok:
                    yield ".".join(prefix + (name,)), child_resolved, value

    yield from walk(schema, ())


def cross_checks(doc, schema, checker):
    """Rules that are GozVI-specific and cannot be written as JSON Schema."""
    root_x = schema.get("x-gozvi", {})
    clear_list = set(root_x.get("env_clear_list", []))
    profiles = doc.get("profiles", {}) or {}

    active = doc.get("profile")
    if active and active not in profiles:
        checker.err("profile", "%r is not defined under [profiles]" % active)

    for name, prof in profiles.items():
        base = prof.get("extends")
        if base:
            if base == name:
                checker.err("profiles.%s.extends" % name, "a profile cannot extend itself")
            elif base not in profiles:
                checker.err("profiles.%s.extends" % name, "%r is not defined under [profiles]" % base)

    overrides = doc.get("overrides", {}) or {}
    for env, path in sorted(checker.env_exports.items()):
        if env in overrides:
            checker.warn("overrides.%s" % env,
                         "overrides the modelled key %s (precedence: overrides win)" % path)
    unknown = [k for k in overrides if k not in root_x.get("env_passthrough", [])
               and k not in checker.env_exports]
    for key in sorted(unknown):
        checker.warn("overrides.%s" % key,
                     "not a LARP_* name either fork documents; it will be exported as-is")

    frame = doc.get("frame", {}) or {}
    graphics = doc.get("graphics", {}) or {}
    presets = root_x.get("frame_rate_presets", [])
    panel = root_x.get("assumed_panel_hz")
    rate = frame.get("rate")
    numeric_rate = isinstance(rate, int) and not isinstance(rate, bool)

    # A rate the schema already refused (above the ceiling) gets that one error, not a pile of
    # notes about a value that is not going anywhere: 721 is refused, never clamped to 720.
    over_ceiling = any(path == "frame.rate" for path, _ in checker.errors)

    if numeric_rate and not over_ceiling:
        if rate and presets and rate not in presets:
            checker.warn("frame.rate", "%d does not sit on a preset step (%s); it is accepted, but the "
                                       "launcher's steps are the presets" % (rate, presets))
        if panel and rate > panel:
            checker.warn("frame.rate", "%d fps is above the assumed %d Hz panel, so it cannot be presented "
                                       "on this machine" % (rate, panel))
        if rate == 0 and frame.get("lock_frame_rate") is True:
            checker.warn("frame.rate", "lock_frame_rate is on while rate is 0 (uncapped); the lock has "
                                       "nothing to hold")
    elif frame.get("lock_frame_rate") is True:
        checker.warn("frame.rate", "lock_frame_rate is on while rate is %r; a lock needs a number to hold"
                     % (rate,))

    multiplier = {"off": 1, "2x": 2, "3x": 3, "4x": 4, "5x": 5, "6x": 6}.get(
        frame.get("generation", "2x"), 1)
    if numeric_rate and rate and multiplier > 1 and not over_ceiling:
        internal = rate / multiplier
        checker.info.append("%d fps presented / %dx generation = %.1f fps rendered; the cap is the "
                            "presented-frame target, not the render rate" % (rate, multiplier, internal))
        if internal < 30:
            checker.warn("frame.generation", "%dx at a %d cap leaves %.1f fps of real render rate; the "
                                             "picture will feel like %.0f fps whatever the overlay says"
                         % (multiplier, rate, internal, internal))
    if frame.get("generation", "2x") != "off":
        if graphics.get("upscaler", "dlss") == "off":
            checker.warn("frame.generation",
                         "frame generation needs an upscaler; upscaler = 'off' will drop it")
        if frame.get("generator", "dlss") == "dlss" and frame.get("mfg_unlocker", "auto") == "auto" \
                and frame.get("reflex", "on") == "off":
            checker.warn("frame.reflex",
                         "DLSS frame generation turns Reflex on by itself; reflex = 'off' will be overridden")

    if graphics.get("dlss_nr") and graphics.get("upscaler") != "dlss":
        checker.warn("graphics.dlss_nr", "Neural Rendering needs upscaler = 'dlss'")

    # --- generation, unlocker and Neural Rendering cannot all be true -------------
    generation = frame.get("generation", "2x")
    unlocker = frame.get("mfg_unlocker", "auto")
    # The layer's own generator (mvfg) makes up to 5 frames to each on any card, so 3x-6x through
    # it needs no unlocker. The vendor paths still do on RTX 20/30/40.
    own_generator = frame.get("generator", "dlss") == "mvfg"
    if generation in ("3x", "4x", "5x", "6x") and unlocker == "off" and not own_generator:
        checker.err("frame.generation",
                    "%s generation needs the MFG Unlocker on the vendor paths, but "
                    "frame.mfg_unlocker is 'off'; set it to 'auto' or 'on', or drop to 2x, or "
                    "set frame.generator = 'mvfg'" % generation)
    if graphics.get("dlss_nr") and unlocker != "off":
        checker.err("graphics.dlss_nr",
                    "Neural Rendering and the MFG Unlocker are mutually exclusive (the unlocker owns the "
                    "command-list vtable slots); set frame.mfg_unlocker = 'off' or dlss_nr = false")
    if numeric_rate and multiplier > 1 and panel and not over_ceiling and rate * multiplier > panel:
        checker.warn("frame.rate",
                     "%d cap x %dx generation = %d, above the assumed %d Hz panel; if `rate` were a render "
                     "cap this could not be presented, and as a presented cap the pair is only safe while "
                     "the panel keeps up" % (rate, multiplier, rate * multiplier, panel))

    # --- preset contract ---------------------------------------------------------
    presets_meta = root_x.get("presets", {}).get("quality", {})
    bundles = presets_meta.get("bundles", {})

    def check_preset(scope, section_values, label):
        name = section_values.get("graphics", {}).get("quality_preset")
        if not name or name == "custom" or name not in bundles:
            return
        for dotted, expected in bundles[name].items():
            parts = dotted.split(".")
            node = {"graphics": doc.get("graphics", {}), "frame": doc.get("frame", {})}.get(parts[0], {})
            if parts[0] not in ("graphics", "frame"):
                continue
            node = section_values.get(parts[0], {}) if section_values else doc.get(parts[0], {})
            if parts[1] in (node or {}) and not validate_same(node[parts[1]], expected):
                checker.err("%s%s" % (label, dotted),
                            "preset '%s' sets %s = %r but this file has %r; any hand-tuned Advanced key "
                            "means quality_preset = \"custom\"" % (name, dotted, expected, node[parts[1]]))

    check_preset("", doc, "")
    for prof_name, prof in profiles.items():
        check_preset("profiles.%s." % prof_name, prof, "profiles.%s." % prof_name)

    # --- inert keys change nothing ------------------------------------------------
    for path, node, current in iter_fields(doc, schema):
        if node.get("x-maturity") != "inert":
            continue
        default = node.get("default")
        if default is None or not validate_same(current, default):
            checker.warn(path, "marked inert: %s" % (node.get("x-maturity-note") or "no reader"))

    runtime = doc.get("runtime", {}) or {}
    if runtime.get("clear_inherited_env") is False:
        checker.warn("runtime.clear_inherited_env",
                     "an inherited %s from the shell can now override this file"
                     % "/".join(sorted(clear_list)[:2]))

    for key in ("game_dir", "data_dir", "cache_dir"):
        value = runtime.get(key)
        if isinstance(value, str) and re.match(r"^[A-Za-z]:[\\/]", value):
            if key == "game_dir" and not Path(value).is_dir():
                checker.warn("runtime.game_dir", "%r is not a directory on this machine" % value)
    replace_dir = (doc.get("shaders", {}) or {}).get("replace_dir")
    if isinstance(replace_dir, str) and re.match(r"^[A-Za-z]:[\\/]", replace_dir):
        if not Path(replace_dir).is_dir():
            checker.warn("shaders.replace_dir", "%r is not a directory on this machine" % replace_dir)

    for prof_name, prof in profiles.items():
        prof_frame = (prof.get("frame") or {})
        if prof_frame.get("rate") == "unlimited" and frame.get("pacing", "smooth") != "off":
            checker.warn("profiles.%s.frame.rate" % prof_name,
                         "pacing with an unlimited rate is what frame pacing cannot smooth")


def selftest(schema_path):
    """Run the contradiction fixtures and check each one reports what it is supposed to."""
    manifest = HERE / "fixtures" / "contradictions" / "expectations.json"
    if not manifest.is_file():
        print("FAIL: %s missing" % manifest)
        return 1
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    cases = json.loads(manifest.read_text(encoding="utf-8"))
    print("Validator selftest: %d contradiction fixtures" % len(cases))
    failures = 0
    for name, expect in cases.items():
        path = manifest.parent / name
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        checker = Checker(schema)
        checker.validate(doc, schema, "")
        cross_checks(doc, schema, checker)
        errors = {p for p, _ in checker.errors}
        warnings = {p for p, _ in checker.warnings}
        infos = " ".join(checker.info)
        problems = []
        for path_expected in expect.get("errors_include", []):
            if not any(path_expected in e for e in errors):
                problems.append("expected error on %s" % path_expected)
        for path_expected in expect.get("warnings_include", []):
            if not any(path_expected in w for w in warnings):
                problems.append("expected warning on %s" % path_expected)
        for needle in expect.get("info_include", []):
            if needle not in infos:
                problems.append("expected info %r" % needle)
        if "exit" in expect:
            want = expect["exit"]
            got = 0 if not checker.errors else 1
            if want != got:
                problems.append("expected exit %d, got %d" % (want, got))
        for needle in expect.get("describe", []):
            pass
        status = "PASS" if not problems else "FAIL"
        if problems:
            failures += 1
        print("  %-38s %s  %d error(s), %d warning(s), %d info  %s"
              % (name, status, len(checker.errors), len(checker.warnings), len(checker.info),
                 expect.get("why", "")))
        for problem in problems:
            print("      %s" % problem)
        for path_, msg in checker.errors:
            print("      error   %-32s %s" % (path_, msg))
        for path_, msg in checker.warnings:
            print("      warning %-32s %s" % (path_, msg))
    print("\nSELFTEST %s" % ("PASS" if not failures else "FAIL"))
    return 0 if not failures else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate a gozvi.toml against its JSON Schema.")
    ap.add_argument("file", nargs="?", default=str(HERE / "example.gozvi.toml"))
    ap.add_argument("--schema", default=str(HERE / "gozvi.schema.json"))
    ap.add_argument("--quiet", action="store_true", help="only print the verdict")
    ap.add_argument("--selftest", action="store_true",
                    help="run every fixture in fixtures/contradictions against its expectation")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest(Path(args.schema))

    schema_path = Path(args.schema)
    doc_path = Path(args.file)
    for p in (schema_path, doc_path):
        if not p.is_file():
            print("FAIL: %s not found" % p)
            return 1

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        with doc_path.open("rb") as fh:
            doc = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        print("FAIL: %s is not valid TOML: %s" % (doc_path.name, exc))
        return 1

    checker = Checker(schema)
    checker.validate(doc, schema, "")
    cross_checks(doc, schema, checker)

    if not doc.get("runtime", {}).get("game_dir"):
        checker.warn("runtime.game_dir", "not set; the launcher will ask for the game folder")

    spec = schema.get("x-gozvi", {}).get("spec_version")
    if not args.quiet:
        print("GozVI config validation")
        print("  file       %s" % doc_path.name)
        print("  schema     %s (draft 2020-12 subset, spec %s)" % (schema_path.name, spec))
        print("  sections   %s" % ", ".join(k for k in doc if isinstance(doc[k], dict)))
        print("  keys       %d checked against the schema" % checker.checked)
        print("  profiles   %d (%s)" % (len(doc.get("profiles", {})),
                                        ", ".join(doc.get("profiles", {})) or "none"))
        print("  exports    %d LARP_* variables, %d launcher-only keys, %d runtime-file keys"
              % (len(checker.env_exports), len(checker.launcher_only), len(checker.runtime_config_only)))
        print()
    for msg in checker.info:
        print("  INFO  %s" % msg)
    for path, msg in checker.warnings:
        print("  WARN  %-28s %s" % (path or "<root>", msg))
    for path, msg in checker.errors:
        print("  ERROR %-28s %s" % (path or "<root>", msg))
    if not args.quiet and (checker.warnings or checker.errors):
        print()
    verdict = "PASS" if not checker.errors else "FAIL"
    print("%s: %d error(s), %d warning(s) - %s"
          % (verdict, len(checker.errors), len(checker.warnings), doc_path.name))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
