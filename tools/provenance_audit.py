#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI
"""GozVI provenance audit - the last action of a run.

    python tools/provenance_audit.py              rebuild dist/ and audit it
    python tools/provenance_audit.py --no-build   audit the dist/ already there

Runs tools/package.py (every provenance assertion: attribution in the tree, attribution conveyed
inside each archive, no machine paths, no repack tags, no shader pack or vendor binary) and then
re-hashes what it wrote. exit 0 pass, 1 fail, 2 could not run.

Never pipe this through tail: `... | tail` returns tail's status, which is 0 even on failure.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    py = sys.executable
    steps = []
    if "--no-build" not in sys.argv:
        steps.append(("build", [py, "tools/package.py"]))
    steps.append(("verify", [py, "tools/package.py", "--verify"]))
    for name, argv in steps:
        rc = subprocess.run(argv, cwd=str(ROOT)).returncode
        print("step %s exit=%d" % (name, rc), flush=True)
        if rc != 0:
            print("PROVENANCE AUDIT: FAIL (step %s, exit %d)" % (name, rc), flush=True)
            return 1
    print("PROVENANCE AUDIT: PASS (exit 0)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
