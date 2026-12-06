# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The flags of the developer tools: an English name, and the Italian spellings of 0.2.1 and earlier kept as hidden aliases.

    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="write the outcome to FILE")

The alias stores in the same dest as the English name, is not shown by --help, and does not touch the default.
Old workflow copies, scripts and notes that spell `--esito` keep working.
"""

import argparse

_SHARED = ("action", "type", "nargs", "choices", "metavar", "const")


def add_flag(parser: argparse.ArgumentParser, name: str, *aliases: str, **kwargs):
    """Adds `name` (English) and, hidden, every alias; all of them store in the same dest."""
    kwargs.setdefault("dest", name.lstrip("-").replace("-", "_"))
    made = parser.add_argument(name, **kwargs)
    for alias in aliases:
        extra = {k: v for k, v in kwargs.items() if k in _SHARED or k == "dest"}
        parser.add_argument(alias, help=argparse.SUPPRESS, default=argparse.SUPPRESS, **extra)
    return made


def english(argv: list[str], renamed: dict[str, str]) -> list[str]:
    """For the tools that read sys.argv by hand: the Italian spellings of `renamed` ({old: new}) become the English ones."""
    return [renamed.get(a, a) for a in argv]
