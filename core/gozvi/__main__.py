# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""`python -m gozvi` entry point."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
