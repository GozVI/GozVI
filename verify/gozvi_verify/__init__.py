# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""GozVI in-game verification rig.

Turns the manual five-line check (console drops, shader refusals, a W-hold
screenshot, an eyeball pass) into one command that launches the runner,
watches the console, takes staged screenshots and writes a pass/fail report.
"""

__version__ = "1.0.0"

SCHEMA = "gozvi.verify/1"
