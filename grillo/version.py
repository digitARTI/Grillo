# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's version. BASE goes up when requirements.txt or the models change, or when new files are
needed in nativo/ or modelli/: an update of the code only (see aggiorna.py) replaces only grillo/ and works
only between versions of the same BASE. BASE 3: the English braille tables and voice.
BASE 4: the uiAccess launcher (nativo/).
Version 0.2.6 alone had BASE 5, for the secure desktop launcher (nativo/grillo_protetto.exe). That file is optional:
without it Grillo only does not read the Windows prompts (ease_of_access.registered). So BASE is 4 again and Grillo
plus U works from 0.2.3 on. Never use 5 again: the next one is 6.

On the Mac installed as an app: MAC_BASE goes up when the libraries of the Mac package change (the whole package is
needed, not only grillo/), APP_MAC when Grillo.app itself (the launcher, Info.plist) changes."""

VERSION = "0.2.18"
BASE = 4
MAC_BASE = 1
APP_MAC = 1
