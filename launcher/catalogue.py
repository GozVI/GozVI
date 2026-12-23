"""Build the launcher's settings catalogue from spec/gozvi.schema.json.

The launcher is one offline HTML file, so the catalogue is embedded in it as a
<script id="settings-catalogue" type="application/json"> block.  This script is
the only thing that writes that block: every key, tier, group, maturity and
environment variable on the settings surface comes from the schema, so a key the
schema does not carry can never appear in the launcher.

    python launcher/catalogue.py --write   # regenerate the embedded block
    python launcher/catalogue.py --check    # fail if it drifted from the schema

Exit codes: 0 ok, 1 drift or assertion failure.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "spec" / "gozvi.schema.json"
LAUNCHER = Path(__file__).resolve().parent / "GozVI-Launcher.html"
BEGIN = "<!-- settings-catalogue:begin -->"
END = "<!-- settings-catalogue:end -->"

# Project names never appear on a GozVI surface.  Two things in a description are
# load-bearing and are protected before the scrub: the LARP_* environment names
# and the real %LOCALAPPDATA% path the runtime defaults to.
PROTECT = re.compile(
    r"(LARP_[A-Z0-9_*]+|%LOCALAPPDATA%\\\\larp(?:\\\\[a-z]+)?|larp\.toml|larp\.exe|larp-[a-z0-9-]+)")
SCRUB = [
    (re.compile(r"\bVODKA's\b"), "the upstream layer's"),
    (re.compile(r"\bVODKA\b"), "the upstream layer"),
    (re.compile(r"\bLarpMoreBetter\b"), "the base project"),
    (re.compile(r"\bLMB\b"), "the base project"),
    (re.compile(r"\bskuza\b"), ""),
    (re.compile(r"\blarp-frontier\b"), "the base project"),
    (re.compile(r"\blarp-lineage\b"), ""),
    (re.compile(r"\bthe the\b"), "the"),
    (re.compile(r"\s{2,}"), " "),
]
FORBIDDEN = re.compile(r"vodka|lmb|larpmorebetter|larp-frontier|skuza|larp", re.I)


def clean(text):
    if not text:
        return text
    held = []

    def hold(m):
        held.append(m.group(0))
        return "\x00%d\x00" % (len(held) - 1)

    out = PROTECT.sub(hold, text)
    for pattern, repl in SCRUB:
        out = pattern.sub(repl, out)
    out = re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], out)
    return out.strip()


def leaf_nodes(schema):
    defs = schema["$defs"]
    out = []

    def walk(node, path):
        while "$ref" in node:
            node = defs[node["$ref"].split("/")[-1]]
        if "properties" in node:
            for name, child in node["properties"].items():
                walk(child, path + [name])
        else:
            out.append((".".join(path), node))

    for name, child in schema["properties"].items():
        walk(child, [name])
    return out


ACRONYMS = {
    "hdr", "gi", "rt", "lod", "ssro", "ssr", "dlss", "fsr", "xess", "vrs", "taa", "pom", "em",
    "cpu", "gpu", "mfg", "xefg", "fov", "pov", "ram", "vram", "uw", "npc", "ao", "aa", "dxc",
    "pso", "bvh", "msaa", "fx", "ui", "hud", "api", "d3d12", "io", "fps",
}


def label_of(key):
    """A readable label from the key itself, keeping acronyms upper case."""
    leaf = key.split(".")[-1]
    words = []
    for word in leaf.split("_"):
        if word.lower() in ACRONYMS:
            words.append(word.upper())
        elif word:
            words.append(word[:1].upper() + word[1:])
    return " ".join(words)


def control_of(node):
    """Everything the launcher needs to render an editor for one key."""
    kind = node.get("type")
    enum = node.get("enum") or []
    minimum = node.get("minimum")
    maximum = node.get("maximum")
    numeric = kind in ("integer", "number")
    keywords = list(enum)
    if "anyOf" in node:
        keywords = []
        numeric = False
        for branch in node["anyOf"]:
            b = branch
            if "$ref" in b:
                b = node  # unresolvable here; treated as free text
            if b.get("type") in ("integer", "number"):
                numeric = True
                minimum = b.get("minimum", minimum)
                maximum = b.get("maximum", maximum)
            elif "enum" in b:
                keywords.extend(b["enum"])
            elif "const" in b:
                keywords.append(b["const"])
        kind = "any"
    elif kind == "boolean":
        kind = "bool"
    elif numeric:
        kind = "int" if kind == "integer" else "num"
    elif keyword_or_none := (kind in ("string", "array") and bool(keywords)):
        kind = "enum"
    elif kind == "object":
        kind = "obj"
    else:
        kind = "str"
    if numeric and keywords:
        kind = "any"
    return {
        "ty": kind,
        "en": keywords or None,
        "mn": minimum,
        "mx": maximum,
    }


def build():
    raw = SCHEMA.read_bytes()
    schema = json.loads(raw)
    meta = schema["x-gozvi"]
    annotated = [(k, n) for k, n in leaf_nodes(schema) if "x-tier" in n]

    keys = []
    profile = schema["properties"]["profile"]
    keys.append({
        "k": "profile",
        "t": "advanced",
        "g": "runtime",
        "m": "unspecified",
        "e": None,
        "tg": "root",
        "d": "",
        "ds": clean(profile.get("description", "")),
        "lb": "Profile",
        "ty": "obj",
        "en": None,
        "mn": None,
        "mx": None,
    })
    for key, node in annotated:
        ctrl = control_of(node)
        entry = {
            "k": key,
            "t": node["x-tier"],
            "g": node.get("x-group") or "runtime",
            "m": node.get("x-maturity") or "unspecified",
            "e": node.get("x-env"),
            "tg": node.get("x-target") or "",
            "d": node.get("default"),
            "ds": clean(node.get("description", "")),
            "lb": label_of(key),
        }
        entry.update(ctrl)
        if node.get("x-presets"):
            entry["ps"] = node["x-presets"]
        if node.get("pattern"):
            entry["pt"] = node["pattern"]
        keys.append(entry)

    basics = set(meta["basic_keys"])
    assert len(keys) == 256, len(keys)
    assert len({k["k"] for k in keys}) == 256, "duplicate key"
    assert sum(1 for k in keys if k["t"] == "basic") == 14, "basic tier must hold 14"
    assert {k["k"] for k in keys if k["t"] == "basic"} == basics, "basic set differs from x-gozvi.basic_keys"

    counts = {}
    for k in keys:
        counts[k["g"]] = counts.get(k["g"], 0) + 1
    groups = [{"id": g["id"], "label": g["label"], "n": counts.get(g["id"], 0)}
              for g in meta["groups"]]
    unknown = set(counts) - {g["id"] for g in groups}
    assert not unknown, "x-group not declared in x-gozvi.groups: %s" % sorted(unknown)

    for k in keys:
        if k["e"] is not None:
            assert re.fullmatch(r"LARP_[A-Z0-9_]+", k["e"]), (k["k"], k["e"])

    payload = {
        "schema_sha256": hashlib.sha256(raw).hexdigest(),
        "spec_version": meta["spec_version"],
        "file_name": meta.get("file_name"),
        "tiers": meta["tiers"],
        "groups": groups,
        "maturity_levels": meta["maturity_levels"],
        "presets": meta["presets"],
        "frame_rate_presets": meta["frame_rate_presets"],
        "frame_rate_uncapped": meta.get("frame_rate_uncapped"),
        "assumed_panel_hz": meta.get("assumed_panel_hz"),
        "assumed_panel_source": clean(meta.get("assumed_panel_source", "")),
        "precedence": meta.get("precedence"),
        "keys": keys,
    }

    # Nothing on the surface may name another project.
    scan = json.dumps({k: v for k, v in payload.items() if k != "schema_sha256"}, ensure_ascii=False)
    scan = PROTECT.sub("", scan)
    hit = FORBIDDEN.search(scan)
    assert not hit, "a project name reached the catalogue near: %r" % (
        scan[max(0, hit.start() - 60):hit.end() + 60] if hit else "")
    return payload


def encode(payload):
    return (BEGIN + '\n<script id="settings-catalogue" type="application/json">' +
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "</script>\n" + END)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="regenerate the embedded block")
    ap.add_argument("--check", action="store_true", help="fail when the embedded block drifted")
    ap.add_argument("--json", help="write the payload to this path instead of touching the launcher")
    args = ap.parse_args()

    payload = build()
    block = encode(payload)
    if args.json:
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        print("wrote", args.json, "keys", len(payload["keys"]))
        return 0

    html = LAUNCHER.read_text(encoding="utf-8")
    start, end = html.find(BEGIN), html.find(END)
    current = html[start:end + len(END)] if start >= 0 and end > start else None

    if args.write:
        if current is None:
            print("no catalogue block in", LAUNCHER, file=sys.stderr)
            return 1
        LAUNCHER.write_text(html[:start] + block + html[end + len(END):], encoding="utf-8")
        print("wrote catalogue: %d keys, %d basic, %d advanced, schema %s" % (
            len(payload["keys"]),
            sum(1 for k in payload["keys"] if k["t"] == "basic"),
            sum(1 for k in payload["keys"] if k["t"] == "advanced"),
            payload["schema_sha256"][:16]))
        return 0

    if current != block:
        print("catalogue block is stale: regenerate with python launcher/catalogue.py --write", file=sys.stderr)
        return 1
    print("catalogue block matches spec/gozvi.schema.json (%s)" % payload["schema_sha256"][:16])
    return 0


if __name__ == "__main__":
    sys.exit(main())
